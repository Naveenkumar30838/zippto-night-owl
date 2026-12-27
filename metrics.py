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
        "Refunded orders": int(d.refund.gt(0).sum()),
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
    if k in ["Orders", "Buyers", "Refunded orders"]:
        return f"{v:,.0f}"
    return f"{v:.2f}%" if "%" in k else money(v)


def ask(prompt, data, answers, forecast, effects, quality=None):
    """Only aggregate recognized data fields. No generated code, SQL or remote calls."""
    s = prompt.lower().strip().replace("free_delivery", "free delivery")

    def match(p):
        return re.search(r"\b(?:" + p + r")\b", s)

    q = match(r"(?:q|question)\s*0?(1[0-2]|[1-9])")
    if q:
        a = answers[int(q[1]) - 1]
        return f"**{a['question']}**  \n{a['answer']}\n\n```sql\n{a['sql']}\n```"
    if match("before launch|pre[- ]?launch|before september|prior to launch"):
        return "The explorer covers W09–16 only. See Fee experiment for pre-launch comparisons."
    if match("cancelled|canceled|cancellations?|test orders?|raw rows?") and not match(
        "utc|duplicates?"
    ):
        if quality and s.strip("? .") in ("raw rows", "how many raw rows", "total raw rows"):
            return f"**{quality['rows']:,} raw events** before any cleaning across all 16 weeks."
        return "See SQL & audit for test orders, cancellations and raw event counts. The explorer contains deliveries only."
    cities = [c for c, r in ALIASES.items() if match(r)]
    bands = [
        b for b, r in [("Night", "nights?|late night|midnight"), ("Day", "days?|daytime")] if match(r)
    ]
    groups = [k for k, r in zip(ARMS, ["free|treatment|waiver", "control|paid"]) if match(r)]
    weeks = [int(w) for w in re.findall(r"\b(?:w|weeks?)\s*(\d{1,4})\b", s)]
    store = match(r"s(?:ben|mum|gur|hyd)\d{2}")
    store = store[0].upper() if store else None
    if (
        any(w not in range(9, 17) for w in weeks)
        or len(weeks) > 1
        or match(r"(?:w|weeks?)\s*\d+\s*(?:to|[-–])\s*\d+")
    ):
        return "Choose one week from W09 to W16, or say “by week” for the full trend."
    if match(
        r"hours?|hourly|yesterday|today|tomorrow|last week|weekends?|weekdays?|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+\s*(?:am|pm)|\d+:\d+|(?:sep|oct|nov|dec)[a-z]*"
    ):
        return "Use Overview for dates or hours. I handle city, band, week number, store and group."
    # Do not silently turn an unknown market, date or filter into a network total.
    if match("delhi|chennai|pune|kolkata|noida|ahmedabad|jaipur|lucknow|surat|kochi|goa|indore") or (
        not cities
        and not store
        and match(
            r"(?:in|from|for) (?!all|the|each|every|both|any|this|a |night|day|free|control|paid|week|w\d|users|cities|city|india|zippto|assigned|delivered|orders|buyers|customers|group|treatment|late)\w+"
        )
    ):
        return "I could not match that filter. Available cities are Bengaluru, Mumbai, Gurugram and Hyderabad."
    if match(r"(?:s[a-z]{3}\d+|store\s*\d+)") and not store:
        return "Use a store ID from the Overview drill-down, such as SBEN00."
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
        fixed = quality["fixed"] if quality else 2300
        for city in cities or (CITIES if match("city|cities") else ["All cities"]):
            rows = night if city == "All cities" else night[night.city.eq(city)]
            need = fixed / (rows.cm + rows.allocated).mean()
            lines.append(
                f"{city} — {need:.1f} required vs {fixed / rows.allocated.mean():.1f} observed."
            )
        return "**Orders per store-night** · W09–16 at the current mix  \n" + "  \n".join(lines)
    if match("lift|experiment|conversion|per assigned user|significan(?:t|ce)"):
        if cities or store or weeks or match("by week|weekly|by city|by store"):
            return "The fee test uses all 42,000 assigned users over eight weeks. Ask “night lift” for the overall result."
        if "Day" in bands:
            if len(bands) > 1 or match("conversion|margin|profit|cm|aov|basket"):
                return "For daytime outcomes I can compare day orders per assigned user. Try “day order lift”."
            i = 7
        elif match("conversion"):
            i = 1
        elif match("margin|profit|cm"):
            i = 6 if match("per order|booked") else 4
        elif match("aov|basket"):
            i = 3
        elif match("per buyer|per night buyer"):
            i = 2
        else:
            i = 0
        r = effects.iloc[i]
        unit = "by assigned group" if i in [2, 3, 6] else "across all assigned customers"
        text = (
            f"**{r.metric}** {unit}  \nFree {r.free:.6f} · Control {r.control:.6f}  \n"
            f"Difference {r.delta:+.4f} (95% CI {r.low:.4f} to {r.high:.4f}, p = {r.p:.3g})."
        )
        if i in [0, 7]:
            text += f" Relative lift **{100 * r.delta / r.control:+.4f}%**."
        return text
    share = match(
        r"(?:night|day) share|share of (?:night|day|orders)|(?:percentage|percent) of (?:(?:night|day) )?orders"
    ) or re.search(r"% of (?:all |night |day )?orders", s)
    if share and not bands:
        return "Please specify night or day, for example “night share by city”."
    for trigger, number in [
        ("duplicates?|duplicate rows", 10),
        ("utc", 11),
        ("16 weeks|after cleaning", 1),
    ]:
        if match(trigger) and not (cities or groups or weeks or store):
            a = answers[number - 1]
            return f"**{a['question']}**  \n{a['answer']} · Ask Q{number} for SQL."
    if match("16 weeks|after cleaning|all 16|utc|duplicates?"):
        return (
            "The cleaning queries are for the full dataset. Use Q1, Q10 or Q11 without launch filters."
        )
    keys = [
        k
        for k, r in [
            ("Net GMV", "net gmv|net sales"),
            ("AOV", "aov|basket|average order value"),
            ("Repeat %", "repeat|retention|repeaters"),
            ("On time %", "on[ -]?time|timely|punctuality|within.*promis(?:ed|e)"),
            ("Refund %", "refund rate|refund share|refunded gmv as"),
            (
                "Refunded orders",
                "how many refunds?|number of refunds?|refund count|refunded orders|orders refunded",
            ),
            ("Refunds", "refunds?|refunded"),
            ("Total CM", "total (?:cm|margin|contribution|profit|loss)"),
            (
                "CM / order",
                "cm|margins?|profit|profitable|profitability|loss|loses?|losing|contribution",
            ),
            ("Buyers", "buyers?|customers?|users?"),
            ("GMV", "gmv|sales"),
            ("Orders", "orders?|deliveries|volume|demand"),
        ]
        if match(r)
    ]
    if not keys and not share:
        return "Try “night AOV by city”, “Mumbai repeat rate W12”, “night lift”, “forecast” or Q1 through Q12."
    share_band = bands[0] if len(bands) == 1 else "Night"
    key = share_band + " share %" if share else keys[0]
    if "AOV" in keys and "GMV" in keys and match("and gmv|and aov"):
        return "Please ask for one measure at a time, such as “night AOV in Mumbai” or “night GMV in Mumbai”."
    d = data
    for col, values in [
        ("city", cities),
        ("band", [] if share else bands),
        ("arm", [ARMS[k] for k in groups]),
    ]:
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
        + ([f"W{weeks[0]:02d}"] if weeks else ["W09–16"])
    )
    split = [
        c
        for c, ok in [
            ("city", len(cities) > 1 or (match("city|cities|where") and not match("all cities"))),
            ("store_id", match("stores?|locations?") and not store),
            ("wk", match("by weeks?|weekly|trend|each week")),
            ("band", not share and (len(bands) > 1 or match("by band"))),
            ("arm", len(groups) > 1 or match("(?:by|and|each) (?:experiment )?(?:groups?|arms?)")),
        ]
        if ok
    ]

    def value(frame):
        if share:
            return 100 * frame.band.eq(share_band).mean()
        return metrics(frame)[key]

    if split:
        if len(split) > 2 or d.groupby(split, observed=True).ngroups > 32:
            return (
                "Please narrow the comparison to one city or one week, or use the Overview drill-down."
            )
        ranking = []
        for labels, frame in d.groupby(split, observed=True):
            label = " / ".join(
                f"W{int(v):02d}" if k == "wk" else v.replace("_", " ").title() if k == "arm" else v
                for k, v in zip(split, labels)
            )
            ranking.append((label, value(frame)))
        if len(split) == 1 and ("wk" not in split or match("rank|highest|lowest|worst|best")):
            ascending = bool(match("lowest|negative|least|smallest"))
            if match("worst|best"):
                ascending = bool(match("worst")) != key.startswith("Refund")
            ranking.sort(key=lambda x: x[1], reverse=not ascending)
        lines = [f"**{key}** · {scope}"]
        for label, number in ranking:
            lines.append(f"{label} — {fmt(key, number)}")
        return "  \n".join(lines)
    if share:
        return f"**{share_band} share · {value(d):.4f}%**  \n{scope} · {d.band.eq(share_band).sum():,} of {len(d):,} deliveries."
    return f"**{key} · {fmt(key, value(d))}**  \n{scope} · {len(d):,} delivered orders."
