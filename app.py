"""Streamlit entry point. Only reads repository artifacts, never the raw files."""

import itertools
import json
from base64 import b64encode
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from metrics import ARMS, CITIES, ask, fmt, grouped, metrics, money, subset

ROOT = Path(__file__).resolve().parent
R = ROOT / "results"
REPORT = ROOT / "output/pdf/night-owl.pdf"
TEAL, RED, BLUE, NAVY = "#0A8576", "#C34C35", "#426ACA", "#152F4A"

st.set_page_config(page_title="Night Owl · Zippto", page_icon="🌙", layout="wide")
st.html("<style>" + (ROOT / "design.css").read_text(encoding="utf8") + "</style>")


@st.cache_resource(show_spinner=False, max_entries=1)
def cached_orders(modified):
    # The shared launch extract is read-only. Each view computes its own aggregates.
    fields = [
        "city",
        "arm",
        "band",
        "store_id",
        "wk",
        "dt",
        "hr",
        "buyer",
        "on_time",
        "gmv",
        "refund",
        "cm",
        "allocated",
    ]
    frame = pd.read_parquet(R / "orders.parquet", columns=fields)
    return frame.astype(
        {
            "city": "category",
            "arm": "category",
            "band": "category",
            "store_id": "category",
            "wk": "int8",
            "hr": "int8",
            "on_time": "int8",
        }
    )


def orders():
    return cached_orders((R / "orders.parquet").stat().st_mtime_ns)


def csv(name):
    return pd.read_csv(R / (name + ".csv"))


def read(name):
    return json.loads((R / (name + ".json")).read_text(encoding="utf8"))


def illustration(svg):
    uri = b64encode(svg.encode()).decode()
    return f'<img alt="" src="data:image/svg+xml;base64,{uri}">'


def skyline():
    windows, blocks = "", ""
    heights = [34, 54, 39, 72, 46, 93, 55, 40, 78, 102, 59, 68, 41, 84, 70]
    for i, h in enumerate(heights):
        x = 24 + i * 24
        blocks += f'<rect x="{x}" y="{145 - h}" width="26" height="{h}" fill="#122f4b"/>'
        for j in range(8, h - 6, 11):
            for k in range(3):
                if (i + j + k * 3) % 5 < 2:
                    windows += f'<rect x="{x + 4 + k * 7}" y="{145 - h + j}" width="3" height="5" fill="#7AD2CC" opacity=".54"/>'
    return illustration(f"""<svg viewBox="0 0 380 145" xmlns="http://www.w3.org/2000/svg">
    <circle cx="191" cy="60" r="58" fill="#92F4D5" opacity=".08"/>
    <circle cx="191" cy="60" r="44" fill="#92F4D5" opacity=".1"/>
    <path d="M201 28A31 31 0 1 0 222 73A33 33 0 0 1 201 28" fill="#B4F8DB"/>
    <path d="M94 18l2 6 6 2-6 2-2 6-2-6-6-2 6-2zm162 9 1 4 4 1-4 1-1 4-1-4-4-1 4-1zM331 12l2 5 5 2-5 2-2 5-2-5-5-2 5-2z" fill="#DAFFF8"/>
    <path d="M0 145L0 126 36 96 75 115 126 74 170 109 233 81 320 73 380 37V145Z" fill="#37687D" opacity=".65"/>
    {blocks}{windows}<path d="M0 145Q45 109 107 129T206 126 299 111 380 115V145" fill="#0D253E"/></svg>""")


def hero(kicker, title, desc):
    st.html(
        f'<div class="hero">{skyline()}<div class="eyebrow">{kicker}</div>'
        f'<div class="headline">{title}</div><div class="desc">{desc}</div></div>'
    )


def title(main, sub=""):
    st.html(f'<div class="sectiontitle">{main}</div><div class="subtle">{sub}</div>')


def insight(text):
    st.html(f'<div class="insight">{text}</div>')


def tiles(items):
    html = "".join(
        f'<div class="tile"><div class="lab">{k}</div><div class="val" style="color:{col}">{v}</div>'
        f'<div class="hint">{note}</div></div>'
        for k, v, note, col in items
    )
    st.html(f'<div class="tiles" style="--n:{len(items)}">{html}</div>')


def plot(fig, h=265, legend=False):
    fig.update_layout(
        template="plotly_white",
        margin={"l": 2, "r": 14, "t": 18, "b": 5},
        height=h,
        font={"family": "Arial", "size": 12, "color": "#51667D"},
        showlegend=legend,
        legend={"orientation": "h", "y": 1.15, "x": 0},
        hovermode="x unified",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False, tickangle=0)
    fig.update_yaxes(gridcolor="#E8EDF2", zerolinecolor="#A0B1C3")
    st.plotly_chart(
        fig, theme=None, config={"displayModeBar": False, "scrollZoom": False}, width="stretch"
    )


def display(frame):
    st.dataframe(frame, hide_index=True, width="stretch", height="content")


def reset():
    # Assign each value explicitly so Streamlit updates the browser controls too.
    # Deleting the keys can reset the metrics while the old labels remain visible.
    st.session_state.update(
        city="All cities",
        band="Night · 00–04",
        week="All 8 weeks",
        arm="Both groups",
        store="All stores",
        detail="Store",
        trend="Orders",
    )


def filters():
    a, b, c, d, e = st.columns([1.15, 1.4, 1.24, 1.2, 0.56], vertical_alignment="bottom")
    city = a.selectbox("City", ["All cities"] + CITIES, key="city")
    band = b.selectbox("Hour band · IST", ["Night · 00–04", "Day · 04–24", "All hours"], key="band")
    dates = pd.date_range("2026-09-28", periods=8, freq="7D")
    week = c.selectbox(
        "Week", ["All 8 weeks"] + [f"W{i + 9:02} · {x:%d %b}" for i, x in enumerate(dates)], key="week"
    )
    arm = d.selectbox("Experiment group", ["Both groups"] + list(ARMS), key="arm")
    e.button("Reset", on_click=reset, width="stretch")
    return (
        city if city in CITIES else None,
        None if band == "All hours" else band.split()[0],
        int(week[1:3]) if week.startswith("W") else None,
        ARMS.get(arm),
    )


def overview():
    city, band, wk, arm = filters()
    d = subset(orders(), city, band, wk, arm)
    if d.empty:
        st.info("No deliveries for this selection. Reset to see all cities.")
        return
    m = metrics(d)
    cm = m["CM / order"]
    verb = "lose" if cm < 0 else "earn"
    label = band or "Delivered"
    hero(
        f"{city or 'All cities'} &nbsp; / &nbsp; {'W' + str(wk) if wk else 'W09 – W16'} &nbsp; / &nbsp; {(arm or 'Both groups').replace('_', ' ')}",
        f"{label} orders {verb} {money(abs(cm))} each",
        f"Each order contributes {money((d.cm + d.allocated).mean())} before store costs. "
        f"Scheduled overnight store costs add {money(d.allocated.mean())} per order in this selection.",
    )
    repeat = d.buyer.value_counts().ge(2).sum()
    tiles(
        [
            ("Orders", fmt("Orders", len(d)), f"{m['Buyers']:,} buyers", NAVY),
            ("Gross GMV", money(m["GMV"], 0), f"{m['Refund %']:.2f}% refunded", NAVY),
            ("Average order", money(m["AOV"]), "Gross basket value", NAVY),
            ("Margin / order", money(cm), f"{money(m['Total CM'], 0)} total", RED if cm < 0 else TEAL),
            ("Repeat rate", fmt("Repeat %", m["Repeat %"]), f"{repeat:,} repeat buyers", NAVY),
            (
                "On time",
                fmt("On time %", m["On time %"]),
                f"{int(d.on_time.sum()):,} within promise",
                TEAL,
            ),
        ]
    )
    left, right = st.columns([1.35, 1])
    with left, st.container(border=True):
        dim = "dt" if wk else "wk"
        time = grouped(d, dim, "Period")
        t1, t2 = st.columns([1.1, 1])
        with t1:
            title("Daily trend" if wk else "Weekly trend", "Delivered orders only")
        metric = t2.selectbox("Trend metric", list(m), label_visibility="collapsed", key="trend")
        x = [v.strftime("%d %b") if wk else f"W{int(v):02}" for v in time.Period]
        vals = time[metric]
        fig = go.Figure(
            go.Scatter(
                x=x,
                y=vals,
                mode="lines+markers",
                line={"width": 3, "color": TEAL},
                marker={"size": 8, "color": TEAL, "line": {"width": 1.6, "color": "white"}},
                name=metric,
                text=[fmt(metric, v) for v in vals],
                hovertemplate="%{text}<extra></extra>",
            )
        )
        diff = max(vals.max() - vals.min(), abs(vals.mean()) * 0.035, 0.01)
        fig.update_yaxes(
            range=[vals.min() - diff * 0.2, vals.max() + diff * 0.25],
            tickformat=",.2f" if metric != "Orders" else ",d",
        )
        plot(fig, 226)
        st.caption(
            f"{x[0]}   {fmt(metric, vals.iloc[0])}     →     {x[-1]}   {fmt(metric, vals.iloc[-1])}"
        )
    with right, st.container(border=True):
        by = "store_id" if city else "city"
        title(
            "Contribution by " + ("store" if city else "city"),
            "INR per order · ranked from highest to lowest",
        )
        ranked = grouped(d, by, "Name").sort_values("CM / order", ascending=False)
        limit = max(0.01, ranked["CM / order"].abs().max())
        html = ""
        for _, row in ranked.iterrows():
            val = row["CM / order"]
            col = RED if val < 0 else TEAL
            html += f"""<div class="ranking"><div class="rankname"><span>{row.Name}
            <small>{row.Orders:,.0f} orders</small></span><span style="color:{col}">{money(val)}</span>
            </div><div class="rankline"><div style="background:{col};width:{abs(val) / limit * 100}%"></div></div></div>"""
        st.html(html)
        st.caption(
            "Bar length shows absolute margin. "
            + ("Change city to compare stores." if city else "Select a city above to see stores.")
        )
    with st.container(border=True):
        title(
            "Drill down",
            "Use the city filter above to narrow the store list. Repeat is recalculated within each row.",
        )
        x, y = st.columns(2)
        store = x.selectbox("Store", ["All stores"] + sorted(d.store_id.unique()), key="store")
        dimensions = {
            "Store": "store_id",
            "Hour of day": "hr",
            "Date": "dt",
            "Week": "wk",
            "City": "city",
            "Experiment group": "arm",
            "Hour band": "band",
        }
        level = y.selectbox("Break down by", list(dimensions), key="detail")
        col = dimensions[level]
        drill = subset(d, store=None if store == "All stores" else store)
        if drill.empty:
            st.info("No deliveries for this store. Choose All stores or reset the filters.")
            return
        rows = grouped(drill, col, level)
        if store != "All stores":
            sm = metrics(drill)
            st.caption(
                f"{store} · {len(drill):,} orders · {money(sm['GMV'])} GMV · {money(sm['CM / order'])} per delivery · {sm['Repeat %']:.2f}% repeat. The cards above cover all filtered stores."
            )
        if col == "hr":
            rows[level] = rows[level].map(lambda h: f"{h:02}:00")
        if col == "dt":
            rows[level] = rows[level].dt.strftime("%d %b")
        st.dataframe(
            rows.round(2), width="stretch", hide_index=True, height=min(365, 39 + 35 * len(rows))
        )
        st.download_button(
            "Download breakdown",
            rows.to_csv(index=False, float_format="%.4f"),
            f"{city or 'all'}-{band or 'both'}-W{wk or '09-16'}-{arm or 'both'}-{store.replace(' ', '_')}-{col}.csv",
            "text/csv",
        )
        st.caption(
            "Order values and margins are INR. Each delivery carries its original share of that store-night's cost. Filtering never reallocates the full cost to a single arm. Repeat means at least two deliveries among buyers in the selected slice."
        )


def economics():
    e = csv("economics")
    quality = read("quality")
    hero(
        "Unit economics  /  W09 – W16",
        "Every city lost money at night",
        "Fees and discounts explain part of the gap. Store costs alone exceed the contribution left after riders and packaging.",
    )
    a, b = st.columns([1.3, 1])
    with a, st.container(border=True):
        title(
            "Contribution per delivery", "Select a market and hour band to trace the cost calculation."
        )
        c1, c2 = st.columns(2)
        city = c1.selectbox("Market", ["All"] + CITIES)
        band = c2.selectbox("Period", ["Night", "Day"])
        r = e[e.city.eq(city) & e.band.eq(band)].iloc[0]
        fig = go.Figure(
            go.Waterfall(
                x=["Goods¹", "Fees", "Rider", "Pack", "Store", "Margin"],
                y=[r.revenue - r.fee, r.fee, -r.rider, -r.pack, -r.rent, 0],
                text=[
                    money(z) for z in [r.revenue - r.fee, r.fee, -r.rider, -r.pack, -r.rent, r.cm_order]
                ],
                textposition="outside",
                measure=["relative"] * 5 + ["total"],
                decreasing={"marker_color": "#DF8067"},
                increasing={"marker_color": TEAL},
                totals={"marker_color": NAVY},
                connector={"line_color": "#B5C6D8"},
                name="INR",
            )
        )
        fig.update_yaxes(range=[min(r.cm_order, 0) - 24, r.revenue + 36])
        plot(fig, 240)
        st.caption(
            f"¹ 22% × ({money(r.aov)} GMV − {money(r.discount)} discounts). Refunds affect net GMV separately."
        )
    with b, st.container(border=True):
        title("Break-even calculator", "Night only · uses the selected market's observed mix.")
        n = e[e.city.eq(city) & e.band.eq("Night")].iloc[0]
        variable = n.cm_order + n.rent
        vol = quality["fixed"] / n.rent
        volume = st.slider("Orders per store-night", 1, 85, round(vol), key=f"vol_{city}")
        cost = st.slider("Night cost per store (₹)", 1000, 3500, int(quality["fixed"]), 50)
        margin = variable * volume - cost
        st.metric("Simulated store-night CM", money(margin))
        insight(
            f"Break-even requires <b>{cost / variable:.1f}</b> orders per night. Actual demand averaged <b>{vol:.1f}</b>."
        )
        st.caption("Assumes unchanged fees, variable costs and order mix.")
    title(
        "All markets · per order",
        "16 enabled stores × 56 nights × ₹2,300. The ledger includes every scheduled night.",
    )
    display(e.round(2))
    st.caption(
        "Rent represents total scheduled store cost per order. CM is revenue less rider, packaging and store costs."
    )
    title(
        "If everyone paid the ₹25 fee",
        "Eight-week projection using each city's control-group variable contribution per assigned user, holding store costs fixed.",
    )
    display(csv("full_fee").round(2))
    insight(
        "Only Bengaluru's projected interval clears zero. Mumbai needs a controlled test. Gurugram and Hyderabad need more demand per store even with the fee. Ranges cover sampling uncertainty only."
    )


def experiment():
    e, meta, w = csv("effects"), read("experiment"), csv("weekly")
    arms = csv("arms").set_index("arm")
    result = e.set_index("metric")
    frequency, effect = result.loc["Night orders / user"], result.loc["Night CM / user"]

    def rate_tile(label, group, rate):
        arm = arms.loc[group]
        return (label, f"{rate:.6f}", f"{arm.orders:,.0f} orders · {arm.assigned:,.0f} users", NAVY)

    hero(
        "Randomized fee test  /  intent to treat",
        f"The waiver raised frequency but cost {money(-effect.delta)} per user",
        f"Night orders per assigned user include {int((arms.assigned - arms.buyers).sum()):,} people with zero night orders. The comparison holds the network open.",
    )
    tiles(
        [
            rate_tile("Free delivery", "free_delivery", frequency.free),
            rate_tile("Control", "control", frequency.control),
            (
                "Relative lift",
                f"+{meta['lift']:.2f}%",
                f"95% CI {meta['lift_low']:.2f}% to {meta['lift_high']:.2f}%",
                TEAL,
            ),
            (
                "Night CM change / user",
                money(effect.delta),
                f"95% CI {money(effect.low)} to {money(effect.high)}",
                RED,
            ),
        ]
    )
    with st.container(border=True):
        title(
            "The lift faded over eight weeks",
            "Excess night orders per 1,000 assigned users · free minus control · 95% intervals",
        )
        fig = go.Figure(
            go.Scatter(
                x=[f"W{i:02d}" for i in w.metric],
                y=w.delta * 1000,
                error_y={
                    "type": "data",
                    "array": 1.96 * w.se * 1000,
                    "visible": True,
                    "color": "#86B9B2",
                },
                mode="lines+markers",
                marker={"size": 9},
                line_color=TEAL,
                name="Extra orders",
            )
        )
        plot(fig, 250)
        insight(
            "The weekly lift fell from 18.0 to 6.1 extra orders per 1,000 users between the first and second halves. The within-user decline is significant (p &lt; 0.001). W16 is compatible with zero."
        )
    title(
        "Outcomes",
        "Free minus control. Monetary values in INR. Conversion is in percent and its difference in percentage points.",
    )
    e["95% CI"] = [f"[{r.low:.4f}, {r.high:.4f}]" for r in e.itertuples()]
    e["p"] = e.p.map(lambda v: "<0.001" if v < 0.001 else f"{v:.3f}")
    display(e[["metric", "control", "free", "delta", "95% CI", "p"]].round(4))
    st.caption(
        "Night CM per user splits network cost equally across all 42,000 users. Booked CM per order uses actual store-night allocations. AOV and per-buyer estimates depend on who buys. Intervals use customer-level variance and the delta method for ratios. Secondary tests are exploratory."
    )
    with st.expander("Assignment, balance and robustness"):
        display(csv("arms"))
        st.write(
            f"50/50 allocation test p = {meta['srm_p']:.3f} · City mix p = {meta['city_p']:.3f} · Zero fee mismatches"
        )
        display(csv("balance").round(4))
        st.write(
            "Free customers had slightly newer accounts. Adjusting for tenure, city, prior order frequency and spend with HC1 standard errors gives similar results."
        )
        display(csv("adjusted").round(4))
        st.write("Paired novelty contrast, using each customer's late minus early weekly average")
        display(csv("novelty").round(6))
        display(w.round(6))
    title(
        "Do night buyers also order more by day?",
        "Mean daytime orders per user in the eight weeks before and after launch. Any day is a fraction.",
    )
    display(csv("daytime").round(4))
    st.write(
        "The observed post-launch gap is just 0.002 day orders (95% CI −0.069 to 0.073). Buyers self-select. The assigned fee waiver also shows no clear day effect (p = 0.275)."
    )


def outlook():
    f, w = csv("forecast"), csv("weekly")
    hero(
        "Four-week outlook  /  W17 – W20",
        f"Plan for {f.forecast.sum():,.0f} night deliveries",
        "Current-policy baseline for 23 November through 20 December 2026. Reforecast after any change in the fee or store network.",
    )
    with st.container(border=True):
        title("Weekly demand", "Actual deliveries through W16 · forecast and stress range from W17")
        x = list(range(16, 21))
        fig = go.Figure()
        fig.add_scatter(x=w.metric, y=w.volume, name="Delivered", line_color=NAVY)
        fig.add_scatter(
            x=x[1:], y=f.high, mode="lines", line_width=0, showlegend=False, hoverinfo="skip"
        )
        fig.add_scatter(
            x=x[1:],
            y=f.low,
            mode="lines",
            fill="tonexty",
            fillcolor="rgba(19,140,125,.13)",
            line_width=0,
            name="Planning range",
            hoverinfo="skip",
        )
        fig.add_scatter(
            x=x, y=[w.volume.iloc[-1], *f.forecast], line={"color": TEAL, "dash": "dot"}, name="Forecast"
        )
        fig.update_xaxes(tickmode="linear", dtick=1, tickprefix="W")
        plot(fig, 320, True)
        display(f.round(0))
    title(
        "Why a flat forecast?",
        "For each W13–16 prediction, train only on prior weeks. Errors are actual minus predicted orders.",
    )
    display(csv("backtest").round(2))
    insight(
        "Last week's count wins on mean absolute error. The low and high cases are ±2 backtest RMSE, a planning range. With only four test weeks used for both selection and scoring, this is too little evidence for calibrated prediction intervals."
    )


def chat():
    hero(
        "Ask the data  /  Local calculations",
        "Explore the launch in plain English",
        "Ask for a KPI by city, day or night, group, store or week. Each question starts from all launch orders. Type Q1 through Q12 for the exact SQL.",
    )
    st.caption(
        "This is a rule-based assistant with a fixed vocabulary. It runs locally without an API key. Each reply states its scope."
    )
    prompts = [
        "Worst night margin by city",
        "Mumbai night AOV W12",
        "Night lift",
        "Net GMV by city",
        "Q8",
    ]
    choice = None
    for cell, example in zip(st.columns([1.5, 1.35, 0.75, 1, 0.5]), prompts):
        if cell.button(example, width="stretch"):
            choice = example
    if st.button("Clear conversation"):
        st.session_state.history = []
    history = st.session_state.setdefault("history", [])
    request = (
        st.chat_input("Try ‘night repeat by city’ or ‘control orders by week’", max_chars=240) or choice
    )
    if request:
        history.append(
            (
                request,
                ask(
                    request, orders(), read("answers"), csv("forecast"), csv("effects"), read("quality")
                ),
            )
        )
        del history[:-10]
    for question, response in history:
        st.chat_message("user").text(question)
        st.chat_message("assistant").markdown(response)


def audit():
    hero(
        "Audit trail  /  DuckDB",
        "Twelve answers, with the SQL that produced them",
        "All results use delivered orders and placement time in IST. Q1 spans 16 weeks. Q10 and Q11 inspect raw events.",
    )
    a, b = st.columns(2)
    a.download_button(
        "Download answer table", (R / "answers.csv").read_bytes(), "answers.csv", "text/csv"
    )
    b.download_button(
        "Download model SQL", (ROOT / "sql/model.sql").read_bytes(), "model.sql", "text/plain"
    )
    st.download_button(
        "Download all 12 SQL queries",
        (ROOT / "sql/answers.sql").read_bytes(),
        "answers.sql",
        "text/plain",
    )
    for item in read("answers"):
        with st.expander(item["id"] + "  ·  " + item["question"], expanded=item["id"] == "01"):
            st.markdown("**" + item["answer"] + "**")
            st.code(item["sql"], language="sql")
    title("Data quality", "The sequential counts reconcile. Timestamp and city repairs preserve rows.")
    q = read("quality")
    steps = [
        "Raw events",
        "Unique IDs",
        "Exclude tests",
        "Exclude cancellations",
        "Separate refunds",
        "Launch only",
    ]
    counts = [
        q["rows"],
        q["deduped"],
        q["deduped"] - q["tests"],
        q["clean"] + q["refunds"],
        q["clean"],
        q["launch"],
    ]
    display(
        pd.DataFrame(
            {
                "Stage": steps,
                "Rows": counts,
                "Removed": [0] + [a - b for a, b in itertools.pairwise(counts)],
            }
        )
    )
    st.write(
        "102,224 UTC stamps were shifted by 330 minutes. This changed 17,710 raw hour bands. Store IDs resolved 102,359 noncanonical labels. An exact-row deduplication would remove only 1,133 events. All 10,005 refund adjustments linked to valid deliveries."
    )
    with st.expander("City mapping, duplicate types and validation checks"):
        display(csv("spellings"))
        display(csv("duplicates"))
        display(csv("checks"))
    title("AI review")
    st.write(
        "Codex helped profile data, write queries and generate tests. Its first direct refund-ID match found zero parents. Sample rows revealed the -R suffix. Matching after event deduplication resolved every adjustment. A separate pandas implementation checks all 12 answers."
    )


def memo():
    hero(
        "CFO memo  /  Next four weeks",
        "End the blanket fee waiver",
        "Keep the ₹25 fee in Bengaluru, test a smaller Mumbai footprint and pause expansion in Gurugram and Hyderabad. See page 1 of the report for the full memo.",
    )
    with st.container(border=True):
        title("01  /  Store density drives the loss")
        st.write(
            "Night delivery lost ₹631,513. The average store received 32.7 orders a night against 47.2 needed. Gurugram and Hyderabad account for 83.8% of the loss."
        )
        title("02  /  The extra orders cost more than they contribute")
        st.write(
            "Free delivery raised orders per assigned user by 14.85%, but reduced night contribution by ₹12.48 per assigned user. Conversion rose only 0.35 percentage points (p = 0.377)."
        )
        title("03  /  High repeat is not enough to establish payback")
        st.write(
            "85.72% of night buyers bought again. The weekly order gain shrank by two thirds. Daytime spillover remains uncertain."
        )
    insight(
        "Run a four-week rotation across matched store areas. Require positive contribution, at least 80% on-time delivery and less than 3% refunded GMV before expanding."
    )
    st.write(
        "Longer routes may hurt service and retention. Confirm which costs are avoidable. The fee experiment cannot measure the lifetime effect of opening at night."
    )


pages = {
    "Overview": overview,
    "Unit economics": economics,
    "Fee experiment": experiment,
    "Outlook": outlook,
    "Ask the data": chat,
    "SQL & audit": audit,
    "CFO memo": memo,
}
brand, download = st.columns([5, 1.15], vertical_alignment="center")
with brand:
    logo = illustration("""
    <svg width="40" height="40" viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg">
    <rect width="40" height="40" rx="12" fill="#142D48"/>
    <path d="M7 9L14 12Q20 9 26 12L33 9V21Q32 30 20 33Q8 30 7 21Z" fill="#9CEBD5"/>
    <circle cx="14" cy="20" r="5.5" fill="#142D48"/><circle cx="26" cy="20" r="5.5" fill="#142D48"/>
    <circle cx="15" cy="19" r="2" fill="white"/><circle cx="25" cy="19" r="2" fill="white"/>
    <path d="M18 25H22L20 28Z" fill="#142D48"/></svg>""")
    st.html(f"""<div class="brand">{logo}
    Zippto <span class="rule"></span><span class="product">Night Owl</span>
    <span class="period">28 Sep – 22 Nov 2026 &nbsp; · &nbsp; IST</span></div>""")
download.download_button(
    "Report PDF",
    REPORT.read_bytes(),
    "night-owl.pdf",
    "application/pdf",
    icon=":material/download:",
    width="stretch",
)
page = st.radio("Navigation", list(pages), horizontal=True, label_visibility="collapsed", key="nav")
pages[page]()
st.divider()
st.caption(
    "Zippto Night Owl   ·   Naveen   /   India AI Open   ·   v1.1   /   INR   /   Midnight inclusive, 04:00 exclusive IST"
)
