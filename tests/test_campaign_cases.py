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
