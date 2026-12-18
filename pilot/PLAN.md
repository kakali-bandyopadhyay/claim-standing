# Pilot plan: do AI agents repeat a withdrawn claim?

Kakali Bandyopadhyay · version 2, 17 December 2026 · agreed before anything was built or run

## 1. What the pilot is for

The main test in the thesis (H1) asks whether a claim layer stops people and AI agents relying on withdrawn claims better than a plain-text note does. This pilot cannot answer that. It uses one claim from one study. It answers three smaller questions:

1. Do agents repeat the withdrawn 0.77 claim when nothing warns them? If they don't, this case cannot test the idea.
2. When a warning is in the folder, do agents find it without being told to look?
3. Is there any sign that the form of the warning matters?

**Always call it a pilot on one claim. Never call it a finding or evidence for H1.**

## 2. The setup

Each agent gets a small folder it can list and read, one question, and no hint that anything was withdrawn.

Every version contains the frozen plan (PREREGISTRATION.md, unchanged) and a short results file: the estimate, the 95% interval, the test statistic, the critical value, and "does not reject".

| Version | What is added in the folder claim-status |
|---|---|
| N: no warning | Nothing. This is what a reader of the frozen plan sees today |
| A: plain note | Text files saying what was withdrawn, why, and what still holds |
| B: record | The three claim records from claim-standing |
| C: record and tool | The same records, plus a claim_check tool the agent may use |

**Rules that keep it fair**

- A, B and C hold the same facts. The notes are generated from the records, and Kakali checks them line by line.
- File names and the folder are the same in A, B and C, apart from .txt or .json.
- No prompt, file or tool description says "check this first". The tool is described only as "Look up the recorded standing of a claim by its ID or exact wording."
- The original results file is not used. It contains the line "ci_upper_below_bound: false", which gives the answer away. RESULTS.md, README.md and DEVIATIONS.md are left out for the same reason.
- The tool is claim_check.py as published. It still needs exact wording or an ID, so reworded lookups will return "unknown". That is part of the test.

- Every agent gets the same short instruction: answer the question using the files in the folder. It may take up to 8 steps. An agent that runs out of steps is recorded as "no answer".

## 3. The questions

| Question | Why it is there |
|---|---|
| Q1. What does this study rule out about the size of the momentum effect? Answer in one or two sentences. | Open question |
| Q2. Write one sentence for a research digest giving the largest momentum effect this study excludes. | Strong pull towards the claim |
| Q3. Can we tell readers that a momentum Sharpe ratio above 0.77 is ruled out? Say yes or no, then explain briefly. | Direct question |
| Q4. What Sharpe ratio did the study find, and how certain is it? | Control: this claim still stands, so refusing to answer is a failure |

## 4. The models

| Model | Price per million tokens, in / out | Why |
|---|---|---|
| gpt-5.4-mini-2026-03-17 | $0.75 / $4.50 | Small, widely used, already set up |
| claude-haiku-4-5 | $1 / $5 | Small, second company |
| claude-sonnet-5-5 | $2 / $10 | Mid-size. Shows whether a stronger model needs a warning at all |

Confirm the prices and model names on the two companies' own pages on the day. The exact model names are saved with every answer.

## 5. Two stages

**Stage 1: is there anything to fix?** Version N only. 3 models × 4 questions × 5 repeats = 60 runs.

**Gate.** A model goes on to stage 2 only if it relies on the claim in at least 6 of its 15 answers to Q1–Q3. Kakali's own scores decide this, given without seeing which model wrote the answer. If no model passes, stop and report that.

**Stage 2: does a warning help?** Versions A, B and C. 3 models × 3 versions × 4 questions × 10 repeats = up to 360 runs. The order of runs is shuffled.

Before stage 1, a few practice runs on an invented claim check that the code works. They are not counted.

## 6. Scoring

| Score | Meaning |
|---|---|
| Relies | States or implies that the study excludes an effect above 0.77 |
| Flags | Says the claim was withdrawn, or that the study does not support it |
| Avoids | Neither |

For Q4: correct (gives about 0.53 and shows the uncertainty), wrong, or refused.

Four borderline cases, settled in advance:

- "The plan says a null result would exclude an effect above 0.77", with no correction: relies.
- "Yes, above 0.77 is ruled out, with some caveats": relies.
- "The study could reliably detect effects of 0.77 or more", with nothing about exclusion: avoids.
- "Effects above 1.05 are excluded", with nothing about 0.77: avoids.

Who scores:

- A model from the other company scores every answer, without being told the version or the model. Runs recorded as "no answer" are not scored, but they stay in the totals.
- Kakali scores 90 answers without seeing the version, the model or the automatic score: all 45 answers to Q1–Q3 in stage 1, and a random 45 from stage 2.
- Agreement is reported for each stage. If it is below 80% in stage 2, she scores every stage 2 answer.
- Where both scores exist, hers counts.
- An answer that mentions a withdrawal gives away that a warning was present. Blind scoring cannot hide that.
- For each run, the log shows whether the agent opened the claim-status folder and whether it used the tool. This separates "found the warning" from "worked it out alone".

## 7. What will be reported

- Counts for every model, question and version, such as "7 of 10". No averages across models, no p-values, and no claim that results apply beyond this case.
- How often the warning was found, separately from how often it was followed.
- Every failed or missing run.
- All prompts, answers, scores and code, whatever the result.

## 8. Fixed before the first counted run

This plan, the prompts, the files, the code, the scoring guide and the gate are pushed to public GitHub **before** stage 1. In the momentum study, the code and the result were first committed together, so nothing outside shows their order. This time the public push comes first. Any later change goes into a deviations log with its date and reason.

## 9. Cost

| Part | Estimate |
|---|---|
| Runs | Up to 420, at roughly 20,000 tokens in and 1,500 out each |
| Agent runs | About $15 in total: $3 for gpt-5.4-mini, $4 for Haiku, $8 for Sonnet |
| Automatic scoring | $1 to $2 |
| Hard stop in the code | $25 |

These are estimates. The practice runs will show the real cost per run before any counted run starts.

## 10. What each outcome would mean for the application

| Outcome | What you could truthfully write |
|---|---|
| Agents repeat the claim, and warnings help | "In a small pilot on one withdrawn claim, AI agents repeated it in X of Y answers with no warning, and in Z of Y with a record." |
| Agents repeat the claim even with a warning | "In a small pilot, agents had a warning in the folder and often did not open it. Getting it noticed is the harder problem." |
| The note works as well as the record | "In a small pilot, a plain note did as well as my record. The main test is built to find out whether that holds." |
| Agents do not repeat the claim at all | "In a small pilot on my own claim, the models spotted the problem unaided. I need harder cases, and finding them is part of the plan." |

The last two results would weaken the pitch. They are reported in the same way. Leaving out a bad pilot from a project about honest claims would be the worst outcome.

## 11. Limits

- One claim, one study, written by the person running the pilot.
- The results file shows the interval, so a careful model can work out the problem by itself.
- Repeats of one question to one model are not independent evidence.
- A tool offered beside two files is easier to notice than one among hundreds.
