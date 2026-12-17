from pathlib import Path
import numpy as np
import pandas as pd


def load_and_clean_data(filepath: str | Path) -> pd.DataFrame:
    """
    Load 5-minute intraday OHLC data, validate schema, clean corrupted rows,
    and filter to regular NSE market hours (09:15 - 15:25).
    """
    df = pd.read_csv(filepath)
    raw_rows = len(df)

    # 1. Normalize column names
    df.columns = [col.strip().lower() for col in df.columns]
    required_cols = {"date", "open", "high", "low", "close"}
    missing_cols = required_cols - set(df.columns)
    if missing_cols:
        raise ValueError(f"Missing required columns: {missing_cols}")

    # 2. Parse timestamps & drop invalid dates
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])

    # 3. Sort chronologically and deduplicate timestamps
    df = df.sort_values("date").drop_duplicates(subset=["date"], keep="last")

    # 4. Coerce OHLC columns to numeric and drop NaNs
    price_cols = ["open", "high", "low", "close"]
    for col in price_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=price_cols)

    # 5. Remove non-positive prices and impossible OHLC relationships
    valid_ohlc = (
        (df["open"] > 0) &
        (df["high"] > 0) &
        (df["low"] > 0) &
        (df["close"] > 0) &
        (df["high"] >= df["low"]) &
        (df["high"] >= df["open"]) &
        (df["high"] >= df["close"]) &
        (df["low"] <= df["open"]) &
        (df["low"] <= df["close"])
    )
    df = df[valid_ohlc]

    # 6. Restrict to regular NSE intraday session (09:15 to 15:25 bars)
    t_open = pd.to_datetime("09:15").time()
    t_close = pd.to_datetime("15:25").time()
    df = df[(df["date"].dt.time >= t_open) & (df["date"].dt.time <= t_close)]

    df = df.reset_index(drop=True)
    cleaned_rows = len(df)
    print(f"[Data Cleaning] Loaded {raw_rows:,} rows -> Kept {cleaned_rows:,} valid rows ({raw_rows - cleaned_rows:,} removed).")

    return df


def run_backtest(df: pd.DataFrame, stop_loss_pct: float = 0.005) -> pd.DataFrame:
    """
    Execute an intraday Opening Range Breakout (ORB) backtest on 5-minute bars.

    Strategy Rules:
    - Opening Range: High and Low of the first three 5-min candles (09:15, 09:20, 09:25).
    - Signal & Entry: Between 09:35 and 14:30, enter at candle OPEN if the previous
      candle's CLOSE broke above OR High (LONG) or below OR Low (SHORT). Max 1 trade/day.
    - Risk Management: Fixed percentage stop-loss checked from the entry candle onward,
      with gap-through execution modeled via min/max of open and stop price.
    - Exit: Square off any open position at the 15:15 candle close.
    """
    df = df.copy()
    df["session_date"] = df["date"].dt.date

    trades = []

    t_or_start = pd.to_datetime("09:15").time()
    t_or_end = pd.to_datetime("09:30").time()
    t_entry_start = pd.to_datetime("09:35").time()
    t_entry_end = pd.to_datetime("14:30").time()
    t_eod = pd.to_datetime("15:15").time()
    expected_times = {"09:15", "09:20", "09:25"}

    for session_date, day_df in df.groupby("session_date"):
        day_df = day_df.sort_values("date").copy()

        # 1. Validate and extract Opening Range (09:15 - 09:30)
        opening_candles = day_df[
            (day_df["date"].dt.time >= t_or_start) &
            (day_df["date"].dt.time < t_or_end)
        ]
        actual_times = set(opening_candles["date"].dt.strftime("%H:%M"))

        if len(opening_candles) != 3 or actual_times != expected_times:
            continue

        or_high = opening_candles["high"].max()
        or_low = opening_candles["low"].min()

        # 2. Compute previous close on full session before slicing entry window
        day_df["prev_close"] = day_df["close"].shift(1)

        entry_window = day_df[
            (day_df["date"].dt.time >= t_entry_start) &
            (day_df["date"].dt.time <= t_entry_end)
        ]

        # 3. Search for first valid breakout entry
        trade_taken = False
        direction = None
        entry_price = None
        entry_time = None

        for _, row in entry_window.iterrows():
            if pd.isna(row["prev_close"]):
                continue

            if row["prev_close"] > or_high:
                direction = "LONG"
                entry_price = row["open"]
                entry_time = row["date"]
                trade_taken = True
                break
            elif row["prev_close"] < or_low:
                direction = "SHORT"
                entry_price = row["open"]
                entry_time = row["date"]
                trade_taken = True
                break

        if not trade_taken:
            continue

        # 4. Set Stop-Loss level
        if direction == "LONG":
            stop_loss = entry_price * (1 - stop_loss_pct) # type: ignore
        else:
            stop_loss = entry_price * (1 + stop_loss_pct) # type: ignore

        # 5. Monitor trade from entry candle (>= entry_time) through EOD
        active_candles = day_df[day_df["date"] >= entry_time]

        exit_price = None
        exit_time = None
        exit_reason = None

        for _, row in active_candles.iterrows():
            if direction == "LONG" and row["low"] <= stop_loss:
                exit_price = min(row["open"], stop_loss)
                exit_time = row["date"]
                exit_reason = "STOP_LOSS"
                break
            elif direction == "SHORT" and row["high"] >= stop_loss:
                exit_price = max(row["open"], stop_loss)
                exit_time = row["date"]
                exit_reason = "STOP_LOSS"
                break

            if row["date"].time() >= t_eod:
                exit_price = row["close"]
                exit_time = row["date"]
                exit_reason = "EOD"
                break

        if exit_price is not None:
            trades.append({
                "session_date": session_date,
                "direction": direction,
                "entry_time": entry_time,
                "entry_price": round(entry_price, 2), # type: ignore
                "exit_time": exit_time,
                "exit_price": round(exit_price, 2),
                "exit_reason": exit_reason,
            })

    return pd.DataFrame(
        trades,
        columns=[
            "session_date",
            "direction",
            "entry_time",
            "entry_price",
            "exit_time",
            "exit_price",
            "exit_reason",
        ],
    )


def evaluate_strategy(trades_df: pd.DataFrame, cost_pct: float = 0.0003) -> tuple[dict, pd.DataFrame]:
    """
    Calculate per-trade returns (gross & net) and portfolio-level risk/return metrics.

    Args:
        trades_df: Trade log output from run_backtest().
        cost_pct: Round-trip transaction cost + slippage as a decimal (0.0003 = 0.03%).
    """
    if trades_df.empty:
        raise ValueError("Trade log is empty. Check input data or strategy parameters.")

    df = trades_df.copy()

    # 1. Per-trade returns
    df["gross_return"] = np.where(
        df["direction"] == "LONG",
        (df["exit_price"] - df["entry_price"]) / df["entry_price"],
        (df["entry_price"] - df["exit_price"]) / df["entry_price"],
    )
    df["net_return"] = df["gross_return"] - cost_pct

    # 2. Equity curve & Drawdown
    df["cum_equity"] = (1 + df["net_return"]).cumprod()
    df["running_peak"] = df["cum_equity"].cummax()
    df["drawdown"] = (df["cum_equity"] - df["running_peak"]) / df["running_peak"]

    # 3. Summary metrics
    wins = df[df["net_return"] > 0]["net_return"]
    losses = df[df["net_return"] <= 0]["net_return"]

    gross_profit = wins.sum()
    gross_loss = abs(losses.sum())
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else np.inf

    metrics = {
        "Cost (%)": f"{cost_pct * 100:.2f}%",
        "Total Trades": len(df),
        "Win Rate (%)": round((df["net_return"] > 0).mean() * 100, 2),
        "Avg Trade Net (%)": round(df["net_return"].mean() * 100, 4),
        "Cumulative Return (%)": round((df["cum_equity"].iloc[-1] - 1) * 100, 2),
        "Max Drawdown (%)": round(df["drawdown"].min() * 100, 2),
        "Profit Factor": round(profit_factor, 2),
    }

    return metrics, df


def run_sensitivity_analysis(trades_df: pd.DataFrame, cost_levels: list[float]) -> pd.DataFrame:
    """Evaluate strategy performance across multiple transaction cost assumptions."""
    results = []
    for cost in cost_levels:
        metrics, _ = evaluate_strategy(trades_df, cost_pct=cost)
        results.append(metrics)
    return pd.DataFrame(results)


if __name__ == "__main__":
    # Update this path to match your local CSV filename
    DATA_PATH = "Data/NIFTY 50_5minute.csv"

    # 1. Clean data & run backtest
    market_df = load_and_clean_data(DATA_PATH)
    trades_log = run_backtest(market_df, stop_loss_pct=0.005)

    # 2. Evaluate baseline (0.03% round-trip cost)
    baseline_metrics, evaluated_trades = evaluate_strategy(trades_log, cost_pct=0.0003)
    evaluated_trades.to_csv("trade_log.csv", index=False)

    print("\n=== TRANSACTION COST SENSITIVITY ===")
    sensitivity_df = run_sensitivity_analysis(
        trades_log, cost_levels=[0.0000, 0.0003, 0.0006, 0.0010]
    )
    print(sensitivity_df.to_string(index=False))

    print("\n=== BREAKDOWN BY DIRECTION (0.03% COST) ===")
    print(
        evaluated_trades.groupby("direction")["net_return"]
        .agg(
            trades="count",
            win_rate=lambda s: (s > 0).mean() * 100,
            avg_ret_pct=lambda s: s.mean() * 100,
            total_ret_pct=lambda s: s.sum() * 100,
        )
        .round(3)
    )

    print("\n=== BREAKDOWN BY EXIT REASON (0.03% COST) ===")
    print(
        evaluated_trades.groupby("exit_reason")["net_return"]
        .agg(
            trades="count",
            avg_ret_pct=lambda s: s.mean() * 100,
            total_ret_pct=lambda s: s.sum() * 100,
        )
        .round(3)
    )

    print("\n=== TOP 5 WORST LOSING TRADES ===")
