"""Inference uses the randomized unit. No order-level independence assumption."""

import json

import numpy as np
import pandas as pd
from scipy import stats


def compare(label, treated, y, denominator=None):
    """Difference of means or ratios of totals. Linearize each ratio by user."""
    y = np.asarray(y, float)
    x = np.ones_like(y) if denominator is None else np.asarray(denominator, float)
    means, variances = [], []
    for mask in [~treated, treated]:
        estimate = y[mask].sum() / x[mask].sum()
        influence = (y[mask] - estimate * x[mask]) / x[mask].mean()
        means.append(estimate)
        variances.append(influence.var(ddof=1) / mask.sum())
    delta = means[1] - means[0]
    se = np.sqrt(sum(variances))
    return {
        "metric": label,
        "control": means[0],
        "free": means[1],
        "delta": delta,
        "se": se,
        "low": delta - 1.96 * se,
        "high": delta + 1.96 * se,
        "p": 2 * stats.norm.sf(abs(delta / se)),
    }


def experiment(db, out):
    u = db.execute("SELECT * FROM users ORDER BY customer_id").df().set_index("customer_id")
    t = u.arm.eq("free_delivery").to_numpy()
    n = u.nights
    fixed = db.execute("SELECT sum(fixed) FROM store_nights").fetchone()[0]
    u["fixed_share"] = fixed / len(u)
    u["booked"] = (
        db.execute("""SELECT customer_id, sum(cm) AS booked FROM detail
                          WHERE band='Night' GROUP BY customer_id""")
        .df()
        .set_index("customer_id")
        .booked
    )
    u["booked"] = u.booked.fillna(0)
    u["buyers"] = (n > 0).astype(int)
    u.groupby("arm").agg(
        assigned=("arm", "size"),
        buyers=("buyers", "sum"),
        orders=("nights", "sum"),
        gmv=("spend", "sum"),
        variable_cm=("vcm", "sum"),
    ).to_csv(out / "arms.csv")
    # Holding the network open, the same fixed cost per assigned user cancels.
    effects = [
        compare("Night orders / user", t, n),
        compare("Night conversion (pp)", t, 100 * u.buyers),
        compare("Orders / night buyer", t, n, u.buyers),
        compare("Night AOV", t, u.spend, n),
        compare("Night CM / user", t, u.vcm - u.fixed_share),
        compare("Variable CM / user", t, u.vcm),
        compare("Booked CM / order", t, u.booked, n),
        compare("Day orders / user", t, u.days),
        compare("All CM / user", t, u.vcm + u.day_cm - u.fixed_share),
    ]
    pd.DataFrame(effects).to_csv(out / "effects.csv", index=False)
    f, c = n[t], n[~t]
    ratio = f.mean() / c.mean()
    log_se = np.sqrt(f.var() / len(f) / f.mean() ** 2 + c.var() / len(c) / c.mean() ** 2)
    meta = {
        "srm_p": stats.chisquare([t.sum(), (~t).sum()]).pvalue,
        "city_p": stats.chi2_contingency(pd.crosstab(u.city, u.arm))[1],
        "lift": (ratio - 1) * 100,
        "lift_low": (ratio * np.exp(-1.96 * log_se) - 1) * 100,
        "lift_high": (ratio * np.exp(1.96 * log_se) - 1) * 100,
    }
    balance = []
    for k, x in {
        "Pre orders": u.pre,
        "Pre GMV": u.pre_gmv,
        "Tenure (days)": u.tenure,
        **{city: 100 * u.city.eq(city) for city in sorted(u.city.unique())},
    }.items():
        row = compare(k, t, x)
        row["smd"] = row["delta"] / np.sqrt((x[t].var() + x[~t].var()) / 2)
        balance.append(row)
    pd.DataFrame(balance).to_csv(out / "balance.csv", index=False)
    # Sensitivity to chance imbalance. Additive OLS, user-level HC1 sandwich SE.
    cov = pd.get_dummies(u[["pre", "pre_gmv", "tenure", "city"]], drop_first=True, dtype=float)
    design = np.column_stack([np.ones(len(t)), t, (cov - cov.mean()) / cov.std()])
    inv = np.linalg.inv(design.T @ design)
    adjusted = []
    for name, outcome in [("Night orders / user", n), ("Night CM / user", u.vcm - u.fixed_share)]:
        beta = inv @ (design.T @ outcome.to_numpy(float))
        residual = outcome.to_numpy(float) - design @ beta
        se = np.sqrt(
            np.sum(((design @ inv[:, 1]) * residual) ** 2) * len(t) / (len(t) - design.shape[1])
        )
        adjusted.append(
            {"metric": name, "delta": beta[1], "low": beta[1] - 1.96 * se, "high": beta[1] + 1.96 * se}
        )
    pd.DataFrame(adjusted).to_csv(out / "adjusted.csv", index=False)
    by_week = db.execute("""SELECT customer_id, wk, count(*) AS orders FROM launched
                        WHERE band='Night' GROUP BY ALL""").df()
    w = by_week.pivot(index="customer_id", columns="wk", values="orders").reindex(u.index).fillna(0)
    weekly = pd.DataFrame(compare(int(k), t, w[k]) for k in w)
    weekly["lift_pct"] = 100 * weekly.delta / weekly.control
    weekly["volume"] = w.sum().astype(int).to_numpy()
    weekly.to_csv(out / "weekly.csv", index=False)
    early, late = w.loc[:, 9:12].mean(axis=1), w.loc[:, 13:16].mean(axis=1)
    pd.DataFrame(
        [
            compare("W09-12", t, early),
            compare("W13-16", t, late),
            compare("Late minus early", t, late - early),
        ]
    ).to_csv(out / "novelty.csv", index=False)
    # Descriptive cohorts use all assigned customers, including day non-buyers.
    u.groupby(n.gt(0).map({True: "Night buyer", False: "No night order"})).agg(
        users=("arm", "size"),
        before=("pre", "mean"),
        after=("days", "mean"),
        any_day=("days", lambda s: s.gt(0).mean()),
    ).to_csv(out / "daytime.csv", index_label="cohort")
    diff = [
        compare("Post-launch day gap", u.buyers.eq(1), u.days),
        compare("Pre-launch day gap", u.buyers.eq(1), u.pre),
        compare("Change in day gap", u.buyers.eq(1), u.days - u.pre),
    ]
    pd.DataFrame(diff).to_csv(out / "day_gap.csv", index=False)
    (out / "experiment.json").write_text(json.dumps(meta, indent=2))
    # Project the control group's per-assignee economics to everyone in the city.
    # Keep the full observed network open. The uncertainty is sampling only.
    fixed_city = db.execute("SELECT city, sum(fixed) AS cost FROM store_nights GROUP BY city").df()
    projection = []
    for city, cost in fixed_city.sort_values("city").values:
        local = u[u.city.eq(city)]
        paid = local[local.arm.eq("control")]
        post = len(local) * paid.vcm.mean() - cost
        se = len(local) * paid.vcm.sem()
        projection.append(
            {
                "city": city,
                "users": len(local),
                "controls": len(paid),
                "paid_orders": len(local) * paid.nights.mean(),
                "observed": local.vcm.sum() - cost,
                "projected": post,
                "low": post - 1.96 * se,
                "high": post + 1.96 * se,
            }
        )
    pd.DataFrame(projection).to_csv(out / "full_fee.csv", index=False)
    return weekly.volume.to_numpy()


def forecast(volumes, out):
    """Short series. Rolling one-week origins, followed by a flat local level."""
    methods = {"Last week": 1, "Two-week mean": 2, "Three-week mean": 3, "Four-week mean": 4}
    scores = []
    for name, window in methods.items():
        errors = [volumes[i] - volumes[i - window : i].mean() for i in range(4, 8)]
        scores.append(
            dict(
                model=name,
                weeks=window,
                mae=np.abs(errors).mean(),
                rmse=np.sqrt(np.mean(np.square(errors))),
                **{f"W{k + 13}_error": x for k, x in enumerate(errors)},
            )
        )
    scores = pd.DataFrame(scores).sort_values("mae")
    scores.to_csv(out / "backtest.csv", index=False)
    k = int(scores.iloc[0].weeks)
    level = volumes[-k:].mean()
    # Planning range, not a calibrated interval. Stress by twice out-of-fold RMSE.
    stress = 2 * scores.iloc[0].rmse
    pd.DataFrame(
        {
            "week": range(17, 21),
            "start": pd.date_range("2026-11-23", periods=4, freq="7D"),
            "forecast": level,
            "low": max(0, level - stress),
            "high": level + stress,
        }
    ).to_csv(out / "forecast.csv", index=False)


def analyze(db, out):
    forecast(experiment(db, out), out)
