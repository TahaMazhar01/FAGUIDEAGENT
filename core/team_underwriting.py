"""Look up Bali Tech's carrier roster and dated internal underwriting notes."""
import json
import re
import os
import gzip
import base64
from functools import lru_cache
from pathlib import Path

from core.carrier_markets import mentions, scope_of

@lru_cache(maxsize=1)
def sheet():
    encoded = os.environ.get("TEAM_UNDERWRITING_GZIP")
    if encoded:
        return json.loads(gzip.decompress(base64.b64decode(encoded, validate=True)))
    path = Path(__file__).resolve().parents[1] / "campaigns" / "bali_underwriting.json"
    return json.loads(path.read_text(encoding="utf-8"))


def norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower().replace("’", "'")))


TOPIC_ALIASES = {
    "AFIB": ["atrial fibrillation", "a fib"],
    "SEIZURES – NEUROLOGICAL": ["seizure", "seizures", "epilepsy"],
    "KIDNEY/RENAL DISEASE (NO DIALYSIS)": ["kidney disease", "renal disease"],
    "AMPUTATION DUE TO DISEASE": ["amputation"],
    "AZHEIMER’S/DEMENTIA": ["alzheimer", "alzheimers", "dementia"],
    "HUNNINGTON’S DISEASE": ["huntington", "huntingtons disease"],
    "ANEURYSM": ["aneurysm"], "COPD (NO OXYGEN)": ["copd"],
    "DIRECT EXPRESS CARD": ["direct express"], "ARRHYTHMIA": ["irregular heart rhythm"],
    "HEPATITIS (LIVER)": ["hepatitis"], "BYPASS": ["bypass surgery"],
    "DIABETES (NO COMPLICATIONS)": ["uncomplicated diabetes","diabetes without complications"],
}
# Qualifiers on the original heading remain visible when the user asks a broad question.
def topic_hits(query):
    q = norm(query)
    hits = []
    for item in sheet()["topics"]:
        heading = item["topic"]
        main = re.split(r"\s*\(|\s+–\s+", heading)[0]
        phrases = [main, *TOPIC_ALIASES.get(heading, [])]
        if heading.startswith("DIABETES"):
            phrases.append("diabetes")
        if any(mentions(q, norm(phrase)) for phrase in phrases):
            hits.append(item)
    return hits


def team_answer(query, previous, urdu):
    q = norm(query)
    markets, names = scope_of(query)
    roster = sheet()["roster"]
    def team_names(text):
        _, carriers = scope_of(text)
        return {n for n in roster if any(n == c or c.startswith(n + " ") for c in carriers)}
    chosen = team_names(query)
    internal = bool(re.search(r"\b(bali tech|our|we use|we sell|team|campaign|hamar\w*|humar\w*|sheet|cheat sheet)\b", q))
    if markets - {"US"} or (names and not chosen):
        return None
    historical = bool(re.search(r"\b(sheet|2020|historical|archive|old guide)\b", q))
    if not chosen and not names:
        chosen = team_names(previous)
    availability = bool(re.search(r"\b(all states|nationwide|which states|state availability|applicable states|har state|sab states|50 states|kin states)\b", q))
    prior_team = re.search(r"\b(bali tech|our|we use|we sell|team|campaign|carriers we use)\b", norm(previous))
    if availability and (chosen or internal or prior_team):
        return ("Team ki sheet mein states ki tasdeeq nahi hai. Exact plan, state aur agent ki appointment current carrier portal se check karein."
                if urdu else "We don't have a confirmed list of states. Before you give a price, check that the company offers this plan in the customer's state and allows you to sell it there.")
    hits = topic_hits(query)
    if not hits and chosen and re.search(r"\b(what about|and for|aur|same|sheet|historical)\b", q):
        hits = topic_hits(previous)
    if historical and not hits and not re.search(r"carrier|compan|plan", q):
        return ("Kis company aur kis health condition ke baare mein poochna hai?"
                if urdu else "Which insurance company and health condition should I look up?")
    if internal and not hits and re.search(r"\b(carriers?|companies|insurers?|plans?)\b", q) and not chosen and not re.search(r"\b(script|benefit|eligibility|premium|underwriting|state)\b",q):
        intro = "Bali Tech ki US Final Expense team ye carriers use karti hai" if urdu else "Bali Tech's US Final Expense team uses these four carriers"
        return intro + ": " + ", ".join(roster) + "."
    if not hits or not (chosen or internal):
        return None
    if not historical and not re.search(r"\b(underwrit\w*|qualif\w*|eligib\w*|accept\w*|cover\w*|place\w*|approv\w*|apply|class|plan|client|customer|applicant|policy)\b", q) and not chosen:
        return None
    rows = [(item, r) for item in hits for r in item["rows"] if not chosen or r["carrier"] in chosen]
    if not rows:
        if not historical and not re.search(r"underwrit|eligib|qualif|accept|approv", q):
            return None
        answer = ("Team ki sheet mein is company aur condition ka rule nahi diya. Is plan ki nayi guide check karein."
                  if urdu else "The sheet doesn't give a rule for that company and condition. Check the company's latest guide for this plan.")
        pages = {item["page"] for item in hits}
    else:
        entries = []
        for item, row in rows:
            topic = item["topic"].lower().replace("azheimer", "alzheimer").replace("hunnington", "huntington")
            detail = row["text"] if urdu else row["plain_en"]
            entries.append(f'{row["carrier"]} ({topic})\n{detail}')
        reminder = ("Customer ko batane se pehle us ke plan aur state ke naye rules check karein."
                    if urdu else "Before you advise the customer, check the latest rules for their plan and state.")
        answer = "\n\n".join([*entries, reminder])
        pages = {row["page"] for _, row in rows}
    page_label = "p." if len(pages) == 1 else "pp."
    page_numbers = ", ".join(str(page) for page in sorted(pages))
    return f"{answer}\n\nReference: Team underwriting sheet (archived), {page_label} {page_numbers}."
