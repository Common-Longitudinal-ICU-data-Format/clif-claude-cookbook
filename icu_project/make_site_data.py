"""Build the stand-in "site": the clifpy demo data with five seeded faults.

A reader has no real site data, so the notebook needs data that misbehaves the way a real CLIF
site does. Every fault below is one a real site has produced. The output is row-level, lives in
the gitignored site_data/ folder, and is blocked from the agent by the project hook.

    uv run make_site_data.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from clifpy.data.loader import _get_demo_data_path

PROJECT = Path(__file__).resolve().parent
SEED = 2110
TABLES = ("hospitalization", "respiratory_support")


def mixed_case(t, rng, tz):
    """Category values in mixed case: `IMV` becomes `Imv` or `imv` for two thirds of encounters."""
    rs, hosp = t["respiratory_support"], t["hospitalization"]
    ids = np.sort(rs["hospitalization_id"].unique())
    chosen = np.array_split(rng.permutation(ids)[: 2 * len(ids) // 3], 2)
    for style, chosen_ids in zip(("title", "lower"), chosen, strict=True):
        rows = rs["hospitalization_id"].isin(chosen_ids)
        rs.loc[rows, "device_category"] = getattr(rs.loc[rows, "device_category"].str, style)()
    rows = hosp.index[rng.random(len(hosp)) < 0.3]
    hosp.loc[rows, "discharge_category"] = hosp.loc[rows, "discharge_category"].str.lower()


def duplicate_rows(t, rng, tz):
    """Exact duplicate rows, as a double-loaded extract leaves them.

    In respiratory_support they are harmless to most episode logic. In hospitalization they double
    every join onto it, which is where real sites have been bitten.
    """
    rs, hosp = t["respiratory_support"], t["hospitalization"]
    extra = rs.iloc[rng.choice(len(rs), size=len(rs) // 20, replace=False)]
    t["respiratory_support"] = pd.concat([rs, extra]).sort_values(
        ["hospitalization_id", "recorded_dttm"], kind="stable", ignore_index=True
    )
    vented = np.sort(
        rs.loc[rs["device_category"].str.lower() == "imv", "hospitalization_id"].unique()
    )
    again = hosp[hosp["hospitalization_id"].isin(rng.choice(vented, size=3, replace=False))]
    t["hospitalization"] = pd.concat([hosp, again], ignore_index=True)


def naive_local_time(t, rng, tz):
    """recorded_dttm stored as local wall-clock time with no zone, instead of UTC."""
    rs = t["respiratory_support"]
    rs["recorded_dttm"] = rs["recorded_dttm"].dt.tz_convert(tz).dt.tz_localize(None)


def null_optional_column(t, rng, tz):
    """An optional column the site never populated: tracheostomy is entirely null."""
    t["respiratory_support"]["tracheostomy"] = None


def rows_outside_admission(t, rng, tz):
    """Ventilator rows filed under the wrong encounter, weeks after its discharge."""
    rs, hosp = t["respiratory_support"], t["hospitalization"]
    never_vented = np.sort(np.setdiff1d(hosp["hospitalization_id"], rs["hospitalization_id"]))
    target = hosp[hosp["hospitalization_id"] == rng.choice(never_vented)].iloc[0]
    donor = rs[rs["device_category"].str.lower() == "imv"].iloc[:24].copy()
    donor["hospitalization_id"] = target["hospitalization_id"]
    start = target["discharge_dttm"] + pd.Timedelta(days=30)
    donor["recorded_dttm"] = start + pd.to_timedelta(np.arange(len(donor)), unit="h")
    t["respiratory_support"] = pd.concat([rs, donor], ignore_index=True)


# Order matters: the wrong-encounter rows are written in UTC before the zone is stripped.
FAULTS = {
    f.__name__: f
    for f in (
        mixed_case,
        rows_outside_admission,
        duplicate_rows,
        null_optional_column,
        naive_local_time,
    )
}


def build(out_dir, faults=tuple(FAULTS), seed=SEED, tz="America/Chicago"):
    """Write the faulted copy of the demo tables to out_dir. Same seed, same bytes."""
    demo = Path(_get_demo_data_path())
    t = {name: pd.read_parquet(demo / f"clif_{name}.parquet") for name in TABLES}
    rng = np.random.default_rng(seed)
    for name, inject in FAULTS.items():
        if name in faults:
            inject(t, rng, tz)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in t.items():
        for col in df.select_dtypes(["datetime", "datetimetz"]):
            df[col] = df[col].dt.as_unit("us")  # the demo's precision; concat can widen it to ns
        df.to_parquet(out_dir / f"clif_{name}.parquet", index=False)
    return out_dir


if __name__ == "__main__":
    site = json.loads((PROJECT / "config" / "site.json").read_text())
    out = build(PROJECT / site["data_directory"], tz=site["timezone"])
    print(f"Wrote {len(TABLES)} tables with {len(FAULTS)} faults to {out.relative_to(PROJECT)}/")
