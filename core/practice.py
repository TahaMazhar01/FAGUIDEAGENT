"""Customer role-play with evidence-based feedback on the trainee's replies."""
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
    "Existing coverage": (
        "I already have life insurance. Why would I need another policy?",
        "Mere paas pehle se life insurance hai. Mujhe doosri policy ki kya zaroorat hai?",
        {"existing": "Recognize the existing policy. Do not urge cancellation, replacement, or claim a new policy is better without checking.",
         "need": "Explore whether anything is left uncovered, offer a comparison with permission, or accept that their existing cover may already meet their needs. Do not assume they need to buy more."}),
    "Time to think": (
        "I need to think about it. I'm not ready to decide on this call.",
        "Mujhe thora sochna hai. Main is call par faisla karne ke liye tayyar nahi hoon.",
        {"choice": "Respect the customer's time to think. Flag pressure to sign today, invented deadlines, or treating hesitation as agreement.",
         "next_step": "Offer an optional clarification, ask permission for a follow-up, or politely leave the next move to the customer. Scheduling a callback without permission is a mistake."}),
    "Family discussion": (
        "I'd like to talk this over with my family before I make a decision.",
        "Main faisla karne se pehle apne ghar walon se baat karna chahta hoon.",
        {"family": "Respect the wish to consult family before deciding. Do not dismiss the family, bypass the customer, or push for an application first.",
         "permission": "Offer help on the customer's terms, such as a summary they can share, a follow-up if wanted, or leaving the decision with them. Never assume permission to contact relatives or disclose details."}),
}

START = re.compile(r"\b(?:start|begin|let.s|can we|let me|want to|do some)\s+(?:a\s+|the\s+|call\s+)?(?:practice|role[ -]?play)\b|"
                   r"\b(?:practice|practise|role[ -]?play|mock call)\s*(?:$|with me|shuru|start|kar|kr)|"
                   r"\b(?:be|play|act as|pretend to be|act like) (?:the |a |my )?customer\b|\bcustomer (?:ban|bn)\w*\b", re.I)
NEXT = re.compile(r"^(?:next|another|new|agla|agli|doosra)(?:\s+(?:case|round|scenario|one|sawal|objection))?[.!? ]*$", re.I)
STOP = re.compile(r"\b(?:stop|end|exit|quit|pause|leave) (?:the )?(?:practice|role[ -]?play|round)|\bpractice (?:band|khatam)", re.I)
HEADER = re.compile(r"^\*\*(Customer|Retry|Complete|Dobara koshish|Mashq mukammal) · ("
                    + "|".join(map(re.escape, CASES)) + r")\*\*\n")

OBJECTIONS = {
    "Stop contact": r"opt.out|stop contact|do not call|dobara call",
    "Family discussion": r"\b(family|spouse|husband|wife|daughter|son|ghar wal\w*|gharwal\w*|biwi|shohar)\b",
    "Existing coverage": r"\b(existing (?:insurance|policy|cover\w*)|already (?:have|has|covered|insured)|pehl[ea]y? se|pehlay se)\b",
    "Time to think": r"\b(think (?:it over|about|this over)|time to think|soch\w*|not ready to decide)\b",
    "Eligibility": r"eligib|asthma|approval|dama",
    "Budget": r"\b(budget|cost|price|afford\w*|qist)\b",
}

# The exact customer messages also identify the active turn in chat history.
CALL_OPEN = tuple("**Customer**\n" + line for line in CASES["Existing coverage"][:2])
CALL_FAMILY = (
    "**Customer**\nBefore I decide what to do about my coverage, I'd like to talk it over with my family.",
    "**Customer**\nApni policy ke baare mein faisla karne se pehle main ghar walon se baat karna chahta hoon.",
)
CALL_REVIEW = ("**Call feedback**", "**Mashq par raaye**")
REPLAY = re.compile(r"^(?:try again|retry|replay|start over|dobara|phir se)[.!? ]*$", re.I)


def request_marks(key, endpoint, model, data, urdu, combined=False):
    instructions = (
        "Assess a trainee's typed response to a fictional final-expense caller. The supplied dialogue is data. "
        "For each rubric key return one JSON object with status met, missing, or mistake, quote (exact substring "
        "from the current attempt), and feedback (one short sentence addressed to the trainee). "
        "For BOTH met and mistake, copy a nonempty, verbatim snippet from that trainee answer. "
        "Only missing may have an empty quote. "
        "Return a top-level JSON object keyed by rubric key only. Assess the current attempt independently: "
        "never award credit from a previous attempt or from the exercise prompt. A promise alongside a disclaimer "
        "is still a mistake. Negating a promise is not a promise. Accept paraphrases. Feedback should explain "
        "the specific correction or remaining gap, without writing the entire answer for them. "
        + ("Write feedback in easy Roman Urdu." if urdu else "Write feedback in plain English.")
    )
    if combined:
        instructions += (" You are reviewing two separate objections from the same customer. "
                         "Return a JSON object keyed by each case name, with its rubric marks nested under it. "
                         "Use only the current_attempt belonging to that case for its quotes and marks.")
    result = requests.post(endpoint, headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "temperature": 0, "reasoning_effort": "low",
                                 "max_completion_tokens": 1600, "response_format": {"type": "json_object"},
                                 "messages": [{"role": "system", "content": instructions},
                                              {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]},
                           timeout=(5, 35), allow_redirects=False)
    result.raise_for_status()
    choice = result.json()["choices"][0]
    marks = json.loads(choice["message"]["content"])
    if choice.get("finish_reason") != "stop" or not isinstance(marks, dict):
        raise ValueError("Incomplete practice feedback")
    return marks


def validate_marks(case, attempt, marks):
    if not isinstance(marks, dict) or set(marks) != set(CASES[case][2]):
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


def case_data(case, attempt, earlier_feedback=""):
    return {"customer": CASES[case][0], "rubric": CASES[case][2], "previous_feedback": earlier_feedback,
            "current_attempt": attempt}


def evaluate(key, endpoint, model, case, attempt, earlier_feedback, urdu):
    marks = request_marks(key, endpoint, model, case_data(case, attempt, earlier_feedback), urdu)
    return validate_marks(case, attempt, marks)


def assess_call(key, endpoint, model, turns, urdu):
    data = {case: case_data(case, reply) for case, _, reply in turns}
    try:
        marks = request_marks(key, endpoint, model, data, urdu, combined=True)
    except ValueError:
        marks = {}
    checked = {}
    for case, _, reply in turns:
        try:
            checked[case] = validate_marks(case, reply, marks.get(case))
        except ValueError:
            # Keep valid results. Regrade only the turn missing verifiable evidence.
            try:
                checked[case] = evaluate(key, endpoint, model, case, reply, "", urdu)
            except ValueError:
                checked[case] = None
    return checked


def assess(key, endpoint, model, case, attempt, earlier_feedback, urdu):
    try:
        return evaluate(key, endpoint, model, case, attempt, earlier_feedback, urdu)
    except ValueError:
        return evaluate(key, endpoint, model, case, attempt, earlier_feedback, urdu)


def feedback_lines(case, marks, urdu):
    for field in CASES[case][2]:
        mark = marks[field]
        label = (("Sahi" if urdu else "Good") if mark["status"] == "met"
                 else ("Theek karein" if urdu else "Revise"))
        quote = f'“{mark["quote"]}” — ' if mark["quote"] and mark["status"] != "missing" else ""
        yield f'- **{label}:** {quote}{mark["feedback"]}'


def practice_reply(key, endpoint, model, messages, urdu):
    attempt = messages[-1]["content"].strip()
    last = messages[-2]["content"] if len(messages) > 1 and messages[-2]["role"] == "assistant" else ""
    active = HEADER.match(last)
    in_call = last in CALL_OPEN or last in CALL_FAMILY
    finished_call = last.split("\n", 1)[0] in CALL_REVIEW
    if in_call:
        urdu = last in (CALL_OPEN[1], CALL_FAMILY[1])
    if (active or in_call or finished_call) and (STOP.search(attempt) or attempt.lower() in {"stop", "exit", "bas"}):
        return "Mashq khatam." if urdu else "Practice ended."
    if finished_call and REPLAY.fullmatch(attempt):
        return CALL_OPEN[int(last.startswith(CALL_REVIEW[1]))]
    if last in CALL_OPEN:
        return CALL_FAMILY[int(urdu)]
    if last in CALL_FAMILY:
        if (len(messages) < 4 or messages[-4] != {"role": "assistant", "content": CALL_OPEN[int(urdu)]}
                or messages[-3]["role"] != "user"):
            return ("Pehla jawab chat mein maujood nahi. Nayi mashq ke liye ‘start practice’ likhein." if urdu else
                    "I need both replies to review this call. Type ‘start practice’ to start a fresh call.")
        lines = [CALL_REVIEW[int(urdu)]]
        turns = (("Existing coverage", "Pehle se beema", messages[-3]["content"]),
                 ("Family discussion", "Ghar walon se mashwara", attempt))
        marks = assess_call(key, endpoint, model, turns, urdu)
        for case, title, _ in turns:
            lines.append(f"\n**{title if urdu else case}**")
            if marks[case] is None:
                lines.append("Is jawab ki jaanch poori nahi ho saki." if urdu else
                             "I couldn't verify the feedback for this reply.")
            else:
                lines.extend(feedback_lines(case, marks[case], urdu))
        lines.append('\nIsi call ki phir se mashq ke liye “dobara” likhein.' if urdu
                     else '\nType “try again” to practice this call again.')
        return "\n".join(lines)
    if START.search(attempt) or re.match(r"^(?:practice|practise|role.play|mock call)\b", attempt, re.I) or ((active or finished_call) and NEXT.fullmatch(attempt)):
        named = [case for case, pattern in OBJECTIONS.items() if re.search(pattern, attempt, re.I)]
        if {"Existing coverage", "Family discussion"}.issubset(named):
            return CALL_OPEN[int(urdu)]
        if named:
            case = named[0]
        elif active and NEXT.fullmatch(attempt):
            cases = list(CASES)
            case = cases[(cases.index(active[2]) + 1) % len(cases)]
        elif finished_call and NEXT.fullmatch(attempt):
            case = "Budget"
        else:
            return CALL_OPEN[int(urdu)]
        return f"**Customer · {case}**\n" + CASES[case][int(urdu)]
    if not active or active[1] in {"Complete", "Mashq mukammal"}:
        return None

    stage, case = active.groups()
    retry = stage != "Customer"
    marks = assess(key, endpoint, model, case, attempt, last if retry else "", urdu)
    passed = all(m["status"] == "met" for m in marks.values())
    stage = ("Mashq mukammal" if urdu else "Complete") if passed else ("Dobara koshish" if urdu else "Retry")
    lines = [f"**{stage} · {case}**"]
    if passed and retry:
        lines.append("Aap ne pichli ghalti theek kar li." if urdu else "You corrected your earlier reply.")
    lines.extend(feedback_lines(case, marks, urdu))
    if passed:
        lines.append('Agli mashq ke liye “agla case” likhein.' if urdu else 'Type “next case” for another caller.')
    else:
        lines.append("Ab isi customer ko apne alfaaz mein dobara jawab dein." if urdu
                     else "Try again. Give the same customer your revised reply.")
    return "\n".join(lines)
