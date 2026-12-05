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

```mermaid
flowchart LR
    subgraph A["Zone 1: agent side"]
        agent["Claude agent<br/>skill + hooks"] --> code["analysis code"]
        demo[("open demo data")] --> agent
    end
    subgraph B["Zone 2: behind the firewall"]
        human["a person runs<br/>run_at_site.py"] --> gate{"release gate"}
        site[("site data")] --> human
    end
    subgraph C["Zone 3: the way back"]
        bundle["return bundle<br/>aggregates, schema report,<br/>sanitized error"]
    end
    code -- "code only" --> human
    gate -- "passes the rules" --> bundle
    bundle -- "a person reads it,<br/>then copies it" --> agent
```

Code crosses to the data. Data never crosses to the model.

The worked example counts invasive mechanical ventilation episodes and in-hospital mortality by
ventilation duration, on the [CLIF](https://clif-icu.com) format with
[clifpy](https://pypi.org/project/clifpy/). A short section carries the pattern to OMOP.

## Run it

```bash
uv sync
uv run pytest
uv run jupyter lab sensitive_data_analysis.ipynb
```

Everything except the agent cells runs without an API key. The agent cells need
`ANTHROPIC_API_KEY` in a `.env` file.

## What is in here

| Path | What it is |
|---|---|
| `sensitive_data_analysis.ipynb` | The cookbook. |
| `icu_project/` | The agent's working directory: project rules, task, configs, hooks, code. |
| `icu_project/utils/release.py` | The release gate. Every file in the return bundle passes through it. |
| `icu_project/run_at_site.py` | The one command a person runs on the site data. |
| `icu_project/make_site_data.py` | Builds the stand-in "site": the demo data with five seeded faults. |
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
  `.claude/hooks/no-row-dumps.py` at commit `9732ded`, with the changes listed in the file header.
- Project layout: [`CLIF-Project-Template`](https://github.com/Common-Longitudinal-ICU-data-Format/CLIF-Project-Template).
- Domain skill: [`clif-icu`](https://github.com/Common-Longitudinal-ICU-data-Format/skills).

## License

Code: MIT. Demo data: ODbL, see above.
