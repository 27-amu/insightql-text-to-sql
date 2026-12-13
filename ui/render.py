"""Shared result rendering for the API-backed UI (ui/app.py) and the hosted demo (streamlit_app.py)."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

EXAMPLES = [
    "What is the monthly revenue trend for the last 12 months?",
    "Top 10 products by gross margin this year",
    "Return rate by category",
    "Which states have the highest average order value?",
    "How many new customers signed up each month by segment?",
    "Revenue by channel last month",
]


def example_buttons() -> None:
    st.subheader("Try asking")
    for q in EXAMPLES:
        if st.button(q, width="stretch"):
            st.session_state.question = q


def render_result(res: dict) -> None:
    if res.get("error"):
        st.error(f"Could not answer after {res['attempts']} attempt(s): {res['error']}")
        if res.get("sql"):
            st.code(res["sql"], language="sql")
        return

    df = pd.DataFrame(res["rows"], columns=res["columns"])
    if res.get("summary"):
        st.info(res["summary"])

    chart = res.get("chart", {})
    if chart.get("type") == "metric":
        cols = st.columns(len(chart["y"]))
        for col, name in zip(cols, chart["y"], strict=True):
            col.metric(name.replace("_", " ").title(), f"{df[name].iloc[0]:,.2f}")
    elif chart.get("type") == "line":
        st.plotly_chart(px.line(df, x=chart["x"], y=chart["y"], color=chart.get("color"), markers=True),
                        width="stretch")
    elif chart.get("type") == "bar":
        st.plotly_chart(px.bar(df, x=chart["x"], y=chart["y"], color=chart.get("color")), width="stretch")

    st.dataframe(df, width="stretch", hide_index=True)
    st.download_button("Download CSV", df.to_csv(index=False), "result.csv", "text/csv")

    with st.expander("Generated SQL and retrieval details"):
        st.code(res["sql"], language="sql")
        st.write(f"Tables retrieved: {', '.join(res['tables_used'])}")
        st.write(f"Attempts: {res['attempts']} · Timings (ms): {res['timings_ms']}")
