"""Automated unit and integrity tests for Zippto Night Owl.

Written with stdlib ``unittest`` so the suite runs cleanly under both
``pytest`` and ``python -m unittest discover -s tests -v``.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import analysis as an  # noqa: E402


def _make_synthetic_raw() -> dict:
    """Build a minimal synthetic dataset covering cleaning, UTC/IST, refunds, and store-nights."""
    customers = pd.DataFrame(
        {
            "customer_id": ["C1", "C2"],
            "city": ["Bengaluru", "Mumbai"],
            "signup_date": ["2026-01-01", "2026-01-02"],
        }
    )
    stores = pd.DataFrame(
        {
            "store_id": ["S1", "S2"],
            "city": ["Bengaluru", "Mumbai"],
            "night_enabled": [True, True],
        }
    )
    riders = pd.DataFrame(
        {
            "rider_id": ["R1", "R2"],
            "city": ["Bengaluru", "Mumbai"],
        }
    )
    exp = pd.DataFrame(
        {
            "customer_id": ["C1", "C2"],
            "experiment_group": ["control", "free_delivery"],
            "assigned_at": ["2026-09-28", "2026-09-28"],
        }
    )
    rider_cost = pd.DataFrame(
        {
            "hour": list(range(24)),
            "rider_cost_per_order": [58.0 if h < 4 else (42.0 if h in (4, 5, 22, 23) else 34.0) for h in range(24)],
        }
    )
    cost_sheet = {
        "gross_margin_on_goods": 0.22,
        "packaging_cost_per_order": 7.0,
        "night_store_cost_per_store_per_night_inr": 2300.0,
    }
    orders = pd.DataFrame(
        [
            # O1: Night order stamped in UTC (2026-09-27T18:45:00Z == 2026-09-28 00:15:00 IST)
            {
                "order_id": "O1",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "bengaluru ",
                "created_at": "2026-09-27T18:45:00Z",
                "source_system": "legacy_pos",
                "status": "DELIVERED",
                "gmv": 500.0,
                "discount": 50.0,
                "delivery_fee": 25.0,
                "promo_code": "NIGHT15",
                "promised_minutes": 15,
                "delivered_minutes": 12.0,
                "is_test": False,
            },
            # Exact duplicate of O1
            {
                "order_id": "O1",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "bengaluru ",
                "created_at": "2026-09-27T18:45:00Z",
                "source_system": "legacy_pos",
                "status": "DELIVERED",
                "gmv": 500.0,
                "discount": 50.0,
                "delivery_fee": 25.0,
                "promo_code": "NIGHT15",
                "promised_minutes": 15,
                "delivered_minutes": 12.0,
                "is_test": False,
            },
            # Non-exact duplicate of O1 (different city spelling & IST format)
            {
                "order_id": "O1",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "BLR",
                "created_at": "2026-09-28 00:15:00",
                "source_system": "app",
                "status": "DELIVERED",
                "gmv": 500.0,
                "discount": 50.0,
                "delivery_fee": 25.0,
                "promo_code": "NIGHT15",
                "promised_minutes": 15,
                "delivered_minutes": 12.0,
                "is_test": False,
            },
            # O1-R: Refund row stamped +6h later (06:15 IST daytime)
            {
                "order_id": "O1-R",
                "customer_id": "C1",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "Bengaluru",
                "created_at": "2026-09-28 06:15:00",
                "source_system": "app",
                "status": "REFUNDED",
                "gmv": -200.0,
                "discount": 0.0,
                "delivery_fee": 0.0,
                "promo_code": None,
                "promised_minutes": 15,
                "delivered_minutes": np.nan,
                "is_test": False,
            },
            # O2: Day order in Mumbai (S2 has ZERO night orders on 2026-09-28!)
            {
                "order_id": "O2",
                "customer_id": "C2",
                "store_id": "S2",
                "rider_id": "R2",
                "city": "Bombay",
                "created_at": "2026-09-28 14:00:00",
                "source_system": "app",
                "status": "DELIVERED",
                "gmv": 600.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
                "promo_code": None,
                "promised_minutes": 10,
                "delivered_minutes": 11.0,
                "is_test": False,
            },
            # Test order (must be excluded)
            {
                "order_id": "T1",
                "customer_id": "C_TEST_QA",
                "store_id": "S1",
                "rider_id": "R1",
                "city": "Bengaluru",
                "created_at": "2026-09-28 12:00:00",
                "source_system": "app",
                "status": "DELIVERED",
                "gmv": 100.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
                "promo_code": None,
                "promised_minutes": 10,
                "delivered_minutes": 9.0,
                "is_test": True,
            },
            # Cancelled order (must be excluded from delivered)
            {
                "order_id": "O3",
                "customer_id": "C2",
                "store_id": "S2",
                "rider_id": "R2",
                "city": "Mumbai",
                "created_at": "2026-09-28 15:00:00",
                "source_system": "app",
                "status": "CANCELLED",
                "gmv": 400.0,
                "discount": 0.0,
                "delivery_fee": 15.0,
                "promo_code": None,
                "promised_minutes": 10,
                "delivered_minutes": np.nan,
                "is_test": False,
            },
        ]
    )
    return {
        "orders": orders,
        "customers": customers,
        "stores": stores,
        "riders": riders,
        "experiment_assignment": exp,
        "cost_rider_by_hour": rider_cost,
        "cost_sheet": cost_sheet,
    }


class TestDataCleaningAndTimezone(unittest.TestCase):
    def test_utc_to_ist_cross_midnight_conversion(self) -> None:
        ts = pd.Series(["2026-09-27T18:45:00Z", "2026-09-28 14:00:00"])
        ist, is_utc = an._convert_timestamps_to_ist(ts)
        self.assertEqual(list(is_utc), [True, False])
        self.assertEqual(ist.iloc[0], pd.Timestamp("2026-09-28 00:15:00"))
        self.assertEqual(ist.iloc[1], pd.Timestamp("2026-09-28 14:00:00"))

    def test_deduplication_city_normalization_and_exclusions(self) -> None:
        cleaned = an.clean_data(_make_synthetic_raw())
        dq = cleaned["dq_summary"]
        # 2 duplicates of O1 (1 exact + 1 differing in city/timestamp)
        self.assertEqual(dq["exact_dup_rows"], 1)
        self.assertEqual(dq["non_exact_dup_rows"], 1)
        self.assertEqual(dq["total_dup_rows"], 2)
        self.assertEqual(dq["test_orders_removed"], 1)
        self.assertEqual(dq["cancelled_orders"], 1)
        self.assertEqual(dq["delivered_orders"], 2)
        self.assertEqual(set(cleaned["orders_delivered"]["city"]), {"Bengaluru", "Mumbai"})


class TestRefundLinkage(unittest.TestCase):
    def test_refund_linked_by_order_id_not_timestamp(self) -> None:
        cleaned = an.clean_data(_make_synthetic_raw())
        deliv = cleaned["orders_delivered"].set_index("order_id")
        # O1 is night (00:15 IST); its +6h refund must attach to O1 (not day order O2)
        self.assertTrue(bool(deliv.loc["O1", "is_night"]))
        self.assertAlmostEqual(float(deliv.loc["O1", "refund_amount"]), 200.0)
        self.assertAlmostEqual(float(deliv.loc["O1", "net_gmv"]), 300.0)
        self.assertAlmostEqual(float(deliv.loc["O2", "refund_amount"]), 0.0)
        self.assertEqual(len(cleaned["orders_delivered"]), 2)

    def test_unmatched_refund_raises(self) -> None:
        raw = _make_synthetic_raw()
        bad_ref = raw["orders"].iloc[[3]].copy()
        bad_ref["order_id"] = "O999-R"
        raw["orders"] = pd.concat([raw["orders"], bad_ref], ignore_index=True)
        with self.assertRaises(ValueError):
            an.clean_data(raw)


class TestContributionMargin(unittest.TestCase):
    def test_official_formula_and_zero_order_store_night_allocation(self) -> None:
        cleaned = an.clean_data(_make_synthetic_raw())
        # 2 night-enabled stores (S1 active with O1, S2 ZERO night orders) x 1 night = 2 store-nights
        self.assertEqual(len(cleaned["store_nights"]), 2)
        self.assertEqual(cleaned["dq_summary"]["zero_order_store_nights"], 1)

        m = an.compute_filtered_metrics(
            cleaned,
            cities=["Bengaluru", "Mumbai"],
            hour_bands=an.HOUR_BAND_ORDER,
            week_range=(9, 16),
            exp_groups=["control", "free_delivery"],
        )
        # O1 night: net_rev = 0.22*(500-50) + 25 = 124.0; rider=58; pkg=7 => cm_pre = 59.0
        # Fixed night store cost = 2 * 2300 = 4600 (includes S2 zero-order night!)
        self.assertAlmostEqual(m["store_cost_total"], 4600.0)
        self.assertAlmostEqual(m["night_cm_per_order"], 59.0 - 4600.0)

        # O2 day: net_rev = 0.22*(600-0) + 15 = 147.0; rider=34; pkg=7 => cm_pre = 106.0 (no store cost)
        self.assertAlmostEqual(m["day_cm_per_order"], 106.0)

    def test_city_specific_fixed_cost_allocation_and_zero_denom(self) -> None:
        raw = _make_synthetic_raw()
        # Skew assignment shares sharply by city:
        #   Bengaluru: 1 control, 3 free_delivery -> control = 0.25, free_delivery = 0.75
        #   Mumbai:    1 free_delivery, 0 control -> control = 0.00, free_delivery = 1.00
        # Global control share = 1/5 = 0.20 (must NOT be used for Bengaluru!)
        raw["customers"] = pd.DataFrame(
            {
                "customer_id": ["C1", "C2", "C3", "C4", "C5"],
                "city": ["Bengaluru", "Mumbai", "Bengaluru", "Bengaluru", "Bengaluru"],
                "signup_date": ["2026-01-01"] * 5,
            }
        )
        raw["experiment_assignment"] = pd.DataFrame(
            {
                "customer_id": ["C1", "C2", "C3", "C4", "C5"],
                "experiment_group": ["control", "free_delivery", "free_delivery", "free_delivery", "free_delivery"],
                "assigned_at": ["2026-09-28"] * 5,
            }
        )
        cleaned = an.clean_data(raw)

        m_ben_ctrl = an.compute_filtered_metrics(
            cleaned, ["Bengaluru"], ["Night (00-04)"], (9, 16), ["control"]
        )
        self.assertAlmostEqual(m_ben_ctrl["city_exp_share"]["Bengaluru"], 0.25)
        self.assertAlmostEqual(m_ben_ctrl["exp_share"], 0.25)
        self.assertAlmostEqual(m_ben_ctrl["store_cost_total"], 2300.0 * 0.25)
        # O1 night cm_pre = 59.0; after city-specific fixed cost allocation: 59.0 - 575.0 = -516.0
        self.assertAlmostEqual(m_ben_ctrl["night_cm_per_order"], 59.0 - 575.0)

        # Missing group in Mumbai (0 control users) and empty exp_groups must return 0 safely
        m_mum_ctrl = an.compute_filtered_metrics(
            cleaned, ["Mumbai"], ["Night (00-04)"], (9, 16), ["control"]
        )
        self.assertAlmostEqual(m_mum_ctrl["city_exp_share"]["Mumbai"], 0.0)
        self.assertAlmostEqual(m_mum_ctrl["store_cost_total"], 0.0)

        m_empty_grp = an.compute_filtered_metrics(
            cleaned, ["Bengaluru"], ["Night (00-04)"], (9, 16), []
        )
        self.assertAlmostEqual(m_empty_grp["exp_share"], 0.0)
        self.assertAlmostEqual(m_empty_grp["store_cost_total"], 0.0)

        # Multi-city sum uses each city's own share: (1 * 0.25 + 1 * 0.0) * 2300 = 575.0
        m_both_ctrl = an.compute_filtered_metrics(
            cleaned, ["Bengaluru", "Mumbai"], ["Night (00-04)"], (9, 16), ["control"]
        )
        self.assertAlmostEqual(m_both_ctrl["store_cost_total"], 575.0)
        self.assertAlmostEqual(m_both_ctrl["exp_share"], 0.125)

    def test_consolidation_retention_sensitivity(self) -> None:
        scen = pd.DataFrame(
            [
                {
                    "city": "Hyderabad",
                    "actual_orders": 5000,
                    "store_nights": 224,
                    "ctrl_cm_pre_store_per_ord": 60.0,
                }
            ]
        )
        res = an.compute_consolidation_sensitivity(scen, 2300.0, cities=("Hyderabad",))
        # half_fixed = 112 * 2300 = 257600; @100% = 60 - 257600/5000 = 8.48
        self.assertAlmostEqual(float(res.iloc[0]["CM @ 100% Ret. (₹)"]), 8.48)
        # @80% = 60 - 257600/4000 = -4.40
        self.assertAlmostEqual(float(res.iloc[0]["CM @ 80% Ret. (₹)"]), -4.40)
        self.assertEqual(res.iloc[0]["Breakeven Retention"], "85.9%")


class TestIntegrityValidation(unittest.TestCase):
    def test_duplicate_customer_in_customers_raises(self) -> None:
        raw = _make_synthetic_raw()
        raw["customers"] = pd.concat([raw["customers"], raw["customers"].iloc[[0]]], ignore_index=True)
        with self.assertRaises(ValueError):
            an.clean_data(raw)

    def test_duplicate_assignment_raises(self) -> None:
        raw = _make_synthetic_raw()
        raw["experiment_assignment"] = pd.concat(
            [raw["experiment_assignment"], raw["experiment_assignment"].iloc[[0]]], ignore_index=True
        )
        with self.assertRaises(ValueError):
            an.clean_data(raw)

    def test_extra_assignment_not_in_customers_raises(self) -> None:
        raw = _make_synthetic_raw()
        extra = pd.DataFrame(
            {"customer_id": ["C999"], "experiment_group": ["control"], "assigned_at": ["2026-09-28"]}
        )
        raw["experiment_assignment"] = pd.concat([raw["experiment_assignment"], extra], ignore_index=True)
        with self.assertRaises(ValueError):
            an.clean_data(raw)

    def test_missing_experiment_group_raises(self) -> None:
        raw = _make_synthetic_raw()
        raw["experiment_assignment"].loc[0, "experiment_group"] = np.nan
        with self.assertRaises(ValueError):
            an.clean_data(raw)

    def test_unknown_store_fk_in_delivered_raises(self) -> None:
        raw = _make_synthetic_raw()
        raw["orders"].loc[raw["orders"]["order_id"] == "O2", "store_id"] = "S_MISSING"
        with self.assertRaises(ValueError):
            an.clean_data(raw)

    def test_unknown_rider_fk_in_delivered_raises(self) -> None:
        raw = _make_synthetic_raw()
        raw["orders"].loc[raw["orders"]["order_id"] == "O2", "rider_id"] = "R_MISSING"
        with self.assertRaises(ValueError):
            an.clean_data(raw)

    def test_missing_hourly_cost_mapping_raises(self) -> None:
        raw = _make_synthetic_raw()
        raw["cost_rider_by_hour"] = raw["cost_rider_by_hour"][raw["cost_rider_by_hour"]["hour"] != 14]
        with self.assertRaises(ValueError):
            an.clean_data(raw)


class TestStatisticalCalculations(unittest.TestCase):
    def test_welch_diff_ci_matches_scipy(self) -> None:
        rng = np.random.default_rng(42)
        treat = rng.normal(loc=1.2, scale=0.8, size=500)
        ctrl = rng.normal(loc=1.0, scale=0.6, size=480)
        res = an._welch_diff_ci(treat, ctrl)
        sp = stats.ttest_ind(treat, ctrl, equal_var=False)
        self.assertAlmostEqual(res["p_val"], float(sp.pvalue), places=10)
        self.assertAlmostEqual(res["diff"], float(treat.mean() - ctrl.mean()), places=10)
        self.assertLess(res["ci_low"], res["diff"])
        self.assertGreater(res["ci_high"], res["diff"])

    def test_two_prop_z_test(self) -> None:
        res = an._two_prop_z_test(220, 1000, 200, 1000)
        self.assertAlmostEqual(res["t_mean"], 0.22)
        self.assertAlmostEqual(res["c_mean"], 0.20)
        self.assertAlmostEqual(res["diff"], 0.02)
        self.assertTrue(0.0 < res["p_val"] < 1.0)
        self.assertLess(res["ci_low"], 0.02)
        self.assertGreater(res["ci_high"], 0.02)


class TestRealDatasetPipeline(unittest.TestCase):
    def test_real_dataset_integrity_and_forecast_intervals(self) -> None:
        raw = an.load_raw_data()
        cleaned = an.clean_data(raw)
        self.assertTrue(cleaned["dq_summary"]["integrity_checks_passed"])
        self.assertEqual(cleaned["dq_summary"]["delivered_orders"], 316981)
        self.assertEqual(cleaned["dq_summary"]["total_dup_rows"], 3702)
        self.assertEqual(cleaned["dq_summary"]["utc_raw_rows"], 102224)

        bonus = an.run_bonus_analysis(cleaned)
        self.assertEqual(bonus["bonus2_data_cutoff"], "2026-11-22")
        widths = bonus["bonus2_forecast"]["pi_half_width"].tolist()
        # OLS 95% prediction interval must strictly widen across W17 -> W20
        self.assertEqual(widths, sorted(widths))
        self.assertLess(widths[0], widths[-1])


class TestControlledEnhancements(unittest.TestCase):
    def test_control_volume_scenario_matches_targets_and_preserves_actual(self) -> None:
        raw = an.load_raw_data()
        cleaned = an.clean_data(raw)
        con = an.get_duckdb_connection(cleaned)
        queries = an.load_sql_queries()
        city_scen = con.execute(queries["CITY_CONTROL_SCENARIO"]).fetchdf()
        con.close()

        # Original actual-volume scenario preserved unchanged
        act = an.compute_consolidation_sensitivity(city_scen, 2300.0).set_index("City")
        self.assertEqual(act.loc["Gurugram", "Breakeven Retention"], "80.5%")
        self.assertEqual(act.loc["Hyderabad", "Breakeven Retention"], "80.4%")

        # New conservative control-volume scenario matches validation targets
        cv = an.compute_control_volume_scenario(cleaned).set_index("City")
        self.assertAlmostEqual(float(cv.loc["Bengaluru", "4-Store CM / Ord (₹)"]), 7.90, places=2)
        self.assertAlmostEqual(float(cv.loc["Bengaluru", "2-Store CM / Ord (₹)"]), 34.86, places=2)
        self.assertAlmostEqual(float(cv.loc["Mumbai", "4-Store CM / Ord (₹)"]), -0.74, places=2)
        self.assertAlmostEqual(float(cv.loc["Mumbai", "2-Store CM / Ord (₹)"]), 30.60, places=2)
        self.assertAlmostEqual(float(cv.loc["Gurugram", "4-Store CM / Ord (₹)"]), -47.92, places=2)
        self.assertAlmostEqual(float(cv.loc["Gurugram", "2-Store CM / Ord (₹)"]), 6.58, places=2)
        self.assertAlmostEqual(float(cv.loc["Hyderabad", "4-Store CM / Ord (₹)"]), -43.85, places=2)
        self.assertAlmostEqual(float(cv.loc["Hyderabad", "2-Store CM / Ord (₹)"]), 9.72, places=2)
        self.assertAlmostEqual(float(cv.loc["Gurugram", "2-St. Breakeven Ret. (%)"]), 89.2, places=1)
        self.assertAlmostEqual(float(cv.loc["Hyderabad", "2-St. Breakeven Ret. (%)"]), 84.6, places=1)
        self.assertAlmostEqual(float(cv.loc["Gurugram", "2-St. CM @ 90% Ret. (₹)"]), 0.52, places=2)
        self.assertAlmostEqual(float(cv.loc["Hyderabad", "2-St. CM @ 90% Ret. (₹)"]), 3.76, places=2)

    def test_store_drilldown_cost_allocation_and_zero_night_orders(self) -> None:
        raw = _make_synthetic_raw()
        cleaned = an.clean_data(raw)
        # S2 is night-enabled but has ZERO night orders on 2026-09-28
        mum_stores = an.compute_store_performance(
            cleaned, "Mumbai", an.HOUR_BAND_ORDER, (9, 16), ["control", "free_delivery"]
        ).set_index("Store ID")
        self.assertEqual(mum_stores.loc["S2", "Night Orders"], 0)
        self.assertTrue(pd.isna(mum_stores.loc["S2", "Night CM / Order (₹)"]))
        self.assertAlmostEqual(float(mum_stores.loc["S2", "Alloc. Night Fixed Cost (₹)"]), 2300.0)
        # Day CM excludes overnight fixed cost (O2: 0.22*600 + 15 - 34 - 7 = 106.0)
        self.assertAlmostEqual(float(mum_stores.loc["S2", "Day CM / Order (₹)"]), 106.0)

        # S1 has 1 night order (O1: cm_pre = 59.0) and 1 store-night (2300)
        ben_stores = an.compute_store_performance(
            cleaned, "Bengaluru", an.HOUR_BAND_ORDER, (9, 16), ["control", "free_delivery"]
        ).set_index("Store ID")
        self.assertAlmostEqual(float(ben_stores.loc["S1", "Night CM / Order (₹)"]), 59.0 - 2300.0)

    def test_city_hour_band_margin_reconciles_fixed_cost_once(self) -> None:
        raw = an.load_raw_data()
        cleaned = an.clean_data(raw)
        all_cities = sorted(cleaned["orders_delivered"]["city"].unique().tolist())

        # Full post-launch, single experiment group (exercises city-specific shares)
        m = an.compute_filtered_metrics(
            cleaned, all_cities, an.HOUR_BAND_ORDER, (9, 16), ["control"]
        )
        tbl, alloc_total = an.compute_city_hour_band_margin(
            cleaned, all_cities, an.HOUR_BAND_ORDER, (9, 16), ["control"]
        )
        # Total fixed cost reconciles exactly (zero double-counting)
        self.assertAlmostEqual(alloc_total, m["store_cost_total"], places=6)
        self.assertAlmostEqual(float(tbl["_alloc_total"].sum()), m["store_cost_total"], places=6)
        # All daytime bands must have ZERO overnight fixed cost
        day_rows = tbl[tbl["Hour Band"] != "Night (00-04)"]
        self.assertTrue((day_rows["Alloc. Fixed Cost / Order (₹)"] == 0.0).all())
        self.assertTrue((day_rows["_alloc_total"] == 0.0).all())

    def test_city_hour_band_margin_zero_night_orders_retains_fixed_cost(self) -> None:
        cleaned = {
            "cost_sheet": {"night_store_cost_per_store_per_night_inr": 2300.0},
            "customers": pd.DataFrame(
                [
                    {"customer_id": "C1", "city": "Bengaluru"},
                    {"customer_id": "C2", "city": "Bengaluru"},
                    {"customer_id": "C3", "city": "Hyderabad"},
                ]
            ),
            "experiment_assignment": pd.DataFrame(
                [
                    {"customer_id": "C1", "experiment_group": "control"},
                    {"customer_id": "C2", "experiment_group": "free_delivery"},
                    {"customer_id": "C3", "experiment_group": "control"},
                ]
            ),
            "store_nights": pd.DataFrame(
                [
                    {"store_id": "S1", "city": "Bengaluru", "week_num": 9},
                    {"store_id": "S2", "city": "Hyderabad", "week_num": 9},
                ]
            ),
            # Bengaluru has ONLY daytime orders (zero night orders); Hyderabad has NO orders at all
            "orders_delivered": pd.DataFrame(
                [
                    {
                        "order_id": "O1",
                        "customer_id": "C1",
                        "city": "Bengaluru",
                        "hour_band": "Morning (06-12)",
                        "is_night": False,
                        "week_num": 9,
                        "experiment_group": "control",
                        "gmv": 500.0,
                        "refund_amount": 0.0,
                        "discount": 0.0,
                        "delivery_fee": 0.0,
                        "net_revenue": 110.0,
                        "rider_cost_per_order": 35.0,
                        "packaging_cost": 7.0,
                        "cm_before_store": 68.0,
                        "on_time": True,
                    }
                ]
            ),
        }

        # Case 1: Both cities, Night + Morning, control only
        # Expected fixed cost: BLR = 1 * 2300 * 0.5 = 1150, HYD = 1 * 2300 * 1.0 = 2300 (total 3450)
        m = an.compute_filtered_metrics(
            cleaned,
            ["Bengaluru", "Hyderabad"],
            ["Night (00-04)", "Morning (06-12)"],
            (9, 9),
            ["control"],
        )
        tbl, alloc_total = an.compute_city_hour_band_margin(
            cleaned,
            ["Bengaluru", "Hyderabad"],
            ["Night (00-04)", "Morning (06-12)"],
            (9, 9),
            ["control"],
        )
        self.assertAlmostEqual(m["store_cost_total"], 3450.0, places=6)
        self.assertAlmostEqual(alloc_total, m["store_cost_total"], places=6)
        self.assertAlmostEqual(float(tbl["_alloc_total"].sum()), m["store_cost_total"], places=6)

        night_rows = tbl[tbl["Hour Band"] == "Night (00-04)"].set_index("City")
        self.assertEqual(set(night_rows.index), {"Bengaluru", "Hyderabad"})
        for city, expected_fixed in [("Bengaluru", 1150.0), ("Hyderabad", 2300.0)]:
            row = night_rows.loc[city]
            self.assertEqual(int(row["Delivered Orders"]), 0)
            self.assertTrue(pd.isna(row["Var CM / Order (₹)"]))
            self.assertTrue(pd.isna(row["Alloc. Fixed Cost / Order (₹)"]))
            self.assertTrue(pd.isna(row["Final CM / Order (₹)"]))
            self.assertAlmostEqual(float(row["_alloc_total"]), expected_fixed, places=6)

        # Daytime band carries zero overnight fixed cost
        day_rows = tbl[tbl["Hour Band"] == "Morning (06-12)"]
        self.assertEqual(len(day_rows), 1)
        self.assertAlmostEqual(float(day_rows.iloc[0]["_alloc_total"]), 0.0, places=6)
        self.assertAlmostEqual(float(day_rows.iloc[0]["Alloc. Fixed Cost / Order (₹)"]), 0.0, places=6)

        # Case 2: Night-only band with zero orders across all selected cities
        m_n = an.compute_filtered_metrics(
            cleaned, ["Hyderabad"], ["Night (00-04)"], (9, 9), ["control"]
        )
        tbl_n, alloc_n = an.compute_city_hour_band_margin(
            cleaned, ["Hyderabad"], ["Night (00-04)"], (9, 9), ["control"]
        )
        self.assertEqual(len(tbl_n), 1)
        self.assertEqual(int(tbl_n.iloc[0]["Delivered Orders"]), 0)
        self.assertAlmostEqual(alloc_n, m_n["store_cost_total"], places=6)
        self.assertAlmostEqual(alloc_n, 2300.0, places=6)

        # Case 3: Pre-launch week (no store-nights) emits no zero-order Night row and reconciles to 0
        tbl_pre, alloc_pre = an.compute_city_hour_band_margin(
            cleaned, ["Hyderabad"], ["Night (00-04)"], (1, 8), ["control"]
        )
        self.assertEqual(len(tbl_pre), 0)
        self.assertAlmostEqual(alloc_pre, 0.0, places=6)

    def test_answers_md_matches_questions_and_sql(self) -> None:
        import tempfile

        raw = an.load_raw_data()
        cleaned = an.clean_data(raw)
        con = an.get_duckdb_connection(cleaned)
        queries = an.load_sql_queries()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = an.generate_answers_md(cleaned, con, queries, Path(tmpdir) / "ANSWERS.md")
            text = out_path.read_text(encoding="utf-8")
        con.close()
        for i in range(1, 13):
            self.assertIn(f"### Q{i}.", text)
            self.assertIn(queries[f"Q{i}"], text)
        self.assertIn("316,981 orders", text)
        self.assertIn("3,702 rows", text)


if __name__ == "__main__":
    unittest.main()
