"""Independent raw-file check of every answer, plus a zero-volume regression test."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from pypdf import PdfReader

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
    print("PASS all 128 filter combinations")
    # Repeat the primary trial comparison directly with zeros included.
    user_count = counts.reindex(assign.index, fill_value=0)
    groups = user_count.groupby(assign.experiment_group)
    se = np.sqrt((groups.var() / groups.size()).sum())
    primary = pd.read_csv(R / "effects.csv").iloc[0]
    np.testing.assert_allclose([primary.se, primary.delta], [se, rates.free_delivery - rates.control])
    print("PASS randomized denominator and primary standard error")
    pdf = ROOT / "output/pdf/night-owl.pdf"
    if pdf.is_file():
        pages = PdfReader(pdf).pages
        assert len(pages) == 9 and "CFO MEMO" in pages[0].extract_text()
        extracted = "".join("".join(z.extract_text().split()) for z in pages[6:8])
        for ans in answers:
            for segment in ans["answer"].split(" · "):
                assert "".join(segment.split()) in extracted, segment
            assert "".join(ans["sql"].split()) in extracted, ans["id"]
        print("PASS PDF values and SQL for Q01–12")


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
