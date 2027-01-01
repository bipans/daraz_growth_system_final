import pandas as pd


def audit_catalog_seo(products_df: pd.DataFrame, orders_df: pd.DataFrame | None = None):
    """Grade every product listing (0-100) and detect duplicate/competing titles per SKU."""
    if products_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    rows = []
    for _, row in products_df.iterrows():
        title = str(row.get("product_name", "") or "").strip()
        t_len = len(title)
        img_cnt = int(row.get("image_count", 0) or 0)
        has_wbg = int(row.get("has_white_bg", 0) or 0)
        has_desc = int(row.get("has_description", 0) or 0)
        has_hl = int(row.get("has_highlights", 0) or 0)

        score = 0
        issues = []

        if 70 <= t_len <= 150:
            score += 30
        elif 45 <= t_len < 70:
            score += 18
            issues.append("Title too short (<70 chars)")
        elif t_len > 150:
            score += 15
            issues.append("Title too long (>150 chars)")
        else:
            score += 5
            issues.append("Title very short (<45 chars)")

        if img_cnt >= 5:
            score += 35
        elif img_cnt >= 3:
            score += 20
            issues.append(f"Only {img_cnt} images (target 5+)")
        else:
            score += 5
            issues.append(f"Low images ({img_cnt}, target 5+)")

        if has_wbg:
            score += 15
        else:
            issues.append("Missing white-background image")

        if has_desc:
            score += 10
        else:
            issues.append("Missing description")
        if has_hl:
            score += 10
        else:
            issues.append("Missing bullet highlights")

        grade = "Excellent" if score >= 85 else ("Good" if score >= 65 else "Needs Fix")
        rows.append(
            {
                "product_id": row.get("product_id", ""),
                "seller_sku": row.get("seller_sku", ""),
                "product_name": title,
                "title_chars": t_len,
                "images": img_cnt,
                "white_bg": "Yes" if has_wbg else "No",
                "seo_score": score,
                "grade": grade,
                "priority_fixes": "; ".join(issues) if issues else "Ready",
            }
        )

    audit_df = pd.DataFrame(rows).sort_values(by="seo_score", ascending=True).reset_index(drop=True)

    dup_df = pd.DataFrame()
    if orders_df is not None and not orders_df.empty:
        grp = (
            orders_df.groupby("seller_sku")["item_name"]
            .agg(
                unique_titles="nunique",
                total_orders="count",
                sample_titles=lambda s: " | ".join(list(dict.fromkeys(s.dropna().astype(str)))[:3]),
            )
            .reset_index()
        )
        dup_df = grp[grp["unique_titles"] > 1].sort_values(
            by=["total_orders", "unique_titles"], ascending=False
        ).reset_index(drop=True)

    return audit_df, dup_df
