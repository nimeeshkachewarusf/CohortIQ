import unittest
import duckdb
from fastapi import HTTPException
from research import Filters, Guard, cohorts, interpret, receipt


class ResearchTests(unittest.TestCase):
    def test_implicit_patient_population(self):
        catalog = [
            ("diagnosis", "44054006", "Diabetes", "44054006"),
            ("lab", "4548-4", "A1c · %", "4548-4"),
        ]
        self.assertEqual(
            interpret("How many with diabetes had HbA1c above 1% ?", catalog),
            Filters(diagnosis="44054006", lab="4548-4", value=1),
        )
        self.assertEqual(
            interpret("How many had HbA1c above 1%?", catalog),
            Filters(lab="4548-4", value=1),
        )

    def test_interpret(self):
        catalog = [
            ("diagnosis", "44054006", "Diabetes", "44054006"),
            ("lab", "4548-4", "A1c · %", "4548-4"),
            ("drug", "metformin", "metformin", "860975"),
        ]
        f = interpret(
            "How many adults with diabetes had an HbA1c above 7% within six months of starting metformin?",
            catalog,
        )
        self.assertEqual(
            f,
            Filters(
                diagnosis="44054006",
                drug="metformin",
                lab="4548-4",
                value=7,
                age=18,
                after=True,
                window=6,
                unit="months",
            ),
        )
        with self.assertRaises(HTTPException):
            interpret("How many adults with diabetes had normal labs?", catalog)
        with self.assertRaises(HTTPException):
            interpret("patients had HbA1c above 6% within 90 days", catalog)

    def test_partial_funnel_preserves_release_history(self):
        population = set(range(100))
        intermediate = set(range(45))
        final = set(range(40))
        guard = Guard()
        steps = [population, set(range(70)), intermediate, final]
        for _ in range(2):
            self.assertEqual(guard.release(steps), [100, 70, None, 40])
        with self.assertRaises(HTTPException):
            guard.release([population, intermediate])
        reverse = Guard()
        reverse.release([population, intermediate])
        with self.assertRaises(HTTPException):
            reverse.release(steps)
        self.assertEqual(reverse.released, 1)

    def test_overlap_and_complement(self):
        all_ids = set(range(50))
        g = Guard()
        self.assertEqual(g.release([all_ids, set(range(25))]), [50, 25])
        for group in [set(range(24)), set(range(49)), set(range(9))]:
            with self.assertRaises(HTTPException):
                g.release([all_ids, group])
        self.assertEqual(g.release([all_ids, set(range(10, 35))]), [50, 25])
        self.assertEqual(g.blocked, 3)

    def test_unrelated_overlap_and_strict_mode(self):
        population = set(range(100))
        first = set(range(30))
        second = set(range(29, 65))
        for strict in (True, False):
            guard = Guard(strict)
            guard.release([population, first])
            for group in [
                set(range(9)),
                set(range(29)),
                set(range(31, 100)),
                set(range(99)),
            ]:
                with self.assertRaises(HTTPException):
                    guard.release([population, group])
            if strict:
                with self.assertRaises(HTTPException):
                    guard.release([population, second])
            else:
                self.assertEqual(guard.release([population, second]), [100, 36])

    def test_calendar_and_frequency(self):
        db = duckdb.connect()
        db.execute("""create table patients as select 1 pid,date '2004-01-31'+40 birth,40 displacement;
        create table rx as select 1 pid,date '2024-01-31'+40 dt,'m' drug;
        create table observations as select 1 pid,d::date+40 dt,'a' code,6 reading
        from (values ('2024-01-30'),('2024-01-31'),('2024-02-29'),('2024-02-29'),('2024-03-01')) t(d)""")

        def result(**kw):
            return cohorts(db, Filters(drug="m", lab="a", **kw))[-1]

        self.assertEqual(result(after=True, age=20, window=1, unit="months"), {1})
        self.assertFalse(result(after=True, window=28))
        self.assertFalse(result(after=True, window=29, readings=2))
        self.assertEqual(result(after=True, window=30, readings=2), {1})
        self.assertEqual(result(before=True, window=1), {1})
        self.assertFalse(result(before=True, window=1, readings=2))
        self.assertFalse(result(age=21))
        # Three distinct qualifying days on or after the birthday, one before it.
        f = Filters(lab="a", age=20, readings=3)
        self.assertEqual(cohorts(db, f)[-1], {1})
        self.assertFalse(cohorts(db, f.model_copy(update={"readings": 4}))[-1])
        self.assertEqual(receipt(f, [20, 10], "test")["anchor"], "qualifying lab date")
        db.close()

    def test_receipt(self):
        a = receipt(Filters(), [20], "foo")
        self.assertEqual(a["id"], receipt(Filters(), [20], "foo")["id"])
        self.assertNotEqual(a["id"], receipt(Filters(), [20], "bar")["id"])
