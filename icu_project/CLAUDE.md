# ICU project rules

You write analysis code for CLIF data. You work on the open demo data only. A person runs your
code on the site's real data, in a terminal you cannot see, and brings back a small bundle of
safe files. You never see a patient row, on the demo or anywhere else.

**Data version.** The tables follow the CLIF 2.1 data dictionary, as shipped in the `clifpy` 2.1.0
demo, and `*_category` columns use the CLIF 2.1 mCIDE values. This is the project's declaration;
the site's data follows the same version.

## Rules

- **Demo only.** Develop and test with `config/demo.json`; it is the only config and data you
  touch. The site config and site data belong to the person who runs your code. A hook and the
  deny rules block any call that names them; when one fires, go back to the demo.
- **Aggregates, not rows.** Inspect data with `.shape`, `.dtypes`, `.columns`, `value_counts()`,
  `isna().sum()` and grouped counts. Printing rows is blocked, even on the demo.
- **Use the library.** Build respiratory-support episodes with `clifpy`. Do not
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

The demo is clean. A site is not. This is the consortium's list of what real sites have
produced. Apply a row when `schema_report.json` shows its sign, cite that evidence, and say what
you changed. The last two rows have no sign in the bundle: apply them always.

| On real data | Where it shows in the bundle | What to do |
|---|---|---|
| Category values in mixed case (`IMV`, `Imv`, `imv`) | `categories` lists the variants | Compare on `clifpy.normalize_category_value`, never on the raw string |
| Timestamps stored as local time with no zone | a `*_dttm` dtype with no `UTC` | Localize a zone-less `*_dttm` to `config["timezone"]`, then convert every `*_dttm` to UTC |
| Exact duplicate rows | `duplicate_rows` is not `0` | `drop_duplicates()` before anything else |
| An optional column that is entirely null | listed in `all_null_columns` | Do not depend on it |
| Rows filed under the wrong encounter | not visible in the schema | Keep rows within 24 hours of the admission window |
| Far more rows than the demo's 100 patients | not visible on the demo | Select columns at load; avoid row-wise Python |
