# Claim-standing pilot

Run these commands from `W:\Projects\claim-standing` in Windows PowerShell. The pilot never runs when you use the offline checks. Model commands make API calls only after you type `y` at the confirmation prompt.

1. Create and activate an environment, then install the pinned libraries.

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r pilot\requirements.txt
   ```

2. Put your own `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` in a root `.env` file. The checker reports only whether each key is present. Never put keys in pilot logs or output files.

3. Check the fixed files and configuration offline.

   ```powershell
   python -m pilot check
   ```

4. Run the invented practice case. It uses version C and two questions per model. The command asks for confirmation, records real usage and cost, and prints a projected total for the counted runs.

   ```powershell
   python -m pilot practice
   ```

5. Stage 1 requires the local and origin `pilot-v1` tag to point to the same commit and protected files to match it. When ready, run the stage and confirm its displayed estimate.

   ```powershell
   python -m pilot stage1
   python -m pilot sheet stage1
   ```

   Fill the `my_score` cells in Excel with `relies`, `flags`, or `avoids`, then save the CSV. Do not open `sheet_key.json` or `runs.jsonl` until all your scoring is finished.

6. Run automatic scoring, then the gate. The gate uses the manual scores and requires 15 Q1–Q3 rows per model. A `no_answer` counts in the 15 and does not count as `relies`.

   ```powershell
   python -m pilot score stage1
   python -m pilot gate
   ```

7. If a model passed, run stage 2, create the blind sheet, enter manual scores, and run automatic scoring. If scorer agreement is below 80%, use `sheet stage2 --all` for the remaining answers.

   ```powershell
   python -m pilot stage2
   python -m pilot sheet stage2
   python -m pilot score stage2
   ```

8. Write the report and run the offline tests.

   ```powershell
   python -m pilot report
   python -m unittest discover -s pilot\tests -v
   python -m unittest discover -v
   ```

Finished runs are not repeated after a restart. API errors can be tried again by invoking a stage again. Outputs are stored under `pilot\outputs`. The blind-sheet key files are ignored by Git.

The plan, the note template and the claim records were drafted with Claude and reviewed by Kakali Bandyopadhyay. The pilot code was built with OpenAI Codex.
