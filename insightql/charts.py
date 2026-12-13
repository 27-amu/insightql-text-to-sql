"""Pick a sensible chart for a query result, without asking the LLM."""
from __future__ import annotations

import pandas as pd


def suggest_chart(df: pd.DataFrame) -> dict:
    """Return {"type": "line"|"bar"|"metric"|"table", "x", "y", "color"}."""
    if df.empty:
        return {"type": "table"}
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not c.lower().endswith("_id")]
    dates = [c for c in df.columns if _is_datelike(df[c])]
    categorical = [c for c in df.columns if c not in numeric and c not in dates]

    if len(df) == 1 and len(numeric) >= 1 and not categorical and not dates:
        return {"type": "metric", "y": numeric}
    if dates and numeric:
        color = categorical[0] if categorical and df[categorical[0]].nunique() <= 12 else None
        return {"type": "line", "x": dates[0], "y": numeric[0], "color": color}
    if categorical and numeric and len(df) <= 50:
        color = categorical[1] if len(categorical) > 1 and df[categorical[1]].nunique() <= 12 else None
        return {"type": "bar", "x": categorical[0], "y": numeric[0], "color": color}
    return {"type": "table"}


def _is_datelike(s: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(s):
        return True
    if s.dtype == object and len(s.dropna()):
        import datetime as dt

        return isinstance(s.dropna().iloc[0], dt.date | dt.datetime)
    return False
