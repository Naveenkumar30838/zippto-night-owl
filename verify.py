"""Independent raw-file check of every answer, plus a zero-volume regression test."""

import argparse
import hashlib
import itertools
import json
from math import erfc, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
from pypdf import PdfReader

from metrics import metrics, subset

ROOT = Path(__file__).resolve().parent
R = ROOT / "results"


def verify(folder):
    for src, h in json.loads((R / "inputs.json").read_text()).items():
        assert hashlib.sha256((folder / src).read_bytes()).hexdigest() == h, f"Input changed: {src}"
    raw = pd.read_csv(folder / "orders.csv")
    utc = raw.source_system.eq("legacy_pos")
    # This independent path uses source labels, time-zone conversion and city aliases.
    ts = pd.to_datetime(raw.created_at[~utc]).dt.tz_localize("Asia/Kolkata")
    legacy = pd.to_datetime(raw.created_at[utc], utc=True).dt.tz_convert("Asia/Kolkata")
    raw["ts"] = pd.concat([ts, legacy]).sort_index()
    canonical = (
        raw.city.str.strip()
        .str.title()
        .replace(
            {
                "Blr": "Bengaluru",
                "Bangalore": "Bengaluru",
                "Bombay": "Mumbai",
                "Hyd": "Hyderabad",
                "Gurgaon": "Gurugram",
            }
        )
    )
    raw["city"] = canonical
    d = raw.drop_duplicates("order_id", keep="last").set_index("order_id")
    refund = d.loc[d.status.eq("REFUNDED"), "gmv"].rename(index=lambda k: k.split("-")[0])
    delivered = d[d.status.eq("DELIVERED") & ~d.is_test].copy()
    assert refund.index.isin(delivered.index).all()
    delivered["returned"] = -refund.reindex(delivered.index, fill_value=0)
    a = delivered.loc[delivered.ts.ge(pd.Timestamp("2026-09-28", tz="Asia/Kolkata"))].copy()
    a["night"] = a.ts.dt.hour.between(0, 3)
    costs = json.loads((folder / "cost_sheet.json").read_text())
    rates = pd.read_csv(folder / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
    a["base"] = (
        (a.gmv - a.discount) * costs["gross_margin_on_goods"]
        + a.delivery_fee
        - (a.ts.dt.hour.map(rates) + costs["packaging_cost_per_order"])
    )
    stores = pd.read_csv(folder / "stores.csv")
    daily = (
        stores[stores.night_enabled].groupby("city").size()
        * costs["night_store_cost_per_store_per_night_inr"]
    )
    fixed = daily * 8 * 7
    night, day = a[a.night], a[~a.night]
    city_net = (a.gmv - a.returned).groupby(a.city).sum().sort_values(ascending=False)
    cm_city = (night.groupby("city").base.sum() - fixed) / night.groupby("city").size()
    counts = night.customer_id.value_counts()
    assign = pd.read_csv(folder / "experiment_assignment.csv").set_index("customer_id")
    rates = counts.reindex(assign.index, fill_value=0).groupby(assign.experiment_group).mean()
    expected = [
        [[len(delivered)]],
        [[i + 1, k, v] for i, (k, v) in enumerate(city_net.items())],
        [[100 * len(night) / len(a)]],
        [[k, g.gmv.mean()] for k, g in [("Night", night), ("Day", day)]],
        [
            [k, 100 * g.delivered_minutes.le(g.promised_minutes).mean()]
            for k, g in [("Night", night), ("Day", day)]
        ],
        [["Night", (night.base.sum() - fixed.sum()) / len(night)], ["Day", day.base.mean()]],
        [[cm_city.idxmin(), cm_city.min()]],
        [[100 * counts.ge(2).mean()]],
        [[k, 100 * g.returned.sum() / g.gmv.sum()] for k, g in [("Night", night), ("Day", day)]],
        [[raw.order_id.duplicated().sum()]],
        [[utc.sum()]],
        [[rates.free_delivery, rates.control, 100 * (rates.free_delivery / rates.control - 1)]],
    ]
    answers = json.loads((R / "answers.json").read_text(encoding="utf8"))
    assert len(answers) == 12
    for i, (answer, check) in enumerate(zip(answers, expected), 1):
        assert int(answer["id"]) == i and len(answer["rows"]) == len(check)
        for sqlrow, vals in zip(answer["rows"], check):
            assert len(sqlrow) == len(vals)
            for x, y in zip(sqlrow.values(), vals):
                if isinstance(y, str):
                    assert x == y
                else:
                    np.testing.assert_allclose(x, y, rtol=1e-11, atol=1e-9)
        print("PASS", answer["id"], answer["answer"])
    view = pd.read_parquet(R / "orders.parquet")
    assert len(view) == len(a) and not {"customer_id", "rider_id", "order_id", "created_at"} & set(
        view.columns
    )
    # Reconcile volumes, buyer counts, service, refunds and contribution across 128 slices.
    a["wk"] = 9 + ((a.ts.dt.tz_localize(None) - pd.Timestamp("2026-09-28")).dt.days // 7)
    a["arm"] = a.customer_id.map(assign.experiment_group)
    a["band"] = a.night.map({True: "Night", False: "Day"})
    a["date"] = a.ts.dt.date
    shares = a.groupby(["store_id", "date", "band"]).gmv.transform("size")
    a["cm"] = a.base - (costs["night_store_cost_per_store_per_night_inr"] / shares).where(a.night, 0)
    a["on_time"] = a.delivered_minutes.le(a.promised_minutes).astype(int)
    a = a.rename(columns={"returned": "refund", "customer_id": "buyer"})

    def aggregate(frame):
        return frame.groupby(["city", "arm", "band", "wk"]).agg(
            orders=("gmv", "size"),
            gmv=("gmv", "sum"),
            refund=("refund", "sum"),
            cm=("cm", "sum"),
            buyers=("buyer", "nunique"),
            repeat=("buyer", lambda s: s.value_counts().ge(2).mean()),
            ontime=("on_time", "mean"),
        )

    pd.testing.assert_frame_equal(aggregate(a), aggregate(view), check_dtype=False, atol=1e-7)
    print("PASS 128 fully specified filter combinations")
    verify_dashboard(a, view)
    verify_experiment(a, assign, fixed.sum())
    # Repeat the primary trial comparison directly with zeros included.
    user_count = counts.reindex(assign.index, fill_value=0)
    groups = user_count.groupby(assign.experiment_group)
    se = np.sqrt((groups.var() / groups.size()).sum())
    primary = pd.read_csv(R / "effects.csv").iloc[0]
    np.testing.assert_allclose([primary.se, primary.delta], [se, rates.free_delivery - rates.control])
    print("PASS randomized denominator and primary standard error")
    pdf = ROOT / "output/pdf/night-owl.pdf"
    assert pdf.is_file(), "The release requires the PDF. Run report.py first."
    if pdf.is_file():
        pages = PdfReader(pdf).pages
        assert len(pages) == 9 and "CFO MEMO" in pages[0].extract_text()
        extracted = "".join("".join(z.extract_text().split()) for z in pages[6:8])
        for ans in answers:
            for segment in ans["answer"].split(" · "):
                assert "".join(segment.split()) in extracted, segment
            assert "".join(ans["sql"].split()) in extracted, ans["id"]
        print("PASS PDF values and SQL for Q01–12")


def verify_dashboard(raw, view):
    """Check the live filter function, including every subtotal and the grand total."""
    checked = 0
    dims = ["city", "arm", "band", "wk"]
    for n in range(5):
        for group in itertools.combinations(dims, n):
            slices = raw.groupby(list(group)) if group else [((), raw)]
            for vals, frame in slices:
                opts = dict(zip(group, vals))
                result = metrics(subset(view, **opts))
                buyers = frame.buyer.nunique()
                returning = frame.loc[frame.buyer.duplicated(), "buyer"].nunique()
                count = len(frame)
                expected = [
                    count,
                    frame.gmv.sum(),
                    frame.gmv.sum() / count,
                    frame.cm.sum() / count,
                    100 * returning / buyers,
                    100 * frame.on_time.sum() / count,
                    buyers,
                    frame.cm.sum(),
                    (frame.gmv - frame.refund).sum(),
                    100 * frame.refund.sum() / frame.gmv.sum(),
                    frame.refund.sum(),
                    (frame.refund > 0).sum(),
                ]
                labels = [
                    "Orders",
                    "GMV",
                    "AOV",
                    "CM / order",
                    "Repeat %",
                    "On time %",
                    "Buyers",
                    "Total CM",
                    "Net GMV",
                    "Refund %",
                    "Refunds",
                    "Refunded orders",
                ]
                np.testing.assert_allclose(
                    [result[k] for k in labels], expected, atol=1e-7, rtol=1e-12, err_msg=str(opts)
                )
                checked += 1
    assert checked == 405
    print("PASS all 405 dashboard selections including subtotals, 12 metrics each")


def verify_experiment(d, assign, fixed):
    """Alternate check via the two-variable covariance formula for ratios."""
    night, day = d[d.night], d[~d.night]

    def users(series):
        return series.reindex(assign.index, fill_value=0)

    counts = users(night.groupby("buyer").size())
    buyers = counts.gt(0).astype(int)
    spend = users(night.groupby("buyer").gmv.sum())
    variable = users(night.groupby("buyer").base.sum())
    booked = users(night.groupby("buyer").cm.sum())
    days = users(day.groupby("buyer").size())
    daytime = users(day.groupby("buyer").base.sum())
    mask = assign.experiment_group.eq("free_delivery")

    def confirm(row, y, x=None):
        means, variances = [], []
        for side in [~mask, mask]:
            yy = y[side].to_numpy()
            if x is None:
                means.append(yy.mean())
                variances.append(yy.var(ddof=1) / len(yy))
            else:
                xx = x[side].to_numpy()
                means.append(yy.mean() / xx.mean())
                grad = np.array([1 / xx.mean(), -yy.mean() / xx.mean() ** 2])
                variances.append(grad @ np.cov(yy, xx) @ grad / len(yy))
        delta = means[1] - means[0]
        se = sqrt(sum(variances))
        p = erfc(abs(delta / se) / sqrt(2))
        actual = [row.control, row.free, row.delta, row.se, row.low, row.high, row.p]
        expected = [*means, delta, se, delta - 1.96 * se, delta + 1.96 * se, p]
        np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=1e-10, err_msg=str(row.metric))

    obs = [
        (counts,),
        (100 * buyers,),
        (counts, buyers),
        (spend, counts),
        (variable - fixed / len(assign),),
        (variable,),
        (booked, counts),
        (days,),
        (variable + daytime - fixed / len(assign),),
    ]
    for r, args in zip(pd.read_csv(R / "effects.csv").itertuples(), obs, strict=True):
        confirm(r, *args)
    byweek = pd.read_csv(R / "weekly.csv")
    volumes = []
    for r in byweek.itertuples():
        deliveries = night.loc[night.wk == r.metric]
        volumes.append(len(deliveries))
        assert len(deliveries) == r.volume
        confirm(r, users(deliveries.groupby("buyer").size()))
    early = users(night.loc[night.wk <= 12].groupby("buyer").size()) / 4
    late = counts / 4 - early
    for row, y in zip(
        pd.read_csv(R / "novelty.csv").itertuples(), [early, late, late - early], strict=True
    ):
        confirm(row, y)
    print("PASS nine experiment outcomes, eight weekly estimates and three novelty contrasts")
    series = pd.Series(volumes)
    backtest = pd.read_csv(R / "backtest.csv")
    for row in backtest.itertuples():
        errors = (series - series.shift(1).rolling(row.weeks).mean()).iloc[-4:]
        np.testing.assert_allclose([errors.abs().mean(), (errors**2).mean() ** 0.5], [row.mae, row.rmse])
    forecast = pd.read_csv(R / "forecast.csv")
    assert len(forecast) == 4 and list(forecast.week) == list(range(17, 21))
    np.testing.assert_allclose(
        forecast.forecast, series.tail(int(backtest.loc[backtest.mae.idxmin(), "weeks"])).mean()
    )
    print("PASS four rolling forecast benchmarks and the four-week baseline")


def edge_cases(folder):
    from build import model

    db, _ = model(folder)
    # Isolated in-memory database. Simulate one more enabled store that never sells.
    db.execute("INSERT INTO stores VALUES ('EMPTY','Mumbai',true)")
    db.execute("""INSERT INTO raw_orders SELECT * REPLACE ('BOUNDARY' AS order_id,
                '2026-09-27T18:30:00Z' AS created_at, 'legacy_pos' AS source_system)
                FROM raw_orders WHERE NOT is_test AND status='DELIVERED' AND store_id='SMUM00' LIMIT 1""")
    db.execute("""INSERT INTO raw_orders SELECT * REPLACE ('FOUR' AS order_id,
                '2026-09-27T22:30:00Z' AS created_at) FROM raw_orders WHERE order_id='BOUNDARY'""")
    model_sql = (ROOT / "sql/model.sql").read_text(encoding="utf8")
    # Re-create the derived tables based on the augmented inputs.
    for v in ["ledger", "launched"]:
        db.execute(f"DROP VIEW {v}")
    for t in [
        "users",
        "detail",
        "economics",
        "store_nights",
        "delivered",
        "refunds",
        "events",
        "normalized",
    ]:
        db.execute(f"DROP TABLE {t}")
    db.execute(model_sql)
    assert db.execute(
        "SELECT order_id,band,wk FROM launched WHERE order_id IN ('BOUNDARY','FOUR') ORDER BY 1"
    ).fetchall() == [("BOUNDARY", "Night", 9), ("FOUR", "Day", 9)]
    assert db.execute("SELECT count(*),sum(fixed) FROM store_nights WHERE volume=0").fetchall() == [
        (56, 128800)
    ]
    assert db.execute("SELECT sum(fixed) FROM ledger WHERE band='Night'").fetchall() == [(2189600,)]
    np.testing.assert_allclose(
        db.execute("SELECT sum(allocated) FROM detail").fetchall()[0][0], 2189600, atol=0.01, rtol=0
    )
    print("PASS boundary conversion and 56 synthetic empty store-nights")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT / "data")
    folder = parser.parse_args().folder
    verify(folder)
    edge_cases(folder)
