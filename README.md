# Analyzing data an agent is not allowed to see

A Claude cookbook from the [CLIF consortium](https://clif-icu.com) and Anthropic.

Hospitals cannot send patient data to a model, and a coding agent cannot sit inside the hospital
firewall. Analysis code still has to be written, and it still breaks the first time it meets real
data. This cookbook shows a loop that lets an agent do the writing and the fixing without ever
seeing a patient row:

1. The agent builds and debugs the analysis on open demo data in a common data model.
2. A person runs the same code on the real data, behind the firewall. No agent is present.
3. Only a gated bundle comes back: aggregate tables with small counts suppressed, and a run report
   with no data values in it.
4. The agent reads the bundle, fixes what broke, and the loop repeats until the run is clean.

![The loop: the agent writes code on demo data, only the code crosses to the site, a person runs it there, and only gated aggregates come back, read by a person first.](images/loop.png)

Code crosses to the data. Data never crosses to the model.

The worked example counts invasive mechanical ventilation episodes and in-hospital mortality by
ventilation duration, on the [CLIF](https://clif-icu.com) format with
[clifpy](https://pypi.org/project/clifpy/). A short section carries the pattern to OMOP.

## What you'll learn

- Confine an agent to demo data with project rules, deny rules and a fail-closed hook, and prove
  that the guardrails hold.
- Run agent-written code on data the agent cannot see, and return only a gated bundle of
  aggregates and a sanitized run report.
- Close the loop: have the agent fix a failed run from the bundle alone.
- Carry the pattern to another common data model.

## Prerequisites

- Python 3.11 to 3.13 and [uv](https://docs.astral.sh/uv/).
- Optional: an `ANTHROPIC_API_KEY` for the four agent cells (see below).

## Run it

```bash
uv sync
uv run pytest
uv run jupyter nbconvert --to notebook --execute --inplace sensitive_data_analysis.ipynb \
  --ClearMetadataPreprocessor.enabled=True --ClearMetadataPreprocessor.clear_notebook_metadata=False
```

Every cell runs without an API key: the four agent cells print that they were skipped, and a
committed reference copy of the agent's code stands in. With `ANTHROPIC_API_KEY` in a `.env`
file, the agent writes and fixes the code itself, in a temporary copy of `icu_project/`, with its
shell in an OS sandbox (on Linux this needs `bubblewrap` and `socat`). The two flags keep run
timings out of the committed notebook.

## What is in here

| Path | What it is |
|---|---|
| `sensitive_data_analysis.ipynb` | The cookbook. |
| `icu_project/` | The agent's working directory: rules, task, configs, settings and hook. |
| `icu_project/utils/release.py` | The release gate. Every file in the return bundle passes through it. |
| `icu_project/run_at_site.py` | The one command a person runs on the site data. |
| `icu_project/make_site_data.py` | Builds the stand-in "site": the demo data with five seeded faults. |
| `icu_project/config/policy.json` | The suppression threshold (`min_cell`) and the zero rule, in one place. |
| `reference/` | The agent's code as committed reference copies: the first draft and the fix. |
| `tests/` | Tests for the gate, the hook, the site builder and both run paths. |

## Data

The only data used is the open-access MIMIC-IV Clinical Database Demo (100 patients) in CLIF
format, as shipped inside the `clifpy` 2.1.0 wheel. It is published by PhysioNet under the
[Open Database License (ODbL) v1.0](https://opendatacommons.org/licenses/odbl/1-0/). It is not
the credentialed MIMIC-IV database. The "site" in the notebook is a copy of that demo with faults
injected; no real site data was used to build or test anything here.

Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R. (2023). MIMIC-IV
Clinical Database Demo (version 2.2). PhysioNet. https://doi.org/10.13026/dp1f-ex47

## Credits

- Guard hook: vendored from
  [`clif-sensitive-data-demo`](https://github.com/Common-Longitudinal-ICU-data-Format/clif-sensitive-data-demo)
  `.claude/hooks/no-row-dumps.py` at commit `9732ded43e80e3b1e442cebd2c024f48a648aafa`, as
  `icu_project/.claude/hooks/no_row_dumps.py`, with the changes listed in the file header.
- Release gate: adapted from the release check on the `clifkit` branch of
  [`clif-cloud-env`](https://github.com/AartikSarma/clif-cloud-env) (suppression with blanked
  derived values, identifier and date rejection, a manifest with checksums).
- Project layout: [`CLIF-Project-Template`](https://github.com/Common-Longitudinal-ICU-data-Format/CLIF-Project-Template).
- Domain skill: [`clif-icu`](https://github.com/Common-Longitudinal-ICU-data-Format/skills), pinned in the
  notebook to commit `a3c4281`.

## License

Code: MIT. Demo data: ODbL, see above.
