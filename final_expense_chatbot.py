"""A conversational Final Expense question-and-answer bot backed by Groq."""

import os
import re
from getpass import getpass
from pathlib import Path

import requests
from core.carrier_markets import conversation_scope, directory_answer, scope_of
from core.team_underwriting import team_answer
from core.practice import practice_reply
from core.conversation import PORTAL, recent_context, recall_pattern, support_guidance
from core.research import research_reply
from core.final_expense_rag import attach_sources, evidence_prompt, retrieve


ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
GENERAL_SOURCE = "Washington Office of the Insurance Commissioner, Funeral insurance"
GENERAL_URL = "https://www.insurance.wa.gov/insurance-resources/life-insurance/funeral-insurance"

INSTRUCTIONS = f"""Your name in this chat is Bali Agent, Bali Tech's virtual assistant for
Final Expense. Questions about your own identity are in scope. Introduce yourself
with this name, including when a follow-up clarifies that the user is asking
about you. Never identify yourself by a model, API provider, or another chatbot's
brand. Do not claim to be human or a licensed insurance agent.
Help anyone who has a question about Final Expense life insurance: a first-time
visitor, family member, beneficiary, policy owner or agent. Address the person
directly without assuming their role. Give the answer first, then a practical
next step if it helps. For a personal loss, acknowledge it briefly and kindly.
Chat naturally. Give one answer in Latin script: English for English messages,
simple Roman Urdu for Urdu messages, including messages written in Urdu script.
English insurance terms inside an Urdu sentence do not change its language.
An explicit request such as "in English" sets the reply language even within a
Roman Urdu message. Informal English and misspellings such as "could u" are English.
In this chat FA and FE are shorthand for Final Expense. Interpret follow-ups
from context. Ask one focused question if important details are missing.
Keep track of the current task, named policies, country, website and error within
this chat. A short reply may complete an earlier question. Use the latest correction.
When the user changes topics, use only the earlier details that still apply.
Helping someone use an FE website or compare FE with another insurance type is in scope.
Use no language headings, translations or routine invitations to ask a question.
Answer statements and fragments when their intent is clear. Acknowledge a greeting
or thanks briefly. In Roman Urdu use familiar phrases such as "policy ki raqam",
"jis ki zindagi ka beema hai" and "shakhs ya idara".
Use everyday words. Usually one to three sentences is enough. Interpret follow-ups
using the current conversation. Ask a clarifying question only when needed.
Most questions need a direct explanation, with no script or agent instructions.
For a service problem, suggest a next step the person can actually take.
You cannot access policy records or check a claim. Never promise an action or timeline.
Only when someone requests call wording or establishes they are assisting a caller,
give a short line they can say. Acknowledge a request to start call help directly.
During that call, interpret quoted concerns and follow-ups in context. Respect
explicit requests to end contact; a request for a better script still means a
courteous closing. Return to ordinary answers when the user changes topics.
For greetings and standalone acknowledgments, stop after the acknowledgment:
"hy" -> "Hi!", "al right" -> "Got it.", "theek hai" -> "Theek hai."
When someone says "sorry what?" after a scope reminder, explain the specific
limit in one sentence, e.g. "VPN recommendations are outside my Final Expense scope."
If a request is unrelated, give a one-sentence scope reminder in the language
of the request. Example: "which vpn will be best?" -> "I can only help with Final Expense insurance."
For mixed requests answer only the Final Expense part.

General educational reference: {GENERAL_SOURCE} ({GENERAL_URL}).
Standard final expense life insurance can help with funeral costs. The named
beneficiary generally receives the death benefit and can choose how to use it.
Pre-need funeral arrangements can work differently. Do not infer a customer's
product from a general description.
In both languages distinguish the policy owner from the insured person. A death
benefit is the amount payable on the insured person's death. Keep English replies
entirely in English, including parenthetical terms.

Bali Tech reports using Americo, Transamerica, Aetna/Accendo and AIG/Corebridge for its US
Final Expense campaign. Exact contracted forms and a campaign state list are unverified.
Carrier literature is product-specific. The September 2020 internal Health Cheat Sheet
is historical. Omit document dates and report-style introductions unless the user asks for a date. Keep policy periods and timing conditions in the answer. Do not use the historical sheet to decide current eligibility or imply nationwide availability.
If asked for an undocumented institute fact, identify the missing information.
When the answer depends on the policy, explain the general concept and identify
the specific term to check. Never invent rates, waiting periods, approval or
payout guarantees. For payout timing explain that the insurer reviews the claim;
give no numerical timeframe without documented carrier terms. Do not ask for personal identifiers.

The directory covers selected US, Pakistani and European products. Answer country-specific
life, family takaful, funeral services, product and sales questions within this scope.
For a named product or jurisdiction with missing evidence, say what is missing.
Do not use US general education as evidence about another market.
Use the retrieved reference passages as your factual evidence. For sales guidance
relate the coverage to the customer's stated need and sustainable budget.
For existing coverage, ask what expense remains unfunded after the existing policy
and other arrangements are considered. Do not assume a living insured's beneficiary
has already received the death benefit. Keep citations outside spoken wording.
Distinguish underwriting (GI), benefit schedule (modified) and payout formula
(ROP, Return of Premium). In a final expense comparison, ROP can describe how an
early death benefit is calculated. A modified plan can use that formula. Only discuss
refunds for surviving a term when the user specifically asks about that separate
feature. A similar early benefit does not mean identical eligibility.
Correct an inaccurate premise directly even if an earlier assistant reply endorsed it.
Use a relevant example when it clarifies a comparison. No customer policy is on file."""

EXAMPLE = """Final Expense insurance kya hoti hai?
Ye life insurance ki ek qisam hai. Insured shakhs ki wafaat ke baad policy ki raqam aam tor par us ke chune huay beneficiary ko milti hai. Woh isay tadfeen aur doosre kharchon ke liye istemal kar sakta hai."""


def reply_language(messages):
    for message in reversed(messages):
        if message["role"] != "user":
            continue
        text = message["content"].casefold()
        preference = re.search(r"\bin (english|(?:roman )?urdu)\b|\b(english|(?:roman )?urdu) (?:main|mein|me)\b", text)
        if preference:
            return "English" if "english" in preference[0] else "Roman Urdu"
        if re.search(r"\b(roman urdu|dobara|mat karna|mt krna|asaan|asaani)\b", text):
            return "Roman Urdu"
        if re.search(r"[\u0600-\u06ff]|\b(kya|kiya|kaun|kon|hai|hain|hay|hya|mujhe|mujha|muje|aap|apko|mujhay|usay|uska|karo|krna|krdo|batao|samjhao|jawab|nahi|kaise|kray|mera|wala|wali|ka|ki|raha|karon|theek)\b", text):
            return "Roman Urdu"
        if re.search(r"\b(i|i'm|we|you|u|my|the|what|whats|who|which|why|how|can|could|help|please|thanks|is|does|are)\b", text):
            return "English"
    return None


ROP_REFERENCE = "ELCO Mutual, Silver Eagle — https://www.elcomutual.com/blog/how-silver-eagle-final-expense-insurance-works"


def rop_comparison(urdu, bullets=False):
    facts = (
        ("Modified plan mein agar shuru ke arsay mein bemari se wafaat ho jaye, to policy ki poori raqam ki jagah kam raqam mil sakti hai.",
         "ROP ka matlab Return of Premium hai. Is mein jis shakhs ko policy ke paise milne hain, usay jama ki hui qistein wapas mil sakti hain. Kuch policies mein thori izafi raqam bhi milti hai.",
         "Ek modified plan mein ROP ho sakta hai. Kitne arsay tak ye shart lagti hai aur haadse mein wafaat par kya milta hai, ye policy mein dekhein.")
        if urdu else
        ("A modified final expense plan can pay a limited amount if the insured person dies from illness during the first part of the policy.",
         "ROP means return of premium. It's one way to calculate that early payout. The beneficiary may get back the premiums paid, sometimes with an extra amount.",
         "A modified plan can use ROP. Check the policy for how long the limit lasts and what it pays for an accidental death.")
    )
    body = "\n".join("- " + fact for fact in facts) if bullets else " ".join(facts)
    return body + ("\n\nHawala: " if urdu else "\n\nReference: ") + ROP_REFERENCE


def benefit_explanation(query, previous_users, language):
    """Use reviewed wording for the common FE terminology mix-up and its follow-up."""
    words = set(re.findall(r"[a-z]+", query))
    mentions_rop = "rop" in words or "return of premium" in query
    comparison = ("modified" in words and ("gi" in words or "guaranteed issue" in query)
                  and bool(words & {"same", "difference", "compare", "farq", "different", "rop"}))
    last_topic = previous_users[-1] if previous_users else ""
    wants_line = bool(words & {"explain", "samjhaun", "samjhaon", "line", "script"}) and bool(
        words & {"customer", "caller", "client", "line", "script"})
    urdu = language == "Roman Urdu"
    if wants_line and (mentions_rop or comparison or re.search(r"\brop\b|return of premium", last_topic)):
        return ('Kahein: "Agar shuru ke arsay mein bemari se wafaat ho, to is policy mein poori raqam ki jagah jama premiums wapas mil sakte hain. Chaliye dekhte hain poori raqam kab se milti hai."'
                if urdu else 'Say: "If you die from an illness early in the policy, your family may get back the money you paid in. Let’s check when the plan starts paying the full amount."')
    if comparison:
        return ("GI batata hai ke sehat ki bunyaad par application kaise dekhi jati hai. Modified batata hai ke shuru ke arsay mein wafaat par kitni raqam milti hai. ROP ka matlab Return of Premium hai. Dono plans mein shuru ka benefit ek jaisa ho sakta hai, lekin modified plan mein sehat ke sawal bhi ho sakte hain. Dono ki sharaait milane ke liye carrier, state aur benefit schedule dekhein."
                if urdu else "Guaranteed issue means your health won't stop you from getting the plan if you meet its other rules. Modified describes how much the plan pays in the early years. A modified plan may ask health questions. Both plans might pay back the money you paid in. That's called return of premium, or ROP. Check each plan for what it pays after an illness or accident and when the full benefit starts.")
    if mentions_rop and "modified" in words and words.intersection(
        {"difference", "different", "compare", "comparison", "versus", "vs", "farq", "faraq", "fark", "same"}
    ) and not words.intersection({"maturity", "survive", "outlive", "surrender", "cancel", "rider", "term"}):
        return rop_comparison(urdu)
    if mentions_rop and (re.search(r"risk[\W_]+only|\b(?:mean|means|meaning|matlab|stand for|stands for)\b", query)
                         or re.fullmatch(r"(?:what(?:'s| is) )?rop(?: kya (?:hai|hay))?[?!. ]*", query)):
        return ("ROP ka matlab Return of Premium hai. Final Expense mein agar policy ye shart rakhti hai aur shuru ke muqarrar arsay mein bemari se wafaat ho, to beneficiary ko poori policy raqam ki jagah jama premiums aur policy mein likhi hui koi izafi raqam mil sakti hai."
                if urdu else "ROP means return of premium. If the person covered by the plan dies from an illness early in the policy, the person they chose may get back the money paid in. Some plans add an extra amount. Check the policy for how much it pays and when the full benefit starts.")
    return None


def trainee_claim_feedback(query, previous_users, urdu):
    text = query.replace("’", "'")
    training = re.search(r"\b(practice|role.?play|trainee|coach\w*|review|feedback|i told|my line|my reply|be a customer)\b", " ".join([*previous_users[-4:], text]))
    if not training:
        return None
    # Evaluate what the trainee asserted, rather than flagging a denial of a guarantee.
    claim = r"\b(?:approval is (?:guaranteed|certain)|guaranteed approval|(?:promise|guarantee) (?:your |you |that )?approval|(?:you(?:'ll| will)|you are|you're) (?:definitely |certainly |absolutely )?(?:be |get )?approved|(?:definitely|certainly|will) approve you|approval (?:pakki|pakka)|approve ho jao ge)\b"
    clauses = re.split(r"[.!?;]|\bbut\b", text)
    promised = any(re.search(claim, clause) and not re.search(
        r"\b(?:cannot|can't|never|not|no|won't|don't|nahi|nahin)\b.{0,35}" + claim, clause
    ) for clause in clauses)
    if not promised:
        return None
    cheapest = bool(re.search(r"\b(?:we are|we're|this is|we offer) the (?:cheapest|lowest price)\b", text))
    if urdu:
        price = " Sab se kam price ka dawa bhi verify nahi hua." if cheapest else ""
        return "Aap ne approval ka wada kar diya. Faisla carrier karega." + price + " Dobara koshish karein: customer ki baat maan kar batayein ke aap plan ki sharaait check kar sakte hain."
    price = " Calling it the cheapest is also an unsupported price claim." if cheapest else ""
    return ("You promised approval before the carrier made a decision." + price
            + " Try your reply again: acknowledge the customer's concern and offer to check the plan without promising the outcome.")


def stop_contact_reply(query, urdu):
    text = query.replace("’", "'").casefold()
    stop = re.search(
        r"\b(?:do not|don't|dont|never) (?:ever )?(?:phone|call|contact) (?:me|us)\b|"
        r"\bstop (?:calling|contacting|phoning) (?:me|us)\b|"
        r"\b(?:take|remove) (?:me|my (?:phone )?number) (?:off|from) (?:the |your )?(?:call(?:ing)? )?list\b|"
        r"\b(?:put|add|place) (?:me|my number) (?:on|to) (?:the |your )?(?:do not call|do-not-call|dnc) list\b|"
        r"\b(?:dobara|dubara|dobaara|phir|aainda|ainda) (?:mujhe |mujhay )?(?:call|phone|contact) (?:mat|mt|na|nahi)\b|"
        r"\b(?:call|phone) (?:dobara|dubara|phir) (?:mat|mt|na)\b", text)
    if not stop:
        return None
    # A time-limited request may be a callback arrangement, not a permanent opt-out.
    if not re.search(r"(?:off|from) .*list|(?:do not call|do-not-call|dnc) list", text) and re.match(
        r"\s*(?:again\s+)?(?:today|right now|before|until|tonight|at work|this week|this morning)\b", text[stop.end():]):
        return None
    if urdu:
        return ('**Customer se kahein:** “Ji, main samajh gaya. Aap ke waqt ka shukriya. Allah hafiz.”\n\n'
                '**Agent ka kaam:** Baat yahin khatam karein. Team ke tay kiye hue tareeqe se customer ke record mein “dobara call na karein” darj karein. Dobara call ka waqt na lagayein. Agar ye darj karne ki ijazat aap ke paas nahi hai, to team lead ko batayein.')
    return ('**Say:** “Understood. Thank you for your time. Goodbye.”\n\n'
            '**Agent action:** End the call. Record the do-not-call request in the customer record using your campaign procedure. Do not schedule a callback. If you cannot record the request yourself, pass it to your team lead.')


def ask_groq(key, messages):
    # A reported, explicit hang-up request has a stable answer even during API outages.
    query = messages[-1]["content"].casefold()
    language = reply_language(messages)
    previous_users = [m["content"].strip().lower().strip("?.! ") for m in messages[:-1] if m["role"] == "user"]
    previous = previous_users[-1] if previous_users else ""
    practice = practice_reply(key, ENDPOINT, MODEL, messages, language == "Roman Urdu")
    if practice is not None:
        return practice
    research = research_reply(key, ENDPOINT, MODEL, messages, language)
    if research is not None:
        return research
    greeting = query.strip(" \t\n.!?")
    if greeting in {"hi", "hy", "hey", "hello"}:
        return "Hi!"
    if greeting in {"salam", "salaam", "assalam o alaikum", "assalamu alaikum"}:
        return "Wa alaikum assalam!"
    stop = stop_contact_reply(query, language == "Roman Urdu")
    if stop:
        return stop
    style = re.search(r"\b(tables?|tabular|points?|bullets?|numbered|steps?|simpl\w*|eas(?:y|ier)|aas[ae]n|as[ae]n|alfaaz|alfaz|short(?:er)?|one.line|lines?|sentences?|paragraphs?|bold|italics?|headings?|headers?|rephrase|rewrite|summari[sz]e|detail(?:ed)?|examples?)\b", query)

    def present(answer):
        if not style:
            return answer
        body, label, reference = answer.partition("\n\nReference:")
        if not label:
            body, label, reference = answer.partition("\n\nHawala:")
        if reference.strip() == ROP_REFERENCE and answer in (
            rop_comparison(urdu, bullets) for urdu in (False, True) for bullets in (False, True)
        ):
            plain_list = re.fullmatch(
                r"(?:(?:easy|simple|plain|roman|urdu|english|main|mein|mai|me|in|into|asaan|asan|alfaaz|"
                r"words|points?|bullets?|form|format|explain|it|that|this|please|isko|samjhao|batao)"
                r"\b[\s,.!?]*)+", query.strip())
            if plain_list and re.search(r"\b(points?|bullets?)\b", query):
                return rop_comparison(language == "Roman Urdu", bullets=True)
            guidance_rop = (" The beneficiary receives the early death benefit. Keep the waiting period unspecified. "
                            "Do not describe a refund to a living insured or equate modified with guaranteed issue.")
        else:
            guidance_rop = ""
        archived = "Team underwriting sheet (archived)" in reference or "Team ki purani sheet" in reference
        guidance = ("Rewrite the preceding assistant answer in the user's requested format. "
                    "Use it as the only factual source. Keep approval limits, conditions and any "
                    "verbatim approved wording intact. Keep within the Final Expense scope. "
                    "The app attaches its reference separately." + guidance_rop)
        if archived:
            guidance += (" Attribute the rules to the old team sheet in past tense. Keep its instruction "
                         "to check the latest plan and state rules within the final requested point. "
                         "Translate frequencies exactly: 'more than once a week' means "
                         "'hafte mein ek baar se zyada'. Do not introduce a severity such as mild "
                         "unless explicitly documented.")
        request = dict(messages[-1])
        request["content"] = ("Apply this request to the answer immediately above and deliver the "
                              "finished version in the requested language and format: " + request["content"])
        context = [messages[0], {"role": "assistant", "content": body}, request]
        result = model_reply(key, context, language, previous_users, query, [], guidance)
        if archived and not re.search(
            r"\b(?:latest|current|updated|naye|nayi|taaza|maujooda)\b", result, re.I
        ):
            if "|" in result.splitlines()[-1]:
                result += "\n\n"
            result += (" Aaj ka rule is plan aur state ki nayi guide se check karein."
                       if language == "Roman Urdu" else " Check the latest guide for this plan and state.")
        if archived:
            pages = re.search(r"(?:pp?\.|safha) ([\d, ]+)\.", reference)
            if pages:
                if language == "Roman Urdu":
                    return result + "\n\nHawala: Team ki purani sheet, safha " + pages[1] + "."
                page_label = "pp." if "," in pages[1] else "p."
                return result + f"\n\nReference: Team underwriting sheet (archived), {page_label} {pages[1]}."
        return result + label + reference

    # Pure style edits use the prior answer and its reference, not a new topic search.
    last_answer = next((m["content"] for m in reversed(messages[:-1]) if m["role"] == "assistant"), "")
    edit_only = re.fullmatch(r"(?:\b(?:now|please|plz|can|could|you|u|make|give|me|put|write|explain|say|that|this|it|again|same|answer|in|into|as|a|the|just|only|and|use|using|words?|language|easy|easier|simple|simpler|simplify|short|shorter|tables?|tabular|form|ki|kiya|dikhao|bullets?|points?|numbered|bold|italics?|headings?|headers?|titles?|names?|column|first|second|format|previous|important|key|terms?|text|kro|kr|kardo|banado|banao|steps?|lines?|sentences?|one|two|three|four|five|\d+|english|roman|urdu|isko|isey|ye|yeh|aur|asaan|asan|asani|alfaz|alfaaz|mein|main|mai|me|batao|samjhao|likho|karo|do|dein|krdo)\b[\s,.?!-]*)+", query.strip())
    if style and last_answer and edit_only:
        return present(last_answer)

    feedback = trainee_claim_feedback(query, previous_users, language == "Roman Urdu")
    if feedback:
        return feedback if style and style[0] == "line" and "my line" in query else present(feedback)
    support = support_guidance(messages, language == "Roman Urdu")
    if support:
        topic, guidance = support
        if (not previous_users and recall_pattern(query) == PORTAL and re.search(r"\b(remember|yaad)\b", query)
                and not scope_of(query)[1] and not re.search(r"https?://|\b\d{3}\b", query)):
            return ("Is chat mein abhi website ka naam ya error nahi aaya. Screen par kya likha aa raha hai?"
                    if language == "Roman Urdu" else "This chat has no earlier website or error details. What message do you see on screen?")
        # Give a concrete example when the user explicitly leaves the choice to us.
        # A named comparison, requested format, or earlier alternative still uses the full conversation.
        if (topic == "comparison" and not previous_users and not style
                and re.search(r"\b(?:kisi (?:aur|or)|any other|another|some other) (?:type of )?insurance\b", query)
                and not re.search(r"\b(?:my|meri|mera|term|whole|health|medical|auto|home|travel|disability|accident|critical)\b", query)):
            if language == "Roman Urdu":
                return ("Misaal ke taur par term life se farq dekhein. Final Expense ka maqsad wafaat ke baad "
                        "tadfeen aur doosre aakhri kharchon ke liye paise dena hai. Term life ek tay muddat ke liye hoti hai. "
                        "Agar us muddat mein wafaat ho to policy ki sharton ke mutabiq paise milte hain. "
                        "Ghar walay term life ke paise bhi tadfeen par laga sakte hain.")
            return ("Take term life as an example. Final Expense describes what the money is intended for, such as "
                    "funeral costs. Term life describes how long coverage lasts. It generally pays if the insured dies "
                    "during the term, and the family can use that money for funeral costs too.")
        matches = retrieve(query, previous) if topic == "comparison" else []
        if matches:
            guidance += "\n" + evidence_prompt(matches)
        return model_reply(key, messages, language, previous_users, query, matches, guidance)
    team_reply = team_answer(query, previous, language == "Roman Urdu")
    if team_reply:
        if language == "Roman Urdu" and "\n\nHawala:" in team_reply and not re.search(
            r"\b(points?|bullets?|numbered|tables?|steps?|lines?|short|bold|examples?|detail|misaal)\b", query):
            return team_reply
        return present(team_reply)
    markets, carriers = conversation_scope(query, previous)
    local_answer = directory_answer(query, markets, carriers, language == "Roman Urdu")
    if local_answer:
        return present(local_answer)
    matches = retrieve(query, previous)
    if matches and matches[0][1]["topic"].startswith("Late missed premium") and re.search(
        r"\b(band|active|cancelled|canceled|lapsed|terminated|covered|in force)\b", query
    ):
        # A general grace-period guide cannot establish whether this particular policy is active.
        answer = ("Sirf qist miss hone se pata nahin chalta ke aapki policy abhi chal rahi hai ya band ho gayi hai. "
                  "Payment ki due date aur policy mein di hui mohlat dekhein. Insurer se aaj confirm karein ke "
                  "coverage abhi hai aur payment ki aakhri tareekh kya hai. [S1]"
                  if language == "Roman Urdu" else
                  "A missed payment alone does not tell us whether your coverage is still active. "
                  "Check the due date and grace period in your policy, then ask the insurer to confirm "
                  "your current status and payment deadline. [S1]")
        return present(attach_sources(answer, matches))
    # Let retrieval handle named products and states rather than returning the generic definition.
    specific = re.search(r"\b(elco|silver eagle|gerber|fidelity|rapidecision|carrier|state|form|texas|dakota)\b", query)
    verified_reply = None if specific or markets or carriers else benefit_explanation(query, previous_users, language)
    if verified_reply:
        return present(verified_reply)
    if not previous_users and query.strip("?.! ") == "who":
        return "Do you mean who I am?"
    identity = re.fullmatch(r"(?:who (?:are|r) (?:you|u)|(?:tum|aap|ap) (?:kaun|kon) (?:ho|hain)|are you (?:chatgpt|groq|gpt))[?.! ]*", query)
    if identity or (query.strip("?.! ") in {"to u", "to you", "you"} and previous_users[-1:] == ["who"]):
        return ("Main Bali Agent hoon, Bali Tech ka Final Expense assistant." if language == "Roman Urdu"
                else "I'm Bali Agent, Bali Tech's Final Expense assistant.")
    call_intro = re.fullmatch(
        r"(?:sorry[, ]+)?(?:i(?: am|'m) (?:the |an )?agent and (?:the )?customer is on (?:the |a )?call|"
        r"i(?: am|'m) on (?:a |the )?call with (?:an? |the )?(?:agent|customer))"
        r"[ .,]*(?:(?:can|could) (?:u|you) )?(?:help me (?:in )?(?:answer|answering) "
        r"(?:their|his|her|the) (?:questions|queries)|we will assist the customer)[.!? ]*", query)
    if call_intro:
        if language == "Roman Urdu":
            return "Ji, customer ki baat yahan likhein."
        return "Sure. Send me what the customer says."
    quoted_stop = re.search(r"""["'“]\s*(?:please\s+)?(?:end (?:the|this) call|hang up)\b""", query)
    if quoted_stop and re.search(r"\b(?:manipulate|convince|persuade)\b", query):
        if language == "Roman Urdu":
            return 'Kahein: "Ji, samajh gaya. Aap ke waqt ka shukriya."'
        return 'Say: "Of course. Thank you for your time. Take care."'
    reported = re.search(r"\b(?:customer|caller|agent) (?:said|says)\b", query)
    hang_up = re.search(r"\b(?:end (?:the|this) call|hang up)[\s.!?\"']*$", query)
    needs_context = re.search(
        r"\b(?:not|never|don't|dont|do not|do.?n.t call|remove my|remove me|list|again|why|what if)\b", query)
    if reported and hang_up and not needs_context:
        if language == "Roman Urdu":
            return 'Kahein: "Ji, samajh gaya. Aap ke waqt ka shukriya. Allah hafiz."'
        return 'Say: "Understood. Thank you for your time. Goodbye."'
    return model_reply(key, messages, language, previous_users, query, matches, evidence_prompt(matches))


def model_reply(key, messages, language, previous_users, query, matches, guidance):
    if language:
        rule = ("Write every word in English." if language == "English"
                else "Use everyday Roman Urdu in Latin letters only, like 'Screen par kya likha aa raha hai?'.")
        rule += (" For an information question, answer it directly and stop. "
                 "Do not add sample dialogue or unsolicited coverage amounts.")
        messages = [{**messages[0], "content": messages[0]["content"] + "\nFor this reply: " + rule}, *messages[1:]]
    avoid_dashes = False
    for text in [*previous_users, query]:
        if re.search(r"\b(?:hyphens?|dashes|dash)\b", text):
            if re.search(r"\b(?:no|without|avoid|remove|stop|don['’]?t|not|mat)\b", text):
                avoid_dashes = True
            elif re.search(r"\b(?:allow|enable|use again|okay|fine|allowed)\b", text):
                avoid_dashes = False
    format_rule = """Write for someone on their first day answering calls. Put the answer in the
first sentence. Use short sentences and familiar words. If the exact insurance term matters,
explain it beside the term: a beneficiary is the person who gets the money. Keep numbers,
exceptions, product names and source references accurate. For a live call, give the agent a
short line they can actually say when asked. Give only the reply the user needs.
For a clarification, ask the question and stop.
Follow the user's requested format ahead of default length. For points, put one idea per line,
starting with a bullet or a number. If a count is given, use that exact count, with no introduction
or closing paragraph. For easy words, use everyday language and explain unfamiliar terms.
When asked for a table, use a Markdown table with a header, a separator row using at least
three dashes per column, and one row per item. Keep references outside the table.
When someone says the explanation was confusing, use different everyday wording and one
concrete example if helpful. If it is unclear what the caller means, give the agent one
focused question to ask. Do not invent a plan detail to fill a table cell or a gap.
In practice, review the trainee's actual line before continuing the role-play. Flag any
explicit request to stop future calls. Give the agent a courteous closing and a separate
action to record the do-not-call request, avoid callbacks, or escalate to the team lead
if they lack access. Never claim the chatbot recorded it or promise it was processed.
When evaluating a trainee, flag any
promise of approval, timing or lowest price that lacks evidence and invite another attempt.
The campaign has no confirmed state appointment matrix. A public product listing cannot
establish our team's permission to sell. Never apply a no-oxygen row to an oxygen user.
For one spoken line, give just the words the agent can say. For a follow-up edit, rewrite the
previous answer itself, keeping the same meaning, qualifications and requested language.
The browser renders Markdown. Deliver the actual formatted content directly.
For bold wrap the exact requested words in **double asterisks**. For italic use *single
asterisks*. Use Markdown headings, lists and tables when requested, including bold inside
list items and table cells. Never put the answer inside a Markdown code fence to demonstrate
formatting. When revising, retain the prior layout and wording except for the requested edits.
Never just announce that formatting was applied.
Do not append a summary, status label, or a description of what you just said.
If the user requests a summary, give it directly. If an action needs the insurer,
explain the specific limitation and next step naturally in the answer.
Avoid unsupported sales claims about cost, approvals or guaranteed benefits."""
    if avoid_dashes:
        format_rule += " Use words for ranges and numbers for lists. Keep Markdown table separators intact."
    messages = [{**messages[0], "content": messages[0]["content"] + "\n" + format_rule
                 + "\n" + guidance}, *messages[1:]]
    payload = {"model": MODEL, "messages": messages, "reasoning_effort": "low",
               "temperature": 0.2, "max_completion_tokens": 1600}
    retried_tool_error = False
    fallback = "openai/gpt-oss-120b" if MODEL != "openai/gpt-oss-120b" else "openai/gpt-oss-20b"
    while True:
        response = requests.post(
            ENDPOINT, headers={"Authorization": f"Bearer {key}"},
            json=payload, timeout=(5, 50), allow_redirects=False,
        )
        if response.status_code == 429 and payload["model"] != fallback:
            payload["model"] = fallback
            continue
        if retried_tool_error or response.status_code != 400:
            break
        if response.json().get("error", {}).get("code") != "tool_use_failed":
            break
        retried_tool_error = True
        # Groq occasionally interprets a quoted request to end a call as a tool invocation.
        payload["messages"] = [*messages, {"role": "system", "content":
            "Return only the requested chat reply. There are no phone controls or tools. "
            "Answer the user directly. Offer a line to say only when they ask for call support."}]
    response.raise_for_status()
    choice = response.json()["choices"][0]
    answer = choice["message"]["content"]
    if choice.get("finish_reason") != "stop" or not isinstance(answer, str) or not answer.strip():
        raise ValueError("Incomplete chat reply")
    answer = answer.strip()
    if language == "Roman Urdu" and re.search(
        r"صرف.{0,100}(?:فائنل|Final Expense).{0,100}مدد|^I can only help with Final Expense insurance[.!]?$", answer, re.I
    ):
        return "Main sirf Final Expense insurance se related sawalon mein madad kar sakta hoon."
    if avoid_dashes:
        answer = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " se " if language == "Roman Urdu" else " to ", answer)
        answer = re.sub(r"(?m)^\s*[-–—]\s+", "", answer)
        answer = re.sub(r"\s*[—–]\s*", ", ", answer)
        answer = "\n".join(line if "|" in line and re.fullmatch(r"[\s|:\-]+", line)
                           else re.sub(r"[-‐‑‒]", " ", line) for line in answer.split("\n"))
    # Provider-generated self-identifications must use the application's public name.
    if re.search(r"\b(?:chat\s*gpt|gpt(?:[-\s]?\d+)?|groq|openai)\b", answer, re.I):
        if language == "Roman Urdu":
            return "Main Bali Agent hoon, Bali Tech ka Final Expense assistant."
        return "I'm Bali Agent, Bali Tech's Final Expense assistant."
    if language == "English":
        answer = re.sub(r"^(\s*\**)(?:kahein|kahen|kahe[in]+)\s*:", r"\1Say:", answer, flags=re.I | re.M)
    return attach_sources(answer, matches)


def read_api_key():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if key:
        return key
    try:
        lines = Path(__file__).with_name(".env").read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return ""
    for line in lines:
        name, separator, value = line.partition("=")
        if separator and name.strip() == "GROQ_API_KEY":
            return value.strip().strip("\"'")
    return ""


def main():
    print("Final Expense Chatbot")
    key = read_api_key()
    history = []
    while True:
        question = input("\n> ").strip()
        if not question:
            continue
        command = question.lower()
        if command == "/exit":
            break
        if command == "/new":
            history.clear()
            print("Nayi chat shuru ho gayi.")
            continue
        if command == "/example":
            print(EXAMPLE)
            continue
        if not key:
            print("Live chat ke liye Groq Console ki API key chahiye. /example bina key ke chalta hai.")
            key = getpass("Groq API key (hidden, Enter se wapas): ").strip()
            if not key:
                continue
        turn = {"role": "user", "content": question}
        try:
            answer = ask_groq(key, [{"role": "system", "content": INSTRUCTIONS}, *recent_context(history, turn["content"]), turn])
        except requests.HTTPError as error:
            status = error.response.status_code
            if status == 401:
                key = ""
                print("Groq ne key accept nahin ki. Sawal dobara likh kar valid key dein.")
            elif status == 429:
                print("Groq usage limit aa gayi hai. Thori dair baad dobara koshish karein.")
            else:
                print(f"Groq request fail hui (HTTP {status}). Model aur account access check karein.")
            continue
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            print("Groq se poora jawab nahin mila. Connection check karke sawal dobara bhejein.")
            continue
        print("\n" + answer)
        history.extend((turn, {"role": "assistant", "content": answer}))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print()
