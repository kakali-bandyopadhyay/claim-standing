"""Look up a claim record and report whether it can currently be relied on."""

import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import sys
from urllib.error import URLError
from urllib.request import urlopen

import decide


def safe_streams():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


def normalized(text):
    text = " ".join(text.split()).casefold()
    return text[:-1] if text.endswith(".") else text


def read_records(folder):
    records, failures = [], []
    try:
        paths = sorted(Path(folder).glob("*.json"))
        if not paths:
            return [], [f"No claim records found in {folder}."]
        for path in paths:
            try:
                with path.open(encoding="utf-8") as source:
                    record = json.load(source, parse_float=Decimal, parse_int=Decimal)
                if not isinstance(record, dict):
                    raise ValueError("record is not a JSON object")
                records.append((path.name, record))
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                failures.append(f"{path.name}: {exc}")
    except OSError as exc:
        failures.append(f"Cannot read claims folder {folder}: {exc}")
    return records, failures


def record_problem(record):
    """Return a plain-language shape problem, or None for a usable record."""
    def nonempty_text(value):
        return isinstance(value, str) and bool(value.strip())

    if not isinstance(record, dict):
        return "The claim record must be a JSON object."
    if not nonempty_text(record.get("claim_id")):
        return "The claim ID must be non-empty text."
    claim = record.get("claim")
    if not isinstance(claim, dict):
        return "The claim field must be an object."
    if not nonempty_text(claim.get("text")):
        return "The claim text must be non-empty text."
    if "also_worded_as" in claim and (
        not isinstance(claim["also_worded_as"], list)
        or any(not isinstance(wording, str) for wording in claim["also_worded_as"])
    ):
        return "Alternative claim wordings must be a list of text."
    owner = record.get("owner")
    if not isinstance(owner, dict):
        return "The owner field must be an object."
    if not nonempty_text(owner.get("orcid")) or not nonempty_text(owner.get("name")):
        return "The owner must have a non-empty ORCID and name."
    if not isinstance(record.get("plan"), dict):
        return "The plan field must be an object."
    evidence = record.get("evidence")
    if not isinstance(evidence, dict):
        return "The evidence field must be an object."
    values = evidence.get("values")
    if not isinstance(values, list):
        return "Evidence values must be a list."
    for index, item in enumerate(values):
        if not isinstance(item, dict):
            return f"Evidence value {index + 1} must be an object."
        if not isinstance(item.get("name"), str):
            return f"Evidence value {index + 1} must have a text name."
        value = item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            return f"Evidence value {index + 1} must have a numeric value."
    standing = record.get("standing")
    if not isinstance(standing, list) or not standing:
        return "Standing must be a non-empty list."
    for index, entry in enumerate(standing):
        if not isinstance(entry, dict):
            return f"Standing entry {index + 1} must be an object."
        for field in ("status", "date", "by"):
            if not nonempty_text(entry.get(field)):
                return f"Standing entry {index + 1} must have non-empty text for {field}."
        for field in ("reason", "source"):
            if field in entry and entry[field] is not None and not isinstance(entry[field], str):
                return f"Standing entry {index + 1} {field} must be text when provided."
    if "still_holds" in record and (
        not isinstance(record["still_holds"], list)
        or any(not isinstance(claim_id, str) for claim_id in record["still_holds"])
    ):
        return "Still-holds entries must be a list of text."
    return None


def lookup(query, records):
    wanted_id = query.strip()
    id_matches = [(name, rec) for name, rec in records if rec.get("claim_id") == wanted_id]
    if id_matches:
        return id_matches
    wanted_text = normalized(query)
    matches = []
    for name, rec in records:
        claim = rec.get("claim")
        if not isinstance(claim, dict):
            continue
        wordings = [claim.get("text")]
        also = claim.get("also_worded_as", [])
        if isinstance(also, list):
            wordings.extend(also)
        if any(isinstance(wording, str) and normalized(wording) == wanted_text for wording in wordings):
            matches.append((name, rec))
    return matches


def withdrawn_entry(record):
    owner_id = record.get("owner", {}).get("orcid")
    entries = record.get("standing", [])
    return next((entry for entry in reversed(entries)
                 if entry.get("status") == "withdrawn" and entry.get("by") == owner_id), None)


def fmt(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def answer_text(answer, record, records, query):
    status, _ = answer
    claim = record.get("claim", {}) if record else {}
    claim_text = claim.get("text", "") if isinstance(claim, dict) else ""
    if status == "unknown":
        return ["Unknown: no record. This does not mean the claim is safe."]
    if status == "cannot_answer":
        return ["Cannot answer", "The record is incomplete or violates the standing rules."]
    if status == "withdrawn":
        entry = withdrawn_entry(record) or {}
        date = str(entry.get("date", "unknown date"))[:10]
        owner = record.get("owner", {}).get("name", "unknown owner")
        lines = [f"REFUSED: {record['claim_id']} was withdrawn on {date} by {owner}."]
        lines.append("Why: " + (entry.get("reason") or "No reason recorded."))
        if record.get("evidence", {}).get("result_status") == "stands":
            lines.append("The underlying result still stands. You can rely on:")
        else:
            lines.append("You can rely on:")
        for claim_id in record.get("still_holds", []):
            related = [(n, r) for n, r in records if r.get("claim_id") == claim_id]
            if (len(related) == 1 and record_problem(related[0][1]) is None
                    and decide.decide(related[0][1], claim_id) == decide.STANDS):
                related_claim = related[0][1].get("claim", {}).get("text", "")
                lines.append(f"  - {claim_id}: {related_claim}")
            else:
                lines.append(f"{claim_id} is no longer listed: its own record does not say it stands.")
        return lines
    if status == "stands":
        plan, evidence = record.get("plan", {}), record.get("evidence", {})
        lines = [claim_text, f"Scope: {claim.get('scope', 'Not recorded.')}"]
        for value in evidence.get("values", []):
            lines.append(f"{value.get('name', 'value')}: {fmt(value.get('value', 'Not recorded'))}")
        lines.append(f"Evidence: {evidence.get('file', 'Not recorded.')}")
        lines.append(f"Claim ID: {record['claim_id']}")
        if plan.get("claim_in_plan") is False:
            lines.append("Stated after the result; not part of the registered plan.")
        return lines
    entries = record.get("standing", [])
    owner_id = record.get("owner", {}).get("orcid")
    owner_narrowings = [i for i, item in enumerate(entries)
                        if item.get("status") == "narrowed" and item.get("by") == owner_id]
    if status == "contested" and owner_narrowings:
        narrowed_index = owner_narrowings[-1]
        later_contests = [item for item in entries[narrowed_index + 1:]
                          if item.get("status") == "contested"]
        if later_contests:
            lines = []
            for item in [entries[narrowed_index], *later_contests]:
                label = "Narrowed" if item is entries[narrowed_index] else "Contested"
                lines.extend([
                    f"{label} on {str(item.get('date', 'unknown date'))[:10]} by {item.get('by', 'unknown')}.",
                    "Why: " + (item.get("reason") or "No reason recorded."),
                ])
            lines.append(claim_text)
            return lines
    relevant = [e for e in entries if e.get("status") in ("narrowed", "contested")]
    entry = relevant[-1] if relevant else {}
    lines = [f"{status.capitalize()} on {str(entry.get('date', 'unknown date'))[:10]} by {entry.get('by', 'unknown') }.",
             "Why: " + (entry.get("reason") or "No reason recorded."), claim_text]
    return lines


def json_pointer(document, pointer):
    if pointer == "":
        return document
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError(f"invalid JSON Pointer {pointer!r}")
    current = document
    for raw in pointer[1:].split("/"):
        i, token = 0, ""
        while i < len(raw):
            if raw[i] == "~":
                if i + 1 >= len(raw) or raw[i + 1] not in "01":
                    raise ValueError(f"invalid escape in JSON Pointer {pointer!r}")
                token += "~" if raw[i + 1] == "0" else "/"
                i += 2
            else:
                token += raw[i]
                i += 1
        if isinstance(current, list):
            if not token.isdigit() or (len(token) > 1 and token.startswith("0")):
                raise ValueError(f"invalid list index {token!r} in {pointer!r}")
            current = current[int(token)]
        elif isinstance(current, dict):
            current = current[token]
        else:
            raise ValueError(f"pointer {pointer!r} does not resolve")
    return current


def download(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError(f"URL must use https: {url}")
    with urlopen(url, timeout=15) as response:
        return response.read()


def verify_record(record):
    checks = []
    evidence = record["evidence"]
    sources = (("plan", record["plan"]), ("deviations log", record["deviations_log"]), ("evidence", evidence))
    source_docs = {}
    for label, source in sources:
        raw = download(source["file"])
        actual = hashlib.sha256(raw).hexdigest()
        if actual != source["sha256"]:
            raise ValueError(f"{label} SHA-256 mismatch")
        checks.append(f"{label} SHA-256: PASS")
        if label == "evidence":
            source_docs[label] = json.loads(raw.decode("utf-8"), parse_float=Decimal, parse_int=Decimal)
    places = evidence["decimal_places"]
    quantum = Decimal(1).scaleb(-int(places))
    for item in evidence["values"]:
        name = item["name"]
        try:
            raw_value = json_pointer(source_docs["evidence"], item["pointer"])
            if isinstance(raw_value, bool) or not isinstance(raw_value, (int, Decimal)):
                raise ValueError("pointer does not lead to a number")
            value = Decimal(raw_value).quantize(quantum, rounding=ROUND_HALF_UP)
            expected = Decimal(str(item["value"]))
            if value != expected:
                raise ValueError(f"value mismatch, found {value}, expected {expected}")
        except (KeyError, IndexError, TypeError, InvalidOperation, ValueError) as exc:
            raise ValueError(f"{name}: {exc}") from exc
        checks.append(f"{name}: PASS ({value})")
    return checks


def print_history(record):
    print("HISTORY - not for use as a current claim")
    print(record.get("claim", {}).get("text", ""))
    for entry in record.get("standing", []):
        print(f"{entry.get('status', 'unknown')} | {entry.get('date', 'unknown date')} | "
              f"{entry.get('by', 'unknown')} | {entry.get('reason') or 'No reason recorded.'} | "
              f"{entry.get('source') or 'No source recorded.'}")


def main(argv=None):
    safe_streams()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="claim ID or exact wording")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--claims-dir", type=Path, default=Path(__file__).resolve().parent / "claims")
    args = parser.parse_args(argv)
    records, failures = read_records(args.claims_dir)
    matches = lookup(args.query, records)
    if len(matches) > 1:
        names = ", ".join(name for name, _ in matches)
        print("Cannot answer")
        print(f"More than one record matches: {names}.")
        return 6
    if not matches:
        if failures:
            print("Cannot answer")
            print("Could not rule out a match because " + "; ".join(failures) + ".")
            return 6
        print("Unknown: no record. This does not mean the claim is safe.")
        return 5
    filename, record = matches[0]
    problem = record_problem(record)
    if problem:
        print("Cannot answer")
        print(problem)
        return 6
    if failures:
        for failure in failures:
            print(f"Warning: unreadable claim record {failure}.", file=sys.stderr)
    answer = decide.decide(record, record.get("claim_id"))
    verification_lines = []
    if args.verify and answer != decide.UNKNOWN:
        try:
            verification_lines = verify_record(record)
        except Exception as exc:
            print("Cannot answer")
            print(f"Verification failed: {exc}.")
            return 6
    for line in verification_lines:
        print(line)
    if args.verify and answer != decide.UNKNOWN:
        print("Not checked: the OSF timestamp and the source links.")
    for line in answer_text(answer, record, records, args.query):
        print(line)
    if args.history:
        print_history(record)
    return answer[1]


if __name__ == "__main__":
    raise SystemExit(main())
