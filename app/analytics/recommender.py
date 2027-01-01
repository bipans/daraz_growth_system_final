from collections import Counter
from itertools import combinations
import pandas as pd


def find_frequently_bought_together(orders_df: pd.DataFrame, min_pair_count: int = 3) -> pd.DataFrame:
    """Market basket analysis on multi-item Daraz orders for Bundles & Seller Picks."""
    if orders_df.empty:
        return pd.DataFrame()

    valid = orders_df[~orders_df["status"].str.lower().str.contains("cancel", na=False)].copy()
    if valid.empty:
        return pd.DataFrame()

    sku_names = (
        valid.groupby("seller_sku")["item_name"]
        .agg(lambda s: s.mode().iloc[0] if not s.mode().empty else "")
        .to_dict()
    )

    baskets = valid.groupby("order_number")["seller_sku"].apply(lambda s: sorted(set(s.dropna())))
    multi_baskets = [b for b in baskets if len(b) >= 2]
    total_orders = max(1, len(baskets))

    sku_counts = Counter()
    pair_counts = Counter()
    for basket in baskets:
        for sku in basket:
            sku_counts[sku] += 1
    for basket in multi_baskets:
        for pair in combinations(basket, 2):
            pair_counts[pair] += 1

    rows = []
    for (sku_a, sku_b), count in pair_counts.most_common():
        if count < min_pair_count:
            continue
        support = count / total_orders
        conf_a_to_b = count / max(1, sku_counts[sku_a])
        conf_b_to_a = count / max(1, sku_counts[sku_b])
        expected = (sku_counts[sku_a] / total_orders) * (sku_counts[sku_b] / total_orders)
        lift = support / expected if expected > 0 else 0.0

        rows.append(
            {
                "sku_a": sku_a,
                "product_a": sku_names.get(sku_a, "")[:60],
                "sku_b": sku_b,
                "product_b": sku_names.get(sku_b, "")[:60],
                "times_bought_together": count,
                "confidence_%": round(max(conf_a_to_b, conf_b_to_a) * 100, 1),
                "lift": round(lift, 2),
                "action": "Create Daraz Bundle + Seller Pick" if count >= 5 else "Test Cross-Sell / Seller Pick",
            }
        )

    return pd.DataFrame(rows)


def build_sku_ad_priority(orders_df: pd.DataFrame, min_orders: int = 5) -> pd.DataFrame:
    """Score every SKU on volume, delivery rate, return risk, and revenue."""
    if orders_df.empty:
        return pd.DataFrame()

    df = orders_df.copy()
    st_low = df["status"].fillna("").str.lower()
    df["is_delivered"] = st_low.str.contains("deliver")
    df["is_canceled"] = st_low.str.contains("cancel")
    df["is_returned"] = st_low.str.contains("return")

    agg = (
        df.groupby("seller_sku")
        .agg(
            product_name=("item_name", lambda s: s.mode().iloc[0] if not s.mode().empty else ""),
            total_orders=("order_item_id", "count"),
            delivered=("is_delivered", "sum"),
            canceled=("is_canceled", "sum"),
            returned=("is_returned", "sum"),
            gross_revenue=("paid_price", "sum"),
        )
        .reset_index()
    )

    agg = agg[agg["total_orders"] >= min_orders].copy()
    if agg.empty:
        return pd.DataFrame()

    agg["delivery_rate_%"] = (agg["delivered"] / agg["total_orders"] * 100).round(1)
    agg["cancel_rate_%"] = (agg["canceled"] / agg["total_orders"] * 100).round(1)
    agg["return_rate_%"] = (agg["returned"] / agg["total_orders"] * 100).round(1)
    agg["gross_revenue"] = agg["gross_revenue"].round(0)

    def _recommend(r):
        if r["return_rate_%"] >= 10:
            return "Pause Ads (High Returns — Audit Listing)"
        if r["cancel_rate_%"] >= 30:
            return "Check Stock / Require COD Confirmation"
        if r["delivery_rate_%"] >= 70 and r["total_orders"] >= 20:
            return "Scale with Ads (Hero SKU)"
        if r["delivery_rate_%"] >= 65:
            return "Test Sponsored Ads"
        return "Optimize Listing Before Ads"

    agg["recommendation"] = agg.apply(_recommend, axis=1)
    return agg.sort_values(by=["gross_revenue", "total_orders"], ascending=False).reset_index(drop=True)
