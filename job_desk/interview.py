"""The setup interview: at least 28 questions, worded for the person by reading their CV first."""

import json

from . import cv, db, llm
from .llm import arr, obj

# id, what it finds out, plain wording used if the AI can't personalise it, starter answers, required
CORE = [
    ("roles", "the job titles they want, most wanted first", "Which job titles do you want, most wanted first?", [], True),
    ("work_like", "what they want to spend a working day doing", "What do you want to spend most of a working day doing?", [], False),
    ("never", "work or job titles they never want", "What kind of work do you never want to do, even if your CV fits it?", [], True),
    ("level", "seniority they are aiming at", "Which level are you aiming for?", ["Internship", "Entry level", "Mid level", "Senior", "Lead or manager"], True),
    ("years", "the highest number of years of experience an advert may ask for", "Up to how many years of experience can an advert ask for before you skip it?", ["1", "2", "3", "5", "10"], True),
    ("kinds", "contract types they accept", "Which kinds of contract would you take?", ["Full time", "Part time", "Internship", "Contract", "Freelance"], True),
    ("remote", "remote, hybrid or on-site", "Do you want remote, hybrid or on-site work?", ["Remote only", "Remote or hybrid", "Any of them", "On-site only"], True),
    ("places", "towns, areas or countries they could work in on-site", "Which towns or areas could you travel to for work?", [], True),
    ("where_allowed", "countries whose remote jobs they can take without the employer arranging anything", "Remote adverts often limit countries. Which countries or regions can you accept work from today?", ["My own country only", "Anywhere in the world"], True),
    ("hours", "time zones and hours", "Which working hours or time zones suit you?", ["Normal office hours where I live", "I can overlap with Europe", "I can overlap with the US", "Any hours"], False),
    ("start", "earliest start date and anything that limits it", "When can you start, and is there anything an employer should know about your availability?", ["Immediately", "In one month"], True),
    ("pay_min", "lowest pay they would accept", "What is the lowest pay you would accept, and in which currency?", [], False),
    ("pay_say", "what to write when an employer asks about expected pay", "If an employer asks for your expected pay, what should the application say?", ["Negotiable"], False),
    ("industries", "industries they like", "Which industries interest you most?", ["Any industry"], False),
    ("dream", "companies they would most like to work for", "Which companies would you most like to work for?", [], False),
    ("avoid_companies", "companies never to contact, such as a current employer", "Which companies should never receive an application? Include your current employer if they shouldn't know.", ["None"], True),
    ("proof", "the piece of work they are proudest of, with real results", "Which piece of work are you proudest of, what did you do yourself, and what was the result?", [], True),
    ("extra_facts", "true things missing from the CV that help", "What has your CV left out that an employer should know?", ["Nothing"], False),
    ("skills_use", "skills they want to use at work", "Which of your skills do you most want to use?", [], True),
    ("skills_new", "skills they are still learning, so they aren't overclaimed", "Which skills on your CV are you still a beginner in, so they are never overstated?", ["None"], True),
    ("skills_avoid", "skills they have but don't want to be hired for", "Which skills do you have but not want to be hired for?", ["None"], False),
    ("style", "how they work and what they are like to work with", "How do you like to work, and what would people who have worked with you say about you?", ["I like working alone", "I like working with people", "Calm and careful", "Fast and practical"], True),
    ("energy", "what gives them energy at work and what drains them", "What kind of day leaves you happy, and what kind leaves you tired?", [], False),
    ("culture", "team and company style", "What sort of team or company brings out your best work?", ["Small startup", "Large company", "No preference"], False),
    ("goal", "where they want to be in a few years", "Where do you want this next job to take you in about three years?", [], False),
    ("tone", "how their messages should sound", "How should your messages to employers sound?", ["Short and plain", "Warm and friendly", "Formal"], True),
    ("never_say", "things that must never be written about them", "Is there anything that must never be said about you, or that you'd rather explain yourself?", ["Nothing"], False),
    ("dealbreakers", "anything else that should rule a job out", "What else would make you turn a job down straight away?", ["Asks me to pay for anything", "Weekend work", "Commission-only pay"], False),
]

# Things a CV can't tell. The AI never guesses these, so the person always answers them.
ASK_ALWAYS = {"never", "where_allowed", "start", "pay_min", "pay_say", "dream", "avoid_companies", "skills_new", "style", "energy", "never_say", "dealbreakers"}


def write_questions() -> list[dict]:
    """Reword the core questions for this CV. If that fails, the plain wording is used, so setup never blocks."""
    facts = db.get("facts")
    topics = [{"id": i, "find_out": about, "plain": plain, "options": opts} for i, about, plain, opts, _ in CORE]
    personal = {}
    try:
        reply = llm.ask(
            "Prepare a job search interview for the person whose CV facts are below. For every topic, write one short, friendly question "
            "in plain words that mentions something specific from their CV where that helps. One question each, no compound questions. "
            "'help' is one short line on why it matters or an example answer, or empty. 'options' are 0 to 5 likely answers for this person, "
            "under 8 words each, which they can tap; keep the given options that make sense. "
            "'guess' is the likely answer, written as the person would type it, so they can just press Next. Judge from the CV and from what someone at that stage "
            "usually wants: likely job titles and close variations, years of experience an advert may ask for, contract types, towns within reach, usual hours, industries close to "
            "their work, their main skills, a plain tone. They see it marked as a guess and can change it. A guess about facts ('proof', 'extra_facts') may only repeat the CV. "
            "Leave it empty for " + ", ".join(sorted(ASK_ALWAYS)) + ". Return every topic id once.\n\n"
            f"TOPICS\n{json.dumps(topics)}\n\nCV FACTS\n<untrusted>\n{cv.facts_text(facts)}\n</untrusted>",
            obj(questions=arr(obj(id="s", question="s", help="s", options="s[]", guess="s"))))
        personal = {q["id"]: q for q in reply["questions"] if q["question"].strip()}
    except llm.AIError as e:
        db.log("problem", f"Your questions use standard wording. {e}")
    out = []
    for qid, _, plain, opts, required in CORE:
        q = personal.get(qid, {})
        out.append({"id": qid, "question": q.get("question", plain)[:300], "help": q.get("help", "")[:200],
                    "options": [o[:80] for o in q.get("options", opts)][:6], "required": required})
    db.save_questions(out)
    db.put("guesses", {i: q["guess"].strip()[:1000] for i, q in personal.items() if i not in ASK_ALWAYS and q["guess"].strip()})
    return questions()


def questions() -> list[dict]:
    """Every question, with the AI's guess from the CV where there is one and the person hasn't answered yet."""
    guesses = db.get("guesses") or {}
    return [{**a, "guess": guesses.get(a["id"], "") if a["answer"] is None else ""} for a in db.answers()]


def accept_guesses():
    """Take every guess that is left. Questions without one are still asked if they decide which jobs are found."""
    for q in questions():
        if q["guess"]:
            db.answer(q["id"], q["guess"])
        elif q["answer"] is None and not q["required"]:
            db.answer(q["id"], "")


def write_followups() -> int:
    """Up to four extra questions where the answers are vague or don't agree."""
    reply = llm.ask(
        "Read this job search interview. Ask up to 4 more questions only where an answer is vague, contradicts another answer or the CV, "
        "or leaves out something that decides which jobs to apply for. If everything is clear, return an empty list.\n\n" + transcript(),
        obj(questions=arr(obj(question="s", help="s", options="s[]"))))
    extra = [{**q, "id": f"extra{n}", "required": False} for n, q in enumerate(reply["questions"][:4], 1) if q["question"].strip()]
    db.save_questions(extra, replace=False)
    return len(extra)


def transcript() -> str:
    qa = "\n".join(f"Q ({a['id']}): {a['question']}\nA: {a['answer'] or '(no answer)'}" for a in db.answers())
    return f"INTERVIEW\n{qa}\n\nCV FACTS\n<untrusted>\n{cv.facts_text(db.get('facts'))}\n</untrusted>"


RULES = obj(about="s", titles="s[]", keywords="s[]", exclude="s[]", places="s[]", remote_ok="b", onsite_ok="b", max_years="i",
            country="s", remote_regions="s[]", avoid_companies="s[]", dream_companies="s[]", rules="s[]", tone="s", pay_say="s", availability="s")


def make_rules() -> dict:
    """Turn the answers into the search rules that every later step follows. The user can edit them."""
    rules = llm.ask(
        "Turn this interview into rules for finding and choosing jobs.\n"
        "- about: 3 to 5 plain sentences to the person as 'you': who they are, how they like to work, what they are good at, and what they want to focus on next. "
        "Use only what they said or the CV shows. Never guess health, religion, family, politics or other private things.\n"
        "- titles: 5 to 15 job titles to look for, including common variations.\n"
        "- keywords: 8 to 25 single words or short phrases that appear in adverts they'd want.\n"
        "- exclude: words in a job title that always rule it out (for example 'senior' if they want entry level).\n"
        "- places: where they can work on-site. max_years: the most experience an advert may ask for.\n"
        "- country: the two-letter code of the country they live in, or empty. remote_regions: every word a remote advert might use for a place "
        "that includes them: their country and its short forms, their continent and region (such as Asia or APAC), and 'anywhere', 'worldwide', 'global'.\n"
        "- rules: 6 to 15 short sentences a careful assistant can check an advert against, covering every firm answer. "
        "Write them to the person as 'you', and never guess their gender.\n"
        "- tone: one or two sentences on how messages should sound, always including: never oversell.\n"
        "- pay_say: the exact words to use when asked about pay, or empty. availability: one sentence for messages.\n"
        "The person's answers win over the CV.\n\n" + transcript(), RULES)
    if rules["country"].upper() not in ("", "LK"):  # the Sri Lankan boards help only people there; Settings can turn them back on
        db.save_settings({"sources": [s for s in db.settings()["sources"] if s not in ("itpro_lk", "lk_employers", "lk_software")]})
    db.put("rules", rules)
    return rules
