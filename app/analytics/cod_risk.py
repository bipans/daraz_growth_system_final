import pandas as pd


def analyze_cod_risk(orders_df: pd.DataFrame, min_orders: int = 10):
    """Identify high-risk COD cities and SKUs by cancellation & return rates."""
    if orders_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    df = orders_df.copy()
    pay_low = df["pay_method"].fillna("").str.lower()
    cod = df[pay_low.str.contains("cod|cash", na=False)].copy()
    if cod.empty:
        cod = df.copy()

    st_low = cod["status"].fillna("").str.lower()
    cod["is_canceled"] = st_low.str.contains("cancel")
    cod["is_returned"] = st_low.str.contains("return")
    cod["is_failed"] = cod["is_canceled"] | cod["is_returned"]
    cod["rev_at_risk"] = cod["paid_price"].where(cod["is_failed"], 0.0)

    def _summarize(group_col: str) -> pd.DataFrame:
        agg = (
            cod.groupby(group_col)
            .agg(
                cod_orders=("order_item_id", "count"),
                canceled=("is_canceled", "sum"),
                returned=("is_returned", "sum"),
                revenue_at_risk=("rev_at_risk", "sum"),
            )
            .reset_index()
        )
        agg = agg[agg["cod_orders"] >= min_orders].copy()
        if agg.empty:
            return pd.DataFrame()

        agg["cancel_rate_%"] = (agg["canceled"] / agg["cod_orders"] * 100).round(1)
        agg["return_rate_%"] = (agg["returned"] / agg["cod_orders"] * 100).round(1)
        agg["risk_score"] = (agg["cancel_rate_%"] * 0.6 + agg["return_rate_%"] * 1.4).round(1)
        agg["revenue_at_risk"] = agg["revenue_at_risk"].round(0)

        def _tag(score):
            if score >= 28:
                return "HIGH — Require Call/WhatsApp"
            if score >= 18:
                return "MEDIUM — Verify Repeat Buyers"
            return "LOW — Normal Dispatch"

        agg["risk_level"] = agg["risk_score"].apply(_tag)
        return agg.sort_values(by=["risk_score", "revenue_at_risk"], ascending=False).reset_index(drop=True)

    return _summarize("shipping_city"), _summarize("seller_sku")
