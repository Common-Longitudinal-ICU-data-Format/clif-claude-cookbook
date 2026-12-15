"""Build the stand-in "site": the clifpy demo data, three times over, with seven planted faults
and one canary.

A reader has no real site data, so the notebook needs data that misbehaves the way a real site
does, and is bigger than the demo. The demo's patients are copied three times under new
identifiers. Every fault below is one a real site has produced. Because the stand-in is the demo
underneath, a script that handles all seven must give the demo's medians and percentages again,
and three times its counts: that is the answer key a real site does not have.

The canary is a made-up value planted where a careless pipeline leaks from: an identifier, a
free-text field and a category value. If it ever shows up in anything that crosses back to the
agent, the return path is broken.
"""

from importlib import resources
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2110
TABLES = ("hospitalization", "respiratory_support", "labs")
COPIES = 3  # a site is bigger than a demo
ID_COLUMNS = ("patient_id", "hospitalization_id", "hospitalization_joined_id")
CANARY = "CANARY-7731-DOE"
NEBULIZER = "In-Line"  # an in-line nebulizer: a treatment given through a circuit, not a ventilator


def copies(df):
    """The same rows COPIES times; every copy after the first gets new identifiers."""
    parts = [df]
    for i in range(1, COPIES):
        part = df.copy()
        for col in set(ID_COLUMNS) & set(df.columns):
            part[col] = (part[col].astype(str) + str(i)).astype(df[col].dtype)
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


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


def nebulizer_as_imv(t, rng, tz):
    """A nebulizer treatment mapped to IMV: 120 stays that were never ventilated look ventilated.

    No checklist covers this one. Only someone who knows the unit would doubt the numbers.
    """
    rs, hosp = t["respiratory_support"], t["hospitalization"]
    vented = rs.loc[rs["device_category"].str.lower() == "imv", "hospitalization_id"]
    on_oxygen = np.sort(np.setdiff1d(rs["hospitalization_id"], vented))
    chosen = hosp[
        hosp["hospitalization_id"].isin(rng.choice(on_oxygen, size=40 * COPIES, replace=False))
    ]
    rows = []
    for minutes in (120, 150):  # one half-hour treatment, two hours after admission
        row = pd.DataFrame({"hospitalization_id": chosen["hospitalization_id"].to_numpy()})
        row["recorded_dttm"] = (chosen["admission_dttm"] + pd.Timedelta(minutes=minutes)).to_numpy()
        rows.append(row.assign(device_name=NEBULIZER, device_category="IMV", tracheostomy=False))
    rows = pd.concat(rows).astype({"recorded_dttm": rs["recorded_dttm"].dtype})
    t["respiratory_support"] = pd.concat([rs, rows], ignore_index=True)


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
        rs.loc[
            (rs["device_category"].str.lower() == "imv") & (rs["device_name"] != NEBULIZER),
            "hospitalization_id",
        ].unique()
    )
    again = hosp[hosp["hospitalization_id"].isin(rng.choice(vented, size=3, replace=False))]
    t["hospitalization"] = pd.concat([hosp, again], ignore_index=True)


def null_optional_column(t, rng, tz):
    """An optional column the site never populated: tracheostomy is entirely null."""
    t["respiratory_support"]["tracheostomy"] = None


def fio2_as_percent(t, rng, tz):
    """FiO2 stored as a percentage, 21 to 100, where the data dictionary says a fraction."""
    t["respiratory_support"]["fio2_set"] *= 100


def naive_local_time(t, rng, tz):
    """recorded_dttm stored as local wall-clock time with no zone, instead of UTC."""
    rs = t["respiratory_support"]
    rs["recorded_dttm"] = rs["recorded_dttm"].dt.tz_convert(tz).dt.tz_localize(None)


def plant_canary(t, rng, tz):
    """One stay carries the canary as an identifier, a free-text value and a category value."""
    hosp = t["hospitalization"]
    row = hosp.index[rng.integers(len(hosp))]
    for col in ("patient_id", "admission_type_name", "admission_type_category"):
        hosp.loc[row, col] = CANARY


# Order matters: rows are added in UTC before the zone is stripped.
FAULTS = {
    f.__name__: f
    for f in (
        mixed_case,
        rows_outside_admission,
        nebulizer_as_imv,
        duplicate_rows,
        null_optional_column,
        fio2_as_percent,
        naive_local_time,
    )
}


def build(out_dir, faults=tuple(FAULTS), seed=SEED, tz="America/Chicago"):
    """Write the faulted copy of the demo tables to out_dir. Same seed, same bytes."""
    demo = resources.files("clifpy") / "data" / "clif_demo"
    t = {name: copies(pd.read_parquet(demo / f"clif_{name}.parquet")) for name in TABLES}
    rng = np.random.default_rng(seed)
    plant_canary(t, rng, tz)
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
