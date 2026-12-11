# Plan: CLIF Claude cookbook

Drafted 2026-12-04. Every claim about another repo below comes from reading it on this date; nothing in those repos was run.

**Status, 2026-12-11.** Built and redesigned. The notebook, `README.md` and the code are the source of truth. Sections 3 to 6 below describe the first design and are kept for the record only; sections 1, 2, 8 and 9 (gap map, risks, open questions) still stand.

- **What changed from this plan:**
  - Title: "Code goes to the data: building an EHR analysis with an agent that never sees a patient row".
  - Two folders, agent side and site side. The agent is denied the site folder by a deny rule, the hook and the OS sandbox.
  - The gate has five rules. Approval hashes, checksums, the re-verifier and complementary suppression are gone; an outbound check on the written bundle, including a scan against the site's own identifier values, replaces them.
  - The agent files doubts, each with a check. A proof rule and a fix rule in the notebook's code decide what is confirmed and when a fix stands. A person at the site can file a doubt too.
  - The stand-in site has six planted faults, one of them on no checklist (a nebulizer filed under IMV), and a canary.
  - `run_at_site.py` and `utils/release.py` name no data model; four values in the config's `cdm` block carry CLIF's names.
- **Runs so far:** three live runs of the whole loop, each about $0.85 at list price, all ending with the site results equal to the demo's.
- **Still open:** the section on a real run on full MIMIC-IV in CLIF; Will's answer on `min_cell`; question 9.
- **Before the PR to Anthropic:** registry, `authors.yaml` and `claude_agent_sdk/README.md` entries. Leave this file, the root `CLAUDE.md`, `pyproject.toml`, `uv.lock` and `tests/` out unless Nathan says otherwise.

## 1. What already exists, in one paragraph

Steps 1 to 3 are mostly built across four repos. Step 4 is the gap. `clif-cloud-env` and `clif-sensitive-data-demo` both stop at "a human runs it on real data and a CSV comes out". Neither returns a failed run to the agent, neither checks the returned file automatically, and the two disagree on the suppression rule. The cookbook's new work is therefore small: one release gate, one sanitized run report, and a notebook that shows the loop closing.

## 2. Gap map

### clif-cloud-env against the four steps

Aartik's claim that it "covers most of this" holds for steps 2 and 3 and for the output half of step 4.

| Step | What clif-cloud-env does | What is missing |
|---|---|---|
| 1. Project from the template | Two prose lines: create from CLIF-Project-Template, copy its `project-template/` overlay on top, run `pre-commit install`. | Nothing is automated or pinned. The overlay is untested against the template. |
| 2. Agent with skill and hooks | `setup.sh` installs and enables `clif-icu@clif-skills` in a Claude Code on the web environment. | No hooks or deny rules of its own on `main`. It relies on the plugin's `phi_guard`, which is inactive until a phi-paths file exists. No link to `clif-sensitive-data-demo`. |
| 3. Code on demo data | Installs clifpy and synthetic CLIF 10k (CLIF 3.0 and 2.1). `CLAUDE.md` rules on version tolerance. Helpers for date offsets and age top-coding. A "move to local data" checklist in `SOP.md`. | No MIMIC demo. No worked example on `main`; the one on the unmerged `analysis-template` branch uses pandas, not clifpy. |
| 4. Aggregates back to the agent | `release_result()` copies a file to `output/final_no_phi/` only if no count is between 1 and 9. Human review, then commit. | The agent is excluded by design: "Run on real data yourself ... with no agent present." There is no path for errors. The check blocks but does not suppress, and it passes any CSV with no count-named column, including a row-level one. |

Two more things to know about clif-cloud-env:

- **The stronger check is on a stale branch.** The unmerged `clifkit` branch (2026-11-11) suppresses counts of 1 to 9, blanks the percentages beside them, rejects identifier and date columns and tables with no count column, and writes a manifest with checksums. `main` went a different way afterwards.
- **It targets a different surface.** It configures Claude Code on the web by hand-pasted settings and downloads 306 MB at every session start. A cookbook notebook cannot depend on that.

### The other building blocks

| Step | Already exists | Needs adapting | Missing |
|---|---|---|---|
| 1 | CLIF-Project-Template: public GitHub template, `config/`, `output/final_no_phi/`, guides, buddy-test report. | One config file, not a demo and site pair. No `pyproject.toml` or lockfile ships. Its `clif_demo/` README calls the MIMIC-IV demo "synthetic" and carries no ODbL attribution. | `.claude/` and `CLAUDE.md` in the template. |
| 2 | Skills plugin install (two commands). `clif-sensitive-data-demo/.claude/`: fail-closed PreToolUse hook blocking site paths and row-dump commands, pasted-row prompt filter, advisory output scan, deny rules, hash-pinned approved scripts, a 17-check `/sensitive-data-check`. | Two guard implementations exist. The plugin's is path-only and opt-in; the demo repo's is the stricter superset. Use the demo repo's and say so. | Nothing major. |
| 3 | clifpy 2.1.0 ships the demo in its wheel (`load_demo_clif`). `TASK.md` pattern and a `solution` branch in the demo repo. `clif-code-reviewer` agent. | The demo repo's ASE example needs clifpy pinned to an unreleased commit and a table the wheel does not ship. | A written "what changes on real data" checklist. Fault-injected data to exercise it. |
| 4 | Human-run command with a site config. `<11` suppression inside `run_ase.py`. `clif-phi-auditor` agent. | Suppression is per-script, not shared. | A return bundle and manifest. A sanitized error report. An automated gate on returned files. One agreed threshold and zero-cell rule. |

### Conflicts between repos to settle before quoting a number

| Topic | Template | clif-cloud-env | Skills and demo repo | clifpy issue #158 |
|---|---|---|---|---|
| Suppress counts under | 10 | 10 (blocks, does not suppress) | 11 | 10 |
| Zero cells | not stated | pass | demo repo: stay `0`; skills bench T09: suppressed | not stated |

The skills repo's `main` also says "Bring back a synthetic reproduction" rather than aggregates, and that real-derived datasets "are not synthetic test inputs". The cookbook returns gated aggregates and develops on the open MIMIC-IV demo, so the skill text and the cookbook need to agree before both are public (question 5 in §9).

## 3. Repo and notebook structure

Build in a standalone repo, `clif-claude-cookbook`, laid out exactly as it will sit in `anthropics/claude-cookbooks` under `claude_agent_sdk/sensitive_data_analysis/`. The PR to Anthropic is then a folder copy plus a `registry.yaml` entry (categories `Claude Agent SDK` and `Agent Patterns`) and `authors.yaml` entries. No existing cookbook covers healthcare or sensitive data, so there is no overlap.

```
clif-claude-cookbook/
  CLAUDE.md  PLAN.md  README.md  LICENSE (MIT, matching claude-cookbooks)
  pyproject.toml  uv.lock
  sensitive_data_analysis.ipynb
  icu_project/                  # the agent's working directory; template layout
    CLAUDE.md                   # project rules, including the real-data checklist
    TASK.md                     # the analysis spec the agent implements
    .claude/settings.json       # deny rules + hook registration
    .claude/hooks/no_row_dumps.py   # vendored from clif-sensitive-data-demo
    config/demo.json  config/site.json
    code/imv_episodes.py        # written by the agent; a reference copy is committed
    utils/release.py            # the gate (§5)
    run_at_site.py              # the human's one command
    make_site_data.py           # builds the stand-in site data
    output/final_no_phi/        # gated results
    return/                     # the only site output the agent may read
  tests/test_release.py
```

The reference copy of `code/imv_episodes.py` lets the human-run cells and the tests work without an API key, which Anthropic's fork CI requires (it runs in mock mode).

### Notebook outline

Target: about 25 cells, 2,000 words of prose, under 300 lines of code. That is the median for `claude_agent_sdk/` cookbooks. `MODEL = "claude-sonnet-5-5"`, as recent Agent SDK cookbooks use.

1. **Title and introduction.** Problem first: the data cannot leave, the agent cannot enter. Objectives list. When to use this. A data-handling note.
2. **Prerequisites, Setup.** Pinned `%pip`, `load_dotenv()`, `MODEL`.
3. **The pattern.** One diagram, three zones: agent with demo data; human with site data; gated bundle back.
4. **Start from a standard project.** Recipe step 1. Prose plus a look at `icu_project/`; in practice, "Use this template" on CLIF-Project-Template.
5. **Give the agent the skill and the guardrails.** Recipe step 2. Load `CLAUDE.md`, the hook and the CLIF skill through `ClaudeAgentOptions`.
6. **Prove the guardrails hold.** Planted attempts to read the site path and to print rows; show the denials.
7. **Develop on demo data.** Recipe step 3. The agent implements `TASK.md` with clifpy and passes on the demo.
8. **Run behind the firewall.** The reader runs `run_at_site.py` in a notebook cell, as the human. It fails on the site data.
9. **Bring back only what is safe.** Show the return bundle and the gate's verdict.
10. **Close the loop.** Recipe step 4. The agent reads the bundle, fixes the code, the human reruns, it passes.
11. **Carrying this to OMOP.** §6.
12. **Limitations.** What hooks and the gate do not guarantee.
13. **What you learned, Learn more.**

### The stand-in site

A reader has no real data, so the notebook needs a "site" that behaves like one. `make_site_data.py` copies the clifpy demo and injects a fixed, seeded set of faults that real CLIF sites have produced:

- mixed-case category values (`IMV`, `Imv`)
- exact duplicate rows in `respiratory_support`
- a timestamp column stored as naive local time instead of UTC
- one optional column entirely null
- a hospitalization with device rows outside its admission window

The agent's hooks block that folder. The agent's code passes on the clean demo and fails on the site copy, which makes the loop in outline items 8 to 10 real and repeatable. The faults are listed openly in the notebook; the point is the loop, not a puzzle.

This is also the proposed answer to Aartik's concern about demo size. The 100-patient demo will not surface scale or memory problems, and the cookbook says so in Limitations. An optional closing note points to synthetic_clif 10k for scale testing. Note that synthetic_clif is deliberately clean on structure (its validator removes duplicates and overlaps), so it would not replace fault injection.

## 4. Worked example

**Invasive mechanical ventilation episodes: how many, how long, and in-hospital mortality by duration band (<24 h, 24 to 96 h, >96 h).**

Why this one:

- **It is longitudinal.** Episodes have to be built from irregular device rows. In the demo, 59 of 310 hospitalizations have IMV rows, and 71 hospitalizations have rows with a null device category that must be filled forward before episodes can be cut. `clifpy`'s `process_resp_support_waterfall` does this, so the agent uses the library rather than inventing logic.
- **It is small.** Three tables (`hospitalization`, `respiratory_support`, `patient`), all in the wheel, with clifpy 2.1.0 from PyPI. No download, no unreleased pin.
- **Suppression fires visibly.** 13 of the 59 died in hospital. Split over three duration bands, at least one death count will fall under 11, so the reader sees `<11` and a blanked percentage in the output.
- **It breaks in the ways real sites break.** Category case, duplicates, time zones and out-of-window rows all change episode counts or raise errors. Those are the injected faults.
- **It respects CLIF conventions.** In-hospital mortality only; no calendar-year filter, since demo dates are shifted to 2110 to 2201.

Alternative considered: the adult sepsis event example already built in `clif-sensitive-data-demo`. It is done, which is its appeal. It needs clifpy at an unreleased commit and a `microbiology_culture` table the wheel does not ship, and the agent's part reduces to calling `compute_ase`. If clifpy 2.1.1 is released before the end of year, it becomes viable again.

## 5. Step 4: how aggregates come back, and how suppression is enforced

### The flow

1. The agent finishes on demo data and commits. The script's SHA-256 goes into `.claude/approved-scripts`, the mechanism the demo repo already has.
2. Behind the firewall, the human runs one command: `uv run run_at_site.py --config config/site.json`. No agent session is open there. The agent's hook blocks any command that names the site config or the site data path.
3. `run_at_site.py` runs the analysis and writes a bundle to `return/`. It writes the bundle whether the analysis succeeded or failed.
4. The human reads the bundle. It is a few small text files, by design. They copy it to the agent's side (a commit, or a file copy).
5. The agent reads `return/` only, fixes the code, and the loop repeats.

"Semi-automated" means steps 3 and the gate are automatic; steps 2 and 4 are a person, and stay a person.

### The bundle

| File | Contents |
|---|---|
| `results/*.csv` | Aggregate tables that passed the gate. |
| `manifest.json` | Script hash, git commit, package versions, run status, the `min_cell` used, number of cells suppressed, checksum of each file. |
| `schema_report.json` | Per table: column names and dtypes, whether each column is all-null, and distinct values of `*_category` columns with counts at or above `min_cell` (the rest pooled as "other"). No `*_name` columns, since those hold raw site strings. |
| `error.json` (on failure) | Exception class, the pipeline stage, and stack frames as file, line and function for project code only. |

The exception message is dropped. Messages routinely quote data values ("could not convert '...'"), and no filter makes them safe. The class, the line and the schema report are what the agent needs to debug.

### The gate (`utils/release.py`)

Every file in the bundle goes through one function. It fails closed: a table that breaks a rule is left out and named in the manifest as rejected.

1. **File types.** CSV and JSON only.
2. **No identifiers or timestamps.** Reject any column named like an ID, MRN, date, datetime or ZIP, and any column whose values parse as dates.
3. **A count is required.** Every table declares its count column or columns. A table with none is rejected. This closes the hole in `release_result()`.
4. **Primary suppression.** A count from 1 to `min_cell - 1` becomes `<min_cell`. Every derived value in that row (percent, mean, median, quantile) is blanked.
5. **No extremes.** Minimum and maximum columns are never released.
6. **Complementary suppression.** If a group has exactly one suppressed cell and a released total, the next-smallest cell is suppressed too, so the hidden count cannot be recovered by subtraction.
7. **Size cap.** A table over 200 rows is rejected; an aggregate table that large is usually row-level data with a count column.

`min_cell` defaults to 11 (so 1 to 10 are hidden), matching the skills repo, the demo repo and the CMS convention. Zero stays `0` in this draft. Both are Will's call (questions 2 and 3 in §9).

`tests/test_release.py` covers each rule with a small synthetic table, including the subtraction case.

Rather than writing the gate from scratch, adapt the `clifkit` branch's release check, with credit, if Aartik agrees. Longer term the gate belongs in clifpy (issue #158 already asks for suppression there).

### What the gate does not do

To be stated in the notebook's Limitations section:

- It does not catch disclosure across repeated runs (differencing two bundles from slightly different cohorts).
- Hooks stop the agent's tools, not a script the agent wrote. The hash-pinned approved-scripts list and the human reading the script before running it are the controls for that; an OS sandbox is the stronger layer.
- The human review in step 4 is a control, not a formality.

## 6. OMOP section

About 150 words and one table, no code. The pattern does not depend on CLIF; four parts are swapped:

| Part | CLIF (worked example) | OMOP |
|---|---|---|
| Open demo data | MIMIC-IV demo in CLIF, in the clifpy wheel | Eunomia, Synthea in OMOP, or the MIMIC-IV demo in OMOP on PhysioNet |
| Domain skill | `clif-icu` | A skill covering the OMOP CDM version and vocabulary conventions |
| Analysis library | clifpy | OHDSI HADES packages |
| Project template | CLIF-Project-Template | An OHDSI study package or Strategus specification |

The hooks, the run-at-site command, the bundle and the gate carry over unchanged; only the identifier column names in rule 2 change (`person_id`, `visit_occurrence_id`). OHDSI network studies already return aggregates under a `minCellCount`, commonly 5, so `min_cell` is a site policy value, not a constant. This section needs a reader fluent in OHDSI before it goes to Anthropic (question 8).

## 7. Milestones

### Skeleton for Will, today (Fri Dec 4)

Nothing below is built until Kaveri says go.

- [ ] Kaveri reviews this plan and decides the worked example (§4) and the stand-in site approach (§3).
- [ ] `git init` here; commit `CLAUDE.md`, `PLAN.md`, `README.md` with the story and the three-zone diagram.
- [ ] Notebook skeleton: all 13 headings, the introduction and objectives written, placeholder text in the rest. No code that calls the API.
- [ ] Empty `icu_project/` in the layout above, with `TASK.md` drafted.
- [ ] A message to Will with the skeleton, the gap map, and questions 1 to 3.

### Publishable by end of year

- [ ] Week of Dec 7: `make_site_data.py`, `utils/release.py` and its tests, `run_at_site.py`. All runnable without an API key.
- [ ] Week of Dec 7: vendor the hooks; `CLAUDE.md` and `TASK.md` for `icu_project/`; confirm the skill loads through the SDK.
- [ ] Week of Dec 14: write the notebook's agent cells and run the full loop; keep outputs. Record run time and API cost.
- [ ] Week of Dec 14: clean-machine rerun from `uv.lock` by someone other than the author (a buddy test).
- [ ] Week of Dec 14: `clif-phi-auditor` pass over the repo and the notebook outputs.
- [ ] Week of Dec 21: OMOP section reviewed; Limitations written; ruff and the cookbook repo's notebook validator pass.
- [ ] Week of Dec 21: hand to Nathan for Anthropic review. PR to `anthropics/claude-cookbooks` only after Kaveri's yes.
- [ ] Alongside, each needing its owner's yes: fix the template's `clif_demo` README ("synthetic", missing ODbL); align the threshold across the template, skills and clif-cloud-env; update the demo repo README's clone URL.

## 8. Riskiest assumptions

1. **Aggregates may return to the agent at all.** clif-cloud-env says no agent near real-data runs, and the skills repo says to bring back a synthetic reproduction instead. If Will or a site's IRB holds that line, step 4 has to change shape: the bundle would carry only the schema report and error class, with no results.
2. **The SDK loads the skill and the hooks the way the plan assumes.** Loading project settings with `setting_sources=["project"]` is shown in an existing cookbook. Loading the `clif-icu` plugin through the SDK is not, and is untested here.
3. **Fault injection is an acceptable stand-in for a real site.** A reviewer could call the loop staged. The defence is that every fault is one a real CLIF site has produced, and the notebook says so.
4. **The agent run is stable enough to publish.** Agent output varies between runs. Committed outputs and the reference script cover the reader, but if the agent sometimes passes on the site data first time, the loop has nothing to show.
5. **The open MIMIC-IV demo may be sent to the API.** It is ODbL and needs no credentialing, unlike full MIMIC. Vaishvik's concern was about credentialed data; confirm he agrees the demo is clear.
6. **Friday means a skeleton.** If Will expects a running notebook today, the milestones above do not meet it.

## 9. Open questions

| # | Question | Who answers |
|---|---|---|
| 1 | Is Friday's deliverable a skeleton or a finished draft? | Will |
| 2 | Suppression threshold: under 10 or under 11? The repos disagree. | Will |
| 3 | Zero cells: shown as `0` or suppressed? | Will |
| 4 | May gated aggregates and a sanitized error report return to the agent, given clif-cloud-env's "no agent present" rule? | Will, with Aartik |
| 5 | Should the skills repo's "bring back a synthetic reproduction" text change to match the cookbook? | Will and Kaveri, as skill owners |
| 6 | Demo size: is fault injection plus a stated limitation enough, or should the notebook use synthetic_clif 10k? | Aartik |
| 7 | Will the `clifkit` branch merge, and may the cookbook adapt its release check? | Aartik |
| 8 | Who reviews the OMOP section? | Will to name someone |
| 9 | Is the open MIMIC-IV demo clear to send to the API? | Vaishvik |
| 10 | Where is it published (Anthropic's repo, the CLIF org, or both), and under which folder? | Nathan |
| 11 | Author list and order. | Will and Nathan |
| 12 | Which model alias should the notebook use, and will an Anthropic maintainer run it for CI? | Nathan |
| 13 | Worked example: IMV episodes, or the existing sepsis example? | Kaveri |
