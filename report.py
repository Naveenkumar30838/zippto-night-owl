"""Render a paginated, searchable decision report from the checked results."""

import json
import os
from pathlib import Path

import pandas as pd
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent
R = ROOT / "results"
PDF = ROOT / "output/pdf/night-owl.pdf"
PDF.parent.mkdir(parents=True, exist_ok=True)
for key, win, unix in [
    ("R", "segoeui", "DejaVuSans"),
    ("B", "segoeuib", "DejaVuSans-Bold"),
    ("M", "consola", "DejaVuSansMono"),
]:
    path = Path("C:/Windows/Fonts") / (win + ".ttf")
    if not path.exists():
        path = Path(os.getenv("FONT_DIR", "/usr/share/fonts/truetype/dejavu")) / (unix + ".ttf")
    fm.registerFont(TTFont(key, str(path)))

W, H, L = 612, 842, 39
A = W - 2 * L
ink, blue, muted, rule = "#142942", "#2254B7", "#52667F", "#D9E3EB"
teal, mint, red, pale, white = "#007566", "#CDFAE6", "#BA4330", "#F2F6FA", "#FFFFFF"
c = Canvas(str(PDF), pagesize=(W, H), invariant=1)
c.setTitle("Zippto Night Owl | The cost of free delivery")
c.setAuthor("Naveen")
c.setSubject("Contribution, randomized fee test and demand outlook | 28 Sep - 22 Nov 2026")


def csv(name):
    return pd.read_csv(R / (name + ".csv"))


def read(name):
    return json.loads((R / (name + ".json")).read_text(encoding="utf8"))


def rect(x, y, w, h, color, r=0):
    c.setFillColor(HexColor(color))
    c.roundRect(x, H - y - h, w, h, r, stroke=0, fill=1)


def txt(x, y, s, size=11, font="R", color=ink, align="left", width=None):
    s = str(s)
    if width and fm.stringWidth(s, font, size) > width:
        size = size * width / fm.stringWidth(s, font, size)
        if size < 7.5:
            raise ValueError((s, size))
    c.setFillColor(HexColor(color))
    c.setFont(font, size)
    {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align](x, H - y, s)


def para(y, s, x=L, w=A, size=11, lead=16, color=muted, limit=None):
    for line in simpleSplit(s, "R", size, w):
        txt(x, y, line, size, "R", color)
        y += lead
    if limit and y - lead > limit:
        print("Check page", c.getPageNumber(), s[:35], y - lead, limit)
    return y


def heading(y, s):
    txt(L, y, s, 14, "B", width=A)


def header(section, title, subtitle):
    n = c.getPageNumber()
    c.bookmarkPage(f"p{n}")
    c.addOutlineEntry(section, f"p{n}")
    rect(L, 28, 18, 18, ink, 5)
    c.setFillColor(HexColor(mint))
    c.circle(L + 9, H - 37, 5.7, stroke=0, fill=1)
    c.setFillColor(HexColor(ink))
    c.circle(L + 11, H - 35, 5, stroke=0, fill=1)
    txt(L + 26, 41, "ZIPPTO    /    NIGHT OWL", 10, "B")
    txt(W - L, 41, section.upper(), 9.5, "B", teal, "right")
    rect(L, 58, A, 1, rule)
    txt(L, 96, title, 25, "B", width=A)
    para(119, subtitle, size=11, lead=15, limit=136)
    rect(L, 794, A, 1, rule)
    txt(L, 813, "Naveen    /    India AI Open    /    Zippto v1.1     •     INR  +  IST", 9, "R", muted)
    txt(W - L, 813, f"{n:02d}    /    09", 9, "B", ink, "right")


def table(y, labels, rows, widths, h=25, size=10, em=(), negative=()):
    scale = A / sum(widths)
    for i, row in enumerate([labels] + rows):
        hl = i - 1 in em
        bg = ink if not i else ("#E1F6EF" if hl else (pale if i % 2 else white))
        rect(L, y, A, h, bg, 0)
        x = L
        for j, (val, w) in enumerate(zip(row, widths)):
            w *= scale
            left = j == 0
            color = white if not i else (red if j in negative and str(val).startswith("-") else ink)
            txt(
                x + 7 if left else x + w - 7,
                y + h / 2 + size * 0.34,
                val,
                size if i else min(size, 9),
                "B" if not i or hl or left else "R",
                color,
                "left" if left else "right",
                w - 14,
            )
            x += w
        y += h
    rect(L, y, A, 0.6, rule)
    return y


def note(y, title, body, height=85):
    rect(L, y, A, height, "#E9F5F3", 7)
    rect(L, y + 10, 3, height - 20, teal)
    txt(L + 15, y + 21, title, 11.5, "B", teal, width=A - 30)
    para(y + 40, body, L + 15, A - 29, 10.5, 14, ink, y + height - 8)


def pval(v):
    return "<0.001" if v < 0.001 else f"{v:.3f}"


def ci(r, dec=2):
    return f"[{r.low:.{dec}f}, {r.high:.{dec}f}]"


econ, svc = csv("economics"), csv("service")
q, ex, ans = read("quality"), read("experiment"), read("answers")
night, day = [econ[(econ.band == b) & (econ.city == "All")].iloc[0] for b in ["Night", "Day"]]
effects, weekly = csv("effects"), csv("weekly")
city = econ[(econ.band == "Night") & (econ.city != "All")].sort_values("cm_order", ascending=False)
paid = csv("full_fee").set_index("city").loc[city.city].reset_index()
nov, adj, gap = csv("novelty"), csv("adjusted"), csv("day_gap")
fc, bt = csv("forecast"), csv("backtest")
before_store = night.cm_order + night.rent
loss_share = city.tail(2).total_cm.sum() / night.total_cm
break_even = q["fixed"] / before_store


def memo():
    header(
        "01   /   CFO memo",
        "End the blanket fee waiver",
        "Decision for the next four weeks   •   Night delivery, 28 Sep - 22 Nov 2026   •   All four cities",
    )
    rect(L, 145, A, 105, ink, 10)
    txt(L + 17, 168, "RECOMMENDATION", 9.5, "B", mint)
    txt(L + 17, 193, "Keep the ₹25 fee and narrow night coverage.", 17, "B", white, width=A - 34)
    para(
        215,
        "Keep Bengaluru open. Test a smaller Mumbai footprint. Pause expansion in Gurugram and Hyderabad while testing whether fewer stores can serve the same demand.",
        L + 17,
        A - 34,
        11,
        15,
        white,
        242,
    )
    for i, (label, value, sub) in enumerate(
        [
            ("NIGHT CONTRIBUTION", f"-₹{abs(night.total_cm):,.0f}", "Across eight weeks"),
            ("CM PER ORDER", f"-₹{abs(night.cm_order):.2f}", f"Day earned ₹{day.cm_order:.2f}"),
            ("FEE WAIVER LIFT", f"+{ex['lift']:.2f}%", "Orders per assigned user"),
        ]
    ):
        x = L + i * 181
        rect(x, 265, 172, 82, pale, 7)
        txt(x + 12, 285, label, 8.8, "B", muted)
        txt(x + 12, 313, value, 18, "B", red if i < 2 else teal)
        txt(x + 12, 333, sub, 9.5, "R", muted)
    for i, (title, body) in enumerate(
        [
            (
                "Store density is the constraint.",
                f"An order earns ₹{before_store:.2f} before store costs. At ₹2,300 a night, the average store needs {break_even:.1f} orders to break even and gets {2300 / night.rent:.1f}. Gurugram and Hyderabad account for {loss_share:.1%} of the loss.",
            ),
            (
                "Free delivery buys frequency at a loss.",
                f"The waiver added {effects.iloc[0].delta:.3f} orders per assigned user but cut night contribution by ₹{abs(effects.iloc[4].delta):.2f} per user (95% CI for the loss ₹10.80 to ₹14.16). Conversion rose just 0.35 percentage points, within sampling noise.",
            ),
            (
                "Repeat buying has yet to pay for the subsidy.",
                f"{q['repeaters'] / q['buyers']:.1%} of night buyers ordered again. The weekly order gain fell from 0.018 to 0.006 per user between the two halves. Day ordering was almost identical for night buyers and everyone else.",
            ),
        ]
    ):
        y = 378 + i * 84
        txt(L, y, f"0{i + 1}", 13, "B", teal)
        txt(L + 33, y, title, 13, "B")
        para(y + 19, body, L + 33, A - 33, 10.8, 14.5, muted, y + 64)
    note(
        634,
        "What would change the decision?",
        "Run a four-week store rotation with matched catchments and a paid-fee holdout. Expand only if paid nights cover avoidable costs, on-time delivery stays at or above 80% and the refund share stays below 3%. These are proposed operating limits.",
        92,
    )
    para(
        747,
        "Risks include longer routes, lost customers and fixed costs that cannot be removed immediately. The experiment identifies a fee effect over eight weeks. It cannot establish the value of keeping night delivery open over a customer's lifetime.",
        size=10.2,
        lead=14,
        limit=780,
    )
    c.showPage()


def quality():
    header(
        "02   /   Data quality",
        "From raw events to delivered orders",
        "The order ID identifies an event. The parent order determines the city, week and hour of a refund. The table below separates row exclusions from fixes that preserve rows.",
    )
    raw, dedup = q["rows"], q["deduped"]
    table(
        161,
        ["Sequential step", "Before", "Removed", "Remaining"],
        [
            ["Collapse duplicate event IDs", f"{raw:,}", f"{raw - dedup:,}", f"{dedup:,}"],
            ["Exclude test events", f"{dedup:,}", f"{q['tests']:,}", f"{dedup - q['tests']:,}"],
            [
                "Exclude cancellations",
                f"{dedup - q['tests']:,}",
                f"{q['cancels']:,}",
                f"{q['clean'] + q['refunds']:,}",
            ],
            [
                "Move refunds to a linked ledger",
                f"{q['clean'] + q['refunds']:,}",
                f"{q['refunds']:,}",
                f"{q['clean']:,}",
            ],
            [
                "Restrict to W09-16 for launch metrics",
                f"{q['clean']:,}",
                f"{q['clean'] - q['launch']:,}",
                f"{q['launch']:,}",
            ],
        ],
        [234, 100, 100, 100],
        26,
        10,
        [3],
    )
    heading(348, "Three checks before counting a delivery")
    for i, (title, body) in enumerate(
        [
            (
                "01    Localize before splitting night and day",
                f"All {q['utc']:,} legacy rows end in Z. Add 5 h 30 min to those only. The {raw - q['utc']:,} app rows already use IST. Reading every raw timestamp as local would put {q['clock_band_changes']:,} rows in the wrong band and {q['clock_date_changes']:,} on the wrong date. Night includes midnight and excludes 04:00.",
            ),
            (
                "02    Resolve the city and validate repeated IDs",
                f"Store IDs map 13 spellings to four cities, changing {q['changed_city']:,} raw labels, including BLR, Bombay, Hyd and Gurgaon. Customer and rider cities agree. Only {q['exact_extras']:,} extra rows are exact copies. After normalization all repeated IDs agree, removing 3,477 deliveries, 102 cancellations and 123 refunds.",
            ),
            (
                "03    Attach money to the original delivery",
                f"Remove the final -R only after deduplication. All {q['refunds']:,} unique negative adjustments match a delivery. Attribute {q['refund_launch']:,} to launch orders, including {q['refund_after_end']} posted after 22 Nov. Sum the refund magnitude by parent before joining. Test flags remove 870 deliveries and 30 cancellations.",
            ),
        ]
    ):
        y = 378 + 96 * i
        txt(L, y, title, 11.8, "B", blue)
        para(y + 20, body, size=10.8, lead=14.5, limit=y + 69)
    note(
        660,
        "The totals reconcile",
        f"{q['nights']:,} night + {q['launch'] - q['nights']:,} day = {q['launch']:,} launch deliveries. The 16 weeks run from 3 Aug through 22 Nov. The build checks unique keys, missing costs, payment rules and refund validity. The raw city mapping and exception counts are in results/spellings.csv and results/checks.csv.",
        104,
    )
    c.showPage()


def economics():
    header(
        "03   /   Unit economics",
        "Every city lost money at night",
        "Rupees per delivered order. Apply the 22% goods margin to GMV less discounts, add the collected fee, then subtract rider, packaging and scheduled night store costs.",
    )
    rows = [
        [r.city + "  /  " + r.band, f"{r.orders:,}"]
        + [
            f"{v:.2f}"
            for v in [r.aov, r.discount, r.fee, r.revenue, r.rider, r.pack, r.rent, r.cm_order]
        ]
        for r in econ.itertuples()
    ]
    table(
        156,
        ["City / band", "Orders", "GMV", "Disc.", "Fee", "Revenue", "Rider", "Pack", "Store", "CM"],
        rows,
        [108, 57, 50, 43, 41, 57, 43, 39, 48, 48],
        23,
        9,
        [0, 5],
        [9],
    )
    heading(440, "What one night order pays for")
    # Signed waterfall at the portfolio average, with labels for each change.
    _top, base, _step = 458, 585, 85
    vals = [night.revenue, -night.rider, -night.pack, -night.rent, night.cm_order]
    rect(L, base, A, 1, rule)
    run = 0
    for i, (label, v) in enumerate(
        zip(["Net revenue", "Rider", "Packaging", "Store", "Contribution"], vals)
    ):
        x = L + 13 + 107 * i
        lo, hi = (run, run + v) if i < 4 else (0, v)
        y = base - max(lo, hi) * 0.91
        rect(x, y, 75, abs(v) * 0.91, teal if v >= 0 else (red if i == 4 else "#E9947D"), 2)
        txt(x + 37.5, y - 7, f"{v:+.2f}", 10.5, "B", ink, "center")
        txt(x + 37.5, 625, label, 9.5, "B", muted, "center")
        run += v
        if i < 4:
            rect(x + 75, base - run * 0.91, 32, 0.7, muted)
    para(
        651,
        f"16 enabled stores × 56 nights × ₹2,300 = ₹{q['store_cost']:,.0f}. The calendar includes all {q['calendar']} store-nights, including {q['empty']} empty ones. Per-slice reporting splits cost among that store's deliveries that night. The ledger charges the full calendar separately.",
        size=10.5,
        lead=14,
        limit=689,
    )
    note(
        703,
        "Why refunds appear separately",
        f"The supplied revenue formula uses delivered GMV less discounts. Refunds reduce net GMV in Q2 and feed Q9. If refunds also reversed 22% goods margin, night CM would be ₹{night.cm_order - 0.22 * svc.iloc[0].refunded / night.orders:.2f} and day CM ₹{day.cm_order - 0.22 * svc.iloc[1].refunded / day.orders:.2f} per order.",
        78,
    )
    c.showPage()


def experiment():
    header(
        "04   /   Randomized fee test",
        "More orders, lower contribution",
        "Intent to treat over eight weeks. Compare all 21,098 users assigned free delivery with 20,902 assigned the ₹25 night fee. Every non-buyer contributes zero orders.",
    )
    note(
        157,
        f"Night frequency rose {ex['lift']:.2f}%   •   95% CI {ex['lift_low']:.2f}% to {ex['lift_high']:.2f}%",
        "The free group placed 15,754 orders from 4,542 buyers. Control placed 13,589 from 4,426. The data support higher frequency. Evidence for a conversion or basket-size effect is weak.",
        75,
    )
    rows = []
    for i, r in effects.iterrows():
        dec = 4 if i in [0, 7] else 2
        rows.append(
            [
                r.metric,
                f"{r.control:.{dec}f}",
                f"{r.free:.{dec}f}",
                f"{r.delta:+.{dec}f}",
                ci(r, dec),
                pval(r.p),
            ]
        )
    table(
        249,
        ["Outcome", "Control", "Free", "Difference", "95% CI on difference", "p"],
        rows,
        [137, 70, 67, 73, 126, 61],
        23,
        9.6,
        [0, 4],
        [3],
    )
    para(
        499,
        "Conversion is any night purchase, shown in percent with a percentage point difference. AOV, order-level CM and orders per buyer are ratios of totals. Their denominators can change with treatment. Store allocations in booked CM also depend on other customers.",
        size=10.3,
        lead=14,
        limit=535,
    )
    heading(562, "Did the groups start out alike?")
    para(
        583,
        f"The 50/50 split check gives p = {ex['srm_p']:.3f} and city mix p = {ex['city_p']:.3f} (chi-square tests). Pre-launch orders were 3.408 vs 3.414 per user, free vs control. Account age was 2.95 days lower for free (p = 0.009), a small standardized gap of 0.026. Every observed night fee matched assignment.",
        size=10.6,
        lead=14,
        limit=632,
    )
    para(
        647,
        f"Adjusting for city, age of account, pre-launch GMV and order count yields {adj.iloc[0].delta:+.4f} orders and ₹{adj.iloc[1].delta:.2f} night CM per user. Both estimates are close to the raw differences.",
        size=10.6,
        lead=14,
        limit=684,
    )
    note(
        695,
        "Which margin answers the policy question?",
        "Each assigned user bears the same ₹49.07 of network cost while the footprint is fixed. That constant cancels in the fee contrast. A ₹12.48 loss per user is the change in contribution from the waiver. The cost of opening the network is a separate decision.",
        87,
    )
    c.showPage()


def novelty():
    header(
        "05   /   Habit & spillover",
        "The initial lift faded",
        "Weekly difference in night orders per 1,000 assigned users, free minus control. Whiskers show pointwise 95% intervals. Each week uses the original assignment base.",
    )

    def y(v):
        return 314 - v * 3.7

    for tick in [-10, 0, 10, 20, 30, 40]:
        rect(L + 30, y(tick), A - 31, 1, muted if tick == 0 else rule)
        txt(L + 22, y(tick) + 3, tick, 8.5, "R", muted, "right")
    for i, r in weekly.iterrows():
        x = L + 62 + i * 62
        a, b, d = y(r.high * 1000), y(r.low * 1000), y(r.delta * 1000)
        col = teal if r.low > 0 else muted
        rect(x - 1, a, 2, b - a, col)
        for z in [a, b]:
            rect(x - 5, z, 10, 1.2, col)
        c.setFillColor(HexColor(col))
        c.circle(x, H - d, 4.5, stroke=0, fill=1)
        txt(
            x,
            a - 9,
            f"{1000 * r.delta:.1f}" if abs(r.delta) > 0.00005 else "0.0",
            9.5,
            "B",
            col,
            "center",
        )
        txt(x, 370, f"W{int(r.metric):02d}", 9.5, "B", ink, "center")
    table(
        388,
        ["Weekly orders / user", "Control", "Free", "Difference", "95% CI", "p"],
        [
            [r.metric, f"{r.control:.4f}", f"{r.free:.4f}", f"{r.delta:+.4f}", ci(r, 4), pval(r.p)]
            for r in nov.itertuples()
        ],
        [122, 65, 65, 78, 136, 58],
        24,
        9.6,
        [2],
        [3],
    )
    para(
        506,
        "The late-period effect is still positive on average. By W16 the difference is indistinguishable from zero. Comparing late minus early within each user preserves cross-week dependence. The decline is consistent with novelty, though timing alone cannot identify the cause.",
        size=10.5,
        lead=14,
        limit=549,
    )
    heading(579, "Do night buyers also order more by day?")
    table(
        597,
        ["Cohort", "People", "Pre day / user", "Post day / user", "Any post day order"],
        [
            [r.cohort, f"{r.users:,}", f"{r.before:.3f}", f"{r.after:.3f}", f"{r.any_day:.1%}"]
            for r in csv("daytime").itertuples()
        ],
        [119, 80, 110, 107, 118],
        24,
        10,
    )
    para(
        693,
        f"The post-launch gap was {gap.iloc[0].delta:+.4f} orders per user (95% CI {ci(gap.iloc[0], 3)}). The gap changed by {gap.iloc[2].delta:+.3f} from the prior eight weeks (95% CI {ci(gap.iloc[2], 3)}). Night buyers self-select, so neither comparison identifies a causal impact.",
        size=10.5,
        lead=14,
        limit=738,
    )
    para(
        755,
        "The randomized fee test also gives no clear evidence of daytime spillover. The difference is +0.033 day orders per assigned user (p = 0.275).",
        size=10.5,
        lead=14,
        color=ink,
        limit=780,
    )
    c.showPage()


def outlook():
    header(
        "06   /   Operating plan",
        "Where could paid nights work?",
        "Imagine every customer paid the ₹25 night fee. Scale each city's control contribution before store costs to all assigned users there. Keep all 56 nights and all enabled stores.",
    )
    table(
        154,
        ["City", "Actual / night¹", "Needed¹", "Actual CM", "Paid CM", "Paid CM 95% range"],
        [
            [
                r.city,
                f"{2300 / r.rent:.1f}",
                f"{2300 / (r.cm_order + r.rent):.1f}",
                f"{r.total_cm:,.0f}",
                f"{s.projected:,.0f}",
                f"[{s.low:,.0f}, {s.high:,.0f}]",
            ]
            for r, s in zip(city.itertuples(), paid.itertuples())
        ],
        [89, 87, 63, 80, 80, 145],
        25,
        9.8,
        [],
        [3, 4],
    )
    para(
        300,
        "¹ Orders per enabled store-night at the observed mix. Needed volume equals ₹2,300 divided by contribution before store costs. The last three columns are total INR across eight weeks.",
        size=10,
        lead=14,
        limit=335,
    )
    note(
        349,
        f"Even with the fee, the network projects to a ₹{abs(paid.projected.sum()):,.0f} loss",
        "Bengaluru clears zero. Mumbai's range spans zero. The other cities need a smaller footprint or higher demand. City intervals capture sampling noise only. Full rollout could change congestion, demand or service quality.",
        89,
    )
    heading(471, "Four-week forecast if the current offer stays")
    table(
        489,
        ["Week", "Starts", "Night orders", "Low case", "High case"],
        [
            [f"W{r.week}", r.start, f"{r.forecast:,.0f}", f"{r.low:,.0f}", f"{r.high:,.0f}"]
            for r in fc.itertuples()
        ],
        [70, 110, 120, 115, 115],
        23,
        10,
    )
    para(
        629,
        f"Plan for {fc.forecast.sum():,.0f} orders over four weeks under today's policy. Last week's count had the lowest one-step mean absolute error over W13-16 ({bt.iloc[0].mae:.0f} orders). The three-, two- and four-week averages missed by 57.25, 77.50 and 89.13 orders on average.",
        size=10.8,
        lead=15,
        limit=678,
    )
    para(
        699,
        "The low and high cases move demand by twice the winning model's backtest RMSE. Four errors cannot calibrate prediction intervals or measure seasonal effects. Model selection used those same four weeks, so error estimates may be optimistic.",
        size=10.8,
        lead=15,
        limit=745,
    )
    txt(
        L,
        768,
        "Reforecast weekly and reset the baseline after any change to fees or coverage.",
        10.7,
        "B",
        teal,
        width=A,
    )
    c.showPage()


def queries(start):
    prefix = "07" if start == 0 else "08"
    header(
        prefix + "   /   Answer table",
        f"Questions {start + 1:02d} to {start + 6:02d}",
        "The SQL below runs against sql/model.sql. Results use delivery placement time since 28 Sep unless marked otherwise. Money is in INR. Rounding follows aggregation.",
    )
    y = 156
    for a in ans[start : start + 6]:
        lines = a["sql"].splitlines()
        height = 56 + 11 * len(lines) + (15 if a["id"] == "02" else 0)
        rect(L, y, A, height, pale, 6)
        txt(L + 11, y + 18, a["id"], 10, "B", teal)
        txt(L + 41, y + 18, a["question"], 10.7, "B", ink, width=A - 50)
        values = [a["answer"]]
        if a["id"] == "02":
            parts = a["answer"].split(" · ")
            values = ["    /    ".join(parts[:2]), "    /    ".join(parts[2:])]
        for j, v in enumerate(values):
            txt(L + 41, y + 35 + j * 15, v, 11, "B", blue, width=A - 53)
        for j, line in enumerate(lines):
            txt(L + 41, y + 52 + (len(values) - 1) * 15 + 11 * j, line, 9.2, "M", muted, width=A - 53)
        y += height + 10
    assert y < 787, y
    if start == 0:
        note(
            y + 4,
            "How the underlying tables work",
            "Launched contains one row per valid delivery with its refund amount, if any. The ledger adds one cost entry per enabled store-night with zero orders. An empty night still reduces contribution.",
            81,
        )
    else:
        para(
            y + 12,
            "Q10 includes 123 duplicate refund events. The remaining 3,579 duplicates are purchase rows. Q11 is counted before filtering or deduplication.",
            size=10.3,
            lead=14,
            limit=780,
        )
    c.showPage()


def methods():
    header(
        "09   /   Methods & AI review",
        "What the evidence can support",
        "The fee was randomized at customer level. The launch itself was common to every city. The data support different conclusions for those two decisions.",
    )
    heading(175, "How uncertainty was calculated")
    for y, title, body in [
        (
            206,
            "One row per assigned customer",
            "Use the difference in sample means. Add the two arm-level sample variances divided by their respective user counts, then take the square root. Use two-sided normal tests and 95% intervals. The relative lift interval uses the log ratio of arm means.",
        ),
        (
            298,
            "Order-based outcomes",
            "For each arm, estimate R = sum(Y) / sum(X). Use (Y - R × X) / mean(X) per customer to estimate sampling variance. This keeps repeat orders together. Booked cost shares are treated as observed, so shared store shocks may add uncertainty.",
        ),
        (
            390,
            "Checks and limits",
            "The sensitivity regression uses heteroskedasticity-robust HC1 errors. Frequency is the focal outcome. Other intervals and p-values are exploratory, without multiplicity correction. The results assume limited spillovers and reliable assignment. Eight weeks cannot establish durable retention.",
        ),
    ]:
        txt(L, y, title, 11.8, "B", blue)
        para(y + 19, body, size=10.8, lead=14.5, limit=y + 69)
    heading(493, "Where AI helped and where it went wrong")
    para(
        518,
        "Codex helped profile the files, implement the SQL and user-level tests, and build the dashboard and report. One early AI check tried to join refund IDs directly to purchase IDs. All 10,128 raw refund rows appeared unmatched.",
        size=11,
        lead=15,
        limit=565,
    )
    para(
        586,
        "Inspecting examples exposed the -R suffix. The corrected pipeline first deduplicates complete event IDs, then strips the suffix on refunds. All 10,005 unique adjustments match delivered parents. The build checks the parent, time, amount, customer and store.",
        size=11,
        lead=15,
        limit=634,
    )
    note(
        662,
        "How to challenge the result",
        "Run verify.py against the raw files. A separate pandas calculation reconstructs the twelve answers, including city ranks and fixed costs. The dashboard tests exercise the filters and drill-down. The input fingerprints, SQL, detailed estimates and backtest errors are preserved in the repository.",
        104,
    )
    c.showPage()


if __name__ == "__main__":
    memo()
    quality()
    economics()
    experiment()
    novelty()
    outlook()
    queries(0)
    queries(6)
    methods()
    c.save()
    print(PDF)
