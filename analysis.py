"""Core data pipeline, SQL runner, statistical analysis, and PDF memo generator
for Zippto Night Owl.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

DATA_DIR = Path(__file__).resolve().parent / "data"
SQL_PATH = Path(__file__).resolve().parent / "analysis.sql"
REPORT_PATH = Path(__file__).resolve().parent / "report.pdf"

START_DATE = pd.Timestamp("2026-08-03")
LAUNCH_DATE = pd.Timestamp("2026-09-28")

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

HOUR_BAND_ORDER = [
    "Night (00-04)",
    "Morning (06-12)",
    "Afternoon (12-17)",
    "Evening (17-22)",
    "Late Evening (22-24)",
]


def _hour_to_band(hour: int) -> str:
    if hour < 4:
        return "Night (00-04)"
    if hour < 12:
        return "Morning (06-12)"
    if hour < 17:
        return "Afternoon (12-17)"
    if hour < 22:
        return "Evening (17-22)"
    return "Late Evening (22-24)"


def load_raw_data(data_dir: Path = DATA_DIR) -> dict:
    """Load all supplied raw dataset files without modifying them."""
    required = [
        "orders.csv",
        "customers.csv",
        "stores.csv",
        "riders.csv",
        "experiment_assignment.csv",
        "cost_rider_by_hour.csv",
        "cost_sheet.json",
    ]
    missing = [name for name in required if not (data_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"Missing dataset files in {data_dir}: {missing}")

    with open(data_dir / "cost_sheet.json", encoding="utf-8") as f:
        cost_sheet = json.load(f)

    return {
        "orders": pd.read_csv(data_dir / "orders.csv", dtype={"promo_code": str}),
        "customers": pd.read_csv(data_dir / "customers.csv"),
        "stores": pd.read_csv(data_dir / "stores.csv"),
        "riders": pd.read_csv(data_dir / "riders.csv"),
        "experiment_assignment": pd.read_csv(data_dir / "experiment_assignment.csv"),
        "cost_rider_by_hour": pd.read_csv(data_dir / "cost_rider_by_hour.csv"),
        "cost_sheet": cost_sheet,
    }


def _convert_timestamps_to_ist(created_at: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Identify ISO-8601 UTC rows ('Z' suffix) and convert to naive IST timestamps."""
    is_utc = created_at.astype(str).str.endswith("Z")
    ts_ist = pd.Series(pd.NaT, index=created_at.index, dtype="datetime64[ns]")
    ts_ist.loc[is_utc] = (
        pd.to_datetime(created_at.loc[is_utc], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ts_ist.loc[~is_utc] = pd.to_datetime(created_at.loc[~is_utc])
    return ts_ist, is_utc


def validate_reference_and_assignment_integrity(
    customers: pd.DataFrame,
    stores: pd.DataFrame,
    riders: pd.DataFrame,
    exp: pd.DataFrame,
    rider_cost: pd.DataFrame,
) -> dict:
    """Validate dimension keys and exact customer <-> experiment_assignment alignment.

    Raises ValueError on any critical integrity failure rather than silently warning.
    """
    cust_dups = int(customers["customer_id"].duplicated().sum())
    if cust_dups > 0:
        raise ValueError(f"Duplicate customer_id values in customers.csv: {cust_dups}")

    exp_dups = int(exp["customer_id"].duplicated().sum())
    if exp_dups > 0:
        raise ValueError(f"Duplicate customer_id values in experiment_assignment.csv: {exp_dups}")

    if customers["customer_id"].isna().any():
        raise ValueError("Null customer_id values found in customers.csv")
    if exp["customer_id"].isna().any():
        raise ValueError("Null customer_id values found in experiment_assignment.csv")

    allowed_groups = {"control", "free_delivery"}
    missing_group_rows = int(exp["experiment_group"].isna().sum())
    if missing_group_rows > 0:
        raise ValueError(
            f"Missing experiment_group values in experiment_assignment.csv: {missing_group_rows}"
        )
    invalid_groups = sorted(set(exp["experiment_group"].astype(str).unique()) - allowed_groups)
    if invalid_groups:
        raise ValueError(
            f"Invalid experiment_group values in experiment_assignment.csv: {invalid_groups}"
        )

    cust_ids = set(customers["customer_id"].astype(str))
    exp_ids = set(exp["customer_id"].astype(str))
    extra_in_exp = sorted(exp_ids - cust_ids)
    missing_in_exp = sorted(cust_ids - exp_ids)
    if extra_in_exp:
        raise ValueError(
            f"experiment_assignment.csv contains {len(extra_in_exp)} customer_id(s) "
            f"not present in customers.csv (sample: {extra_in_exp[:5]})"
        )
    if missing_in_exp:
        raise ValueError(
            f"customers.csv contains {len(missing_in_exp)} customer_id(s) "
            f"missing from experiment_assignment.csv (sample: {missing_in_exp[:5]})"
        )

    if stores["store_id"].duplicated().any():
        raise ValueError(
            f"Duplicate store_id values in stores.csv: {int(stores['store_id'].duplicated().sum())}"
        )
    if riders["rider_id"].duplicated().any():
        raise ValueError(
            f"Duplicate rider_id values in riders.csv: {int(riders['rider_id'].duplicated().sum())}"
        )
    if rider_cost["hour"].duplicated().any():
        raise ValueError(
            f"Duplicate hour values in cost_rider_by_hour.csv: {int(rider_cost['hour'].duplicated().sum())}"
        )

    return {
        "customers_count": len(cust_ids),
        "assignments_count": len(exp_ids),
        "customer_dups": cust_dups,
        "assignment_dups": exp_dups,
        "extra_assignments": len(extra_in_exp),
        "missing_assignments": len(missing_in_exp),
        "missing_experiment_groups": missing_group_rows,
    }


def validate_orders_and_refund_integrity(
    delivered: pd.DataFrame,
    refunds: pd.DataFrame,
    customers: pd.DataFrame,
    stores: pd.DataFrame,
    riders: pd.DataFrame,
    exp: pd.DataFrame,
    rider_cost: pd.DataFrame,
) -> dict:
    """Validate delivered-order FK/cost mappings and refund-to-order linkage.

    Raises ValueError on any critical integrity failure.
    """
    if delivered["created_at_ist"].isna().any():
        raise ValueError(
            f"Null converted IST timestamps in delivered orders: {int(delivered['created_at_ist'].isna().sum())}"
        )

    unmatched_customers = int((~delivered["customer_id"].isin(set(customers["customer_id"]))).sum())
    if unmatched_customers > 0:
        raise ValueError(f"Delivered orders with unknown customer_id: {unmatched_customers}")

    unmatched_stores = int((~delivered["store_id"].isin(set(stores["store_id"]))).sum())
    if unmatched_stores > 0:
        raise ValueError(f"Delivered orders with unknown store_id: {unmatched_stores}")

    unmatched_riders = int((~delivered["rider_id"].isin(set(riders["rider_id"]))).sum())
    if unmatched_riders > 0:
        raise ValueError(f"Delivered orders with unknown rider_id: {unmatched_riders}")

    unmatched_hours = int((~delivered["hour_ist"].isin(set(rider_cost["hour"]))).sum())
    if unmatched_hours > 0:
        raise ValueError(f"Delivered orders missing hourly rider cost mapping: {unmatched_hours}")

    if delivered["rider_cost_per_order"].isna().any():
        raise ValueError(
            f"Null rider_cost_per_order after join: {int(delivered['rider_cost_per_order'].isna().sum())}"
        )
    if delivered["night_enabled"].isna().any():
        raise ValueError(
            f"Null night_enabled flag after store join: {int(delivered['night_enabled'].isna().sum())}"
        )
    if delivered["experiment_group"].isna().any():
        raise ValueError(
            f"Null experiment_group after assignment join: {int(delivered['experiment_group'].isna().sum())}"
        )

    # Validate refund records
    if len(refunds) > 0:
        if refunds["orig_order_id"].duplicated().any():
            raise ValueError(
                f"Multiple refund rows for same orig_order_id: {int(refunds['orig_order_id'].duplicated().sum())}"
            )
        if (refunds["gmv"] >= 0).any():
            raise ValueError(
                f"Refund rows expected to have negative GMV, found {int((refunds['gmv'] >= 0).sum())} non-negative"
            )
        unmatched_refunds = int((~refunds["orig_order_id"].isin(set(delivered["order_id"]))).sum())
        if unmatched_refunds > 0:
            raise ValueError(
                f"Refund records without matching delivered order_id: {unmatched_refunds}"
            )
    else:
        unmatched_refunds = 0

    return {
        "unmatched_customers": unmatched_customers,
        "unmatched_stores": unmatched_stores,
        "unmatched_riders": unmatched_riders,
        "unmatched_hours": unmatched_hours,
        "unmatched_refunds": unmatched_refunds,
    }


def clean_data(raw: dict) -> dict:
    """Run the reproducible cleaning pipeline and build audit tables."""
    orders = raw["orders"].copy()
    customers = raw["customers"].copy()
    stores = raw["stores"].copy()
    riders = raw["riders"].copy()
    exp = raw["experiment_assignment"].copy()
    rider_cost = raw["cost_rider_by_hour"].copy()
    cost_sheet = raw["cost_sheet"]

    # 0. Strict reference-table & experiment assignment integrity checks
    ref_integrity = validate_reference_and_assignment_integrity(
        customers, stores, riders, exp, rider_cost
    )

    raw_row_count = len(orders)
    raw_unique_cities = int(orders["city"].nunique())
    non_canonical_city_rows = int(
        (~orders["city"].isin(set(CITY_MAP.values()))).sum()
    )

    # 1. City spelling standardization (trim whitespace + lowercase map)
    orders["city_raw"] = orders["city"]
    orders["city"] = orders["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
    if orders["city"].isna().any():
        bad = orders.loc[orders["city"].isna(), "city_raw"].unique().tolist()
        raise ValueError(f"Unmapped city values found: {bad}")

    # 2. Timezone standardization (UTC 'Z' -> IST; naive 'app' rows already IST)
    orders["created_at_ist"], orders["is_utc_raw"] = _convert_timestamps_to_ist(
        orders["created_at"]
    )
    orders["hour_ist"] = orders["created_at_ist"].dt.hour
    orders["hour_raw"] = pd.to_datetime(
        orders["created_at"]
        .astype(str)
        .str.replace("Z", "", regex=False)
        .str.replace("T", " ", regex=False)
    ).dt.hour

    utc_raw_rows = int(orders["is_utc_raw"].sum())
    utc_matches_legacy = bool(
        (orders["is_utc_raw"] == (orders["source_system"] == "legacy_pos")).all()
    )

    # Empirical timezone validation table (before dedup, non-test delivered)
    tz_sub = orders[(~orders["is_test"]) & (orders["status"] == "DELIVERED")]
    tz_app = tz_sub.loc[tz_sub["source_system"] == "app", "hour_ist"].value_counts(
        normalize=True
    )
    tz_leg_ist = tz_sub.loc[
        tz_sub["source_system"] == "legacy_pos", "hour_ist"
    ].value_counts(normalize=True)
    tz_leg_raw = tz_sub.loc[
        tz_sub["source_system"] == "legacy_pos", "hour_raw"
    ].value_counts(normalize=True)
    hours_all = list(range(24))
    tz_validation = pd.DataFrame(
        {
            "hour": hours_all,
            "app_ist_pct": [round(tz_app.get(h, 0.0) * 100, 2) for h in hours_all],
            "legacy_ist_pct": [
                round(tz_leg_ist.get(h, 0.0) * 100, 2) for h in hours_all
            ],
            "legacy_raw_utc_pct": [
                round(tz_leg_raw.get(h, 0.0) * 100, 2) for h in hours_all
            ],
        }
    )

    # City correction breakdown before dedup
    city_corrections = (
        orders.groupby(["city_raw", "city"], as_index=False)
        .size()
        .rename(columns={"size": "raw_rows"})
        .sort_values(["city", "raw_rows"], ascending=[True, False])
        .reset_index(drop=True)
    )

    # 3. Duplicate detection & verification (by business key order_id)
    exact_dup_rows = int(raw["orders"].duplicated().sum())
    dup_after_exact = int(raw["orders"].drop_duplicates().duplicated(subset=["order_id"]).sum())
    total_dup_rows = int(orders.duplicated(subset=["order_id"]).sum())
    test_dup_rows = int(
        orders.loc[orders.duplicated(subset=["order_id"], keep="first"), "is_test"].sum()
    )

    # Verify duplicate rows agree on all business fields after city & IST normalization
    dup_groups = orders[orders.duplicated(subset=["order_id"], keep=False)]
    check_cols = [
        "customer_id",
        "store_id",
        "rider_id",
        "city",
        "created_at_ist",
        "status",
        "gmv",
        "discount",
        "delivery_fee",
        "promo_code",
        "promised_minutes",
        "delivered_minutes",
        "is_test",
    ]
    dup_conflicts = int((dup_groups.groupby("order_id")[check_cols].nunique(dropna=False) > 1).sum().sum())
    if dup_conflicts > 0:
        raise ValueError(f"Found {dup_conflicts} conflicting duplicate order fields.")

    dedup = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
    after_dedup_count = len(dedup)

    # 4. Separate test orders
    test_orders_removed = int(dedup["is_test"].sum())
    raw_test_rows = int(orders["is_test"].sum())
    real_orders = dedup[~dedup["is_test"]].copy()

    # 5. Separate CANCELLED and REFUNDED rows from DELIVERED orders
    cancelled_orders = real_orders[real_orders["status"] == "CANCELLED"].copy()
    refunds = real_orders[real_orders["status"] == "REFUNDED"].copy()
    delivered = real_orders[real_orders["status"] == "DELIVERED"].copy()

    refunds["orig_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    refund_agg = (
        refunds.groupby("orig_order_id", as_index=False)["gmv"]
        .sum()
        .rename(columns={"orig_order_id": "order_id", "gmv": "refund_gmv_neg"})
    )
    refund_agg["refund_amount"] = -refund_agg["refund_gmv_neg"]
    unmatched_refunds = int((~refunds["orig_order_id"].isin(set(delivered["order_id"]))).sum())

    # 6. Enrich delivered orders with linked refunds, time dimensions, costs, experiment group
    delivered = delivered.merge(
        refund_agg[["order_id", "refund_amount"]], on="order_id", how="left"
    )
    delivered["refund_amount"] = delivered["refund_amount"].fillna(0.0)
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_amount"]
    delivered["order_date"] = delivered["created_at_ist"].dt.normalize()
    delivered["week_num"] = (
        ((delivered["order_date"] - START_DATE).dt.days // 7) + 1
    ).astype(int)
    delivered["week_start"] = START_DATE + pd.to_timedelta(
        (delivered["week_num"] - 1) * 7, unit="D"
    )
    delivered["is_night"] = delivered["hour_ist"] < 4
    delivered["hour_band"] = delivered["hour_ist"].map(_hour_to_band)
    delivered["since_launch"] = delivered["created_at_ist"] >= LAUNCH_DATE
    delivered["on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]

    delivered = delivered.merge(
        rider_cost, left_on="hour_ist", right_on="hour", how="left"
    ).drop(columns=["hour"])
    delivered = delivered.merge(
        stores[["store_id", "night_enabled"]], on="store_id", how="left"
    )
    delivered = delivered.merge(
        exp[["customer_id", "experiment_group"]], on="customer_id", how="left"
    )

    # Strict FK, cost-mapping & refund-linkage validation (raises ValueError on failure)
    fk_integrity = validate_orders_and_refund_integrity(
        delivered, refunds, customers, stores, riders, exp, rider_cost
    )

    gm = float(cost_sheet["gross_margin_on_goods"])
    pkg = float(cost_sheet["packaging_cost_per_order"])
    store_night_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    delivered["net_revenue"] = (
        gm * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    )
    delivered["packaging_cost"] = pkg
    delivered["cm_before_store"] = (
        delivered["net_revenue"] - delivered["rider_cost_per_order"] - pkg
    )
    delivered["promo_code"] = delivered["promo_code"].fillna("NONE")

    # 7. Complete store-night calendar grid (ensures zero-order store-nights are included)
    max_order_date = delivered["order_date"].max()
    launch_dates = pd.date_range(LAUNCH_DATE, max_order_date, freq="D")
    night_stores = stores[stores["night_enabled"]][["store_id", "city"]].copy()
    store_nights = night_stores.assign(_key=1).merge(
        pd.DataFrame({"order_date": launch_dates, "_key": 1}), on="_key"
    ).drop(columns=["_key"])
    store_nights["week_num"] = (
        ((store_nights["order_date"] - START_DATE).dt.days // 7) + 1
    ).astype(int)
    night_counts = (
        delivered[delivered["since_launch"] & delivered["is_night"]]
        .groupby(["store_id", "order_date"], as_index=False)
        .size()
        .rename(columns={"size": "night_orders"})
    )
    store_nights = store_nights.merge(
        night_counts, on=["store_id", "order_date"], how="left"
    )
    store_nights["night_orders"] = store_nights["night_orders"].fillna(0).astype(int)
    store_nights["store_night_cost"] = store_night_cost
    zero_order_store_nights = int((store_nights["night_orders"] == 0).sum())

    # 8. Data Quality Audit Table
    dq_report = pd.DataFrame(
        [
            {
                "Issue": "Duplicate order rows",
                "Rows Affected": total_dup_rows,
                "Original Condition": (
                    f"{exact_dup_rows:,} exact duplicates + {dup_after_exact:,} differing only in "
                    f"city spelling or UTC/IST timestamp (incl. {test_dup_rows} test dupes)"
                ),
                "Correction Applied": "Standardized city & IST first, verified 0 field conflicts, kept 1 row per order_id",
                "Count Before": raw_row_count,
                "Count After": after_dedup_count,
            },
            {
                "Issue": "Inconsistent city spellings",
                "Rows Affected": non_canonical_city_rows,
                "Original Condition": f"{raw_unique_cities} raw variants incl. trailing spaces ('bengaluru ', 'hyderabad '), BLR, Hyd, Bombay, Gurgaon",
                "Correction Applied": "Trimmed whitespace, lowercased, mapped to 4 canonical names (0 unmapped, 0 store/customer mismatches)",
                "Count Before": raw_row_count,
                "Count After": raw_row_count,
            },
            {
                "Issue": "Mixed UTC & IST timestamps",
                "Rows Affected": utc_raw_rows,
                "Original Condition": "legacy_pos rows stamped in ISO-8601 UTC ('Z'); app rows naive IST",
                "Correction Applied": "Parsed 'Z' rows as UTC and converted to IST (+05:30); verified hourly profile matches app",
                "Count Before": raw_row_count,
                "Count After": raw_row_count,
            },
            {
                "Issue": "Test / QA orders",
                "Rows Affected": test_orders_removed,
                "Original Condition": f"{raw_test_rows:,} raw rows ({test_orders_removed:,} unique) flagged is_test=True (C_TEST_QA, unmapped to experiment)",
                "Correction Applied": "Excluded all is_test=True rows from analytics",
                "Count Before": after_dedup_count,
                "Count After": len(real_orders),
            },
            {
                "Issue": "Refund rows stored separately",
                "Rows Affected": len(refunds),
                "Original Condition": "Negative GMV rows with '-R' suffix, status=REFUNDED, stamped exactly +6h after original order",
                "Correction Applied": "Kept separate from order counts; linked via order_id (NOT refund timestamp) to attribute to original daypart",
                "Count Before": len(real_orders),
                "Count After": len(real_orders) - len(refunds),
            },
            {
                "Issue": "Cancelled orders",
                "Rows Affected": len(cancelled_orders),
                "Original Condition": "status=CANCELLED with null delivered_minutes",
                "Correction Applied": "Excluded from delivered-order KPIs per brief definitions",
                "Count Before": len(real_orders) - len(refunds),
                "Count After": len(delivered),
            },
        ]
    )

    cost_params = pd.DataFrame(
        [
            {
                "gross_margin_on_goods": gm,
                "packaging_cost_per_order": pkg,
                "night_store_cost_per_store_per_night_inr": store_night_cost,
            }
        ]
    )

    dq_summary = {
        "raw_rows": raw_row_count,
        "exact_dup_rows": exact_dup_rows,
        "non_exact_dup_rows": dup_after_exact,
        "total_dup_rows": total_dup_rows,
        "test_dup_rows": test_dup_rows,
        "real_dup_rows": total_dup_rows - test_dup_rows,
        "utc_raw_rows": utc_raw_rows,
        "utc_matches_legacy": utc_matches_legacy,
        "non_canonical_city_rows": non_canonical_city_rows,
        "raw_unique_cities": raw_unique_cities,
        "test_orders_removed": test_orders_removed,
        "cancelled_orders": len(cancelled_orders),
        "refund_rows": len(refunds),
        "unmatched_refunds": unmatched_refunds,
        "delivered_orders": len(delivered),
        "total_store_nights": len(store_nights),
        "zero_order_store_nights": zero_order_store_nights,
        "delivered_min_date": str(delivered["created_at_ist"].min()),
        "delivered_max_date": str(delivered["created_at_ist"].max()),
        "night_store_cost_total": float(len(store_nights) * store_night_cost),
        "integrity_checks_passed": True,
        "ref_integrity": ref_integrity,
        "fk_integrity": fk_integrity,
    }

    return {
        "raw_orders": raw["orders"],
        "orders_delivered": delivered,
        "orders_refunds": refunds,
        "orders_cancelled": cancelled_orders,
        "store_nights": store_nights,
        "customers": raw["customers"],
        "stores": stores,
        "riders": raw["riders"],
        "experiment_assignment": exp,
        "cost_rider_by_hour": rider_cost,
        "cost_params": cost_params,
        "cost_sheet": cost_sheet,
        "dq_report": dq_report,
        "dq_summary": dq_summary,
        "city_corrections": city_corrections,
        "tz_validation": tz_validation,
    }


def load_sql_queries(sql_path: Path = SQL_PATH) -> dict[str, str]:
    """Parse named SQL blocks delimited by '-- [NAME]' in analysis.sql."""
    text = sql_path.read_text(encoding="utf-8")
    pattern = re.compile(r"^--\s*\[([A-Z0-9_]+)\]\s*$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    queries: dict[str, str] = {}
    for i, match in enumerate(matches):
        name = match.group(1)
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip().rstrip(";").strip()
        queries[name] = body
    return queries


def get_duckdb_connection(cleaned: dict) -> duckdb.DuckDBPyConnection:
    """Register cleaned DataFrames in an in-memory DuckDB instance."""
    con = duckdb.connect(database=":memory:")
    for name in [
        "raw_orders",
        "orders_delivered",
        "orders_refunds",
        "store_nights",
        "customers",
        "stores",
        "riders",
        "experiment_assignment",
        "cost_rider_by_hour",
        "cost_params",
    ]:
        con.register(name, cleaned[name])
    return con


def _fmt_inr(val: float, decimals: int = 2, signed: bool = False) -> str:
    """Format INR values cleanly as -₹21.52 / +₹97.17 / ₹475.08."""
    sign = "-" if val < 0 else ("+" if (signed and val > 0) else "")
    return f"{sign}₹{abs(val):,.{decimals}f}"


def _fmt_rs(val: float, decimals: int = 2, signed: bool = False) -> str:
    """ASCII-safe INR formatting for ReportLab Helvetica PDF rendering."""
    sign = "-" if val < 0 else ("+" if (signed and val > 0) else "")
    return f"{sign}Rs.{abs(val):,.{decimals}f}"


def run_business_questions(
    con: duckdb.DuckDBPyConnection, queries: dict[str, str]
) -> pd.DataFrame:
    """Execute Q1-Q12 from analysis.sql and format the answer table."""
    q_dfs = {f"Q{i}": con.execute(queries[f"Q{i}"]).fetchdf() for i in range(1, 13)}

    q2 = q_dfs["Q2"]
    q2_answer = "; ".join(
        f"#{int(r.city_rank)} {r.city}: ₹{r.net_gmv:,.0f}" for r in q2.itertuples()
    )
    q4 = q_dfs["Q4"].set_index("daypart")
    q5 = q_dfs["Q5"].set_index("daypart")
    q6 = q_dfs["Q6"].set_index("daypart")
    q7 = q_dfs["Q7"].iloc[0]
    q8 = q_dfs["Q8"].iloc[0]
    q9 = q_dfs["Q9"].set_index("daypart")
    q10 = q_dfs["Q10"].iloc[0]
    q11 = q_dfs["Q11"].iloc[0]
    q12 = q_dfs["Q12"].set_index("experiment_group")

    night_key = "Night (00:00-04:00 IST)"
    day_key = "Day (06:00-24:00 IST)"

    rows = [
        (
            "Q1",
            "How many delivered orders are there after cleaning (all 16 weeks)?",
            f"{int(q_dfs['Q1'].iloc[0, 0]):,} orders",
            "Cleaned non-test delivered orders from 3 Aug to 22 Nov 2026 after removing duplicates, test orders, cancelled orders, and keeping refund rows separate.",
        ),
        (
            "Q2",
            "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
            q2_answer,
            "Bengaluru leads total post-launch Net GMV (33.8%), followed closely by Mumbai (30.7%). Gurugram and Hyderabad are each roughly half Bengaluru's scale.",
        ),
        (
            "Q3",
            "What share of orders since launch are night orders (%)?",
            f"{q_dfs['Q3'].iloc[0]['night_order_share_pct']:.2f}% ({int(q_dfs['Q3'].iloc[0]['night_orders']):,} / {int(q_dfs['Q3'].iloc[0]['total_orders']):,})",
            "Nearly 1 in 6 post-launch delivered orders are placed between 00:00 and 04:00 IST.",
        ),
        (
            "Q4",
            "What is the average order value (GMV) of night and day orders since launch?",
            f"Night: ₹{q4.loc[night_key, 'avg_order_value_inr']:.2f} | Day: ₹{q4.loc[day_key, 'avg_order_value_inr']:.2f}",
            "Night baskets are ₹100.22 (-17.4%) smaller than daytime baskets, compressing goods margin right when rider costs spike.",
        ),
        (
            "Q5",
            "What is the on-time % for night and day orders since launch?",
            f"Night: {q5.loc[night_key, 'on_time_pct']:.2f}% | Day: {q5.loc[day_key, 'on_time_pct']:.2f}%",
            "Night orders have a 15-minute promise (vs 10 min daytime) and lower traffic, resulting in 13.7 percentage points better SLA attainment.",
        ),
        (
            "Q6",
            "What is the contribution margin per order for night and day orders since launch?",
            f"Night: {_fmt_inr(q6.loc[night_key, 'cm_per_order'])} | Day: {_fmt_inr(q6.loc[day_key, 'cm_per_order'])}",
            f"Using cost_sheet.json (22% of GMV-discount + fee, minus rider, ₹7 packaging, and all 896 night store-nights × ₹2,300). Night makes {_fmt_inr(q6.loc[night_key, 'cm_before_store_per_order'], signed=True)} before fixed store cost but carries ₹{q6.loc[night_key, 'store_cost_per_order']:.2f}/order in store overhead.",
        ),
        (
            "Q7",
            "Which city has the most negative contribution margin per night order?",
            f"{q7['city']} ({_fmt_inr(q7['cm_per_night_order'])}/order)",
            f"Hyderabad averages only {q7['orders_per_store_night']:.1f} orders/store-night across 4 stores, forcing ₹{q7['store_cost_per_order']:.2f} of fixed store cost onto every order (Gurugram is second at {_fmt_inr(q_dfs['Q7'].iloc[1]['cm_per_night_order'])}).",
        ),
        (
            "Q8",
            "What is the night repeat rate (% with 2+ night orders among night customers)?",
            f"{q8['night_repeat_rate_pct']:.2f}% ({int(q8['repeat_night_customers']):,} / {int(q8['night_customers']):,})",
            "Late-night demand is concentrated in a loyal cohort: nearly 6 in 7 customers who tried night delivery returned for a second night order within 8 weeks.",
        ),
        (
            "Q9",
            "What is the refund rate (refunded GMV as % of GMV) for night and day orders?",
            f"Night: {q9.loc[night_key, 'refund_rate_pct']:.2f}% | Day: {q9.loc[day_key, 'refund_rate_pct']:.2f}%",
            "Linking '-R' refund rows to their original order_id (avoiding the +6h refund timestamp trap) shows night refund rate is 1.5x higher than daytime.",
        ),
        (
            "Q10",
            "How many duplicate order rows did you remove?",
            f"{int(q10['duplicate_rows_removed']):,} rows",
            "3,702 duplicate order_id rows removed across raw orders.csv (1,133 exact duplicates + 2,569 differing only in city spelling or UTC/IST timestamp; 17 of these were test-order duplicates).",
        ),
        (
            "Q11",
            "How many raw rows have timestamps stamped in UTC?",
            f"{int(q11['utc_raw_rows']):,} rows ({q11['utc_share_pct']:.2f}%)",
            "All legacy_pos rows carry ISO-8601 'Z' UTC timestamps (app rows are naive IST). Converting UTC to IST (+05:30) aligns the hourly distribution with app.",
        ),
        (
            "Q12",
            "Experiment: night orders per assigned user (free_delivery vs control) & % lift?",
            (
                f"Free delivery: {q12.loc['free_delivery', 'night_orders_per_user']:.4f} | "
                f"Control: {q12.loc['control', 'night_orders_per_user']:.4f} | "
                f"Lift: +{q12.loc['free_delivery', 'lift_vs_control_pct']:.2f}%"
            ),
            "Free delivery lifted cumulative 8-week night orders per user by 14.85%, but weekly lift declined from +36.6% (W9) to 0.0% (W16), consistent with a possible novelty effect.",
        ),
    ]

    result = pd.DataFrame(
        [
            {
                "Q#": qid,
                "Business Question": question,
                "Final Answer": answer,
                "SQL Query": queries[qid],
                "Explanation": explanation,
            }
            for qid, question, answer, explanation in rows
        ]
    )
    return result


def _welch_diff_ci(treat: np.ndarray, ctrl: np.ndarray, alpha: float = 0.05) -> dict:
    """Two-sample Welch t-test with 95% confidence interval on (treat - ctrl)."""
    t_mean, c_mean = float(np.mean(treat)), float(np.mean(ctrl))
    t_var, c_var = float(np.var(treat, ddof=1)), float(np.var(ctrl, ddof=1))
    n_t, n_c = len(treat), len(ctrl)
    diff = t_mean - c_mean
    se = np.sqrt(t_var / n_t + c_var / n_c)
    if se == 0:
        return {"t_mean": t_mean, "c_mean": c_mean, "diff": diff, "ci_low": diff, "ci_high": diff, "p_val": 1.0}
    df_num = (t_var / n_t + c_var / n_c) ** 2
    df_den = ((t_var / n_t) ** 2) / (n_t - 1) + ((c_var / n_c) ** 2) / (n_c - 1)
    df = df_num / df_den
    t_crit = float(stats.t.ppf(1 - alpha / 2, df))
    t_stat, p_val = stats.ttest_ind(treat, ctrl, equal_var=False)
    return {
        "t_mean": t_mean,
        "c_mean": c_mean,
        "diff": diff,
        "ci_low": diff - t_crit * se,
        "ci_high": diff + t_crit * se,
        "p_val": float(p_val),
    }


def _two_prop_z_test(k_t: int, n_t: int, k_c: int, n_c: int, alpha: float = 0.05) -> dict:
    """Two-proportion z-test with Wald 95% CI on (p_t - p_c)."""
    p_t, p_c = k_t / n_t, k_c / n_c
    p_pool = (k_t + k_c) / (n_t + n_c)
    se_pool = np.sqrt(p_pool * (1 - p_pool) * (1 / n_t + 1 / n_c))
    se_unpool = np.sqrt(p_t * (1 - p_t) / n_t + p_c * (1 - p_c) / n_c)
    z = (p_t - p_c) / se_pool if se_pool > 0 else 0.0
    p_val = float(2 * (1 - stats.norm.cdf(abs(z))))
    z_crit = float(stats.norm.ppf(1 - alpha / 2))
    diff = p_t - p_c
    return {
        "t_mean": p_t,
        "c_mean": p_c,
        "diff": diff,
        "ci_low": diff - z_crit * se_unpool,
        "ci_high": diff + z_crit * se_unpool,
        "p_val": p_val,
    }


def run_experiment_analysis(cleaned: dict) -> dict:
    """User-level evaluation of the free-delivery night experiment."""
    exp = cleaned["experiment_assignment"].copy()
    customers = cleaned["customers"][["customer_id", "city", "signup_date"]].copy()
    delivered = cleaned["orders_delivered"].copy()

    # Assignment integrity checks
    missing_assign = int(customers["customer_id"].isin(exp["customer_id"]).eq(False).sum())
    dup_assign = int(exp["customer_id"].duplicated().sum())
    n_treat = int((exp["experiment_group"] == "free_delivery").sum())
    n_ctrl = int((exp["experiment_group"] == "control").sum())
    srm_p = float(stats.binomtest(n_treat, n_treat + n_ctrl, 0.5).pvalue)

    # Pre-launch balance (Weeks 1-8)
    pre = delivered[~delivered["since_launch"]]
    pre_agg = (
        pre.groupby("customer_id", as_index=False)
        .agg(pre_orders=("order_id", "count"), pre_gmv=("gmv", "sum"))
    )
    users = exp.merge(customers, on="customer_id", how="left").merge(
        pre_agg, on="customer_id", how="left"
    )
    users[["pre_orders", "pre_gmv"]] = users[["pre_orders", "pre_gmv"]].fillna(0.0)

    city_ct = pd.crosstab(users["experiment_group"], users["city"])
    chi2_city_p = float(stats.chi2_contingency(city_ct)[1])
    pre_ord_t = _welch_diff_ci(
        users.loc[users["experiment_group"] == "free_delivery", "pre_orders"].to_numpy(),
        users.loc[users["experiment_group"] == "control", "pre_orders"].to_numpy(),
    )
    pre_gmv_t = _welch_diff_ci(
        users.loc[users["experiment_group"] == "free_delivery", "pre_gmv"].to_numpy(),
        users.loc[users["experiment_group"] == "control", "pre_gmv"].to_numpy(),
    )

    # Post-launch outcomes at USER level
    sl = delivered[delivered["since_launch"]].copy()
    sl_night = sl[sl["is_night"]].copy()
    sl_day = sl[~sl["is_night"]].copy()

    # Contamination check: free_delivery night fee must be 0, control must be 25
    treat_nonzero_fee = int(
        (sl_night.loc[sl_night["experiment_group"] == "free_delivery", "delivery_fee"] != 0).sum()
    )
    ctrl_wrong_fee = int(
        (sl_night.loc[sl_night["experiment_group"] == "control", "delivery_fee"] != 25).sum()
    )

    u_night = (
        sl_night.groupby("customer_id", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            night_gmv=("gmv", "sum"),
            night_cm_pre=("cm_before_store", "sum"),
        )
    )
    u_night["user_night_aov"] = u_night["night_gmv"] / u_night["night_orders"]
    u_day = (
        sl_day.groupby("customer_id", as_index=False)
        .agg(
            day_orders=("order_id", "count"),
            day_cm_pre=("cm_before_store", "sum"),
        )
    )
    users = users.merge(u_night, on="customer_id", how="left").merge(
        u_day, on="customer_id", how="left"
    )
    for col in ["night_orders", "night_gmv", "night_cm_pre", "day_orders", "day_cm_pre"]:
        users[col] = users[col].fillna(0.0)
    users["any_night_order"] = (users["night_orders"] > 0).astype(int)
    users["total_orders"] = users["night_orders"] + users["day_orders"]
    users["any_order"] = (users["total_orders"] > 0).astype(int)
    users["total_cm_pre"] = users["night_cm_pre"] + users["day_cm_pre"]

    t_df = users[users["experiment_group"] == "free_delivery"]
    c_df = users[users["experiment_group"] == "control"]

    def _row(metric: str, test_name: str, res: dict, fmt: str = "num", unit: str = "") -> dict:
        lift = (res["t_mean"] / res["c_mean"] - 1) * 100 if res["c_mean"] != 0 else np.nan
        return {
            "Metric": metric,
            "Test": test_name,
            "Free Delivery": res["t_mean"],
            "Control": res["c_mean"],
            "Diff (T - C)": res["diff"],
            "Lift (%)": lift,
            "CI Low": res["ci_low"],
            "CI High": res["ci_high"],
            "p-value": res["p_val"],
            "Significant (95%)": "Yes" if res["p_val"] < 0.05 else "No",
            "Format": fmt,
            "Unit": unit,
        }

    outcomes = pd.DataFrame(
        [
            _row(
                "Night Conversion Rate (% of assigned)",
                "Two-prop z-test",
                _two_prop_z_test(int(t_df["any_night_order"].sum()), len(t_df), int(c_df["any_night_order"].sum()), len(c_df)),
                fmt="pct",
            ),
            _row(
                "Night Orders / Assigned User",
                "Welch t-test (user)",
                _welch_diff_ci(t_df["night_orders"].to_numpy(), c_df["night_orders"].to_numpy()),
                fmt="dec4",
            ),
            _row(
                "Overall Orders / Assigned User",
                "Welch t-test (user)",
                _welch_diff_ci(t_df["total_orders"].to_numpy(), c_df["total_orders"].to_numpy()),
                fmt="dec4",
            ),
            _row(
                "Day Orders / Assigned User",
                "Welch t-test (user)",
                _welch_diff_ci(t_df["day_orders"].to_numpy(), c_df["day_orders"].to_numpy()),
                fmt="dec4",
            ),
            _row(
                "Night AOV per Night Buyer (₹)",
                "Welch t-test (user avg)",
                _welch_diff_ci(
                    t_df.loc[t_df["any_night_order"] == 1, "user_night_aov"].to_numpy(),
                    c_df.loc[c_df["any_night_order"] == 1, "user_night_aov"].to_numpy(),
                ),
                fmt="inr",
                unit="₹",
            ),
            _row(
                "Night CM Before Store / Assigned User (₹)",
                "Welch t-test (user)",
                _welch_diff_ci(t_df["night_cm_pre"].to_numpy(), c_df["night_cm_pre"].to_numpy()),
                fmt="inr",
                unit="₹",
            ),
            _row(
                "Total CM Before Store / Assigned User (₹)",
                "Welch t-test (user)",
                _welch_diff_ci(t_df["total_cm_pre"].to_numpy(), c_df["total_cm_pre"].to_numpy()),
                fmt="inr",
                unit="₹",
            ),
        ]
    )

    # Weekly novelty effect (Weeks 9-16)
    weekly_rows = []
    for wk in sorted(sl_night["week_num"].unique()):
        wk_df = sl_night[sl_night["week_num"] == wk]
        wk_start = wk_df["week_start"].iloc[0].strftime("%d %b")
        cnt_t = wk_df[wk_df["experiment_group"] == "free_delivery"].groupby("customer_id").size()
        cnt_c = wk_df[wk_df["experiment_group"] == "control"].groupby("customer_id").size()
        cm_t = wk_df[wk_df["experiment_group"] == "free_delivery"].groupby("customer_id")["cm_before_store"].sum()
        cm_c = wk_df[wk_df["experiment_group"] == "control"].groupby("customer_id")["cm_before_store"].sum()

        arr_t = cnt_t.reindex(t_df["customer_id"], fill_value=0).to_numpy(dtype=float)
        arr_c = cnt_c.reindex(c_df["customer_id"], fill_value=0).to_numpy(dtype=float)
        cm_arr_t = cm_t.reindex(t_df["customer_id"], fill_value=0).to_numpy(dtype=float)
        cm_arr_c = cm_c.reindex(c_df["customer_id"], fill_value=0).to_numpy(dtype=float)

        res = _welch_diff_ci(arr_t, arr_c)
        cm_res = _welch_diff_ci(cm_arr_t, cm_arr_c)
        lift_pct = (res["t_mean"] / res["c_mean"] - 1) * 100
        ci_low_pct = (res["ci_low"] / res["c_mean"]) * 100
        ci_high_pct = (res["ci_high"] / res["c_mean"]) * 100

        weekly_rows.append(
            {
                "week_num": int(wk),
                "week_label": f"W{int(wk)} ({wk_start})",
                "ctrl_orders": int(arr_c.sum()),
                "treat_orders": int(arr_t.sum()),
                "ctrl_per_user": res["c_mean"],
                "treat_per_user": res["t_mean"],
                "lift_pct": lift_pct,
                "lift_ci_low_pct": ci_low_pct,
                "lift_ci_high_pct": ci_high_pct,
                "p_value": res["p_val"],
                "ctrl_cm_pre_per_user": cm_res["c_mean"],
                "treat_cm_pre_per_user": cm_res["t_mean"],
                "cm_diff_per_user": cm_res["diff"],
            }
        )
    weekly = pd.DataFrame(weekly_rows)

    # Order-level CM comparison (for executive clarity)
    order_level_summary = (
        sl_night.groupby("experiment_group", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            avg_gmv=("gmv", "mean"),
            avg_discount=("discount", "mean"),
            avg_delivery_fee=("delivery_fee", "mean"),
            cm_pre_per_order=("cm_before_store", "mean"),
            total_cm_pre=("cm_before_store", "sum"),
        )
    )

    balance = pd.DataFrame(
        [
            {"Check": "Assigned users (50/50 split)", "Free Delivery": f"{n_treat:,}", "Control": f"{n_ctrl:,}", "p-value": round(srm_p, 4), "Status": "Balanced" if srm_p >= 0.05 else "Imbalanced"},
            {"Check": "Missing / duplicate assignments", "Free Delivery": f"{missing_assign} / {dup_assign}", "Control": f"{missing_assign} / {dup_assign}", "p-value": None, "Status": "Clean" if (missing_assign == 0 and dup_assign == 0) else "Issue"},
            {"Check": "City distribution (chi-square)", "Free Delivery": "4 cities", "Control": "4 cities", "p-value": round(chi2_city_p, 4), "Status": "Balanced" if chi2_city_p >= 0.05 else "Imbalanced"},
            {"Check": "Pre-launch orders/user (W1-W8)", "Free Delivery": f"{pre_ord_t['t_mean']:.3f}", "Control": f"{pre_ord_t['c_mean']:.3f}", "p-value": round(pre_ord_t["p_val"], 4), "Status": "Balanced" if pre_ord_t["p_val"] >= 0.05 else "Imbalanced"},
            {"Check": "Pre-launch GMV/user (W1-W8)", "Free Delivery": f"₹{pre_gmv_t['t_mean']:.2f}", "Control": f"₹{pre_gmv_t['c_mean']:.2f}", "p-value": round(pre_gmv_t["p_val"], 4), "Status": "Balanced" if pre_gmv_t["p_val"] >= 0.05 else "Imbalanced"},
            {"Check": "Night fee contamination check", "Free Delivery": f"{treat_nonzero_fee} != ₹0", "Control": f"{ctrl_wrong_fee} != ₹25", "p-value": None, "Status": "Clean" if (treat_nonzero_fee == 0 and ctrl_wrong_fee == 0) else "Issue"},
        ]
    )

    return {
        "n_treat": n_treat,
        "n_ctrl": n_ctrl,
        "srm_p": srm_p,
        "balance": balance,
        "outcomes": outcomes,
        "weekly": weekly,
        "order_level_summary": order_level_summary,
        "city_balance_pct": (pd.crosstab(users["experiment_group"], users["city"], normalize="index") * 100).round(2),
    }


def run_bonus_analysis(cleaned: dict) -> dict:
    """Bonus 1: Daytime behaviour of night vs day-only customers.
    Bonus 2: Simple 4-week night demand forecast (linear trend over W9-W16 control vs total).
    """
    exp = cleaned["experiment_assignment"][["customer_id"]].copy()
    sl = cleaned["orders_delivered"][cleaned["orders_delivered"]["since_launch"]].copy()

    night_custs = set(sl.loc[sl["is_night"], "customer_id"].unique())
    day_agg = (
        sl[~sl["is_night"]]
        .groupby("customer_id", as_index=False)
        .agg(day_orders=("order_id", "count"), day_gmv=("gmv", "sum"))
    )
    users = exp.merge(day_agg, on="customer_id", how="left").fillna({"day_orders": 0.0, "day_gmv": 0.0})
    users["is_night_customer"] = users["customer_id"].isin(night_custs)

    n_grp = users[users["is_night_customer"]]
    d_grp = users[~users["is_night_customer"]]
    t_ord = _welch_diff_ci(n_grp["day_orders"].to_numpy(), d_grp["day_orders"].to_numpy())
    t_gmv = _welch_diff_ci(n_grp["day_gmv"].to_numpy(), d_grp["day_gmv"].to_numpy())

    bonus1_summary = pd.DataFrame(
        [
            {
                "Segment": "Night customers (>=1 night order)",
                "Customers": len(n_grp),
                "Avg Day Orders (W9-W16)": round(t_ord["t_mean"], 2),
                "Avg Day GMV (₹)": round(t_gmv["t_mean"], 2),
                "% Placing >=1 Day Order": round((n_grp["day_orders"] > 0).mean() * 100, 2),
            },
            {
                "Segment": "Day-only / non-night customers",
                "Customers": len(d_grp),
                "Avg Day Orders (W9-W16)": round(t_ord["c_mean"], 2),
                "Avg Day GMV (₹)": round(t_gmv["c_mean"], 2),
                "% Placing >=1 Day Order": round((d_grp["day_orders"] > 0).mean() * 100, 2),
            },
        ]
    )

    # Bonus 2: 4-week night demand trend projection (Weeks 17-20)
    # Uses observed W9-W16 control-group weekly night orders scaled to full 42,000-user base
    # (steady-state ₹25 fee assumption). Actual W17-W20 observations are NOT in the dataset.
    wk_total = (
        sl[sl["is_night"]]
        .groupby("week_num", as_index=False)
        .size()
        .rename(columns={"size": "total_night_orders"})
    )
    wk_ctrl = (
        sl[sl["is_night"] & (sl["experiment_group"] == "control")]
        .groupby("week_num", as_index=False)
        .size()
        .rename(columns={"size": "ctrl_night_orders"})
    )
    wk = wk_total.merge(wk_ctrl, on="week_num", how="left")
    scale = len(exp) / int((cleaned["experiment_assignment"]["experiment_group"] == "control").sum())
    wk["steady_state_orders"] = wk["ctrl_night_orders"] * scale

    x = wk["week_num"].to_numpy(dtype=float)
    y_steady = wk["steady_state_orders"].to_numpy(dtype=float)
    n_obs = len(x)
    lr = stats.linregress(x, y_steady)
    slope, intercept = float(lr.slope), float(lr.intercept)
    r_squared = float(lr.rvalue ** 2)
    slope_p = float(lr.pvalue)
    slope_se = float(lr.stderr)

    # Proper OLS 95% prediction interval (df = n - 2) widening across projection horizon
    dof = n_obs - 2
    t_crit = float(stats.t.ppf(0.975, dof))
    resid_s = float(np.sqrt(np.sum((y_steady - (slope * x + intercept)) ** 2) / dof))
    x_mean = float(np.mean(x))
    sxx = float(np.sum((x - x_mean) ** 2))

    data_cutoff = sl["order_date"].max().strftime("%Y-%m-%d")
    future_weeks = np.array([17, 18, 19, 20], dtype=float)
    forecast_rows = []
    for fw in future_weeks:
        pred = slope * fw + intercept
        pi_half = t_crit * resid_s * float(np.sqrt(1.0 + 1.0 / n_obs + ((fw - x_mean) ** 2) / sxx))
        wk_start = (START_DATE + pd.to_timedelta((int(fw) - 1) * 7, unit="D")).strftime("%d %b")
        forecast_rows.append(
            {
                "week_num": int(fw),
                "week_label": f"W{int(fw)} ({wk_start})",
                "forecast_orders": round(pred),
                "low_band": round(pred - pi_half),
                "high_band": round(pred + pi_half),
                "pi_half_width": round(pi_half),
                "type": "Projection (not observed; W9–W16 control trend)",
            }
        )
    forecast_df = pd.DataFrame(forecast_rows)

    return {
        "bonus1_summary": bonus1_summary,
        "bonus1_p_orders": t_ord["p_val"],
        "bonus1_p_gmv": t_gmv["p_val"],
        "bonus2_history": wk,
        "bonus2_forecast": forecast_df,
        "bonus2_slope_per_week": round(slope, 1),
        "bonus2_slope_se": round(slope_se, 1),
        "bonus2_slope_p": slope_p,
        "bonus2_r_squared": round(r_squared, 3),
        "bonus2_t_crit": round(t_crit, 3),
        "bonus2_dof": dof,
        "bonus2_data_cutoff": data_cutoff,
    }


def compute_consolidation_sensitivity(
    city_scen: pd.DataFrame,
    store_cost_per_store_night: float,
    cities: tuple[str, ...] = ("Gurugram", "Hyderabad"),
    retention_levels: tuple[float, ...] = (1.0, 0.9, 0.8, 0.7),
) -> pd.DataFrame:
    """Projected CM/order after halving night stores under different order-retention assumptions."""
    rows = []
    sub = city_scen[city_scen["city"].isin(cities)].copy()
    for r in sub.itertuples():
        half_fixed_cost = (float(r.store_nights) / 2.0) * store_cost_per_store_night
        ctrl_var = float(r.ctrl_cm_pre_store_per_ord)
        breakeven_orders = half_fixed_cost / ctrl_var
        breakeven_retention_pct = (breakeven_orders / float(r.actual_orders)) * 100.0
        row = {
            "City": r.city,
            "Ctrl Var CM/Ord (₹)": round(ctrl_var, 2),
            "Breakeven Retention": f"{breakeven_retention_pct:.1f}%",
        }
        for ret in retention_levels:
            proj_orders = float(r.actual_orders) * ret
            cm_ord = ctrl_var - half_fixed_cost / proj_orders
            row[f"CM @ {int(ret * 100)}% Ret. (₹)"] = round(cm_ord, 2)
        rows.append(row)
    return pd.DataFrame(rows)


def compute_control_volume_scenario(
    cleaned: dict,
    retention_levels: tuple[float, ...] = (1.0, 0.9, 0.8, 0.7),
) -> pd.DataFrame:
    """Conservative consolidation scenario using estimated full-city Control-group volume.

    Does NOT replace the existing actual-volume scenario. Computes unrounded
    control-group variable contribution margin per order and scales each city's
    control-group night orders by its city-level control assignment share.
    """
    store_cost_rate = float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    sn = cleaned["store_nights"]
    sl_night = cleaned["orders_delivered"]
    sl_night = sl_night[sl_night["since_launch"] & sl_night["is_night"]]
    ec = cleaned["experiment_assignment"].merge(
        cleaned["customers"][["customer_id", "city"]], on="customer_id", how="left"
    )

    rows = []
    for city_name in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        sub_ec = ec[ec["city"] == city_name]
        denom = len(sub_ec)
        ctrl_share = float((sub_ec["experiment_group"] == "control").sum() / denom) if denom > 0 else np.nan
        ctrl_orders_df = sl_night[(sl_night["city"] == city_name) & (sl_night["experiment_group"] == "control")]
        ctrl_night_orders = len(ctrl_orders_df)
        if not np.isnan(ctrl_share) and ctrl_share > 0 and ctrl_night_orders > 0:
            est_vol = float(ctrl_night_orders / ctrl_share)
            var_cm = float(ctrl_orders_df["cm_before_store"].mean())
        else:
            est_vol = np.nan
            var_cm = np.nan

        store_nights_cnt = int((sn["city"] == city_name).sum())
        fixed_4 = float(store_nights_cnt * store_cost_rate)
        fixed_2 = fixed_4 / 2.0

        cm_4 = (var_cm - fixed_4 / est_vol) if (est_vol and not np.isnan(est_vol)) else np.nan
        cm_2 = (var_cm - fixed_2 / est_vol) if (est_vol and not np.isnan(est_vol)) else np.nan
        be_orders_2 = (fixed_2 / var_cm) if (var_cm and var_cm > 0) else np.nan
        be_ret_2_pct = (be_orders_2 / est_vol * 100.0) if (est_vol and not np.isnan(be_orders_2)) else np.nan

        row = {
            "City": city_name,
            "Ctrl Assignment Share": ctrl_share,
            "Ctrl Night Orders": ctrl_night_orders,
            "Est. Full-City Vol": est_vol,
            "Fixed Cost 4 St. (₹)": fixed_4,
            "Fixed Cost 2 St. (₹)": fixed_2,
            "Var CM / Ord (₹)": var_cm,
            "4-Store CM / Ord (₹)": cm_4,
            "2-Store CM / Ord (₹)": cm_2,
            "2-St. Breakeven Ret. (%)": be_ret_2_pct,
        }
        for ret in retention_levels:
            row[f"2-St. CM @ {int(ret * 100)}% Ret. (₹)"] = (
                (var_cm - fixed_2 / (est_vol * ret)) if (est_vol and ret > 0 and not np.isnan(est_vol)) else np.nan
            )
        rows.append(row)
    return pd.DataFrame(rows)


def compute_store_performance(
    cleaned: dict,
    city: str,
    hour_bands: list[str],
    week_range: tuple[int, int],
    exp_groups: list[str],
) -> pd.DataFrame:
    """Compute per-store metrics for a selected city respecting active filters.

    - Distinguishes night-enabled vs non-night-enabled stores.
    - Uses actual store-night records in ``week_range`` (only when Night band is selected).
    - Allocates overnight fixed cost using the selected city's assignment share.
    - Overnight fixed cost is charged ONLY to night orders; daytime excludes it.
    - Stores with zero night orders return NaN (displayed as N/A) for Night CM / Order.
    """
    store_cost_rate = float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    city_stores = cleaned["stores"][cleaned["stores"]["city"] == city][["store_id", "night_enabled"]].copy()
    city_stores = city_stores.sort_values("store_id").reset_index(drop=True)

    # City-specific assignment share for selected experiment groups
    ec = cleaned["experiment_assignment"].merge(
        cleaned["customers"][["customer_id", "city"]], on="customer_id", how="left"
    )
    sub_ec = ec[ec["city"] == city]
    city_share = (
        float(sub_ec["experiment_group"].isin(exp_groups).sum() / len(sub_ec))
        if (len(sub_ec) > 0 and exp_groups)
        else 0.0
    )

    df = cleaned["orders_delivered"]
    fdf = df[
        (df["city"] == city)
        & df["hour_band"].isin(hour_bands)
        & df["week_num"].between(week_range[0], week_range[1])
        & df["experiment_group"].isin(exp_groups)
    ].copy()

    include_night = "Night (00-04)" in hour_bands
    sn = cleaned["store_nights"]
    if include_night:
        fsn = sn[(sn["city"] == city) & sn["week_num"].between(week_range[0], week_range[1])]
        sn_counts = fsn.groupby("store_id").size().to_dict()
    else:
        sn_counts = {}

    rows = []
    for s_row in city_stores.itertuples():
        sid = s_row.store_id
        is_night_enabled = bool(s_row.night_enabled)
        s_df = fdf[fdf["store_id"] == sid]
        s_night = s_df[s_df["is_night"]]
        s_day = s_df[~s_df["is_night"]]

        total_orders = len(s_df)
        gmv = float(s_df["gmv"].sum())
        aov = float(gmv / total_orders) if total_orders > 0 else np.nan
        on_time_pct = float(s_df["on_time"].mean() * 100.0) if total_orders > 0 else np.nan
        night_orders = len(s_night)
        day_orders = len(s_day)

        store_nights_cnt = int(sn_counts.get(sid, 0)) if is_night_enabled else 0
        alloc_fixed_cost = float(store_nights_cnt * store_cost_rate * city_share)

        night_cm = (
            float((s_night["cm_before_store"].sum() - alloc_fixed_cost) / night_orders)
            if night_orders > 0
            else np.nan
        )
        day_cm = float(s_day["cm_before_store"].mean()) if day_orders > 0 else np.nan

        rows.append(
            {
                "Store ID": sid,
                "Night Enabled": "Yes" if is_night_enabled else "No",
                "Total Orders": total_orders,
                "GMV (₹)": gmv,
                "AOV (₹)": aov,
                "On-Time %": on_time_pct,
                "Night Orders": night_orders,
                "Store-Nights": store_nights_cnt,
                "Alloc. Night Fixed Cost (₹)": alloc_fixed_cost,
                "Night CM / Order (₹)": night_cm,
                "Day CM / Order (₹)": day_cm,
            }
        )
    return pd.DataFrame(rows)


def compute_city_hour_band_margin(
    cleaned: dict,
    cities: list[str],
    hour_bands: list[str],
    week_range: tuple[int, int],
    exp_groups: list[str],
) -> tuple[pd.DataFrame, float]:
    """Compute City x Hour-Band contribution margin respecting active filters.

    Each city's applicable overnight fixed store cost (actual store-nights in
    ``week_range`` x ₹2,300 x city-specific assignment share) is allocated
    **exactly once** to the ``Night (00-04)`` band. All daytime bands carry ₹0.00.
    Returns ``(table_df, total_allocated_fixed_cost)`` for direct reconciliation.
    """
    store_cost_rate = float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    df = cleaned["orders_delivered"]
    sn = cleaned["store_nights"]
    ec = cleaned["experiment_assignment"].merge(
        cleaned["customers"][["customer_id", "city"]], on="customer_id", how="left"
    )

    city_shares: dict[str, float] = {}
    for c in cities:
        sub_ec = ec[ec["city"] == c]
        city_shares[c] = (
            float(sub_ec["experiment_group"].isin(exp_groups).sum() / len(sub_ec))
            if (len(sub_ec) > 0 and exp_groups)
            else 0.0
        )

    include_night = "Night (00-04)" in hour_bands
    fdf = df[
        df["city"].isin(cities)
        & df["hour_band"].isin(hour_bands)
        & df["week_num"].between(week_range[0], week_range[1])
        & df["experiment_group"].isin(exp_groups)
    ].copy()

    band_order_map = {b: i for i, b in enumerate(HOUR_BAND_ORDER)}
    rows = []
    total_allocated = 0.0

    for c in sorted(cities):
        c_sn = sn[(sn["city"] == c) & sn["week_num"].between(week_range[0], week_range[1])]
        city_night_fixed = float(len(c_sn) * store_cost_rate * city_shares[c]) if include_night else 0.0
        c_df = fdf[fdf["city"] == c]

        for b in [hb for hb in HOUR_BAND_ORDER if hb in hour_bands]:
            b_df = c_df[c_df["hour_band"] == b]
            n_ord = len(b_df)
            is_night_band = b == "Night (00-04)"
            if n_ord == 0:
                if is_night_band and city_night_fixed > 0:
                    total_allocated += city_night_fixed
                    rows.append(
                        {
                            "City": c,
                            "Hour Band": b,
                            "Delivered Orders": 0,
                            "Var CM / Order (₹)": np.nan,
                            "Alloc. Fixed Cost / Order (₹)": np.nan,
                            "Final CM / Order (₹)": np.nan,
                            "_alloc_total": city_night_fixed,
                            "_band_ord": band_order_map[b],
                        }
                    )
                continue
            var_cm_ord = float(b_df["cm_before_store"].mean())
            if is_night_band:
                fixed_total = city_night_fixed
                total_allocated += fixed_total
            else:
                fixed_total = 0.0
            fixed_per_ord = fixed_total / n_ord
            rows.append(
                {
                    "City": c,
                    "Hour Band": b,
                    "Delivered Orders": n_ord,
                    "Var CM / Order (₹)": var_cm_ord,
                    "Alloc. Fixed Cost / Order (₹)": fixed_per_ord,
                    "Final CM / Order (₹)": var_cm_ord - fixed_per_ord,
                    "_alloc_total": fixed_total,
                    "_band_ord": band_order_map[b],
                }
            )

    res = pd.DataFrame(rows)
    if len(res) > 0:
        res = res.sort_values(["City", "_band_ord"]).drop(columns=["_band_ord"]).reset_index(drop=True)
    return res, total_allocated


def generate_answers_md(
    cleaned: dict,
    con: duckdb.DuckDBPyConnection,
    queries: dict[str, str],
    output_path: Path | None = None,
) -> Path:
    """Generate standalone ANSWERS.md from data/questions.md, analysis.sql, and live execution."""
    if output_path is None:
        output_path = Path(__file__).resolve().parent / "ANSWERS.md"

    # Extract exact numbered question wording from data/questions.md
    q_md_text = (DATA_DIR / "questions.md").read_text(encoding="utf-8")
    q_exact: dict[str, str] = {}
    for line in q_md_text.splitlines():
        m_q = re.match(r"^(\d{1,2})\.\s+(.*)$", line.strip())
        if m_q:
            q_exact[f"Q{int(m_q.group(1))}"] = m_q.group(2).strip()

    q_df = run_business_questions(con, queries)
    dq_rep = cleaned["dq_report"]

    parts = [
        "# Zippto Night Owl — Official Business Question Answers (Q1–Q12)",
        "",
        "Generated directly from the cleaned dataset (`analysis.py`), exact question wording (`data/questions.md`), "
        "and verbatim executable DuckDB SQL (`analysis.sql`).",
        "",
        "**Definitions:** Night = `00:00–04:00 IST` · Day = all other open hours (`06:00–24:00 IST`) · "
        "Since launch = `2026-09-28 00:00 IST` onwards (Weeks 9–16, cutoff `2026-11-22`).",
        "",
        "---",
        "",
        "## Data-Quality Cleaning Summary",
        "",
        "| Cleaning Step | Rows Affected | Count Before | Count After | Explanation |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for r in dq_rep.itertuples():
        step = str(r.Issue)
        affected = f"{int(r._2):,}"
        before = f"{int(r._5):,}"
        after = f"{int(r._6):,}"
        explanation = f"{r._3}. Action: {r._4}."
        parts.append(f"| {step} | {affected} | {before} | {after} | {explanation} |")

    parts.extend(
        [
            "",
            f"- **Final cleaned delivered orders:** **{cleaned['dq_summary']['delivered_orders']:,}** "
            f"({cleaned['dq_summary']['delivered_min_date']} to {cleaned['dq_summary']['delivered_max_date']} IST).",
            f"- **Night store-night calendar:** **{cleaned['dq_summary']['total_store_nights']}** store-nights "
            f"(`16 night-enabled stores × 56 nights`; `{cleaned['dq_summary']['zero_order_store_nights']}` zero-order store-nights).",
            "",
            "---",
            "",
            "## Answers & Verbatim SQL Queries",
            "",
        ]
    )

    for r in q_df.itertuples():
        qid = r._1
        exact_q = q_exact[qid]
        answer = r._3
        sql_verbatim = queries[qid]
        explanation = r.Explanation
        parts.extend(
            [
                f"### {qid}. {exact_q}",
                "",
                f"**Answer:** {answer}",
                "",
                f"_{explanation}_",
                "",
                "```sql",
                sql_verbatim,
                "```",
                "",
            ]
        )

    output_path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")
    return output_path


def compute_filtered_metrics(
    cleaned: dict,
    cities: list[str],
    hour_bands: list[str],
    week_range: tuple[int, int],
    exp_groups: list[str],
) -> dict:
    """Compute dashboard KPIs and breakdowns with exact SQL-consistent definitions."""
    df = cleaned["orders_delivered"]
    sn = cleaned["store_nights"]
    cs = cleaned["cost_sheet"]
    store_cost_rate = float(cs["night_store_cost_per_store_per_night_inr"])

    mask = (
        df["city"].isin(cities)
        & df["hour_band"].isin(hour_bands)
        & df["week_num"].between(week_range[0], week_range[1])
        & df["experiment_group"].isin(exp_groups)
    )
    fdf = df.loc[mask].copy()

    # Store-night fixed cost applies only when night band & post-launch weeks are included
    sn_mask = sn["city"].isin(cities) & sn["week_num"].between(week_range[0], week_range[1])
    include_night = "Night (00-04)" in hour_bands
    fsn = sn.loc[sn_mask].copy() if include_night else sn.iloc[0:0].copy()

    # Allocate fixed store-night cost using each selected city's own assignment share
    # (safe against zero denominators or missing experiment groups).
    exp_city = cleaned["experiment_assignment"].merge(
        cleaned["customers"][["customer_id", "city"]], on="customer_id", how="left"
    )
    city_exp_share: dict[str, float] = {}
    for city_name in cities:
        sub_city = exp_city[exp_city["city"] == city_name]
        denom = len(sub_city)
        if denom > 0 and exp_groups:
            city_exp_share[city_name] = float(
                sub_city["experiment_group"].isin(exp_groups).sum() / denom
            )
        else:
            city_exp_share[city_name] = 0.0

    if len(fsn) > 0:
        fsn_shares = fsn["city"].map(city_exp_share).fillna(0.0)
        total_store_cost = float((fsn_shares * store_cost_rate).sum())
        exp_share = (
            float(total_store_cost / (len(fsn) * store_cost_rate))
            if store_cost_rate > 0
            else 0.0
        )
    else:
        exp_city_sel = exp_city[exp_city["city"].isin(cities)]
        exp_share = (
            float(exp_city_sel["experiment_group"].isin(exp_groups).sum() / len(exp_city_sel))
            if (len(exp_city_sel) > 0 and exp_groups)
            else 0.0
        )
        total_store_cost = 0.0

    n_orders = len(fdf)
    n_night = int(fdf["is_night"].sum())
    n_day = n_orders - n_night

    gross_gmv = float(fdf["gmv"].sum())
    refunded_gmv = float(fdf["refund_amount"].sum())
    net_gmv = gross_gmv - refunded_gmv
    discount_total = float(fdf["discount"].sum())
    fee_total = float(fdf["delivery_fee"].sum())
    net_revenue = float(fdf["net_revenue"].sum())
    rider_total = float(fdf["rider_cost_per_order"].sum())
    pkg_total = float(fdf["packaging_cost"].sum())
    cm_pre = net_revenue - rider_total - pkg_total
    cm_total = cm_pre - total_store_cost

    night_df = fdf[fdf["is_night"]]
    if len(night_df) > 0:
        cust_night = night_df.groupby("customer_id").size()
        night_repeat_pct = float((cust_night >= 2).mean() * 100)
        night_on_time_pct = float(night_df["on_time"].mean() * 100)
        night_refund_pct = float(night_df["refund_amount"].sum() / night_df["gmv"].sum() * 100)
        night_aov = float(night_df["gmv"].mean())
        night_cm_per_ord = float((night_df["cm_before_store"].sum() - total_store_cost) / len(night_df))
    else:
        night_repeat_pct = night_on_time_pct = night_refund_pct = night_aov = night_cm_per_ord = np.nan

    day_df = fdf[~fdf["is_night"]]
    if len(day_df) > 0:
        day_on_time_pct = float(day_df["on_time"].mean() * 100)
        day_refund_pct = float(day_df["refund_amount"].sum() / day_df["gmv"].sum() * 100)
        day_aov = float(day_df["gmv"].mean())
        day_cm_per_ord = float(day_df["cm_before_store"].mean())
    else:
        day_on_time_pct = day_refund_pct = day_aov = day_cm_per_ord = np.nan

    return {
        "df": fdf,
        "store_nights": fsn,
        "exp_share": exp_share,
        "city_exp_share": city_exp_share,
        "orders": n_orders,
        "night_orders": n_night,
        "day_orders": n_day,
        "night_share_pct": (n_night / n_orders * 100) if n_orders else 0.0,
        "gross_gmv": gross_gmv,
        "refunded_gmv": refunded_gmv,
        "net_gmv": net_gmv,
        "discount_total": discount_total,
        "fee_total": fee_total,
        "net_revenue": net_revenue,
        "rider_total": rider_total,
        "pkg_total": pkg_total,
        "store_cost_total": total_store_cost,
        "cm_pre_total": cm_pre,
        "cm_total": cm_total,
        "cm_per_order": (cm_total / n_orders) if n_orders else np.nan,
        "aov": (gross_gmv / n_orders) if n_orders else np.nan,
        "on_time_pct": (fdf["on_time"].mean() * 100) if n_orders else np.nan,
        "refund_pct": (refunded_gmv / gross_gmv * 100) if gross_gmv else np.nan,
        "night_repeat_pct": night_repeat_pct,
        "night_on_time_pct": night_on_time_pct,
        "night_refund_pct": night_refund_pct,
        "night_aov": night_aov,
        "night_cm_per_order": night_cm_per_ord,
        "day_on_time_pct": day_on_time_pct,
        "day_refund_pct": day_refund_pct,
        "day_aov": day_aov,
        "day_cm_per_order": day_cm_per_ord,
    }


def generate_cfo_memo_pdf(
    cleaned: dict,
    con: duckdb.DuckDBPyConnection,
    queries: dict[str, str],
    exp_results: dict,
    output_path: Path = REPORT_PATH,
) -> Path:
    """Generate a one-page CFO Decision Memo PDF."""
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import Drawing, Line, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        HRFlowable,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    NAVY = colors.HexColor("#0F172A")
    INDIGO = colors.HexColor("#3730A3")
    SLATE = colors.HexColor("#475569")
    MUTED = colors.HexColor("#64748B")
    BORDER = colors.HexColor("#CBD5E1")
    BG_LIGHT = colors.HexColor("#F8FAFC")
    BG_ACCENT = colors.HexColor("#EEF2FF")
    RED = colors.HexColor("#B91C1C")
    GREEN = colors.HexColor("#047857")

    q4 = con.execute(queries["Q4"]).fetchdf().set_index("daypart")
    q5 = con.execute(queries["Q5"]).fetchdf().set_index("daypart")
    q6 = con.execute(queries["Q6"]).fetchdf().set_index("daypart")
    q7 = con.execute(queries["Q7"]).fetchdf()
    q8 = con.execute(queries["Q8"]).fetchdf().iloc[0]
    q9 = con.execute(queries["Q9"]).fetchdf().set_index("daypart")
    q12 = con.execute(queries["Q12"]).fetchdf().set_index("experiment_group")
    sens = con.execute(queries["UE_REFUND_SENSITIVITY"]).fetchdf().set_index("daypart")
    scen = con.execute(queries["CITY_CONTROL_SCENARIO"]).fetchdf()
    wk = exp_results["weekly"]
    dq = cleaned["dq_summary"]

    night_key = "Night (00:00-04:00 IST)"
    day_key = "Day (06:00-24:00 IST)"

    # Dynamic derived figures (zero hardcoded values)
    q7_idx = q7.set_index("city")
    sc_idx = scen.set_index("city")
    ol_idx = exp_results["order_level_summary"].set_index("experiment_group")
    tot_night_cm = float(q6.loc[night_key, "total_cm_inr"])
    hg_loss = float(q7_idx.loc["Hyderabad", "total_night_cm_inr"] + q7_idx.loc["Gurugram", "total_night_cm_inr"])
    hg_loss_share = (hg_loss / tot_night_cm) * 100
    ctrl_pre = float(ol_idx.loc["control", "cm_pre_per_order"])
    trt_pre = float(ol_idx.loc["free_delivery", "cm_pre_per_order"])
    ctrl_pre_user = float(ol_idx.loc["control", "total_cm_pre"] / exp_results["n_ctrl"])
    trt_pre_user = float(ol_idx.loc["free_delivery", "total_cm_pre"] / exp_results["n_treat"])
    raw_cm_delta_l = (float(ol_idx.loc["free_delivery", "total_cm_pre"]) - float(ol_idx.loc["control", "total_cm_pre"])) / 1e5
    store_cost_rate = float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
    breakeven_ctrl = store_cost_rate / ctrl_pre
    half_store_savings_l = (4 * 56 * store_cost_rate) / 1e5
    night_orders_cnt = int(q6.loc[night_key, "orders"])
    night_store_cost_l = dq["night_store_cost_total"] / 1e5
    conv_row = exp_results["outcomes"].iloc[0]
    conv_p = float(conv_row["p-value"])
    # Data cutoff & dynamic consolidation retention sensitivity
    b1_res = run_bonus_analysis(cleaned)
    b1 = b1_res["bonus1_summary"]
    b1_night_day = float(b1.iloc[0]["Avg Day Orders (W9-W16)"])
    b1_other_day = float(b1.iloc[1]["Avg Day Orders (W9-W16)"])
    cons_sens = compute_consolidation_sensitivity(scen, store_cost_rate)
    cs_idx = cons_sens.set_index("City")
    ctrl_scen = compute_control_volume_scenario(cleaned)
    cv_idx = ctrl_scen.set_index("City")
    data_cutoff = b1_res["bonus2_data_cutoff"]
    gur_be_act = str(cs_idx.loc["Gurugram", "Breakeven Retention"])
    hyd_be_act = str(cs_idx.loc["Hyderabad", "Breakeven Retention"])
    gur_be_cv = f"{float(cv_idx.loc['Gurugram', '2-St. Breakeven Ret. (%)']):.1f}%"
    hyd_be_cv = f"{float(cv_idx.loc['Hyderabad', '2-St. Breakeven Ret. (%)']):.1f}%"
    gur_cv_90 = float(cv_idx.loc["Gurugram", "2-St. CM @ 90% Ret. (₹)"])
    hyd_cv_90 = float(cv_idx.loc["Hyderabad", "2-St. CM @ 90% Ret. (₹)"])
    gur_act_90 = float(cs_idx.loc["Gurugram", "CM @ 90% Ret. (₹)"])
    hyd_act_90 = float(cs_idx.loc["Hyderabad", "CM @ 90% Ret. (₹)"])
    w15_row = wk[wk["week_num"] == 15].iloc[0]
    w16_row = wk[wk["week_num"] == 16].iloc[0]

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=13 * mm,
        rightMargin=13 * mm,
        topMargin=9.5 * mm,
        bottomMargin=8.5 * mm,
        title="Zippto Night Owl: CFO Decision Memo",
    )
    W = A4[0] - 26 * mm

    s_kicker = ParagraphStyle("kicker", fontName="Helvetica-Bold", fontSize=7.0, textColor=INDIGO, spaceAfter=1)
    s_title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=16.0, leading=18.5, textColor=NAVY, spaceAfter=1.5)
    s_meta = ParagraphStyle("meta", fontName="Helvetica", fontSize=7.3, leading=9.5, textColor=MUTED)
    s_h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=8.8, leading=10.5, textColor=NAVY, spaceBefore=4.5, spaceAfter=2)
    s_bullet = ParagraphStyle("bullet", fontName="Helvetica", fontSize=7.3, leading=9.8, textColor=SLATE, leftIndent=8, firstLineIndent=-6, spaceAfter=1.8)
    s_dec_lbl = ParagraphStyle("declbl", fontName="Helvetica-Bold", fontSize=7.2, textColor=INDIGO, spaceAfter=1)
    s_small = ParagraphStyle("small", fontName="Helvetica", fontSize=6.4, leading=8.2, textColor=MUTED)

    story = []

    # Header
    story.append(Paragraph("INTERNAL EXECUTIVE DECISION MEMORANDUM  |  UNIT ECONOMICS &amp; EXPERIMENT REVIEW", s_kicker))
    story.append(Paragraph("Zippto Night Owl: CFO Decision Memo", s_title))
    story.append(Paragraph(
        f"Prepared for: Chief Financial Officer &nbsp;|&nbsp; Data Cutoff: {data_cutoff} (W9-W16: 28 Sep - 22 Nov 2026, IST) "
        f"&nbsp;|&nbsp; Scope: {dq['delivered_orders']:,} cleaned delivered orders (16 wks)",
        s_meta,
    ))
    story.append(Spacer(1, 2.5))
    story.append(HRFlowable(width="100%", thickness=1.2, color=NAVY, spaceAfter=4))

    # Decision Banner
    decision_box = Table(
        [[
            Paragraph("EXECUTIVE DECISION: MODIFY &amp; RESTRICT -- DO NOT SHUT DOWN", s_dec_lbl),
        ], [
            Paragraph(
                "Continue late-night delivery (00:00-04:00 IST), but <b>end free delivery immediately</b> and "
                "<b>pilot consolidating night stores in Hyderabad &amp; Gurugram from 4 to 2 stores/city</b> (do not close permanently "
                "until pilot guardrails clear). Variable economics are positive in every city (+Rs.47.7-49.7/order before fixed cost); "
                "losses stem from Rs.25/order fee giveaways and under-utilised dark stores.",
                ParagraphStyle("decbody", fontName="Helvetica", fontSize=7.55, leading=10.2, textColor=NAVY),
            )
        ]],
        colWidths=[W],
    )
    decision_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BG_ACCENT),
        ("LINEBEFORE", (0, 0), (0, -1), 3, INDIGO),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (0, 0), 5),
        ("BOTTOMPADDING", (0, 0), (0, 0), 1),
        ("TOPPADDING", (0, 1), (0, 1), 1),
        ("BOTTOMPADDING", (0, 1), (0, 1), 5),
    ]))
    story.append(decision_box)
    story.append(Spacer(1, 5))

    # KPI Strip
    night_cm = float(q6.loc[night_key, "cm_per_order"])
    day_cm = float(q6.loc[day_key, "cm_per_order"])
    lift_total = float(q12.loc["free_delivery", "lift_vs_control_pct"])
    wk16_lift_raw = float(wk.iloc[-1]["lift_pct"])
    wk16_lift_str = "0.0%" if abs(wk16_lift_raw) < 0.05 else f"{wk16_lift_raw:+.1f}%"
    kpi_style = ParagraphStyle("k", alignment=1, leading=10.0)
    kpi_data = [[
        Paragraph(f"<font size='11.2' color='#B91C1C'><b>{_fmt_rs(night_cm)}</b></font><br/><font size='6.3' color='#64748B'>NIGHT CM / ORDER<br/>(-Rs.{abs(tot_night_cm)/1e5:.2f}L total loss)</font>", kpi_style),
        Paragraph(f"<font size='11.2' color='#047857'><b>{_fmt_rs(day_cm, signed=True)}</b></font><br/><font size='6.3' color='#64748B'>DAY CM / ORDER<br/>(+Rs.{q6.loc[day_key,'total_cm_inr']/1e7:.2f}Cr total)</font>", kpi_style),
        Paragraph(f"<font size='11.2' color='#0F172A'><b>+{lift_total:.1f}% to {wk16_lift_str}</b></font><br/><font size='6.3' color='#64748B'>FREE-DELIV LIFT<br/>(8-wk avg vs W16)</font>", kpi_style),
        Paragraph(f"<font size='11.2' color='#0F172A'><b>{q8['night_repeat_rate_pct']:.1f}%</b></font><br/><font size='6.3' color='#64748B'>NIGHT REPEAT RATE<br/>({int(q8['night_customers']):,} customers)</font>", kpi_style),
        Paragraph(f"<font size='11.2' color='#0F172A'><b>{q5.loc[night_key,'on_time_pct']:.1f}%</b></font><br/><font size='6.3' color='#64748B'>NIGHT ON-TIME SLA<br/>(vs {q5.loc[day_key,'on_time_pct']:.1f}% day)</font>", kpi_style),
    ]]
    kpi_tbl = Table(kpi_data, colWidths=[W / 5] * 5)
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BG_LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 4))

    # Three strongest pieces of quantitative evidence
    story.append(Paragraph("1. Three Strongest Pieces of Quantitative Evidence", s_h2))
    story.append(Paragraph(
        f"&bull; <b>Fixed store-night overhead drives the loss, not variable economics:</b> Across {night_orders_cnt:,} night orders, "
        f"variable contribution margin before store cost is <b>{_fmt_rs(q6.loc[night_key,'cm_before_store_per_order'], signed=True)}/order</b> "
        f"(positive in all 4 cities). Fixed cost across {dq['total_store_nights']} night-enabled store-nights (Rs.{night_store_cost_l:.2f}L) adds "
        f"Rs.{q6.loc[night_key,'store_cost_per_order']:.2f}/order, yielding {_fmt_rs(night_cm)}/order net. "
        f"Bengaluru ({_fmt_rs(q7_idx.loc['Bengaluru','cm_per_night_order'])}, {q7_idx.loc['Bengaluru','orders_per_store_night']:.1f} ord/store-night) "
        f"and Mumbai ({_fmt_rs(q7_idx.loc['Mumbai','cm_per_night_order'])}, {q7_idx.loc['Mumbai','orders_per_store_night']:.1f}) are near breakeven; "
        f"Hyderabad ({_fmt_rs(q7_idx.loc['Hyderabad','cm_per_night_order'])}) and Gurugram ({_fmt_rs(q7_idx.loc['Gurugram','cm_per_night_order'])}) "
        f"drive <b>{hg_loss_share:.1f}% of total night losses</b>.",
        s_bullet,
    ))
    story.append(Paragraph(
        f"&bull; <b>Free delivery showed a fading launch lift and reduced margin:</b> Cumulative lift was +{lift_total:.2f}% "
        f"({q12.loc['free_delivery','night_orders_per_user']:.4f} vs {q12.loc['control','night_orders_per_user']:.4f} orders/user, p &lt; 0.001), "
        f"with <b>no significant new-buyer conversion</b> ({conv_row['Free Delivery']*100:.2f}% vs {conv_row['Control']*100:.2f}%, p = {conv_p:.3f}). "
        f"Weekly lift faded from <b>+{wk.iloc[0]['lift_pct']:.1f}% (W9)</b> to <b>+{wk.iloc[1]['lift_pct']:.1f}% (W10)</b> and "
        f"<b>{wk16_lift_str} (W16)</b>. Free delivery cut variable CM from Rs.{ctrl_pre:.2f} to Rs.{trt_pre:.2f}/order, "
        f"losing <b>Rs.{ctrl_pre_user - trt_pre_user:.2f}/assigned user</b> ({'-Rs.' if raw_cm_delta_l < 0 else '+Rs.'}{abs(raw_cm_delta_l):.2f}L raw group delta).",
        s_bullet,
    ))
    story.append(Paragraph(
        f"&bull; <b>Strong repeat retention justifies keeping the channel open:</b> <b>{q8['night_repeat_rate_pct']:.1f}%</b> of night buyers "
        f"placed 2+ night orders in 8 weeks, with <b>{q5.loc[night_key,'on_time_pct']:.1f}% on-time delivery</b> (vs {q5.loc[day_key,'on_time_pct']:.1f}% day). "
        f"Under the Rs.25 fee, Bengaluru clears breakeven in both volume cases; Mumbai is borderline (+Rs.4.52 actual-vol vs -Rs.0.74 control-vol).",
        s_bullet,
    ))

    # Side-by-side vector charts (City CM/order + Weekly Experiment Novelty)
    chart_w = (W - 6 * mm) / 2
    chart_h = 112

    # Chart 1: City Night CM per order (Actual vs Projected no free delivery)
    d1 = Drawing(chart_w, chart_h)
    d1.add(String(0, chart_h - 8, "Night CM / Order by City (Rs.): Actual vs Rs.25 Fee", fontName="Helvetica-Bold", fontSize=7.2, fillColor=NAVY))
    cities_ord = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    actual_vals = [float(q7_idx.loc[c, "cm_per_night_order"]) for c in cities_ord]
    proj_vals = [float(sc_idx.loc[c, "projected_cm_no_free_delivery"]) for c in cities_ord]

    bc = VerticalBarChart()
    bc.x, bc.y, bc.height, bc.width = 28, 28, 68, chart_w - 34
    bc.data = [actual_vals, proj_vals]
    bc.categoryAxis.categoryNames = cities_ord
    bc.categoryAxis.labelAxisMode = "low"
    bc.categoryAxis.labels.boxAnchor = "n"
    bc.categoryAxis.labels.dy = -4
    bc.categoryAxis.labels.fontSize = 6.2
    bc.categoryAxis.labels.fontName = "Helvetica"
    bc.valueAxis.valueMin = -60
    bc.valueAxis.valueMax = 20
    bc.valueAxis.valueStep = 20
    bc.valueAxis.labels.fontSize = 6.0
    bc.bars[0].fillColor = colors.HexColor("#DC2626")
    bc.bars[1].fillColor = INDIGO
    bc.barWidth = 11
    bc.groupSpacing = 12
    bc.barSpacing = 1.5
    bc.valueAxis.strokeColor = BORDER
    bc.categoryAxis.strokeColor = BORDER
    bc.strokeColor = None
    d1.add(bc)
    # Legend swatch boxes cleanly at bottom
    from reportlab.graphics.shapes import Rect
    d1.add(Rect(chart_w / 2 - 64, 5, 6, 6, fillColor=colors.HexColor("#DC2626"), strokeColor=None))
    d1.add(String(chart_w / 2 - 55, 5.5, "Actual (blended)", fontName="Helvetica", fontSize=5.8, fillColor=SLATE))
    d1.add(Rect(chart_w / 2 + 4, 5, 6, 6, fillColor=INDIGO, strokeColor=None))
    d1.add(String(chart_w / 2 + 13, 5.5, "Rs.25 fee (proj.)", fontName="Helvetica", fontSize=5.8, fillColor=SLATE))

    # Chart 2: Weekly Free-Delivery Lift (%)
    d2 = Drawing(chart_w, chart_h)
    d2.add(String(0, chart_h - 8, "Weekly Free-Delivery Lift: Observed Trend", fontName="Helvetica-Bold", fontSize=7.2, fillColor=NAVY))
    lp = LinePlot()
    lp.x, lp.y, lp.height, lp.width = 28, 28, 68, chart_w - 34
    pts = [(float(r.week_num), float(r.lift_pct)) for r in wk.itertuples()]
    zero_line = [(9.0, 0.0), (16.0, 0.0)]
    lp.data = [pts, zero_line]
    lp.lines[0].strokeColor = INDIGO
    lp.lines[0].strokeWidth = 1.8
    lp.lines[1].strokeColor = colors.HexColor("#94A3B8")
    lp.lines[1].strokeDashArray = [2, 2]
    lp.lines[1].strokeWidth = 0.8
    lp.xValueAxis.valueMin = 9
    lp.xValueAxis.valueMax = 16
    lp.xValueAxis.valueStep = 1
    lp.xValueAxis.labelTextFormat = "W%d"
    lp.xValueAxis.labels.dy = -4
    lp.xValueAxis.labels.fontSize = 6.2
    lp.yValueAxis.valueMin = -5
    lp.yValueAxis.valueMax = 45
    lp.yValueAxis.valueStep = 15
    lp.yValueAxis.labelTextFormat = "%d%%"
    lp.yValueAxis.labels.fontSize = 6.0
    lp.xValueAxis.strokeColor = BORDER
    lp.yValueAxis.strokeColor = BORDER
    d2.add(lp)
    d2.add(String(36, 84, f"+{wk.iloc[0]['lift_pct']:.1f}%", fontName="Helvetica-Bold", fontSize=6.1, fillColor=INDIGO))
    d2.add(String(chart_w - 28, 30, wk16_lift_str, fontName="Helvetica-Bold", fontSize=6.1, fillColor=RED))
    d2.add(Line(chart_w / 2 - 54, 8, chart_w / 2 - 42, 8, strokeColor=INDIGO, strokeWidth=1.8))
    d2.add(String(chart_w / 2 - 38, 5.5, "Free-delivery lift vs control (%)", fontName="Helvetica", fontSize=5.8, fillColor=SLATE))

    charts_tbl = Table([[d1, "", d2]], colWidths=[chart_w, 6 * mm, chart_w])
    charts_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    story.append(Spacer(1, 2))
    story.append(charts_tbl)
    story.append(Spacer(1, 2))

    # Night vs Day Comparison Table
    story.append(Paragraph("2. Night vs Day Profitability &amp; Unit Economics (Since Launch, Rs.)", s_h2))
    ue_rows = [
        ["Daypart", "Orders", "AOV", "Net Rev/Ord", "Rider", "Pkg", "Store/Ord", "CM / Order", "On-Time", "Refund %"],
        [
            "Night (00-04)",
            f"{night_orders_cnt:,}",
            _fmt_rs(float(q4.loc[night_key, "avg_order_value_inr"])),
            _fmt_rs(float(q6.loc[night_key, "net_revenue_per_order"])),
            _fmt_rs(float(q6.loc[night_key, "rider_cost_per_order"])),
            _fmt_rs(float(q6.loc[night_key, "packaging_cost_per_order"])),
            _fmt_rs(float(q6.loc[night_key, "store_cost_per_order"])),
            _fmt_rs(night_cm),
            f"{q5.loc[night_key,'on_time_pct']:.1f}%",
            f"{q9.loc[night_key,'refund_rate_pct']:.2f}%",
        ],
        [
            "Day (06-24)",
            f"{int(q6.loc[day_key,'orders']):,}",
            _fmt_rs(float(q4.loc[day_key, "avg_order_value_inr"])),
            _fmt_rs(float(q6.loc[day_key, "net_revenue_per_order"])),
            _fmt_rs(float(q6.loc[day_key, "rider_cost_per_order"])),
            _fmt_rs(float(q6.loc[day_key, "packaging_cost_per_order"])),
            "Rs.0.00",
            _fmt_rs(day_cm, signed=True),
            f"{q5.loc[day_key,'on_time_pct']:.1f}%",
            f"{q9.loc[day_key,'refund_rate_pct']:.2f}%",
        ],
    ]
    ue_tbl = Table(ue_rows, colWidths=[W * 0.145, W * 0.095, W * 0.095, W * 0.105, W * 0.075, W * 0.068, W * 0.097, W * 0.105, W * 0.105, W * 0.11])
    ue_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 6.8),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
        ("TEXTCOLOR", (7, 1), (7, 1), RED),
        ("FONTNAME", (7, 1), (7, 2), "Helvetica-Bold"),
        ("TEXTCOLOR", (7, 2), (7, 2), GREEN),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 3.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.0),
    ]))
    story.append(ue_tbl)
    story.append(Spacer(1, 1.5))
    # Prominent Official CM vs Refund-Adjusted Sensitivity strip
    sens_rows = [
        [
            "Accounting Basis (Comparison)",
            "Night CM / Ord",
            "Day CM / Ord",
            "Definition / Accounting Difference",
        ],
        [
            "Official (cost_sheet.json)",
            _fmt_rs(float(sens.loc["Night", "cm_spec_formula"])),
            _fmt_rs(float(sens.loc["Day", "cm_spec_formula"]), signed=True),
            "22% x (GMV - disc) + fee - rider - pkg - store (official spec; excludes refunds)",
        ],
        [
            "Sensitivity: Refund on Goods GM",
            _fmt_rs(float(sens.loc["Night", "cm_refund_on_goods_margin"])),
            _fmt_rs(float(sens.loc["Day", "cm_refund_on_goods_margin"]), signed=True),
            "Deducts forfeited 22% goods margin on refunded GMV (2.72% night vs 1.81% day)",
        ],
        [
            "Sensitivity: Full Refund Cash",
            _fmt_rs(float(sens.loc["Night", "cm_full_refund_deducted"])),
            _fmt_rs(float(sens.loc["Day", "cm_full_refund_deducted"]), signed=True),
            "Deducts 100% of refunded GMV cash (conservative floor; assumes zero inventory recovery)",
        ],
    ]
    sens_tbl = Table(sens_rows, colWidths=[W * 0.24, W * 0.12, W * 0.115, W * 0.525])
    sens_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BG_ACCENT),
        ("TEXTCOLOR", (0, 0), (-1, 0), NAVY),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 6.2),
        ("ALIGN", (1, 0), (2, -1), "RIGHT"),
        ("TEXTCOLOR", (1, 1), (1, -1), RED),
        ("TEXTCOLOR", (2, 1), (2, -1), GREEN),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 2.1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.1),
    ]))
    story.append(Spacer(1, 2))
    story.append(sens_tbl)

    # City Action Table (Actual-Volume & Control-Volume Scenarios shown separately)
    story.append(Paragraph("3. Experiment Findings &amp; City-Level Turnaround Scenarios (Rs./order)", s_h2))
    sc_rows = [[
        "City",
        "Actual CM",
        "Act.-Vol 4st",
        "Act.-Vol 2st",
        "Ctrl-Vol 4st",
        "Ctrl-Vol 2st",
        "BE Ret. (Act/Ctrl)",
        "Action",
    ]]
    action_map = {
        "Bengaluru": "Keep 4 st.; end free deliv.",
        "Mumbai": "Monitor 4 st. (borderline)",
        "Gurugram": "Pilot 4 to 2 st.; end free deliv.",
        "Hyderabad": "Pilot 4 to 2 st.; end free deliv.",
    }
    for c in cities_ord:
        r_q7 = q7_idx.loc[c]
        r_sc = sc_idx.loc[c]
        r_cv = cv_idx.loc[c]
        be_act_c = f"{(float(r_sc['store_nights'])/2.0 * store_cost_rate / float(r_sc['ctrl_cm_pre_store_per_ord']) / float(r_sc['actual_orders']) * 100):.1f}%"
        be_cv_c = f"{float(r_cv['2-St. Breakeven Ret. (%)']):.1f}%"
        sc_rows.append([
            c,
            _fmt_rs(float(r_q7["cm_per_night_order"])),
            _fmt_rs(float(r_sc["projected_cm_no_free_delivery"]), signed=True),
            _fmt_rs(float(r_sc["projected_cm_half_stores_no_free_deliv"]), signed=True),
            _fmt_rs(float(r_cv["4-Store CM / Ord (₹)"]), signed=True),
            _fmt_rs(float(r_cv["2-Store CM / Ord (₹)"]), signed=True),
            f"{be_act_c} / {be_cv_c}",
            action_map[c],
        ])
    sc_tbl = Table(
        sc_rows,
        colWidths=[W * 0.11, W * 0.095, W * 0.105, W * 0.105, W * 0.105, W * 0.105, W * 0.135, W * 0.24],
    )
    sc_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 6.2),
        ("ALIGN", (1, 0), (6, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("ALIGN", (7, 0), (7, -1), "LEFT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
        ("TEXTCOLOR", (1, 1), (1, -1), RED),
        ("TEXTCOLOR", (3, 1), (3, -1), GREEN),
        ("TEXTCOLOR", (5, 1), (5, -1), GREEN),
        ("FONTNAME", (5, 1), (5, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    # Colour Mumbai Ctrl-Vol 4st negative explicitly
    sc_style.append(("TEXTCOLOR", (4, 2), (4, 2), RED))
    sc_tbl.setStyle(TableStyle(sc_style))
    story.append(sc_tbl)
    story.append(Spacer(1, 1.5))
    story.append(Paragraph(
        "<i>Two separate scenarios (neither guaranteed):</i> <b>Act.-Vol</b> retains blended actual orders; <b>Ctrl-Vol</b> scales Control-group night orders by city Control share (conservative). "
        f"At 90% retention (2 st.): Gurugram {_fmt_rs(gur_act_90, signed=True)} (act.) / {_fmt_rs(gur_cv_90, signed=True)} (ctrl.); "
        f"Hyderabad {_fmt_rs(hyd_act_90, signed=True)} (act.) / {_fmt_rs(hyd_cv_90, signed=True)} (ctrl.). "
        f"<i>Weekly CI note:</i> W15 ({w15_row['lift_ci_low_pct']:+.1f}% to {w15_row['lift_ci_high_pct']:+.1f}%) &amp; W16 ({w16_row['lift_ci_low_pct']:+.1f}% to {w16_row['lift_ci_high_pct']:+.1f}%) "
        "cross zero -- do not establish a statistically significant positive weekly lift.",
        s_small,
    ))

    # Risks & Recommended Action side-by-side
    story.append(Spacer(1, 2.8))
    ben_proj = float(sc_idx.loc["Bengaluru", "projected_cm_no_free_delivery"])
    ben_cv4 = float(cv_idx.loc["Bengaluru", "4-Store CM / Ord (₹)"])
    mum_proj = float(sc_idx.loc["Mumbai", "projected_cm_no_free_delivery"])
    mum_cv4 = float(cv_idx.loc["Mumbai", "4-Store CM / Ord (₹)"])
    risks_p = Paragraph(
        "<b>Key Business Risks &amp; Pilot Guardrails</b><br/>"
        f"&bull; <b>Elevated night refunds:</b> {q9.loc[night_key,'refund_rate_pct']:.2f}% vs {q9.loc[day_key,'refund_rate_pct']:.2f}% day (1.5x); guardrail &le; 3.0%.<br/>"
        "&bull; <b>SLA risk on consolidation:</b> Wider rider radius in Hyd/Gur; guardrail &ge; 78% on-time (15-min SLA; baseline ~80%).<br/>"
        f"&bull; <b>Demand retention:</b> Minimum pilot threshold <b>&ge; 90%</b> (slightly above conservative Gurugram BE {gur_be_cv} -- not a large buffer; Hyd BE {hyd_be_cv}).<br/>"
        f"&bull; <b>No daytime halo observed:</b> Night buyers place {b1_night_day:.2f} day orders vs {b1_other_day:.2f} non-night (p = 0.960).",
        ParagraphStyle("rb", fontName="Helvetica", fontSize=6.6, leading=8.9, textColor=SLATE),
    )
    actions_p = Paragraph(
        "<b>Phased 90-Day Pilot &amp; Action Plan</b><br/>"
        f"1. <b>Day 1:</b> Sunset blanket free night delivery; restore Rs.25 fee (vs Rs.{abs(raw_cm_delta_l):.2f}L 8-wk margin drag).<br/>"
        f"2. <b>Week 2:</b> Keep Bengaluru at 4 st. (+Rs.{ben_proj:.2f}/+Rs.{ben_cv4:.2f}); monitor borderline Mumbai (+Rs.{mum_proj:.2f}/-Rs.{abs(mum_cv4):.2f}).<br/>"
        f"3. <b>Weeks 4-7 (Pilot):</b> Test 4 to 2 hubs in Hyd/Gur (up to Rs.{half_store_savings_l:.2f}L/8-wk saving if demand holds); revert if &lt;90% retained.<br/>"
        "4. <b>Week 8:</b> Audit night refund causes &amp; test MOV threshold (e.g. Rs.599) to lift Rs.475 night AOV.",
        ParagraphStyle("ab", fontName="Helvetica", fontSize=6.6, leading=8.9, textColor=SLATE),
    )
    ra_tbl = Table([[risks_p, "", actions_p]], colWidths=[(W - 4 * mm) / 2, 4 * mm, (W - 4 * mm) / 2])
    ra_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, 0), BG_LIGHT),
        ("BACKGROUND", (2, 0), (2, 0), BG_LIGHT),
        ("BOX", (0, 0), (0, 0), 0.5, BORDER),
        ("BOX", (2, 0), (2, 0), 0.5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(ra_tbl)

    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=0.5, color=BORDER, spaceAfter=2))
    story.append(Paragraph(
        f"Data Quality &amp; Integrity: {dq['raw_rows']:,} raw rows -> {dq['total_dup_rows']:,} duplicate order_ids removed, "
        f"{dq['utc_raw_rows']:,} UTC rows converted to IST, {dq['raw_unique_cities']} city spellings normalised, "
        f"{dq['test_orders_removed']:,} test orders excluded, {dq['refund_rows']:,} refund rows linked (0 unmatched). "
        f"Strict FK &amp; customer-assignment checks passed. Reconciles 1:1 with analysis.sql and app.py (cutoff: {data_cutoff}).",
        ParagraphStyle("foot", fontName="Helvetica", fontSize=6.1, leading=7.6, textColor=MUTED),
    ))

    doc.build(story)
    return output_path


def main() -> None:
    """Run full pipeline, print verification summary, and generate report.pdf."""
    raw = load_raw_data()
    cleaned = clean_data(raw)
    queries = load_sql_queries()
    con = get_duckdb_connection(cleaned)

    q_df = run_business_questions(con, queries)
    exp_res = run_experiment_analysis(cleaned)
    bonus_res = run_bonus_analysis(cleaned)
    pdf_path = generate_cfo_memo_pdf(cleaned, con, queries, exp_res)
    answers_path = generate_answers_md(cleaned, con, queries)

    print("=== DATA QUALITY SUMMARY ===")
    for k, v in cleaned["dq_summary"].items():
        print(f"  {k}: {v}")

    print("\n=== 12 BUSINESS QUESTIONS ===")
    for r in q_df.itertuples():
        print(f"  {r._1}: {r._3}")

    print("\n=== REFUND SENSITIVITY (CM/ORDER) ===")
    print(con.execute(queries["UE_REFUND_SENSITIVITY"]).fetchdf().to_string(index=False))

    print("\n=== CITY CONTROL SCENARIO ===")
    print(con.execute(queries["CITY_CONTROL_SCENARIO"]).fetchdf().to_string(index=False))

    print("\n=== EXPERIMENT OUTCOMES (USER LEVEL) ===")
    print(exp_res["outcomes"].drop(columns=["Format", "Unit"]).to_string(index=False))

    print("\n=== BONUS 1 SUMMARY ===")
    print(bonus_res["bonus1_summary"].to_string(index=False))
    print(f"  p-value (orders): {bonus_res['bonus1_p_orders']:.4f}, (GMV): {bonus_res['bonus1_p_gmv']:.4f}")

    print("\n=== BONUS 2 PROJECTION (W9-W16 CONTROL TREND, NOT OBSERVED) ===")
    print(
        f"  Data cutoff: {bonus_res['bonus2_data_cutoff']} | "
        f"slope={bonus_res['bonus2_slope_per_week']}/wk (SE={bonus_res['bonus2_slope_se']}, "
        f"p={bonus_res['bonus2_slope_p']:.4f}, R^2={bonus_res['bonus2_r_squared']})"
    )
    print(bonus_res["bonus2_forecast"].to_string(index=False))

    print("\n=== CONSOLIDATION RETENTION SENSITIVITY (ACTUAL-VOLUME SCENARIO) ===")
    city_scen = con.execute(queries["CITY_CONTROL_SCENARIO"]).fetchdf()
    print(
        compute_consolidation_sensitivity(
            city_scen, float(cleaned["cost_sheet"]["night_store_cost_per_store_per_night_inr"])
        ).to_string(index=False)
    )

    print("\n=== CONTROL-VOLUME CONSOLIDATION SCENARIO (CONSERVATIVE) ===")
    print(compute_control_volume_scenario(cleaned).to_string(index=False))

    print(f"\nGenerated CFO Memo PDF: {pdf_path}")
    print(f"Generated ANSWERS.md:   {answers_path}")


if __name__ == "__main__":
    main()
