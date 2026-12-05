"""The stand-in site is deterministic and carries each of the five faults."""

import hashlib
from pathlib import Path

import pandas as pd
from clifpy.data.loader import _get_demo_data_path
from make_site_data import FAULTS, build


def digests(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


def test_same_seed_same_bytes(site_dir, scratch):
    assert digests(site_dir) == digests(build(scratch / "site_again"))
    assert digests(site_dir) != digests(build(scratch / "site_other_seed", seed=1))


def test_five_faults_are_present(site_dir):
    demo = pd.read_parquet(Path(_get_demo_data_path()) / "clif_respiratory_support.parquet")
    rs = pd.read_parquet(site_dir / "clif_respiratory_support.parquet")
    hosp = pd.read_parquet(site_dir / "clif_hospitalization.parquet")
    assert len(FAULTS) == 5
    assert {"IMV", "Imv", "imv"} <= set(rs["device_category"].dropna())  # mixed_case
    assert {"Expired", "expired"} <= set(hosp["discharge_category"])
    assert rs.duplicated().sum() >= len(demo) // 20  # duplicate_rows
    assert rs["recorded_dttm"].dt.tz is None  # naive_local_time
    assert rs["tracheostomy"].isna().all()  # null_optional_column
    assert rs["hospitalization_id"].nunique() == demo["hospitalization_id"].nunique() + 1
    late = rs.merge(hosp)  # rows_outside_admission
    late = late["recorded_dttm"] > late["discharge_dttm"].dt.tz_localize(None) + pd.Timedelta(
        days=20
    )
    assert late.sum() >= 24
