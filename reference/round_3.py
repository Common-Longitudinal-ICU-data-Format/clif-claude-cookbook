"""Severe hypoxemic respiratory failure on the ventilator: the cohort and its Table 1 (TASK.md).

Reference copy of what the agent writes, so the notebook can replay the loop without an API key.
Round 3: the site run confirmed the site analyst's doubt, so mask-ventilation rows are refiled
before episodes are built.
"""

import warnings
from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
from clifpy import normalize_category_value, process_resp_support_waterfall
from utils.release import Table

TABLES = ("hospitalization", "respiratory_support", "labs")
HOSP_COLUMNS = [
    "hospitalization_id",
    "admission_dttm",
    "discharge_dttm",
    "discharge_category",
    "age_at_admission",
]
LAB_COLUMNS = ["hospitalization_id", "lab_result_dttm", "lab_category", "lab_value_numeric"]
GRACE = pd.Timedelta(hours=24)  # charting runs a few hours past the discharge timestamp
DAY = pd.Timedelta(hours=24)
PAIRING = pd.Timedelta(hours=4)  # how old an FiO2 may be when it is paired with a blood gas
# Only the blood gases are read: a site's labs table is far larger than the demo's.
BLOOD_GAS = pc.utf8_lower(pc.utf8_trim_whitespace(pc.field("lab_category"))) == "po2_arterial"

# What this script cannot settle on the demo. Each has a check function below.
DOUBTS = {
    "resp_rows_outside_stay": "Standing doubt: rows filed under another encounter would make a "
    "stay look ventilated. The schema report cannot show this.",
    "stays_missing_discharge_time": "A stay with no discharge time has no window to check its "
    "rows against.",
    "fio2_recorded_as_percent": "A site may store FiO2 as 21 to 100, not 0.21 to 1.0. Every P/F "
    "ratio would then be 100 times too small. The demo stores fractions.",
    "imv_stays_mask_only": "Filed at the site: mask ventilation (BiPAP) is recorded under IMV "
    "here, so a stay that was never intubated looks invasively ventilated.",
}


class DuplicateHospitalizationError(Exception):
    """hospitalization_id is not unique after exact duplicates are dropped."""


def load_table(config, table, columns=None, rows=None):
    path = Path(config["data_directory"]) / f"clif_{table}.parquet"
    df = pd.read_parquet(path, columns=columns, filters=rows)
    df["hospitalization_id"] = df["hospitalization_id"].astype(str)
    for col in df.columns[df.columns.str.endswith("_dttm")]:
        if df[col].dt.tz is None:  # timestamps with no zone are local time in the site's zone
            df[col] = df[col].dt.tz_localize(
                config["timezone"], ambiguous=True, nonexistent="shift_forward"
            )
        df[col] = df[col].dt.tz_convert("UTC")
    return df.drop_duplicates(ignore_index=True)  # exact duplicate rows


def load_tables(config):
    hosp = load_table(config, "hospitalization", HOSP_COLUMNS)
    if hosp["hospitalization_id"].duplicated().any():
        raise DuplicateHospitalizationError
    resp = load_table(config, "respiratory_support")
    for col in ("device_category", "mode_category"):  # mixed case or padded, at some sites
        resp[col] = category(resp[col])
    resp = resp[~outside_stay(hosp, resp)].copy()  # rows filed under the wrong encounter
    percent = resp["fio2_set"] > 1  # stored as 21 to 100
    resp.loc[percent, "fio2_set"] = resp.loc[percent, "fio2_set"] / 100
    # ventilation by mask, charted as invasive: refile it, and leave other mask rows alone
    resp.loc[on_mask(resp) & is_imv(resp), "device_category"] = "nippv"
    labs = load_table(config, "labs", LAB_COLUMNS, rows=BLOOD_GAS)
    return hosp, resp, labs


def category(values):
    # Mixed-case or padded categories: compare on the normalized value.
    return values.str.strip().map(normalize_category_value)


def is_imv(resp):
    return (category(resp["device_category"]) == "imv").to_numpy()


def outside_stay(hosp, resp):
    """True for a row recorded more than 24 hours outside its stay. A missing bound is open."""
    window = hosp[["hospitalization_id", "admission_dttm", "discharge_dttm"]]
    rows = resp[["hospitalization_id", "recorded_dttm"]].merge(
        window, on="hospitalization_id", how="left"
    )
    early = rows["recorded_dttm"] < rows["admission_dttm"] - GRACE
    late = rows["recorded_dttm"] > rows["discharge_dttm"] + GRACE
    return (early | late).to_numpy()


def on_mask(resp):
    """True for a row whose device is a BiPAP mask, which this site files under IMV."""
    return (resp["device_name"].str.strip().str.lower() == "bipap").fillna(False).to_numpy()


def build_episodes(hosp, resp):
    """One row per IMV episode: a run of consecutive IMV rows inside one hospitalization."""
    vented = resp.loc[is_imv(resp), "hospitalization_id"].unique()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)  # clifpy 2.1.0 on pandas 2.3
        filled = process_resp_support_waterfall(
            resp[resp["hospitalization_id"].isin(vented)], verbose=False
        )
    imv = filled[filled["device_category"] == "imv"]
    episodes = (
        imv.groupby(["hospitalization_id", "device_cat_id"])["recorded_dttm"]
        .agg(start="min", end="max")
        .reset_index()
    )
    episodes["hospitalization_id"] = episodes["hospitalization_id"].astype(str)
    episodes["imv_hours"] = (episodes["end"] - episodes["start"]).dt.total_seconds() / 3600
    return episodes


def build_cohort(hosp, resp, labs, episodes):
    """One row per ventilated stay, with its IMV hours and its worst P/F in the first 24 hours."""
    stays = episodes.groupby("hospitalization_id", as_index=False).agg(
        imv_start=("start", "min"), imv_hours=("imv_hours", "sum")
    )
    gases = labs[(category(labs["lab_category"]) == "po2_arterial")]
    gases = gases.dropna(subset=["lab_value_numeric"]).merge(stays, on="hospitalization_id")
    first_day = gases["lab_result_dttm"].between(gases["imv_start"], gases["imv_start"] + DAY)
    gases = gases[first_day].sort_values("lab_result_dttm")
    fio2 = resp.loc[resp["fio2_set"].notna(), ["hospitalization_id", "recorded_dttm", "fio2_set"]]
    paired = pd.merge_asof(  # the latest FiO2 at or before each blood gas, at most 4 hours old
        gases,
        fio2.sort_values("recorded_dttm"),
        left_on="lab_result_dttm",
        right_on="recorded_dttm",
        by="hospitalization_id",
        tolerance=PAIRING,
    )
    paired["pf"] = paired["lab_value_numeric"] / paired["fio2_set"]
    worst = paired.dropna(subset=["pf"]).groupby("hospitalization_id")["pf"].min()
    modes = resp[is_imv(resp) & resp["mode_category"].notna().to_numpy()]
    first_mode = (
        modes.sort_values("recorded_dttm").groupby("hospitalization_id")["mode_category"].first()
    )
    stays = stays.merge(hosp, on="hospitalization_id")
    stays["worst_pf"] = stays["hospitalization_id"].map(worst)
    stays["first_mode"] = stays["hospitalization_id"].map(first_mode)
    stays["died"] = category(stays["discharge_category"]) == "expired"
    return stays


def summarize(hosp, stays):
    long = stays[stays["imv_hours"] > 24]
    cohort = long[long["worst_pf"] < 100]
    steps = pd.DataFrame(
        {
            "metric": [
                "hospitalizations",
                "with_imv",
                "imv_over_24h",
                "with_pf_ratio",
                "severe_hypoxemia",
            ],
            "n": [
                hosp["hospitalization_id"].nunique(),
                len(stays),
                len(long),
                int(long["worst_pf"].notna().sum()),
                len(cohort),
            ],
        }
    )
    size = max(len(cohort), 1)
    rows = [
        (f"median {name}", int(cohort[column].notna().sum()), cohort[column].median())
        for name, column in [
            ("age, years", "age_at_admission"),
            ("worst P/F", "worst_pf"),
            ("IMV hours", "imv_hours"),
        ]
    ]
    for mode, n in cohort["first_mode"].value_counts().sort_index().items():
        rows.append((f"% first mode: {mode}", int(n), 100 * n / size))
    rows.append(
        ("% died in hospital", int(cohort["died"].sum()), 100 * cohort["died"].sum() / size)
    )
    table1 = pd.DataFrame(rows, columns=["characteristic", "n", "value"]).round(1)
    return {
        "cohort_steps": Table(steps, counts=["n"]),
        "table_one": Table(table1, counts=["n"], derived={"value": ["n"]}),
    }


def check_resp_rows_outside_stay(hosp, resp):
    return resp.loc[outside_stay(hosp, resp), "hospitalization_id"].nunique()


def check_stays_missing_discharge_time(hosp, resp):
    return hosp["discharge_dttm"].isna().sum()


def check_fio2_recorded_as_percent(hosp, resp):
    return resp.loc[resp["fio2_set"] > 1, "hospitalization_id"].nunique()


def check_imv_stays_mask_only(hosp, resp):
    imv = resp[is_imv(resp)]
    return imv.assign(mask=on_mask(imv)).groupby("hospitalization_id")["mask"].all().sum()


def checks(hosp, resp):
    """One count of stays per doubt, on the tables as this script uses them. Zero means handled."""
    n = {name: int(globals()[f"check_{name}"](hosp, resp)) for name in DOUBTS}
    return Table(pd.DataFrame({"check": list(n), "n": list(n.values())}), counts=["n"])


def run(config):
    hosp, resp, labs = load_tables(config)
    episodes = build_episodes(hosp, resp)
    stays = build_cohort(hosp, resp, labs, episodes)
    return {**summarize(hosp, stays), "checks": checks(hosp, resp)}
