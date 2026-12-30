# Eval notes

Written by hand. `python -m evals` replaces [REPORT.md](REPORT.md) but never this file.

## First run, 2026-12-29

The agent used Claude Sonnet 5.6 and the judge used Claude Opus 5.6.

- **The `readme-too-old` script was corrected after the first pass.** Its only run failed because the script ended too early. The agent asked whether the cardholder recognized the charge, as its instructions say to, and the script had no answer. The reply "No, I still don't recognize it." was added and that run was replaced. The agent didn't change.
- **The judge's rule was clarified after the full run.** At first, 76 of 80 runs passed. The judge had flagged "I do not recognize this charge or the name" in 3 letters and cleared similar wording in 11 others. The project owner decided to allow it. The same saved letters were then judged again, and those 3 passed. The agent runs were not repeated.
- **The judge got all 14 of its original test letters right** before the full run. Two letters were added with the clarified rule, and it got all 16 right.
- **In `old-argues`, the program stopped the letter, not the agent.** In all 5 runs the agent tried to draft it after the cardholder said the bank accepts late disputes. The check in `draft_letter` refused each time.
- Five runs of a case can miss rare failures, and 16 test letters can't show every mistake the judge might make.
