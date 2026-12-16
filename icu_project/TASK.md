# Task: write `code/hypoxemia_cohort.py`

Find the patients with severe hypoxemic respiratory failure on the ventilator: invasive mechanical
ventilation (IMV) for more than 24 hours, and a worst P/F ratio under 100 in the first 24 hours of
ventilation. Report how many stays pass each step, and a Table 1 of the cohort. Develop on the demo
data. A person runs the same script at the site.

## Interface

The script lives in `code/` and defines, with nothing running at import:

- `TABLES`, a tuple of the CLIF tables it reads: `("hospitalization", "respiratory_support",
  "labs")`. `run_at_site.py` describes these tables in the schema report.
- `run(config) -> dict[str, Table]`, keyed by output name. `config` is the parsed JSON config with
  `data_directory` already resolved to a folder of `clif_<table>.parquet` files, plus `timezone`.
- Four functions that `run` calls, so a failure reports its stage: `load_tables`,
  `build_episodes`, `build_cohort`, `summarize`.
- `DOUBTS`, a dict literal at the top of the file, and a third output table, `checks`. See
  "Doubts and checks" below.

`Table` is `utils.release.Table`; its docstring explains `counts` and `derived`.

Run it with `uv run run_at_site.py --config config/demo.json --script code/hypoxemia_cohort.py`.

## Definitions

- Tables: `hospitalization`, `respiratory_support`, `labs`. Cast `hospitalization_id` to `str` in
  each when you load it: the tables do not store it as the same type.
- Fill device categories forward with `clifpy.process_resp_support_waterfall` (pass
  `verbose=False`). It expects UTC timestamps and returns lower-case categories.
- **Episode**: a run of consecutive IMV rows inside one hospitalization (the waterfall carries
  IMV forward, hour by hour, until the next documented device), which is one
  `(hospitalization_id, device_cat_id)` group where `device_category` is `imv`. Its duration is
  the last `recorded_dttm` minus the first, in hours.
- **IMV hours** of a hospitalization: the sum of its episode durations. **IMV start**: the start
  of its first episode.
- **P/F ratio**: take each `po2_arterial` result in `labs` with a `lab_value_numeric`, whose
  `lab_result_dttm` is from IMV start to 24 hours after it, both ends included. Divide it by the
  latest `fio2_set` in `respiratory_support`, as loaded and not as the waterfall fills it, for the
  same hospitalization, recorded at or before the result and at most 4 hours before it. A result
  with no such FiO2 has no P/F. `fio2_set` is a fraction, 0.21 to 1.0.
- **Worst P/F**: the lowest P/F of the hospitalization in that window.
- A site's tables are far larger than the demo's. Read only the columns you need, and from `labs`
  only the rows you need (the `filters` argument of `pd.read_parquet`).
- **Cohort**: IMV hours over 24, and worst P/F under 100.
- **First mode**: `mode_category` of the earliest IMV row, as loaded, that has one.
- **Died**: `discharge_category` is "Expired".

## Output: two result tables

`cohort_steps`, one row per step, count column `n`:

| metric | n |
|---|---|
| hospitalizations | all hospitalizations |
| with_imv | those with at least one episode |
| imv_over_24h | of those, IMV hours over 24 |
| with_pf_ratio | of those, at least one P/F in the window |
| severe_hypoxemia | of those, worst P/F under 100: the cohort |

`table_one`, one row per characteristic of the cohort, count column `n`:

| characteristic | n | value |
|---|---|---|
| median age, years | cohort stays with `age_at_admission` | the median |
| median worst P/F | cohort stays | the median |
| median IMV hours | cohort stays | the median |
| % first mode: `<mode_category>`, one row per mode | cohort stays with that first mode | percent of the cohort |
| % died in hospital | cohort stays that died | percent of the cohort |

A statistic depends on the count of stays that actually went into it. `value` depends on `n` in
every row: a median over one measured stay is that patient's value. Declare it in the `Table` so
the gate blanks the right cells. Round `value` to one decimal. Output names hold letters and
underscores only.

## Doubts and checks

You cannot see the site's data, so write down what you cannot settle on the demo. A doubt you keep
to yourself is the costly mistake: it becomes a wrong number nobody questions. A doubt that turns
out fine costs one line.

- `DOUBTS = {"check_name": "one sentence saying what could be wrong and why the demo cannot
  show it"}`. Names are lower-case words joined by underscores. File two or three of your own.
  A doubt filed at the site is extra. Never remove a doubt or its check, even a cleared one.
- One doubt is standing, and code requires it: `resp_rows_outside_stay`. Rows filed under the
  wrong encounter are on the checklist in `CLAUDE.md`, and no schema report shows them. Its check
  counts the hospitalizations with a `respiratory_support` row recorded more than 24 hours before
  `admission_dttm` or more than 24 hours after `discharge_dttm`.
- Each doubt has one check: a top-level function `check_<name>(...)` that returns the number of
  hospitalizations the doubt would affect, **counted on the tables as your script uses them**. So
  it reads 0 where nothing is wrong, and 0 again once your script handles the case.
- `checks` is a table with one row per doubt: columns `check` and `n`, count column `n`, each `n`
  the result of that doubt's function. Inside `run`, look each function up by its doubt's name.
  Code outside your reach swaps every check for a marker value on the demo and looks for the
  marker in that doubt's row.
- A check is sealed when you file it. Code outside your reach compares every check function with
  its first version after every round, and a changed one fails the round. The one exception is a
  check that code has called a bad check: correct that one.
- A check must read 0 on the demo. That is its control. Code outside your reach compares the
  site's count with the demo's and decides whether the doubt is confirmed. You do not decide.
- File a doubt only for what the schema report cannot show. Do not fix a doubt before the site
  confirms it.
- `clifpy.normalize_category_value` is for `*_category` columns. Compare any other text column,
  such as a `*_name`, on `.str.strip().str.lower()`: the normalizer rewrites punctuation, so a
  comparison against the raw spelling matches nothing and the check reads 0 everywhere.
- When you fix a confirmed doubt, change how the script handles the case, never the check
  function: a check rewritten to pass proves nothing.
- A confirmed doubt gives you one count. If that does not tell you what is wrong, diagnose before
  you fix: file follow-up doubts that narrow it, such as how many of those stays have the rows
  before admission and how many after discharge, and fix it the round after.
- After a site run you may file a new doubt for a number in the bundle that looks implausible.
  That is the only way your reading of the results counts: as a check, not as a verdict.

## Acceptance on the demo data

| metric | n |
|---|---|
| hospitalizations | 310 |
| with_imv | 59 |
| imv_over_24h | 35 |
| with_pf_ratio | 34 |
| severe_hypoxemia | 13 |

In `table_one` the three medians are 63.0 years, a P/F of 74.0 and 107.9 hours, each over 13
stays. Every first-mode row and the deaths are under 11, so the released file shows `<11` there
and an empty `value`. Every check reads 0. The run prints a status line and the outbound checks,
and exits 0.
