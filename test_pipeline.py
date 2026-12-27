from run import build, create
from fastapi.testclient import TestClient
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class Checks(unittest.TestCase):
    def test_edges(self):
        with TemporaryDirectory() as folder:

            def write(name, header, rows):
                Path(folder, name + ".csv").write_text(
                    header + "\n" + "\n".join(rows) + "\n"
                )

            ids = ["private" + str(i) for i in range(12)]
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
            client = TestClient(create(db, stats))
            f = dict(
                drug="metformin", age=18, lab="4548-4", after=True, diagnosis="44054006"
            )
            self.assertEqual(client.post("/count", json=f).json(), [12, 12, 12, 12, 10])
            self.assertEqual(
                client.post("/count", json=dict(f, value=6)).status_code, 403
            )
            self.assertNotIn("private", client.get("/info").text)
            self.assertEqual(
                client.post("/count", json={"op": "DROP"}).status_code, 422
            )
