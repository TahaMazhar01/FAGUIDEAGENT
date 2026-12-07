import unittest
from unittest.mock import Mock, patch

from core.research import ASK, official_pages, research_reply


class ResearchTests(unittest.TestCase):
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
