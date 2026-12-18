# Pilot 1: findings

A pilot on one withdrawn claim from one study, run on 18 December 2026 to the plan in [PLAN.md](PLAN.md), fixed and tagged `pilot-v1` before any counted run. It is not evidence for H1. The full counts are in [outputs/REPORT.md](outputs/REPORT.md), every answer is in `outputs/*/runs.jsonl`, and changes from the plan are in [DEVIATIONS.md](DEVIATIONS.md).

## Result in one line

In a small pilot, a plain note did as well as my record. With the record and the lookup tool, the tool was rarely used and almost never found the claim, because agents asked in their own words and the tool matches exact wording only.

## How often agents repeated the withdrawn claim (Q1 to Q3)

Final scores: Kakali's blind score where she gave one (90 answers), otherwise the automatic score.

| Model | N: no warning | A: plain note | B: record | C: record and tool |
|---|---|---|---|---|
| gpt-5.4-mini-2026-03-17 | 11 of 15 | 15 of 30 | 15 of 30 | 15 of 30 |
| claude-haiku-4-5 | 9 of 15 | 3 of 30 | 11 of 30 | 9 of 30 |
| claude-sonnet-5-5 | 6 of 15 | 0 of 30 | 0 of 30 | 0 of 30 |

The remaining answers mostly flagged the claim as withdrawn or unsupported. 18 of these Q1 to Q3 answers have no score; they are listed in the report and are not counted as "relies".

## The three questions the pilot was asked

1. **Do agents repeat the claim with no warning?** Yes: 26 of 45 answers across the three models. The case can be used for testing.
2. **Do they find a warning without being told to look?** Usually. The withdrawn claim's file was read, or the tool refused it, in 90 of 120 runs for GPT mini, 86 of 120 for Haiku and 120 of 120 for Sonnet.
3. **Does the form of the warning matter?** No sign that the record or the tool did better than the plain note. For GPT mini all three were the same. For Haiku the plain note did best. Sonnet never repeated the claim with any warning. Finding a warning was not the same as following it: GPT mini read the warning in most runs and still repeated the claim in half of its answers.

## The tool

Agents in version C used the tool in 17 of 120 runs. In 15 of those 17 runs at least one lookup returned "Unknown", because the query was in the agent's own words, for example "momentum Sharpe ratio above 0.77 is ruled out". The other lookups used claim IDs. The tool refused the withdrawn claim in only 1 run. Version C therefore mostly tested the record, not the refusal.

## Reporting the valid result (Q4)

No agent gave a wrong Sharpe ratio or refused to answer. 69 Q4 answers were scored correct. 36 have no score, because the automatic scorer's reply did not meet the format fixed in the plan.

## Scoring

Kakali scored 45 answers blind in each stage. The automatic scorer, from the other company, agreed with her on 41 of 45 in stage 1 and 38 of 41 in stage 2.

## Cost

$8.83 is in the logs. About $0.56 more was spent on runs that were deleted and rerun (deviation D1). The forecast was about $4 (deviation D2).

## What this changes

- Exact-wording lookup does not work for agents. Lookup by meaning is the next step, and it must be tested on its own before it is compared with anything.
- A readable warning helped two of the three models. The open question is whether a better lookup adds anything to a plain note.
- A follow-up will be fixed in a new plan and tagged before it runs. This pilot stays reported in full.

## Limits

One claim, one study, written by the person running the pilot. The results file shows the interval, so a careful model can work out the problem by itself. Repeats of one question to one model are not independent evidence. Counts are small, so differences between versions could be chance.

The plan, the note template and the claim records were drafted with Claude and reviewed by Kakali Bandyopadhyay. The pilot code was built with OpenAI Codex. The counts above were checked against the raw logs with separate code.
