# Code goes to the data: building an EHR analysis with an agent that never sees a patient row

A Claude cookbook from the [CLIF consortium](https://clif-icu.com) and Anthropic.

Hospitals cannot send patient data to a model, and a coding agent cannot sit inside the hospital
firewall. Analysis code still has to be written, and it still breaks the first time it meets real
data. This cookbook shows a loop that lets an agent do the writing and the fixing without ever
seeing a patient row:

1. The agent builds and debugs the analysis on open demo data in a common data model.
2. A site analyst runs the same code on the real data, behind the firewall. No agent is present.
3. Only a checked bundle comes back: result tables of counts and medians with small groups hidden,
   and a schema report on the tables' structure. No row comes back.
4. The agent files its doubts, each with a deterministic check that counts. Code decides which the
   site run confirmed, the agent fixes those, and the loop repeats until a fix rule passes.

![One round: the agent writes and refactors on demo data, the site analyst runs, code audits and decides, the agent fixes, and the analyst releases once the fix rule passes.](images/round.png)

Code crosses to the data. Rows never cross to the model.

The worked example counts invasive mechanical ventilation episodes and in-hospital mortality by
ventilation duration, on the [CLIF](https://clif-icu.com) format with
[clifpy](https://pypi.org/project/clifpy/). A short section shows what a port to OMOP needs.

## What you'll learn

- Keep an Agent SDK agent away from data it must not read with deny rules, a hook and a sandbox,
  and test each one.
- Return only checked aggregates and a schema report from a site run.
- Have the agent list what it could not verify as checks that count, and let your own code decide
  which are real and when a fix stands.
- See what a port to another data model needs: four config values and your own content.

## Prerequisites

- Python 3.11 or 3.12 and [uv](https://docs.astral.sh/uv/).
- Optional: an `ANTHROPIC_API_KEY` for the agent cells (see below).

## Run it

```bash
uv sync
uv run pytest
uv run jupyter nbconvert --to notebook --execute --inplace sensitive_data_analysis.ipynb \
  --ClearMetadataPreprocessor.enabled=True --ClearMetadataPreprocessor.clear_notebook_metadata=False
```

Every cell runs without an API key: committed reference scripts, one per round, take the agent's
place, and the run takes under a minute.

To have the agent write and fix the code itself, put your key in a `.env` file in this folder
before the last command:

```bash
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env
```

A run with the agent takes several minutes and costs under $1. `.env` is in `.gitignore`. It
works in a temporary copy of `icu_project/`, with its shell in an OS sandbox (on Linux this needs
`bubblewrap` and `socat`; the run stops if the sandbox cannot start). The site is a second
temporary folder that the agent is denied. The agent's choices vary between runs, so the rounds
may not match the committed outputs line for line; the last round repeats until the fix rule
passes, for at most three more rounds. The two
flags keep run timings out of the committed notebook.

Once `.env` holds a key, every run of the notebook uses it. For a run without the agent, put
`ANTHROPIC_API_KEY=` (empty) in front of the command.

### What a good run looks like

- With a key, the guards cell shows three `REFUSED` lines, one per guard. Without one, that
  cell is skipped.
- The last verdict table shows `pass` on all five lines of the fix rule.
- "The last site bundle equals the final script's demo results: True".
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
| `stand_in_site.py` | Builds the stand-in site: the demo data with six planted faults and a canary. |
| `prompts/` | The three prompts the notebook prints and sends. |
| `images/` | The two figures, with their SVG sources. |
| `icu_project/code/` | Empty on purpose. The agent writes the analysis script here during a run. |
| `reference/` | The agent's script as committed copies, one per round, for runs without a key. |
| `tests/` | Tests for the gate, the runner, the hook, the loop round by round, and the notebook's format. |

## Data

The only data used is the open-access MIMIC-IV Clinical Database Demo (100 patients) in CLIF
format, as shipped inside the `clifpy` 2.1.0 wheel. It is published by PhysioNet under the
[Open Database License (ODbL) v1.0](https://opendatacommons.org/licenses/odbl/1-0/). It is not
the credentialed MIMIC-IV database. The "site" in the notebook is a copy of that demo with faults
planted; no real site data was used to build or test anything here.

Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R. (2023). MIMIC-IV
Clinical Database Demo (version 2.2). PhysioNet. https://doi.org/10.13026/dp1f-ex47

## Credits

- Guard hook: vendored from
  [`clif-sensitive-data-demo`](https://github.com/Common-Longitudinal-ICU-data-Format/clif-sensitive-data-demo)
  `.claude/hooks/no-row-dumps.py` at commit `9732ded43e80e3b1e442cebd2c024f48a648aafa`, as
  `icu_project/.claude/hooks/no_row_dumps.py`, with the changes listed in the file header.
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
