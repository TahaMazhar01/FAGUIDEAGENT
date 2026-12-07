import unittest

from core.conversation import recent_context, support_guidance


def exchange(question, answer):
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]


class ContextTests(unittest.TestCase):
    def test_recall_only_when_relevant_and_only_from_supplied_history(self):
        portal = exchange("I cannot open the Aetna FE portal", "What error appears?")
        error = exchange("403 Forbidden", "Check your agent account's access.")
        recent = exchange("Hi", "Hi!") * 6
        history = portal + error + recent
        self.assertEqual(recent_context(history, "That portal again?"), history)
        self.assertEqual(recent_context(history, "Which policy pays?"), recent)
        self.assertEqual(recent_context([], "That portal again?"), [])

    def test_topic_switch_and_short_followups(self):
        question = lambda q: {"role": "user", "content": q}
        history = exchange("FE insurance or kisi or insurance main differnce btao", "For example, term life.")
        self.assertEqual(support_guidance(history + [question("health insurance se?")])[0], "comparison")
        portal = "America ki FE website access nahi kar pa raha"
        self.assertEqual(support_guidance(history + [question(portal)])[0], "website")
        history += exchange(portal, "Kya error aa raha hai?")
        self.assertEqual(support_guidance(history + [question("403 Forbidden")])[0], "website")
        self.assertIsNone(support_guidance(history + [question("What is a beneficiary?")]))
        self.assertIsNone(support_guidance(history + [question("Compare ROP and modified in FE insurance")]))
