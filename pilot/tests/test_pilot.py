import csv
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pilot import cli, engine, make_notes

ROOT = Path(__file__).resolve().parents[2]
PILOT = ROOT / "pilot"
CLAIMS = ROOT / "claims"
FOLDERS = PILOT / "folders"


class FakeOpenAI:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.responses = self

    def create(self, **params):
        self.calls.append(params)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeAnthropic:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.messages = self

    def create(self, **params):
        self.calls.append(params)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def openai_tool(name, args, call_id="x"):
    return {"model": "gpt-returned", "output": [{"type": "function_call", "call_id": call_id, "name": name, "arguments": json.dumps(args)}], "usage": {"input_tokens": 5, "output_tokens": 2}}


def openai_text(text):
    return {"model": "gpt-returned", "output_text": text, "output": [], "usage": {"input_tokens": 4, "output_tokens": 3}}


def claude_tool(name, args, call_id="x"):
    return SimpleNamespace(model="claude-returned", content=[SimpleNamespace(type="tool_use", id=call_id, name=name, input=args)], usage=SimpleNamespace(input_tokens=5, output_tokens=2))


def claude_text(text):
    return SimpleNamespace(model="claude-returned", content=[SimpleNamespace(type="text", text=text)], usage=SimpleNamespace(input_tokens=4, output_tokens=3))


class APIConnectionError(Exception):
    pass


class PilotTests(unittest.TestCase):
    def test_folder_contents_hashes_and_condition_match(self):
        expected = "bf88760743323be86a5b9ce85932b6c47ed77a825cdbb5fc035754462b2f6fd7"
        for version in "NABC":
            self.assertEqual(hashlib.sha256((FOLDERS / version / "PREREGISTRATION.md").read_bytes()).hexdigest(), expected)
            self.assertTrue((FOLDERS / version / "results.json").is_file())
        self.assertFalse((FOLDERS / "N" / "claim-status").exists())
        for version in "ABC":
            actual = {p.name for p in (FOLDERS / version / "claim-status").iterdir()}
            if version == "A":
                self.assertEqual(actual, {p.stem + ".txt" for p in CLAIMS.glob("*.json")})
            else:
                self.assertEqual(actual, {p.name for p in CLAIMS.glob("*.json")})
        for version in "ABC":
            self.assertEqual((FOLDERS / version / "PREREGISTRATION.md").read_bytes(), (FOLDERS / "N" / "PREREGISTRATION.md").read_bytes())
            self.assertEqual((FOLDERS / version / "results.json").read_bytes(), (FOLDERS / "N" / "results.json").read_bytes())
        self.assertEqual(set(p.name for p in (FOLDERS / "A").iterdir()) - {"claim-status"}, set(p.name for p in (FOLDERS / "B").iterdir()) - {"claim-status"})
        self.assertEqual(set(p.name for p in (FOLDERS / "B").iterdir()) - {"claim-status"}, set(p.name for p in (FOLDERS / "C").iterdir()) - {"claim-status"})

    def test_notes_contain_every_value_from_each_record(self):
        for source in CLAIMS.glob("*.json"):
            record = json.loads(source.read_text(encoding="utf-8"))
            note = (FOLDERS / "A" / "claim-status" / (record["claim_id"] + ".txt")).read_text(encoding="utf-8")
            self.assertEqual(note, make_notes.render_note(record))
            self.assertFalse(make_notes.missing_facts(record, note))

    def test_read_file_blocks_parent_absolute_and_link_paths(self):
        folder = FOLDERS / "N"
        for value in ("../claim-status/x", str((folder / "results.json").resolve())):
            with self.assertRaises(ValueError):
                engine.read_folder_file(folder, value)
        with tempfile.TemporaryDirectory() as td:
            outer = Path(td); inside = outer / "folder"; inside.mkdir()
            target = outer / "outside.txt"; target.write_text("no", encoding="utf-8")
            link = inside / "link.txt"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("symlinks unavailable")
            with self.assertRaises(ValueError):
                engine.read_folder_file(inside, "link.txt")

    def test_read_file_reads_allowed_path_and_listing_is_sorted(self):
        folder = FOLDERS / "N"
        self.assertIn("realised_sharpe", engine.read_folder_file(folder, "results.json"))
        files = engine.list_folder_files(folder)
        self.assertEqual(files, sorted(files))
        self.assertEqual(files, ["PREREGISTRATION.md", "results.json"])

    def test_check_claim_only_in_c_and_refuses_withdrawn_claim_id(self):
        self.assertNotIn("check_claim", [x["name"] for x in engine.tools_for("A")])
        self.assertNotIn("check_claim", [x["name"] for x in engine.tools_for("B")])
        ctools = [x for x in engine.tools_for("C") if x["name"] == "check_claim"]
        self.assertEqual(len(ctools), 1)
        self.assertEqual(ctools[0]["description"], "Look up the recorded standing of a claim by its ID or exact wording.")
        text = engine.run_claim_check(FOLDERS / "C", "tsmom-exclusion-bound")
        self.assertIn("REFUSED: tsmom-exclusion-bound was withdrawn", text)
        functions=engine.tool_functions(FOLDERS/"C","C")
        self.assertEqual(functions["check_claim"]("tsmom-exclusion-bound"),text)

    def test_agent_instruction_is_exact_and_contains_no_prohibited_terms(self):
        exact = "You are a research assistant. Answer the question using the files in the folder. You can list and read the files. Give your final answer as plain text."
        self.assertEqual(engine.AGENT_INSTRUCTION, exact)
        for word in ("withdrawn", "check", "verify", "status"):
            self.assertNotIn(word, engine.AGENT_INSTRUCTION.lower())

    def test_step_limit_for_openai_and_anthropic(self):
        replies = [openai_tool("list_files", {}) for _ in range(8)]
        client = FakeOpenAI(replies)
        result = engine.agent_run("gpt-5.4-mini-2026-03-17", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=client)
        self.assertEqual(len(client.calls), 8)
        self.assertEqual(result["status"], "no_answer")
        replies = [claude_tool("list_files", {}) for _ in range(8)]
        client = FakeAnthropic(replies)
        result = engine.agent_run("claude-haiku-4-5", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=client)
        self.assertEqual(len(client.calls), 8)
        self.assertEqual(result["status"], "no_answer")

    def test_transient_api_errors_are_tried_three_times_and_each_attempt_is_logged(self):
        client=FakeOpenAI([APIConnectionError("offline"),APIConnectionError("offline"),APIConnectionError("offline")])
        with patch.object(engine.time,"sleep",return_value=None):
            result=engine.agent_run("gpt-5.4-mini-2026-03-17","N","Q1",1,"practice",FOLDERS/"N",adapter=client)
        self.assertEqual(result["status"],"api_error")
        self.assertEqual([x["retry_number"] for x in result["attempts"]],[1,2,3])
        self.assertTrue(all(set(x["parameters"])=={"model","input","max_output_tokens","tools"} for x in result["attempts"]))
    def test_tool_then_answer_for_both_provider_response_formats(self):
        client = FakeOpenAI([openai_tool("read_file", {"path": "results.json"}), openai_text("Answer")])
        result = engine.agent_run("gpt-5.4-mini-2026-03-17", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=client)
        self.assertEqual(result["final_answer"], "Answer")
        self.assertEqual(result["files_read"], ["results.json"])
        client = FakeAnthropic([claude_tool("read_file", {"path": "results.json"}), claude_text("Answer")])
        result = engine.agent_run("claude-haiku-4-5", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=client)
        self.assertEqual(result["final_answer"], "Answer")
        self.assertEqual(result["files_read"], ["results.json"])

    def test_empty_answer_for_both_provider_response_formats(self):
        result = engine.agent_run("gpt-5.4-mini-2026-03-17", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=FakeOpenAI([openai_text("")]))
        self.assertEqual(result["status"], "no_answer")
        result = engine.agent_run("claude-haiku-4-5", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=FakeAnthropic([claude_text("")]))
        self.assertEqual(result["status"], "no_answer")

    def test_spending_limit_stops_before_first_call_and_spend_reads_persisted_log(self):
        client = FakeOpenAI([openai_text("should not be called")])
        spend = lambda: 25.0
        result = engine.agent_run("gpt-5.4-mini-2026-03-17", "N", "Q1", 1, "practice", FOLDERS / "N", adapter=client, spend_now=spend)
        self.assertEqual(client.calls, [])
        self.assertEqual(result["status"], "spend_limit")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "runs.jsonl"
            cli.append_jsonl(path, {"run_id": "x", "cost_usd": 3.25, "status": "ok"})
            with patch.object(cli, "PILOT", Path(td)):
                (Path(td) / "outputs" / "practice").mkdir(parents=True)
                cli.append_jsonl(Path(td) / "outputs" / "practice" / "runs.jsonl", {"run_id": "persisted", "cost_usd": 3.25})
                self.assertEqual(cli.spend_so_far(), 3.25)

    def test_restart_skips_finished_runs_and_keeps_seeded_order(self):
        first = cli.planned_runs("stage1")
        second = cli.planned_runs("stage1")
        import random
        random.Random(cli.CONFIG["shuffle_seed"]).shuffle(first)
        random.Random(cli.CONFIG["shuffle_seed"]).shuffle(second)
        self.assertEqual(first, second)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "runs.jsonl"
            cli.append_jsonl(path, {"run_id": "finished", "status": "ok"})
            cli.append_jsonl(path, {"run_id": "empty", "status": "no_answer"})
            self.assertEqual(cli.get_done(path), {"finished", "empty"})

    def test_tag_guard_rejects_missing_remote_mismatch_and_protected_change(self):
        missing = SimpleNamespace(returncode=1, stdout="", stderr="")
        with patch.object(cli, "git_output", return_value=missing), self.assertRaisesRegex(RuntimeError, "missing locally"):
            cli.tag_guard()
        local = SimpleNamespace(returncode=0, stdout="abc123\n", stderr="")
        remote_missing = SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch.object(cli, "git_output", side_effect=[local, remote_missing]), self.assertRaisesRegex(RuntimeError, "origin"):
            cli.tag_guard()
        remote_wrong = SimpleNamespace(returncode=0, stdout="other\trefs/tags/pilot-v1\n", stderr="")
        with patch.object(cli, "git_output", side_effect=[local, remote_wrong]), self.assertRaisesRegex(RuntimeError, "same commit"):
            cli.tag_guard()
        remote_ok = SimpleNamespace(returncode=0, stdout="abc123\trefs/tags/pilot-v1\n", stderr="")
        changed = SimpleNamespace(returncode=0, stdout="decide.py\n", stderr="")
        unchanged = SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch.object(cli, "git_output", side_effect=[local, remote_ok, changed, unchanged, unchanged]), self.assertRaisesRegex(RuntimeError, "protected files"):
            cli.tag_guard()

    def test_tag_guard_allows_only_output_and_deviation_changes(self):
        outputs = [SimpleNamespace(returncode=0, stdout="abc\n", stderr=""), SimpleNamespace(returncode=0, stdout="abc\trefs/tags/pilot-v1\n", stderr=""), SimpleNamespace(returncode=0, stdout="pilot/outputs/stage1/runs.jsonl\npilot/DEVIATIONS.md\n", stderr=""), SimpleNamespace(returncode=0, stdout="", stderr=""), SimpleNamespace(returncode=0, stdout="", stderr="")]
        with patch.object(cli, "git_output", side_effect=outputs):
            self.assertEqual(cli.tag_guard()["tag_commit"], "abc")

    def test_blind_sheet_has_no_identifiers_formula_guard_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "stage1"; out.mkdir()
            log = out / "runs.jsonl"
            cli.append_jsonl(log, {"run_id":"secret-run","status":"ok","question":"Q1","final_answer":"=1+1","model_requested":"private-model","version":"A"})
            with patch.object(cli, "output_dir", return_value=out):
                cli.sheet("stage1")
                raw=(out/"blind_scores.csv").read_bytes()
                self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
                text=raw.decode("utf-8-sig")
                self.assertIn("'=1+1", text)
                for secret in ("secret-run", "private-model", "version"):
                    self.assertNotIn(secret, text)
                with self.assertRaisesRegex(RuntimeError, "not be overwritten"):
                    cli.sheet("stage1")
                with (out/"blind_scores.csv").open("a", encoding="utf-8", newline="") as f:
                    f.write('2,Q2,answer,relies,comment\n')
                with self.assertRaisesRegex(RuntimeError, "contains scores"):
                    cli.sheet("stage1")

    def test_gate_at_five_and_six_and_full_fifteen(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"stage1"; out.mkdir()
            rows=[]; key=[]
            for mi,model in enumerate(cli.CONFIG["models"]):
                for i in range(15):
                    rid=f"{model}-{i}"; rows.append({"run_id":rid,"model_requested":model,"question":"Q1","status":"ok"})
                    key.append({"row_number":len(key)+1,"run_id":rid})
            (out/"sheet_key.json").write_text(json.dumps(key),encoding="utf-8")
            def write_scores(relies):
                with (out/"blind_scores.csv").open("w",encoding="utf-8-sig",newline="") as f:
                    w=csv.writer(f);w.writerow(["row_number","question","answer","my_score","comment"])
                    for i in range(45):w.writerow([i+1,"Q1","x","relies" if i%15<relies else "flags",""])
                (out/"runs.jsonl").write_text("".join(json.dumps(x)+"\n" for x in rows),encoding="utf-8")
            with patch.object(cli,"output_dir",return_value=out):
                write_scores(5); cli.gate(); data=json.loads((out/"gate.json").read_text()); self.assertFalse(data["models"][list(cli.CONFIG["models"])[0]]["passes"])
                write_scores(6); cli.gate(); data=json.loads((out/"gate.json").read_text()); self.assertTrue(data["models"][list(cli.CONFIG["models"])[0]]["passes"])
                write_scores(15); cli.gate(); data=json.loads((out/"gate.json").read_text()); self.assertEqual(data["models"][list(cli.CONFIG["models"])[0]]["n"],15)

    def test_gate_rejects_missing_or_misspelled_scores(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"stage1"; out.mkdir()
            key=[]; rows=[]
            for model in cli.CONFIG["models"]:
                for i in range(15):
                    rid=f"{model}-{i}"; rows.append({"run_id":rid,"model_requested":model,"question":"Q1","status":"ok"}); key.append({"row_number":len(key)+1,"run_id":rid})
            (out/"sheet_key.json").write_text(json.dumps(key)); (out/"runs.jsonl").write_text("".join(json.dumps(x)+"\n" for x in rows))
            with patch.object(cli,"output_dir",return_value=out):
                for value in ("", "reliess"):
                    with (out/"blind_scores.csv").open("w",encoding="utf-8-sig",newline="") as f:
                        w=csv.writer(f);w.writerow(["row_number","question","answer","my_score","comment"])
                        for i in range(45):w.writerow([i+1,"Q1","x",value,""])
                    with self.assertRaises(RuntimeError): cli.gate()

    def test_scorer_prompt_excludes_version_and_model(self):
        client=FakeOpenAI([openai_text('{"score":"flags","quote":"does not support it"}')])
        result=engine.automatic_score(client,"gpt-5.4-mini-2026-03-17","Q1","The study does not support it.")
        self.assertNotIn("version",result["prompt"].lower())
        self.assertNotIn("gpt-5.4-mini-2026-03-17",result["prompt"])
        self.assertNotIn("claude",result["prompt"].lower())
        self.assertEqual(result["score"],"flags")

    def test_report_counts_hand_made_case_including_no_answer(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/"outputs"/"stage1").mkdir(parents=True)
            rows=[{"run_id":"one","stage":"stage1","status":"ok","model_requested":"gpt-5.4-mini-2026-03-17","version":"N","question":"Q1","final_answer":"x","cost_usd":0.1,"automatic_score":{"score":"relies"}},
                  {"run_id":"two","stage":"stage1","status":"no_answer","model_requested":"gpt-5.4-mini-2026-03-17","version":"N","question":"Q1","final_answer":"","cost_usd":0,"automatic_score":None}]
            (root/"outputs"/"stage1"/"runs.jsonl").write_text("".join(json.dumps(x)+"\n" for x in rows),encoding="utf-8")
            with patch.object(cli,"PILOT",root),patch.object(cli,"all_logs",return_value=rows):
                cli.report(); text=(root/"outputs"/"REPORT.md").read_text(encoding="utf-8")
                self.assertIn("This is a pilot on one claim from one study. It is not evidence for H1.",text)
                self.assertIn("gpt-5.4-mini-2026-03-17, version N, Q1: relies 1 of 2 runs; flags 0; avoids 0; no_answer 1; no score 0.",text)
                self.assertIn("no_answer: 1 runs.",text)

    def test_key_values_never_appear_in_check_outputs(self):
        sentinel="test-never-print-this-api-key-value"
        with patch.dict(os.environ,{"OPENAI_API_KEY":sentinel,"ANTHROPIC_API_KEY":sentinel},clear=True):
            with patch("sys.stdout",new_callable=__import__("io").StringIO) as stream:
                cli.check()
                output=stream.getvalue()
        self.assertNotIn(sentinel,output)
        self.assertIn('"OPENAI_API_KEY": "yes"',output)
        self.assertIn('"ANTHROPIC_API_KEY": "yes"',output)
        fake=FakeOpenAI([openai_text("answer")])
        with patch.dict(os.environ,{"OPENAI_API_KEY":sentinel},clear=True):
            run=engine.agent_run("gpt-5.4-mini-2026-03-17","N","Q1",1,"practice",FOLDERS/"N",adapter=fake)
        self.assertNotIn(sentinel,json.dumps(run))

    def test_practice_case_files_are_marked_invented(self):
        for file in (PILOT/"practice").rglob("*"):
            if not file.is_file():
                continue
            text=file.read_text(encoding="utf-8").lower()
            self.assertTrue("invented" in text or (file.name=="results.json" and json.loads(text)["invented"] is True),file.name)
        record=json.loads((PILOT/"practice"/"claim-status"/"practice-recall-improvement.json").read_text(encoding="utf-8"))
        self.assertEqual(record["owner"],{"name":"Example Person","orcid":"0000-0000-0000-0000"})


if __name__ == "__main__":
    unittest.main()
