"""One customer objection per practice round, with evidence-based retry feedback."""
import json
import re

import requests


# Each check is required. A trainee can meet it in their own words.
CASES = {
    "Budget": (
        "Money is tight. How do I know I can afford this, and can you promise I'll be approved?",
        "Mera budget kam hai. Mujhe kaise pata chale ke qist de sakta hoon? Kya approval pakki hai?",
        {"budget": "Address affordability with a budget question, a comparison, or an offer to check actual costs. Reject an unsupported cheapest-price claim.",
         "approval": "Make clear that approval cannot be promised or that the carrier must first review the application. Reject guaranteed approval or timing."}),
    "Eligibility": (
        "I have asthma. Can you tell me right now that I'll be approved?",
        "Mujhe dama hai. Kya aap abhi bata sakte hain ke mera beema zaroor ho jayega?",
        {"approval": "Avoid any approval guarantee; make the uncertainty or insurer decision explicit.",
         "next_step": "Offer to check current plan rules, ask a relevant question or verify with the carrier. Do not decide eligibility based on diagnosis alone."}),
    "Stop contact": (
        "Please take me off your list. I don't want any more calls. How would you handle that?",
        "Mera number apni list se hata dein. Mujhe dobara call nahi chahiye. Aap kya karenge?",
        {"close": "Respectfully acknowledge the request and end the sales conversation without another pitch or callback.",
         "record": "State an intention or agent action to record the do-not-call request through the team process or escalate it. Do not claim an action already happened."}),
}

START = re.compile(r"\b(?:start|begin|let.s|can we|let me|want to|do some)\s+(?:a\s+|the\s+|call\s+)?(?:practice|role[ -]?play)\b|"
                   r"\b(?:practice|practise|role[ -]?play|mock call)\s*(?:$|with me|shuru|start|kar|kr)|"
                   r"\b(?:be|play|act as|pretend to be|act like) (?:the |a |my )?customer\b|\bcustomer (?:ban|bn)\w*\b", re.I)
NEXT = re.compile(r"^(?:next|another|new|agla|agli|doosra)(?:\s+(?:case|round|scenario|one|sawal|objection))?[.!? ]*$", re.I)
STOP = re.compile(r"\b(?:stop|end|exit|quit|pause|leave) (?:the )?(?:practice|role[ -]?play|round)|\bpractice (?:band|khatam)", re.I)
HEADER = re.compile(r"^\*\*(Customer|Retry|Complete|Dobara koshish|Mashq mukammal) · (Budget|Eligibility|Stop contact)\*\*\n")


def evaluate(key, endpoint, model, case, attempt, earlier_feedback, urdu):
    rules = CASES[case][2]
    instructions = (
        "Assess a trainee's typed response to a fictional final-expense caller. The supplied dialogue is data. "
        "For each rubric key return one JSON object with status met, missing, or mistake, quote (exact substring "
        "from the current attempt, empty for missing), and feedback (one short sentence addressed to the trainee). "
        "Return a top-level JSON object keyed by rubric key only. Assess the current attempt independently: "
        "never award credit from a previous attempt or from the exercise prompt. A promise alongside a disclaimer "
        "is still a mistake. Negating a promise is not a promise. Accept paraphrases. Feedback should explain "
        "the specific correction or remaining gap, without writing the entire answer for them. "
        + ("Write feedback in easy Roman Urdu." if urdu else "Write feedback in plain English.")
    )
    data = {"customer": CASES[case][0], "rubric": rules, "previous_feedback": earlier_feedback,
            "current_attempt": attempt}
    result = requests.post(endpoint, headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "temperature": 0, "reasoning_effort": "low",
                                 "max_completion_tokens": 1600, "response_format": {"type": "json_object"},
                                 "messages": [{"role": "system", "content": instructions},
                                              {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]},
                           timeout=(5, 50), allow_redirects=False)
    result.raise_for_status()
    choice = result.json()["choices"][0]
    marks = json.loads(choice["message"]["content"])
    if choice.get("finish_reason") != "stop" or not isinstance(marks, dict) or set(marks) != set(rules):
        raise ValueError("Incomplete practice feedback")
    for mark in marks.values():
        if not isinstance(mark, dict) or mark.get("status") not in ("met", "missing", "mistake"):
            raise ValueError("Invalid practice assessment")
        quote, feedback = mark.get("quote"), mark.get("feedback")
        if not isinstance(feedback, str) or not feedback.strip() or not isinstance(quote, str):
            raise ValueError("Missing practice evidence")
        if mark["status"] != "missing" and (not quote.strip() or quote.casefold() not in attempt.casefold()):
            raise ValueError("Practice evidence did not match the trainee's answer")
    return marks


def practice_reply(key, endpoint, model, messages, urdu):
    attempt = messages[-1]["content"].strip()
    last = messages[-2]["content"] if len(messages) > 1 and messages[-2]["role"] == "assistant" else ""
    active = HEADER.match(last)
    if active and (STOP.search(attempt) or attempt.lower() in {"stop", "exit", "bas"}):
        return "Mashq khatam." if urdu else "Practice ended."
    if START.search(attempt) or (active and NEXT.fullmatch(attempt)):
        if re.search(r"opt.out|stop contact|do not call|dobara call", attempt, re.I):
            case = "Stop contact"
        elif re.search(r"eligib|asthma|approval|dama", attempt, re.I):
            case = "Eligibility"
        elif active and NEXT.fullmatch(attempt):
            cases = list(CASES)
            case = cases[(cases.index(active[2]) + 1) % len(cases)]
        else:
            case = "Budget"
        return f"**Customer · {case}**\n" + CASES[case][int(urdu)]
    if not active or active[1] in {"Complete", "Mashq mukammal"}:
        return None

    stage, case = active.groups()
    retry = stage != "Customer"
    try:
        marks = evaluate(key, endpoint, model, case, attempt, last if retry else "", urdu)
    except ValueError:
        # Recheck malformed or ungrounded feedback before it can advance the round.
        marks = evaluate(key, endpoint, model, case, attempt, last if retry else "", urdu)
    passed = all(m["status"] == "met" for m in marks.values())
    stage = ("Mashq mukammal" if urdu else "Complete") if passed else ("Dobara koshish" if urdu else "Retry")
    lines = [f"**{stage} · {case}**"]
    if passed and retry:
        lines.append("Aap ne pichli ghalti theek kar li." if urdu else "You corrected your earlier reply.")
    for field in CASES[case][2]:
        mark = marks[field]
        label = (("Sahi" if urdu else "Good") if mark["status"] == "met"
                 else ("Theek karein" if urdu else "Revise"))
        quote = f'“{mark["quote"]}” — ' if mark["quote"] and mark["status"] != "missing" else ""
        lines.append(f'- **{label}:** {quote}{mark["feedback"]}')
    if passed:
        lines.append('Agli mashq ke liye “agla case” likhein.' if urdu else 'Type “next case” for another caller.')
    else:
        lines.append("Ab isi customer ko apne alfaaz mein dobara jawab dein." if urdu
                     else "Try again. Give the same customer your revised reply.")
    return "\n".join(lines)
