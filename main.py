#!/usr/bin/env python3
"""价值投资计算器（Value Investing Calculator）。

零依赖、纯 Python 标准库。既保留最初的用法：

    python3 main.py --price 100 --eps 5 --dividend 3 --fair-value 130

也提供子命令做更完整的估值与筛选：

    python3 main.py basic       --price 100 --eps 5 --dividend 3 --fair-value 130
    python3 main.py dcf         --fcf 1000 --growth 10 --discount 9 --shares 100
    python3 main.py graham      --eps 5 --bvps 40 --price 100
    python3 main.py quality     --net-income 200 --equity 1000 --assets 2000
    python3 main.py reverse-dcf --price 100 --fcf 1000 --discount 9 --shares 100
    python3 main.py sensitivity --fcf 1000 --shares 100
    python3 main.py screen      examples/watchlist.csv

约定（重要，避免单位搞错）：
- 命令行里所有“率”都用百分数数字：``--growth 10`` 表示 10%，不是 0.10。
- 函数内部的增长率/折现率用小数：0.10 表示 10%。
- 收益率类函数（股息率、盈利收益率等）返回百分数数字：3.0 表示 3%。
- DCF 的 ``--fcf`` 与 ``--shares`` 单位必须一致：FCF 用“百万元”时，
  股数也要用“百万股”，算出的每股价值才是元/股。

仅供学习与个人研究，不构成投资建议。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

__all__ = [
    "pe_ratio",
    "dividend_yield",
    "margin_of_safety",
    "margin_of_safety_rating",
    "earnings_yield",
    "peg_ratio",
    "graham_number",
    "graham_growth_value",
    "fcf_yield",
    "roe",
    "roa",
    "net_margin",
    "debt_ratio",
    "debt_to_equity",
    "current_ratio",
    "quality_metrics",
    "quality_score",
    "dcf_valuation",
    "dcf_per_share",
    "reverse_dcf_growth",
    "sensitivity_table",
    "score_stock",
    "screen_watchlist",
    "main",
]


# ---------------------------------------------------------------------------
# 基础估值指标
# ---------------------------------------------------------------------------

def _require_positive(name: str, value: float) -> float:
    """校验必须为正数的输入，返回原值；否则抛带中文说明的 ValueError。"""
    if value is None or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} 必须为正数，收到：{value!r}")
    return value


def _require_finite(name: str, value: float) -> float:
    if value is None or not math.isfinite(value):
        raise ValueError(f"{name} 必须是有限数字，收到：{value!r}")
    return value


def pe_ratio(price: float, eps: float) -> float:
    """市盈率 PE = 股价 / 每股收益。EPS<=0 时 PE 无意义，直接报错。"""
    _require_positive("股价 price", price)
    if eps is None or not math.isfinite(eps) or eps <= 0:
        raise ValueError(f"EPS 必须为正数才能计算 PE（亏损公司 PE 无意义），收到：{eps!r}")
    return price / eps


def dividend_yield(price: float, dividend: float) -> float:
    """股息率（%）= 每股股息 / 股价 * 100。股息为 0 是合法的，返回 0。"""
    _require_positive("股价 price", price)
    _require_finite("每股股息 dividend", dividend)
    if dividend < 0:
        raise ValueError(f"每股股息不能为负数，收到：{dividend!r}")
    return dividend / price * 100


def margin_of_safety(price: float, fair_value: float) -> float:
    """安全边际（%）= (合理价值 - 股价) / 合理价值 * 100。

    正数表示股价低于你估的合理价值；负数表示高于合理价值。
    注意分母是合理价值而不是股价，这是格雷厄姆的经典定义。
    """
    _require_positive("股价 price", price)
    _require_positive("合理价值 fair_value", fair_value)
    return (fair_value - price) / fair_value * 100


def margin_of_safety_rating(mos_percent: float) -> tuple[str, str]:
    """把安全边际（%）翻译成评级，返回 (等级, 中文说明)。

    分档只是经验参考：安全边际越大，对估值误差的容忍度越高，
    但不代表股票一定会涨——合理价值本身估错时，边际再大也没用。
    """
    _require_finite("安全边际", mos_percent)
    if mos_percent >= 50:
        return ("A", "安全边际非常厚（≥50%），但先复查合理价值是否估得过高")
    if mos_percent >= 30:
        return ("B", "安全边际充足（30%–50%），价值投资者常盯的区间")
    if mos_percent >= 15:
        return ("C", "安全边际一般（15%–30%），对估值准确度要求较高")
    if mos_percent > 0:
        return ("D", "安全边际很薄（0%–15%），估值稍有误差就可能买贵")
    if mos_percent == 0:
        return ("E", "股价正好等于合理价值，没有安全边际")
    return ("F", "股价高于合理价值（负安全边际），按你的估值是买贵了")


def earnings_yield(price: float, eps: float) -> float:
    """盈利收益率（%）= EPS / 股价 * 100，是 PE 的倒数。

    好处是可以直接和债券收益率、无风险利率比大小。EPS 为负时返回负数。
    """
    _require_positive("股价 price", price)
    _require_finite("EPS", eps)
    return eps / price * 100


def peg_ratio(price: float, eps: float, growth_rate: float) -> float:
    """PEG = PE / 盈利增长率（百分数数字）。

    growth_rate 用小数传入：0.20 表示年增 20%，PEG = PE / 20。
    经验上 PEG<1 常被视为相对便宜，但增长率是预测值，误差很大。
    """
    _require_finite("增长率 growth_rate", growth_rate)
    if growth_rate <= 0:
        raise ValueError(f"增长率必须为正数才能计算 PEG，收到：{growth_rate!r}")
    return pe_ratio(price, eps) / (growth_rate * 100)


def graham_number(eps: float, book_value_per_share: float) -> float:
    """格雷厄姆数 = sqrt(22.5 * EPS * 每股净资产)。

    22.5 = 15 倍 PE 上限 * 1.5 倍 PB 上限，是格雷厄姆给防御型投资者的
    价格上限参考。EPS 或每股净资产为负时公式无意义。
    """
    if eps is None or not math.isfinite(eps) or eps <= 0:
        raise ValueError(f"EPS 必须为正数才能计算格雷厄姆数，收到：{eps!r}")
    _require_positive("每股净资产 bvps", book_value_per_share)
    return math.sqrt(22.5 * eps * book_value_per_share)


def graham_growth_value(eps: float, growth_rate: float) -> float:
    """格雷厄姆成长股公式：价值 = EPS * (8.5 + 2 * 增长率百分数)。

    growth_rate 用小数：0.10 表示 10%，乘数 = 8.5 + 20 = 28.5。
    这是 1962 年的经验公式，对高增长极其敏感，只作粗略对照。
    """
    if eps is None or not math.isfinite(eps) or eps <= 0:
        raise ValueError(f"EPS 必须为正数，收到：{eps!r}")
    _require_finite("增长率 growth_rate", growth_rate)
    if growth_rate < 0:
        raise ValueError(f"增长率不能为负数，收到：{growth_rate!r}")
    return eps * (8.5 + 2 * growth_rate * 100)


def fcf_yield(price: float, fcf_per_share: float) -> float:
    """自由现金流收益率（%）= 每股自由现金流 / 股价 * 100。

    FCF 为负时返回负数（公司在烧钱），不报错，方便筛选时识别。
    """
    _require_positive("股价 price", price)
    _require_finite("每股自由现金流 fcf_per_share", fcf_per_share)
    return fcf_per_share / price * 100


# ---------------------------------------------------------------------------
# 质量指标（盈利能力与财务健康）
# ---------------------------------------------------------------------------

def roe(net_income: float, equity: float) -> float:
    """净资产收益率 ROE（%）= 净利润 / 股东权益 * 100。"""
    _require_finite("净利润 net_income", net_income)
    _require_positive("股东权益 equity", equity)
    return net_income / equity * 100


def roa(net_income: float, assets: float) -> float:
    """总资产收益率 ROA（%）= 净利润 / 总资产 * 100。"""
    _require_finite("净利润 net_income", net_income)
    _require_positive("总资产 assets", assets)
    return net_income / assets * 100


def net_margin(net_income: float, revenue: float) -> float:
    """净利率（%）= 净利润 / 营业收入 * 100。"""
    _require_finite("净利润 net_income", net_income)
    _require_positive("营业收入 revenue", revenue)
    return net_income / revenue * 100


def debt_ratio(total_liabilities: float, assets: float) -> float:
    """资产负债率（%）= 总负债 / 总资产 * 100。越低通常越稳健。"""
    _require_finite("总负债 total_liabilities", total_liabilities)
    if total_liabilities < 0:
        raise ValueError(f"总负债不能为负数，收到：{total_liabilities!r}")
    _require_positive("总资产 assets", assets)
    return total_liabilities / assets * 100


def debt_to_equity(total_liabilities: float, equity: float) -> float:
    """负债权益比 = 总负债 / 股东权益（倍数，不是百分数）。"""
    _require_finite("总负债 total_liabilities", total_liabilities)
    if total_liabilities < 0:
        raise ValueError(f"总负债不能为负数，收到：{total_liabilities!r}")
    _require_positive("股东权益 equity", equity)
    return total_liabilities / equity


def current_ratio(current_assets: float, current_liabilities: float) -> float:
    """流动比率 = 流动资产 / 流动负债（倍数）。<1 表示短期偿债吃紧。"""
    _require_finite("流动资产 current_assets", current_assets)
    if current_assets < 0:
        raise ValueError(f"流动资产不能为负数，收到：{current_assets!r}")
    _require_positive("流动负债 current_liabilities", current_liabilities)
    return current_assets / current_liabilities


def quality_metrics(
    net_income: Optional[float] = None,
    equity: Optional[float] = None,
    assets: Optional[float] = None,
    revenue: Optional[float] = None,
    total_liabilities: Optional[float] = None,
    current_assets: Optional[float] = None,
    current_liabilities: Optional[float] = None,
) -> dict[str, float]:
    """根据给到的财报数字计算能算的质量指标，缺哪项就少哪项。

    返回 dict，键为 roe/roa/net_margin/debt_ratio（百分数）与
    debt_to_equity/current_ratio（倍数）。一个都算不出来时报错，
    避免用户以为算了其实什么都没算。
    """
    metrics: dict[str, float] = {}
    if net_income is not None and equity is not None:
        metrics["roe"] = roe(net_income, equity)
    if net_income is not None and assets is not None:
        metrics["roa"] = roa(net_income, assets)
    if net_income is not None and revenue is not None:
        metrics["net_margin"] = net_margin(net_income, revenue)
    if total_liabilities is not None and assets is not None:
        metrics["debt_ratio"] = debt_ratio(total_liabilities, assets)
    if total_liabilities is not None and equity is not None:
        metrics["debt_to_equity"] = debt_to_equity(total_liabilities, equity)
    if current_assets is not None and current_liabilities is not None:
        metrics["current_ratio"] = current_ratio(current_assets, current_liabilities)
    if not metrics:
        raise ValueError(
            "没有足够数据计算任何质量指标：至少给一对数字，"
            "例如 --net-income 与 --equity（算 ROE），或 --liabilities 与 --assets（算负债率）"
        )
    return metrics


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def quality_score(metrics: dict[str, float]) -> dict[str, Any]:
    """把质量指标折算成 0–100 分，缺失项不计入分母（不惩罚缺数据）。

    权重：ROE 30、ROA 20、净利率 15、负债率 20、流动比率 15。
    满分线是经验值（ROE 20%、ROA 10%、净利率 20%、负债率 0%、
    流动比率 2.0），不同行业差异很大，只适合横向粗筛。
    """
    parts: dict[str, tuple[float, float]] = {}  # 名称 -> (得分, 满分)
    if "roe" in metrics:
        parts["roe"] = (_clamp01(metrics["roe"] / 20) * 30, 30)
    if "roa" in metrics:
        parts["roa"] = (_clamp01(metrics["roa"] / 10) * 20, 20)
    if "net_margin" in metrics:
        parts["net_margin"] = (_clamp01(metrics["net_margin"] / 20) * 15, 15)
    if "debt_ratio" in metrics:
        parts["debt_ratio"] = (_clamp01((70 - metrics["debt_ratio"]) / 70) * 20, 20)
    if "current_ratio" in metrics:
        parts["current_ratio"] = (_clamp01(metrics["current_ratio"] / 2) * 15, 15)
    if not parts:
        raise ValueError("没有可打分的质量指标")
    earned = sum(score for score, _ in parts.values())
    possible = sum(full for _, full in parts.values())
    return {
        "score": round(earned / possible * 100, 2),
        "breakdown": {name: round(score, 2) for name, (score, _) in parts.items()},
        "max_breakdown": {name: full for name, (_, full) in parts.items()},
    }


# ---------------------------------------------------------------------------
# DCF 估值、反向 DCF、敏感性表格
# ---------------------------------------------------------------------------

def _validate_dcf_inputs(
    fcf: float,
    growth_rate: float,
    discount_rate: float,
    terminal_growth: float,
    years: int,
    shares: float,
) -> None:
    _require_finite("自由现金流 fcf", fcf)
    _require_finite("增长率 growth", growth_rate)
    _require_finite("折现率 discount", discount_rate)
    _require_finite("永续增长率 terminal_growth", terminal_growth)
    if growth_rate <= -1:
        raise ValueError(f"增长率必须大于 -100%，收到：{growth_rate * 100:g}%")
    if discount_rate <= 0:
        raise ValueError(f"折现率必须为正数，收到：{discount_rate * 100:g}%")
    if terminal_growth <= -1:
        raise ValueError(f"永续增长率必须大于 -100%，收到：{terminal_growth * 100:g}%")
    if discount_rate <= terminal_growth:
        raise ValueError(
            f"折现率（{discount_rate * 100:g}%）必须大于永续增长率"
            f"（{terminal_growth * 100:g}%），否则终值公式分母为零或为负，估值无意义"
        )
    if not isinstance(years, int) or isinstance(years, bool) or not 1 <= years <= 30:
        raise ValueError(f"预测年数 years 必须是 1–30 的整数，收到：{years!r}")
    _require_positive("股数 shares", shares)


def dcf_valuation(
    fcf: float,
    growth_rate: float,
    discount_rate: float,
    terminal_growth: float = 0.025,
    years: int = 10,
    shares: float = 1.0,
    net_debt: float = 0.0,
) -> dict[str, Any]:
    """两阶段 DCF：前 years 年 FCF 按 growth_rate 增长，之后永续增长。

    参数（率都用小数，0.10 = 10%）：
    - fcf：最近一年自由现金流总额（不是每股）。
    - net_debt：净债务 = 总债务 - 现金；为负表示净现金。
      股权价值 = 企业价值 - 净债务。
    - fcf 与 shares、net_debt 单位必须一致。

    返回 dict：逐年预测、显性期现值、终值及其现值、企业价值、
    股权价值、每股价值、终值占企业价值比例（>80% 说明估值几乎
    全靠远期假设，要格外小心）。
    """
    _validate_dcf_inputs(fcf, growth_rate, discount_rate, terminal_growth, years, shares)
    _require_finite("净债务 net_debt", net_debt)

    projections: list[dict[str, float]] = []
    pv_explicit = 0.0
    projected_fcf = fcf
    for year in range(1, years + 1):
        projected_fcf = fcf * (1 + growth_rate) ** year
        discount_factor = (1 + discount_rate) ** year
        present_value = projected_fcf / discount_factor
        pv_explicit += present_value
        projections.append(
            {
                "year": year,
                "fcf": projected_fcf,
                "discount_factor": discount_factor,
                "present_value": present_value,
            }
        )

    # 戈登增长模型终值：最后一年 FCF 再增长一年后永续。
    terminal_value = projected_fcf * (1 + terminal_growth) / (discount_rate - terminal_growth)
    pv_terminal = terminal_value / (1 + discount_rate) ** years
    enterprise_value = pv_explicit + pv_terminal
    equity_value = enterprise_value - net_debt
    per_share = equity_value / shares
    terminal_share = pv_terminal / enterprise_value * 100 if enterprise_value else float("nan")

    return {
        "projections": projections,
        "pv_explicit_period": pv_explicit,
        "terminal_value": terminal_value,
        "pv_terminal_value": pv_terminal,
        "enterprise_value": enterprise_value,
        "net_debt": net_debt,
        "equity_value": equity_value,
        "shares": shares,
        "value_per_share": per_share,
        "terminal_value_share_percent": terminal_share,
        "assumptions": {
            "fcf": fcf,
            "growth_rate": growth_rate,
            "discount_rate": discount_rate,
            "terminal_growth": terminal_growth,
            "years": years,
        },
    }


def dcf_per_share(
    fcf: float,
    growth_rate: float,
    discount_rate: float,
    terminal_growth: float = 0.025,
    years: int = 10,
    shares: float = 1.0,
    net_debt: float = 0.0,
) -> float:
    """只取 DCF 每股价值的便捷函数。"""
    result = dcf_valuation(
        fcf, growth_rate, discount_rate, terminal_growth, years, shares, net_debt
    )
    return float(result["value_per_share"])


def reverse_dcf_growth(
    price: float,
    fcf: float,
    discount_rate: float,
    terminal_growth: float = 0.025,
    years: int = 10,
    shares: float = 1.0,
    net_debt: float = 0.0,
) -> float:
    """反向 DCF：当前股价隐含了多高的 FCF 年增长率？（返回小数）

    思路：企业价值随增长率单调递增，用二分法解
    DCF企业价值(g) = 股价*股数 + 净债务。
    用法：把隐含增长率和你对公司真实增速的判断比——市场预期
    已经很高时，再好的公司也可能买贵。
    """
    _require_positive("股价 price", price)
    if fcf is None or not math.isfinite(fcf) or fcf <= 0:
        raise ValueError(f"反向 DCF 要求当前 FCF 为正数，收到：{fcf!r}")
    _validate_dcf_inputs(fcf, 0.0, discount_rate, terminal_growth, years, shares)
    _require_finite("净债务 net_debt", net_debt)

    target_enterprise_value = price * shares + net_debt

    def enterprise_value_at(growth: float) -> float:
        result = dcf_valuation(
            fcf, growth, discount_rate, terminal_growth, years, shares, net_debt
        )
        return float(result["enterprise_value"])

    low, high = -0.90, 1.0
    if enterprise_value_at(low) > target_enterprise_value:
        raise ValueError(
            "即使 FCF 每年萎缩 90%，DCF 价值仍高于当前市值——"
            "请检查 FCF、股数、净债务的单位是否一致"
        )
    # 隐含增长超过 100% 时扩大上界，最多到 1000%/年。
    while enterprise_value_at(high) < target_enterprise_value and high < 10.0:
        high *= 2
    if enterprise_value_at(high) < target_enterprise_value:
        raise ValueError(
            "当前股价隐含的增长率超过 1000%/年，超出可解范围——"
            "请检查 FCF、股数、净债务的单位是否一致"
        )
    for _ in range(200):
        mid = (low + high) / 2
        if enterprise_value_at(mid) < target_enterprise_value:
            low = mid
        else:
            high = mid
        if high - low < 1e-10:
            break
    return (low + high) / 2


def sensitivity_table(
    fcf: float,
    growth_rates: Sequence[float],
    discount_rates: Sequence[float],
    terminal_growth: float = 0.025,
    years: int = 10,
    shares: float = 1.0,
    net_debt: float = 0.0,
) -> dict[str, Any]:
    """敏感性表格：增长率（行）× 折现率（列）→ DCF 每股价值。

    折现率 <= 永续增长率的格子无法计算，填 None（显示为 n/a），
    而不是让整张表报错。率都用小数传入。
    """
    if not growth_rates:
        raise ValueError("至少给一个增长率")
    if not discount_rates:
        raise ValueError("至少给一个折现率")
    rows: list[dict[str, Any]] = []
    for growth in growth_rates:
        values: list[Optional[float]] = []
        for discount in discount_rates:
            if discount <= terminal_growth or discount <= 0:
                values.append(None)
            else:
                values.append(
                    dcf_per_share(
                        fcf, growth, discount, terminal_growth, years, shares, net_debt
                    )
                )
        rows.append({"growth_rate": growth, "values": values})
    return {
        "growth_rates": list(growth_rates),
        "discount_rates": list(discount_rates),
        "terminal_growth": terminal_growth,
        "years": years,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# CSV 批量筛选（watchlist）
# ---------------------------------------------------------------------------

# CSV 列名别名 -> 标准列名。表头不分大小写、空格和下划线等价。
_CSV_ALIASES = {
    "ticker": "ticker",
    "symbol": "ticker",
    "code": "ticker",
    "name": "name",
    "company": "name",
    "price": "price",
    "eps": "eps",
    "dividend": "dividend",
    "dividend_per_share": "dividend",
    "dps": "dividend",
    "fair_value": "fair_value",
    "fairvalue": "fair_value",
    "bvps": "bvps",
    "book_value_per_share": "bvps",
    "fcf_per_share": "fcf_per_share",
    "fcfps": "fcf_per_share",
    "growth": "growth_percent",
    "growth_percent": "growth_percent",
    "growth_rate": "growth_percent",
    "roe": "roe_percent",
    "roe_percent": "roe_percent",
    "debt_ratio": "debt_ratio_percent",
    "debt_ratio_percent": "debt_ratio_percent",
}

_NUMERIC_COLUMNS = {
    "price",
    "eps",
    "dividend",
    "fair_value",
    "bvps",
    "fcf_per_share",
    "growth_percent",
    "roe_percent",
    "debt_ratio_percent",
}


def _normalize_header(header: str) -> str:
    key = header.strip().lower().replace(" ", "_").replace("-", "_")
    return _CSV_ALIASES.get(key, key)


def _parse_optional_float(raw: Optional[str], column: str, line_no: int) -> Optional[float]:
    if raw is None or str(raw).strip() == "":
        return None
    text = str(raw).strip().rstrip("%").replace(",", "")
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"第 {line_no} 行：列 {column} 不是数字：{raw!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"第 {line_no} 行：列 {column} 不是有限数字：{raw!r}")
    return value


def score_stock(stock: dict[str, Any]) -> dict[str, Any]:
    """给一只股票打综合分（0–100），并算出能算的全部指标。

    输入 stock 至少含 price，其余可选：eps、dividend、fair_value、
    bvps、fcf_per_share、growth_percent、roe_percent、debt_ratio_percent
    （带 _percent 的列用百分数数字，如 roe_percent=18 表示 18%）。

    权重（缺失项不计入分母，最后按满分归一化到 100）：
    安全边际 35、PE 20、FCF 收益率 15、股息率 10、ROE 10、负债率 10。
    这是粗筛排序工具，不是买入信号：分数高只代表“值得先看”。
    """
    price = stock.get("price")
    _require_positive("股价 price", price)
    metrics: dict[str, Optional[float]] = {
        "pe": None,
        "dividend_yield_percent": None,
        "earnings_yield_percent": None,
        "margin_of_safety_percent": None,
        "graham_number": None,
        "peg": None,
        "fcf_yield_percent": None,
    }
    parts: dict[str, tuple[float, float]] = {}

    eps = stock.get("eps")
    if eps is not None:
        metrics["earnings_yield_percent"] = earnings_yield(price, eps)
        if eps > 0:
            metrics["pe"] = pe_ratio(price, eps)
            # PE<=5 满分，PE>=25 零分，中间线性。
            parts["pe"] = (_clamp01((25 - metrics["pe"]) / 20) * 20, 20)
            growth_percent = stock.get("growth_percent")
            if growth_percent is not None and growth_percent > 0:
                metrics["peg"] = peg_ratio(price, eps, growth_percent / 100)
            bvps = stock.get("bvps")
            if bvps is not None and bvps > 0:
                metrics["graham_number"] = graham_number(eps, bvps)

    dividend = stock.get("dividend")
    if dividend is not None:
        metrics["dividend_yield_percent"] = dividend_yield(price, dividend)
        parts["dividend_yield"] = (
            _clamp01(metrics["dividend_yield_percent"] / 5) * 10,
            10,
        )

    fair_value = stock.get("fair_value")
    if fair_value is not None:
        metrics["margin_of_safety_percent"] = margin_of_safety(price, fair_value)
        parts["margin_of_safety"] = (
            _clamp01(metrics["margin_of_safety_percent"] / 50) * 35,
            35,
        )

    fcf_per_share = stock.get("fcf_per_share")
    if fcf_per_share is not None:
        metrics["fcf_yield_percent"] = fcf_yield(price, fcf_per_share)
        parts["fcf_yield"] = (_clamp01(metrics["fcf_yield_percent"] / 8) * 15, 15)

    roe_percent = stock.get("roe_percent")
    if roe_percent is not None:
        parts["roe"] = (_clamp01(roe_percent / 20) * 10, 10)

    debt_ratio_percent = stock.get("debt_ratio_percent")
    if debt_ratio_percent is not None:
        parts["debt_ratio"] = (_clamp01((70 - debt_ratio_percent) / 70) * 10, 10)

    if parts:
        earned = sum(score for score, _ in parts.values())
        possible = sum(full for _, full in parts.values())
        score = round(earned / possible * 100, 2)
    else:
        score = 0.0

    mos = metrics["margin_of_safety_percent"]
    rating = margin_of_safety_rating(mos)[0] if mos is not None else None
    return {
        "ticker": stock.get("ticker", ""),
        "name": stock.get("name", ""),
        "price": price,
        **{key: (round(value, 4) if value is not None else None)
           for key, value in metrics.items()},
        "roe_percent": roe_percent,
        "debt_ratio_percent": debt_ratio_percent,
        "margin_of_safety_rating": rating,
        "score": score,
        "score_breakdown": {name: round(s, 2) for name, (s, _) in parts.items()},
    }


def read_watchlist(path: str | Path) -> tuple[list[dict[str, Any]], list[str]]:
    """读取 watchlist CSV，返回 (股票列表, 警告列表)。

    必需列：ticker（或 symbol）、price。其余列可选，见 score_stock。
    单行数据坏掉（价格缺失/非数字等）时跳过该行并记警告，
    不让一行坏数据毁掉整批筛选；文件不存在或缺必需列则直接报错。
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        raise ValueError(f"找不到 CSV 文件：{csv_path}")
    stocks: list[dict[str, Any]] = []
    warnings: list[str] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV 文件是空的或没有表头：{csv_path}")
        header_map = {raw: _normalize_header(raw) for raw in reader.fieldnames if raw}
        normalized = set(header_map.values())
        missing = {"ticker", "price"} - normalized
        if missing:
            raise ValueError(
                f"CSV 缺少必需列：{', '.join(sorted(missing))}"
                "（必需列为 ticker 与 price，其余列可选）"
            )
        for line_no, raw_row in enumerate(reader, start=2):
            row: dict[str, Any] = {}
            try:
                for raw_key, raw_value in raw_row.items():
                    if raw_key is None:
                        continue
                    key = header_map.get(raw_key, _normalize_header(raw_key))
                    if key in _NUMERIC_COLUMNS:
                        row[key] = _parse_optional_float(raw_value, key, line_no)
                    elif key in ("ticker", "name"):
                        row[key] = (raw_value or "").strip()
                if not row.get("ticker"):
                    raise ValueError(f"第 {line_no} 行：ticker 为空")
                if row.get("price") is None:
                    raise ValueError(f"第 {line_no} 行：price 为空")
                _require_positive(f"第 {line_no} 行股价 price", row["price"])
            except ValueError as exc:
                warnings.append(str(exc))
                continue
            stocks.append(row)
    if not stocks:
        detail = "；".join(warnings) if warnings else "文件里没有数据行"
        raise ValueError(f"CSV 里没有可用的股票数据：{detail}")
    return stocks, warnings


_SORT_KEYS = {
    "score": lambda r: -(r["score"] or 0),
    "mos": lambda r: -(r["margin_of_safety_percent"] if r["margin_of_safety_percent"] is not None else -1e18),
    "pe": lambda r: (r["pe"] if r["pe"] is not None else 1e18),
    "dividend-yield": lambda r: -(r["dividend_yield_percent"] or 0),
    "fcf-yield": lambda r: -(r["fcf_yield_percent"] if r["fcf_yield_percent"] is not None else -1e18),
}


def screen_watchlist(
    path: str | Path,
    sort_by: str = "score",
    top: Optional[int] = None,
    min_mos_percent: Optional[float] = None,
    max_pe: Optional[float] = None,
    min_score: Optional[float] = None,
) -> dict[str, Any]:
    """批量筛选 watchlist：逐只打分、按条件过滤、排序、取前 N。

    返回 {"results": [...], "warnings": [...], "total": 原始只数}。
    过滤条件对缺失指标的股票一律排除（例如设了 --max-pe，
    没有 EPS 的股票不会混进来）。
    """
    if sort_by not in _SORT_KEYS:
        raise ValueError(f"未知排序方式：{sort_by!r}，可选：{', '.join(sorted(_SORT_KEYS))}")
    if top is not None and top <= 0:
        raise ValueError(f"--top 必须是正整数，收到：{top!r}")
    stocks, warnings = read_watchlist(path)
    results = [score_stock(stock) for stock in stocks]
    total = len(results)
    if min_mos_percent is not None:
        results = [
            r for r in results
            if r["margin_of_safety_percent"] is not None
            and r["margin_of_safety_percent"] >= min_mos_percent
        ]
    if max_pe is not None:
        results = [r for r in results if r["pe"] is not None and r["pe"] <= max_pe]
    if min_score is not None:
        results = [r for r in results if r["score"] >= min_score]
    results.sort(key=_SORT_KEYS[sort_by])
    if top is not None:
        results = results[:top]
    return {"results": results, "warnings": warnings, "total": total}


# ---------------------------------------------------------------------------
# 命令行界面
# ---------------------------------------------------------------------------

def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"不是数字：{text!r}") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"必须为正数，收到：{text!r}")
    return value


def _non_negative_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"不是数字：{text!r}") from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"不能为负数，收到：{text!r}")
    return value


def _finite_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"不是数字：{text!r}") from None
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"必须是有限数字，收到：{text!r}")
    return value


def _years(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"年数必须是整数，收到：{text!r}") from None
    if not 1 <= value <= 30:
        raise argparse.ArgumentTypeError(f"年数必须在 1–30 之间，收到：{value}")
    return value


def _percent_list(text: str) -> list[float]:
    """解析 "5,8,10" 这样的百分数列表，返回小数列表 [0.05, 0.08, 0.10]。"""
    values: list[float] = []
    for piece in text.split(","):
        piece = piece.strip().rstrip("%")
        if not piece:
            continue
        try:
            values.append(float(piece) / 100)
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"百分数列表里有非数字：{piece!r}（示例：--growths 5,8,10）"
            ) from None
    if not values:
        raise argparse.ArgumentTypeError("百分数列表不能为空（示例：--growths 5,8,10）")
    return values


def _add_json_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json", action="store_true", help="以 JSON 输出结果（方便脚本处理）"
    )


def _emit(payload: dict[str, Any], as_json: bool, text_lines: Sequence[str]) -> int:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in text_lines:
            print(line)
    return 0


def _fmt(value: Optional[float], suffix: str = "", digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}{suffix}"


# --- basic（兼容旧用法） ---------------------------------------------------

def _basic_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py basic",
        description="基础指标：PE、股息率、安全边际，可选 PEG/格雷厄姆数/FCF 收益率。",
    )
    parser.add_argument("--price", type=_positive_float, required=True, help="当前股价")
    parser.add_argument("--eps", type=_finite_float, help="每股收益 EPS")
    parser.add_argument("--dividend", type=_non_negative_float, help="每股年股息")
    parser.add_argument("--fair-value", type=_positive_float, help="你估的合理价值")
    parser.add_argument("--bvps", type=_positive_float, help="每股净资产（算格雷厄姆数）")
    parser.add_argument(
        "--growth", type=_finite_float,
        help="盈利增长率百分数，如 15 表示 15%%（算 PEG 与格雷厄姆成长公式）",
    )
    parser.add_argument(
        "--fcf-per-share", type=_finite_float, help="每股自由现金流（算 FCF 收益率）"
    )
    _add_json_flag(parser)
    return parser


def _cmd_basic(argv: Sequence[str]) -> int:
    args = _basic_parser().parse_args(argv)
    result: dict[str, Any] = {"price": args.price}
    lines: list[str] = []

    if args.eps is not None:
        result["eps"] = args.eps
        result["earnings_yield_percent"] = round(earnings_yield(args.price, args.eps), 4)
        if args.eps > 0:
            result["pe_ratio"] = round(pe_ratio(args.price, args.eps), 4)
            lines.append(f"PE ratio: {result['pe_ratio']:.2f}")
            lines.append(f"Earnings yield: {result['earnings_yield_percent']:.2f}%")
        else:
            lines.append("PE ratio: n/a（EPS<=0，亏损公司 PE 无意义）")
            lines.append(f"Earnings yield: {result['earnings_yield_percent']:.2f}%")
    if args.dividend is not None:
        result["dividend"] = args.dividend
        result["dividend_yield_percent"] = round(
            dividend_yield(args.price, args.dividend), 4
        )
        lines.append(f"Dividend yield: {result['dividend_yield_percent']:.2f}%")
    if args.fair_value is not None:
        mos = margin_of_safety(args.price, args.fair_value)
        grade, note = margin_of_safety_rating(mos)
        result["fair_value"] = args.fair_value
        result["margin_of_safety_percent"] = round(mos, 4)
        result["margin_of_safety_rating"] = grade
        lines.append(f"Margin of safety: {mos:.2f}%")
        lines.append("Undervalued" if mos > 0 else "Overvalued" if mos < 0 else "Fairly valued")
        lines.append(f"安全边际评级：{grade} — {note}")
    if args.bvps is not None:
        if args.eps is None:
            raise ValueError("算格雷厄姆数需要同时给 --eps 和 --bvps")
        number = graham_number(args.eps, args.bvps)
        result["bvps"] = args.bvps
        result["graham_number"] = round(number, 4)
        verdict = "股价低于格雷厄姆数" if args.price < number else "股价高于格雷厄姆数"
        lines.append(f"Graham number: {number:.2f}（{verdict}）")
    if args.growth is not None:
        if args.eps is None:
            raise ValueError("算 PEG 需要同时给 --eps 和 --growth")
        peg = peg_ratio(args.price, args.eps, args.growth / 100)
        growth_value = graham_growth_value(args.eps, args.growth / 100)
        result["growth_percent"] = args.growth
        result["peg_ratio"] = round(peg, 4)
        result["graham_growth_value"] = round(growth_value, 4)
        lines.append(f"PEG ratio: {peg:.2f}")
        lines.append(f"Graham growth value: {growth_value:.2f}")
    if args.fcf_per_share is not None:
        result["fcf_per_share"] = args.fcf_per_share
        result["fcf_yield_percent"] = round(fcf_yield(args.price, args.fcf_per_share), 4)
        lines.append(f"FCF yield: {result['fcf_yield_percent']:.2f}%")

    if len(lines) == 0:
        raise ValueError(
            "只给了 --price，算不出任何指标：至少再给 --eps、--dividend 或 --fair-value 之一"
        )
    return _emit(result, args.json, lines)


# --- dcf / reverse-dcf / sensitivity 共用参数 ------------------------------

def _add_dcf_common(parser: argparse.ArgumentParser, *, need_growth: bool) -> None:
    parser.add_argument(
        "--fcf", type=_finite_float, required=True,
        help="最近一年自由现金流总额（与 --shares 单位一致）",
    )
    if need_growth:
        parser.add_argument(
            "--growth", type=_finite_float, default=8.0,
            help="预测期 FCF 年增长率百分数，默认 8（表示 8%%）",
        )
    parser.add_argument(
        "--discount", type=_finite_float, default=10.0,
        help="折现率百分数，默认 10（表示 10%%）",
    )
    parser.add_argument(
        "--terminal-growth", type=_finite_float, default=2.5,
        help="永续增长率百分数，默认 2.5，必须小于折现率",
    )
    parser.add_argument(
        "--years", type=_years, default=10, help="显性预测年数，默认 10（1–30）"
    )
    parser.add_argument(
        "--shares", type=_positive_float, required=True,
        help="总股数（与 --fcf 单位一致，如 FCF 用百万元则股数用百万股）",
    )
    parser.add_argument(
        "--net-debt", type=_finite_float, default=0.0,
        help="净债务=总债务-现金，默认 0；净现金填负数",
    )


def _cmd_dcf(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py dcf", description="两阶段 DCF 估值：预测 FCF + 永续终值。"
    )
    _add_dcf_common(parser, need_growth=True)
    parser.add_argument("--price", type=_positive_float, help="当前股价（算安全边际）")
    parser.add_argument(
        "--detail", action="store_true", help="逐年打印预测 FCF 与现值"
    )
    _add_json_flag(parser)
    args = parser.parse_args(argv)

    result = dcf_valuation(
        fcf=args.fcf,
        growth_rate=args.growth / 100,
        discount_rate=args.discount / 100,
        terminal_growth=args.terminal_growth / 100,
        years=args.years,
        shares=args.shares,
        net_debt=args.net_debt,
    )
    payload: dict[str, Any] = {
        "assumptions": {
            "fcf": args.fcf,
            "growth_percent": args.growth,
            "discount_percent": args.discount,
            "terminal_growth_percent": args.terminal_growth,
            "years": args.years,
            "shares": args.shares,
            "net_debt": args.net_debt,
        },
        "pv_explicit_period": round(result["pv_explicit_period"], 4),
        "terminal_value": round(result["terminal_value"], 4),
        "pv_terminal_value": round(result["pv_terminal_value"], 4),
        "enterprise_value": round(result["enterprise_value"], 4),
        "equity_value": round(result["equity_value"], 4),
        "value_per_share": round(result["value_per_share"], 4),
        "terminal_value_share_percent": round(
            result["terminal_value_share_percent"], 2
        ),
    }
    lines = [
        f"假设：FCF={args.fcf:g}，增长 {args.growth:g}% × {args.years} 年，"
        f"折现 {args.discount:g}%，永续增长 {args.terminal_growth:g}%，"
        f"股数 {args.shares:g}，净债务 {args.net_debt:g}",
    ]
    if args.detail:
        lines.append("逐年预测：")
        for item in result["projections"]:
            lines.append(
                f"  第 {item['year']:>2} 年：FCF {item['fcf']:.2f}，"
                f"现值 {item['present_value']:.2f}"
            )
    lines += [
        f"显性期现值：{result['pv_explicit_period']:.2f}",
        f"终值（未折现）：{result['terminal_value']:.2f}",
        f"终值现值：{result['pv_terminal_value']:.2f}"
        f"（占企业价值 {result['terminal_value_share_percent']:.1f}%）",
        f"企业价值：{result['enterprise_value']:.2f}",
        f"股权价值：{result['equity_value']:.2f}",
        f"DCF 每股价值：{result['value_per_share']:.2f}",
    ]
    if result["terminal_value_share_percent"] > 80:
        lines.append("提醒：终值占比超过 80%，估值几乎全靠远期假设，务必做敏感性分析。")
    if args.fcf <= 0:
        lines.append("提醒：当前 FCF<=0，DCF 结果仅供参考，通常不适合给烧钱公司估值。")
    if args.price is not None:
        mos = margin_of_safety(args.price, result["value_per_share"]) \
            if result["value_per_share"] > 0 else None
        payload["price"] = args.price
        payload["margin_of_safety_percent"] = round(mos, 4) if mos is not None else None
        if mos is not None:
            grade, note = margin_of_safety_rating(mos)
            payload["margin_of_safety_rating"] = grade
            lines.append(f"当前股价：{args.price:.2f}，安全边际：{mos:.2f}%（评级 {grade}）")
            lines.append(f"评级说明：{note}")
        else:
            lines.append("DCF 每股价值<=0，无法计算安全边际。")
    return _emit(payload, args.json, lines)


def _cmd_reverse_dcf(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py reverse-dcf",
        description="反向 DCF：当前股价隐含了多高的 FCF 年增长率？",
    )
    parser.add_argument("--price", type=_positive_float, required=True, help="当前股价")
    _add_dcf_common(parser, need_growth=False)
    _add_json_flag(parser)
    args = parser.parse_args(argv)

    implied = reverse_dcf_growth(
        price=args.price,
        fcf=args.fcf,
        discount_rate=args.discount / 100,
        terminal_growth=args.terminal_growth / 100,
        years=args.years,
        shares=args.shares,
        net_debt=args.net_debt,
    )
    payload = {
        "price": args.price,
        "fcf": args.fcf,
        "discount_percent": args.discount,
        "terminal_growth_percent": args.terminal_growth,
        "years": args.years,
        "shares": args.shares,
        "net_debt": args.net_debt,
        "implied_growth_percent": round(implied * 100, 4),
    }
    lines = [
        f"当前股价 {args.price:.2f} 隐含的 FCF 年增长率：{implied * 100:.2f}%"
        f"（连续 {args.years} 年，之后永续增长 {args.terminal_growth:g}%，"
        f"折现率 {args.discount:g}%）",
        "用法：把这个隐含增长率和你判断的真实增速比。"
        "隐含值越高，市场预期越满，买错的代价越大。",
    ]
    return _emit(payload, args.json, lines)


def _cmd_sensitivity(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py sensitivity",
        description="敏感性表格：增长率 × 折现率 → DCF 每股价值。",
    )
    parser.add_argument("--fcf", type=_finite_float, required=True, help="最近一年 FCF 总额")
    parser.add_argument(
        "--growths", type=_percent_list, default=[0.0, 0.05, 0.08, 0.10, 0.15],
        help="增长率百分数列表，逗号分隔，如 0,5,8,10,15",
    )
    parser.add_argument(
        "--discounts", type=_percent_list, default=[0.07, 0.08, 0.09, 0.10, 0.12],
        help="折现率百分数列表，逗号分隔，如 7,8,9,10,12",
    )
    parser.add_argument(
        "--terminal-growth", type=_finite_float, default=2.5,
        help="永续增长率百分数，默认 2.5",
    )
    parser.add_argument("--years", type=_years, default=10, help="显性预测年数，默认 10")
    parser.add_argument("--shares", type=_positive_float, required=True, help="总股数")
    parser.add_argument("--net-debt", type=_finite_float, default=0.0, help="净债务，默认 0")
    parser.add_argument("--price", type=_positive_float, help="当前股价（表格下对照）")
    _add_json_flag(parser)
    args = parser.parse_args(argv)

    table = sensitivity_table(
        fcf=args.fcf,
        growth_rates=args.growths,
        discount_rates=args.discounts,
        terminal_growth=args.terminal_growth / 100,
        years=args.years,
        shares=args.shares,
        net_debt=args.net_debt,
    )
    payload = {
        "fcf": args.fcf,
        "shares": args.shares,
        "net_debt": args.net_debt,
        "terminal_growth_percent": args.terminal_growth,
        "years": args.years,
        "discount_percents": [round(d * 100, 4) for d in table["discount_rates"]],
        "rows": [
            {
                "growth_percent": round(row["growth_rate"] * 100, 4),
                "value_per_share": [
                    round(v, 4) if v is not None else None for v in row["values"]
                ],
            }
            for row in table["rows"]
        ],
    }
    header = "增长率\\折现率 | " + " | ".join(
        f"{d * 100:>8g}%" for d in table["discount_rates"]
    )
    lines = [
        f"DCF 每股价值敏感性（FCF={args.fcf:g}，股数 {args.shares:g}，"
        f"{args.years} 年，永续增长 {args.terminal_growth:g}%）",
        header,
        "-" * len(header),
    ]
    for row in table["rows"]:
        cells = " | ".join(f"{_fmt(v):>9}" for v in row["values"])
        lines.append(f"{row['growth_rate'] * 100:>12g}% | {cells}")
    lines.append("注：n/a 表示折现率<=永续增长率，公式无意义。")
    if args.price is not None:
        payload["price"] = args.price
        lines.append(f"当前股价：{args.price:.2f}（高于它的格子代表按该假设被低估）")
    return _emit(payload, args.json, lines)


# --- graham / quality -------------------------------------------------------

def _cmd_graham(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py graham", description="格雷厄姆数与格雷厄姆成长股公式。"
    )
    parser.add_argument("--eps", type=_finite_float, required=True, help="每股收益 EPS")
    parser.add_argument("--bvps", type=_positive_float, help="每股净资产（算格雷厄姆数）")
    parser.add_argument(
        "--growth", type=_finite_float, help="增长率百分数（算成长股公式）"
    )
    parser.add_argument("--price", type=_positive_float, help="当前股价（对照安全边际）")
    _add_json_flag(parser)
    args = parser.parse_args(argv)
    if args.bvps is None and args.growth is None:
        raise ValueError("至少给 --bvps（格雷厄姆数）或 --growth（成长股公式）之一")

    payload: dict[str, Any] = {"eps": args.eps}
    lines: list[str] = []
    reference: Optional[float] = None
    if args.bvps is not None:
        number = graham_number(args.eps, args.bvps)
        payload["bvps"] = args.bvps
        payload["graham_number"] = round(number, 4)
        lines.append(f"Graham number: {number:.2f}（= sqrt(22.5 × {args.eps:g} × {args.bvps:g})）")
        reference = number
    if args.growth is not None:
        value = graham_growth_value(args.eps, args.growth / 100)
        payload["growth_percent"] = args.growth
        payload["graham_growth_value"] = round(value, 4)
        lines.append(
            f"Graham growth value: {value:.2f}"
            f"（= {args.eps:g} × (8.5 + 2 × {args.growth:g})）"
        )
        if reference is None:
            reference = value
    if args.price is not None and reference is not None:
        mos = margin_of_safety(args.price, reference)
        grade, note = margin_of_safety_rating(mos)
        payload["price"] = args.price
        payload["margin_of_safety_percent"] = round(mos, 4)
        payload["margin_of_safety_rating"] = grade
        lines.append(f"当前股价：{args.price:.2f}，相对参考价值安全边际：{mos:.2f}%（评级 {grade}）")
        lines.append(f"评级说明：{note}")
    return _emit(payload, args.json, lines)


_QUALITY_LABELS = {
    "roe": ("ROE 净资产收益率", "%"),
    "roa": ("ROA 总资产收益率", "%"),
    "net_margin": ("净利率", "%"),
    "debt_ratio": ("资产负债率", "%"),
    "debt_to_equity": ("负债权益比", " 倍"),
    "current_ratio": ("流动比率", " 倍"),
}


def _cmd_quality(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py quality",
        description="质量指标：ROE/ROA/净利率/负债率/流动比率 + 综合打分。",
    )
    parser.add_argument("--net-income", type=_finite_float, help="净利润")
    parser.add_argument("--equity", type=_positive_float, help="股东权益")
    parser.add_argument("--assets", type=_positive_float, help="总资产")
    parser.add_argument("--revenue", type=_positive_float, help="营业收入")
    parser.add_argument("--liabilities", type=_non_negative_float, help="总负债")
    parser.add_argument("--current-assets", type=_non_negative_float, help="流动资产")
    parser.add_argument(
        "--current-liabilities", type=_positive_float, help="流动负债"
    )
    _add_json_flag(parser)
    args = parser.parse_args(argv)

    metrics = quality_metrics(
        net_income=args.net_income,
        equity=args.equity,
        assets=args.assets,
        revenue=args.revenue,
        total_liabilities=args.liabilities,
        current_assets=args.current_assets,
        current_liabilities=args.current_liabilities,
    )
    scored = quality_score(metrics)
    payload = {
        "metrics": {key: round(value, 4) for key, value in metrics.items()},
        "quality_score": scored["score"],
        "score_breakdown": scored["breakdown"],
        "score_max": scored["max_breakdown"],
    }
    lines = []
    for key, value in metrics.items():
        label, suffix = _QUALITY_LABELS[key]
        lines.append(f"{label}：{value:.2f}{suffix}")
    lines.append(f"质量综合分：{scored['score']:.2f} / 100（缺失指标不计入分母）")
    lines.append("提醒：满分线是跨行业经验值，银行/地产等高杠杆行业不能直接套。")
    return _emit(payload, args.json, lines)


# --- screen -----------------------------------------------------------------

def _cmd_screen(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py screen",
        description="CSV 批量筛选 watchlist 并打分排序。",
    )
    parser.add_argument("csv_file", help="watchlist CSV 路径，如 examples/watchlist.csv")
    parser.add_argument(
        "--sort", choices=sorted(_SORT_KEYS), default="score",
        help="排序方式，默认 score（综合分从高到低）",
    )
    parser.add_argument("--top", type=int, help="只显示前 N 只")
    parser.add_argument(
        "--min-mos", type=_finite_float, help="只保留安全边际>=该百分数的股票"
    )
    parser.add_argument("--max-pe", type=_positive_float, help="只保留 PE<=该值的股票")
    parser.add_argument("--min-score", type=_finite_float, help="只保留综合分>=该值的股票")
    parser.add_argument(
        "--output", help="把筛选结果另存为 CSV 文件（路径）"
    )
    _add_json_flag(parser)
    args = parser.parse_args(argv)

    outcome = screen_watchlist(
        args.csv_file,
        sort_by=args.sort,
        top=args.top,
        min_mos_percent=args.min_mos,
        max_pe=args.max_pe,
        min_score=args.min_score,
    )
    results = outcome["results"]
    for warning in outcome["warnings"]:
        print(f"警告：跳过一行坏数据 — {warning}", file=sys.stderr)

    if args.output:
        fieldnames = [
            "ticker", "name", "price", "pe", "dividend_yield_percent",
            "earnings_yield_percent", "margin_of_safety_percent",
            "margin_of_safety_rating", "graham_number", "peg",
            "fcf_yield_percent", "roe_percent", "debt_ratio_percent", "score",
        ]
        with Path(args.output).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(results)

    payload = {
        "total": outcome["total"],
        "matched": len(results),
        "warnings": outcome["warnings"],
        "results": results,
    }
    header = (
        f"{'代码':<10}{'名称':<16}{'股价':>8}{'PE':>8}{'股息率%':>9}"
        f"{'安全边际%':>11}{'评级':>5}{'FCF率%':>9}{'综合分':>8}"
    )
    lines = [
        f"共 {outcome['total']} 只，筛选后 {len(results)} 只"
        f"（按 {args.sort} 排序；分数只是粗筛顺序，不是买入信号）",
        header,
        "-" * len(header),
    ]
    for row in results:
        lines.append(
            f"{row['ticker']:<10}{row['name']:<16}{row['price']:>8.2f}"
            f"{_fmt(row['pe']):>8}{_fmt(row['dividend_yield_percent']):>9}"
            f"{_fmt(row['margin_of_safety_percent']):>11}"
            f"{(row['margin_of_safety_rating'] or 'n/a'):>5}"
            f"{_fmt(row['fcf_yield_percent']):>9}{row['score']:>8.2f}"
        )
    if not results:
        lines.append("没有股票满足筛选条件，放宽 --min-mos / --max-pe / --min-score 再试。")
    if args.output:
        lines.append(f"结果已写入：{args.output}")
    return _emit(payload, args.json, lines)


# --- 入口 -------------------------------------------------------------------

_COMMANDS = {
    "basic": _cmd_basic,
    "dcf": _cmd_dcf,
    "graham": _cmd_graham,
    "quality": _cmd_quality,
    "reverse-dcf": _cmd_reverse_dcf,
    "sensitivity": _cmd_sensitivity,
    "screen": _cmd_screen,
}

_HELP_TEXT = """价值投资计算器（零依赖，纯标准库）

旧用法（兼容保留）：
  python3 main.py --price 100 --eps 5 --dividend 3 --fair-value 130

子命令：
  basic        基础指标：PE、股息率、安全边际、PEG、格雷厄姆数、FCF 收益率
  dcf          两阶段 DCF 估值（--detail 逐年明细）
  graham       格雷厄姆数与成长股公式
  quality      ROE/ROA/净利率/负债率/流动比率 + 质量打分
  reverse-dcf  反向 DCF：股价隐含的 FCF 增长率
  sensitivity  增长率 × 折现率敏感性表格
  screen       CSV 批量筛选 watchlist 并打分排序

每个子命令都支持 --json 输出；用 `python3 main.py <子命令> --help` 看参数。
命令行里的率都用百分数数字：--growth 10 表示 10%。
仅供学习与个人研究，不构成投资建议。"""


def main(argv: Optional[Sequence[str]] = None) -> int:
    """程序入口。返回退出码：0 成功，2 输入错误。"""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(_HELP_TEXT)
        return 0 if args else 2
    handler = _COMMANDS.get(args[0])
    try:
        if handler is not None:
            return handler(args[1:])
        # 没有子命令时走旧用法：--price ...（等价于 basic）。
        return _cmd_basic(args)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
