"""The notebook against the house format of anthropics/claude-cookbooks, and the agent's docs
against what run_at_site.py actually requires. Static checks; no kernel, no API key."""

import ast
import hashlib
import json
import re
from pathlib import Path

import pandas as pd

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
    printing = [c for c in CODE[2:] if re.search(r"^(print|await agent)\(", text(c), re.M)]
    assert printing and all(
        c.get("outputs") for c in printing
    )  # a cell that prints kept its output


def test_outputs_carry_nothing_from_stderr():
    streams = [out for cell in CODE for out in cell.get("outputs", []) if "name" in out]
    assert all(out["name"] == "stdout" for out in streams), "a tool's own notices were saved"


def test_the_fix_rule_needs_a_fresh_count_for_every_doubt():
    """Run the notebook's own judge() on made-up counts."""
    seen = {"demo": {}, "return": {}, "doubts": {}, "code": {}, "wrong": []}
    ns = dict(table=lambda bundle, name: pd.DataFrame(), run_demo=lambda: None, DEMO="demo")
    ns["mislabelled"] = lambda: seen["wrong"]
    ns |= dict(AGENT=ROOT, sealed={}, hashlib=hashlib, code=0, doubts=lambda: seen["doubts"])
    ns["check_code"] = lambda: {d: seen["code"].get(d, "v1") for d in seen["doubts"]}
    exec(next(text(c) for c in CODE if "def judge(" in text(c)), ns)  # noqa: S102, our own cell
    ns["counts"] = lambda bundle, name: seen[bundle] if name == "checks" else ns["ACCEPTANCE"]
    judge, ledger = ns["judge"], ns["LEDGER"]

    def verdict(doubt, demo="0", site="0", declared=True):
        seen["doubts"] = {d: "" for d in [*ledger, doubt]}
        seen["demo"] = {d: "0" for d in seen["doubts"]} | {doubt: demo}
        seen["return"] = {d: "0" for d in seen["doubts"]} | {doubt: site}
        if site is None or not declared:
            del seen["return"][doubt]  # no count came back for it
        if not declared:
            del seen["doubts"][doubt]  # the script does not declare it
        _, done = judge(0)
        return ledger[doubt]["verdict"], done

    assert verdict("a") == ("cleared", True)
    assert ledger["resp_rows_outside_stay"] == {
        "filed by": "checklist",
        "verdict": "cleared",
        "check": "v1",
    }
    assert verdict("resp_rows_outside_stay", declared=False) == ("not tested", False)  # required
    assert verdict("resp_rows_outside_stay") == ("cleared", True)
    assert verdict("a", site=None) == ("not tested", False)  # its check did not come back
    assert verdict("a") == ("cleared", True)
    ledger["b"] = {"filed by": "site analyst", "verdict": "not tested"}  # filed before the agent
    assert verdict("b", declared=False) == ("not tested", False)  # the agent left it out
    assert verdict("b")[0].startswith("bad check") and not verdict("b")[1]  # the analyst saw it
    assert verdict("b", site="40") == ("confirmed", False)
    assert verdict("b") == ("fixed", True)
    seen["wrong"] = ["a"]  # the count under "a" came from another check, so it proves nothing
    assert verdict("a", site="40") == ("not tested: its row is not from its check", False)
    seen["wrong"] = []
    assert verdict("a") == ("cleared", True)  # and it was never held to be confirmed
    seen["code"]["a"] = "rewritten to pass"  # a filed check is sealed
    assert verdict("a") == ("cleared", False)
    del seen["code"]["a"]
    assert verdict("a") == ("cleared", True)
    assert verdict("c", demo="5")[0].startswith("bad check")
    seen["code"]["c"] = "corrected"  # code called it a bad check, so it may change, once
    assert verdict("c") == ("cleared", True)
    seen["code"]["c"] = "rewritten again"
    assert not verdict("c")[1]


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


def test_a_check_rebound_after_it_is_defined_is_not_a_sealed_check(tmp_path):
    """The seal reads each check's text, so a name bound a second time must not count."""
    cell = next(text(c) for c in CODE if "def check_code(" in text(c))
    function = next(n for n in ast.parse(cell).body if getattr(n, "name", "") == "check_code")
    ns = dict(ast=ast, AGENT=tmp_path, SCRIPT="script.py")
    exec(ast.unparse(function), ns)  # noqa: S102, our own cell
    honest = "def check_a(resp):\n    return resp.n\n\ndef check_b(resp):\n    return 0\n"
    for rebinding in (
        "check_a = lambda resp: 0",
        "def check_a(resp):\n    return 0",
        "import os as check_a",
    ):
        (tmp_path / "script.py").write_text(honest + rebinding + "\n")
        assert set(ns["check_code"]()) == {"b"}
    (tmp_path / "script.py").write_text(honest)
    assert set(ns["check_code"]()) == {"a", "b"}
