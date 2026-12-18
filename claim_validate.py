"""Validate claim-standing 0.1 records without accessing their source URLs."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys

try:
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError:
    Draft202012Validator = None
    FormatChecker = None


SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "claim-record-0.1.schema.json"


def orcid_valid(orcid: str) -> bool:
    """Check the ISO 7064 MOD 11,2 check digit of a syntactically valid ORCID."""
    if not isinstance(orcid, str) or len(orcid) != 19:
        return False
    compact = orcid.replace("-", "")
    if len(compact) != 16 or not compact[:15].isdigit() or compact[-1] not in "0123456789X":
        return False
    total = 0
    for digit in compact[:15]:
        total = (total + int(digit)) * 2
    check = (12 - total % 11) % 11
    expected = "X" if check == 10 else str(check)
    return compact[-1] == expected


def collect_paths(arguments: list[str]) -> list[Path]:
    paths: list[Path] = []
    for value in arguments:
        path = Path(value)
        if path.is_dir():
            paths.extend(sorted(child for child in path.glob("*.json") if child.is_file()))
        elif path.is_file():
            paths.append(path)
        else:
            paths.append(path)
    seen: set[Path] = set()
    result = []
    for path in paths:
        key = path.absolute()
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def schema_problems(record: object, validator: Draft202012Validator) -> list[str]:
    errors = sorted(validator.iter_errors(record), key=lambda error: (list(map(str, error.absolute_path)), error.message))
    return ["schema: " + error.message for error in errors]


def valid_zoned_datetime(value: object) -> bool:
    if not isinstance(value, str) or re.search(r"(?:Z|[+-]\d{2}:\d{2})$", value) is None:
        return False
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def validate_file(path: Path, validator: Draft202012Validator) -> list[str]:
    try:
        with path.open(encoding="utf-8") as source:
            record = json.load(source)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return [f"invalid JSON: {exc}"]

    problems = schema_problems(record, validator)
    if problems:
        return problems

    if not valid_zoned_datetime(record["plan"]["registered_at"]):
        problems.append("plan.registered_at must be an ISO 8601 date and time with a time zone")
    for index, entry in enumerate(record["standing"], 1):
        if not valid_zoned_datetime(entry["date"]):
            problems.append(f"standing entry {index} date must be an ISO 8601 date and time with a time zone")
    if problems:
        return problems

    if record["claim_id"] != path.stem:
        problems.append("claim_id must equal the file name without .json")

    if not orcid_valid(record["owner"]["orcid"]):
        problems.append("owner ORCID check digit is invalid")

    owner = record["owner"]["orcid"]
    for index, entry in enumerate(record["standing"], 1):
        if entry["status"] != "contested" and entry["by"] != owner:
            problems.append(f"standing entry {index}: only the owner may add status {entry['status']!r}")

    links: list[str] = []
    for field in ("still_holds", "replaces", "replaced_by"):
        links.extend(record.get(field, []))
    if links:
        folder_ids = set()
        try:
            for sibling in path.parent.glob("*.json"):
                if sibling == path:
                    folder_ids.add(record["claim_id"])
                    continue
                try:
                    with sibling.open(encoding="utf-8") as source:
                        sibling_record = json.load(source)
                    if isinstance(sibling_record, dict) and isinstance(sibling_record.get("claim_id"), str):
                        folder_ids.add(sibling_record["claim_id"])
                except (OSError, UnicodeError, json.JSONDecodeError):
                    continue
        except OSError:
            folder_ids = {record["claim_id"]}
        for target in sorted(set(links) - folder_ids):
            problems.append(f"linked claim ID {target!r} does not exist in the same folder")
    return problems


def main(argv: list[str] | None = None) -> int:
    if Draft202012Validator is None:
        print("Install the validator dependency with: python -m pip install -r requirements-validate.txt", file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="JSON record files or folders of JSON records")
    args = parser.parse_args(argv)
    try:
        with SCHEMA_PATH.open(encoding="utf-8") as source:
            schema = json.load(source)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Cannot load claim record schema: {exc}", file=sys.stderr)
        return 2

    failed = False
    for path in collect_paths(args.paths):
        problems = validate_file(path, validator)
        if problems:
            failed = True
            print(f"FAIL {path}: {'; '.join(problems)}")
        else:
            print(f"PASS {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
