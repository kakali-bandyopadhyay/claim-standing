# Deviations log

Add dated changes and the reason for each one.

## D1, 18 December 2026: practice log and 35 stage 1 runs deleted, then rerun

What happened. While stage 1 was running, OpenAI Codex was building unrelated new files in the same folder (round A: schema, example, MCP server). To leave a clean `git status`, it deleted the untracked `pilot/outputs` folder, which it took for its own test files. This removed the practice log (6 runs) and the first 35 of the 60 stage 1 runs. All 60 had succeeded on the first pass. The deletion happened between run 35 and run 36, at about 12:49 UTC. Runs 36 to 60 were saved in a new file.

What was done. Nothing could be recovered: the Recycle Bin was empty. The 35 missing runs were run again at 12:54 UTC with the same tagged code, models, settings and folders. The runner skips finished runs, so each planned run appears exactly once. Nobody had read any of the deleted answers, and scoring had not started, so blind scoring is unaffected.

Effect. The deleted runs are first attempts that cannot be reported. About $0.56 was spent on them and on practice but is no longer in the logs, so the logged total understates real spending by that amount. Practice is not counted in any result. The practice log is not available for the report; its summary (6 runs, all ok, about $0.04) was seen in the terminal and in a review before deletion.

Prevention. No build tool runs in this folder while a pilot stage runs. Every brief now says never delete, move or edit files it did not create, and `pilot/outputs` is off limits.

## D2, 18 December 2026: cost forecast, scoring retries and one sheet edit

Cost. The forecast before stage 1 was about $4, based on the practice runs. The real cost was $8.83 in the logs, plus about $0.56 lost (D1). The practice folder is much smaller than the real folders, so practice runs read far less text. The $25 stop was never close.

Scoring retries. `score stage2` was run three times. Each later run retried only answers the automatic scorer had not scored, as the code allows. Most failures were replies with text before the JSON, or quotes not copied exactly from the answer. Both are rejected by the rules fixed in the plan. 54 answers remain without a score and are shown as such in the report.

Sheet edit. Excel added an empty final row (",,,,") to `outputs/stage2/blind_scores.csv`. Claude removed that row, and nothing else, so the report could read the file. Claude saw one answer and its score while doing so, after Kakali had finished scoring.

Sheet keys. `sheet_key.json` files were ignored by Git while scoring was blind. They are added now, after scoring, as the plan intends.

