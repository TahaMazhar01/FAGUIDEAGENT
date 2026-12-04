import unittest
from unittest.mock import patch

from final_expense_chatbot import INSTRUCTIONS, ask_groq


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.history = [{"role": "system", "content": INSTRUCTIONS}]

    def send(self, text):
        self.history.append({"role": "user", "content": text})
        answer = ask_groq("", self.history)
        self.history.append({"role": "assistant", "content": answer})
        return answer

    def test_customer_then_attempt_partial_retry_and_completion(self):
        self.assertTrue(self.send("Start practice about cost").startswith("**Customer · Budget**"))
        def marks(price, approval):
            return {k: {"status": v, "quote": "", "feedback": k} for k, v in
                    (("budget", price), ("approval", approval))}
        with patch("core.practice.evaluate", side_effect=[marks("mistake","mistake"),
                   marks("met","mistake"), marks("met","met")]) as judge:
            self.assertIn("Try again", self.send("We are cheapest. Approval is guaranteed."))
            response = self.send("We can check the price. Approval is guaranteed.")
            self.assertIn("**Good:**", response)
            self.assertIn("**Revise:**", response)
            self.assertIn("You corrected", self.send("What fits your budget? The carrier must review your application."))
            self.assertIn("**Retry · Budget**", judge.call_args.args[-2])
        self.assertTrue(self.send("next case").startswith("**Customer · Eligibility**"))
        self.assertEqual("Practice ended.", self.send("end practice"))

    def test_urdu_start_and_stop(self):
        self.assertIn("Mere paas pehle se", self.send("Roman Urdu mein practice shuru karo"))
        self.assertIn("Mashq khatam", self.send("practice band karo"))

    def test_two_objections_feedback_only_after_both_answers(self):
        from core.practice import CALL_OPEN, CALL_FAMILY, CASES
        self.assertEqual(self.send("Start practice in English"), CALL_OPEN[0])
        first = "Mera plan lein."
        second = "Take your time."

        def grade(key, endpoint, model, data, urdu, combined):
            self.assertFalse(urdu)
            self.assertTrue(combined)
            return {case: {field: {"status": "mistake" if case == "Existing coverage" else "met",
                                   "quote": entry["current_attempt"], "feedback": field}
                           for field in CASES[case][2]} for case, entry in data.items()}

        with patch("core.practice.request_marks", side_effect=grade) as judge:
            self.assertEqual(self.send(first), CALL_FAMILY[0])
            judge.assert_not_called()
            review = self.send(second)
            judge.assert_called_once()
            self.assertEqual([(c, entry["current_attempt"]) for c, entry in judge.call_args.args[3].items()],
                             [("Existing coverage", first), ("Family discussion", second)])
        self.assertIn(f"**Revise:** “{first}”", review)
        self.assertIn(f"**Good:** “{second}”", review)
        self.assertEqual(self.send("try again"), CALL_OPEN[0])

    def test_request_both_objections_in_urdu_and_exit_mid_call(self):
        from core.practice import CALL_OPEN, CALL_FAMILY
        self.assertEqual(self.send("Practice shuru karo, pehle se insurance hai phir family se baat karni hai"), CALL_OPEN[1])
        self.assertEqual(self.send("We could review your policy."), CALL_FAMILY[1])
        self.assertEqual(self.send("end practice"), "Mashq khatam.")

    def test_missing_quote_regrades_only_the_affected_turn(self):
        from core.practice import assess_call, CASES
        turns = [("Existing coverage", "", "May we review it?"), ("Family discussion", "", "Take your time.")]
        good = {case: {field: {"status": "met", "quote": reply, "feedback": "Good."}
                       for field in CASES[case][2]} for case, _, reply in turns}
        broken_family = {field: dict(mark, quote="") for field, mark in good["Family discussion"].items()}
        with patch("core.practice.request_marks", side_effect=[
            dict(good, **{"Family discussion": broken_family}), good["Family discussion"]
        ]) as api:
            self.assertEqual(assess_call("", "", "", turns, False), good)
            self.assertEqual(api.call_count, 2)
            self.assertEqual(api.call_args.args[3]["current_attempt"], "Take your time.")

    def test_named_objections_and_retry_routing(self):
        starts = [
            ("Practice: I already have insurance", "Existing coverage"),
            ("Practice shuru karo, mujhe sochna hai", "Time to think"),
            ("Be a customer who needs to think it over with her family", "Family discussion"),
        ]
        for request, case in starts:
            with self.subTest(case=case):
                self.assertTrue(self.send(request).startswith(f"**Customer · {case}**"))
                from core.practice import CASES
                missing = {key: {"status": "missing", "quote": "", "feedback": "Try again."}
                           for key in CASES[case][2]}
                with patch("core.practice.evaluate", return_value=missing) as judge:
                    self.assertIn(case, self.send("Okay"))
                    self.assertEqual(case, judge.call_args.args[3])

    def test_next_cycles_through_new_cases(self):
        self.send("Start practice about a do not call request")
        for case in ("Existing coverage", "Time to think", "Family discussion", "Budget"):
            self.assertTrue(self.send("next case").startswith(f"**Customer · {case}**"))
