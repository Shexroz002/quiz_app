"""Explanations for questions that are not calculations: history, biology,
language, geography — "Nega xato qildim?" in every subject.

The maths solution (``prompts.py``, ``schema.py``) is built around a board of
formulas, which a history question does not have. This is its sibling for
facts and concepts, kept in its own module so tuning one never changes the
other. The rule that matters most is the same: the model is not told the
correct option. It reasons to an answer first, and the explanation is kept
only when that answer is the keyed option (see ``generator.explain_bank_question``).
"""

import re

from app.services.solution.validator import Verdict

#: Subjects solved on the maths board; anything else is explained here.
#: Lower-cased, as ``Quiz.subject`` is free text.
CALCULATION_SUBJECTS = frozenset({
    "matematika", "algebra", "geometriya", "fizika", "kimyo", "informatika",
})


def is_concept_subject(subject: str | None) -> bool:
    """True for a subject whose questions are about facts, not computation."""
    name = (subject or "").strip().lower()
    return bool(name) and name not in CALCULATION_SUBJECTS


_STR = {"type": "STRING"}
_NULL_STR = {"type": "STRING", "nullable": True}

CONCEPT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "problem_ok": {"type": "BOOLEAN"},
        "problem_note": _NULL_STR,
        "kind": {"type": "STRING", "enum": ["concept"]},
        "topic": _STR,
        "asked": _STR,
        "steps": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {"title": _STR, "say": _STR},
                "required": ["title", "say"],
                "propertyOrdering": ["title", "say"],
            },
        },
        "rule_title": _STR,
        "rule": _STR,
        "chosen_option": _NULL_STR,
        "hints": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "option": _STR,
                    "mistake_kind": _STR,
                    "headline": _STR,
                    "why": _STR,
                    "tip": _STR,
                },
                "required": ["option", "mistake_kind", "headline", "why", "tip"],
                "propertyOrdering": ["option", "mistake_kind", "headline", "why", "tip"],
            },
        },
    },
    "required": ["problem_ok", "kind", "topic", "asked", "steps", "rule_title", "rule", "hints"],
    # Reasoning first, the answer after it, the wrong options last: the model
    # commits to its own answer before it weighs the options.
    "propertyOrdering": [
        "problem_ok", "problem_note", "kind", "topic", "asked", "steps",
        "rule_title", "rule", "chosen_option", "hints",
    ],
}

CONCEPT_PROMPT = """
YOU ARE: a kind, patient school teacher in Uzbekistan. A student in grades 5-11
answered this test question wrongly or left it blank. Help them understand it.

LANGUAGE:
- Every text field in Uzbek, Latin script, with o‘ and g‘ written with ‘.
- Simple school words, short sentences, as a teacher talking to one student.
- No LaTeX and no $ signs: this is not a maths question.

TASK:
You are NOT told which option is correct. Work it out yourself from what the
question asks, then:
1. "topic": the topic of the question in 2-5 words ("Temuriylar davlati").
2. "asked": what the question really asks, in one sentence.
3. "steps": 2-5 steps of reasoning that lead to the answer, in order. Each
   "title" is 2-6 words; each "say" is 1-2 sentences of at most 25 words with
   the fact, date, place or rule that decides it. The last step names the answer.
4. "rule_title" (2-4 words) and "rule" (1-2 sentences): the one fact or rule to
   remember so this mistake does not happen again.
5. "chosen_option": the letter of the option that matches YOUR answer. If none
   matches, null. Never force a match.
6. "hints": one item for EVERY other option. "option" is its letter.
   - "mistake_kind": the kind of mistake in 2-3 words ("Faktlarni adashtirish",
     "Davrni adashtirish", "Atamani noto‘g‘ri tushunish").
   - "headline": one kind, honest sentence about what went wrong.
   - "why": 1-2 sentences on why that option is wrong and what it really is.
   - "tip": one sentence the student can use next time.

If the question cannot be answered from what is given (a missing picture, a
broken text), set "problem_ok" to false, say why in "problem_note" in one Uzbek
sentence, and leave the other fields empty.

SUBJECT: {subject}
QUESTION:
{question}
{table}
OPTIONS:
{options}
"""


def concept_prompt(*, subject: str, question: str, table: str | None,
                   options: list[tuple[str, str]]) -> str:
    """The prompt for a fact or concept question; the key is deliberately left out."""
    return CONCEPT_PROMPT.format(
        subject=subject or "umumiy",
        question=question.strip(),
        table=f"TABLE:\n{table.strip()}\n" if table and table.strip() else "",
        options="\n".join(f"{label}) {text}" for label, text in options),
    )


_SPACES = re.compile(r"\s+")


def _line(text) -> str:
    return _SPACES.sub(" ", text or "").strip()


def normalize_concept(data: dict) -> dict:
    """Flattens line breaks and cases the option letters, which costs nothing."""
    for key in ("topic", "asked", "rule_title", "rule", "problem_note"):
        if key in data:
            data[key] = _line(data.get(key))
    for step in data.get("steps") or []:
        step["title"], step["say"] = _line(step.get("title")), _line(step.get("say"))
    for hint in data.get("hints") or []:
        for key in ("mistake_kind", "headline", "why", "tip"):
            hint[key] = _line(hint.get(key))
        hint["option"] = _line(hint.get("option")).upper()
    if isinstance(data.get("chosen_option"), str):
        data["chosen_option"] = data["chosen_option"].strip().upper() or None
    return data


def validate_concept(data: dict, *, option_labels: list[str] | None = None) -> Verdict:
    """Hard rules make a reply unusable; soft ones are worth one repair round."""
    v = Verdict()
    if data.get("problem_ok") is False:
        if not (data.get("problem_note") or "").strip():
            v.hard.append("problem_ok is false but problem_note is empty")
        return v
    if data.get("kind") != "concept":
        v.hard.append('kind must be "concept"')
    steps = data.get("steps") or []
    if not 2 <= len(steps) <= 6:
        v.hard.append(f"steps must have 2-5 items, got {len(steps)}")
    for i, step in enumerate(steps, 1):
        if not step.get("title") or not step.get("say"):
            v.hard.append(f"step {i} needs both title and say")
        elif len(step["say"].split()) > 40:
            v.soft.append(f"step {i} say is longer than 40 words")
    for key in ("topic", "asked", "rule"):
        if not (data.get(key) or "").strip():
            v.hard.append(f"{key} is empty")
    if any("$" in (step.get("say") or "") for step in steps):
        v.soft.append("no $ signs: this is not a maths question")
    chosen = data.get("chosen_option")
    if option_labels is not None:
        if chosen is not None and chosen not in option_labels:
            v.hard.append(f"chosen_option {chosen} is not one of {option_labels}")
        wanted = {label for label in option_labels if label != chosen}
        have = {(h.get("option") or "") for h in data.get("hints") or []}
        if wanted - have:
            v.soft.append(f"hints missing for options {sorted(wanted - have)}")
        for hint in data.get("hints") or []:
            if not hint.get("why") or not hint.get("mistake_kind"):
                v.soft.append(f"hint {hint.get('option')} needs why and mistake_kind")
    return v
