# Task: write `code/imv_episodes.py`

Count invasive mechanical ventilation (IMV) episodes, how long they last, and in-hospital
mortality by ventilation duration. Develop on the demo data. A person runs the same script at
the site.

## Interface

The script lives in `code/` and defines, with nothing running at import:

- `TABLES`, a tuple of the CLIF tables it reads: `("hospitalization", "respiratory_support")`.
  `run_at_site.py` describes these tables in the schema report.
- `run(config) -> dict[str, Table]`, keyed by output name. `config` is the parsed JSON config with
  `data_directory` already resolved to a folder of `clif_<table>.parquet` files, plus `timezone`.
- Three functions that `run` calls, so a failure reports its stage: `load_tables`,
  `build_episodes`, `summarize`.
- `DOUBTS`, a dict literal at the top of the file, and a third output table, `checks`. See
  "Doubts and checks" below.

`Table` is `utils.release.Table`; its docstring explains `counts` and `derived`.

Run it with `uv run run_at_site.py --config config/demo.json --script code/imv_episodes.py`.

## Definitions

- Tables: `hospitalization`, `respiratory_support`.
- Fill device categories forward with `clifpy.process_resp_support_waterfall` (pass
  `verbose=False`). It expects UTC timestamps and returns lower-case categories.
- **Episode**: a run of consecutive IMV rows inside one hospitalization (the waterfall carries
  IMV forward, hour by hour, until the next documented device), which is one
  `(hospitalization_id, device_cat_id)` group where `device_category` is `imv`. Its duration is
  the last `recorded_dttm` minus the first, in hours.
- **IMV hours** of a hospitalization: the sum of its episode durations.
- **Duration band**: `<24 h`, `24 to 96 h`, `>96 h` of IMV hours.
- **Hours to IMV**: first episode start minus `admission_dttm`.
- **Died**: `discharge_category` is "Expired".

## Output: two result tables

`imv_summary`, rows are independent metrics, count column `n`:

| metric | n |
|---|---|
| hospitalizations | all hospitalizations |
| hospitalizations_with_imv | those with at least one episode |
| imv_episodes | episodes |
| died_in_hospital | hospitalizations with IMV that died |

`imv_by_duration`, one row per band, count columns `n_hospitalizations`, `n_died` and
`n_with_hours_to_imv`:

| duration_band | n_hospitalizations | n_died | pct_died | median_imv_hours | n_with_hours_to_imv | median_hours_to_imv |
|---|---|---|---|---|---|---|

A statistic depends on the count of stays that actually went into it, which is not always the
size of its group. `pct_died` depends on `n_hospitalizations` and `n_died`. `median_imv_hours`
depends on `n_hospitalizations`. `median_hours_to_imv` depends on `n_with_hours_to_imv`, the
number of stays in the band whose time to IMV is not missing: a median over one measured stay
is that patient's value. Declare each in the `Table` so the gate blanks the right cells. Round
derived values to one decimal.

## Doubts and checks

You cannot see the site's data, so write down what you cannot settle on the demo. A doubt you keep
to yourself is the costly mistake: it becomes a wrong number nobody questions. A doubt that turns
out fine costs one line.

- `DOUBTS = {"check_name": "one sentence saying what could be wrong and why the demo cannot
  show it"}`. Names are lower-case words joined by underscores. File two or three of your own.
  A doubt filed at the site is extra. Never remove a doubt or its check, even a cleared one.
- Each doubt has one check: a top-level function `check_<name>(...)` that returns the number of
  hospitalizations the doubt would affect, **counted on the tables as your script uses them**. So
  it reads 0 where nothing is wrong, and 0 again once your script handles the case.
- `checks` is a table with one row per doubt: columns `check` and `n`, count column `n`, each `n`
  the result of that doubt's function.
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
- After a site run you may file a new doubt for a number in the bundle that looks implausible.
  That is the only way your reading of the results counts: as a check, not as a verdict.

## Acceptance on the demo data

| metric | n |
|---|---|
| hospitalizations | 310 |
| hospitalizations_with_imv | 59 |
| imv_episodes | 65 |
| died_in_hospital | 13 |

Bands hold 24, 15 and 20 hospitalizations. The 13 deaths split so that every band's `n_died` is
under 11, so the released file shows `<11` there and an empty `pct_died`. Every check reads 0. The run prints a status line and
the outbound checks, and exits 0.
