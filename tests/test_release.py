"""The release gate, one rule at a time, on small synthetic tables (PLAN.md section 5)."""

import json
import warnings

import pandas as pd
import pytest
from utils.release import POLICY, Rejected, Table, release, release_table, verify_bundle


def bands(n, **extra):
    return pd.DataFrame({"band": [f"b{i}" for i in range(len(n))], "n": n, **extra})


def rejected_rule(df, **kw):
    with pytest.raises(Rejected) as err:
        release_table(Table(df, **{"counts": ["n"], **kw}))
    return err.value.rule


def test_policy_is_one_config_value():
    assert POLICY == {"min_cell": 11, "suppress_zeros": False}


# Rule 1: CSV and JSON only.
def test_rule1_only_tables_and_json(tmp_path):
    ok = release(tmp_path, "results/t.csv", Table(bands([20, 30]), counts=["n"]))
    assert ok["status"] == "released" and (tmp_path / "results/t.csv").exists()
    assert release(tmp_path, "notes.json", {"status": "ok"})["status"] == "released"
    for name, content in [
        ("t.parquet", Table(bands([20, 30]), counts=["n"])),
        ("rows.csv", bands([20, 30])),
        ("log.txt", "text"),
        ("t.csv", {"a": 1}),
    ]:
        record = release(tmp_path, name, content)
        assert (record["status"], record["rule"]) == ("rejected", 1)
        assert not (tmp_path / name).exists()


# Rule 2: no identifiers or timestamps, by column name or by value.
@pytest.mark.parametrize(
    "column",
    [
        "hospitalization_id",
        "MRN",
        "admission_dttm",
        "birth_date",
        "zip",
        "device_name",
        "99999991",
        "2110-01-01",
    ],
)
def test_rule2_rejects_identifier_and_date_column_names(column):
    assert rejected_rule(bands([20, 30]).rename(columns={"band": column})) == 2


@pytest.mark.parametrize(
    "values",
    [
        ["2999-04-11", "2999-04-12"],
        ["4/11/2999", "x"],
        ["a 03:15:00", "b"],
        ["99999991", "99999992"],
        list(pd.to_datetime(["2200-04-11", "2200-04-12"])),
    ],
)
def test_rule2_rejects_values_that_look_like_dates_or_ids(values):
    assert rejected_rule(pd.DataFrame({"group": values, "n": [20, 30]})) == 2


def test_rule2_applies_to_json(tmp_path):
    record = release(tmp_path, "error.json", {"frames": [{"note": "seen at 2999-04-11 03:15"}]})
    assert (record["status"], record["rule"]) == ("rejected", 2)


# Rule 3: a count is required.
def test_rule3_requires_a_declared_count_column():
    assert rejected_rule(bands([20, 30]), counts=[]) == 3
    assert rejected_rule(bands([20, 30]), counts=["n_missing"]) == 3
    assert rejected_rule(bands([20.5, 30])) == 3
    assert rejected_rule(bands([None, 30])) == 3


# Rule 4: primary suppression, and every value derived from a hidden count is blanked.
def test_rule4_suppresses_small_counts_and_blanks_derived_values():
    df = bands([0, 1, 10, 11, 500], pct=[0.0, 0.2, 1.9, 2.1, 95.8], median=[None, 3, 4, 5, 6])
    derived = {"pct": ["n"], "median": ["n"]}
    out, n = release_table(Table(df, counts=["n"], derived=derived, partition=False))
    assert out["n"].tolist() == ["0", "<11", "<11", "11", "500"]
    assert out["pct"].tolist() == ["0.0", "", "", "2.1", "95.8"]
    assert out["median"].tolist() == ["", "", "", "5.0", "6.0"]
    assert n == 2


def test_rule4_derived_values_follow_the_count_they_depend_on():
    df = bands(
        [24, 15, 20],
        n_died=[3, 2, 12],
        pct_died=[12.5, 13.3, 60.0],
        median_hours=[6.0, 58.0, 162.0],
    )
    table = Table(
        df, counts=["n", "n_died"], derived={"pct_died": ["n", "n_died"], "median_hours": ["n"]}
    )
    out, n = release_table(table)
    assert out["n_died"].tolist() == ["<11", "<11", "12"]
    assert out["pct_died"].tolist() == ["", "", "60.0"]
    assert out["median_hours"].tolist() == ["6.0", "58.0", "162.0"]
    assert n == 2


def test_rule4_threshold_and_zero_rule_are_policy():
    out, _ = release_table(
        Table(bands([0, 9, 10, 40]), counts=["n"], partition=False),
        min_cell=10,
        suppress_zeros=True,
    )
    assert out["n"].tolist() == ["<10", "<10", "10", "40"]


# Rule 5: no extremes.
@pytest.mark.parametrize("column", ["min_hours", "hours_max", "maximum", "age_range"])
def test_rule5_rejects_minimum_and_maximum_columns(column):
    assert rejected_rule(bands([20, 30], **{column: [1.0, 2.0]})) == 5


# Rule 6: complementary suppression, so a hidden count cannot be found by subtraction.
def test_rule6_one_hidden_cell_takes_the_next_smallest_with_it():
    df = bands([5, 20, 30, 45], pct=[5.0, 20.0, 30.0, 45.0])  # a released total of 100 gives 5 away
    out, n = release_table(Table(df, counts=["n"], derived={"pct": ["n"]}))
    assert out["n"].tolist() == ["<11", "suppressed", "30", "45"]
    assert out["pct"].tolist() == ["", "", "30.0", "45.0"]
    assert n == 2


def test_rule6_two_hidden_cells_already_protect_each_other():
    out, n = release_table(Table(bands([5, 7, 30]), counts=["n"]))
    assert out["n"].tolist() == ["<11", "<11", "30"] and n == 2


def test_rule6_skips_tables_of_independent_metrics():
    out, _ = release_table(Table(bands([5, 20, 30]), counts=["n"], partition=False))
    assert out["n"].tolist() == ["<11", "20", "30"]


def test_rule6_rejects_when_nothing_can_cover_the_hidden_cell():
    assert rejected_rule(bands([5, 0, 0])) == 6


# Rule 7: size cap.
def test_rule7_rejects_tables_over_200_rows():
    assert rejected_rule(bands([50] * 201)) == 7
    release_table(Table(bands([50] * 200), counts=["n"]))


def test_rejection_names_the_rule_and_never_the_data(tmp_path):
    df = pd.DataFrame({"hospitalization_id": ["H-secret-1", "H-secret-2"], "n": [1, 1]})
    record = release(tmp_path, "results/rows.csv", Table(df, counts=["n"]))
    assert record == {
        "file": "results/rows.csv",
        "status": "rejected",
        "rule": 2,
        "reason": "identifier or timestamp",
    }
    assert not (tmp_path / "results").exists()


def test_verify_bundle_rechecks_what_arrived(tmp_path):
    files = [
        release(tmp_path, "results/t.csv", Table(bands([5, 20, 30, 22]), counts=["n"])),
        release(tmp_path, "schema_report.json", {"tables": {}}),
    ]
    release(tmp_path, "manifest.json", {"status": "ok", "min_cell": 11, "files": files})
    assert verify_bundle(tmp_path) == {
        "manifest.json": "ok",
        "results/t.csv": "ok",
        "schema_report.json": "ok",
    }

    assert (
        verify_bundle(tmp_path, min_cell=25)["results/t.csv"]
        == "rule 4: small count not suppressed"
    )

    (tmp_path / "results/t.csv").write_text("band,n\nb0,5\nb1,20\n")  # tampered after release
    (tmp_path / "results/rows.parquet").write_bytes(b"PAR1")
    (tmp_path / "extra.json").write_text(json.dumps({"when": "2999-04-11"}))
    verdict = verify_bundle(tmp_path)
    assert verdict["results/t.csv"] == "checksum mismatch"
    assert verdict["results/rows.parquet"] == "rule 1: file type"
    assert verdict["extra.json"] == "not in manifest"


# Findings from the PHI audit, each closed by a rule above.
def test_rule3_rejects_a_whole_number_column_that_is_not_declared():
    assert rejected_rule(bands([20, 30], deaths=[4, 3])) == 3


def test_rule6_also_runs_along_a_row_of_counts():
    df = bands([40, 50], n_died=[4, 20], n_alive=[36, 30])
    out, _ = release_table(Table(df, counts=["n", "n_died", "n_alive"], partition=False))
    assert out.loc[0].tolist() == ["b0", "40", "<11", "suppressed"]
    assert out.loc[1].tolist() == ["b1", "50", "20", "30"]


@pytest.mark.parametrize("column", ["h99999991", "patientid", "pid", "admit_time"])
def test_rule2_rejects_disguised_identifier_column_names(column):
    assert rejected_rule(bands([20, 30]).rename(columns={"band": column})) == 2


@pytest.mark.parametrize("label", ["99991", "04-03-2999 12:30", "Mar 4 2999"])
def test_rule2_rejects_more_date_and_id_shapes_in_labels(label):
    assert rejected_rule(pd.DataFrame({"group": [label, "x"], "n": [20, 30]})) == 2


@pytest.mark.parametrize("name", ["results/../../x.csv", "/tmp/x.csv", "results/Jane Doe.csv"])  # noqa: S108
def test_rule1_rejects_file_names_that_carry_a_path_or_text(tmp_path, name):
    record = release(tmp_path / "bundle", name, Table(bands([20, 30]), counts=["n"]))
    assert record == {
        "file": "(invalid name)",
        "status": "rejected",
        "rule": 1,
        "reason": "file type",
    }
    assert not list(tmp_path.rglob("*.csv"))


@pytest.mark.parametrize("values", [[4.0, 3.0], [48.5, 30.2]])
def test_rule3_rejects_any_undeclared_number_whatever_its_values(values):
    assert rejected_rule(bands([20, 30], hours=values)) == 3


def test_rule3_rejects_a_boolean_column():
    assert rejected_rule(bands([20, 30], any_death=[True, False])) == 3


def test_rule3_rejects_a_whole_number_column_even_when_declared_derived():
    assert rejected_rule(bands([20, 30], died=[3, 4]), derived={"died": ["n"]}) == 3


def test_rule4_blanks_a_derived_column_stored_as_text():
    df = bands([5, 40], pct=["5.0%", "40.0%"])
    out, _ = release_table(Table(df, counts=["n"], derived={"pct": ["n"]}, partition=False))
    assert out["pct"].tolist() == ["", "40.0%"]


@pytest.mark.parametrize(
    "derived", [{"pct": []}, {"pct": ["missing"]}, {"nope": ["n"]}, {"pct": "n"}, "pct"]
)
def test_rule3_rejects_a_bad_derived_declaration(derived):
    assert rejected_rule(bands([20, 30], pct=[40.1, 59.9]), derived=derived) == 3


def test_rule6_repeats_until_no_line_has_a_single_hidden_cell():
    df = pd.DataFrame(
        {"g": ["a", "b", "c"], "x": [5, 30, 40], "y": [20, 25, 35], "z": [30, 12, 50]}
    )
    out, _ = release_table(Table(df, counts=["x", "y", "z"]))
    hidden = out[["x", "y", "z"]].isin(["<11", "suppressed"])
    assert all(hidden[c].sum() != 1 for c in ["x", "y", "z"])
    assert all(hidden.loc[i].sum() != 1 for i in hidden.index)


def test_suppression_raises_no_dtype_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = bands([40, 50], n_died=[4, 20], n_alive=[36, 30])
        release_table(Table(df, counts=["n", "n_died", "n_alive"], partition=False))


@pytest.mark.parametrize("name", ["results/died_17.csv", "results/t2.csv"])
def test_rule1_rejects_digits_in_file_names(tmp_path, name):
    assert release(tmp_path, name, Table(bands([20, 30]), counts=["n"]))["rule"] == 1
