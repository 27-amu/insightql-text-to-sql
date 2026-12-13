"""Streamlit front end. Talks to the FastAPI service at API_URL."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import requests
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui.render import example_buttons, render_result  # noqa: E402

API_URL = os.environ.get("API_URL", "http://localhost:8000")

st.set_page_config(page_title="InsightQL", page_icon="📊", layout="wide")
st.title("📊 InsightQL")
st.caption("Ask a business question in plain English. Answers come from SQL run on the live database.")

with st.sidebar:
    example_buttons()
    summarize = st.toggle("Write an AI summary", value=True)

question = st.text_input("Your question", key="question", placeholder="e.g. Revenue by category this year")
if st.button("Ask", type="primary") and question:
    with st.spinner("Retrieving schema context, writing SQL and running it..."):
        try:
            r = requests.post(f"{API_URL}/query", json={"question": question, "summarize": summarize}, timeout=300)
            r.raise_for_status()
        except requests.RequestException as e:
            st.error(f"API error: {e}")
            st.stop()
    render_result(r.json())
