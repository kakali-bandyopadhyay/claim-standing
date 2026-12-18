import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

import claim_validate
import claim_check


ROOT = Path(__file__).resolve().parents[1]


def read_record(path):
    return json.loads(path.read_text(encoding="utf-8"))


class ValidateTests(unittest.TestCase):
    def test_real_records_and_invented_narrowing_records_pass(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = claim_validate.main(["claims", "examples/narrowed"])
        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue().count("PASS "), 5)
        self.assertNotIn("FAIL ", output.getvalue())

    def test_narrowing_exit_codes(self):
        old_output = io.StringIO()
        with contextlib.redirect_stdout(old_output):
            old_code = claim_check.main([
                "reading-speed-all-ages", "--claims-dir", "examples/narrowed"
            ])
        new_output = io.StringIO()
        with contextlib.redirect_stdout(new_output):
            new_code = claim_check.main([
                "reading-speed-ages-8-11", "--claims-dir", "examples/narrowed"
            ])
        self.assertEqual(old_code, 4)
        self.assertEqual(new_code, 0)

    def test_at_least_fifteen_broken_records_fail_for_the_expected_reason(self):
        source = read_record(ROOT / "claims" / "tsmom-sharpe-estimate.json")
        cases = []

        def case(label, expected, mutate):
            record = copy.deepcopy(source)
            mutate(record)
            cases.append((label, expected, record))

        case("unknown top-level field", "Additional properties are not allowed", lambda r: r.update(unlisted=True))
        case("unsupported version", "was expected", lambda r: r.update(record_version="0.2"))
        case("empty claim text", "should be non-empty", lambda r: r["claim"].update(text=""))
        case("unknown nested field", "Additional properties are not allowed", lambda r: r["claim"].update(unlisted=True))
        case("owner ORCID syntax", "does not match", lambda r: r["owner"].update(orcid="bad"))
        case("owner ORCID checksum", "check digit is invalid", lambda r: r["owner"].update(orcid="0000-0002-6130-9817"))
        case("missing plan field", "'plan' is a required property", lambda r: r.pop("plan"))
        case("timezone required", "with a time zone", lambda r: r["plan"].update(registered_at="2026-11-01T14:15:00"))
        case("SHA-256 lowercase and length", "does not match", lambda r: r["plan"].update(sha256="A" * 64))
        case("evidence value numeric", "is not of type 'number'", lambda r: r["evidence"]["values"][0].update(value="0.5"))
        case("standing nonempty", "should be non-empty", lambda r: r.update(standing=[]))
        case("standing status", "is not one of", lambda r: r["standing"][0].update(status="pending"))
        case("standing date", "with a time zone", lambda r: r["standing"][0].update(date="not-a-date"))
        case("non-owner withdrawal", "only the owner may add status 'withdrawn'", lambda r: r["standing"][0].update(by="0000-0001-5109-3700", status="withdrawn"))
        case("claim ID matches filename", "claim_id must equal the file name", lambda r: r.update(claim_id="different-id"))
        case("still holds must be list", "is not of type 'array'", lambda r: r.update(still_holds="nope"))
        case("missing still-holds target", "does not exist in the same folder", lambda r: r.update(still_holds=["missing-still-holds"]))
        case("missing replaces target", "does not exist in the same folder", lambda r: r.update(replaces=["missing-replacement"]))
        case("missing replaced-by target", "does not exist in the same folder", lambda r: r.update(replaced_by=["missing-replacement"]))

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            validator = claim_validate.Draft202012Validator(
                json.loads(claim_validate.SCHEMA_PATH.read_text(encoding="utf-8")),
                format_checker=claim_validate.FormatChecker(),
            )
            self.assertGreaterEqual(len(cases), 15)
            for index, (label, expected, record) in enumerate(cases):
                with self.subTest(case=label):
                    if label != "claim ID matches filename":
                        record["claim_id"] = f"broken-{index}"
                    path = folder / f"broken-{index}.json"
                    path.write_text(json.dumps(record), encoding="utf-8")
                    problems = claim_validate.validate_file(path, validator)
                    self.assertTrue(problems, label)
                    self.assertTrue(any(expected in problem for problem in problems), (label, problems))


if __name__ == "__main__":
    unittest.main()
