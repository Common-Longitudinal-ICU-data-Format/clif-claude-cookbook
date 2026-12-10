"""The release gate: the only way a file gets into the return bundle.

Seven rules, and the gate fails closed. A table that breaks a rule is left out of the bundle and
named in the manifest by rule number only, never by its contents.

  1. File types      CSV (from a Table) and JSON (from a dict) only.
  2. No identifiers  No column named like an ID, MRN, date, timestamp, ZIP or raw `*_name`, and no
                     label that looks like a date, a time or a long number.
  3. Declared        Every table declares its count columns, and every other number as derived
                     from named counts. An undeclared number, or a whole-number column that is
                     not a count, is rejected.
  4. Suppression     A count from 1 to min_cell - 1 becomes `<min_cell`, and every value derived
                     from it in that row is blanked.
  5. No extremes     Minimum, maximum and range columns are never released.
  6. Complementary   If a count column, or a row of three or more counts, has exactly one hidden
                     cell, the next-smallest cell is hidden too, so the first cannot be found by
                     subtraction from a total. Repeated until no column or row has one.
  7. Size cap        Over 200 rows is rejected: a table that long is usually row-level data.

The threshold and the zero rule are site policy, set once in config/policy.json. Adapted from the
release check on the clifkit branch of AartikSarma/clif-cloud-env.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

POLICY = json.loads((Path(__file__).resolve().parents[1] / "config" / "policy.json").read_text())
MAX_ROWS = 200
RULES = {
    1: "file type",
    2: "identifier or timestamp",
    3: "count or derived column not declared",
    4: "small count not suppressed",
    5: "minimum or maximum",
    6: "complementary suppression not possible",
    7: "over 200 rows",
}

_FILE = re.compile(r"(results/)?[a-z][a-z_]*\.(csv|json)")  # no digits: a name can carry a count
_NAME = re.compile(r"[A-Za-z_]+")  # no digits: a pivot can turn identifiers into column names
_IDENTIFYING = re.compile(
    r"(^|_)(id|ids|pid|mrn|csn|ssn|dttm|date|datetime|time|timestamp|dob|zip|zipcode|name"
    r"|(patient|subject|person|encounter|hospitalization|visit)ids?)(_|$)",
    re.IGNORECASE,
)
_EXTREME = re.compile(r"(?:^|_)(?:min|max|minimum|maximum|range)(?:_|$)", re.IGNORECASE)
_DATE = re.compile(
    r"(?i)\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}:\d{2}"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{2,4}"
)
_DATE_OR_ID = re.compile(_DATE.pattern + r"|\d{5,}")


class Rejected(Exception):
    """A file broke a gate rule. Carries the rule number and its fixed name, never data."""

    def __init__(self, rule):
        super().__init__(f"rule {rule}: {RULES[rule]}")
        self.rule = rule


@dataclass
class Table:
    """A result table and what the gate needs to know about it.

    counts     the count columns. Required.
    derived    {column: [count columns it is computed from]}. A derived value is blanked when any
               of those counts is hidden. Every number that is not a count is listed here.
    partition  True when the rows split one population, so a hidden cell could be found by
               subtraction. False for a list of independent metrics.
    """

    df: pd.DataFrame
    counts: list[str]
    derived: dict[str, list[str]] = field(default_factory=dict)
    partition: bool = True


def suppress(n, min_cell=None, suppress_zeros=None):
    """The releasable form of one count: the number, or `<min_cell`."""
    min_cell = POLICY["min_cell"] if min_cell is None else min_cell
    suppress_zeros = POLICY["suppress_zeros"] if suppress_zeros is None else suppress_zeros
    hidden = n < min_cell and (n > 0 or suppress_zeros)
    return f"<{min_cell}" if hidden else int(n)


def _check_shape(df):
    """Rules 7, 2 and 5: checks that need no knowledge of which columns are counts."""
    if len(df) > MAX_ROWS:
        raise Rejected(7)
    for col in map(str, df.columns):
        if not _NAME.fullmatch(col) or _IDENTIFYING.search(col):
            raise Rejected(2)
        if _EXTREME.search(col):
            raise Rejected(5)
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]) or pd.api.types.is_timedelta64_dtype(
            df[col]
        ):
            raise Rejected(2)
        labels = df[col].dropna().astype(str)
        if not pd.api.types.is_numeric_dtype(df[col]) and labels.str.contains(_DATE_OR_ID).any():
            raise Rejected(2)


def release_table(table, min_cell=None, suppress_zeros=None):
    """Apply rules 2 to 7 to one table. Return (table of strings, cells hidden) or raise."""
    df, counts = table.df.reset_index(drop=True), list(table.counts)
    _check_shape(df)
    if not counts or any(c not in df.columns for c in counts):
        raise Rejected(3)
    for c in counts:
        if (
            not pd.api.types.is_numeric_dtype(df[c])
            or df[c].isna().any()
            or (df[c] % 1 != 0).any()
            or (df[c] < 0).any()
        ):
            raise Rejected(3)
    derived = table.derived if isinstance(table.derived, dict) else {None: None}
    for col, sources in derived.items():
        if col not in df.columns or col in counts or not isinstance(sources, list | tuple):
            raise Rejected(3)
        if not sources or set(sources) - set(counts):
            raise Rejected(3)
    for col in df.columns:  # a whole number that is not a count, or any undeclared number
        if col in counts:
            continue
        whole = pd.api.types.is_integer_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col])
        if whole or (col not in derived and pd.api.types.is_numeric_dtype(df[col])):
            raise Rejected(3)

    shown = {
        c: df[c].map(lambda n: suppress(n, min_cell, suppress_zeros)).astype(object) for c in counts
    }
    hidden = {c: shown[c].map(lambda v: isinstance(v, str)).astype(bool) for c in counts}

    def complement(c, i):
        shown[c][i], hidden[c][i] = "suppressed", True

    changed = True
    while changed:  # hiding one cell can leave another line with a single hidden cell
        changed = False
        if table.partition and len(df) > 1:
            for c in counts:
                if hidden[c].sum() == 1:
                    cover = df.loc[~hidden[c] & (df[c] > 0), c]
                    if cover.empty:
                        raise Rejected(6)
                    complement(c, cover.idxmin())
                    changed = True
        if len(counts) > 2:  # the same along a row: n - n_alive would give n_died away
            for i in df.index:
                if sum(hidden[c][i] for c in counts) == 1:
                    cover = df.loc[i, [c for c in counts if not hidden[c][i]]].astype(float)
                    cover = cover[cover > 0]
                    if cover.empty:
                        raise Rejected(6)
                    complement(cover.idxmin(), i)
                    changed = True

    out = pd.DataFrame(index=df.index)
    for col in df.columns:
        if col in counts:
            out[col] = shown[col].astype(str)
            continue
        out[col] = df[col].map(lambda v: "" if pd.isna(v) else str(v))
        if col in derived:
            blank = pd.concat([hidden[c] for c in derived[col]], axis=1).any(axis=1)
            out.loc[blank, col] = ""
    return out, int(sum(h.sum() for h in hidden.values()))


def _check_json(obj):
    """Rule 2 for JSON: no key or string anywhere in it may look like a date or a time."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            _check_json(str(key))
            _check_json(value)
    elif isinstance(obj, list):
        for value in obj:
            _check_json(value)
    elif isinstance(obj, str) and _DATE.search(obj):
        raise Rejected(2)


def release(bundle, name, content, min_cell=None, suppress_zeros=None):
    """Put one file through the gate and into the bundle. Return its manifest record."""
    if not isinstance(name, str) or not _FILE.fullmatch(name):  # a name can carry text or a path
        return {"file": "(invalid name)", "status": "rejected", "rule": 1, "reason": RULES[1]}
    path = Path(bundle) / name
    try:
        if name.endswith(".csv") and isinstance(content, Table):
            out, n_hidden = release_table(content, min_cell, suppress_zeros)
            text = out.to_csv(index=False, lineterminator="\n")
            extra = {"counts": list(content.counts), "cells_suppressed": n_hidden}
        elif name.endswith(".json") and isinstance(content, dict):
            _check_json(content)
            text, extra = json.dumps(content, indent=2) + "\n", {}
        else:
            raise Rejected(1)
    except Rejected as r:
        return {"file": name, "status": "rejected", "rule": r.rule, "reason": RULES[r.rule]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())  # the bytes that were hashed, on every OS
    digest = hashlib.sha256(text.encode()).hexdigest()
    return {"file": name, "status": "released", "sha256": digest, **extra}


def verify_bundle(bundle, min_cell=None):
    """Re-check a bundle on arrival, from its files alone. Return {file: "ok" or the problem}."""
    bundle = Path(bundle)
    min_cell = POLICY["min_cell"] if min_cell is None else min_cell
    manifest = json.loads((bundle / "manifest.json").read_text())
    listed = {f["file"]: f for f in manifest["files"] if f["status"] == "released"}
    verdict = {}
    for path in sorted(p for p in bundle.rglob("*") if p.is_file()):
        name = path.relative_to(bundle).as_posix()
        try:
            if path.suffix not in (".csv", ".json"):
                raise Rejected(1)
            if name != "manifest.json":
                if name not in listed:
                    verdict[name] = "not in manifest"
                    continue
                if hashlib.sha256(path.read_bytes()).hexdigest() != listed[name]["sha256"]:
                    verdict[name] = "checksum mismatch"
                    continue
            if path.suffix == ".json":
                _check_json(json.loads(path.read_text()))
            else:
                df, counts = pd.read_csv(path), listed[name]["counts"]
                _check_shape(df.assign(**{c: 0 for c in counts}))
                small = {str(n) for n in range(1, min_cell)}
                if df[counts].astype(str).isin(small).any().any():
                    raise Rejected(4)
            verdict[name] = "ok"
        except Rejected as r:
            verdict[name] = f"rule {r.rule}: {RULES[r.rule]}"
    return verdict
