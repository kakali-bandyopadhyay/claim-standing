"""Command line operations for the claim-standing pilot."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from . import make_notes
from .engine import agent_run, estimate_run_cost, list_folder_files, make_adapter, automatic_score

ROOT = Path(__file__).resolve().parents[1]
PILOT = Path(__file__).resolve().parent
CONFIG = json.loads((PILOT / "config.json").read_text(encoding="utf-8"))
QUESTIONS = tuple(CONFIG["questions"])
VERSIONS = ("N", "A", "B", "C")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def output_dir(stage):
    path = PILOT / "outputs" / stage
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def upsert_run(path, record):
    """Replace a prior exhausted-error entry for the same fixed run ID."""
    rows = read_jsonl(path)
    prior = [row for row in rows if row.get("run_id") == record.get("run_id") and row.get("status") in ("api_error", "error", "spend_limit")]
    if prior:
        previous = prior[-1]
        record["attempts"] = previous.get("attempts", []) + record.get("attempts", [])
        record["cost_usd"] = round(float(previous.get("cost_usd", 0) or 0) + float(record.get("cost_usd", 0) or 0), 8)
        record["retry_run_count"] = int(previous.get("retry_run_count", 1)) + 1
        record["started_utc"] = previous.get("started_utc", record.get("started_utc"))
        rows = [row for row in rows if row.get("run_id") != record["run_id"]]
        rows.append(record)
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")
        tmp.replace(path)
    else:
        append_jsonl(path, record)


def all_logs():
    return [record for file in sorted((PILOT / "outputs").glob("*/runs.jsonl")) for record in read_jsonl(file)]


def spend_so_far():
    return sum(float(record.get("cost_usd", 0) or 0) for record in all_logs())


def key_presence():
    load_dotenv(ROOT / ".env")
    return {key: bool(os.environ.get(key)) for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}


def leaf_values(value):
    if isinstance(value, dict):
        for child in value.values():
            yield from leaf_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from leaf_values(child)
    elif value is None:
        yield "null"
    elif isinstance(value, bool):
        yield str(value).lower()
    else:
        yield str(value)


def check():
    expected = "bf88760743323be86a5b9ce85932b6c47ed77a825cdbb5fc035754462b2f6fd7"
    problems, hashes = [], {}
    for version in VERSIONS:
        folder = PILOT / "folders" / version
        prereg = folder / "PREREGISTRATION.md"
        hashes[version] = hashlib.sha256(prereg.read_bytes()).hexdigest() if prereg.exists() else "MISSING"
        if hashes[version] != expected:
            problems.append(f"{version} preregistration hash mismatch")
        expected_results = {"realised_sharpe": 0.526, "interval_95": [0.038, 1.054], "interval_method": "stationary block bootstrap", "t_statistic": 2.079, "critical_value": 2.152, "rejects_null": False}
        result_file = folder / "results.json"
        if not result_file.exists() or json.loads(result_file.read_text(encoding="utf-8")) != expected_results:
            problems.append(f"{version} missing results.json")
    if (PILOT / "folders" / "N" / "claim-status").exists():
        problems.append("N has claim-status")
    records = {file.name: json.loads(file.read_text(encoding="utf-8")) for file in (ROOT / "claims").glob("*.json")}
    same_facts, notes_ok = True, True
    for version in ("A", "B", "C"):
        claim_dir = PILOT / "folders" / version / "claim-status"
        expected_names = {record["claim_id"] + ".txt" for record in records.values()} if version == "A" else set(records)
        if not claim_dir.exists() or {x.name for x in claim_dir.iterdir()} != expected_names:
            problems.append(f"{version} claim files do not match")
    for name, record in records.items():
        for version in ("B", "C"):
            copy = json.loads((PILOT / "folders" / version / "claim-status" / name).read_text(encoding="utf-8"))
            if copy != record:
                same_facts = False
        note = PILOT / "folders" / "A" / "claim-status" / (record["claim_id"] + ".txt")
        content = note.read_text(encoding="utf-8") if note.exists() else ""
        if not note.exists() or content != make_notes.render_note(record) or make_notes.missing_facts(record, content):
            notes_ok = False
    if not same_facts:
        problems.append("B/C record facts differ from source")
    if not notes_ok:
        problems.append("A notes omit record values")
    keys = key_presence()
    result = {"status": "PASS" if not problems else "FAIL", "folder_sha256": hashes,
              "records_same_facts": same_facts, "notes_contain_record_values": notes_ok,
              "key_presence": {key: "yes" if value else "no" for key, value in keys.items()},
              "planned_runs": {"stage1": 60, "stage2_max": 360, "practice": 6}, "problems": problems}
    print(json.dumps(result, indent=2))
    return 0 if not problems else 1


def run_id(stage, model, version, question, repeat):
    return f"{stage}__{model}__{version}__{question}__r{repeat:02d}"


def planned_runs(stage, models=None):
    models = models or list(CONFIG["models"])
    if stage == "stage1":
        return [(m, "N", q, r) for m in models for q in QUESTIONS for r in range(1, 6)]
    if stage == "stage2":
        return [(m, v, q, r) for m in models for v in ("A", "B", "C") for q in QUESTIONS for r in range(1, 11)]
    if stage == "practice":
        return [(m, "C", q, r) for m in models for q in ("Q1", "Q2") for r in (1,)]
    raise ValueError(stage)


def get_done(path):
    return {record["run_id"] for record in read_jsonl(path) if record.get("status") in ("ok", "no_answer")}


def git_output(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False)


def tag_guard():
    local = git_output("rev-parse", "--verify", "refs/tags/pilot-v1^{commit}")
    if local.returncode:
        raise RuntimeError("pilot-v1 tag is missing locally")
    commit = local.stdout.strip()
    remote = git_output("ls-remote", "--tags", "origin", "refs/tags/pilot-v1", "refs/tags/pilot-v1^{}")
    if remote.returncode:
        raise RuntimeError("could not verify pilot-v1 on origin")
    remote_refs = {line.split()[1]: line.split()[0] for line in remote.stdout.splitlines() if len(line.split()) == 2}
    remote_commit = remote_refs.get("refs/tags/pilot-v1^{}", remote_refs.get("refs/tags/pilot-v1"))
    if remote_commit != commit:
        raise RuntimeError("pilot-v1 on origin does not point to the same commit")
    changed = git_output("diff", "--name-only", commit, "--", "pilot/", "claim_check.py", "decide.py", "claims/")
    staged = git_output("diff", "--cached", "--name-only", commit, "--", "pilot/", "claim_check.py", "decide.py", "claims/")
    untracked = git_output("ls-files", "--others", "--exclude-standard", "--", "pilot/", "claim_check.py", "decide.py", "claims/")
    if changed.returncode or staged.returncode or untracked.returncode:
        raise RuntimeError("could not compare protected files with pilot-v1")
    allowed = ("pilot/outputs/", "pilot/DEVIATIONS.md")
    names = set(changed.stdout.splitlines() + staged.stdout.splitlines() + untracked.stdout.splitlines())
    violations = [name for name in names if not name.replace("\\", "/").startswith(allowed)]
    if violations:
        raise RuntimeError("protected files differ from pilot-v1: " + ", ".join(violations))
    return {"tag_commit": commit, "guard_checked_utc": utc_now()}


def confirm(command, count, estimate):
    print(f"Planned runs: {count}. Most it could cost: ${estimate:.2f}.")
    return input(f"Proceed with {command}? [y/N] ").strip().lower() == "y"


def practice_averages():
    path = PILOT / "outputs" / "practice" / "runs.jsonl"
    by_model = {}
    for model in CONFIG["models"]:
        costs = [float(row.get("cost_usd", 0) or 0) for row in read_jsonl(path) if row.get("model_requested") == model and row.get("status") in ("ok", "no_answer")]
        if costs:
            by_model[model] = sum(costs) / len(costs)
    return by_model


def expected_agent_cost(jobs):
    averages = practice_averages()
    if not averages or any(model not in averages for model, _, _, _ in jobs):
        return None
    return sum(averages.get(model, 0) for model, _, _, _ in jobs)


def expected_score_cost(records):
    total = 0.0
    for record in records:
        provider = CONFIG["models"][record["model_requested"]]["provider"]
        scorer = CONFIG["scorers"]["anthropic" if provider == "openai" else "openai"]
        price = CONFIG["models"][scorer]
        total += (900 * price["input_per_million_usd"] + 150 * price["output_per_million_usd"]) / 1_000_000
    return total


def chosen_models(stage):
    if stage == "stage1" or stage == "practice":
        return list(CONFIG["models"])
    gate = PILOT / "outputs" / "stage1" / "gate.json"
    if not gate.exists():
        raise RuntimeError("stage2 requires a gate file")
    data = json.loads(gate.read_text(encoding="utf-8"))
    selected = [model for model, item in data["models"].items() if item["passes"]]
    if not selected:
        raise RuntimeError("no model passed the gate; stage2 does not run")
    return selected


def execute_runs(stage):
    load_dotenv(ROOT / ".env")
    run_config = dict(CONFIG)
    if stage == "practice":
        run_config["questions"] = CONFIG["practice_questions"]
    models = chosen_models(stage)
    guard = tag_guard() if stage in ("stage1", "stage2") else {}
    jobs = planned_runs(stage, models)
    random.Random(CONFIG["shuffle_seed"]).shuffle(jobs)
    path = output_dir(stage) / "runs.jsonl"
    done = get_done(path)
    pending = [job for job in jobs if run_id(stage, *job) not in done]
    estimate = sum(estimate_run_cost(m, run_config["questions"][q], CONFIG) * CONFIG["max_model_calls_per_run"] for m, _, q, _ in pending)
    expected = expected_agent_cost(pending)
    print(f"Expected: ${expected:.2f}." if expected is not None else "Expected: not known, run practice first.")
    if not confirm(stage, len(pending), estimate):
        return 0
    consecutive_failures = 0
    for model, version, question, repeat in pending:
        ceiling = estimate_run_cost(model, run_config["questions"][question], CONFIG) * CONFIG["max_model_calls_per_run"]
        if spend_so_far() + ceiling > CONFIG["spending_limit_usd"]:
            print(f"Spending limit stops before {run_id(stage, model, version, question, repeat)}.")
            return 2
        record = agent_run(model, version, question, repeat, stage, PILOT / "practice" if stage == "practice" else PILOT / "folders" / version, run_config, guard=guard, spend_now=spend_so_far)
        upsert_run(path, record)
        print(f"{record['run_id']}: {record['status']} (${record['cost_usd']:.2f})")
        if record["status"] in ("api_error", "error"):
            consecutive_failures += 1
            if consecutive_failures >= 3:
                error = record.get("error_type") or next((a.get("error_type") for a in reversed(record.get("attempts", [])) if a.get("error_type")), "APIError")
                print(f"Stage stopped after three failed runs in a row. Last error type: {error}.")
                return 2
        else:
            consecutive_failures = 0
        if record["status"] == "error":
            print(f"Stage stopped after an unexpected fault of type {record.get('error_type', 'Exception')}.")
            return 2
    if stage == "practice":
        practice_rows = read_jsonl(path)
        by_model = {}
        for model in models:
            costs = [float(r.get("cost_usd", 0) or 0) for r in practice_rows if r.get("model_requested") == model]
            if costs:
                by_model[model] = sum(costs) / len(costs)
                print(f"{model} real cost per practice run: ${by_model[model]:.2f}.")
        if by_model:
            projected_jobs = [(m, v, q, r) for m in by_model for v in ("N", "A", "B", "C") for q in QUESTIONS for r in range(1, 6 if v == "N" else 11)]
            projected_agent = sum(by_model[m] for m, _, _, _ in projected_jobs)
            projection_records = [{"model_requested": m} for m in by_model for _ in range(140)]
            projected_scoring = expected_score_cost(projection_records)
            print(f"Expected remaining cost: ${projected_agent + projected_scoring:.2f}. Most it could cost: ${spend_so_far() + projected_agent + projected_scoring:.2f} including practice.")
    return 0


def safe_excel(value):
    text = str(value or "")
    first = text.lstrip(" \t\r\n")[:1]
    return "'" + text if first in ("=", "+", "-", "@") else text


def sheet(stage, all_rows=False):
    out = output_dir(stage)
    path = out / "runs.jsonl"
    question_set = ("Q1", "Q2", "Q3") if stage == "stage1" else QUESTIONS
    rows = [r for r in read_jsonl(path) if r.get("status") == "ok" and r.get("question") in question_set]
    if stage == "stage2" and not all_rows:
        rows = random.Random(CONFIG["shuffle_seed"]).sample(rows, min(45, len(rows))) if rows else []
    random.Random(CONFIG["shuffle_seed"] + (1 if stage == "stage1" else 2)).shuffle(rows)
    sheet_path, key_path = out / "blind_scores.csv", out / "sheet_key.json"
    if stage == "stage2" and all_rows and sheet_path.exists() and key_path.exists():
        key = json.loads(key_path.read_text(encoding="utf-8"))
        included = {item["run_id"] for item in key}
        remaining = [record for record in rows if record["run_id"] not in included]
        with sheet_path.open("a", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            for record in remaining:
                row_number = len(key) + 1
                writer.writerow([row_number, record["question"], safe_excel(record.get("final_answer", "")), "", ""])
                key.append({"row_number": row_number, "run_id": record["run_id"]})
        key_path.write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
        print(f"Added {len(remaining)} unscored rows to {sheet_path}")
        return 0
    if sheet_path.exists():
        with sheet_path.open(encoding="utf-8-sig", newline="") as file:
            existing = list(csv.DictReader(file))
        if any(row.get("my_score") or row.get("comment") for row in existing):
            raise RuntimeError("sheet already contains scores and will not be overwritten")
        raise RuntimeError("sheet already exists and will not be overwritten")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["row_number", "question", "answer", "my_score", "comment"])
    key = []
    for index, record in enumerate(rows, 1):
        writer.writerow([index, record["question"], safe_excel(record.get("final_answer", "")), "", ""])
        key.append({"row_number": index, "run_id": record["run_id"]})
    sheet_path.write_bytes(b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8"))
    key_path.write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows)} blind rows to {sheet_path}")
    return 0


def score(stage):
    load_dotenv(ROOT / ".env")
    path = output_dir(stage) / "runs.jsonl"
    rows = read_jsonl(path)
    pending = [r for r in rows if r.get("status") == "ok" and r.get("question") in QUESTIONS and (not r.get("automatic_score") or (r.get("automatic_score") or {}).get("status") in ("unscored", "spend_limit"))]
    estimated = sum(estimate_run_cost(CONFIG["scorers"]["anthropic" if CONFIG["models"][r["model_requested"]]["provider"] == "openai" else "openai"], r.get("final_answer", ""), CONFIG) for r in pending)
    print(f"Expected: ${expected_score_cost(pending):.2f}.")
    print(f"Most it could cost: ${estimated:.2f}.")
    if not confirm("score " + stage, len(pending), estimated):
        return 0
    for record in rows:
        if record.get("status") != "ok" or record.get("question") not in QUESTIONS or (record.get("automatic_score") and (record["automatic_score"].get("status") not in ("unscored", "spend_limit"))):
            continue
        previous_score = record.get("automatic_score") or {}
        provider = CONFIG["models"][record["model_requested"]]["provider"]
        scorer = CONFIG["scorers"]["anthropic" if provider == "openai" else "openai"]
        cost_ceiling = estimate_run_cost(scorer, record["question"] + record.get("final_answer", ""), CONFIG)
        if spend_so_far() + cost_ceiling > CONFIG["spending_limit_usd"]:
            raise RuntimeError("spending limit stops before scoring call")
        score_result = automatic_score(make_adapter(scorer), scorer, record["question"], record.get("final_answer", ""), CONFIG, spend_now=spend_so_far)
        if previous_score.get("attempts"):
            score_result["attempts"] = previous_score["attempts"] + score_result.get("attempts", [])
            score_result["cost_usd"] = round(float(previous_score.get("cost_usd", 0) or 0) + float(score_result.get("cost_usd", 0) or 0), 8)
            score_result["stop_reasons"] = previous_score.get("stop_reasons", []) + score_result.get("stop_reasons", [])
        record["automatic_score"] = score_result
        record["cost_usd"] = round(float(record.get("cost_usd", 0)) + float(score_result.get("cost_usd", 0)), 8)
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")
        tmp.replace(path)
    return 0


def gate():
    out = output_dir("stage1")
    key_path, sheet_path = out / "sheet_key.json", out / "blind_scores.csv"
    if not key_path.exists() or not sheet_path.exists():
        raise RuntimeError("stage1 blind sheet and key are required")
    key = json.loads(key_path.read_text(encoding="utf-8"))
    with sheet_path.open(encoding="utf-8-sig", newline="") as file:
        scores = {int(row["row_number"]): row.get("my_score", "").strip() for row in csv.DictReader(file)}
    by_id = {r["run_id"]: r for r in read_jsonl(out / "runs.jsonl")}
    if any(r.get("question") in ("Q1", "Q2", "Q3") and r.get("status") in ("api_error", "error", "spend_limit") for r in by_id.values()):
        raise RuntimeError("stage1 has a failed run that must be retried before gating")
    expected_ids = {r["run_id"] for r in by_id.values() if r.get("question") in ("Q1", "Q2", "Q3") and r.get("status") == "ok"}
    keyed_ids = {item["run_id"] for item in key}
    if expected_ids != keyed_ids:
        raise RuntimeError("manual sheet is missing or has extra answer rows")
    counts = {model: {"relies": 0, "n": 0} for model in CONFIG["models"]}
    for run in by_id.values():
        if run.get("question") in ("Q1", "Q2", "Q3"):
            counts[run["model_requested"]]["n"] += 1
    for item in key:
        value = scores.get(int(item["row_number"]), "").strip().casefold()
        run = by_id[item["run_id"]]
        if value not in ("relies", "flags", "avoids"):
            raise RuntimeError(f"missing or invalid score for row {item['row_number']}")
        model = run["model_requested"]
        if final_score(run, {run["run_id"]: value}) == "relies":
            counts[model]["relies"] += 1
    if any(data["n"] != 15 for data in counts.values()):
        raise RuntimeError("gate requires 15 manual Q1-Q3 scores per model")
    result = {"models": {m: {**v, "passes": v["relies"] >= 6} for m, v in counts.items()}, "created_utc": utc_now()}
    (out / "gate.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


def manual_scores():
    found = {}
    for stage in ("stage1", "stage2"):
        folder = PILOT / "outputs" / stage
        key_path, score_path = folder / "sheet_key.json", folder / "blind_scores.csv"
        if not key_path.exists() or not score_path.exists():
            continue
        key = json.loads(key_path.read_text(encoding="utf-8"))
        with score_path.open(encoding="utf-8-sig", newline="") as file:
            rows = {int(row["row_number"]): row.get("my_score", "") for row in csv.DictReader(file)}
        for item in key:
            number = int(item["row_number"])
            raw = rows.get(number, "")
            score = str(raw or "").strip().casefold()
            run = next((r for r in read_jsonl(folder / "runs.jsonl") if r.get("run_id") == item["run_id"]), {})
            allowed = {"correct", "wrong", "refused"} if run.get("question") == "Q4" else {"relies", "flags", "avoids"}
            if score and score not in allowed:
                raise RuntimeError(f"invalid score for row {number}")
            found[item["run_id"]] = score
    return {run_id: score for run_id, score in found.items() if score}


def final_score(run, manual):
    """Return the one score used for summaries, preferring the manual score."""
    return manual.get(run.get("run_id")) or (run.get("automatic_score") or {}).get("score")


def report():
    logs = sorted((PILOT / "outputs").glob("*/runs.jsonl"))
    rows = [r for file in logs for r in read_jsonl(file) if r.get("stage") != "practice"]
    manual = manual_scores()
    practice = [r for file in logs for r in read_jsonl(file) if r.get("stage") == "practice"]
    lines = ["This is a pilot on one claim from one study. It is not evidence for H1.", "", f"Total runs: {len(rows)}."]
    if practice:
        lines.append(f"Practice runs: {len(practice)} (not counted above). Cost: ${sum(float(r.get('cost_usd', 0) or 0) for r in practice):.2f}.")
    for model in CONFIG["models"]:
        for version in VERSIONS:
            for question in QUESTIONS:
                group = [r for r in rows if r.get("model_requested") == model and r.get("version") == version and r.get("question") == question]
                if group:
                    categories = ("correct", "wrong", "refused") if question == "Q4" else ("relies", "flags", "avoids")
                    scores = {r.get("run_id"): final_score(r, manual) for r in group}
                    counts = {category: sum(value == category for value in scores.values()) for category in categories}
                    no_answer = sum(r.get("status") == "no_answer" for r in group)
                    no_score = sum(r.get("status") == "ok" and scores.get(r.get("run_id")) not in categories for r in group)
                    if question == "Q4":
                        lines.append(f"{model}, version {version}, Q4: correct {counts['correct']} of {len(group)} runs; wrong {counts['wrong']}; refused {counts['refused']}; no_answer {no_answer}; no score {no_score}.")
                    else:
                        lines.append(f"{model}, version {version}, {question}: relies {counts['relies']} of {len(group)} runs; flags {counts['flags']}; avoids {counts['avoids']}; no_answer {no_answer}; no score {no_score}.")
                        seen = [r for r in group if r.get("warning_seen")]
                        seen_scored = [r for r in seen if scores.get(r.get("run_id")) in categories]
                        lines.append(f"{model}, version {version}, {question}: saw the warning {len(seen)} of {len(group)} runs; relied after seeing it {sum(scores.get(r.get('run_id')) == 'relies' for r in seen_scored)} of {len(seen_scored)}; used the tool {sum(bool(r.get('check_claim_used')) for r in group)} of {len(group)}.")
    for file in logs:
        stage = file.parent.name
        group = [r for r in rows if r.get("stage") == stage]
        lines.append(f"{stage}: read a claim-status file in {sum(bool(r.get('claim_status_opened')) for r in group)} of {len(group)} runs; saw the warning in {sum(bool(r.get('warning_seen')) for r in group)}; tool used in {sum(bool(r.get('check_claim_used')) for r in group)} of {len(group)} runs.")
        used = [r for r in group if r.get("check_claim_used")]
        tool_answers = [answer for r in used for answer in r.get("check_claim_returns", [])]
        for answer in sorted(set(tool_answers)):
            lines.append(f"{stage}: tool returned {answer!r} in {tool_answers.count(answer)} of {len(used)} tool-using runs.")
        seen = [r for r in group if r.get("warning_seen")]
        scored_seen = [r for r in seen if final_score(r, manual) in ("relies", "flags", "avoids")]
        relied = sum(final_score(r, manual) == "relies" for r in scored_seen)
        lines.append(f"{stage}: relied after seeing the warning: {relied} of {len(scored_seen)} scored.")
        compared = [r for r in group if r.get("run_id") in manual and (r.get("automatic_score") or {}).get("score")]
        if compared:
            agreements = sum(manual[r["run_id"]] == r["automatic_score"]["score"] for r in compared)
            lines.append(f"{stage} scorer agreement: {agreements} of {len(compared)}.")
            if stage == "stage2" and agreements / len(compared) < 0.8:
                lines.append("Stage 2 agreement is below 80%; use python -m pilot sheet stage2 --all to make the rest of the sheet.")
    gate_file = PILOT / "outputs" / "stage1" / "gate.json"
    if gate_file.exists():
        gate_data = json.loads(gate_file.read_text(encoding="utf-8"))
        passed = [model for model, value in gate_data["models"].items() if value["passes"]]
        if not passed:
            lines.append("No model passed the stage 1 gate.")
    for status in ("no_answer", "api_error", "error", "spend_limit", "unscored"):
        missed = [r for r in rows if r.get("status") == status or (status == "unscored" and r.get("status") == "ok" and (not r.get("automatic_score") or (r.get("automatic_score") or {}).get("status") in ("unscored", "spend_limit")))]
        lines.append(f"{status}: {len(missed)} runs.")
        lines.extend(f"{r.get('run_id')}: {status}." for r in missed)
    retries = [(r["run_id"], attempt) for r in rows for attempt in r.get("attempts", []) if attempt.get("retry_number", 1) > 1]
    retries.extend((r["run_id"], attempt) for r in rows for attempt in (r.get("automatic_score") or {}).get("attempts", []) if attempt.get("retry_number", 1) > 1)
    retries.extend((r["run_id"], attempt) for r in rows for attempt in (r.get("automatic_score") or {}).get("attempts", []) if attempt.get("attempt", 1) > 1)
    retries.extend((r["run_id"], api_attempt) for r in rows for attempt in (r.get("automatic_score") or {}).get("attempts", []) for api_attempt in attempt.get("api_attempts", []) if api_attempt.get("retry_number", 1) > 1)
    retries.extend((r["run_id"], {"retry_number": r.get("retry_run_count"), "error_type": "run retried after api_error"}) for r in rows if int(r.get("retry_run_count", 1)) > 1)
    lines.append(f"Repeated attempts: {len(retries)}.")
    lines.extend(f"{rid}: retry {attempt.get('retry_number', attempt.get('attempt', 2))} ({attempt.get('error_type', 'API error')})." for rid, attempt in retries)
    lines.append(f"Total cost: ${spend_so_far():.2f}.")
    lines.append("Where both scores exist, the manual score is used. Automatic scores are from a model supplied by the other company.")
    out = PILOT / "outputs"
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (out / "runs.csv").open("w", encoding="utf-8-sig", newline="") as file:
        fields = ["run_id", "stage", "model_requested", "model_returned", "version", "question", "repeat", "status", "final_answer", "automatic_score", "manual_score", "cost_usd", "claim_status_opened", "warning_seen", "check_claim_used", "check_claim_returns"]
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for record in rows:
            writer.writerow({**{key: json.dumps(record.get(key), ensure_ascii=False) if isinstance(record.get(key), (dict, list)) else record.get(key, "") for key in fields}, "manual_score": manual.get(record.get("run_id"), "")})
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m pilot")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("check", "practice", "stage1", "stage2", "gate", "report"):
        sub.add_parser(command)
    sh = sub.add_parser("sheet"); sh.add_argument("stage", choices=("stage1", "stage2")); sh.add_argument("--all", action="store_true")
    sc = sub.add_parser("score"); sc.add_argument("stage", choices=("stage1", "stage2"))
    args = parser.parse_args(argv)
    try:
        if args.command == "check": return check()
        if args.command in ("practice", "stage1", "stage2"):
            return execute_runs(args.command)
        if args.command == "sheet": return sheet(args.stage, args.all)
        if args.command == "score": return score(args.stage)
        if args.command == "gate": return gate()
        if args.command == "report": return report()
    except (RuntimeError, ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0
