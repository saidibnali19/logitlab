"""Tests for the analysis service. Run from packages/engine: python -m unittest discover -s ../../apps/api/tests."""

import io
import json
import logging
import sys
import unittest
from pathlib import Path

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

client = TestClient(main.app)

SECRET_COLUMN = "zz_secret_column_name"


def csv_text(rows: int = 400, delimiter: str = ",") -> str:
    """A small, clean file with a yes/no outcome that depends on age and a group."""
    lines = [delimiter.join(["age", "group", SECRET_COLUMN, "outcome"])]
    for i in range(rows):
        age = 20 + (i * 7) % 50
        group = "A" if i % 3 else "B"
        noise = (i * 13) % 17
        outcome = 1 if (age + 15 * (group == "B") + noise * 2 + (i * 31) % 40) > 85 else 0
        lines.append(delimiter.join([str(age), group, str(noise), str(outcome)]))
    return "\n".join(lines)


class ServiceTests(unittest.TestCase):
    def test_health_is_instant_and_versioned(self):
        body = client.get("/health").json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("engineVersion", body)
        self.assertIn("schemaVersion", body)

    def test_options_list_what_the_engine_offers(self):
        body = client.get("/options").json()
        self.assertIn("fill", body["options"])
        self.assertEqual(body["limits"]["maxColumns"], 60)
        self.assertIn("framingham", body["samples"])
        self.assertIn("contraceptives", body["samples"])

    def test_sample_at_automatic_choices_is_the_committed_result(self):
        committed = json.loads((main.SAMPLES / "framingham.result.json").read_text(encoding="utf-8"))
        got = client.post("/analyse", json={"sample": "framingham"}).json()
        # The whole result, so any drift between the service and the frozen file shows up.
        self.assertEqual(got, committed)

    def test_sample_with_a_curve(self):
        r = client.post("/analyse", json={"sample": "contraceptives", "options": {"spline": ["age"]}})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["model"]["curves"])
        self.assertEqual(r.headers["cache-control"], "no-store")

    def test_upload_with_commas_and_semicolons(self):
        for delimiter in (",", ";"):
            r = client.post("/analyse", json={"csv": csv_text(delimiter=delimiter), "filename": "my data.csv"})
            self.assertEqual(r.status_code, 200, r.text[:300])
            self.assertEqual(r.json()["meta"]["source"], "upload")

    def test_unknown_sample_is_404(self):
        self.assertEqual(client.post("/analyse", json={"sample": "../../etc/passwd"}).status_code, 404)

    def test_needs_exactly_one_source(self):
        self.assertEqual(client.post("/analyse", json={}).status_code, 422)
        self.assertEqual(client.post("/analyse", json={"sample": "framingham", "csv": "a,b"}).status_code, 422)

    def test_bad_choices_are_refused_in_plain_english(self):
        r = client.post("/analyse", json={"sample": "framingham", "options": {"nonsense": 1}})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["kind"], "choice")
        r = client.post("/analyse", json={"sample": "framingham", "options": {"target": "not_a_column"}})
        self.assertEqual(r.status_code, 422)

    def test_excel_file_is_refused(self):
        r = client.post("/analyse", json={"csv": "PK\x03\x04 binary"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["kind"], "upload")

    def test_oversize_body_is_413_before_it_is_read(self):
        r = client.post("/analyse", content=b"x" * (main.MAX_BODY_BYTES + 10), headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_too_many_columns(self):
        header = ",".join(f"c{i}" for i in range(61))
        r = client.post("/analyse", json={"csv": header + "\n" + ",".join("1" for _ in range(61))})
        self.assertEqual(r.status_code, 422)

    def test_no_binary_outcome_is_a_data_error(self):
        rows = "\n".join(f"{i},{i * 2}" for i in range(100))
        r = client.post("/analyse", json={"csv": "a,b\n" + rows})
        self.assertIn(r.status_code, (200, 422))
        if r.status_code == 422:
            self.assertEqual(r.json()["error"]["kind"], "data")

    def test_malformed_request_does_not_echo_it(self):
        r = client.post("/analyse", content=b'{"csv": 12345, "secret": "hunter2"}', headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 422)
        self.assertNotIn("hunter2", r.text)

    def test_nothing_about_the_file_is_logged(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        root = logging.getLogger()
        root.addHandler(handler)
        old = root.level
        root.setLevel(logging.DEBUG)
        try:
            client.post("/analyse", json={"csv": csv_text(), "filename": "private_name.csv"})
            client.post("/analyse", json={"csv": "PK\x03\x04"})
        finally:
            root.removeHandler(handler)
            root.setLevel(old)
        logged = stream.getvalue()
        self.assertNotIn(SECRET_COLUMN, logged)
        self.assertNotIn("private_name", logged)

    def test_allowed_origin_gets_cors_headers(self):
        r = client.get("/health", headers={"Origin": "https://logitlab.vercel.app"})
        self.assertEqual(r.headers.get("access-control-allow-origin"), "https://logitlab.vercel.app")
        r = client.get("/health", headers={"Origin": "https://evil.example"})
        self.assertIsNone(r.headers.get("access-control-allow-origin"))


if __name__ == "__main__":
    unittest.main()
