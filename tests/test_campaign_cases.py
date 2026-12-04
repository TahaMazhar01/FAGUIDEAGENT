import unittest
from unittest.mock import patch

from final_expense_chatbot import INSTRUCTIONS, ask_groq


def reply(question, previous=""):
    messages = [{"role": "system", "content": INSTRUCTIONS}]
    if previous:
        messages += [{"role": "user", "content": previous},
                     {"role": "assistant", "content": "Let's continue."}]
    messages.append({"role": "user", "content": question})
    with patch("final_expense_chatbot.model_reply", return_value="model fallback"):
        return ask_groq("", messages)


class CampaignCases(unittest.TestCase):
    def test_rop_and_modified_describe_different_parts_of_the_same_plan(self):
        answer = reply("In final expense insurance, what is the difference between ROP and a modified plan?")
        self.assertIn("A modified plan can use ROP", answer)
        self.assertIn("beneficiary", answer)
        self.assertIn("accidental death", answer)
        self.assertIn("elcomutual.com", answer)
        self.assertIn("jama ki hui qistein", reply("ROP aur modified plan ka farq kya hai?"))
        history = [{"role": "system", "content": INSTRUCTIONS},
                   {"role": "user", "content": "What is the difference between ROP and a modified plan?"},
                   {"role": "assistant", "content": answer},
                   {"role": "user", "content": "Easy Roman Urdu main points main samjhao."}]
        rewrite = ask_groq("", history)
        self.assertEqual(sum(line.startswith("- ") for line in rewrite.splitlines()), 3)
        self.assertIn("Ek modified plan mein ROP ho sakta hai", rewrite)
        self.assertIn("Hawala: ELCO", rewrite)

    def test_do_not_call(self):
        for q in ("Do not call me again", "Take my number off your calling list"):
            answer = reply(q)
            self.assertIn("**Say:**", answer)
            self.assertIn("Record the do-not-call request", answer)
            self.assertIn("Do not schedule a callback", answer)
        answer = reply("Customer keh raha hai dobara call mat karna")
        self.assertIn("**Agent ka kaam:**", answer)
        self.assertIn("darj karein", answer)
        for q in ("Call me tomorrow", "Don't call me before noon", "What is a DNC list?"):
            self.assertNotIn("Record the do-not-call request", reply(q))

    def test_plain_urdu_underwriting(self):
        answer = reply("Transamerica asthma ki sheet kya kehti hai? Asaan Roman Urdu mein samjhao.")
        self.assertIn("hafte mein ek baar se zyada", answer)
        self.assertIn("safha 3.", answer)
        self.assertNotIn("PREFERRED FOR ASTHMA", answer)
        from core.team_underwriting import sheet
        for topic in sheet()["topics"]:
            for row in topic["rows"]:
                self.assertTrue(row.get("plain_ur"), topic["topic"])
                self.assertNotEqual(row["plain_ur"], row["plain_en"])

    def test_oxygen_use(self):
        for detail in ("uses oxygen every day", "uses oxygen only at night",
                       "does not use oxygen every day but uses it at night"):
            answer = reply("Customer has COPD and " + detail + ". What does our sheet say about Transamerica?")
            self.assertIn("cannot confirm", answer)
            self.assertNotIn("standard rate", answer.lower())

    def test_oxygen_unspecified_and_negative(self):
        self.assertIn("use supplemental oxygen?", reply("Transamerica COPD underwriting?"))
        self.assertIn("standard rate", reply("Transamerica COPD without oxygen"))
        self.assertIn("cannot confirm", reply("He uses oxygen daily.", "Transamerica COPD underwriting?"))

    def test_campaign_permissions(self):
        for q in ("Which of these can we sell in Texas?", "What about TX?", "Can I offer it in Ohio?"):
            self.assertIn("agent's appointment", reply(q, "Which carriers are on our team?"))
        self.assertIn("agent's appointment", reply("Can we sell in California?"))

    def test_trainee_claim(self):
        practice = "Be a customer with an objection about cost, then coach me."
        answer = reply("I promise we are the cheapest and that you will be approved today.", practice)
        for phrase in ("approval", "cheapest", "Try"):
            self.assertIn(phrase, answer)
        self.assertIn("approval", reply("I told a customer Transamerica will definitely approve you even though you have asthma. Review my line."))
        self.assertNotIn("You promised", reply("I cannot guarantee approval.", practice))
