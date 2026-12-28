import unittest
from fastapi import HTTPException
from research import Filters, interpret

catalog = [
    ("diagnosis", "44054006", "Diabetes", "44054006"),
    ("diagnosis", "195967001", "Asthma", "195967001"),
    ("drug", "metformin", "metformin", "860975"),
    ("lab", "4548-4", "A1c · %", "4548-4"),
    ("lab", "2339-0", "Glucose · mg/dL", "2339-0"),
    ("lab", "2345-7", "Glucose · mg/dL", "2345-7"),
]


class Questions(unittest.TestCase):
    def test_exact_age_requires_clarification(self):
        for age in ("18 years old", "aged 18 years old"):
            with self.assertRaises(HTTPException) as error:
                interpret(f"How many patients {age} had HbA1c above 5.7%?", catalog)
            self.assertIn("Exact age", error.exception.detail)
        for age in (
            "aged 18 or older",
            "at least 18 years old",
            "aged 18 years old or older",
        ):
            result = interpret(
                f"How many patients {age} had HbA1c above 5.7%?", catalog
            )
            self.assertEqual(result.age, 18)

    def test_age_at_lab(self):
        self.assertEqual(
            interpret("How many adults with diabetes had HbA1c above 1%?", catalog),
            Filters(diagnosis="44054006", age=18, lab="4548-4", value=1),
        )

    def test_full_question(self):
        q = "How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?"
        self.assertEqual(
            interpret(q, catalog),
            Filters(
                diagnosis="44054006", age=18, lab="4548-4", after=True, drug="metformin"
            ),
        )

    def test_follow_up(self):
        base = interpret(
            "Can you tell me how many diabetic patients had A1c above 6% within six months of starting metformin?",
            catalog,
        )
        for q in [
            "What about 7%?",
            "How about above 7 percent instead?",
            "Change the threshold to 7%",
        ]:
            self.assertEqual(
                interpret(q, catalog, base), base.model_copy(update={"value": 7})
            )
        self.assertEqual(
            interpret("How many have asthma?", catalog, base),
            Filters(diagnosis="195967001"),
        )

    def test_remove_window_keeps_temporal_direction(self):
        for direction in ("before", "after"):
            base = Filters(
                lab="4548-4",
                drug="metformin",
                age=18,
                diagnosis="44054006",
                op="<",
                value=7,
                unit="months",
                window=6,
                **{direction: True},
            )
            result = interpret("Remove the time window", catalog, base)
            self.assertEqual(
                result, base.model_copy(update={"window": 0, "unit": "days"})
            )
            self.assertEqual(base.window, 6)
            with self.assertRaises(HTTPException):
                interpret("Remove time window", catalog, result)

    def test_components(self):
        for q, f in [
            ("How many were prescribed metformin?", Filters(drug="metformin")),
            ("Count people diagnosed with diabetes", Filters(diagnosis="44054006")),
            (
                "How many with type 2 diabetes took metformin?",
                Filters(diagnosis="44054006", drug="metformin"),
            ),
            (
                "How many had glycated hemoglobin at least 6% on two different days?",
                Filters(lab="4548-4", op=">=", value=6, readings=2),
            ),
            (
                "How many people had A1c below 5% within 2 weeks before metformin?",
                Filters(
                    lab="4548-4",
                    drug="metformin",
                    op="<",
                    value=5,
                    before=True,
                    window=14,
                ),
            ),
        ]:
            self.assertEqual(interpret(q, catalog), f)

    def test_clarify(self):
        for q in [
            "patients without diabetes",
            "diabetes or asthma",
            "glucose above 100",
            "HbA1c above 5 kg",
            "what about 7%?",
            "adults with asthma",
            "HbA1c above 7% before asthma",
            "diabetes and missing term",
            "How many have elevated A1c?",
            "metformin after HbA1c above 6%",
        ]:
            with self.subTest(q=q), self.assertRaises(HTTPException):
                interpret(q, catalog)
