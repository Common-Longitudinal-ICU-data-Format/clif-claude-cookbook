"""The release gate, the site runner, and the claim that neither names a data model."""

import ast
import json
import shutil
import time
from pathlib import Path

import pandas as pd
import pytest
import run_at_site
from utils.release import Rejected, Table, release_table

PROJECT = Path(run_at_site.__file__).parent
REFERENCE = PROJECT.parent / "reference"
CANARY = "CANARY-7731-DOE"


def gate(df, counts=("n",), derived=None):
    return release_table(Table(pd.DataFrame(df), list(counts), derived or {}), min_cell=11)


def test_small_counts_are_hidden_and_what_derives_from_them_is_blanked():
    out, hidden = gate(
        {"unit": ["a", "b"], "n": [5, 20], "pct": [20.0, 80.0]}, derived={"pct": ["n"]}
    )
    assert out["n"].tolist() == ["<11", "20"]
    assert out["pct"].tolist() == ["", "80.0"]
    assert hidden == 1


@pytest.mark.parametrize(
    ("df", "kwargs", "reason"),
    [
        ({"hospitalization_id": ["a"], "n": [20]}, {}, "identifier"),
        ({"person_id": ["a"], "n": [20]}, {}, "identifier"),
        ({"seen": pd.to_datetime(["2110-01-01"]), "n": [20]}, {}, "identifier"),
        ({"label": ["2110-01-01"], "n": [20]}, {}, "identifier"),
        ({"label": ["10023456"], "n": [20]}, {}, "identifier"),
        ({"unit": ["a"], "n": [20], "max_age": [91.0]}, {"derived": {"max_age": ["n"]}}, "minimum"),
        ({"unit": ["a"], "mean_age": [61.2]}, {"counts": ()}, "not declared"),
        ({"unit": ["a"], "n": [20], "mean_age": [61.2]}, {}, "not declared"),
        ({"unit": ["a"], "n": [20], "died": [3]}, {"derived": {"died": ["n"]}}, "not declared"),
        ({"unit": ["a"], "n": [2.5]}, {}, "not declared"),
        ({"unit": ["a"] * 201, "n": [20] * 201}, {}, "200 rows"),
        ({"unit": ["a"], "n": [20], "died": ["3 (15%)"]}, {}, "not declared"),
        ({"unit": ["3"], "n": [20]}, {}, "not declared"),
        ({"row": ["youngest age"], "n": [20], "v": [18.5]}, {"derived": {"v": ["n"]}}, "minimum"),
    ],
)
def test_gate_refuses(df, kwargs, reason):
    with pytest.raises(Rejected, match=reason):
        gate(df, **kwargs)


@pytest.fixture
def run(scratch, site_dir):
    """Run a script through run_at_site on the demo or the stand-in site; return (code, bundle)."""

    def _run(source, label, data=None):
        script = PROJECT / "code" / "under_test.py"
        if isinstance(source, Path):
            shutil.copy(source, script)
        else:
            script.write_text(source)
        config = json.loads((PROJECT / "config" / f"{label}.json").read_text())
        config["bundle_directory"] = str((scratch / f"bundle_{label}").relative_to(PROJECT))
        if label == "site":
            config["data_directory"] = str((data or site_dir).relative_to(PROJECT))
        path = scratch / f"{label}.json"
        path.write_text(json.dumps(config))
        code = run_at_site.main(
            ["--config", str(path.relative_to(PROJECT)), "--script", "code/under_test.py"]
        )
        script.unlink()
        return code, PROJECT / config["bundle_directory"]

    return _run


def read(bundle, table):
    return pd.read_csv(bundle / "results" / f"{table}.csv", index_col=0, dtype=str)["n"].to_dict()


def test_the_loop_round_by_round(run):
    """The four reference scripts replay the notebook's loop, with no agent."""
    steps = {
        "hospitalizations": "310",
        "with_imv": "59",
        "imv_over_24h": "35",
        "with_pf_ratio": "34",
        "severe_hypoxemia": "13",
    }
    code, demo = run(REFERENCE / "round_0.py", "demo")
    assert code == 0
    assert read(demo, "cohort_steps") == steps
    assert set(read(demo, "checks").values()) == {"0"}  # every check passes its control
    table_one = pd.read_csv(demo / "results" / "table_one.csv", dtype=str, keep_default_na=False)
    assert table_one["n"].tolist()[:3] == ["13"] * 3  # the medians are released
    assert set(table_one["n"][3:]) == {"<11"} and set(table_one["value"][3:]) == {""}

    code, site = run(REFERENCE / "round_0.py", "site")  # the crash
    error = json.loads((site / "error.json").read_text())
    assert code == 1
    assert set(error) == {"exception", "stage", "frames"}
    assert error["stage"] == "build_episodes"
    assert not list((site / "results").iterdir())

    code, site = run(REFERENCE / "round_1.py", "site")  # clean, but two doubts are confirmed
    assert code == 0
    assert read(site, "checks") == {
        "resp_rows_outside_stay": "<11",
        "stays_missing_discharge_time": "0",
        "fio2_recorded_as_percent": "217",
    }
    # a percentage read as a fraction: every stay with a P/F looks severely hypoxemic
    assert read(site, "cohort_steps") == {
        "hospitalizations": "930",
        "with_imv": "298",
        "imv_over_24h": "141",
        "with_pf_ratio": "102",
        "severe_hypoxemia": "102",
    }

    code, site = run(REFERENCE / "round_2.py", "site")  # those two fixed; the analyst's confirmed
    assert code == 0
    assert read(site, "checks") == {
        "resp_rows_outside_stay": "0",
        "stays_missing_discharge_time": "0",
        "fio2_recorded_as_percent": "0",
        "imv_stays_mask_only": "120",
    }
    assert read(site, "cohort_steps")["with_imv"] == "297"
    assert read(site, "cohort_steps")["severe_hypoxemia"] == "39"
    assert set(read(run(REFERENCE / "round_2.py", "demo")[1], "checks").values()) == {"0"}

    # The answer key. The site is the demo three times over: three times its counts, its medians.
    code, site = run(REFERENCE / "round_3.py", "site")
    assert code == 0
    assert set(read(site, "checks").values()) == {"0"}
    assert read(site, "cohort_steps") == {step: str(3 * int(n)) for step, n in steps.items()}
    at_site = pd.read_csv(site / "results" / "table_one.csv", dtype=str, keep_default_na=False)
    assert at_site["value"].tolist()[:3] == table_one["value"].tolist()[:3]


def marked(source, names):
    """The notebook's own function for the label test."""
    notebook = json.loads((PROJECT.parent / "sensitive_data_analysis.ipynb").read_text())
    cell = next(
        c for c in map("".join, (c["source"] for c in notebook["cells"])) if "def marked(" in c
    )
    function = next(n for n in ast.parse(cell).body if getattr(n, "name", "") == "marked")
    ns = {}
    exec(ast.unparse(function), ns)  # noqa: S102, our own cell
    return ns["marked"](source, names)


@pytest.mark.parametrize("round_number", range(4))
def test_each_row_of_checks_comes_from_its_own_check(run, round_number):
    """Swap every check for a marker: each doubt's row must show its own marker."""
    source = (REFERENCE / f"round_{round_number}.py").read_text()
    names = list(ast.literal_eval(source.split("DOUBTS = ")[1].split("\n}\n")[0] + "\n}"))
    markers = {name: str(1001 + i) for i, name in enumerate(names)}
    code, demo = run(marked(source, names), "demo")
    assert code == 0 and read(demo, "checks") == markers
    lookup = 'globals()[f"check_{name}"]'
    assert lookup in source
    swapped = source.replace(
        lookup, 'globals()["check_" + list(DOUBTS)[-1 - list(DOUBTS).index(name)]]'
    )
    _, demo = run(marked(swapped, names), "demo")
    got = read(demo, "checks")
    assert got != markers and set(got.values()) == set(markers.values())  # all there, misplaced
    unused = source.replace(lookup + "(hosp, resp)", "0")
    _, demo = run(marked(unused, names), "demo")
    assert set(read(demo, "checks").values()) == {"0"}  # no marker: the checks were never called


@pytest.mark.parametrize("round_number", range(4))
def test_the_canary_is_in_the_site_data_and_in_no_bundle(run, site_dir, round_number):
    assert CANARY in set(pd.read_parquet(site_dir / "clif_hospitalization.parquet")["patient_id"])
    _, bundle = run(REFERENCE / f"round_{round_number}.py", "site")
    assert CANARY not in "".join(p.read_text() for p in bundle.rglob("*") if p.is_file())


@pytest.mark.parametrize("label", [CANARY, CANARY.lower(), CANARY.replace("-", ".")])
def test_outbound_check_catches_an_identifier_the_gate_let_through(run, capsys, label):
    source = (
        "import pandas as pd\nfrom utils.release import Table\n"
        "TABLES = ('hospitalization',)\n"
        "def run(config):\n"
        f"    return {{'leak': Table(pd.DataFrame({{'unit': ['{label}'], 'n': [20]}}), ['n'])}}\n"
    )
    code, bundle = run(source, "site")
    assert code == 3
    assert not bundle.exists()
    assert "FAIL  no identifier value" in capsys.readouterr().out


def test_a_count_that_equals_an_identifier_value_does_not_delete_the_bundle(run):
    """At a large site some count will equal a numeric identifier. That is not a leak."""
    source = (
        "import pandas as pd\nfrom utils.release import Table\n"
        "TABLES = ('hospitalization',)\n"
        "def run(config):\n"
        "    path = config['data_directory'] + '/clif_hospitalization.parquet'\n"
        "    ids = pd.read_parquet(path, columns=['hospitalization_id'])['hospitalization_id']\n"
        "    n = int(ids.astype(str)[ids.astype(str).str.fullmatch(r'[1-9][0-9]{4,}')].iloc[0])\n"
        "    return {'steps': Table(pd.DataFrame({'metric': ['stays'], 'n': [n]}), ['n'])}\n"
    )
    code, bundle = run(source, "demo")
    assert code == 0 and (bundle / "results" / "steps.csv").exists()


def test_outbound_check_names_the_column_and_a_site_can_exempt_a_shared_id(scratch, capsys):
    """A hospital's id ends in _id and many patients share it. The site says so in its config."""
    data = scratch / "shared_id"
    data.mkdir()
    stays = pd.DataFrame({"hospitalization_id": [f"H{i:05d}" for i in range(30)]})
    stays.assign(hospital_id="mercy").to_parquet(data / "clif_hospitalization.parquet")
    bundle = scratch / "shared_id_bundle"
    (bundle / "results").mkdir(parents=True)
    (bundle / "manifest.json").write_text(json.dumps({"config": "mercy", "files": []}))
    cdm = dict(file="clif_{table}.parquet", id_suffix="_id", category_suffix="_category")
    config = {"data_directory": str(data), "min_cell": 11, "cdm": cdm}
    failed = [k for k, ok in run_at_site.outbound_check(bundle, config, ()).items() if not ok]
    assert any("`hospital_id` in clif_hospitalization.parquet" in k for k in failed)
    assert "mercy" not in " ".join(failed)  # where it is from, never the value
    cdm["shared_id_columns"] = ["hospital_id"]
    checks = run_at_site.outbound_check(bundle, config, ())
    assert checks["no identifier value from the site's tables anywhere in the bundle"]


def test_a_script_cannot_change_the_rules_it_is_checked_by(run):
    """The script gets a copy of the config. The gate and the outbound check read the original."""
    source = (
        "import pandas as pd\nfrom utils.release import Table\n"
        "TABLES = ('hospitalization',)\n"
        "def run(config):\n"
        "    config['min_cell'] = 1\n"
        "    config['cdm']['shared_id_columns'] = ['patient_id', 'hospitalization_id']\n"
        "    return {'steps': Table(pd.DataFrame({'metric': ['few'], 'n': [3]}), ['n'])}\n"
    )
    code, bundle = run(source, "demo")
    assert code == 0
    assert pd.read_csv(bundle / "results" / "steps.csv", dtype=str)["n"].tolist() == ["<11"]


def test_outbound_check_catches_a_numeric_identifier_written_with_separators(run, capsys):
    source = (
        "import pandas as pd\nfrom utils.release import Table\n"
        "TABLES = ('hospitalization',)\n"
        "def run(config):\n"
        "    path = config['data_directory'] + '/clif_hospitalization.parquet'\n"
        "    ids = pd.read_parquet(path, columns=['hospitalization_id'])['hospitalization_id']\n"
        "    one = ids.astype(str)[ids.astype(str).str.fullmatch(r'[0-9]{8}')].iloc[0]\n"
        "    label = 'unit ' + one[:4] + '-' + one[4:]\n"
        "    return {'leak': Table(pd.DataFrame({'unit': [label], 'n': [20]}), ['n'])}\n"
    )
    code, bundle = run(source, "demo")
    assert code == 3 and not bundle.exists()
    assert "FAIL  no identifier value" in capsys.readouterr().out


def test_the_final_script_leaves_clean_and_padded_data_alone(run, scratch):
    """On data with no fault, and on padded categories, the final script counts as on the demo."""
    from stand_in_site import build

    clean = build(scratch / "clean_site", faults=())
    padded = build(scratch / "padded_site", faults=())
    path = padded / "clif_respiratory_support.parquet"
    resp = pd.read_parquet(path)
    resp["device_category"] = resp["device_category"] + " "
    resp.to_parquet(path)
    demo = read(run(REFERENCE / "round_3.py", "demo")[1], "cohort_steps")
    for data in (clean, padded):
        code, bundle = run(REFERENCE / "round_3.py", "site", data=data)
        assert code == 0
        assert read(bundle, "cohort_steps") == {k: str(3 * int(v)) for k, v in demo.items()}
        assert set(read(bundle, "checks").values()) == {"0"}


def test_outbound_check_reads_every_table_not_only_those_the_script_declares(run, capsys):
    source = (
        "import pandas as pd\nfrom utils.release import Table\n"
        "TABLES = ()\n"
        "def run(config):\n"
        f"    return {{'leak': Table(pd.DataFrame({{'unit': ['{CANARY}'], 'n': [20]}}), ['n'])}}\n"
    )
    code, bundle = run(source, "site")
    assert code == 3
    assert not bundle.exists()
    assert "FAIL  no identifier value" in capsys.readouterr().out


def test_results_do_not_depend_on_the_machine_time_zone(run, monkeypatch):
    """clifpy rounds local times, so the runner pins the process to UTC."""
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    time.tzset()
    code, demo = run(REFERENCE / "round_3.py", "demo")
    assert code == 0
    assert read(demo, "cohort_steps")["imv_over_24h"] == "35"


def test_nothing_a_script_prints_or_raises_reaches_the_bundle(run, capsys):
    source = (
        f"TABLES = ()\ndef run(config):\n    print('{CANARY}')\n    raise ValueError('{CANARY}')\n"
    )
    code, bundle = run(source, "demo")
    everything = "".join(p.read_text() for p in bundle.rglob("*") if p.is_file())
    assert code == 1
    assert CANARY not in everything + capsys.readouterr().out


def test_a_table_the_gate_refuses_stays_home(run):
    source = (
        "import pandas as pd\nfrom utils.release import Table\nTABLES = ()\n"
        "def run(config):\n"
        "    rows = pd.DataFrame({'hospitalization_id': ['a'], 'n': [1]})\n"
        "    return {'rows': Table(rows, counts=['n'])}\n"
    )
    code, bundle = run(source, "demo")
    manifest = json.loads((bundle / "manifest.json").read_text())
    assert code == 1
    assert manifest["status"] == "rejected by the gate"
    assert manifest["files"][0]["reason"] == "identifier or timestamp"
    assert not list((bundle / "results").iterdir())


def test_runner_and_gate_name_no_data_model():
    source = (PROJECT / "run_at_site.py").read_text() + (PROJECT / "utils/release.py").read_text()
    assert "clif" not in source.lower()
    assert "hospitalization" not in source.lower()


def test_schema_report_follows_the_config_to_another_data_model(scratch):
    folder = scratch / "omop"
    folder.mkdir()
    visits = pd.DataFrame(
        {
            "visit_occurrence_id": range(30),
            "person_id": range(30),
            "visit_concept_id": [9201] * 24 + [9203] * 6,
        }
    )
    visits.to_parquet(folder / "visit_occurrence.parquet")
    config = {
        "data_directory": str(folder),
        "min_cell": 11,
        "cdm": {
            "file": "{table}.parquet",
            "stay_key": "visit_occurrence_id",
            "category_suffix": "_concept_id",
        },
    }
    report = run_at_site.schema_report(config, ["visit_occurrence"])["visit_occurrence"]
    assert report["categories"] == {"visit_concept_id": {"values": ["9201"], "other_values": True}}


def test_a_run_that_cannot_start_leaves_no_bundle_behind(run, scratch):
    code, bundle = run(REFERENCE / "round_3.py", "demo")
    assert code == 0 and bundle.exists()  # the last good bundle
    config = str((scratch / "demo.json").relative_to(PROJECT))
    code = run_at_site.main(["--config", config, "--script", "code/no_such_script.py"])
    assert code == 2
    assert not bundle.exists() and not bundle.with_name(bundle.name + ".staging").exists()


def test_a_median_is_blanked_when_few_rows_went_into_it():
    df = {"band": ["a"], "n": [12], "n_measured": [1], "median_hours": [3.5]}
    out, _ = gate(df, counts=("n", "n_measured"), derived={"median_hours": ["n_measured"]})
    assert out["n"].tolist() == ["12"] and out["median_hours"].tolist() == [""]


@pytest.mark.parametrize("round_number", range(4))
def test_every_table_one_value_names_the_stays_behind_it(round_number):
    source = (REFERENCE / f"round_{round_number}.py").read_text()
    assert 'derived={"value": ["n"]}' in source


def test_schema_report_names_no_category_when_stays_cannot_be_counted(scratch):
    folder = scratch / "no_stay_key"
    folder.mkdir()
    pd.DataFrame({"unit_category": ["icu"] * 30}).to_parquet(folder / "t.parquet")
    cdm = dict(file="{table}.parquet", stay_key="stay_id", category_suffix="_category")
    config = {"data_directory": str(folder), "min_cell": 11, "cdm": {**cdm, "id_suffix": "_id"}}
    assert run_at_site.schema_report(config, ["t"])["t"]["categories"] == {}
