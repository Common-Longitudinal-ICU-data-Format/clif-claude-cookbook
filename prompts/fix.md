A person ran `code/hypoxemia_cohort.py` at the site and brought back the bundle in `return/`. You
cannot run anything at the site. Work from the bundle and the demo.

What the run showed, as decided by code you cannot change:

{findings}

Change the script for what this evidence proves, and for nothing else:
- a crash: fix it, using `error.json` and `schema_report.json`;
- a sign in `schema_report.json`: apply the matching row of the checklist in `CLAUDE.md`;
- a confirmed doubt: handle the case, so that its check reads 0. If one count does not tell you
  what is wrong, file follow-up doubts that narrow it first, and fix it next round;
- a doubt filed at the site, or one listed above that your script lacks: add it to `DOUBTS` with a
  check, and do not fix it yet;
- a bad check: correct what the check counts so that it finds the case, and fix nothing else;
- a changed check: put its function back exactly as given;
- a row that is not the result of its check: build `checks` by calling each doubt's function by
  its name, and change nothing else.

Read the result tables too. If a number looks implausible for an ICU, file a new doubt for it with
a check, and do not fix it.

Then run the script on the demo. The acceptance table must still hold and every check must read
0 there. Leave open doubts and their checks in place.

Reply in under 150 words: one line per change, each with the evidence it answers.
