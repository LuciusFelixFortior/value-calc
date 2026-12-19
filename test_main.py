#!/usr/bin/env python3
"""main.py 的单元测试。运行：python3 -m unittest -v"""

import csv
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import main as calc

ROOT = Path(__file__).resolve().parent


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "main.py"), *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=30,
    )


class TestBasicFormulas(unittest.TestCase):
    def test_pe_ratio(self):
        self.assertAlmostEqual(calc.pe_ratio(100, 5), 20.0)

    def test_pe_ratio_rejects_non_positive_eps(self):
        with self.assertRaises(ValueError):
            calc.pe_ratio(100, 0)
        with self.assertRaises(ValueError):
            calc.pe_ratio(100, -2)

    def test_pe_ratio_rejects_bad_price(self):
        with self.assertRaises(ValueError):
            calc.pe_ratio(0, 5)
        with self.assertRaises(ValueError):
            calc.pe_ratio(-10, 5)

    def test_dividend_yield(self):
        self.assertAlmostEqual(calc.dividend_yield(100, 3), 3.0)
        self.assertAlmostEqual(calc.dividend_yield(100, 0), 0.0)

    def test_dividend_yield_rejects_negative(self):
        with self.assertRaises(ValueError):
            calc.dividend_yield(100, -1)

    def test_margin_of_safety(self):
        self.assertAlmostEqual(calc.margin_of_safety(100, 130), 30 / 130 * 100)
        self.assertAlmostEqual(calc.margin_of_safety(130, 130), 0.0)
        self.assertLess(calc.margin_of_safety(150, 130), 0)

    def test_margin_of_safety_rating_bands(self):
        self.assertEqual(calc.margin_of_safety_rating(60)[0], "A")
        self.assertEqual(calc.margin_of_safety_rating(50)[0], "A")
        self.assertEqual(calc.margin_of_safety_rating(30)[0], "B")
        self.assertEqual(calc.margin_of_safety_rating(15)[0], "C")
        self.assertEqual(calc.margin_of_safety_rating(5)[0], "D")
        self.assertEqual(calc.margin_of_safety_rating(0)[0], "E")
        self.assertEqual(calc.margin_of_safety_rating(-10)[0], "F")

    def test_earnings_yield_is_pe_inverse(self):
        self.assertAlmostEqual(calc.earnings_yield(100, 5), 5.0)
        self.assertAlmostEqual(
            calc.earnings_yield(80, 4) * calc.pe_ratio(80, 4), 100.0
        )
        self.assertAlmostEqual(calc.earnings_yield(100, -5), -5.0)

    def test_peg_ratio(self):
        # PE=20，增长 20% -> PEG=1
        self.assertAlmostEqual(calc.peg_ratio(100, 5, 0.20), 1.0)
        with self.assertRaises(ValueError):
            calc.peg_ratio(100, 5, 0)
        with self.assertRaises(ValueError):
            calc.peg_ratio(100, 5, -0.1)

    def test_graham_number(self):
        self.assertAlmostEqual(
            calc.graham_number(5, 40), math.sqrt(22.5 * 5 * 40)
        )
        with self.assertRaises(ValueError):
            calc.graham_number(-1, 40)
        with self.assertRaises(ValueError):
            calc.graham_number(5, 0)

    def test_graham_growth_value(self):
        self.assertAlmostEqual(calc.graham_growth_value(5, 0.10), 142.5)
        self.assertAlmostEqual(calc.graham_growth_value(5, 0), 42.5)

    def test_fcf_yield(self):
        self.assertAlmostEqual(calc.fcf_yield(100, 6), 6.0)
        self.assertAlmostEqual(calc.fcf_yield(100, -2), -2.0)


class TestQualityMetrics(unittest.TestCase):
    def test_individual_metrics(self):
        self.assertAlmostEqual(calc.roe(200, 1000), 20.0)
        self.assertAlmostEqual(calc.roa(200, 2000), 10.0)
        self.assertAlmostEqual(calc.net_margin(200, 1600), 12.5)
        self.assertAlmostEqual(calc.debt_ratio(800, 2000), 40.0)
        self.assertAlmostEqual(calc.debt_to_equity(800, 1000), 0.8)
        self.assertAlmostEqual(calc.current_ratio(600, 300), 2.0)

    def test_quality_metrics_partial_data(self):
        metrics = calc.quality_metrics(net_income=200, equity=1000)
        self.assertEqual(set(metrics), {"roe"})

    def test_quality_metrics_no_data_raises(self):
        with self.assertRaises(ValueError):
            calc.quality_metrics()
        with self.assertRaises(ValueError):
            calc.quality_metrics(net_income=200)

    def test_quality_score_full_marks(self):
        metrics = {
            "roe": 25.0,
            "roa": 12.0,
            "net_margin": 30.0,
            "debt_ratio": 0.0,
            "current_ratio": 3.0,
        }
        self.assertAlmostEqual(calc.quality_score(metrics)["score"], 100.0)

    def test_quality_score_missing_not_penalised(self):
        # 只有 ROE 一项且达到满分线 -> 100 分，不因缺数据扣分。
        self.assertAlmostEqual(
            calc.quality_score({"roe": 20.0})["score"], 100.0
        )

    def test_quality_score_bad_company_scores_low(self):
        metrics = {"roe": -5.0, "debt_ratio": 90.0, "current_ratio": 0.5}
        self.assertLess(calc.quality_score(metrics)["score"], 20)


class TestDcf(unittest.TestCase):
    def test_dcf_zero_growth_matches_gordon_model(self):
        # 增长=永续增长时，DCF 应等于 FCF*(1+g)/(r-g)。
        value = calc.dcf_per_share(
            fcf=100, growth_rate=0.02, discount_rate=0.10,
            terminal_growth=0.02, years=10, shares=10,
        )
        expected = 100 * 1.02 / (0.10 - 0.02) / 10
        self.assertAlmostEqual(value, expected, places=6)

    def test_dcf_higher_growth_higher_value(self):
        low = calc.dcf_per_share(1000, 0.05, 0.10, shares=100)
        high = calc.dcf_per_share(1000, 0.10, 0.10, shares=100)
        self.assertGreater(high, low)

    def test_dcf_higher_discount_lower_value(self):
        low = calc.dcf_per_share(1000, 0.08, 0.08, shares=100)
        high = calc.dcf_per_share(1000, 0.08, 0.12, shares=100)
        self.assertGreater(low, high)

    def test_dcf_net_debt_reduces_equity_value(self):
        no_debt = calc.dcf_per_share(1000, 0.08, 0.10, shares=100, net_debt=0)
        with_debt = calc.dcf_per_share(1000, 0.08, 0.10, shares=100, net_debt=1000)
        self.assertAlmostEqual(no_debt - with_debt, 10.0)

    def test_dcf_detail_fields(self):
        result = calc.dcf_valuation(1000, 0.10, 0.09, shares=100)
        self.assertEqual(len(result["projections"]), 10)
        self.assertAlmostEqual(
            result["enterprise_value"],
            result["pv_explicit_period"] + result["pv_terminal_value"],
        )
        self.assertAlmostEqual(
            result["value_per_share"], result["equity_value"] / 100
        )
        self.assertGreater(result["terminal_value_share_percent"], 0)
        self.assertLess(result["terminal_value_share_percent"], 100)

    def test_dcf_rejects_discount_not_above_terminal(self):
        with self.assertRaises(ValueError):
            calc.dcf_valuation(1000, 0.08, 0.025, terminal_growth=0.025, shares=100)
        with self.assertRaises(ValueError):
            calc.dcf_valuation(1000, 0.08, 0.02, terminal_growth=0.025, shares=100)

    def test_dcf_rejects_bad_years_and_shares(self):
        with self.assertRaises(ValueError):
            calc.dcf_valuation(1000, 0.08, 0.10, years=0, shares=100)
        with self.assertRaises(ValueError):
            calc.dcf_valuation(1000, 0.08, 0.10, years=31, shares=100)
        with self.assertRaises(ValueError):
            calc.dcf_valuation(1000, 0.08, 0.10, shares=0)


class TestReverseDcf(unittest.TestCase):
    def test_round_trip_recovers_growth(self):
        price = calc.dcf_per_share(
            1000, 0.12, 0.09, terminal_growth=0.025, years=10, shares=100
        )
        implied = calc.reverse_dcf_growth(
            price, 1000, 0.09, terminal_growth=0.025, years=10, shares=100
        )
        self.assertAlmostEqual(implied, 0.12, places=6)

    def test_round_trip_negative_growth(self):
        price = calc.dcf_per_share(
            1000, -0.05, 0.09, terminal_growth=0.02, years=10, shares=100
        )
        implied = calc.reverse_dcf_growth(
            price, 1000, 0.09, terminal_growth=0.02, years=10, shares=100
        )
        self.assertAlmostEqual(implied, -0.05, places=6)

    def test_reverse_rejects_non_positive_fcf(self):
        with self.assertRaises(ValueError):
            calc.reverse_dcf_growth(100, 0, 0.09, shares=100)
        with self.assertRaises(ValueError):
            calc.reverse_dcf_growth(100, -100, 0.09, shares=100)


class TestSensitivity(unittest.TestCase):
    def test_table_shape_and_monotonicity(self):
        table = calc.sensitivity_table(
            1000, [0.0, 0.05, 0.10], [0.08, 0.10, 0.12], shares=100
        )
        self.assertEqual(len(table["rows"]), 3)
        for row in table["rows"]:
            self.assertEqual(len(row["values"]), 3)
            # 同一行：折现率越高，价值越低。
            self.assertGreater(row["values"][0], row["values"][1])
            self.assertGreater(row["values"][1], row["values"][2])
        # 同一列：增长率越高，价值越高。
        self.assertGreater(
            table["rows"][2]["values"][0], table["rows"][0]["values"][0]
        )

    def test_invalid_discount_is_none_not_error(self):
        table = calc.sensitivity_table(
            1000, [0.05], [0.02, 0.10], terminal_growth=0.025, shares=100
        )
        self.assertIsNone(table["rows"][0]["values"][0])
        self.assertIsNotNone(table["rows"][0]["values"][1])


class TestScreening(unittest.TestCase):
    def _write_csv(self, rows, header=None):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8", newline=""
        )
        writer = csv.writer(handle)
        writer.writerow(
            header
            or ["ticker", "name", "price", "eps", "dividend", "fair_value",
                "bvps", "fcf_per_share", "growth", "roe", "debt_ratio"]
        )
        writer.writerows(rows)
        handle.close()
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return handle.name

    def test_score_stock_cheap_beats_expensive(self):
        cheap = calc.score_stock(
            {"ticker": "A", "price": 50, "eps": 5, "dividend": 2.5,
             "fair_value": 100, "fcf_per_share": 5,
             "roe_percent": 20, "debt_ratio_percent": 20}
        )
        expensive = calc.score_stock(
            {"ticker": "B", "price": 200, "eps": 5, "dividend": 0,
             "fair_value": 100, "fcf_per_share": 1,
             "roe_percent": 5, "debt_ratio_percent": 80}
        )
        self.assertGreater(cheap["score"], expensive["score"])
        self.assertEqual(cheap["margin_of_safety_rating"], "A")

    def test_score_stock_loss_making_has_no_pe(self):
        result = calc.score_stock({"ticker": "L", "price": 10, "eps": -1})
        self.assertIsNone(result["pe"])
        self.assertAlmostEqual(result["earnings_yield_percent"], -10.0)

    def test_screen_sorts_and_filters(self):
        path = self._write_csv(
            [
                ["CHEAP", "便宜公司", 50, 5, 2.5, 100, 30, 5, 10, 20, 20],
                ["PRICEY", "贵公司", 200, 5, 0, 100, 30, 1, 10, 5, 80],
                ["MID", "中间公司", 100, 5, 3, 130, 40, 6, 15, 15, 40],
            ]
        )
        outcome = calc.screen_watchlist(path)
        tickers = [r["ticker"] for r in outcome["results"]]
        self.assertEqual(tickers[0], "CHEAP")
        self.assertEqual(tickers[-1], "PRICEY")
        self.assertEqual(outcome["total"], 3)

        filtered = calc.screen_watchlist(path, min_mos_percent=15, max_pe=25)
        self.assertEqual(
            {r["ticker"] for r in filtered["results"]}, {"CHEAP", "MID"}
        )
        top1 = calc.screen_watchlist(path, top=1)
        self.assertEqual(len(top1["results"]), 1)

    def test_screen_skips_bad_rows_with_warning(self):
        path = self._write_csv(
            [
                ["GOOD", "好公司", 50, 5, 2, 80, 30, 4, 8, 15, 30],
                ["BAD", "坏数据", "不是数字", 5, 2, 80, 30, 4, 8, 15, 30],
                ["", "没代码", 50, 5, 2, 80, 30, 4, 8, 15, 30],
            ]
        )
        outcome = calc.screen_watchlist(path)
        self.assertEqual([r["ticker"] for r in outcome["results"]], ["GOOD"])
        self.assertEqual(len(outcome["warnings"]), 2)

    def test_screen_missing_required_column_raises(self):
        path = self._write_csv([["A", 5]], header=["ticker", "eps"])
        with self.assertRaises(ValueError):
            calc.screen_watchlist(path)

    def test_screen_missing_file_raises(self):
        with self.assertRaises(ValueError):
            calc.screen_watchlist(ROOT / "no_such_file.csv")

    def test_example_watchlist_loads(self):
        outcome = calc.screen_watchlist(ROOT / "examples" / "watchlist.csv")
        self.assertEqual(outcome["total"], 8)
        self.assertEqual(outcome["warnings"], [])
        scores = [r["score"] for r in outcome["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))


class TestCli(unittest.TestCase):
    def test_legacy_usage_still_works(self):
        proc = run_cli(
            "--price", "100", "--eps", "5",
            "--dividend", "3", "--fair-value", "130",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PE ratio: 20.00", proc.stdout)
        self.assertIn("Dividend yield: 3.00%", proc.stdout)
        self.assertIn("Margin of safety: 23.08%", proc.stdout)
        self.assertIn("Undervalued", proc.stdout)

    def test_basic_json_output(self):
        proc = run_cli(
            "basic", "--price", "100", "--eps", "5", "--dividend", "3",
            "--fair-value", "130", "--bvps", "40", "--growth", "15",
            "--fcf-per-share", "6", "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertAlmostEqual(payload["pe_ratio"], 20.0)
        self.assertAlmostEqual(payload["peg_ratio"], 20 / 15, places=3)
        self.assertAlmostEqual(payload["fcf_yield_percent"], 6.0)
        self.assertEqual(payload["margin_of_safety_rating"], "C")

    def test_dcf_cli_json(self):
        proc = run_cli(
            "dcf", "--fcf", "1000", "--growth", "10", "--discount", "9",
            "--shares", "100", "--price", "100", "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        expected = calc.dcf_per_share(1000, 0.10, 0.09, shares=100)
        self.assertAlmostEqual(payload["value_per_share"], expected, places=3)
        self.assertIn("margin_of_safety_percent", payload)

    def test_reverse_dcf_cli(self):
        proc = run_cli(
            "reverse-dcf", "--price", "100", "--fcf", "1000",
            "--discount", "9", "--shares", "100",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("隐含的 FCF 年增长率", proc.stdout)

    def test_sensitivity_cli(self):
        proc = run_cli("sensitivity", "--fcf", "1000", "--shares", "100")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("增长率", proc.stdout)

    def test_quality_cli(self):
        proc = run_cli(
            "quality", "--net-income", "200", "--equity", "1000",
            "--assets", "2000", "--liabilities", "800",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("ROE", proc.stdout)
        self.assertIn("质量综合分", proc.stdout)

    def test_screen_cli(self):
        proc = run_cli("screen", "examples/watchlist.csv", "--top", "3")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("筛选后 3 只", proc.stdout)

    def test_invalid_input_friendly_error(self):
        proc = run_cli("--price", "-5", "--eps", "5")
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.strip())

        proc = run_cli(
            "dcf", "--fcf", "1000", "--discount", "2",
            "--terminal-growth", "2.5", "--shares", "100",
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("折现率", proc.stderr)

    def test_help_lists_subcommands(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        for name in ("basic", "dcf", "graham", "quality",
                     "reverse-dcf", "sensitivity", "screen"):
            self.assertIn(name, proc.stdout)


if __name__ == "__main__":
    unittest.main()
