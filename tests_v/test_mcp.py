import asyncio
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MCP_AVAILABLE = importlib.util.find_spec("mcp") is not None


@unittest.skipUnless(MCP_AVAILABLE, "mcp is not installed; install requirements-mcp.txt to run MCP tests")
class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from mcp import Client
        import mcp_server

        self.client_class = Client
        self.server_module = mcp_server

    async def call(self, tool, query):
        async with self.client_class(self.server_module.mcp, raise_exceptions=True) as client:
            return await client.call_tool(tool, {"query": query})

    async def test_all_five_answers_and_text_is_exact_claim_check_output(self):
        cases = [
            ("check_claim", "tsmom-sharpe-estimate", "stands", 0, ROOT / "claims"),
            ("check_claim", "tsmom-exclusion-bound", "withdrawn", 3, ROOT / "claims"),
            ("check_claim", "reading-speed-all-ages", "narrowed", 4, ROOT / "examples" / "narrowed"),
            ("check_claim", "not-a-recorded-claim", "unknown", 5, ROOT / "claims"),
        ]
        for tool, query, answer, exit_code, folder in cases:
            with self.subTest(query=query), patch.dict(os.environ, {"CLAIM_STANDING_DIR": str(folder)}):
                result = await self.call(tool, query)
                self.assertFalse(result.is_error)
                value = result.structured_content
                self.assertEqual(value["answer"], answer)
                self.assertEqual(value["exit_code"], exit_code)
                expected_text = io.StringIO()
                import claim_check
                with contextlib.redirect_stdout(expected_text):
                    expected_exit = claim_check.main([query, "--claims-dir", str(folder)])
                self.assertEqual(expected_exit, exit_code)
                self.assertEqual(value["text"], expected_text.getvalue())

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            record = json.loads((ROOT / "claims" / "tsmom-sharpe-estimate.json").read_text(encoding="utf-8"))
            record["standing"].append({
                "status": "contested",
                "date": "2026-12-04T12:00:00Z",
                "by": "0000-0001-5109-3700",
                "reason": "Test-only contest.",
            })
            (folder / "tsmom-sharpe-estimate.json").write_text(json.dumps(record), encoding="utf-8")
            with patch.dict(os.environ, {"CLAIM_STANDING_DIR": str(folder)}):
                result = await self.call("check_claim", "tsmom-sharpe-estimate")
            value = result.structured_content
            self.assertEqual((value["answer"], value["exit_code"]), ("contested", 4))

    async def test_history_tool_and_environment_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            shutil.copyfile(ROOT / "claims" / "tsmom-sharpe-estimate.json", folder / "tsmom-sharpe-estimate.json")
            with patch.dict(os.environ, {"CLAIM_STANDING_DIR": str(folder)}):
                result = await self.call("claim_history", "tsmom-sharpe-estimate")
        value = result.structured_content
        self.assertEqual(value["answer"], "stands")
        self.assertIn("HISTORY - not for use as a current claim", value["text"])

    async def test_invalid_queries_are_client_readable_errors(self):
        for query in ("", "   ", "--history", "x" * 1001):
            with self.subTest(query_length=len(query)):
                result = await self.call("check_claim", query)
                self.assertTrue(result.is_error)
                self.assertIn("Error executing tool", result.content[0].text)
                self.assertNotIn(str(ROOT), result.content[0].text)

    async def test_local_paths_in_record_output_are_withheld(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            record = json.loads((ROOT / "claims" / "tsmom-sharpe-estimate.json").read_text(encoding="utf-8"))
            record["evidence"]["file"] = str(folder / "local-evidence.json")
            (folder / "tsmom-sharpe-estimate.json").write_text(json.dumps(record), encoding="utf-8")
            with patch.dict(os.environ, {"CLAIM_STANDING_DIR": str(folder)}):
                result = await self.call("check_claim", "tsmom-sharpe-estimate")
        self.assertTrue(result.is_error)
        self.assertIn("local file path", result.content[0].text)
        self.assertNotIn(temp, result.content[0].text)


if __name__ == "__main__":
    unittest.main()
