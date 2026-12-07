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

_states = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|"
                   "florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|"
                   "maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|"
                   "nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|"
                   "north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|"
                   "south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|"
                   "wisconsin|wyoming|district of columbia").split("|")
STATE_BY_CODE = dict(zip(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split(),
    _states, strict=True))
STATE_NAMES = set(_states)
STATE_CODES = {code.lower() for code in STATE_BY_CODE}


def campaign_permission(q, campaign_context):
    if re.search(r"\b(?:can|may|could|do|are) (?:i|we|our agents?)\b.{0,45}\b(?:sell|offer|quote|appointed|authorized|licensed)\b|\b(?:hum|ham)\b.{0,45}\b(?:sell|bech|sale)\b", q):
        return True
    if not campaign_context:
        return False
    location = re.fullmatch(r"(?:and |what about |how about |in |aur )*(.+?)(?: mein| main)?", q)
    if location and location[1] in STATE_NAMES | STATE_CODES:
        return True
    return (any(mentions(q, state) for state in STATE_NAMES) or
            bool(re.search(r"\bin (?:the state of )?(?:" + "|".join(STATE_CODES) + r")\b", q))) and bool(
        re.search(r"\b(sell|offer|quote|available|availability|allowed|approved|authorized|appointed|sale)\b", q))


def copd_guard(query, previous, urdu):
    # A symptom-only follow-up can answer the preceding oxygen question.
    oxygen = r"\b(?:oxygen|o2)\b"
    is_followup = "copd" in previous and (re.search(oxygen, query) or query in {"yes", "no", "haan", "nahi"})
    if not (mentions(query, "copd") or is_followup):
        return None
    without = re.search(r"\b(?:without|no|never uses?|does not use|doesn t use|not (?:using|on)) (?:supplemental |home )?(?:oxygen|o2)\b|\b(?:oxygen|o2) (?:use )?(?:nahi|nahin)\b", query)
    qualified = re.search(r"\b(?:daily|every day|always|during|daytime|night\w*|except|only|kabhi|raat|but|sometimes|occasionally|unknown|unsure|previously)\b", query)
    if (without and not qualified and len(re.findall(oxygen, query)) == 1) or (is_followup and query in {"no", "nahi"}):
        return None
    if not re.search(oxygen, query) and query not in {"yes", "haan"}:
        return "Kya customer supplemental oxygen use karta hai?" if urdu else "Does the customer use supplemental oxygen?"
    return ("Ye entry sirf un logon ke liye hai jo oxygen use nahi karte. Is case ki rate class is se confirm nahi hoti. Is plan ki current guide check karein."
            if urdu else "The COPD entry applies only to people who do not use oxygen. I cannot confirm a rate class for this case from that entry. Check the current guide for the exact plan.")

TOPIC_ALIASES = {
    "AFIB": ["atrial fibrillation", "a fib"],
    "ASTHMA": ["dama", "damay", "damaa"],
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
    if campaign_permission(q, chosen or internal or prior_team):
        return ("Is state ke liye team ki sale permission verify nahi hui. Quote dene se pehle exact plan ki availability aur agent ki appointment carrier se confirm karein."
                if urdu else "I can't confirm our team's permission to sell there. Before quoting, verify both the exact plan's availability in that state and the agent's appointment with the carrier.")
    if availability and (chosen or internal or prior_team):
        return ("Team ki sheet mein states ki tasdeeq nahi hai. Exact plan, state aur agent ki appointment current carrier portal se check karein."
                if urdu else "We don't have a confirmed list of states. Before you give a price, check that the company offers this plan in the customer's state and allows you to sell it there.")
    hits = topic_hits(query)
    if not hits and mentions(previous, "copd") and (q in {"no", "nahi", "yes", "haan"} or re.search(r"\b(oxygen|o2)\b", q)):
        hits = topic_hits(previous)
    if not hits and chosen and re.search(r"\b(what about|and for|aur|same|sheet|historical)\b", q):
        hits = topic_hits(previous)
    if any(item["topic"] == "COPD (NO OXYGEN)" for item in hits) and (chosen or internal or historical):
        details = q if re.search(r"\b(copd|oxygen|o2|haan|nahi|yes|no)\b", q) else norm(previous)
        guarded = copd_guard(details, norm(previous), urdu)
        if guarded:
            return guarded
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
            if urdu:
                topic = item.get("topic_ur", topic)
                detail = row.get("plain_ur") or "Is entry ka asaan tarjuma abhi maujood nahi. Team lead se asal shart ki tasdeeq karein."
            else:
                detail = row["plain_en"]
            entries.append(f'{row["carrier"]} ({topic})\n{detail}')
        reminder = ("Customer ko batane se pehle us ke plan aur state ke naye rules check karein."
                    if urdu else "Before you advise the customer, check the latest rules for their plan and state.")
        answer = "\n\n".join([*entries, reminder])
        pages = {row["page"] for _, row in rows}
    page_label = "p." if len(pages) == 1 else "pp."
    page_numbers = ", ".join(str(page) for page in sorted(pages))
    if urdu:
        return f"{answer}\n\nHawala: Team ki purani sheet, safha {page_numbers}."
    return f"{answer}\n\nReference: Team underwriting sheet (archived), {page_label} {page_numbers}."
