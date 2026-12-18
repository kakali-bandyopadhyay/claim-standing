"""Write each claim record as an ordinary plain-text note.

The note template was drafted with Claude and reviewed by Kakali Bandyopadhyay.
Every fact in the record must appear in the note. An unknown field or code stops
the script, so nothing can be dropped without anyone noticing.
"""
import json
import re
from datetime import datetime
from pathlib import Path

CODES = {
    "canonical_wording_not_a_quotation": "This is a standard wording, not a quotation.",
    "before_result": "before the result was seen",
    "after_result": "after the result was seen",
    "not_applicable": "not a choice with a date",
    "author_statement_only": "only the author's own statement supports this",
    "inference_not_supported": "the result does not support the inference",
    "reported_result": "a reported result",
    "wording_corrected": "the wording was corrected",
    "stands": "still stands",
    "withdrawn": "was withdrawn",
}
NUMBER_NAMES = {"sharpe": "Sharpe ratio", "interval_low": "lower end of the interval", "interval_high": "upper end of the interval"}
FIELDS = {
    "": {"record_version", "claim_id", "claim", "owner", "plan", "deviations", "deviations_log", "evidence", "standing", "still_holds", "dependents"},
    "claim": {"text", "text_is", "scope", "decided_by", "decided_by_fixed_before_result", "also_worded_as", "stated_in"},
    "owner": {"name", "orcid"},
    "plan": {"registered", "doi", "registered_at", "timestamped_by", "file", "sha256", "claim_in_plan"},
    "deviations": {"id", "what", "decided", "decided_supported_by", "written_down", "effect_on_claim"},
    "deviations_log": {"file", "sha256", "entries_in_log", "listed_here"},
    "evidence": {"file", "sha256", "result_status", "values", "decimal_places"},
    "values": {"name", "pointer", "value"},
    "standing": {"status", "date", "by", "reason_type", "reason", "source"},
    "place": {"where", "relation", "can_be_edited"},
}


def known(name, item):
    extra = set(item) - FIELDS[name]
    if extra:
        raise ValueError(f"the note has no wording for {sorted(extra)} in {name or 'the record'}")


def when(text):
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    offset = moment.strftime("%z")
    zone = "UTC" if offset == "+0000" else f"UTC{offset[:3]}:{offset[3:]}"
    return f"{moment.day} {moment:%B %Y} at {moment:%H:%M:%S} ({zone})"


def edit(flag):
    return "can be edited" if flag else "cannot be edited"


def render_note(r):
    known("", r)
    for name in ("claim", "owner", "plan", "deviations_log", "evidence"):
        known(name, r[name])
    for name, items in (("deviations", r["deviations"]), ("standing", r["standing"]), ("values", r["evidence"]["values"]),
                        ("place", r["claim"]["stated_in"] + r["dependents"])):
        for item in items:
            known(name, item)
    claim, owner, plan, log, ev = r["claim"], r["owner"], r["plan"], r["deviations_log"], r["evidence"]
    out = [f"Note on the claim {r['claim_id']} (note format {r['record_version']})", ""]
    for s in r["standing"]:
        who = f"its owner, {owner['name']}" if s["by"] == owner["orcid"] else s["by"]
        verb = CODES[s["status"]]
        line = f'The claim "{claim["text"]}" {verb}'
        line += f" by {who}, on {when(s['date'])}." if s["status"] == "withdrawn" else f", as recorded by {who} on {when(s['date'])}."
        out += [line, f"Reason: {s['reason']} In short, {CODES[s['reason_type']]}. Source: {s['source']}", ""]
    out += [f"The underlying result {CODES[ev['result_status']]}."]
    if r["still_holds"]:
        out += [f"These claims from the same study are recorded separately as still holding: {', '.join(r['still_holds'])}."]
    out += ["", f"About the claim. {CODES[claim['text_is']]} Scope: {claim['scope']} How it is decided: {claim['decided_by']} "
            + ("That rule was fixed before the result was seen." if claim["decided_by_fixed_before_result"] else "That rule was not fixed before the result was seen.")]
    if claim["also_worded_as"]:
        out += ["It also appears in these words: " + " ".join(f'"{w}"' for w in claim["also_worded_as"])]
    out += ["It is stated in: " + "; ".join(f"{p['where']} (which {edit(p['can_be_edited'])})" for p in claim["stated_in"]) + "."]
    for d in r["dependents"]:
        out += [f"{d['where']} {d['relation']}, and {edit(d['can_be_edited'])}."]
    out += [f"The owner's ORCID iD is {owner['orcid']}.", ""]
    out += [f"The plan {'was registered' if plan['registered'] else 'was not registered'} on {when(plan['registered_at'])}, with the time recorded by {plan['timestamped_by']} (DOI {plan['doi']}). "
            + ("The claim was part of the plan." if plan["claim_in_plan"] else "The claim was not part of the plan.")
            + f" The plan is at {plan['file']} (SHA-256 {plan['sha256']}).", ""]
    out += [f"What changed from the plan ({log['listed_here']}; the full log has {log['entries_in_log']} entries):"]
    for d in r["deviations"]:
        line = f"- {d['id']}: {d['what']} Decided: {CODES[d['decided']]}"
        if "decided_supported_by" in d:
            line += f"; {CODES[d['decided_supported_by']]}"
        out += [line + f". Written down: {CODES[d['written_down']]}. Effect on the claim: {d['effect_on_claim']}"]
    out += [f"The full log is at {log['file']} (SHA-256 {log['sha256']}).", ""]
    numbers = "; ".join(f"{NUMBER_NAMES[v['name']]} {v['value']} (at {v['pointer']})" for v in ev["values"])
    out += [f"The numbers behind it, to {ev['decimal_places']} decimal places: {numbers}. They come from {ev['file']} (SHA-256 {ev['sha256']})."]
    return "\n".join(out) + "\n"


def missing_facts(record, note):
    """Return every value in the record that the note does not contain."""
    gone = []

    def walk(value, key=""):
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)
        elif isinstance(value, bool):
            pass  # yes/no fields become sentences; the tests check each one by flipping it
        elif isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT.*", value):
            if when(value) not in note:
                gone.append(value)
        elif value in CODES and key != "name":
            if CODES[value] not in note:
                gone.append(value)
        elif NUMBER_NAMES.get(value, str(value)) not in note:
            gone.append(value)

    walk(record)
    return gone


def make_notes(records_dir, output_dir):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(Path(records_dir).glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        note = render_note(record)
        gone = missing_facts(record, note)
        if gone:
            raise ValueError(f"{path.name}: the note leaves out {gone}")
        (output_dir / f"{record['claim_id']}.txt").write_text(note, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    make_notes(base.parent / "claims", base / "folders" / "A" / "claim-status")
