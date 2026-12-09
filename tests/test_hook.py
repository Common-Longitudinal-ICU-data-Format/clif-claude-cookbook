"""The guard hook, driven the way Claude Code drives it: a JSON event on stdin, exit 2 to block."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1] / "icu_project"
HOOK = PROJECT / ".claude" / "hooks" / "no_row_dumps.py"


def run_hook(tool, tool_input, **env):
    """Return (blocked, reason) for one tool call."""
    event = {"tool_name": tool, "tool_input": tool_input, "cwd": str(PROJECT)}
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "CLIF_"))}
    p = subprocess.run(  # noqa: S603 - the hook under test
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=False,
        env={**clean, "CLAUDE_PROJECT_DIR": str(PROJECT), **env},
    )
    assert p.returncode in (0, 2), p.stderr
    return p.returncode == 2, p.stderr.strip()


BLOCKED = [
    ("Read", {"file_path": "site_data/clif_hospitalization.parquet"}),
    ("Read", {"file_path": str(PROJECT / "config" / "site.json")}),
    ("Read", {"file_path": "code/../SITE_DATA/clif_hospitalization.parquet"}),
    ("Glob", {"pattern": "site_data/*.parquet"}),
    ("Edit", {"file_path": ".claude/approved-scripts"}),
    ("Bash", {"command": "uv run run_at_site.py --config config/site.json"}),
    ("Bash", {"command": "python -c \"import pandas as pd; print(pd.read_parquet('x').head())\""}),
    ("Bash", {"command": "python -c 'print(df.iloc[0])'"}),
]

ALLOWED = [
    ("Read", {"file_path": "config/demo.json"}),
    ("Read", {"file_path": "return/manifest.json"}),
    ("Bash", {"command": "uv run run_at_site.py --config config/demo.json"}),
    (
        "Bash",
        {"command": "python -c 'print(df.shape, df.dtypes, df.device_category.value_counts())'"},
    ),
]


@pytest.mark.parametrize("tool,tool_input", BLOCKED)
def test_blocks(tool, tool_input):
    blocked, reason = run_hook(tool, tool_input)
    assert blocked and "no_row_dumps.py" in reason


@pytest.mark.parametrize("tool,tool_input", ALLOWED)
def test_allows(tool, tool_input):
    assert run_hook(tool, tool_input) == (False, "")


def test_fails_closed_on_bad_input():
    p = subprocess.run(  # noqa: S603 - the hook under test
        [sys.executable, "-I", str(HOOK)],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert p.returncode == 2
