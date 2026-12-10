"""The notebook against the house format of anthropics/claude-cookbooks, and the agent's docs
against what run_at_site.py actually requires. Static checks; no kernel, no API key."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = json.loads((ROOT / "sensitive_data_analysis.ipynb").read_text())
CELLS = NB["cells"]
CODE = [c for c in CELLS if c["cell_type"] == "code"]


def text(cell):
    return "".join(cell["source"])


def test_objectives_prerequisites_and_setup_are_where_the_house_format_puts_them():
    assert "By the end of this cookbook, you'll be able to:" in text(CELLS[0])
    assert "## Prerequisites" in text(CELLS[1]) and "## Setup" in text(CELLS[1])


def test_explanatory_text_before_every_code_cell():
    for i, cell in enumerate(CELLS):
        if cell["cell_type"] == "code":
            assert CELLS[i - 1]["cell_type"] == "markdown", f"code cell {i} has no text before it"


def test_setup_conventions():
    first = text(CODE[0])
    assert first.startswith("%%capture") and "%pip install" in first
    setup = text(CODE[1])
    assert "load_dotenv()" in setup
    model = re.search(r'^MODEL = "([^"]+)"', setup, re.M)
    assert model and not re.search(r"\d{8}", model.group(1)), "MODEL must be a non-dated alias"


def test_pip_pins_match_pyproject():
    pins = dict(re.findall(r"([a-z0-9-]+)==([0-9.]+)", text(CODE[0])))
    pyproject = (ROOT / "pyproject.toml").read_text()
    for package, version in pins.items():
        assert f'"{package}=={version}"' in pyproject, package


def test_outputs_kept_with_no_errors_local_paths_or_timing():
    for cell in CODE:
        for out in cell.get("outputs", []):
            assert out["output_type"] != "error"
            body = json.dumps(out)
            assert not re.search(r"/(home|Users)/", body), "home folder path in an output"
        assert "execution" not in cell.get("metadata", {}), "timing metadata kept"
    printing = [c for c in CODE[2:] if "print(" in text(c) or "display(" in text(c)]
    shown = [c for c in printing if "run_agent" not in text(c)]  # agent cells: a keyed run
    assert all(c.get("outputs") for c in shown)


def test_agent_runs_through_the_sdk_with_project_settings():
    source = "\n".join(text(c) for c in CODE)
    assert 'setting_sources=["project"]' in source
    assert "claude -p" not in source and 'Skill"' not in source  # Skill tool is deprecated
    assert "sandbox=" in source and 'permission_mode="dontAsk"' in source


def test_site_runner_requires_only_what_task_states():
    runner = (ROOT / "icu_project" / "run_at_site.py").read_text()
    required = set(re.findall(r"module\.([A-Za-z_]+)", runner))
    task = (ROOT / "icu_project" / "TASK.md").read_text()
    assert required and all(attr in task for attr in required), required
