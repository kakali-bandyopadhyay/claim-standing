"""Read-only MCP tools for checking local claim-standing records."""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import re

import claim_check
import decide
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


TOOL_DESCRIPTION = "Use before repeating a research claim. 'unknown' does not mean the claim is safe."
DEFAULT_CLAIMS_DIR = Path(__file__).resolve().parent / "claims"
mcp = MCPServer("Claim standing")


def _claims_dir() -> Path:
    configured = os.environ.get("CLAIM_STANDING_DIR")
    return Path(configured) if configured else DEFAULT_CLAIMS_DIR


def _has_local_path(text: str) -> bool:
    return re.search(r"(?:(?<![A-Za-z0-9+.-])[A-Za-z]:[\\/]|\\\\[^\\]+\\|/(?:Users|home|tmp|var|private|mnt|workspace|workspaces)/)", text) is not None


def _run(query: str, history: bool) -> dict[str, str | int]:
    if not query or not query.strip():
        raise ToolError("Query must not be empty.")
    if query.startswith("-"):
        raise ToolError("Query must not start with '-'.")
    if len(query) > 1000:
        raise ToolError("Query must be 1,000 characters or fewer.")

    output = io.StringIO()
    hidden_errors = io.StringIO()
    args = [query]
    if history:
        args.append("--history")
    args.extend(["--claims-dir", str(_claims_dir())])
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(hidden_errors):
        exit_code = claim_check.main(args)
    text = output.getvalue()
    if _has_local_path(text):
        raise ToolError("The result contains a local file path and was withheld.")
    if exit_code == 0:
        answer = "stands"
    elif exit_code == 3:
        answer = "withdrawn"
    elif exit_code == 4:
        records, _ = claim_check.read_records(_claims_dir())
        matches = claim_check.lookup(query, records)
        if len(matches) == 1:
            answer = decide.decide(matches[0][1], matches[0][1].get("claim_id"))[0]
        else:
            answer = "narrowed" if text.lstrip().casefold().startswith("narrowed") else "contested"
    elif exit_code == 5:
        answer = "unknown"
    else:
        answer = "cannot_answer"
    return {"answer": answer, "exit_code": exit_code, "text": text}


@mcp.tool(description=TOOL_DESCRIPTION)
def check_claim(query: str) -> dict[str, str | int]:
    """Use before repeating a research claim. 'unknown' does not mean the claim is safe."""
    return _run(query, history=False)


@mcp.tool(description=TOOL_DESCRIPTION)
def claim_history(query: str) -> dict[str, str | int]:
    """Use before repeating a research claim. 'unknown' does not mean the claim is safe."""
    return _run(query, history=True)


if __name__ == "__main__":
    mcp.run(transport="stdio")
