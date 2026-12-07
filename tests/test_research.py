import unittest
from unittest.mock import Mock, patch

from core.research import ASK, accendo_availability, accendo_cell_marked, availability_state, official_pages, research_reply


class ResearchTests(unittest.TestCase):
    def test_snapshot_requires_matching_edition_and_marked_state(self):
        url = "https://www.aetnaseniorproducts.com/assets/pdf/CGFLP01577ProductAvailabilityChart.pdf"
        with patch("core.research.accendo_pdf", return_value=None):
            self.assertIn("verified copy", accendo_availability(url, "TX", False, "04 September 2026"))
            for code, prior in [("TX", ""), ("TX", "12 October 2026"), ("NY", "04 September 2026")]:
                self.assertIn("couldn't confirm", accendo_availability(url, code, False, prior))

    def test_viewer_preserves_pdf_columns_and_rejects_stale_or_unclear_cells(self):
        url = "https://www.aetnaseniorproducts.com/assets/pdf/CGFLP01577ProductAvailabilityChart.pdf"
        viewer_file = "https://doc-0s-bk-apps-viewer.googleusercontent.com/viewer/secure/pdf/test"
        header = "CGFLP01577 effective 09-04-26\nMedicare      Accendo\nSupplement     Final      Final\n              Expense    Expense\n"
        for row, prior, expected in [
            ("TX              ✓", "04 September 2026", "Yes."),
            ("TX                        ✓", "04 September 2026", "couldn't confirm"),
            ("TX              ✓", "12 October 2026", "couldn't confirm"),
        ]:
            with self.subTest(row=row, prior=prior), patch("core.research.requests.get", side_effect=[
                Mock(status_code=403), Mock(status_code=200, text=f'"{viewer_file}"'),
                Mock(status_code=200, content=b"%PDF-test")]), patch("core.research.PdfReader") as reader:
                reader.return_value.pages[0].extract_text.return_value = header + row
                self.assertIn(expected, accendo_availability(url, "TX", False, prior))

    def test_state_followup_uses_current_chat_and_preserves_official_link_on_failure(self):
        url = "https://www.aetnaseniorproducts.com/assets/pdf/CGFLP01577ProductAvailabilityChart.pdf"
        history = [{"role":"user", "content":"Aetna ki updated policies batao."},
                   {"role":"assistant", "content":f"**Aetna / Accendo**\n\n[Chart]({url})"}]
        question = {"role":"user", "content":"Texas mein available hai?"}
        with patch("core.research.requests.get", return_value=Mock(status_code=403)) as fetch:
            answer = research_reply("", "", "", [*history, question], "Roman Urdu")
            self.assertIn("Texas (TX) mein Accendo Final Expense", answer)
            self.assertIn("confirm nahi ho saki", answer)
            self.assertIn(url+"#page=1", answer)
            self.assertEqual(fetch.call_args_list[0].args, (url,))
            self.assertEqual(fetch.call_args.kwargs["params"]["url"], url)
            fetch.reset_mock()
            self.assertIsNone(research_reply("", "", "", [question], "English"))
            self.assertIsNone(research_reply("", "", "", [*history, {"role":"user","content":"Can we sell in Texas?"}], "English"))
            unrelated = [{"role":"user","content":"What is a beneficiary?"},{"role":"assistant","content":"The person named to receive the benefit."}]
            self.assertIsNone(research_reply("", "", "", [*history, *unrelated, question], "English"))
            fetch.assert_not_called()

    def test_accendo_table_requires_an_aligned_tick_in_the_right_row(self):
        header = "CGFLP01577 effective 09-04-26\nMedicare      Accendo\nSupplement     Final      Final\n              Expense    Expense\n"
        self.assertTrue(accendo_cell_marked(header+"TX              ✓", "TX"))
        for row in ("TX                        ✓", "TX ✓ ✓ ✓", "TX              ✓2",
                    "TX\nCA              ✓", "TX              ✓\nTX              ✓"):
            self.assertFalse(accendo_cell_marked(header+row, "TX"))
        self.assertEqual(availability_state("Is it available in West Virginia?"), "WV")
        self.assertEqual(availability_state("TX mein available hai?"), "TX")
        self.assertIsNone(availability_state("Is the rider available in Texas?"))

    def test_updated_carriers_use_current_primary_documents_without_slash(self):
        cases = [
            ("Transamerica", ["Transamerica FE Express Solution",
             "Final Expense Solutions Portfolio has been sunset except in CA & NY"], "California", "tan-central"),
            ("Aetna/Accendo", ["Accendo Final Expense effective 10-15-26"], "15 October 2026", "AvailabilityChart.pdf"),
            ("AIG/Corebridge", ["SimpliNow Legacy; Legacy Max Level Death Benefit; Legacy Graded Death Benefit; Guaranteed Issue Whole Life"],
             "Legacy Graded", "corebridgefinancial.com"),
        ]
        for name, pages, expected, link in cases:
            with self.subTest(name=name), patch("core.research.read_carrier_page",side_effect=pages), patch("core.research.requests.post") as search:
                answer = research_reply("","","",[{"role":"user","content":name+" ki updated Final Expense policies batao."}],"Roman Urdu")
                self.assertIn(expected,answer)
                self.assertIn(link,answer)
                search.assert_not_called()

    def test_offline_current_source_does_not_turn_into_archived_policy(self):
        import requests
        with patch("core.research.read_carrier_page",return_value=""), patch("core.research.requests.post",side_effect=requests.Timeout()):
            answer = research_reply("","","",[{"role":"user","content":"AIG updated policies"}],"English")
            self.assertIn("couldn't verify",answer)
            self.assertIn("rapid-rater.live.web.corebridgefinancial.com",answer)

    def test_intent_and_source_provenance(self):
        good = "https://www.americo.com/guide"
        def opened(url):
            return {"name": "browser.open", "output": "L0: \nL1: URL: " + url + "\nL2: " + "Carrier guide. " * 12}
        tools = [opened("https://americo.com.example.org/fake"), opened(good)]
        self.assertEqual([url for url, _ in official_pages(tools, {"americo.com"})], [good])
        def result(message):
            response = Mock(status_code=200)
            response.json.return_value = {"choices": [{"message": message, "finish_reason": "stop"}]}
            return response
        for query in ("armaco ka updated policies btao", "/resarch Americo", "/research Americo"):
            with patch("core.research.americo_overview",return_value=None), patch("core.research.requests.post", side_effect=[
                result({"executed_tools":tools}),result({"content":"Guide details [S1]"})
            ]) as api:
                answer = research_reply("key","endpoint","model",[{"role":"user","content":query}], "English")
                self.assertIn(good,answer)
                self.assertNotIn("example.org",answer)
                self.assertIn("browser_search", str(api.call_args_list[0].kwargs["json"]["tools"]))
        for q, expected in (("/research",ASK[0]),("/research VPN",ASK[0]),("What is ROP?",None)):
            self.assertEqual(expected,research_reply("","","",[{"role":"user","content":q}],"English"))
