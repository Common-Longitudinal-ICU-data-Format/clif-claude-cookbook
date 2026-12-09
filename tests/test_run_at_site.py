"""Both run paths of run_at_site.py, the two reference scripts, and what the bundle may hold."""

import hashlib
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pandas as pd
import pytest
import run_at_site
from clifpy.data.loader import _get_demo_data_path
from make_site_data import FAULTS, build
from utils.release import verify_bundle

PROJECT = Path(run_at_site.__file__).parent
REFERENCE = PROJECT.parent / "reference"
DRAFT, FIXED = "output/test_tmp/imv_episodes_v1.py", "output/test_tmp/imv_episodes.py"
DEMO_SUMMARY = {
    "hospitalizations": "310",
    "hospitalizations_with_imv": "59",
    "imv_episodes": "65",
    "died_in_hospital": "13",
}


@pytest.fixture
def run(scratch, site_dir, monkeypatch, capsys):
    """Run one script on 'demo', 'site' or a data folder. Return (exit code, bundle, stdout)."""
    for script in (DRAFT, FIXED):
        shutil.copy(REFERENCE / Path(script).name, PROJECT / script)
    approved = scratch / "approved-scripts"
    approved.write_text(
        "".join(
            f"{hashlib.sha256((PROJECT / s).read_bytes()).hexdigest()}  {s}\n"
            for s in (DRAFT, FIXED)
        )
    )
    monkeypatch.setattr(run_at_site, "APPROVED", approved)

    def _run(script, data="site"):
        folder = {"demo": "clifpy:demo", "site": site_dir}.get(data, data)
        config = {
            "label": "test",
            "filetype": "parquet",
            "approved_scripts_only": data != "demo",
            "timezone": "UTC" if data == "demo" else "America/Chicago",
            "data_directory": folder if data == "demo" else str(folder.relative_to(PROJECT)),
            "bundle_directory": f"output/test_tmp/bundle_{Path(script).stem}_{Path(folder).name}",
        }
        (scratch / "config.json").write_text(json.dumps(config))
        code = run_at_site.main(["--config", "output/test_tmp/config.json", "--script", script])
        return code, PROJECT / config["bundle_directory"], capsys.readouterr().out

    return _run


def results(bundle):
    return {p.name: p.read_text() for p in sorted((bundle / "results").glob("*.csv"))}


@pytest.mark.parametrize("script", [DRAFT, FIXED])
def test_both_scripts_pass_on_the_demo(run, script):
    code, bundle, out = run(script, "demo")
    assert code == 0 and out.startswith("ok: 4 files") and out.count("\n") == 1
    summary = pd.read_csv(bundle / "results/imv_summary.csv", dtype=str)
    assert dict(zip(summary["metric"], summary["n"], strict=True)) == DEMO_SUMMARY
    bands = pd.read_csv(bundle / "results/imv_by_duration.csv", dtype=str, keep_default_na=False)
    assert bands["n_hospitalizations"].tolist() == ["24", "15", "20"]
    assert bands["n_died"].tolist() == ["<11"] * 3 and bands["pct_died"].tolist() == [""] * 3
    assert set(verify_bundle(bundle).values()) == {"ok"}


def test_draft_fails_on_the_site_and_still_returns_a_bundle(run):
    code, bundle, out = run(DRAFT)
    assert code == 1 and out.startswith("failed: 3 files")
    assert sorted(p.name for p in bundle.rglob("*") if p.is_file()) == [
        "error.json",
        "manifest.json",
        "schema_report.json",
    ]
    error = json.loads((bundle / "error.json").read_text())
    assert (error["exception"], error["stage"]) == ("TypeError", "build_episodes")
    assert {f["file"] for f in error["frames"]} == {"run_at_site.py", DRAFT}
    assert set(error["frames"][0]) == {"file", "line", "function"}
    assert json.loads((bundle / "manifest.json").read_text())["status"] == "failed"
    assert set(verify_bundle(bundle).values()) == {"ok"}


def test_fixed_script_recovers_the_demo_results_from_the_site(run):
    code, bundle, _ = run(FIXED)
    assert code == 0 and set(verify_bundle(bundle).values()) == {"ok"}
    assert results(bundle) == results(run(FIXED, "demo")[1])


# What each fault does to the first draft, alone. clifpy's waterfall already absorbs two of them.
EFFECT = {
    "mixed_case": "wrong counts",
    "rows_outside_admission": "wrong counts",
    "naive_local_time": "raises",
    "duplicate_rows": "wrong counts",
    "null_optional_column": "none",
}


@pytest.mark.parametrize("fault", FAULTS)
def test_each_fault_alone(run, scratch, fault):
    site = build(scratch / fault, faults=(fault,))
    demo = results(run(DRAFT, "demo")[1])
    code, bundle, _ = run(DRAFT, site)
    seen = (
        "raises"
        if (bundle / "error.json").exists()
        else ("none" if results(bundle) == demo else "wrong counts")
    )
    assert seen == EFFECT[fault]
    assert results(run(FIXED, site)[1]) == demo


def test_unapproved_script_does_not_run(run, scratch, monkeypatch):
    run(DRAFT, "demo")  # sets up the patched approval list
    monkeypatch.setattr(run_at_site, "APPROVED", scratch / "nobody-approved")
    (scratch / "config.json").write_text(
        json.dumps(
            {
                "label": "t",
                "filetype": "parquet",
                "approved_scripts_only": True,
                "timezone": "UTC",
                "data_directory": "output/test_tmp/site",
                "bundle_directory": "output/test_tmp/never",
            }
        )
    )
    assert run_at_site.main(["--config", "output/test_tmp/config.json", "--script", FIXED]) == 2
    assert not (PROJECT / "output/test_tmp/never").exists()


def test_bundle_holds_no_ids_timestamps_messages_or_raw_names(run, site_dir):
    hosp = pd.read_parquet(site_dir / "clif_hospitalization.parquet")
    resp = pd.read_parquet(site_dir / "clif_respiratory_support.parquet")
    ids = (
        set(hosp["patient_id"]) | set(hosp["hospitalization_id"]) | set(resp["hospitalization_id"])
    )
    names, categories = set(), set()
    for df in (hosp, resp):
        for col in df.columns:
            values = {str(v).casefold() for v in df[col].dropna().unique()}
            if col.endswith("_name"):
                names |= values
            elif col.endswith("_category"):
                categories |= values
    config = {"data_directory": str(site_dir), "filetype": "parquet", "timezone": "America/Chicago"}
    with pytest.raises(TypeError) as err:
        spec = importlib.util.spec_from_file_location("draft", PROJECT / DRAFT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.run(config)
    message = str(err.value)

    for script in (DRAFT, FIXED):
        bundle = run(script)[1]
        text = "\n".join(p.read_text() for p in bundle.rglob("*") if p.is_file())
        assert len(message) > 10 and message not in text
        assert not [i for i in ids if i in text]
        schema = json.loads((bundle / "schema_report.json").read_text())
        released = {
            v.casefold()
            for t in schema.values()
            for c in t["categories"].values()
            for v in c["values"]
        }
        for csv in (bundle / "results").glob("*.csv"):
            released |= set(pd.read_csv(csv, dtype=str).stack().str.casefold())
        assert not released & (names - categories)
        assert not re.search(r"\d{4}-\d{2}-\d{2}|\d{2}:\d{2}:\d{2}", text)
        assert str(_get_demo_data_path()) not in text and str(PROJECT) not in text


TINY = """
import pandas as pd
from utils.release import Table

TABLES = {tables}


def run(config):
    good = Table(pd.DataFrame({{"g": ["a", "b"], "n": [3, 40]}}), counts=["n"], partition=False)
    return {{"counts": good, "broken": {second}}}
"""


def tiny(scratch, tables='("hospitalization",)', second="good"):
    (scratch / "tiny.py").write_text(TINY.format(tables=tables, second=second))
    return "output/test_tmp/tiny.py"


def test_a_broken_tables_value_still_returns_a_bundle_with_a_manifest(run, scratch):
    code, bundle, _ = run(tiny(scratch, tables="5"), "demo")
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert code == 1 and manifest["status"] == "failed"
    assert verify_bundle(bundle)["manifest.json"] == "ok"


def test_a_manifest_the_gate_rejects_is_a_loud_failure(run, scratch, monkeypatch):
    original = run_at_site.load_config

    def dated_label(path):
        config = original(path)
        config["label"] = "site 2999-01-01"
        return config

    monkeypatch.setattr(run_at_site, "load_config", dated_label)
    code, bundle, out = run(tiny(scratch), "demo")
    assert code == 3 and "manifest" in out
    assert not bundle.exists()


def test_a_script_outside_the_project_is_refused_cleanly(capsys):
    outside = REFERENCE / "imv_episodes.py"
    assert run_at_site.main(["--config", "config/demo.json", "--script", str(outside)]) == 2
    assert "inside" in capsys.readouterr().out


def test_a_failure_after_one_table_is_written_leaves_no_unlisted_file(run, scratch):
    code, bundle, _ = run(tiny(scratch, second='Table("not a frame", counts=["n"])'), "demo")
    assert code == 1 and not (bundle / "results").exists()
    assert set(verify_bundle(bundle).values()) == {"ok"}
