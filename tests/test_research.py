import unittest
from unittest.mock import Mock, patch

from core.research import ASK, official_pages, research_reply


class ResearchTests(unittest.TestCase):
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
