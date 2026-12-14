"""IMV episodes, their duration, and in-hospital mortality by duration band (TASK.md).

Reference copy of what the agent writes, so the notebook can replay the loop without an API key.
Round 3: the site run confirmed the site analyst's doubt, so in-line nebulizer rows are dropped
before episodes are built.
"""

import warnings
from pathlib import Path

import pandas as pd
from clifpy import normalize_category_value, process_resp_support_waterfall
from utils.release import Table

TABLES = ("hospitalization", "respiratory_support")
BANDS = ["<24 h", "24 to 96 h", ">96 h"]
HOSP_COLUMNS = ["hospitalization_id", "admission_dttm", "discharge_dttm", "discharge_category"]
GRACE = pd.Timedelta(hours=24)  # charting runs a few hours past the discharge timestamp

# What this script cannot settle on the demo. Each has a check function below.
DOUBTS = {
    "imv_rows_outside_stay": "Ventilator rows filed under another encounter would make a stay "
    "look ventilated. The schema report cannot show this.",
    "stays_missing_discharge_time": "A stay with no discharge time has no window to check its "
    "rows against.",
    "imv_stays_in_line_only": "Filed at the site: an in-line nebulizer is recorded under IMV "
    "here, so a stay that only had a treatment looks ventilated.",
}


class DuplicateHospitalizationError(Exception):
    """hospitalization_id is not unique after exact duplicates are dropped."""


def load_table(config, table, columns=None):
    path = Path(config["data_directory"]) / f"clif_{table}.parquet"
    df = pd.read_parquet(path, columns=columns)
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
    resp = resp[~outside_stay(hosp, resp)]  # rows filed under the wrong encounter
    resp = resp[~in_line(resp)]  # a nebulizer treatment, not ventilation
    return hosp, resp


def is_imv(resp):
    # Mixed-case or padded categories: compare on the normalized value.
    category = resp["device_category"].str.strip().map(normalize_category_value)
    return (category == "imv").to_numpy()


def outside_stay(hosp, resp):
    """True for a row recorded more than 24 hours outside its stay. A missing bound is open."""
    window = hosp[["hospitalization_id", "admission_dttm", "discharge_dttm"]]
    rows = resp[["hospitalization_id", "recorded_dttm"]].merge(
        window, on="hospitalization_id", how="left"
    )
    early = rows["recorded_dttm"] < rows["admission_dttm"] - GRACE
    late = rows["recorded_dttm"] > rows["discharge_dttm"] + GRACE
    return (early | late).to_numpy()


def in_line(resp):
    """True for a row whose device is an in-line nebulizer, which this site files under IMV."""
    return (resp["device_name"].str.strip().str.lower() == "in-line").fillna(False).to_numpy()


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
        .merge(hosp, on="hospitalization_id")
    )
    episodes["imv_hours"] = (episodes["end"] - episodes["start"]).dt.total_seconds() / 3600
    to_imv = episodes["start"] - episodes["admission_dttm"]
    episodes["hours_to_imv"] = to_imv.dt.total_seconds() / 3600
    episodes["died"] = episodes["discharge_category"].map(normalize_category_value) == "expired"
    return episodes


def summarize(hosp, episodes):
    stays = episodes.groupby("hospitalization_id").agg(
        imv_hours=("imv_hours", "sum"), hours_to_imv=("hours_to_imv", "min"), died=("died", "max")
    )
    stays["duration_band"] = pd.cut(stays["imv_hours"], [-1, 24, 96, float("inf")], labels=BANDS)
    by_band = (
        stays.groupby("duration_band", observed=False)
        .agg(
            n_hospitalizations=("died", "size"),
            n_died=("died", "sum"),
            median_imv_hours=("imv_hours", "median"),
            n_with_hours_to_imv=("hours_to_imv", "count"),  # the stays behind the next median
            median_hours_to_imv=("hours_to_imv", "median"),
        )
        .reset_index()
        .astype({"duration_band": str, "n_died": int})
    )
    by_band.insert(3, "pct_died", 100 * by_band["n_died"] / by_band["n_hospitalizations"])
    summary = pd.DataFrame(
        {
            "metric": [
                "hospitalizations",
                "hospitalizations_with_imv",
                "imv_episodes",
                "died_in_hospital",
            ],
            "n": [
                hosp["hospitalization_id"].nunique(),
                len(stays),
                len(episodes),
                int(stays["died"].sum()),
            ],
        }
    )
    return {
        "imv_summary": Table(summary, counts=["n"]),
        "imv_by_duration": Table(
            by_band.round(1),
            counts=["n_hospitalizations", "n_died", "n_with_hours_to_imv"],
            derived={
                "pct_died": ["n_hospitalizations", "n_died"],
                "median_imv_hours": ["n_hospitalizations"],
                "median_hours_to_imv": ["n_with_hours_to_imv"],
            },
        ),
    }


def check_imv_rows_outside_stay(hosp, resp):
    imv = resp[is_imv(resp)]
    return imv.loc[outside_stay(hosp, imv), "hospitalization_id"].nunique()


def check_stays_missing_discharge_time(hosp, resp):
    return hosp["discharge_dttm"].isna().sum()


def check_imv_stays_in_line_only(hosp, resp):
    imv = resp[is_imv(resp)]
    return imv.assign(in_line=in_line(imv)).groupby("hospitalization_id")["in_line"].all().sum()


def checks(hosp, resp):
    """One count of stays per doubt, on the tables as this script uses them. Zero means handled."""
    n = {name: int(globals()[f"check_{name}"](hosp, resp)) for name in DOUBTS}
    return Table(pd.DataFrame({"check": list(n), "n": list(n.values())}), counts=["n"])


def run(config):
    hosp, resp = load_tables(config)
    episodes = build_episodes(hosp, resp)
    return {**summarize(hosp, episodes), "checks": checks(hosp, resp)}
