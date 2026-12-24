import copy
from unittest import TestCase

from app.services.solution.client import ModelReply
from app.services.solution.concept import (
    CONCEPT_SCHEMA,
    is_concept_subject,
    normalize_concept,
    validate_concept,
)
from app.services.solution.generator import explain_bank_question

OPTIONS = [("A", "Samarqand", True), ("B", "Hirot", False), ("C", "Buxoro", False), ("D", "Shahrisabz", False)]


def concept(chosen="A", **over):
    data = {
        "problem_ok": True,
        "problem_note": None,
        "kind": "concept",
        "topic": "Temuriylar davlati",
        "asked": "Amir Temur davlatining poytaxti qaysi shahar edi?",
        "steps": [
            {"title": "Davrni aniqlaymiz", "say": "Savol XIV asrdagi Amir Temur davlati haqida."},
            {"title": "Poytaxtni eslaymiz", "say": "Amir Temur 1370-yilda Samarqandni poytaxt qildi."},
            {"title": "Javob", "say": "Demak, javob — Samarqand."},
        ],
        "rule_title": "Sana va joy",
        "rule": "Samarqand — Temuriylar davlatining poytaxti (1370-yildan).",
        "chosen_option": chosen,
        "hints": [
            {"option": o, "mistake_kind": "Faktlarni adashtirish", "headline": "Boshqa davr bilan adashtirildi.",
             "why": f"{t} boshqa davrda markaz bo‘lgan.", "tip": "Davlat bilan davrni birga eslang."}
            for o, t, _ in OPTIONS if o != chosen
        ],
    }
    data.update(over)
    return data


class FakeClient:
    model = "fake-model"

    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def solve(self, prompt, *, images=(), previous=None, repair=None, temperature=0.2, deadline=None,
              schema=None):
        self.calls.append({"prompt": prompt, "schema": schema, "repair": repair})
        return ModelReply(data=copy.deepcopy(self.replies.pop(0)), raw="{}", model=self.model, latency_ms=5)


def explain(client, subject="Tarix"):
    return explain_bank_question(client, subject=subject, question="Amir Temur davlatining poytaxti?",
                                 table=None, options=OPTIONS, image_paths=[])


class SubjectTests(TestCase):
    def test_calculation_subjects_keep_the_maths_board(self):
        for name in ("Matematika", "fizika ", "Kimyo"):
            self.assertFalse(is_concept_subject(name), name)

    def test_fact_subjects_are_explained_as_concepts(self):
        for name in ("Tarix", "Biologiya", "Ona tili va adabiyoti", "Ingliz tili", "Geografiya"):
            self.assertTrue(is_concept_subject(name), name)
        self.assertFalse(is_concept_subject(""), "no subject: the maths path, as before")


class ConceptValidatorTests(TestCase):
    def test_a_clean_reply_passes(self):
        verdict = validate_concept(normalize_concept(concept()), option_labels=list("ABCD"))
        self.assertTrue(verdict.ok, verdict.all())

    def test_one_step_is_not_reasoning(self):
        data = concept(steps=[{"title": "Javob", "say": "Samarqand."}])
        self.assertFalse(validate_concept(data, option_labels=list("ABCD")).usable)

    def test_an_option_that_is_not_there_is_refused(self):
        self.assertFalse(validate_concept(concept(chosen="E"), option_labels=list("ABCD")).usable)

    def test_a_missing_hint_is_worth_a_repair(self):
        data = concept()
        data["hints"] = data["hints"][:1]
        verdict = validate_concept(data, option_labels=list("ABCD"))
        self.assertTrue(verdict.usable)
        self.assertFalse(verdict.ok)


class ConceptGeneratorTests(TestCase):
    def test_a_history_question_is_asked_blind_with_the_concept_schema(self):
        client = FakeClient([concept("A")])
        outcome = explain(client)
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.payload["kind"], "concept")
        self.assertIs(client.calls[0]["schema"], CONCEPT_SCHEMA)
        prompt = client.calls[0]["prompt"]
        self.assertNotIn("correct", prompt.lower().split("you are not told")[0])
        self.assertIn("A) Samarqand", prompt)

    def test_an_answer_off_the_key_is_not_kept(self):
        outcome = explain(FakeClient([concept("C"), concept("B")]))
        self.assertFalse(outcome.ok)

    def test_two_rounds_on_another_option_become_a_dispute(self):
        outcome = explain(FakeClient([concept("C"), concept("C")]))
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.payload, {"disputed": {"model_option": "C", "key": "A"}})

    def test_maths_still_goes_to_the_board(self):
        # A concept reply fails the maths checks; only the schema asked for matters here.
        client = FakeClient([concept("A")] * 4)
        explain(client, subject="Matematika")
        self.assertIsNone(client.calls[0]["schema"])
