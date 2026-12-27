"""Rebuild all analysis artifacts from the original Zippto v1.1 directory."""

import argparse
import filecmp
import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
SQL = ROOT / "sql"


def model(folder):
    db = duckdb.connect()
    # Stable aggregation order keeps repeated exports identical on the same machine.
    db.execute("SET threads = 1")
    # Let DuckDB spill large intermediates on low-memory development machines.
    db.execute("SET memory_limit = '480MB'")
    db.execute("SET preserve_insertion_order = false")
    hashes = {}
    for name, table in [
        ("orders", "raw_orders"),
        ("stores", "stores"),
        ("riders", "riders"),
        ("customers", "customers"),
        ("experiment_assignment", "assignment"),
        ("cost_rider_by_hour", "hourly"),
        ("cost_sheet", "costs"),
    ]:
        src = folder / (name + (".json" if name == "cost_sheet" else ".csv"))
        with src.open("rb") as data:
            hashes[src.name] = hashlib.file_digest(data, "sha256").hexdigest()
        if name == "cost_sheet":
            # v1.1 contains a single 324-byte object. Bound the JSON reader's buffers.
            reader = "read_json_auto(?, maximum_object_size=65536)"
        elif name == "orders":
            reader = """read_csv(?, max_line_size=8192, types={'created_at':'VARCHAR', 'gmv':'DECIMAL(12,2)',
                      'discount':'DECIMAL(12,2)', 'delivery_fee':'DECIMAL(12,2)'})"""
        else:
            reader = "read_csv(?, max_line_size=8192)"
        db.execute(f"CREATE TABLE {table} AS SELECT * FROM {reader}", [str(src)])
    db.execute((SQL / "model.sql").read_text(encoding="utf8"))
    return db, hashes


def audit(db, out):
    def one(sql):
        return db.execute(sql).fetchone()[0]

    checks = {
        "Missing event fields": """SELECT count(*) FROM raw_orders
            WHERE order_id IS NULL OR customer_id IS NULL OR store_id IS NULL OR created_at IS NULL
               OR source_system IS NULL OR status IS NULL OR gmv IS NULL OR is_test IS NULL""",
        "Invalid event type": """SELECT count(*) FROM raw_orders
            WHERE status NOT IN ('DELIVERED','REFUNDED','CANCELLED')
               OR (status='REFUNDED')<>ends_with(order_id,'-R')""",
        "Invalid rider cost schedule": """SELECT abs(24-count(*)) + abs(24-count(DISTINCT hour))
            + count(*) FILTER (hour NOT BETWEEN 0 AND 23 OR rider_cost_per_order<0
                               OR rider_cost_per_order IS NULL) FROM hourly""",
        "Invalid cost sheet": """SELECT abs(1-count(*)) + count(*) FILTER (
            gross_margin_on_goods NOT BETWEEN 0 AND 1 OR packaging_cost_per_order<0
            OR night_store_cost_per_store_per_night_inr<0 OR gross_margin_on_goods IS NULL
            OR packaging_cost_per_order IS NULL OR night_store_cost_per_store_per_night_inr IS NULL) FROM costs""",
        "Invalid assignment arms": """SELECT abs(count(DISTINCT experiment_group)-2)
            + count(*) FILTER (experiment_group IS NULL OR experiment_group NOT IN ('control','free_delivery'))
            FROM assignment""",
        "Repeated stores": "SELECT count(*)-count(DISTINCT store_id) FROM stores",
        "Repeated riders": "SELECT count(*)-count(DISTINCT rider_id) FROM riders",
        "Invalid store schedule": "SELECT count(*) FROM stores WHERE night_enabled IS NULL OR city IS NULL",
        "Conflicting event payloads": "SELECT count(*)-count(DISTINCT order_id) FROM events",
        "Unresolved stores": "SELECT count(*) FROM normalized WHERE city IS NULL",
        "Unexpected clock source": """SELECT count(*) FROM normalized WHERE
            (source_system='legacy_pos') <> utc_stamp OR source_system NOT IN ('app','legacy_pos')""",
        "Invalid refunds": """SELECT count(*) FROM events e LEFT JOIN delivered d
            ON e.order_id = d.order_id || '-R' WHERE e.status='REFUNDED' AND
            (d.order_id IS NULL OR e.gmv>=0 OR e.customer_id<>d.customer_id
            OR e.store_id<>d.store_id OR -e.gmv>d.gmv OR e.ist<d.ist)""",
        "Invalid deliveries": """SELECT count(*) FROM delivered WHERE wk NOT BETWEEN 1 AND 16
            OR arm IS NULL OR on_time IS NULL OR variable_cm IS NULL OR discount > gmv
            OR gmv<=0 OR (band='Night' AND wk<9)""",
        "Non-eligible nights": """SELECT count(*) FROM events WHERE hour(ist)<4
            AND NOT night_enabled AND status='DELIVERED' AND NOT is_test""",
        "Repeated delivery key": "SELECT count(*)-count(DISTINCT order_id) FROM delivered",
        "Missing assignments or customers": """SELECT count(*) FROM customers FULL JOIN assignment
            USING(customer_id) WHERE signup_date IS NULL OR assigned_at IS NULL
            OR assigned_at<>DATE '2026-09-28' OR signup_date>assigned_at""",
        "Repeated assignment": "SELECT count(*)-count(DISTINCT customer_id) FROM assignment",
        "Repeated customer": "SELECT count(*)-count(DISTINCT customer_id) FROM customers",
        "Unexpected fee": """SELECT count(*) FROM launched WHERE delivery_fee <>
            CASE WHEN band='Day' THEN 15 WHEN arm='control' THEN 25 ELSE 0 END""",
        "Location mismatch": """SELECT count(*) FROM delivered d LEFT JOIN riders r USING(rider_id)
            LEFT JOIN customers c USING(customer_id)
            WHERE r.city IS DISTINCT FROM d.city OR c.city IS DISTINCT FROM d.city""",
        "Missing or extra calendar entries": """SELECT count(*)-56*(SELECT count(*) FROM stores
            WHERE night_enabled) FROM store_nights""",
    }
    failures = {k: one(v) for k, v in checks.items()}
    if any(failures.values()):
        raise ValueError(failures)
    pd.DataFrame(list(failures.items()), columns=["check", "exceptions"]).to_csv(
        out / "checks.csv", index=False
    )
    stats = {
        "rows": "SELECT count(*) FROM normalized",
        "exact_extras": "SELECT count(*)-(SELECT count(*) FROM (SELECT DISTINCT * FROM raw_orders)) FROM raw_orders",
        "utc": "SELECT count(*) FROM normalized WHERE utc_stamp",
        "clock_band_changes": "SELECT count(*) FROM normalized WHERE (hour(ist)<4)<>(hour(wall_clock)<4)",
        "clock_date_changes": "SELECT count(*) FROM normalized WHERE ist::DATE<>wall_clock::DATE",
        "changed_city": "SELECT count(*) FROM normalized WHERE spelling<>city",
        "raw_tests": "SELECT count(*) FROM normalized WHERE is_test",
        "raw_refunds": "SELECT count(*) FROM normalized WHERE status='REFUNDED'",
        "raw_cancel": "SELECT count(*) FROM normalized WHERE status='CANCELLED'",
        "deduped": "SELECT count(*) FROM events",
        "tests": "SELECT count(*) FROM events WHERE is_test",
        "cancels": "SELECT count(*) FROM events WHERE NOT is_test AND status='CANCELLED'",
        "refunds": "SELECT count(*) FROM refunds",
        "refund_launch": "SELECT count(*) FROM launched WHERE refund>0",
        "refund_after_end": "SELECT count(*) FROM events WHERE status='REFUNDED' AND ist::DATE>DATE '2026-11-22'",
        "clean": "SELECT count(*) FROM delivered",
        "launch": "SELECT count(*) FROM launched",
        "nights": "SELECT count(*) FROM launched WHERE band='Night'",
        "buyers": "SELECT count(*) FROM users WHERE nights>=1",
        "repeaters": "SELECT count(*) FROM users WHERE nights>=2",
        "calendar": "SELECT count(*) FROM store_nights",
        "empty": "SELECT count(*) FROM store_nights WHERE volume=0",
        "store_cost": "SELECT sum(fixed) FROM store_nights",
        "margin_rate": "SELECT gross_margin_on_goods FROM costs",
        "fixed": "SELECT night_store_cost_per_store_per_night_inr FROM costs",
    }
    counts = {k: one(v) for k, v in stats.items()}
    if counts["deduped"] != sum(counts[k] for k in ("tests", "cancels", "refunds", "clean")):
        raise ValueError("Unaccounted event status")
    return counts


def format_answer(i, frame):
    v = frame.iloc[0, 0]
    if i in (1, 10, 11):
        return f"{v:,}"
    if i == 2:
        return " · ".join(f"{r}. {c} ₹{g:,.2f}" for r, c, g in frame.values)
    if i in (3, 8):
        return f"{v:.4f}%"
    if i in (4, 6, 7):
        return "   /   ".join(f"{k} ₹{x:,.2f}" for k, x in frame.values)
    if i in (5, 9):
        return "   /   ".join(f"{k} {x:.4f}%" for k, x in frame.values)
    f, c, lift = frame.iloc[0]
    return f"Free {f:.6f}   /   Control {c:.6f}   /   Lift {lift:+.4f}%"


def answers(db, out):
    sql = (SQL / "answers.sql").read_text(encoding="utf8")
    table = []
    md = [
        "# Twelve business questions",
        "",
        "All amounts in INR. W09–16 unless indicated. Q10 and Q11 inspect the raw file.",
        "Run [the model](../sql/model.sql) first via [build.py](../build.py).",
        "",
        "| # | Question | Answer | DuckDB SQL |",
        "|---|---|---|---|",
    ]
    for key, question, query in re.findall(r"-- Q(\d+) \| ([^\n]+)\n([^;]+;)", sql):
        frame = db.execute(query).df()
        answer = format_answer(int(key), frame)
        table.append(
            {
                "id": key,
                "question": question,
                "answer": answer,
                "sql": query,
                "rows": json.loads(frame.to_json(orient="records", double_precision=14)),
            }
        )
        md.append(f"| {key} | {question} | {answer} | `{' '.join(query.split())}` |")
    assert len(table) == 12
    (out / "answers.md").write_text("\n".join(md) + "\n", encoding="utf8")
    pd.DataFrame(table).drop(columns="rows").to_csv(
        out / "answers.csv", index=False, encoding="utf-8-sig"
    )
    (out / "answers.json").write_text(json.dumps(table, ensure_ascii=False, indent=2), encoding="utf8")


def export(db, out):
    for name, query in {
        "economics": "SELECT * FROM economics ORDER BY band DESC, city",
        "spellings": """SELECT spelling, city, count(*) AS raw_rows FROM normalized
                        GROUP BY ALL ORDER BY city, spelling""",
        "duplicates": """SELECT status, count(*) - count(DISTINCT order_id) AS extra
                         FROM raw_orders GROUP BY status ORDER BY status""",
        "calendar": "SELECT * FROM store_nights ORDER BY dt, store_id",
        "service": """SELECT band, count(*) AS orders, sum(gmv) AS gmv, sum(refund) AS refunded,
                      sum(on_time) AS timely, count(distinct customer_id) AS buyers,
                      sum(gmv)-sum(refund) AS net_gmv FROM launched GROUP BY band ORDER BY band DESC""",
    }.items():
        db.execute(query).df().to_csv(out / f"{name}.csv", index=False, float_format="%.8f")
    # Random surrogate IDs let repeat be recomputed for any slice. No raw customer or order IDs.
    detail = db.execute("""SELECT customer_id, city, store_id, dt, wk, hr, band, arm, gmv, refund,
             discount, delivery_fee, on_time, revenue, rider, pack, allocated, cm
             FROM detail ORDER BY order_id""").df()
    uid = pd.factorize(detail.pop("customer_id"), sort=True)[0]
    detail["buyer"] = np.random.default_rng(2026).permutation(uid.max() + 1)[uid].astype("int32")
    detail.to_parquet(out / "orders.parquet", index=False, compression="zstd")
    assert np.isclose(
        detail.cm.sum(), db.execute("SELECT sum(cm) FROM ledger").fetchone()[0], rtol=0, atol=0.01
    ), "Check for a whole city-week without any orders"


def main(folder):
    from analysis import analyze

    OUT.mkdir(exist_ok=True)
    db, hashes = model(folder)
    # Build beside the published files. An open app must never see a partially
    # written Parquet footer or truncated CSV, even when build.py runs locally.
    with TemporaryDirectory(dir=OUT, prefix=".staging-") as work:
        out = Path(work)
        counts = audit(db, out)
        (out / "quality.json").write_text(json.dumps(counts, indent=2))
        (out / "inputs.json").write_text(json.dumps(hashes, indent=2))
        answers(db, out)
        export(db, out)
        analyze(db, out)
        for src in out.iterdir():
            dest = OUT / src.name
            if not dest.exists() or not filecmp.cmp(src, dest, shallow=False):
                src.replace(dest)
    print("Built", counts["clean"], "deliveries and", counts["launch"], "post-launch orders.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT / "data")
    main(parser.parse_args().folder)
