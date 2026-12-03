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
        self.assertTrue(self.send("Start practice").startswith("**Customer · Budget**"))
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
        self.assertIn("Mera budget", self.send("Roman Urdu mein practice shuru karo"))
        self.assertIn("Mashq khatam", self.send("practice band karo"))
