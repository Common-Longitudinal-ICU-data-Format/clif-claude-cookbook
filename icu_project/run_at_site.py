"""The one command a person runs where the data lives. No agent is present.

    uv run run_at_site.py --config config/site.json --script code/imv_episodes.py

It runs the analysis script and writes a return bundle, whether the run succeeds or fails. Every
file in the bundle goes through the release gate (utils/release.py):

    results/*.csv        aggregate tables that passed the gate
    schema_report.json   column names, dtypes, empty columns, duplicate count, category names
    error.json           on failure: exception class, stage, and line numbers in project code
    manifest.json        script hash, versions, status, threshold, and a checksum per file

The exception message is never written, because messages quote data values. What the script
prints through Python is swallowed; a script can still write to the terminal at the OS level, so
copy the bundle, not the terminal. These checks catch mistakes, not a hostile script: reading the
script before approving it is the control for that. Read the bundle before you copy it.
"""

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import traceback
from importlib.metadata import version
from pathlib import Path

import pandas as pd
from clifpy.data.loader import _get_demo_data_path
from utils.release import POLICY, release, suppress

PROJECT = Path(__file__).resolve().parent
APPROVED = PROJECT / ".claude" / "approved-scripts"  # written by a person, never by the agent
PACKAGES = ("clifpy", "pandas", "numpy")
SAFE_VALUE = re.compile(r"[A-Za-z][A-Za-z0-9 _/&().,+-]{0,60}")


def load_config(path):
    config = json.loads(Path(path).read_text())
    folder = config["data_directory"]
    demo = folder == "clifpy:demo"  # the open demo that ships inside the clifpy wheel
    config["data_directory"] = _get_demo_data_path() if demo else str(PROJECT / folder)
    return config


def is_approved(script, digest):
    """True when a person has added this exact file to .claude/approved-scripts after reading it."""
    lines = APPROVED.read_text().splitlines() if APPROVED.exists() else []
    return [digest, script] in [line.split() for line in lines]


def schema_report(config, tables):
    """Structure only: what a debugger needs to know about the tables, with no row in it."""
    report = {}
    for table in tables:
        path = Path(config["data_directory"]) / f"clif_{table}.{config['filetype']}"
        if not path.exists():
            report[table] = {"missing": True}
            continue
        df = pd.read_parquet(path)  # shortcut: reads the whole table; use DuckDB at site scale
        # A value is named only when at least min_cell hospitalizations carry it. No counts are
        # released: they could be subtracted from the result tables.
        stays = df["hospitalization_id"] if "hospitalization_id" in df else df.index.to_series()
        categories = {}
        for col in df.columns[df.columns.str.endswith("_category")]:
            n_stays = stays.groupby(df[col]).nunique()
            named = n_stays[n_stays >= POLICY["min_cell"]].index.astype(str)
            named = sorted(v for v in named if SAFE_VALUE.fullmatch(v))
            categories[col] = {"values": named, "other_values": len(named) < len(n_stays)}
        report[table] = {
            "columns": {col: str(dtype) for col, dtype in df.dtypes.items()},
            "all_null_columns": [col for col in df.columns if df[col].isna().all()],
            "duplicate_rows": suppress(df.duplicated().sum()),
            "categories": categories,
        }
    return report


def error_report(exc, script):
    """Where it failed, never what the data said: class, stage and project-code line numbers."""
    frames = []
    for frame in traceback.extract_tb(exc.__traceback__):
        path = Path(frame.filename).resolve()
        if path.is_relative_to(PROJECT) and ".venv" not in path.parts:
            frames.append(
                {
                    "file": path.relative_to(PROJECT).as_posix(),
                    "line": frame.lineno,
                    "function": frame.name,
                }
            )
    stages = [f["function"] for f in frames if f["file"] == script and f["function"] != "run"]
    name = type(exc).__name__
    return {
        "exception": name if re.fullmatch(r"[A-Za-z_]+", name) else "Exception",
        "stage": stages[0] if stages else "run",
        "frames": frames,
    }


def git_commit():
    out = subprocess.run(
        ["git", "rev-parse", "HEAD"],  # noqa: S607 - git from the person's PATH, fixed arguments
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=False,
    )
    return out.stdout.strip() or None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--script", default="code/imv_episodes.py")
    args = parser.parse_args(argv)

    config = load_config(PROJECT / args.config)
    script = (PROJECT / args.script).resolve()
    if not script.is_relative_to(PROJECT):
        print(
            f"not run: the script must be inside {PROJECT.name}/, so its hash and lines are known"
        )
        return 2
    name = script.relative_to(PROJECT).as_posix()  # one spelling, whatever was typed
    digest = hashlib.sha256(script.read_bytes()).hexdigest()
    if config["approved_scripts_only"] and not is_approved(name, digest):
        print(
            f"not run: {name} is not approved. Read it, then add this line to "
            f".claude/approved-scripts:\n{digest}  {name}"
        )
        return 2

    bundle = PROJECT / config["bundle_directory"]
    shutil.rmtree(bundle, ignore_errors=True)  # each run replaces the last bundle
    files, tables, status = [], (), "ok"
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            spec = importlib.util.spec_from_file_location("analysis", script)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            tables = tuple(module.TABLES)
            results = module.run(config)
        files = [release(bundle, f"results/{name}.csv", t) for name, t in results.items()]
        if any(f["status"] == "rejected" for f in files):
            status = "rejected by the gate"
    except (Exception, SystemExit) as exc:  # a script must not exit past the bundle
        status = "failed"
        shutil.rmtree(bundle, ignore_errors=True)  # no result written before the failure stays
        files = [release(bundle, "error.json", error_report(exc, name))]
    try:
        schema = schema_report(config, tables)
    except Exception:  # structure only, and never at the cost of the bundle
        schema = {"schema_report": "could not be built"}
    files.append(release(bundle, "schema_report.json", schema))
    manifest = {
        "status": status,
        "config": config["label"],
        "script": name,
        "script_sha256": digest,
        "git_commit": git_commit(),
        "packages": {p: version(p) for p in PACKAGES},
        "min_cell": POLICY["min_cell"],
        "suppress_zeros": POLICY["suppress_zeros"],
        "cells_suppressed": sum(f.get("cells_suppressed", 0) for f in files),
        "files": files,
    }
    record = release(bundle, "manifest.json", manifest)
    if record["status"] != "released":
        shutil.rmtree(bundle, ignore_errors=True)
        print(f"not returned: the gate rejected the manifest ({record['reason']}); bundle removed")
        return 3
    print(f"{status}: {len(files) + 1} files written to {config['bundle_directory']}/")
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
