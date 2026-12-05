"""IMV episodes, their duration, and in-hospital mortality by duration band (TASK.md).

FIRST DRAFT. Written against the demo data, where it passes. It reads the files directly and
compares raw category strings, so it breaks on the stand-in site. It is kept so the notebook can
replay the failed site run without an API key. The fixed version is imv_episodes.py. The notebook
copies one or the other to icu_project/code/imv_episodes.py.
"""

import warnings
from pathlib import Path

import pandas as pd
from clifpy import process_resp_support_waterfall
from utils.release import Table

TABLES = ("hospitalization", "respiratory_support")
BANDS = ["<24 h", "24 to 96 h", ">96 h"]
HOSP_COLUMNS = ["hospitalization_id", "admission_dttm", "discharge_dttm", "discharge_category"]


def load_tables(config):
    folder = Path(config["data_directory"])
    hosp = pd.read_parquet(folder / "clif_hospitalization.parquet", columns=HOSP_COLUMNS)
    resp = pd.read_parquet(folder / "clif_respiratory_support.parquet")
    return hosp, resp


def build_episodes(hosp, resp):
    """One row per IMV episode: a run of consecutive IMV rows inside one hospitalization."""
    vented = resp.loc[resp["device_category"] == "IMV", "hospitalization_id"].unique()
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
    episodes["died"] = episodes["discharge_category"] == "Expired"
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
