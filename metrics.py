"""Slice-aware KPIs and a small, closed-vocabulary data assistant."""

import re

import pandas as pd

CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
ARMS = {"Free delivery": "free_delivery", "Control": "control"}
ALIASES = {
    "Bengaluru": "bengaluru|blr|bangalore",
    "Gurugram": "gurugram|gurgaon",
    "Hyderabad": "hyderabad|hyd",
    "Mumbai": "mumbai|bombay",
}


def money(x, decimals=2):
    return ("−" if x < 0 else "") + f"₹{abs(x):,.{decimals}f}"


def metrics(d):
    counts = d.buyer.value_counts()
    return {
        "Orders": len(d),
        "GMV": d.gmv.sum(),
        "AOV": d.gmv.mean(),
        "CM / order": d.cm.mean(),
        "Repeat %": 100 * counts.ge(2).mean(),
        "On time %": 100 * d.on_time.mean(),
        "Buyers": len(counts),
        "Total CM": d.cm.sum(),
        "Net GMV": d.gmv.sum() - d.refund.sum(),
        "Refund %": 100 * d.refund.sum() / d.gmv.sum(),
        "Refunds": d.refund.sum(),
    }


def grouped(d, col, title):
    rows = [{title: k, **metrics(g)} for k, g in d.groupby(col, observed=True)]
    return pd.DataFrame(rows)


def subset(d, city=None, band=None, wk=None, arm=None, store=None):
    for col, val in zip(["city", "band", "wk", "arm", "store_id"], [city, band, wk, arm, store]):
        if val is not None:
            d = d[d[col].eq(val)]
    return d


def fmt(k, v):
    if k in ["Orders", "Buyers"]:
        return f"{v:,.0f}"
    return f"{v:.2f}%" if "%" in k else money(v)


def ask(prompt, data, answers, forecast, effects):
    """Only aggregate recognized data fields. No generated code, SQL or remote calls."""
    s = prompt.lower().strip()

    def match(p):
        return re.search(r"\b(?:" + p + r")\b", s)

    q = match(r"(?:q|question)\s*0?(1[0-2]|[1-9])")
    if q:
        a = answers[int(q[1]) - 1]
        return f"**{a['question']}**  \n{a['answer']}\n\n```sql\n{a['sql']}\n```"
    cities = [c for c, r in ALIASES.items() if match(r)]
    bands = [
        b for b, r in [("Night", "nights?|late night|midnight"), ("Day", "days?|daytime")] if match(r)
    ]
    groups = [k for k, r in zip(ARMS, ["free|treatment|waiver", "control|paid"]) if match(r)]
    weeks = [int(w) for w in re.findall(r"\b(?:w|week)\s*0?(\d{1,2})\b", s)]
    store = match(r"s(?:ben|mum|gur|hyd)\d{2}")
    store = store[0].upper() if store else None
    if any(w not in range(9, 17) for w in weeks) or len(weeks) > 1:
        return "Choose one week from W09 to W16, or say “by week” for the full trend."
    if match("forecast|predict|outlook|prediction"):
        if cities or store or groups or weeks or "Day" in bands:
            return "The forecast covers all cities and groups at night. Ask “forecast night orders”."
        return (
            f"Under the same offer, plan for **{forecast.forecast.sum():,.0f} night orders** "
            f"over W17–20, or {forecast.forecast.iloc[0]:,.0f} each week. See Outlook for the backtest."
        )
    if match("break even|break-even|breakeven|break even point"):
        if weeks or store or groups or "Day" in bands:
            return "Break-even uses the whole night network in a city. Try “Mumbai break-even”."
        night = data[data.band.eq("Night")]
        lines = []
        for city in cities or ["All cities"]:
            rows = night if city == "All cities" else night[night.city.eq(city)]
            need = 2300 / (rows.cm + rows.allocated).mean()
            lines.append(f"{city} — {need:.1f} required vs {2300 / rows.allocated.mean():.1f} observed.")
        return "**Orders per store-night** · W09–16 at the current mix  \n" + "  \n".join(lines)
    if match("lift|experiment|conversion|per assigned user|significan(?:t|ce)"):
        if cities or store or weeks or "Day" in bands:
            return "The fee test uses all 42,000 assigned users over eight weeks. Ask “night lift” for the overall result."
        i = (
            1
            if match("conversion")
            else 4
            if match("margin|profit|cm")
            else 3
            if match("aov|basket")
            else 0
        )
        r = effects.iloc[i]
        text = (
            f"**{r.metric}** across all assigned customers  \nFree {r.free:.4f} · Control {r.control:.4f}  \n"
            f"Difference {r.delta:+.4f} (95% CI {r.low:.4f} to {r.high:.4f}, p = {r.p:.3g})."
        )
        if i == 0:
            text += f" Relative lift **{100 * r.delta / r.control:+.4f}%**."
        return text
    if match("night share|share of night|share of orders|(?:percentage|percent) of (?:night )?orders"):
        base = subset(data, wk=weeks[0] if weeks else None, store=store)
        if cities:
            base = base[base.city.isin(cities)]
        if groups:
            base = base[base.arm.isin([ARMS[g] for g in groups])]
        if base.empty:
            return "No deliveries match that selection."
        b = bands[0] if len(bands) == 1 else "Night"
        count = base.band.eq(b).sum()
        return f"**{b} share · {100 * count / len(base):.4f}%** ({count:,} out of {len(base):,} deliveries in the selection)."
    for trigger, number in [
        ("duplicates?|duplicate rows", 10),
        ("utc", 11),
        ("16 weeks|after cleaning", 1),
    ]:
        if match(trigger) and not (cities or groups or weeks or store):
            a = answers[number - 1]
            return f"**{a['question']}**  \n{a['answer']} · Ask Q{number} for SQL."
    if match("hour|hourly|yesterday|today|tomorrow|last week|weekend|monday|sunday|[0-9]+am|[0-9]+pm"):
        return "Use the Overview drill-down for hours and dates. I handle city, band, week number, store and group."
    keys = [
        k
        for k, r in [
            ("Net GMV", "net gmv|net sales"),
            ("AOV", "aov|basket|average order value"),
            ("Repeat %", "repeat|retention|repeaters"),
            ("On time %", "on.time|timely|punctuality"),
            ("Refund %", "refund rate|refund share"),
            ("Refunds", "refunds?|refunded"),
            ("Total CM", "total (?:cm|margin|contribution|profit|loss)"),
            (
                "CM / order",
                "cm|margin|profit|profitable|profitability|loss|lose|losing|contribution|worst",
            ),
            ("Buyers", "buyers?|customers?|users?"),
            ("GMV", "gmv|sales"),
            ("Orders", "orders?|deliveries|volume|demand"),
        ]
        if match(r)
    ]
    if not keys:
        return "Try “night AOV by city”, “Mumbai repeat rate W12”, “night lift”, “forecast” or Q1 through Q12."
    key = keys[0]
    d = data
    for col, values in [("city", cities), ("band", bands), ("arm", [ARMS[k] for k in groups])]:
        if values:
            d = d[d[col].isin(values)]
    d = subset(d, wk=weeks[0] if weeks else None, store=store)
    if d.empty:
        return "There were no delivered orders for that combination. Check the city and store."
    scope = " · ".join(
        cities
        + bands
        + groups
        + ([store] if store else [])
        + ([f"W{weeks[0]}"] if weeks else ["W09–16"])
    )
    split = next(
        (
            c
            for c, ok in [
                ("city", len(cities) > 1 or match("city|cities|where")),
                ("store_id", match("stores?|locations?") and not store),
                ("wk", match("by week|weekly|trend|each week")),
                ("band", len(bands) > 1 or match("by band")),
                ("arm", len(groups) > 1 or match("by group|by arm")),
            ]
            if ok
        ),
        None,
    )
    if split:
        ranking = grouped(d, split, "name").sort_values(
            key, ascending=bool(match("lowest|worst|negative|least"))
        )
        lines = [f"**{key}** · {scope}"]
        for _, row in ranking.iterrows():
            label = (
                f"W{int(row['name']):02d}"
                if split == "wk"
                else str(row["name"]).replace("_", " ").title()
                if split == "arm"
                else row["name"]
            )
            lines.append(f"{label} — {fmt(key, row[key])}")
        return "  \n".join(lines)
    return f"**{key} · {fmt(key, metrics(d)[key])}**  \n{scope} · {len(d):,} delivered orders."
