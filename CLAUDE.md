# CLIF Claude cookbook

A short, public Claude cookbook co-built by the CLIF consortium and Anthropic (Nathan Eagle, Beneficial Deployments). Anthropic reviews it before publishing. Owner: Kaveri Chhikara. PI: Will Parker.

## The recipe

For any group whose patient data cannot leave their site:

1. An agent builds and debugs an analysis on demo data in a common data model.
2. The same code runs on real data behind the site's firewall. A human runs it; no agent is present.
3. Only a checked bundle comes back to the agent: gated aggregates and a schema report with no rows. The agent fixes what broke.
4. Repeat until it runs clean on real data.

CLIF and the clifpy demo data are the worked example. A short section carries the pattern to OMOP. The ETL-validation cookbook is out of scope.

## Hard rules

- **Demo data only.** No real patient data, PHI or site identifiers in code, outputs, logs, notebook outputs or commits. The "site" in the notebook is a fault-injected copy of the demo data.
- **Open demo is not credentialed MIMIC.** The data here is the open-access MIMIC-IV demo in CLIF format (ODbL, 100 patients), as shipped in the clifpy wheel. Never send patient-level data from credentialed MIMIC or any real site to the API. Aggregates may go, as they may be published: a gated bundle, with counts under the threshold suppressed, once the person responsible for the data has read and released it.
- **Aggregates only on the way back.** Every result table returned to the agent passes the release gate (`icu_project/utils/release.py`), and every bundle passes the outbound check in `run_at_site.py`. Counts under the threshold are suppressed. The threshold is one config value, `min_cell`, default 11 until Will confirms.
- **Reruns from a clean machine.** Pinned versions, committed `uv.lock`, documented setup, no step that depends on a local path or a private repo.
- **Short.** A cookbook, not a manual: about 40 cells and 2,600 words of prose, the size of Anthropic's "Unblocking Code Review" cookbook, which this one is modelled on.
- **No data model in the machinery.** `run_at_site.py` and `utils/release.py` never name CLIF; they read the `cdm` block in the config. A test enforces it.
- **Failures become tests.** When a run goes wrong, the fix is a deterministic check in code (the proof rule, the fix rule, the outbound check, a test), not only another line of instruction to the agent.
- **No pushes or PRs without Kaveri's yes.** That includes this repo and every upstream repo named in the plan.

## House format (anthropics/claude-cookbooks)

- Agent runs go through the Claude Agent SDK in-process, loading this project's `CLAUDE.md` and `.claude/settings.json` with `setting_sources=["project"]`. No shelling out to `claude -p`, no screenshots.
- Intro leads with the problem, then "By the end of this cookbook, you'll be able to:" with 2 to 4 bullets. Then `## Prerequisites`, `## Setup`.
- `%%capture` on `%pip install`; `dotenv.load_dotenv()`; a `MODEL` constant holding a non-dated alias.
- Explanatory text before every code cell. Notebook outputs are kept. It must run top to bottom with no error outputs.
- Conclusion maps back to the objectives. Registry entry and `authors.yaml` entry go in the PR to Anthropic's repo.
- ruff as upstream runs it: line length 100, rule set including `S` (bandit), every `.py` and `.ipynb` except the vendored hook. An intended subprocess call carries `# noqa: S603` and its reason.
- The agent runs in a copy of `icu_project/` outside the repo: with `setting_sources=["project"]` the SDK also loads every `CLAUDE.md` above `cwd`, including this one. The site is a second temporary folder that the agent is denied.
- Each stage follows one rhythm: **Why.**, **Prompt.**, **Code.**, then "In our run…". Prompts live in `prompts/` and are printed.

## Sources this builds on

| Piece | Repo | Pin to |
|---|---|---|
| Demo data and analysis library | `clifpy` (PyPI 2.1.0, demo in the wheel) | exact version |
| CLIF skill | `Common-Longitudinal-ICU-data-Format/skills` (`clif-icu@clif-skills`) | commit SHA |
| Guard hooks | `Common-Longitudinal-ICU-data-Format/clif-sensitive-data-demo` `.claude/hooks/` | vendored copy, SHA noted |
| Project layout | `Common-Longitudinal-ICU-data-Format/CLIF-Project-Template` | layout only |
| Release check | `AartikSarma/clif-cloud-env`, `clifkit` branch | adapted, credited |
