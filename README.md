# Value Investing Calculator

A small, dependency-free Python tool for quick value-investing checks.

## What it calculates

- **PE ratio** — price divided by earnings per share
- **Dividend yield** — annual dividend divided by price
- **Margin of safety** — how far the price sits below your estimated fair value

## Usage

```bash
python3 main.py --price 100 --eps 5 --dividend 3 --fair-value 130
```

Output:

```text
PE ratio: 20.00
Dividend yield: 3.00%
Margin of safety: 23.08%
Undervalued
```

## Notes

For education and personal research only. Not financial advice.
