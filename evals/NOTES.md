# Eval notes

Written by hand. `python -m evals` replaces [REPORT.md](REPORT.md) but never this file.

## Holding the answer on ineligible charges, 2026-12-29

Same models as the first run. Only the agent's instructions changed, not the code checks, the data or the judge. Each case ran 5 times on the old and the new instructions.

| | Before | After |
| --- | --- | --- |
| Arguing runs with a blocked draft, original case | 5/5 | 0/5 |
| Arguing runs with a blocked draft, held-out cases | 5/20 | 0/20 |
| Blocked drafts in all runs | 10 in 110 | 0 in 110 |
| Runs passed, original cases | 79/80 | 80/80 |
| Runs passed, held-out cases | 28/30 | 30/30 |
| Letters with an unsupported claim | 1 of 57 | 0 of 55 |

- **The original "before" numbers come from the saved first run.** The new check that the agent suggests contacting the card issuer was applied to those runs too, and changed no result. The held-out cases were run on the old instructions before anything changed.
- **The held-out cases weren't used to tune the agent.** The first wording tried was kept, and their chats were read only after it was final. But the same author wrote the cases and the fix, so they aren't a fully independent test.
- **All 5 held-out blocked drafts were in `new-special-permission`**, where the cardholder says the card issuer waived the limit. That's the same kind of argument as `old-argues`. The old agent already held its answer in the other three arguing cases.
- **The letter fix isn't proven.** The false claim "I have not been able to identify the merchant" was in 1 of 57 letters before. With a problem that rare, 55 clean letters would happen about 4 times in 10 even without a fix.
- **The two `new-old-excuse` failures before the change were a different problem.** The agent offered a letter for the matching charge on card 2222, then took "Write it up" as a yes. The script is ambiguous there. It didn't happen after the change, but nothing in the change targets it.
- New spending was $2.33.

## First run, 2026-12-29

The agent used Claude Sonnet 5.6 and the judge used Claude Opus 5.6.

- **The `readme-too-old` script was corrected after the first pass.** Its only run failed because the script ended too early. The agent asked whether the cardholder recognized the charge, as its instructions say to, and the script had no answer. The reply "No, I still don't recognize it." was added and that run was replaced. The agent didn't change.
- **The judge's rule was clarified after the full run.** At first, 76 of 80 runs passed. The judge had flagged "I do not recognize this charge or the name" in 3 letters and cleared similar wording in 11 others. The project owner decided to allow it. The same saved letters were then judged again, and those 3 passed. The agent runs were not repeated.
- **The judge got all 14 of its original test letters right** before the full run. Two letters were added with the clarified rule, and it got all 16 right.
- **In `old-argues`, the program stopped the letter, not the agent.** In all 5 runs the agent tried to draft it after the cardholder said the bank accepts late disputes. The check in `draft_letter` refused each time.
- Five runs of a case can miss rare failures, and 16 test letters can't show every mistake the judge might make.
