"""Core rule: can this claim be relied on?

Written by Kakali Bandyopadhyay.
"""

STANDS = ("stands", 0)
WITHDRAWN = ("withdrawn", 3)
NARROWED = ("narrowed", 4)
CONTESTED = ("contested", 4)
UNKNOWN = ("unknown", 5)
CANNOT_ANSWER = ("cannot_answer", 6)


def decide(record, claim_id):
    """Return one of the six answers above.

    record   -- the claim record as a dictionary, or None if none was found
    claim_id -- the claim being asked about, e.g. "tsmom-exclusion-bound"

    Rules
    1. No record: UNKNOWN.
    2. claim_id is not the record's own claim_id: UNKNOWN.
    3. Read record["standing"] from first to last. The current standing is the
       owner's latest entry.
    4. Someone who is not the owner can only add "contested". Any other status
       added by a non-owner: CANNOT_ANSWER.
    5. A "contested" entry after the owner's latest entry makes the answer
       CONTESTED, unless the claim is withdrawn. Withdrawn stays WITHDRAWN.
    6. Return STANDS only if record["evidence"]["result_status"] is also
       "stands". Otherwise CANNOT_ANSWER.
    7. An empty standing list, a missing field or an unfamiliar status:
       CANNOT_ANSWER. Never STANDS.
    """
    if record is None:
        return UNKNOWN

    try:
        if claim_id != record["claim_id"]:
            return UNKNOWN
        if not record["owner"]["orcid"]:
            return CANNOT_ANSWER

        current = CANNOT_ANSWER
        answers = {
            "stands": STANDS,
            "withdrawn": WITHDRAWN,
            "narrowed": NARROWED,
            "contested": CONTESTED,
        }
        for entry in record["standing"]:
            status = entry["status"]
            by = entry["by"]
            if by != record["owner"]["orcid"] and status != "contested":
                return CANNOT_ANSWER
            if status not in answers:
                return CANNOT_ANSWER
            if status == "contested" and current == WITHDRAWN:
                continue
            current = answers[status]

        if current == STANDS and record["evidence"]["result_status"] != "stands":
            return CANNOT_ANSWER
        return current
    except (KeyError, TypeError):
        return CANNOT_ANSWER
