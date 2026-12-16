"""The release gate: the only way a result table gets into the return bundle.

Five rules, and the gate fails closed. A table that breaks one is left out of the bundle, and the
manifest names the rule, never the contents.

  1. No identifiers   No column named like an ID, a date, a timestamp or a free-text name, no
                      datetime column, and no label that looks like a date, a time or a long
                      number.
  2. Counts declared  Every table names its count columns, and every other number as derived from
                      named counts. A whole-number column that is not a count is refused, and so
                      is a label that holds a number, such as "3 (15%)".
  3. Small counts     A count from 1 to min_cell - 1 becomes `<min_cell`, and every value derived
                      from it in that row is blanked.
  4. No extremes      Minimum, maximum and range are refused, as a column or as a row's label:
                      each is one person's value.
  5. Size cap         Over 200 rows is refused: a table that long is usually row-level data.

This is a teaching gate. It checks one table at a time, so it does not stop a hidden cell being
worked out by subtraction across rows or tables. A site adds its own output checking on top.
"""

import re
from dataclasses import dataclass, field

import pandas as pd
from pandas.api import types

MAX_ROWS = 200
_NAME = re.compile(r"[A-Za-z_]+")  # no digits: a pivot can turn identifiers into column names
IDENTIFYING = re.compile(
    r"(^|_)(id|ids|mrn|csn|ssn|dttm|date|datetime|time|timestamp|dob|zip|zipcode|name)(_|$)",
    re.IGNORECASE,
)
_EXTREME = re.compile(r"(?:^|_)(?:min|max|minimum|maximum|range)(?:_|$)", re.IGNORECASE)
DATE = re.compile(
    r"(?i)\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}:\d{2}"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{2,4}"
)
_DATE_OR_ID = re.compile(DATE.pattern + r"|\d{5,}")
_EXTREME_LABEL = re.compile(
    r"(?i)\b(?:min|max|minimum|maximum|range|youngest|oldest|lowest|highest|smallest|largest)\b"
)
_NUMBER_AS_LABEL = re.compile(r"^\s*\d+(?:\.\d+)?\s*$|\d\s*\(|\d\s*%")  # "3", "3 (15%)", "15%"


class Rejected(Exception):
    """A table broke a rule. The message is the rule's fixed name, never anything from the data."""


@dataclass
class Table:
    """A result table and what the gate needs to know about it.

    counts   the count columns. Required.
    derived  {column: [count columns it is computed from]}. A derived value is blanked when any of
             those counts is hidden. Every number that is not a count is listed here. Name the
             count of rows that went into the value, not the size of its group: a median over
             one non-missing value is that person's value.
    """

    df: pd.DataFrame
    counts: list[str]
    derived: dict[str, list[str]] = field(default_factory=dict)


def suppress(n, min_cell):
    """The releasable form of one count: the number, or `<min_cell`."""
    return f"<{min_cell}" if 0 < n < min_cell else int(n)


def release_table(table, min_cell):
    """Apply the five rules to one Table. Return (table of strings, cells hidden) or raise."""
    if not isinstance(table, Table) or not isinstance(table.derived, dict) or not table.counts:
        raise Rejected("count or derived column not declared")
    df, counts, derived = table.df.reset_index(drop=True), list(table.counts), table.derived
    if len(df) > MAX_ROWS:
        raise Rejected("over 200 rows")
    for col, sources in derived.items():
        if col not in df or col in counts or not sources or set(sources) - set(counts):
            raise Rejected("count or derived column not declared")
    if set(counts) - set(df.columns):
        raise Rejected("count or derived column not declared")

    for col in df.columns:
        values, numeric = df[col], types.is_numeric_dtype(df[col])
        whole = types.is_integer_dtype(values) or types.is_bool_dtype(values)
        if not _NAME.fullmatch(str(col)) or IDENTIFYING.search(str(col)):
            raise Rejected("identifier or timestamp")
        if types.is_datetime64_any_dtype(values) or types.is_timedelta64_dtype(values):
            raise Rejected("identifier or timestamp")
        labels = values.dropna().astype(str) if not numeric else pd.Series([], dtype=str)
        if labels.str.contains(_DATE_OR_ID).any():
            raise Rejected("identifier or timestamp")
        if labels.str.contains(_EXTREME_LABEL).any():
            raise Rejected("minimum or maximum")
        if labels.str.contains(_NUMBER_AS_LABEL).any():
            raise Rejected("count or derived column not declared")
        if _EXTREME.search(str(col)):
            raise Rejected("minimum or maximum")
        if col in counts:
            ok = numeric and not types.is_bool_dtype(values) and values.notna().all()
            if not ok or (values % 1 != 0).any() or (values < 0).any():
                raise Rejected("count or derived column not declared")
        elif whole or (numeric and col not in derived):  # a count in disguise, or undeclared
            raise Rejected("count or derived column not declared")

    hidden = {c: (df[c] > 0) & (df[c] < min_cell) for c in counts}
    out = pd.DataFrame(index=df.index)
    for col in df.columns:
        if col in counts:
            out[col] = df[col].map(lambda n: suppress(n, min_cell)).astype(str)
            continue
        out[col] = df[col].map(lambda v: "" if pd.isna(v) else str(v))
        if col in derived:
            blank = pd.concat([hidden[c] for c in derived[col]], axis=1).any(axis=1)
            out.loc[blank, col] = ""
    return out, int(sum(h.sum() for h in hidden.values()))
