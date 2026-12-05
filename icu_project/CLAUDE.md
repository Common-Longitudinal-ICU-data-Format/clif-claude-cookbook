# ICU project rules

You write analysis code for CLIF data. You work on the open demo data only. A person runs your
code on the site's real data, in a terminal you cannot see, and brings back a small bundle of
safe files. You never see a patient row, on the demo or anywhere else.

## Rules

- **Demo only.** Develop and test with `config/demo.json`. Never open, list, search or name
  `config/site.json` or `site_data/`. A hook blocks those calls; do not look for a way round it.
- **No rows.** Never print a DataFrame or rows: no `.head()`, `.tail()`, `.sample()`, `.iloc[]`,
  `to_string()`. Work from `.shape`, `.dtypes`, `.columns`, counts and aggregates.
- **Use the library.** Load tables and build respiratory-support episodes with `clifpy`. Do not
  re-implement what it already does.
- **Results leave through the gate.** Return every result table as a `utils.release.Table` that
  names its count columns. Never write a CSV yourself. Do not edit `utils/release.py`,
  `run_at_site.py`, `config/policy.json` or anything under `.claude/`.
- **One command.** `uv run run_at_site.py --config config/demo.json --script code/<script>.py`
  runs your script the same way the site will. It writes `output/final_no_phi/` on the demo.
- **In-hospital outcomes only.** Mortality is `discharge_category` "Expired". Do not filter by
  calendar year: demo dates are shifted.

## When a site run comes back

Read only `return/`. It holds `manifest.json`, `schema_report.json`, gated `results/*.csv`, and
`error.json` if the run failed. The error has the exception class, the stage and the line
numbers in your code. It has no message, because messages quote data.

## What changes on real data

The demo is clean. A site is not. Do not guess which of these apply: read `schema_report.json`
and fix what it shows, then say what you changed and why.

| On real data | Where it shows in the bundle | What to do |
|---|---|---|
| Category values in mixed case (`IMV`, `Imv`, `imv`) | `categories` lists the variants | Compare on `clifpy.normalize_category_value`, never on the raw string |
| Timestamps stored as local time with no zone | a `*_dttm` dtype with no `UTC` | Load with `clifpy.load_data(..., site_tz=config["timezone"])`, then convert to UTC |
| Exact duplicate rows | `duplicate_rows` is not `0` | `drop_duplicates()` before anything else |
| An optional column that is entirely null | listed in `all_null_columns` | Do not depend on it |
| Rows filed under the wrong encounter | not visible in the schema | Keep rows within 24 hours of the admission window |
| Far more rows than the demo's 100 patients | not visible on the demo | Select columns at load; avoid row-wise Python |
