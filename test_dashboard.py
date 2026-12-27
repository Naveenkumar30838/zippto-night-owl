"""Black-box UI checks using Streamlit's built-in test harness."""

import json
from datetime import date, timedelta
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
    tolerance = 0.005 * len(total) + 1e-6  # Each displayed row is rounded to paise.
    assert abs(total["Total CM"].sum() - data.cm.sum()) <= tolerance
    assert abs(total.GMV.sum() - data.gmv.sum()) <= tolerance


def choose(key, option):
    widget = at.selectbox(key=key)
    widget.select(option).run()
    healthy()


def reset_overview():
    at.button[0].click().run()
    validate_drill(night)
    # A correct server result can coexist with stale labels in an open browser.
    # Check the actual Streamlit message sent to each dropdown on reset.
    assert len(at.selectbox) == 7
    for control in at.selectbox:
        assert control.value == control.options[0], control.key
        assert control.proto.set_value, f"Missing browser reset for {control.key}"
        assert control.proto.raw_value == control.options[0], control.key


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
choose("trend", "GMV")
choose("store", "SMUM06")
reset_overview()
for level in at.selectbox(key="detail").options:
    choose("detail", level)
    validate_drill(night)
for k in at.selectbox(key="trend").options:
    choose("trend", k)
    healthy()
for i in range(8):
    start = date(2026, 9, 28) + timedelta(days=7 * i)
    choose("week", f"W{i + 9:02} · {start:%d %b}")
    validate_drill(night[night.wk == 9 + i])
choose("band", "Day · 04–24")
choose("store", "SMUM06")
choose("band", "Night · 00–04")
assert at.selectbox(key="store").value == "All stores"
validate_drill(night[night.wk == 16])
reset_overview()
print("PASS reset synchronizes all seven browser dropdowns and the night totals")
print("PASS all seven breakdowns, twelve trend choices, eight weeks, and ineligible-store reset")
for page in at.radio[0].options:
    at.radio[0].set_value(page).run()
    healthy()
    if page == "Unit economics":
        for city in at.selectbox[0].options:
            for band in at.selectbox[1].options:
                at.selectbox[0].select(city)
                at.selectbox[1].select(band).run()
                healthy()
        for orders, cost in [(1, 3500), (85, 1000)]:
            at.slider[0].set_value(orders)
            at.slider[1].set_value(cost).run()
            healthy()
            assert at.metric[0].value.startswith("−") == (orders == 1)
    if page == "Ask the data":
        at.chat_input[0].set_value("Worst night margin by city").run()
        healthy()
        assert "Hyderabad" in at.session_state["history"][-1][1]
        for example in at.button[:-1]:
            example.click().run()
            healthy()
        at.button[-1].click().run()
        assert not at.session_state["history"]
print("PASS seven views, four filters, drill-down, store reset, calculator and chat")
args = [
    d,
    json.loads((ROOT / "results/answers.json").read_text(encoding="utf8")),
    pd.read_csv(ROOT / "results/forecast.csv"),
    pd.read_csv(ROOT / "results/effects.csv"),
    json.loads((ROOT / "results/quality.json").read_text()),
]
examples = [
    ("Q12", "0.746706"),
    ("night lift", "14.8550%"),
    ("Night repeat", "85.72%"),
    ("Net GMV by city", "32,123,771.74"),
    ("Hyderabad night orders", "5,061"),
    ("night forecast", "14,152"),
    ("AOV W02", "Choose one week"),
    ("unknown topic", "Try"),
    ("How many refunds?", "5,677"),
    ("What % of orders are night orders?", "16.8904%"),
    ("How many raw rows?", "340,249"),
    ("Night orders in Delhi", "Available cities"),
    ("AOV in Pune", "Available cities"),
    ("Night orders before launch", "W09–16 only"),
    ("Orders for W9–12", "Choose one week"),
    ("AOV W09 and W10", "Choose one week"),
    ("Mumbai break-even", "47.9 required"),
    ("night share by city", "Bengaluru — 17.14%"),
    ("margin by city day vs night", "Hyderabad / Night — −₹52.14"),
    ("Orders by group", "Control"),
    ("night margin SBEN04", "no delivered orders"),
    ("on-time by city", "Hyderabad"),
    ("Day order lift", "0.0326"),
    ("night conversion", "0.3531"),
    ("night experiment CM per order", "-24.5987"),
    ("what is the net GMV in Bombay", "29,164,027.49"),
    ("orders by week and city and group", "narrow"),
    ("forecast in Mumbai", "all cities"),
    ("AOV in October", "Overview"),
    ("GMV W16 SMUM05", "SMUM05"),
    ("orders SXYZ99", "store ID"),
    ("Which city has the worst refund rate at night?", "Refund %"),
]
for prompt, expected in examples:
    assert expected in ask(prompt, *args), prompt
for i, a in enumerate(args[1], 1):
    assert a["sql"] in ask(f"Q{i}", *args)
trend = ask("control orders by week", *args)
assert [v.split(" — ")[0] for v in trend.splitlines()[1:]] == [f"W{i:02}" for i in range(9, 17)]
print(f"PASS {len(examples) + 13} assistant checks including SQL, weekly order and unsupported filters")
