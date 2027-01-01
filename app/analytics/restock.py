import numpy as np
import pandas as pd


def forecast_restock(
    orders_df: pd.DataFrame,
    lookback_days: int = 90,
    lead_time_days: int = 14,
    safety_days: int = 7,
) -> pd.DataFrame:
    """Compute daily sales velocity, reorder points, and purchase quantities per SKU."""
    if orders_df.empty or "create_time" not in orders_df.columns:
        return pd.DataFrame()

    df = orders_df.copy()
    df["create_time"] = pd.to_datetime(df["create_time"], errors="coerce")
    df = df.dropna(subset=["create_time"])
    if df.empty:
        return pd.DataFrame()

    df = df[~df["status"].fillna("").str.lower().str.contains("cancel")].copy()
    max_date = df["create_time"].max()
    cutoff = max_date - pd.Timedelta(days=int(lookback_days))
    recent = df[df["create_time"] >= cutoff]

    if recent.empty:
        return pd.DataFrame()

    agg = (
        recent.groupby("seller_sku")
        .agg(
            product_name=("item_name", lambda s: s.mode().iloc[0] if not s.mode().empty else ""),
            units_sold_window=("order_item_id", "count"),
            avg_price=("paid_price", "mean"),
        )
        .reset_index()
    )

    agg["daily_velocity"] = (agg["units_sold_window"] / max(1, int(lookback_days))).round(2)
    agg["est_monthly_demand"] = (agg["daily_velocity"] * 30).round(0).astype(int)
    agg["reorder_point_units"] = np.ceil(
        agg["daily_velocity"] * (int(lead_time_days) + int(safety_days))
    ).astype(int)
    agg["recommended_order_qty"] = np.ceil(agg["daily_velocity"] * 30).astype(int)
    agg["avg_price"] = agg["avg_price"].round(0)

    def _tier(monthly):
        if monthly >= 30:
            return "Fast Mover (Restock Weekly)"
        if monthly >= 10:
            return "Steady Seller (Restock Bi-Weekly)"
        return "Slow Mover (Order Lean)"

    agg["velocity_tier"] = agg["est_monthly_demand"].apply(_tier)
    return agg.sort_values(by="units_sold_window", ascending=False).reset_index(drop=True)
