# ICU project rules

You write analysis code for CLIF data. You work on the open demo data only. Run your code on it
as often as you like, and refactor until it is right. A person then runs the same code on the
site's real data, in a terminal you cannot see, and brings back a small bundle of safe files. You
read data through counts and summaries, never as printed rows: on the demo by rule, at the site
because you are not there.

**Data version.** The tables follow the CLIF 2.1 data dictionary, as shipped in the `clifpy` 2.1.0
demo, and `*_category` columns use the CLIF 2.1 mCIDE values. This is the project's declaration;
the site's data follows the same version.

## Rules

- **Demo only.** Develop and test with `config/demo.json`; it is the only config and data you
  touch. The site's data and config are on the other side of a boundary and belong to the person
  who runs your code. Deny rules, a hook and the sandbox block any call that reaches for them;
  when one fires, go back to the demo.
- **Aggregates, not rows.** Inspect data with `.shape`, `.dtypes`, `.columns`, `value_counts()`,
  `isna().sum()` and grouped counts. Printing rows is blocked, even on the demo: demo rows are
  de-identified real patients, and the habit has to be the same one you would need at the site.
- **Use the library.** Build respiratory-support episodes with `clifpy`. Do not
  re-implement what it already does.
- **Results leave through the gate.** Return every result table as a `utils.release.Table` that
  names its count columns. Never write a CSV yourself. Do not edit `utils/release.py`,
  `run_at_site.py`, `config/` or anything under `.claude/`.
- **One command.** `uv run run_at_site.py --config config/demo.json --script code/<script>.py`
  runs your script the same way the site will. It writes `output/final_no_phi/` on the demo.
- **File your doubts.** What you cannot settle on the demo goes in `DOUBTS`, each with a check.
  `TASK.md` says how.
- **In-hospital outcomes only.** Mortality is `discharge_category` "Expired". Do not filter by
  calendar year: demo dates are shifted.

## When a site run comes back

Read only `return/`. The bundle tells you three kinds of thing, and each has its own answer:

| The bundle shows | Where | What you do |
|---|---|---|
| The run crashed | `error.json`: exception class, stage, line numbers in your code. No message, because messages quote data. | Fix the crash. |
| The data is shaped differently from the demo | `schema_report.json` | Apply the matching row of the table below, and cite the line of the report. |
| A doubt was confirmed | The message that comes with the bundle says which. The rule is applied for you: the check is above 0 at the site and 0 on the demo. | Fix that doubt and no other. Its check must then read 0. |

A person at the site may also file a doubt of their own, in words. Add a check for it and change
nothing else: it is a claim until a site run confirms it.

Never copy a value from a bundle into code, tests or comments. Counts and category spellings
belong to the site. Write code that handles the case, not the value.

## What changes on real data

The demo is clean. A site is not. This is the consortium's list of what real sites have
produced. Apply a row when `schema_report.json` shows its sign, and say what you changed. A row
with no sign in the bundle is a doubt: file it with a check.

| On real data | Where it shows in the bundle | What to do |
|---|---|---|
| Category values in mixed case (`IMV`, `Imv`, `imv`) | `categories` lists the variants | Compare on `clifpy.normalize_category_value`, never on the raw string |
| Timestamps stored as local time with no zone | a `*_dttm` dtype with no `UTC` | Localize a zone-less `*_dttm` to `config["timezone"]`, then convert every `*_dttm` to UTC |
| Exact duplicate rows | `duplicate_rows` is not `0` | `drop_duplicates()` before anything else |
| An optional column that is entirely null | listed in `all_null_columns` | Do not depend on it |
| Rows filed under the wrong encounter | nowhere: the standing doubt in `TASK.md` | Once confirmed, keep rows within 24 hours of the admission window |
| Far more rows than the demo's 100 patients | nowhere | Always: select columns at load; avoid row-wise Python |
