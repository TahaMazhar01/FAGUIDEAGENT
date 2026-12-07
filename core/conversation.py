"""Select relevant context from one conversation without carrying topics between chats."""
import re

PORTAL = r"website|websitw|web\s+site|portal|site|login|log\s+in|sign\s+in"
COMPARE = r"compar(?:e|ing|ison)|differ(?:ence|ences|ent)|differnce|far[aq]+|fark|versus|vs"
POLICY = r"insurance|beema|bima|term life|whole life|medical cover|health cover"
ACCESS = r"access|open|load|khol\w*|khul\w*|login|log in|sign in|error|denied|403|404|timed? out|password reset"
REFERENCE = r"earlier|previous|before|again|that|same|back to|remember|pehle|pichl\w*|wohi|wahi|ussi|usi|uski|us ka|dobara"


def has(pattern, text):
    return bool(re.search(r"\b(?:" + pattern + r")\b", text, re.I))


def recall_pattern(question):
    """A deliberate return to a named topic can retrieve an older saved turn."""
    if has(REFERENCE, question):
        for pattern in (PORTAL, COMPARE):
            if has(pattern, question):
                return pattern
    return None


def recent_context(history, question, pairs=6):
    recent = history[-2 * pairs:]
    pattern = recall_pattern(question)
    if pattern and not any(has(pattern, turn["content"]) for turn in recent if turn["role"] == "user"):
        for i in range(len(history) - len(recent) - 2, -1, -2):
            if has(pattern, history[i]["content"]):
                older = history[i:-2*pairs]
                return older[:4] + recent if len(older) >= 4 and has(ACCESS + "|" + POLICY, older[2]["content"]) else older[:2] + recent
    return recent


def support_guidance(messages, roman_urdu=False):
    current = messages[-1]["content"]
    # Skip acknowledgements so "okay" between a question and its answer doesn't reset the subject.
    previous = next((m["content"] for m in reversed(messages[:-1]) if m["role"] == "user" and
                     not re.fullmatch(r"\s*(ok(?:ay)?|thanks|thank you|theek hai|acha)[.! ]*", m["content"], re.I)), "")
    website = has(PORTAL, current)
    if ((website and (has(ACCESS, current) or has(REFERENCE, current))) or
        (has(PORTAL, previous) and (has(ACCESS, current) or
         re.fullmatch(r"\s*(?:https?://|www\.)\S+\s*", current, re.I)))):
        if roman_urdu:
            return "website", ("Is dafa jawab poora aasaan Roman Urdu mein likhein. Sirf carrier ka naam aur screen par likha error "
                    "asal alfaaz mein rakhein. FE ki website kholna, agent login aur product ki file kholna isi kaam ka hissa hain. "
                    "Isi chat mein pehle se maloom carrier, website, mulk aur error yaad rakhein. Sirf US ki website kehne se "
                    "FE ka talluq sabit nahi hota. Agar talluq waqai maloom na ho to aik chhota sawal karein. Agar talluq saaf hai "
                    "to seedha agla qadam batayein. Agar error abhi bataya hi nahi gaya to naya error apni taraf se na likhein. "
                    "Misal: 'Carrier ka diya hua link kholein. Screen par kya likha aa raha hai?' Agar error bata diya gaya hai "
                    "to uska matlab aur us ke mutabiq agla qadam batayein. Wohi baat dobara na poochhein. "
                    "Apni taraf se link ya ilaqay ki pabandi na banayein. Login ki tafseel na maangein. Access ki pabandi hatane ka rasta na batayein.")
        return "website", ("Treat access to a Final Expense product page, linked document, or carrier portal as in scope. "
                "Use the current chat to identify the page, carrier, market, purpose, and any error already given. "
                "A previous link or carrier can resolve 'that site'. A US website alone does not establish that it concerns FE. "
                "If its relevance is genuinely unclear ask what FE page they need. If clearly unrelated, give the normal scope reply. "
                "For a relevant site give practical steps for the actual symptom. If no error is given, don't invent one. "
                "Don't assume a geographic restriction. Don't suggest bypassing access controls or request credentials. "
                "Don't invent a URL or say you visited the site. Ask at most one question, only for the detail needed next "
                "(such as the exact error). Never ask again for a carrier, address or error already supplied.")
    if has(r"rop|modified|underwriting|guaranteed issue|graded", current):
        return None  # Use the established product and underwriting routes for those comparisons.
    if ((has(COMPARE, current) and has(POLICY, current) and
         (has(r"final expense|fa|fe|funeral|burial", current) or has(COMPARE, previous))) or
        (has(COMPARE, previous) and has(POLICY, current) and len(current.split()) <= 8) or
        (has(COMPARE, current) and has(REFERENCE, current))):
        return "comparison", ("Explain the requested insurance comparison in relation to Final Expense. Use the two types named "
                "in this chat, including a short follow-up that supplies or changes the second type. If the user leaves "
                "the choice open and no alternative was established, explicitly introduce term life with 'for example' or "
                "'misaal ke taur par'. Avoid personal recommendations. If the "
                "person is referring to their own unnamed policy and its type matters, ask just for its type. "
                "Final Expense describes a purpose: money for funeral and other final bills. Term life describes a "
                "coverage period: it generally pays if the insured dies during the term. These concepts can overlap. "
                "Health insurance generally helps pay covered medical expenses during life. Explain the practical "
                "difference without assuming the user's policy terms or offering an unrelated insurance sales pitch. "
                "Honor their requested format and level of detail.")
    return None
