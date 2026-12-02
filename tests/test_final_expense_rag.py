import unittest

from core.final_expense_rag import attach_sources, retrieve


class FinalExpenseRetrievalTests(unittest.TestCase):
    def test_agent_and_customer_topics(self):
        for question, topic in (
            ("Premium mehnga hai", "Budget objection"),
            ("Qist jama karna bhool gaya", "Late missed premium"),
            ("Is my prepaid funeral transferable if I move?", "Prepaid funeral transfer"),
            ("ELCO Silver Eagle graded payout", "Silver Eagle graded benefit schedule"),
            ("Fidelity RAPIDecision accidental death", "Accidental death during early years"),
        ):
            with self.subTest(question=question):
                passages = retrieve(question)
                self.assertTrue(any(topic in p["topic"] for _, p in passages))

    def test_carrier_and_followup_scope(self):
        rows = retrieve("What about accidental death?", "Fidelity RAPIDecision guaranteed issue")
        self.assertTrue(any("Fidelity" in source["title"] for source, _ in rows))
        self.assertFalse(any("ELCO" in source["title"] for source, _ in rows))
        self.assertFalse(retrieve("recommend a VPN"))

    def test_source_comes_from_retrieved_record(self):
        rows = retrieve("NAIC lost policy locator")
        answer = attach_sources("Use the locator [S1]. [S500]", rows)
        self.assertIn(rows[0][0]["url"], answer)
        self.assertNotIn("[S500]", answer)
        self.assertTrue(answer.startswith("Use the locator."))
        self.assertEqual(1, answer.count("Reference:"))

class CarrierDirectoryTests(unittest.TestCase):
    def test_international_product_isolation(self):
        for q, market in [("Pakistan SLIC Table 01 death benefit", "Pakistan"),
                          ("DELA UitvaartPlan in the Netherlands", "Netherlands"),
                          ("SunLife UK first year", "UK"), ("MAPFRE SIEMPRE Spain", "Spain")]:
            result = retrieve(q)
            self.assertTrue(result, q)
            self.assertEqual({market}, {s["market"] for s,p in result})
        self.assertEqual([], retrieve("SunLife cover in Pakistan"))

    def test_approval_channels(self):
        from core.carrier_markets import directory_answer, conversation_scope
        for q, match in [
            ("Americo preapproved social caption", "Carrier-preapproved social"),
            ("Americo approved phone script", "no verified approved"),
            ("Security National approved phone script", "approval unverified"),
            ("EFU approved sales script", "no verified approved"),
            ("list Pakistan carriers", "EFU Life")]:
            self.assertIn(match, directory_answer(q, *conversation_scope(q, ""), False))


class TeamSheetTests(unittest.TestCase):
    def test_roster_and_availability_followup(self):
        from final_expense_chatbot import ask_groq
        q = "Which carriers does our team use?"
        messages = [{"role": "system", "content": ""}, {"role": "user", "content": q}]
        answer = ask_groq("", messages)
        for name in ("Americo", "Transamerica", "Accendo", "Corebridge"):
            self.assertIn(name, answer)
        messages.extend([{"role": "assistant", "content": answer},
                         {"role": "user", "content": "Are they available in all states?"}])
        self.assertIn("confirmed list of states", ask_groq("", messages))

    def test_sheet_preserves_product_qualifiers_and_pages(self):
        from core.team_underwriting import team_answer
        reply = team_answer("What does the team sheet say about Transamerica asthma?", "", False)
        self.assertNotIn("2020", reply)
        self.assertTrue(reply.endswith("Reference: Team underwriting sheet (archived), p. 3."))
        for phrase in ("more than once a week", "latest rules"):
            self.assertIn(phrase, reply)
        self.assertNotIn("EAGLE", reply)
        urdu = team_answer("Americo pacemaker ki sheet kya kehti hai?", "", True)
        self.assertNotIn("2020", urdu)
        self.assertTrue(urdu.endswith("Reference: Team underwriting sheet (archived), p. 13."))
        both = team_answer("What does our sheet say about a pacemaker and asthma for Transamerica?", "", False)
        self.assertTrue(both.endswith("Reference: Team underwriting sheet (archived), pp. 3, 12."))
        self.assertIn("doesn't give a rule", team_answer("Aetena Aacendo asthma on the sheet?", "", False))
        self.assertIsNone(team_answer("State Life Pakistan asthma underwriting", "", False))
        self.assertIsNone(team_answer("Who is the beneficiary of an Americo policy?", "", False))

    def test_official_sources_for_new_carriers(self):
        for carrier in ("Transamerica", "Accendo", "Corebridge"):
            rows = retrieve(carrier + " final expense product")
            self.assertTrue(rows)
            self.assertTrue(all(carrier in s["carrier"] and s["market"] == "US" for s, _ in rows))
