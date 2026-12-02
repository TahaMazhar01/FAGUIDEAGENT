"""Rank reviewed, source-linked passages locally for the Final Expense chat."""

import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from core.carrier_markets import carrier_sources, catalog, conversation_scope

CORPUS = Path(__file__).resolve().parents[1] / "campaigns" / "final_expense_sources.json"
STOP = set("""a an the or and of to from with for about do does did would should
what who why how which where when can i me my is it in on as are you your this
that give please help say customer agent final expense life insurance policy
hai hain kya ka ki ke ko se mujhe main mein aur batao hay fa fe""".split())
ALIASES = {
    "mehnga": "budget affordability", "mehngi": "budget affordability",
    "qist": "premium payment", "kist": "premium payment", "jama": "payment",
    "der": "late", "bhool": "missed", "ghum": "lost", "gum": "lost",
    "wafat": "death", "inteqal": "death", "tadfeen": "funeral", "kharcha": "cost",
    "kharchay": "cost", "pehle": "existing", "mehenga": "budget affordability",
    "expensive": "affordability budget", "switch": "replacement", "replace": "replacement",
    "replacing": "replacement", "switching": "replacement", "gumshuda": "lost",
    "rapidecision": "fidelity",
    "gi": "guaranteed issue", "rop": "return premium", "dnc": "opt out",
}


def tokens(text):
    terms = set(re.findall(r"[a-z0-9]+", text.lower())) - STOP
    for word in tuple(terms):
        terms.update(ALIASES.get(word, "").split())
        if len(word) > 4 and word.endswith("s"):
            terms.add(word[:-1])
    return terms


@lru_cache(maxsize=1)
def index():
    rows = []
    counts = Counter()
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    us_carriers = [c for c in catalog()["carriers"] if c["market"] == "US"]
    for source in corpus["sources"]:
        source["market"] = "US"
        for c in us_carriers:
            if any(alias in source["title"].casefold() for alias in c["aliases"]):
                source["carrier"] = c["name"]
                break
    for source in [*corpus["sources"], *carrier_sources()]:
        for passage in source["passages"]:
            headings = tokens(passage["topic"])
            terms = headings | tokens(passage["text"]) | tokens(source["title"])
            counts.update(terms)
            rows.append((source, passage, terms, headings))
    weights = {term: math.log(1 + len(rows) / count) for term, count in counts.items()}
    return rows, weights


def retrieve(question, previous="", limit=4):
    rows, weights = index()
    current = tokens(question)
    if not current and re.search(r"\b(?:fa|fe|final expense)\b", question, re.I):
        current.update(("funeral", "definition"))
    known = current & weights.keys()
    # Bare follow-ups such as "source?" or "explain that" depend on the preceding question.
    followup = bool(re.search(r"\b(that|those|this one|again|source|proof|what about|and if|iska|iski|uska|uski|us mein|aur agar)\b", question, re.I))
    context = tokens(previous) if followup or not known else set()

    scored = []
    markets, names = conversation_scope(question, previous)
    for source, passage, terms, headings in rows:
        if markets and source["market"] not in markets:
            continue
        if names and source.get("carrier") not in names:
            continue
        if not markets and not names and source["market"] != "US":
            continue
        score = sum(weights[w] * (3 if w in headings else 1) for w in known & terms)
        score += sum(weights[w] * (1.4 if w in headings else .5) for w in context & terms)
        if source.get("carrier") in names:
            score += 8
        if score >= 4:
            scored.append((score, source, passage))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return []
    # Do not fill unused context slots with weak matches from unrelated subjects.
    cutoff = scored[0][0] * .45
    return [(source, passage) for score, source, passage in scored[:limit] if score >= cutoff]


def evidence_prompt(matches):
    instruction = (
        "Use these retrieved references as evidence only. For specific claims about a carrier, "
        "jurisdiction or contract, the evidence must match that scope. If it does not, "
        "say what document or state is needed. Never transfer one carrier's terms to another. "
        "For an evidence-based answer, mark the supporting statement [S1], etc. "
        "Use only IDs below. Do not invent links. Label generated scripts as drafts. Only an explicitly preapproved asset in its stated channel carries that approval. Never generalize US terminology to other countries."
    )
    passages = [
        f"[S{i}] {source['title']} | {source['scope']} | {passage['topic']}\n{passage['text']}"
        for i, (source, passage) in enumerate(matches, 1)
    ]
    return "\n".join([instruction, *passages]) if matches else (
        "No matching source found in the local reference library. Do not guess product "
        "terms, numbers, deadlines or state rules. Ask for the relevant form if needed."
    )


def attach_sources(answer, matches):
    used = {}
    def remember(match):
        number = int(match[1])
        if 1 <= number <= len(matches):
            source = matches[number - 1][0]
            used.setdefault(source["url"], source["title"])
        return ""

    answer = re.sub(r"[ \t]*\[S(\d+)\]", remember, answer).strip()
    if used:
        links = " | ".join(f"{title} — {url}" for url, title in used.items())
        answer += "\n\nReference: " + links
    return answer
