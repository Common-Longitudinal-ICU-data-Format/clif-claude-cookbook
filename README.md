# Code goes to the data: building an EHR analysis with an agent that never sees a patient row

A Claude cookbook from the [CLIF consortium](https://clif-icu.com) and Anthropic.

Hospitals cannot send patient data to a model, and a coding agent cannot sit inside the hospital
firewall. Analysis code still has to be written, and it still breaks the first time it meets real
data. This cookbook shows a loop that lets an agent do the writing and the fixing without ever
seeing a patient row:

1. A person starts the project: the task, the rules and the guards.
2. The agent builds and refactors the analysis on open demo data in a common data model, and files
   its doubts: what in the real data could break the code. Each doubt has a deterministic check
   that counts the stays affected.
3. A site analyst runs the same code on the real data, behind the firewall. No agent is present.
4. Three things come back, and no row: diagnostics (a schema report, and an error report after a
   crash), aggregate results with small groups hidden, and the analyst's response.
5. Code decides which doubts the site run confirmed, and the agent fixes those. A check is sealed
   once filed, so it cannot be rewritten to pass.
6. The loop repeats until a fix rule in code passes. The analyst then decides whether the results
   are released.

![The loop: the agent writes on demo data, the analyst runs at the site, code audits and decides, the agent fixes, the analyst releases.](images/round.png)

Code crosses to the data. Rows never cross to the model.

The worked example finds patients with severe hypoxemic respiratory failure on the ventilator
(ventilated for more than 24 hours, worst P/F under 100 in the first 24) and describes them in a
Table 1, on the [CLIF](https://clif-icu.com) format with
[clifpy](https://pypi.org/project/clifpy/). A short section shows what a port to OMOP needs.

## What you'll learn

- Keep an Agent SDK agent away from data with deny rules, a hook and a sandbox, and test each one.
- Return only checked aggregates and a schema report from a site run.
- Have the agent file what it could not verify as checks, and let your code decide which are real.
- See what a port to another data model needs: four config values and your own content.

## Prerequisites

- Python 3.11 or 3.12 and [uv](https://docs.astral.sh/uv/).
- Optional: an `ANTHROPIC_API_KEY` for the agent cells (see below).

## Run it

```bash
uv sync
uv run pytest
uv run jupyter nbconvert --to notebook --execute sensitive_data_analysis.ipynb --output my_run.ipynb
```

This writes your run to `my_run.ipynb` and leaves the committed notebook, with its saved outputs,
as it is.

Every cell runs without an API key: committed reference scripts, one per round, take the agent's
place, and the run takes under a minute.

To have the agent write and fix the code itself, put your key in a `.env` file in this folder
before the last command:

```bash
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env
```

A run with the agent takes about 3 minutes and costs under $1. `.env` is in `.gitignore`. It
works in a temporary copy of `icu_project/`, with its shell in an OS sandbox (on Linux this needs
`bubblewrap` and `socat`; the run stops if the sandbox cannot start). The site is a second
temporary folder that the agent is denied. The agent's choices vary between runs, so the rounds
may not match the committed outputs line for line; the last round repeats until the fix rule
passes, for at most three more rounds.

Once `.env` holds a key, every run of the notebook uses it. For a run without the agent, put
`ANTHROPIC_API_KEY=` (empty) in front of the command.

### What a good run looks like

- With a key, the guards cell shows three `REFUSED` lines, one per guard. Without one, that
  cell is skipped.
- The last verdict table shows `pass` on all six lines of the fix rule.
- "The last site bundle's counts are three times the demo's: True".
- In the table of planted faults, the "final script" column reads "same as on clean data" on
  every row.
- "canary among them: False".

The rounds in between differ from run to run. If a run ends another way, please open an issue
with the last verdict table and the table of planted faults. Neither holds any data.

## What is in here

| Path | What it is |
|---|---|
| `sensitive_data_analysis.ipynb` | The cookbook. |
| `icu_project/` | The project that travels to the site: the agent's rules and task, configs, settings and hook. |
| `icu_project/run_at_site.py` | The one command the site analyst runs on the site data. It writes the bundle and runs the outbound check. |
| `icu_project/utils/release.py` | The release gate. Every result table passes through it. |
| `icu_project/config/` | One config per side. Each holds `min_cell` and the `cdm` block of data-model names. |
| `stand_in_site.py` | Builds the stand-in site: the demo's patients three times over, with seven planted faults and a canary. |
| `prompts/` | The three prompts the notebook prints and sends. |
| `images/` | The two figures, with their SVG sources. |
| `icu_project/code/` | Empty on purpose. The agent writes the analysis script here during a run. |
| `reference/` | The agent's script as committed copies, one per round, for runs without a key. |
| `tests/` | Tests for the gate, the runner, the hook, the loop round by round, and the notebook's format. |

## Data

Everything you can run here uses one dataset: the open-access MIMIC-IV Clinical Database Demo
(100 patients) in CLIF format, as shipped inside the `clifpy` 2.1.0 wheel. It is published by
PhysioNet under the
[Open Database License (ODbL) v1.0](https://opendatacommons.org/licenses/odbl/1-0/). The "site"
in the notebook is that demo copied three times under new identifiers, with faults planted.

One section of the notebook, "What happened on real data", reports aggregate counts from one supervised loop on the full, credentialed MIMIC-IV database in CLIF format. That data is not in this repository and no row of it was sent to a model. MIMIC-IV in CLIF format is published on PhysioNet as MIMIC-IV-Ext-CLIF, under credentialed
access.

## References

- **CLIF.** Rojas, J. C., et al. (2025). A common longitudinal intensive care unit data format
  (CLIF) for critical illness research. Intensive Care Medicine, 51(3), 556-569.
  https://doi.org/10.1007/s00134-025-07848-7
- **MIMIC-IV demo.** Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R.
  (2023). MIMIC-IV Clinical Database Demo (version 2.2). PhysioNet.
  https://doi.org/10.13026/dp1f-ex47
- **MIMIC-IV in CLIF format.** Liao, Z., Guleria, S., Smith, K., et al. (2026). MIMIC-IV-Ext-CLIF:
  MIMIC-IV in the Common Longitudinal ICU data Format (CLIF) (version 1.1.0). PhysioNet.
  https://doi.org/10.13026/j481-g420
- **MIMIC-IV.** Johnson, A. E. W., Bulgarelli, L., Shen, L., et al. (2023). MIMIC-IV, a freely
  accessible electronic health record dataset. Scientific Data, 10, 1.
  https://doi.org/10.1038/s41597-022-01899-x

## Credits

- Release gate: adapted from the release check on the `clifkit` branch of
  [`clif-cloud-env`](https://github.com/AartikSarma/clif-cloud-env) (suppression with blanked
  derived values, identifier and date rejection).
- The doubt, proof-rule and fix-rule structure follows Anthropic's
  [Unblocking Code Review](https://platform.claude.com/cookbook/managed-agents-cma-review-pull-requests)
  cookbook, where code, not the agent, decides what is proven and fixed.
- Project layout: [`CLIF-Project-Template`](https://github.com/Common-Longitudinal-ICU-data-Format/CLIF-Project-Template).
- Domain skill: [`clif-icu`](https://github.com/Common-Longitudinal-ICU-data-Format/skills), pinned in the
  notebook to commit `a3c4281`.

## License

Code: MIT. Demo data: ODbL, see above.
