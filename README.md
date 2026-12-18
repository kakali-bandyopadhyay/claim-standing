# Claim standing

This small command-line demonstration checks whether a recorded claim currently stands, was withdrawn, needs care, has no record, or cannot be answered. The study is sound, one claim drawn from it is not, and a machine can tell the difference.

## Get it

You need Python 3.10 or later and nothing else.

```text
git clone https://github.com/kakali-bandyopadhyay/claim-standing.git
cd claim-standing
```

Without Git, use Code, then Download ZIP, on the repository page.

## Run it

The examples use Windows PowerShell. On a Mac or Linux, type `python3` in place of `python`, and `echo $?` in place of `echo $LASTEXITCODE`.

```text
PS> python claim_check.py tsmom-exclusion-bound
REFUSED: tsmom-exclusion-bound was withdrawn on 2026-11-01 by Kakali Bandyopadhyay.
Why: A test with 80% power at 0.77 misses an effect of that size one time in five, so failing to reject does not exclude it. The interval reaches 1.05, above 0.77.
The underlying result still stands. You can rely on:
  - tsmom-sharpe-estimate: The realised Sharpe was +0.53, with a 95% bootstrap interval of 0.04 to 1.05.
  - tsmom-not-resolved: This design cannot resolve an effect of about 0.5 with confidence.
PS> echo $LASTEXITCODE
3
```

```text
PS> python claim_check.py tsmom-sharpe-estimate
The realised Sharpe was +0.53, with a 95% bootstrap interval of 0.04 to 1.05.
Scope: Time-series momentum, eighteen liquid ETFs, weekly data, 2011-2026.
sharpe: 0.526
interval_low: 0.038
interval_high: 1.054
Evidence: https://raw.githubusercontent.com/kakali-bandyopadhyay/tsmom-panel-study/e93e502b8e6ee57eb4bc796a121cafbe55a021f9/results/backtest.json
Claim ID: tsmom-sharpe-estimate
Stated after the result; not part of the registered plan.
PS> echo $LASTEXITCODE
0
```

```text
PS> python claim_check.py an-unrecorded-claim
Unknown: no record. This does not mean the claim is safe.
PS> echo $LASTEXITCODE
5
```

The exit codes are 0 for stands, 2 for incorrect command use, 3 for withdrawn, 4 for narrowed or contested, 5 for unknown, and 6 when the script cannot answer. Add `--history` to show all recorded standing entries, including withdrawn wording, under a history heading. Add `--verify` to check the source files and evidence values. That option uses the network. `--claims-dir PATH` selects another records folder.

Each claim has its own record and standing. The result status is separate from the claim status. A study result can stand while an inference drawn from it has been withdrawn.

This is a demonstration with three real claims from one study, recorded by the study's own author, and nobody else uses it yet. It does not show that anyone behaves differently. That has not been tested. It catches exact wording only, so a paraphrase returns `unknown`. It is not a standard. Version 0.1 also needs an owner for each claim and does not verify who is behind a contest. Verification does not check the OSF timestamp or the source links. The separate narrowed example is invented and is not a fourth real claim.

## Record schema and validator

The optional JSON Schema in `schema/claim-record-0.1.schema.json` describes version 0.1 records. The validator checks the schema, ORCID check digits, record filenames, standing authorship, and claim links within each folder. It reads local JSON files and does not fetch the sources named in a record.

Install the optional dependency and validate the real records and worked example:

```text
python -m pip install -r requirements-validate.txt
python claim_validate.py claims examples/narrowed
```

## Worked narrowing example

`examples/narrowed/` contains two records for an invented study. The first claim is narrowed by its fictional owner, Josiah Carberry, and the second record contains the current, more specific wording. Each record and its text fields label the study as invented. See [the example README](examples/narrowed/README.md) for the current command output.

## Use it from an AI agent (MCP)

The optional MCP server exposes `check_claim` and `claim_history` over standard input and output. The pinned SDK requires Python 3.11 or later. The command-line checker and validator still work with Python 3.10. Install the server dependency with:

```text
python -m pip install -r requirements-mcp.txt
```

For Claude Desktop, add a server entry to its configuration and replace the placeholder with the local path to this checkout:

```json
{
  "mcpServers": {
    "claim-standing": {
      "command": "python",
      "args": ["C:\\path\\to\\claim-standing\\mcp_server.py"]
    }
  }
}
```

The client sends `{"query":"tsmom-sharpe-estimate"}` to `check_claim`. Its returned structured output is:

```json
{
  "answer": "stands",
  "exit_code": 0,
  "text": "The realised Sharpe was +0.53, with a 95% bootstrap interval of 0.04 to 1.05.\nScope: Time-series momentum, eighteen liquid ETFs, weekly data, 2011-2026.\nsharpe: 0.526\ninterval_low: 0.038\ninterval_high: 1.054\nEvidence: https://raw.githubusercontent.com/kakali-bandyopadhyay/tsmom-panel-study/e93e502b8e6ee57eb4bc796a121cafbe55a021f9/results/backtest.json\nClaim ID: tsmom-sharpe-estimate\nStated after the result; not part of the registered plan.\n"
}
```

The server reads local files only and does not check sources. It never uses `--verify`.
Set `CLAIM_STANDING_DIR` to select a different local records folder. If a record's displayed text contains an absolute local path, the server withholds the reply to avoid exposing that path.

Kakali Bandyopadhyay wrote the function in `decide.py`, the core rule. The specification, the claim records and the tests for `decide.py` were drafted with Claude and reviewed by her. The rest of the code was built with OpenAI Codex under her direction.

Study repository: [tsmom-panel-study](https://github.com/kakali-bandyopadhyay/tsmom-panel-study). OSF registration: [10.17605/OSF.IO/W86XT](https://doi.org/10.17605/OSF.IO/W86XT).

Licence: the claim records in `claims/` are released under CC0 1.0 ([LICENSE-CC0.txt](LICENSE-CC0.txt)). Everything else is under the MIT licence ([LICENSE](LICENSE)).
