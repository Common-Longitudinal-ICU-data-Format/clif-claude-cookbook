"""The one command a person runs where the data lives. No agent is present.

    uv run run_at_site.py --config config/site.json --script code/hypoxemia_cohort.py

It runs the analysis script and writes a return bundle, whether the run succeeds or fails:

    results/*.csv        aggregate tables that passed the release gate (utils/release.py)
    schema_report.json   column names, dtypes, empty columns, duplicate count, category names
    error.json           on failure: exception class, stage, and line numbers in project code
    manifest.json        status, script hash, package versions, threshold, what was released

Before the bundle may leave, an outbound check reads the files as written, independently of the
gate, and compares them with the site's own identifier values. If any line fails, the bundle is
deleted.

The exception message is never written, because messages quote data values. What the script
prints is swallowed. Nothing here names a data model: the file pattern, the stay key and the
category suffix come from the config's `cdm` block.

Read the script before you run it, and read the bundle before you copy it back.
"""

import argparse
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import time
import traceback
from importlib import resources
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq
from utils.release import DATE, IDENTIFYING, Rejected, release_table, suppress

PROJECT = Path(__file__).resolve().parent
SAFE_VALUE = re.compile(r"[A-Za-z][A-Za-z0-9 _/&().,+-]{0,60}|\d{1,10}")


def load_config(path):
    config = json.loads(Path(path).read_text())
    folder = config["data_directory"]
    if folder.startswith("package:"):  # open demo data that ships inside an installed package
        package, _, inside = folder.removeprefix("package:").partition("/")
        config["data_directory"] = str(resources.files(package) / inside)
    else:
        config["data_directory"] = str(PROJECT / folder)
    return config


def schema_report(config, tables):
    """Structure only: what a debugger needs to know about the tables, with no row in it."""
    cdm, report = config["cdm"], {}
    for table in tables:
        path = Path(config["data_directory"]) / cdm["file"].format(table=table)
        if not path.exists():
            report[table] = {"missing": True}
            continue
        # A site's table can be larger than memory, so it is read a column or a batch at a time.
        dtypes = pq.read_schema(path).empty_table().to_pandas().dtypes
        # A value is named only when at least min_cell stays carry it. No counts are released:
        # they could be subtracted from the result tables.
        # Without the stay key, stays cannot be counted, so no category value is named at all.
        keyed, categories = cdm["stay_key"] in dtypes.index, {}
        for col in dtypes.index[dtypes.index.str.endswith(cdm["category_suffix"])] if keyed else []:
            pairs = pq.read_table(path, columns=[cdm["stay_key"], col]).drop_null()
            n_stays = pairs.group_by(col).aggregate([(cdm["stay_key"], "count_distinct")])
            n_stays = n_stays.to_pandas().set_index(col).iloc[:, 0]
            named = n_stays[n_stays >= config["min_cell"]].index.astype(str)
            named = sorted(v for v in named if SAFE_VALUE.fullmatch(v))
            categories[col] = {"values": named, "other_values": len(named) < len(n_stays)}
        report[table] = {
            "columns": {col: str(dtype) for col, dtype in dtypes.items()},
            "all_null_columns": [col for col in dtypes.index if _all_null(path, col)],
            "duplicate_rows": suppress(_duplicate_rows(path), config["min_cell"]),
            "categories": categories,
        }
    return report


def _all_null(path, col):
    values = pq.read_table(path, columns=[col]).column(col)
    return pc.sum(pc.is_null(values, nan_is_null=True)).as_py() in (len(values), None)


def _duplicate_rows(path):
    """Rows that repeat an earlier row exactly, counted on a 64-bit hash of each row."""
    batches = pq.ParquetFile(path).iter_batches(batch_size=500_000)
    hashes = [pd.util.hash_pandas_object(b.to_pandas(), index=False).to_numpy() for b in batches]
    hashes = np.concatenate(hashes) if hashes else np.array([], dtype="uint64")
    return len(hashes) - len(np.unique(hashes))


def error_report(exc, script):
    """Where it failed, never what the data said: class, stage and project-code line numbers."""
    frames = []
    for frame in traceback.extract_tb(exc.__traceback__):
        path = Path(frame.filename).resolve()
        if path.is_relative_to(PROJECT) and ".venv" not in path.parts:
            file = path.relative_to(PROJECT).as_posix()
            frames.append({"file": file, "line": frame.lineno, "function": frame.name})
    stages = [f["function"] for f in frames if f["file"] == script and f["function"] != "run"]
    name = type(exc).__name__
    return {
        "exception": name if re.fullmatch(r"[A-Za-z_]+", name) else "Exception",
        "stage": stages[0] if stages else "run",
        "frames": frames,
    }


def write_json(bundle, name, content):
    (bundle / name).write_text(json.dumps(content, indent=2) + "\n")
    return {"file": name, "status": "released"}


def _plain(value):
    """Letters and digits only, lower case."""
    return re.sub(r"[\W_]", "", value).casefold()


def _is_number(cell):
    try:
        float(cell)
    except ValueError:
        return False
    return True


def _strings(node):
    """The keys and the string values of parsed JSON, not its numbers."""
    if isinstance(node, dict):
        return [s for key, value in node.items() for s in (key, *_strings(value))]
    if isinstance(node, list):
        return [s for value in node for s in _strings(value)]
    return [node] if isinstance(node, str) else []


def outbound_check(bundle, config, tables):
    """A second look at the bundle as written. Return {check: passed}; every check must pass."""
    cdm, small = config["cdm"], {str(n) for n in range(1, config["min_cell"])}
    manifest = json.loads((bundle / "manifest.json").read_text())
    listed = {f["file"]: f for f in manifest["files"] if f["status"] == "released"}
    present = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file()}
    text = "\n".join((bundle / name).read_text() for name in sorted(present))
    csvs = {
        n: pd.read_csv(bundle / n, dtype=str, keep_default_na=False)
        for n in listed
        if n[-4:] == ".csv"
    }
    # Every identifier value of 5 characters or more, in every table of the data folder. Not only
    # the tables the script declares: a script that declares none would otherwise be trusted.
    # They are looked for in the bundle's words, not its numbers: at a large site a count is
    # bound to equal some numeric identifier, and the gate lets no bare number into a label.
    words = [
        s
        for n in present
        if n[-5:] == ".json"
        for s in _strings(json.loads((bundle / n).read_text()))
    ]
    for df in csvs.values():
        # a number in a result table is a count or a statistic
        words += [*df.columns, *(c for c in df.to_numpy().ravel() if not _is_number(c))]
    words = "\n".join(words)
    # A column is left out if it is a category (as OMOP's concept ids are) or if the site's config
    # lists it in `shared_id_columns`: an id many patients share, such as the hospital's.
    shared = set(cdm.get("shared_id_columns", []))
    source = {}  # identifier value, lower case -> the table and column it is from
    for path in sorted(Path(config["data_directory"]).glob(cdm["file"].format(table="*"))):
        for col in pq.read_schema(path).names:
            is_id = col.endswith(cdm["id_suffix"]) and not col.endswith(cdm["category_suffix"])
            if is_id and col not in shared:
                values = pc.unique(pq.read_table(path, columns=[col]).column(col).drop_null())
                found = (v.casefold() for v in map(str, values.to_pylist()) if len(_plain(v)) >= 5)
                source.update(dict.fromkeys(found, f"`{col}` in {path.name}"))
    # An identifier with a letter in it is also matched with its punctuation ignored.
    lettered = {_plain(v): where for v, where in source.items() if not v.isdigit()}
    exact = {t.casefold() for t in re.findall(r"[\w-]+", words)}
    loose = {_plain(t) for t in re.findall(r"[\w.-]+", words)}
    hits = {source[v] for v in exact & source.keys()} | {
        lettered[v] for v in loose & lettered.keys()
    }
    # A numeric identifier written with separators, such as 1234-5678 or 12,345,678.
    split = {re.sub(r"\D", "", m) for m in re.findall(r"\d+(?:[,.-]\d+)+", words)}
    hits |= {source[v] for v in split & source.keys()}
    no_ids = "no identifier value from the site's tables anywhere in the bundle"
    if hits:  # say where the value is from, never the value
        no_ids += f": found a value of {', '.join(sorted(hits)[:3])}"
    return {
        "only the files the manifest lists, CSV and JSON": present == {*listed, "manifest.json"}
        and all(name.endswith((".csv", ".json")) for name in present),
        f"no count from 1 to {config['min_cell'] - 1} in a result table": not any(
            df[listed[n]["counts"]].isin(small).any().any() for n, df in csvs.items()
        ),
        "no column named like an identifier, a date or a free-text field": not any(
            IDENTIFYING.search(col) for df in csvs.values() for col in df.columns
        ),
        "no date or time anywhere in the bundle": not DATE.search(text),
        no_ids: not hits,
    }


def build_bundle(bundle, script, name, config):
    """Run the script and write the bundle into `bundle`. Return (status, files, checks)."""
    (bundle / "results").mkdir(parents=True)
    files, tables, status, hidden = [], (), "ok", 0
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            spec = importlib.util.spec_from_file_location("analysis", script)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            tables = tuple(module.TABLES)
            results = dict(module.run(copy.deepcopy(config)))  # the script cannot change the rules
    except (Exception, SystemExit) as exc:  # a script must not exit past the bundle
        status, results = "failed", {}
        files.append(write_json(bundle, "error.json", error_report(exc, name)))
    for key, table in results.items():
        valid = isinstance(key, str) and re.fullmatch(r"[a-z][a-z_]*", key)  # a name can carry data
        file = f"results/{key}.csv" if valid else "(invalid name)"
        try:
            if not valid:
                raise Rejected("file name")
            out, n_hidden = release_table(table, config["min_cell"])
            out.to_csv(bundle / file, index=False, lineterminator="\n")
            record = {"file": file, "status": "released", "counts": list(table.counts)}
            files.append({**record, "cells_suppressed": n_hidden})
            hidden += n_hidden
        except Exception as exc:  # fail closed: anything the gate cannot check stays home
            reason = str(exc) if isinstance(exc, Rejected) else "could not be checked"
            files.append({"file": file, "status": "rejected", "reason": reason})
            status = "rejected by the gate"
    try:
        schema = schema_report(config, tables)
    except Exception:  # structure only, and never at the cost of the bundle
        schema = {"schema_report": "could not be built"}
    files.append(write_json(bundle, "schema_report.json", schema))
    manifest = {
        "status": status,
        "config": config["label"],
        "script": name,
        "script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "packages": {p: version(p) for p in config["packages"]},
        "min_cell": config["min_cell"],
        "cells_suppressed": hidden,
        "files": files,
    }
    write_json(bundle, "manifest.json", manifest)
    try:
        checks = outbound_check(bundle, config, tables)
    except Exception:  # fail closed: a bundle that cannot be checked does not leave
        checks = {"the outbound check ran": False}
    return status, len(files) + 1, checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--script", required=True)
    args = parser.parse_args(argv)
    os.environ["TZ"] = "UTC"  # libraries that round local times must not depend on the machine
    if hasattr(time, "tzset"):
        time.tzset()

    config = load_config(PROJECT / args.config)
    final = PROJECT / config["bundle_directory"]
    staging = final.with_name(final.name + ".staging")  # built here, moved only once checked
    for folder in (final, staging):  # every run replaces the last bundle, even a run that fails
        shutil.rmtree(folder, ignore_errors=True)
    script = (PROJECT / args.script).resolve()
    if not script.is_relative_to(PROJECT) or not script.is_file():
        print(f"not run: the script must be a file inside {PROJECT.name}/")
        return 2
    name = script.relative_to(PROJECT).as_posix()

    try:
        status, n_files, checks = build_bundle(staging, script, name, config)
        if all(checks.values()):
            staging.rename(final)
    finally:  # whatever happened, nothing unchecked is left behind
        shutil.rmtree(staging, ignore_errors=True)
    print(f"{status}: {n_files} files written to {config['bundle_directory']}/")
    for check, passed in checks.items():
        print(f"  {'pass' if passed else 'FAIL'}  {check}")
    if not all(checks.values()):
        print("not returned: the outbound check failed, so the bundle was deleted")
        return 3
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
