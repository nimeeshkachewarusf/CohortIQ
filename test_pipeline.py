from run import build, create, input_folder
from fastapi.testclient import TestClient
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class Checks(unittest.TestCase):
    def test_input_folder(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            names = ("patients.csv", "conditions.csv")
            with self.assertRaisesRegex(ValueError, "patients.csv"):
                input_folder(root, names)
            for child in ("first", "second"):
                nested = root / child
                nested.mkdir()
                for name in names:
                    (nested / name).touch()
                self.assertEqual(input_folder(nested, names), nested)
                if child == "first":
                    self.assertEqual(input_folder(root, names), nested)
            with self.assertRaises(ValueError):
                input_folder(root, names)

    def test_edges(self):
        with TemporaryDirectory() as folder:

            def write(name, header, rows):
                Path(folder, name + ".csv").write_text(
                    header + "\n" + "\n".join(rows) + "\n"
                )

            ids = ["private" + str(i) for i in range(22)]
            write("patients", "Id,BIRTHDATE", [p + ",2000-03-01" for p in ids])
            write(
                "conditions",
                "PATIENT,START,CODE,DESCRIPTION",
                [p + ",2021-01-01,44054006,Diabetes" for p in ids]
                + ["absent,2018-01-01,44054006,Diabetes"],
            )
            write(
                "medications",
                "PATIENT,START,CODE,DESCRIPTION",
                [p + ",2018-03-01,860975,Metformin" for p in ids],
            )
            rows = [p + ",2018-03-02,4548-4,A1c,6,%,numeric" for p in ids[:10]]
            rows += [
                rows[0],
                rows[0].replace("03-02", "02-30"),
                rows[0].replace("%", "kg"),
                rows[0].replace(ids[0], ids[10]).replace("03-02", "03-01"),
                rows[0].replace(ids[0], ids[11]).replace(",6,", ",5.7,"),
            ]
            write(
                "observations", "PATIENT,DATE,CODE,DESCRIPTION,VALUE,UNITS,TYPE", rows
            )
            db, stats = build(folder, b"test")
            for reason in ["invalid date", "unsupported unit", "duplicate"]:
                self.assertEqual(stats["observations"][reason], 1)
            self.assertEqual(stats["conditions"]["unknown patient"], 1)
            for table, column, original in [
                ("patients", "birth", "2000-03-01"),
                ("conditions", "dt", "2021-01-01"),
                ("medications", "dt", "2018-03-01"),
                ("observations", "dt", "2018-03-02"),
            ]:
                source = (
                    "patients"
                    if table == "patients"
                    else table + " join patients using(pid)"
                )
                predicate = "and reading=6" if table == "observations" else ""
                matches = db.execute(
                    f"select count(*) from {source} where displacement>0 and {column}-displacement=?::date {predicate}",
                    [original],
                ).fetchone()[0]
                self.assertEqual(matches, 10 if table == "observations" else 22)
            client = TestClient(create(db, stats))
            f = dict(
                drug="metformin", age=18, lab="4548-4", after=True, diagnosis="44054006"
            )
            self.assertEqual(client.post("/count", json=f).json(), [22, 22, 22, 22, 10])
            self.assertEqual(
                client.post("/count", json=dict(f, value=6)).status_code, 403
            )
            self.assertNotIn("private", client.get("/info").text)
            self.assertEqual(
                client.post("/count", json={"op": "DROP"}).status_code, 422
            )
