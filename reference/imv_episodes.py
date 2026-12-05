"""IMV episodes, their duration, and in-hospital mortality by duration band (TASK.md).

Reference copy of what the agent writes. It passes on the demo data and on the stand-in site.
Each change from the first draft (imv_episodes_v1.py) answers a line of the "what changes on real
data" checklist in icu_project/CLAUDE.md, and is marked with a comment below.
"""

import warnings
from pathlib import Path

import pandas as pd
from clifpy import normalize_category_value, process_resp_support_waterfall
from utils.release import Table

TABLES = ("hospitalization", "respiratory_support")
BANDS = ["<24 h", "24 to 96 h", ">96 h"]
HOSP_COLUMNS = ["hospitalization_id", "admission_dttm", "discharge_dttm", "discharge_category"]
WINDOW_GRACE = pd.Timedelta(hours=24)  # charting runs a few hours past the discharge timestamp


class DuplicateHospitalizationError(Exception):
    """hospitalization_id is not unique after exact duplicates are dropped."""


def load_table(config, table, columns=None):
    path = Path(config["data_directory"]) / f"clif_{table}.{config['filetype']}"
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
    # Rows filed under the wrong encounter: keep those near the admission window. A missing
    # bound leaves that side open.
    window = ["admission_dttm", "discharge_dttm"]
    resp = resp.merge(hosp[["hospitalization_id", *window]], on="hospitalization_id")
    after = resp["recorded_dttm"] >= resp["admission_dttm"] - WINDOW_GRACE
    before = resp["recorded_dttm"] <= resp["discharge_dttm"] + WINDOW_GRACE
    inside = (after | resp["admission_dttm"].isna()) & (before | resp["discharge_dttm"].isna())
    return hosp, resp[inside].drop(columns=window)


def build_episodes(hosp, resp):
    """One row per IMV episode: a run of consecutive IMV rows inside one hospitalization."""
    # Mixed-case or padded categories: compare on the normalized value, never the raw string.
    resp = resp.assign(device_category=resp["device_category"].str.strip())
    is_imv = resp["device_category"].map(normalize_category_value) == "imv"
    vented = resp.loc[is_imv, "hospitalization_id"].unique()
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
        "imv_summary": Table(summary, counts=["n"], partition=False),
        "imv_by_duration": Table(
            by_band.round(1),
            counts=["n_hospitalizations", "n_died"],
            derived={
                "pct_died": ["n_hospitalizations", "n_died"],
                "median_imv_hours": ["n_hospitalizations"],
                "median_hours_to_imv": ["n_hospitalizations"],
            },
        ),
    }


def run(config):
    hosp, resp = load_tables(config)
    episodes = build_episodes(hosp, resp)
    return summarize(hosp, episodes)
