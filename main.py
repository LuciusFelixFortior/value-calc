#!/usr/bin/env python3
"""Value investing calculator: PE ratio, dividend yield, margin of safety.

Usage:
    python3 main.py --price 100 --eps 5 --dividend 3 --fair-value 130
"""
import argparse


def pe_ratio(price: float, eps: float) -> float:
    if eps <= 0:
        raise ValueError("EPS must be positive")
    return price / eps


def dividend_yield(price: float, dividend: float) -> float:
    if price <= 0:
        raise ValueError("Price must be positive")
    return dividend / price * 100


def margin_of_safety(price: float, fair_value: float) -> float:
    if fair_value <= 0:
        raise ValueError("Fair value must be positive")
    return (fair_value - price) / fair_value * 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--price", type=float, required=True, help="Current share price")
    parser.add_argument("--eps", type=float, help="Earnings per share")
    parser.add_argument("--dividend", type=float, help="Annual dividend per share")
    parser.add_argument("--fair-value", type=float, help="Your estimated fair value")
    args = parser.parse_args()

    if args.eps:
        print(f"PE ratio: {pe_ratio(args.price, args.eps):.2f}")
    if args.dividend:
        print(f"Dividend yield: {dividend_yield(args.price, args.dividend):.2f}%")
    if args.fair_value:
        mos = margin_of_safety(args.price, args.fair_value)
        print(f"Margin of safety: {mos:.2f}%")
        print("Undervalued" if mos > 0 else "Overvalued")


if __name__ == "__main__":
    main()
