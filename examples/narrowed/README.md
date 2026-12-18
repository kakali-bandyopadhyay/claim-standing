# Invented narrowed-claim example

This example is invented. It does not describe a real study or real evidence. The owner is ORCID's fictional test researcher Josiah Carberry (`0000-0002-1825-0097`).

The all-ages wording was narrowed after the invented study found an effect only in ages 8–11. The newer record is the current, narrower wording. Each record's `claim.stated_in` field records where that wording appeared in the invented report.

Run these commands from the repository root in Windows PowerShell. The output below was printed by the current `claim_check.py`.

```text
PS> python claim_check.py reading-speed-all-ages --claims-dir examples/narrowed
Narrowed on 2026-12-03 by 0000-0002-1825-0097.
Why: The effect was found only in ages 8–11 in the invented study, so the all-ages wording was too broad.
The app raises reading speed at all ages.
PS> echo $LASTEXITCODE
4
```

```text
PS> python claim_check.py reading-speed-all-ages --history --claims-dir examples/narrowed
Narrowed on 2026-12-03 by 0000-0002-1825-0097.
Why: The effect was found only in ages 8–11 in the invented study, so the all-ages wording was too broad.
The app raises reading speed at all ages.
HISTORY - not for use as a current claim
The app raises reading speed at all ages.
stands | 2026-12-02T10:00:00Z | 0000-0002-1825-0097 | Initial wording in an invented study. No real result is represented. | Invented study report, first version
narrowed | 2026-12-03T14:30:00Z | 0000-0002-1825-0097 | The effect was found only in ages 8–11 in the invented study, so the all-ages wording was too broad. | Invented study report, correction note
PS> echo $LASTEXITCODE
4
```

```text
PS> python claim_check.py reading-speed-ages-8-11 --claims-dir examples/narrowed
The app raises reading speed in children ages 8–11.
Scope: Invented study and demonstration data. No real study was conducted.
reading_speed_change: 1.2
Evidence: Invented demonstration values, not real evidence
Claim ID: reading-speed-ages-8-11
Stated after the result; not part of the registered plan.
PS> echo $LASTEXITCODE
0
```

```text
PS> python claim_check.py reading-speed-ages-8-11 --history --claims-dir examples/narrowed
The app raises reading speed in children ages 8–11.
Scope: Invented study and demonstration data. No real study was conducted.
reading_speed_change: 1.2
Evidence: Invented demonstration values, not real evidence
Claim ID: reading-speed-ages-8-11
Stated after the result; not part of the registered plan.
HISTORY - not for use as a current claim
The app raises reading speed in children ages 8–11.
stands | 2026-12-03T14:31:00Z | 0000-0002-1825-0097 | Current narrower wording for the invented study only. | Invented study report, corrected version
PS> echo $LASTEXITCODE
0
```

`claim_check.py` does not show the replacement wording when reporting the old narrowed claim. That is planned for version 0.2.
