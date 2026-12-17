"""Tests for the command-line claim checker. All records are local copies."""

import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from decimal import Decimal
from unittest.mock import patch

import claim_check as cc

ROOT = Path(__file__).resolve().parents[1]
CLAIMS = ROOT / "claims"
WITHDRAWN = "tsmom-exclusion-bound"
WORDINGS = [
    "A null result excludes a live effect above a realised Sharpe of 0.77.",
    "A null result excludes a live effect above 0.77.",
    "A null excludes a live effect above ≈0.77 realised Sharpe.",
    "Effect excluded above 0.77.",
]
MISSING = object()


class TestClaimCheck(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        for path in CLAIMS.glob("*.json"):
            shutil.copy2(path, self.folder / path.name)

    def tearDown(self):
        self.temp.cleanup()

    def record(self, claim_id=WITHDRAWN):
        return json.loads((self.folder / f"{claim_id}.json").read_text(encoding="utf-8"))

    def save(self, record):
        (self.folder / f"{record['claim_id']}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    def write_named(self, filename, record):
        (self.folder / filename).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    def run_cli(self, *args, folder=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cc.main([*args, "--claims-dir", str(folder or self.folder)])
        return code, out.getvalue(), err.getvalue()

    def test_refusal_by_id_and_wording_normalization(self):
        self.assertEqual(self.run_cli(WITHDRAWN)[0], 3)
        for wording in WORDINGS:
            code, out, _ = self.run_cli("  " + wording.swapcase().replace(" ", "  ").rstrip(".") + "  ")
            self.assertEqual(code, 3)
            self.assertTrue(out.startswith("REFUSED:"))

    def test_refusal_never_repeats_withdrawn_wordings_or_query(self):
        for wording in WORDINGS:
            code, out, _ = self.run_cli(wording)
            self.assertEqual(code, 3)
            for text in WORDINGS:
                self.assertNotIn(text, out)

    def test_standing_records_and_exact_lookup(self):
        for claim_id in ("tsmom-sharpe-estimate", "tsmom-not-resolved"):
            self.assertEqual(self.run_cli(claim_id)[0], 0)
        self.assertEqual(self.run_cli("an unrecorded claim")[0], 5)
        self.assertEqual(self.run_cli("A null result proves no live effect exists")[0], 5)

    def test_empty_standing_is_cannot_answer(self):
        rec = self.record()
        rec["standing"] = []
        self.save(rec)
        self.assertEqual(self.run_cli(WITHDRAWN)[0], 6)

    def test_withdrawn_related_claim_is_not_offered(self):
        rec = self.record("tsmom-sharpe-estimate")
        rec["standing"] = [{"status": "withdrawn", "by": rec["owner"]["orcid"], "date": "2026-12-01"}]
        self.save(rec)
        code, out, _ = self.run_cli(WITHDRAWN)
        self.assertEqual(code, 3)
        self.assertNotIn("tsmom-sharpe-estimate:", out)
        self.assertIn("tsmom-sharpe-estimate is no longer listed", out)

    def test_related_claim_with_unusable_text_is_not_offered(self):
        rec = self.record("tsmom-sharpe-estimate")
        rec["claim"]["text"] = None
        self.write_named("tsmom-sharpe-estimate.json", rec)
        code, out, _ = self.run_cli(WITHDRAWN)
        self.assertEqual(code, 3)
        self.assertNotIn("tsmom-sharpe-estimate:", out)
        self.assertIn("tsmom-sharpe-estimate is no longer listed", out)

    def test_narrowing_then_later_contest_shows_both_entries(self):
        rec = self.record("tsmom-sharpe-estimate")
        owner = rec["owner"]["orcid"]
        rec["standing"] = [
            {"status": "narrowed", "date": "2026-11-10", "by": owner, "reason": "The scope was narrowed."},
            {"status": "contested", "date": "2026-11-11", "by": "0000-0000-0000-0000", "reason": "The scope remains disputed."},
        ]
        self.write_named("tsmom-sharpe-estimate.json", rec)
        code, out, _ = self.run_cli("tsmom-sharpe-estimate")
        self.assertEqual(code, 4)
        self.assertLess(out.index("Narrowed on"), out.index("Contested on"))
        self.assertIn("The scope was narrowed.", out)
        self.assertIn("The scope remains disputed.", out)

    def test_withdrawal_without_reason_still_refuses(self):
        rec = self.record()
        del rec["standing"][-1]["reason"]
        self.write_named(f"{WITHDRAWN}.json", rec)
        code, out, _ = self.run_cli(WITHDRAWN)
        self.assertEqual(code, 3)
        self.assertIn("No reason recorded.", out)

    def test_malformed_required_shapes_never_crash_with_or_without_history(self):
        paths = [
            ("claim_id",), ("claim",), ("claim", "text"), ("claim", "also_worded_as"),
            ("owner",), ("owner", "orcid"), ("owner", "name"), ("plan",),
            ("evidence",), ("evidence", "values"), ("evidence", "values", 0),
            ("evidence", "values", 0, "name"), ("evidence", "values", 0, "value"),
            ("standing",), ("standing", 0), ("standing", 0, "status"),
            ("standing", 0, "date"), ("standing", 0, "by"), ("standing", 0, "reason"),
            ("standing", 0, "source"), ("still_holds",),
        ]
        replacements = [MISSING, None, "", 5, [], {}, "x", [None]]
        for filename in (f"{WITHDRAWN}.json", "tsmom-sharpe-estimate.json", "tsmom-not-resolved.json"):
            original = json.loads((CLAIMS / filename).read_text(encoding="utf-8"))
            for path in paths:
                query = original["claim"]["text"] if path == ("claim_id",) else original["claim_id"]
                for replacement in replacements:
                    for history in (False, True):
                        mutated = copy.deepcopy(original)
                        parent = mutated
                        for segment in path[:-1]:
                            parent = parent[segment]
                        leaf = path[-1]
                        if replacement is MISSING:
                            if isinstance(leaf, int):
                                del parent[leaf]
                            else:
                                parent.pop(leaf, None)
                        elif isinstance(leaf, int):
                            parent[leaf] = replacement
                        else:
                            parent[leaf] = replacement
                        self.write_named(filename, mutated)
                        args = [query]
                        if history:
                            args.append("--history")
                        code, out, _ = self.run_cli(*args)
                        self.assertIn(code, (0, 3, 4, 5, 6), (filename, path, replacement, history, out))
                        if path == ("claim", "text") and replacement in (MISSING, None, "", 5, [], {}):
                            self.assertNotEqual(code, 0, (filename, replacement, history, out))
            self.write_named(filename, original)

    def test_contested_standing(self):
        rec = self.record("tsmom-sharpe-estimate")
        rec["standing"].append({"status": "contested", "date": "2026-12-01", "by": "0000-0000-0000-0000", "reason": "Disputed."})
        self.save(rec)
        self.assertEqual(self.run_cli("tsmom-sharpe-estimate")[0], 4)

    def test_history_includes_wording_but_code_remains_withdrawn(self):
        code, out, _ = self.run_cli(WITHDRAWN, "--history")
        self.assertEqual(code, 3)
        self.assertIn("HISTORY - not for use as a current claim", out)
        self.assertIn(WORDINGS[0], out)
        self.assertIn("withdrawn | 2026-11-01", out)

    def test_duplicate_id_and_wording(self):
        shutil.copy2(self.folder / f"{WITHDRAWN}.json", self.folder / "copy.json")
        self.assertEqual(self.run_cli(WITHDRAWN)[0], 6)
        (self.folder / "copy.json").unlink()
        rec = self.record("tsmom-sharpe-estimate")
        rec["claim"]["also_worded_as"] = [WORDINGS[0]]
        self.save(rec)
        self.assertEqual(self.run_cli(WORDINGS[0])[0], 6)

    def test_bad_json_on_match_warns_and_without_match_cannot_answer(self):
        (self.folder / "broken.json").write_text("{", encoding="utf-8")
        code, out, err = self.run_cli(WITHDRAWN)
        self.assertEqual(code, 3)
        self.assertIn("Warning:", err)
        self.assertEqual(self.run_cli("no such claim")[0], 6)

    def test_missing_and_empty_folder(self):
        empty = self.folder / "empty"
        empty.mkdir()
        self.assertEqual(self.run_cli("x", folder=empty)[0], 6)
        self.assertEqual(self.run_cli("x", folder=self.folder / "missing")[0], 6)

    def test_verify_success_for_withdrawn_and_standing(self):
        rawfiles = [b"plan", b"deviations", json.dumps({"portfolio": {"sharpe": 0.526, "ci_bootstrap": {"lo": 0.038, "hi": 1.054}}}).encode()]
        def fake(url):
            return rawfiles.pop(0)
        for claim_id, expected in ((WITHDRAWN, 3), ("tsmom-sharpe-estimate", 0)):
            rec = self.record(claim_id)
            blobs = [b"plan", b"deviations", json.dumps({"portfolio": {"sharpe": 0.526, "ci_bootstrap": {"lo": 0.038, "hi": 1.054}}}).encode()]
            for src, data in zip((rec["plan"], rec["deviations_log"], rec["evidence"]), blobs):
                src["file"], src["sha256"] = "https://example.test/" + src.get("file", "x").split("/")[-1], __import__("hashlib").sha256(data).hexdigest()
            self.save(rec)
            with patch.object(cc, "download", side_effect=blobs):
                self.assertEqual(self.run_cli(claim_id, "--verify")[0], expected)

    def test_verify_failures_do_not_print_stands(self):
        for mutation in ("wrong_hash", "wrong_value", "missing_pointer", "text_pointer", "bool_pointer", "http"):
            with self.subTest(mutation=mutation):
                rec = self.record("tsmom-sharpe-estimate")
                blobs = [b"plan", b"deviations", b'{"portfolio":{"sharpe":0.526,"ci_bootstrap":{"lo":0.038,"hi":1.054}}}']
                import hashlib
                for src, data in zip((rec["plan"], rec["deviations_log"], rec["evidence"]), blobs):
                    src["file"] = "https://example.test/file"
                    src["sha256"] = hashlib.sha256(data).hexdigest()
                if mutation == "wrong_hash": rec["plan"]["sha256"] = "0" * 64
                if mutation == "wrong_value": rec["evidence"]["values"][0]["value"] = 9
                if mutation == "missing_pointer": rec["evidence"]["values"][0]["pointer"] = "/missing"
                if mutation == "text_pointer": rec["evidence"]["values"][0]["pointer"] = "/text"
                if mutation == "bool_pointer": rec["evidence"]["values"][0]["pointer"] = "/flag"
                if mutation in ("text_pointer", "bool_pointer"):
                    blobs[2] = b'{"portfolio":{"sharpe":0.526,"ci_bootstrap":{"lo":0.038,"hi":1.054}},"text":"x","flag":true}'
                    rec["evidence"]["sha256"] = hashlib.sha256(blobs[2]).hexdigest()
                if mutation == "http": rec["plan"]["file"] = "http://example.test/file"
                self.save(rec)
                with patch.object(cc, "download", side_effect=blobs):
                    code, out, _ = self.run_cli("tsmom-sharpe-estimate", "--verify")
                self.assertEqual(code, 6)
                self.assertNotIn("stands", out)
        rec = self.record("tsmom-sharpe-estimate")
        blobs = [b"plan", b"deviations", b"{}"]
        with patch.object(cc, "download", side_effect=OSError("offline")):
            code, out, _ = self.run_cli("tsmom-sharpe-estimate", "--verify")
        self.assertEqual(code, 6)
        self.assertNotIn("stands", out)

    def test_decimal_round_half_up_both_signs_and_json_pointer_escape(self):
        for source, expected in ((Decimal("1.2345"), Decimal("1.235")), (Decimal("-1.2345"), Decimal("-1.235"))):
            self.assertEqual(source.quantize(Decimal("0.001"), rounding=__import__("decimal").ROUND_HALF_UP), expected)
        self.assertEqual(cc.json_pointer({"a/b": {"~key": [Decimal("1")]}}, "/a~1b/~0key/0"), Decimal("1"))
        import hashlib
        evidence_bytes = b'{"positive":1.2345,"negative":-1.2345}'
        record = {
            "plan": {"file": "https://example.test/plan", "sha256": hashlib.sha256(b"p").hexdigest()},
            "deviations_log": {"file": "https://example.test/deviations", "sha256": hashlib.sha256(b"d").hexdigest()},
            "evidence": {
                "file": "https://example.test/evidence", "sha256": hashlib.sha256(evidence_bytes).hexdigest(),
                "decimal_places": 3,
                "values": [
                    {"name": "positive", "pointer": "/positive", "value": 1.235},
                    {"name": "negative", "pointer": "/negative", "value": -1.235},
                ],
            },
        }
        with patch.object(cc, "download", side_effect=[b"p", b"d", evidence_bytes]):
            self.assertEqual(cc.verify_record(record)[-2:], ["positive: PASS (1.235)", "negative: PASS (-1.235)"])

    def test_non_verify_does_not_download_and_other_cwd(self):
        with patch.object(cc, "download", side_effect=AssertionError("download called")):
            old = os.getcwd()
            try:
                os.chdir(self.temp.name)
                self.assertEqual(self.run_cli("tsmom-sharpe-estimate")[0], 0)
                self.assertEqual(self.run_cli("an-unknown-claim", "--verify")[0], 5)
            finally:
                os.chdir(old)

    def test_cp1252_stdout_is_safe(self):
        class Stream:
            encoding = "cp1252"
            def __init__(self): self.value = ""
            def reconfigure(self, **kwargs): self.errors = kwargs.get("errors")
            def write(self, value): self.value += value
            def flush(self): pass
        stream = Stream()
        with patch.object(cc.sys, "stdout", stream), patch.object(cc.sys, "stderr", io.StringIO()):
            code = cc.main(["A null excludes a live effect above ≈0.77 realised Sharpe.", "--claims-dir", str(self.folder)])
        self.assertEqual(code, 3)
        self.assertEqual(stream.errors, "backslashreplace")


if __name__ == "__main__":
    unittest.main()
