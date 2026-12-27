"""Black-box UI checks using Streamlit's built-in test harness."""

import json
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from metrics import ask, metrics

ROOT = Path(__file__).resolve().parent
d = pd.read_parquet(ROOT / "results/orders.parquet")
at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=35).run()


def healthy():
    assert not at.exception, at.exception


def validate_drill(data):
    healthy()
    total = at.dataframe[0].value
    assert total.Orders.sum() == len(data)
    assert abs(total["Total CM"].sum() - data.cm.sum()) < 0.2
    assert abs(total.GMV.sum() - data.gmv.sum()) < 0.2


def choose(key, option):
    widget = at.selectbox(key=key)
    widget.select(option).run()
    healthy()


night = d[d.band == "Night"]
validate_drill(night)
assert round(metrics(night)["Repeat %"], 4) == 85.7159
choose("city", "Hyderabad")
choose("week", "W12 · 19 Oct")
choose("arm", "Free delivery")
selection = d[(d.city == "Hyderabad") & (d.wk == 12) & (d.arm == "free_delivery")]
validate_drill(selection[selection.band == "Night"])
choose("band", "Day · 04–24")
validate_drill(selection[selection.band == "Day"])
choose("band", "All hours")
choose("store", "SHYD01")
choose("detail", "Hour of day")
validate_drill(selection[selection.store_id == "SHYD01"])
choose("city", "Mumbai")
assert at.selectbox(key="store").value == "All stores"
at.button[0].click().run()
validate_drill(night)
for page in at.radio[0].options:
    at.radio[0].set_value(page).run()
    healthy()
    if page == "Unit economics":
        at.slider[0].set_value(56).run()
        healthy()
    if page == "Ask the data":
        at.chat_input[0].set_value("Worst night margin by city").run()
        healthy()
        assert "Hyderabad" in at.session_state["history"][-1][1]
print("PASS seven views, four filters, drill-down, store reset, calculator and chat")
args = [
    d,
    json.loads((ROOT / "results/answers.json").read_text(encoding="utf8")),
    pd.read_csv(ROOT / "results/forecast.csv"),
    pd.read_csv(ROOT / "results/effects.csv"),
]
for prompt, expected in [
    ("Q12", "0.746706"),
    ("night lift", "14.8550%"),
    ("Night repeat", "85.72%"),
    ("Net GMV by city", "32,123,771.74"),
    ("Hyderabad night orders", "5,061"),
    ("night forecast", "14,152"),
    ("AOV W02", "Choose one week"),
    ("unknown topic", "Try"),
]:
    assert expected in ask(prompt, *args), prompt
print("PASS eight assistant checks")
