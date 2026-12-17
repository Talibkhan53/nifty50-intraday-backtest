# Intraday Opening Range Breakout (ORB) Backtester — NIFTY 50

A rule-based, look-ahead-free intraday backtesting engine in Python evaluating a **15-minute Opening Range Breakout (ORB)** strategy across **2,746 trading sessions** of 5-minute NIFTY 50 OHLC data (`209,744` validated bars). Built with strict execution realism, data integrity checks, and transaction cost sensitivity analysis.

---

## Strategy Rules

| Parameter | Rule / Specification |
| :--- | :--- |
| **Timeframe** | 5-minute intraday bars (NSE regular session: `09:15` – `15:25`) |
| **Opening Range (OR)** | High and Low of the first three 5-min candles (`09:15`, `09:20`, `09:25`) |
| **Entry Window** | `09:35` to `14:30` (maximum **1 trade per session**) |
| **Long Entry** | Enter at candle `OPEN` if the **previous candle's `CLOSE`** > `OR High` |
| **Short Entry** | Enter at candle `OPEN` if the **previous candle's `CLOSE`** < `OR Low` |
| **Stop-Loss** | Fixed `0.50%` from entry price (`entry * 0.995` for Long, `entry * 1.005` for Short) |
| **End-of-Day Exit** | All open positions are squared off at the `15:15` candle `CLOSE` |

---

## Execution Realism & Guardrails

To prevent common backtesting pitfalls (look-ahead bias, optimistic fills, and dirty feeds), the engine enforces four core safeguards:

1. **Data Sanitization (`load_and_clean_data`)**:
   - Processed `209,888` raw rows and filtered out `144` invalid/out-of-session rows, retaining `209,744` clean bars.
   - Validates schema, deduplicates timestamps, drops `NaN` or non-positive prices, enforces valid OHLC geometry (`high >= low`, etc.), and restricts bars to `09:15`–`15:25`.
2. **Strict Opening Range Validation**:
   - Sessions missing any of the three exact opening bars (`{"09:15", "09:20", "09:25"}`) are skipped rather than computing a distorted range.
3. **Zero Look-Ahead Bias**:
   - Signals rely strictly on the *completed* prior candle's close (`prev_close`), with execution occurring at the *next* bar's open.
   - `prev_close` is computed on the full session dataframe before slicing the `09:35`–`14:30` entry window so `09:35` accurately reads `09:30`'s close.
4. **Gap-Through Stop Execution**:
   - Stop-loss checks begin on the entry candle itself (`date >= entry_time`).
   - If a candle opens beyond the stop-loss level, the exit fills at the worse `OPEN` price (`min(open, stop_loss)` for Long; `max(open, stop_loss)` for Short) rather than assuming an unrealistic fill at the exact stop price.

---

## Backtest Results & Sensitivity Analysis

### 1. Transaction Cost Sensitivity (`2,746` Trades)

| Cost (%) | Total Trades | Win Rate (%) | Avg Trade Net (%) | Cumulative Return (%) | Max Drawdown (%) | Profit Factor |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `0.00%` | 2,746 | 47.60% | +0.0340% | +143.60% | -14.44% | 1.17 |
| `0.03%` | 2,746 | 45.96% | +0.0040% | +6.90% | -23.12% | 1.02 |
| `0.06%` | 2,746 | 43.88% | -0.0260% | -53.10% | -59.76% | 0.89 |
| `0.10%` | 2,746 | 41.04% | -0.0660% | -84.37% | -85.20% | 0.74 |

### 2. Directional Attribution (`0.03%` Baseline Cost)

| Direction | Trades | Win Rate (%) | Avg Trade Net (%) | Sum of Net Returns (%) |
| :--- | :--- | :--- | :--- | :--- |
| `LONG` | 1,296 | 45.76% | -0.021% | -27.42% |
| `SHORT` | 1,450 | 46.14% | +0.026% | +38.36% |

### 3. Exit Attribution (`0.03%` Baseline Cost)

| Exit Reason | Trades | Avg Trade Net (%) | Sum of Net Returns (%) |
| :--- | :--- | :--- | :--- |
| `EOD` | 1,841 | +0.267% | +490.63% |
| `STOP_LOSS` | 905 | -0.530% | -479.69% |

---

## Key Analytical Takeaways

- **High Sensitivity to Execution Friction**: While the raw strategy shows a `+143.60%` return at `0.00%` cost, its gross expectancy per trade is only `+3.4 bps` (`0.034%`). Adding a realistic `3 bps` (`0.03%`) round-trip cost reduces cumulative return to `+6.90%` (Profit Factor `1.02`), and doubling friction to `6 bps` (`0.06%`) flips the strategy to `-53.10%`.
- **Long vs. Short Asymmetry**: All net positive expectancy comes from `SHORT` breakouts (`+0.026%` avg net return), whereas `LONG` breakouts are net negative (`-0.021%`), reflecting mean-reversion on upside index spikes versus stronger downside momentum.
- **Stop-Loss Whipsaw Drag**: Roughly one-third of trades (`905 / 2,746`) hit the tight `0.50%` stop-loss, averaging `-0.530%` per loss (due to gap-through fills and costs) and erasing nearly all of the `+490.63%` gained from `EOD` trend days.

---

## Project Structure

```text
├── Backtest.py          # Data cleaning, backtest engine, evaluation & sensitivity analysis
├── requirements.txt     # Python dependencies (pandas, numpy)
├── trade_log.csv        # Generated trade-by-trade execution log with gross & net returns
└── README.md            # Strategy documentation and empirical findings
```

## Quickstart

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Place your 5-minute NIFTY 50 OHLC CSV file in the project root and verify `DATA_PATH` in `Backtest.py`.
3. Run the backtest:
   ```bash
   python Backtest.py
   ```
