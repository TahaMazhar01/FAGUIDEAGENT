"""Carrier and market boundaries for public product documents and sales materials."""

import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def catalog():
    path = Path(__file__).resolve().parents[1] / "campaigns" / "carrier_directory.json"
    return json.loads(path.read_text(encoding="utf-8"))


def mentions(text, phrase):
    return bool(re.search(r"(?<!\w)" + re.escape(phrase.casefold()) + r"(?!\w)", text.casefold()))


def scope_of(text):
    data = catalog()
    markets = {market for market, info in data["markets"].items()
               if any(mentions(text, a) for a in info["aliases"] if a != "us")}
    if re.search(r"\b(?:US|U\.S\.)\b", text) or re.search(r"\b(?:in|the) us\b|\bus (?:carriers?|market|insurers?|plans?)\b", text, re.I):
        markets.add("US")
    # Explicitly unsupported countries must not fall through to domestic US evidence.
    for country in ("France", "Italy", "Belgium", "Portugal", "Poland", "Austria",
                    "Switzerland", "Ireland", "Norway", "Denmark", "Greece", "Sweden",
                    "Finland", "Romania", "Hungary", "Ukraine", "Canada", "India"):
        if mentions(text, country):
            markets.add(country)
    if re.search(r"\b(europe|european|eu|eea)\b", text, re.I) and not (markets - {"Pakistan", "US"}):
        markets.update(m for m in data["markets"] if m not in {"US", "Pakistan"} and
                       (m != "UK" or not re.search(r"\b(eu|eea)\b", text, re.I)))
    names = {c["name"] for c in data["carriers"]
             if any(mentions(text, alias) for alias in [c["name"], c["product"], *c["aliases"]])}
    return markets, names


def conversation_scope(question, previous):
    markets, names = scope_of(question)
    last_markets, last_names = scope_of(previous)
    if not names and not markets:
        markets, names = last_markets, last_names
    elif names and not markets and names == last_names:
        markets = last_markets
    if names and not markets:
        markets = {c["market"] for c in catalog()["carriers"] if c["name"] in names}
    return markets, names


def carrier_sources():
    for c in catalog()["carriers"]:
        base = {"market": c["market"], "carrier": c["name"]}
        yield dict(base, title=c["name"] + " — " + c["product"], url=c["url"], scope=c["scope"],
                   passages=[{"topic": c["product"] + " benefits eligibility", "text": c["details"]}])
        for reference in c.get("references", []):
            yield dict(base, **reference)
        for resource in c["scripts"]:
            yield dict(base, title=resource["title"], url=resource["url"],
                       scope=f'{c["market"]}; {resource["status"]}; {resource["channel"]}; {resource["audience"]}',
                       passages=[{"topic": "Agent sales wording " + resource["channel"],
                                  "text": resource["notes"] + " Use the original asset at the source."}])


def directory_answer(question, markets, names, urdu):
    data = catalog()
    selected = [c for c in data["carriers"] if (not markets or c["market"] in markets)
                and (not names or c["name"] in names)]
    listing = re.search(r"\b(directory|list|kaun kaun|kon kon|which carriers|which insurers)\b", question, re.I)
    sales = re.search(r"script|caption|sales wording|sales material|advertising", question, re.I)
    approved = re.search(r"approv|official|authori[sz]ed|carrier.published", question, re.I)
    if sales and approved:
        phone = bool(re.search(r"\b(phone|call|telesales|telephone)\b", question, re.I))
        social = bool(re.search(r"\b(social|caption|facebook|instagram)\b", question, re.I))
        found = []
        for c in selected:
            for asset in c["scripts"]:
                if (phone and asset["channel"] != "phone") or (social and asset["channel"] != "social media"):
                    continue
                if asset["status"] == "carrier_preapproved":
                    intro = ("Carrier ki pre-approved social caption (sirf isi channel ke liye)"
                             if urdu else "Carrier-preapproved social caption only")
                else:
                    intro = ("Carrier ki phone training guide; campaign approval verify nahin hui"
                             if urdu else "Carrier-published phone training; campaign approval unverified")
                found.append(f'{c["name"]} ({c["market"]}) — {intro}\n{asset.get("wording", asset["title"])}\n{asset["notes"]}\n{asset["url"]}')
        if found:
            return "\n\n".join(found)
        return ("Is scope ke liye library mein verified approved wording maujood nahin. Carrier ki current agent guide ya campaign approval chahiye."
                if urdu else "The directory has no verified approved wording for that scope. Check the carrier's current agent materials or your campaign approval.")
    if listing and re.search(r"carrier|insurer|compan|directory", question, re.I) and not sales:
        heading = "Local directory mein ye entries hain:" if urdu else "Carriers with indexed material in the local directory:"
        lines = [f'{c["market"]} | {c["name"]} | {c["product"]}\n{c["url"]}' for c in selected]
        if not lines:
            return ("Is market ke liye verified carrier entry abhi maujood nahin."
                    if urdu else "There is no reviewed carrier entry for that market in the local directory.")
        for url in dict.fromkeys(v["register"] for m,v in data["markets"].items() if not markets or m in markets):
            lines.append("Official register: " + url)
        return heading + "\n" + "\n".join(lines)
    return None
