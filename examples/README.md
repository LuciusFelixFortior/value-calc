# 示例数据说明

`watchlist.csv` 里的 8 家公司（DEMO1–DEMO8）全部是虚构的，
数字也是随手编的示例，只用来演示 `screen` 子命令怎么用，
不对应任何真实公司，更不是投资建议。

试一下（在仓库根目录执行）：

```bash
python3 main.py screen examples/watchlist.csv
python3 main.py screen examples/watchlist.csv --top 3 --min-mos 15
python3 main.py screen examples/watchlist.csv --json
```

## 列说明

| 列名 | 含义 | 必需 |
|---|---|---|
| `ticker` | 股票代码（也可用 `symbol`） | 是 |
| `name` | 公司名称 | 否 |
| `price` | 当前股价 | 是 |
| `eps` | 每股收益（可为负，亏损公司 PE 显示 n/a） | 否 |
| `dividend` | 每股年股息 | 否 |
| `fair_value` | 你估的合理价值（算安全边际） | 否 |
| `bvps` | 每股净资产（算格雷厄姆数） | 否 |
| `fcf_per_share` | 每股自由现金流（可为负） | 否 |
| `growth` | 盈利增长率百分数，如 `12` 表示 12%（算 PEG） | 否 |
| `roe` | ROE 百分数，如 `15` 表示 15% | 否 |
| `debt_ratio` | 资产负债率百分数，如 `35` 表示 35% | 否 |

缺哪列、哪格留空，对应指标就不算，打分时也不计入分母。
某一行坏掉（价格为空、填了非数字）会被跳过并在终端给出警告，
不会让整批筛选失败。
