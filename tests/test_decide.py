"""Run from the project folder:  python -m unittest tests.test_decide -v"""
import copy
import unittest

import decide as d

OWNER = "0000-0002-6130-9816"
OTHER = "0000-0000-0000-0000"


def entry(status, by=OWNER):
    return {"status": status, "by": by}


def record(*entries):
    return {
        "claim_id": "main-claim",
        "owner": {"orcid": OWNER},
        "evidence": {"result_status": "stands"},
        "standing": list(entries),
    }


class TestDecide(unittest.TestCase):
    def check(self, rec, expected, claim_id="main-claim"):
        self.assertEqual(d.decide(rec, claim_id), expected)

    def test_01_no_record_is_unknown(self):
        self.check(None, d.UNKNOWN)

    def test_02_claim_not_in_record_is_unknown(self):
        self.check(record(entry("stands")), d.UNKNOWN, "some-other-claim")

    def test_03_claim_stands(self):
        self.check(record(entry("stands")), d.STANDS)

    def test_04_claim_withdrawn_by_owner(self):
        self.check(record(entry("stands"), entry("withdrawn")), d.WITHDRAWN)

    def test_05_claim_narrowed(self):
        self.check(record(entry("stands"), entry("narrowed")), d.NARROWED)

    def test_06_claim_contested_by_someone_else(self):
        self.check(record(entry("stands"), entry("contested", OTHER)), d.CONTESTED)

    def test_07_owner_answers_a_contest(self):
        self.check(record(entry("stands"), entry("contested", OTHER), entry("narrowed")), d.NARROWED)

    def test_08_stands_needs_a_sound_result(self):
        rec = record(entry("stands"))
        rec["evidence"]["result_status"] = "corrected"
        self.check(rec, d.CANNOT_ANSWER)

    def test_09_only_the_owner_can_withdraw(self):
        self.check(record(entry("stands"), entry("withdrawn", OTHER)), d.CANNOT_ANSWER)

    def test_10_contesting_does_not_undo_a_withdrawal(self):
        self.check(record(entry("withdrawn"), entry("contested", OTHER)), d.WITHDRAWN)

    def test_11_owner_can_reinstate(self):
        self.check(record(entry("withdrawn"), entry("stands")), d.STANDS)

    def test_11b_nobody_else_can_reinstate(self):
        self.check(record(entry("withdrawn"), entry("stands", OTHER)), d.CANNOT_ANSWER)

    def test_12_empty_standing_never_stands(self):
        self.check(record(), d.CANNOT_ANSWER)

    def test_13_unfamiliar_status_never_stands(self):
        self.check(record(entry("probably fine")), d.CANNOT_ANSWER)

    def test_14_missing_field_never_stands(self):
        for field in ("claim_id", "owner", "standing", "evidence"):
            with self.subTest(missing=field):
                rec = record(entry("stands"))
                del rec[field]
                self.check(rec, d.CANNOT_ANSWER)

    def test_15_entry_without_status_never_stands(self):
        self.check(record({"by": OWNER}), d.CANNOT_ANSWER)

    def test_16_record_is_not_changed(self):
        rec = record(entry("stands"), entry("withdrawn"))
        before = copy.deepcopy(rec)
        d.decide(rec, "main-claim")
        self.assertEqual(rec, before)

    def test_17_blank_owner_never_stands(self):
        for blank in (None, ""):
            with self.subTest(owner=blank):
                rec = record(entry("stands", blank))
                rec["owner"]["orcid"] = blank
                self.check(rec, d.CANNOT_ANSWER)


if __name__ == "__main__":
    unittest.main()
