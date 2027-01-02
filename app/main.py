import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd
import plotly.express as px
import streamlit as st
from app.analytics.opportunity_finder import (
    calculate_margin_floor,
    research_trending_opportunities_with_groq,
)

from app.analytics.cod_risk import analyze_cod_risk
from app.analytics.listing_generator import generate_full_daraz_listing
from app.analytics.recommender import build_sku_ad_priority, find_frequently_bought_together
from app.analytics.restock import forecast_restock
from app.analytics.seo_audit import audit_catalog_seo
from app.analytics.title_rewriter import (
    generate_title_suggestions,
    list_available_gemini_models,
    rewrite_titles_with_gemini,
    rewrite_titles_with_groq,
)
from app.database import SkuCost, get_engine, get_session
from app.ingestion.parsers import (
    ingest_ads,
    ingest_finance,
    ingest_orders,
    ingest_products,
)

st.set_page_config(page_title="Daraz Growth System", page_icon="🛒", layout="wide")


@st.cache_data(ttl=60)
def load_tables():
    engine = get_engine()
    orders_df = pd.read_sql("SELECT * FROM orders", engine)
    finance_df = pd.read_sql("SELECT * FROM finance_transactions", engine)
    ads_df = pd.read_sql("SELECT * FROM ad_daily_stats", engine)
    products_df = pd.read_sql("SELECT * FROM products", engine)
    cogs_df = pd.read_sql("SELECT * FROM sku_costs", engine)
    return orders_df, finance_df, ads_df, products_df, cogs_df


def get_secret_or_env(var_name: str) -> str:
    val = os.getenv(var_name, "").strip()
    if val:
        return val
    try:
        return str(st.secrets.get(var_name, "")).strip()
    except Exception:
        return ""


orders_df, finance_df, ads_df, products_df, cogs_df = load_tables()

st.sidebar.title("🛒 Daraz Growth System")
page = st.sidebar.radio(
    "Navigation",
    [
        "📊 Overview & Revenue",
        "🤝 Bundle & Ad Recommender",
        "🔍 SEO & Catalog Auditor",
        "✍️ AI Title Rewriter",
        "🆕 Full Listing Generator",
        "🚨 COD Risk Alerts",
        "📦 Restock Forecaster",
        "📣 Ads & ROAS Tracker",
        "💰 COGS & Unit Economics",
        "🆕 Full Listing Generator",
        "🔥 Trending & 30%+ Margin Finder",
        "📤 Upload Daraz Reports",
    ],
)

st.sidebar.divider()
st.sidebar.caption(
    f"DB Rows — Orders: **{len(orders_df):,}** | Finance: **{len(finance_df):,}** | "
    f"Products: **{len(products_df):,}** | Ads: **{len(ads_df):,}**"
)

# ---------------------------------------------------------------------------
# PAGE 1: OVERVIEW & REVENUE
# ---------------------------------------------------------------------------
if page == "📊 Overview & Revenue":
    st.title("📊 Store Overview & Net Revenue")
    if orders_df.empty and finance_df.empty:
        st.info(
            "No data loaded yet. Go to **📤 Upload Daraz Reports** in the sidebar to import your 4 Daraz Excel files."
        )
    else:
        c1, c2, c3, c4 = st.columns(4)
        total_items = len(orders_df)
        delivered = (
            int(orders_df["status"].fillna("").str.lower().str.contains("deliver").sum())
            if not orders_df.empty
            else 0
        )
        delivery_pct = (delivered / total_items * 100) if total_items else 0.0
        net_payout = float(finance_df["amount_incl_tax"].sum()) if not finance_df.empty else 0.0
        total_vat = float(finance_df["vat_amount"].sum()) if not finance_df.empty else 0.0

        c1.metric("Total Order Items", f"{total_items:,}")
        c2.metric("Delivery Rate", f"{delivery_pct:.1f}%")
        c3.metric("Net Finance Payout (NPR)", f"{net_payout:,.2f}")
        c4.metric("Recorded VAT (NPR)", f"{total_vat:,.2f}")

        if not orders_df.empty:
            st.subheader("Monthly Order Trend")
            tmp = orders_df.copy()
            tmp["create_time"] = pd.to_datetime(tmp["create_time"], errors="coerce")
            tmp = tmp.dropna(subset=["create_time"])
            if not tmp.empty:
                tmp["month"] = tmp["create_time"].dt.to_period("M").astype(str)
                monthly = (
                    tmp.groupby("month")
                    .agg(
                        orders=("order_item_id", "count"),
                        gross_sales=("paid_price", "sum"),
                    )
                    .reset_index()
                )
                fig = px.bar(monthly, x="month", y="gross_sales", title="Monthly Gross Sales (NPR)")
                st.plotly_chart(fig, use_container_width=True)

            st.subheader("Order Status Breakdown")
            status_counts = orders_df["status"].value_counts().reset_index()
            status_counts.columns = ["Status", "Count"]
            fig2 = px.pie(status_counts, names="Status", values="Count", hole=0.45)
            st.plotly_chart(fig2, use_container_width=True)

        if not finance_df.empty:
            st.subheader("Daraz Fee & Payout Breakdown")
            fee_summary = (
                finance_df.groupby("fee_name")["amount_incl_tax"]
                .agg(["count", "sum"])
                .reset_index()
                .sort_values("sum", ascending=False)
            )
            fee_summary.columns = ["Fee Name", "Transactions", "Total (NPR)"]
            st.dataframe(fee_summary, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# PAGE 2: BUNDLE & AD RECOMMENDER
# ---------------------------------------------------------------------------
elif page == "🤝 Bundle & Ad Recommender":
    st.title("🤝 Bundle Discovery & SKU Ad Prioritizer")
    if orders_df.empty:
        st.info("Upload `orderRecord.xlsx` first.")
    else:
        t1, t2 = st.tabs(["Frequently Bought Together (Bundles)", "SKU Ad Prioritization Matrix"])
        with t1:
            min_pair = st.slider("Minimum times bought together", 2, 20, 3)
            bundles = find_frequently_bought_together(orders_df, min_pair_count=min_pair)
            if bundles.empty:
                st.warning("No pairs found at this threshold. Try lowering the slider.")
            else:
                st.dataframe(bundles, use_container_width=True, hide_index=True)
        with t2:
            min_ord = st.slider("Minimum orders per SKU", 3, 50, 5)
            matrix = build_sku_ad_priority(orders_df, min_orders=min_ord)
            st.dataframe(matrix, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# PAGE 3: SEO & CATALOG AUDITOR
# ---------------------------------------------------------------------------
elif page == "🔍 SEO & Catalog Auditor":
    st.title("🔍 Search Visibility & Catalog SEO Auditor")
    if products_df.empty:
        st.info("Upload `productList.xlsx` first.")
    else:
        audit_df, dup_df = audit_catalog_seo(products_df, orders_df)
        c1, c2, c3 = st.columns(3)
        c1.metric("Catalog Listings", len(audit_df))
        c2.metric("Avg SEO Score", f"{audit_df['seo_score'].mean():.1f} / 100")
        c3.metric("Need Fixes (<65)", int((audit_df["seo_score"] < 65).sum()))

        st.subheader("Listing Quality Scores (Lowest First)")
        st.dataframe(audit_df, use_container_width=True, hide_index=True)

        if not dup_df.empty:
            st.subheader("⚠️ Duplicate-Title SKUs (Search Ranking Cannibalization)")
            st.dataframe(dup_df, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# PAGE 4: AI TITLE REWRITER (GROQ DEFAULT + OPTIONAL GEMINI)
# ---------------------------------------------------------------------------
elif page == "✍️ AI Title Rewriter":
    st.title("✍️ Daraz AI Title Rewriter (Free Groq & Gemini)")
    if products_df.empty:
        st.info("Upload `productList.xlsx` first.")
    else:
        provider = st.radio(
            "AI Provider",
            ["Groq (Free — No Card Required)", "Gemini (Google AI Studio)"],
            horizontal=True,
        )

        col1, col2, col3 = st.columns([2, 1, 1])
        brand = col3.text_input("Optional Brand Prefix", "")

        if provider.startswith("Groq"):
            api_key = col1.text_input(
                "Groq API Key (gsk_...)",
                value=get_secret_or_env("GROQ_API_KEY"),
                type="password",
                help="Free key from console.groq.com — no credit card needed.",
            )
            model_choice = col2.selectbox(
                "Free Groq Model",
                ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"],
            )
        else:
            api_key = col1.text_input(
                "Gemini API Key",
                value=get_secret_or_env("GEMINI_API_KEY"),
                type="password",
            )
            available_models = ["gemini-3.8-flash", "gemini-helium", "gemini-3.5-flash-lite"]
            if api_key:
                try:
                    detected = list_available_gemini_models(api_key)
                    if detected:
                        available_models = detected
                except Exception as e:
                    st.warning(f"Could not auto-fetch Gemini models: {e}")
            model_choice = col2.selectbox("Available Model", available_models)

        audit_df = generate_title_suggestions(products_df, orders_df, brand=brand)
        only_needs_work = st.checkbox("Show only titles that need improvement", value=True)
        filtered_df = (
            audit_df[audit_df["status"] != "Good"] if only_needs_work else audit_df
        ).reset_index(drop=True)

        if filtered_df.empty:
            st.success("All titles look good! Uncheck the filter above to rewrite any title anyway.")
        else:
            max_rows = st.slider(
                "How many top products to rewrite in this run?",
                min_value=1,
                max_value=min(50, len(filtered_df)),
                value=min(15, len(filtered_df)),
            )

            st.subheader("Catalog Audit & Offline Quick-Clean Preview")
            st.dataframe(filtered_df.head(max_rows), use_container_width=True, hide_index=True)

            btn_label = (
                "✨ Rewrite Selected Titles with Groq"
                if provider.startswith("Groq")
                else "✨ Rewrite Selected Titles with Gemini"
            )
            if st.button(btn_label, type="primary"):
                if not api_key:
                    st.error("Please paste your API key above first.")
                else:
                    with st.spinner(f"Rewriting {max_rows} titles using {model_choice}..."):
                        try:
                            if provider.startswith("Groq"):
                                rewritten_df = rewrite_titles_with_groq(
                                    filtered_df.head(max_rows),
                                    api_key=api_key,
                                    brand=brand,
                                    model=model_choice,
                                )
                            else:
                                rewritten_df = rewrite_titles_with_gemini(
                                    filtered_df.head(max_rows),
                                    api_key=api_key,
                                    brand=brand,
                                    model=model_choice,
                                )
                            st.success("Titles rewritten successfully!")
                            st.dataframe(rewritten_df, use_container_width=True, hide_index=True)
                            st.download_button(
                                "⬇️ Download Rewritten Titles (CSV)",
                                data=rewritten_df.to_csv(index=False).encode("utf-8"),
                                file_name="daraz_rewritten_titles.csv",
                                mime="text/csv",
                            )
                        except Exception as e:
                            st.error(f"API error: {e}")

# ---------------------------------------------------------------------------
# PAGE 5: FULL LISTING GENERATOR (GROQ)
# ---------------------------------------------------------------------------
elif page == "🆕 Full Listing Generator":
    st.title("🆕 Daraz Full Product Listing Generator (Groq)")
    st.write(
        "Enter a rough product name and specs to generate every section required in Daraz Seller Center."
    )

    c1, c2 = st.columns([2, 1])
    groq_key = c1.text_input(
        "Groq API Key (gsk_...)",
        value=get_secret_or_env("GROQ_API_KEY"),
        type="password",
        key="listing_gen_key",
    )
    model_choice = c2.selectbox(
        "Free Groq Model",
        ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"],
        key="listing_gen_model",
    )

    with st.form("full_listing_form"):
        product_idea = st.text_input(
            "Product Name / Rough Idea *",
            placeholder="e.g., Stainless steel telescopic shower curtain rod 110-200cm no drill",
        )
        col_a, col_b, col_c = st.columns(3)
        brand_input = col_a.text_input("Brand (optional)", placeholder="Leave blank for No Brand")
        sku_input = col_b.text_input("Seller SKU (optional)", placeholder="e.g., SSROD-200")
        price_input = col_c.number_input("Price (NPR, optional)", min_value=0.0, value=0.0, step=50.0)
        key_specs = st.text_area(
            "Known Specs, Materials, Colors, Box Contents (optional)",
            placeholder="e.g., 304 stainless steel, silver, adjustable 110-200cm, rubber end caps, supports 15kg",
            height=90,
        )
        submitted = st.form_submit_button("🚀 Generate Full Daraz Listing", type="primary")

    if submitted:
        if not groq_key:
            st.error("Please enter your free Groq API key above.")
        elif not product_idea.strip():
            st.error("Please enter a Product Name or Rough Idea.")
        else:
            with st.spinner(f"Generating complete listing using {model_choice}..."):
                try:
                    data = generate_full_daraz_listing(
                        product_idea=product_idea.strip(),
                        api_key=groq_key,
                        brand=brand_input,
                        sku=sku_input,
                        price_npr=price_input,
                        key_specs=key_specs.strip(),
                        model=model_choice,
                    )
                    st.session_state["last_generated_listing"] = data
                    st.success("Complete Daraz listing generated!")
                except Exception as e:
                    st.error(f"Groq API error: {e}")

    if "last_generated_listing" in st.session_state:
        d = st.session_state["last_generated_listing"]
        st.divider()

        st.subheader("1. Basic Information")
        st.text_input("Product Title (English)", value=d.get("product_title_en", ""))
        st.caption(f"Length: {len(d.get('product_title_en', ''))} / 150 characters")
        st.text_input("Product Title (Nepali)", value=d.get("product_title_np", ""))
        c_cat, c_sku, c_br = st.columns(3)
        c_cat.text_input("Suggested Daraz Category", value=d.get("category_path", ""))
        c_sku.text_input("Seller SKU", value=d.get("seller_sku_suggestion", ""))
        c_br.text_input("Brand", value=d.get("brand", "No Brand"))

        st.subheader("2. Highlights (Bullet Points)")
        highlights_text = "\n".join(f"• {h}" for h in d.get("highlights", []))
        st.text_area("Copy into Highlights", value=highlights_text, height=130)

        st.subheader("3. Product Description")
        st.text_area("Copy into Description", value=d.get("product_description", ""), height=220)

        st.subheader("4. What's in the Box & Attributes")
        st.text_input("What's in the Box", value=d.get("whats_in_the_box", ""))
        attrs = d.get("attributes", {})
        if attrs:
            st.dataframe(
                pd.DataFrame([{"Attribute": k, "Value": v} for k, v in attrs.items()]),
                use_container_width=True,
                hide_index=True,
            )

        st.subheader("5. Shipping, Warranty & SEO Keywords")
        ship = d.get("shipping_estimate", {})
        sc1, sc2, sc3, sc4 = st.columns(4)
        sc1.metric("Weight (kg)", ship.get("package_weight_kg", "-"))
        sc2.metric("Length (cm)", ship.get("length_cm", "-"))
        sc3.metric("Width (cm)", ship.get("width_cm", "-"))
        sc4.metric("Height (cm)", ship.get("height_cm", "-"))
        st.write(
            f"**Warranty Type:** {d.get('warranty_type', 'No Warranty')}  |  "
            f"**Dangerous Goods:** {ship.get('dangerous_goods', 'None')}"
        )
        st.write("**SEO Keywords:** " + ", ".join(d.get("seo_keywords", [])))

        flat_row = {
            "Title_EN": d.get("product_title_en", ""),
            "Title_NP": d.get("product_title_np", ""),
            "Category": d.get("category_path", ""),
            "Seller_SKU": d.get("seller_sku_suggestion", ""),
            "Brand": d.get("brand", ""),
            "Highlights": " | ".join(d.get("highlights", [])),
            "Description": d.get("product_description", ""),
            "Whats_in_the_Box": d.get("whats_in_the_box", ""),
            "Weight_kg": ship.get("package_weight_kg", ""),
            "Length_cm": ship.get("length_cm", ""),
            "Width_cm": ship.get("width_cm", ""),
            "Height_cm": ship.get("height_cm", ""),
            "Warranty": d.get("warranty_type", ""),
            "SEO_Keywords": ", ".join(d.get("seo_keywords", [])),
        }
        st.download_button(
            "⬇️ Download Listing Package (CSV)",
            data=pd.DataFrame([flat_row]).to_csv(index=False).encode("utf-8"),
            file_name=f"daraz_listing_{flat_row['Seller_SKU'] or 'new'}.csv",
            mime="text/csv",
        )

elif page == "🔥 Trending & 30%+ Margin Finder":
    st.title("🔥 Trending Products & 30%+ Margin Finder")
    t1, t2 = st.tabs(["30%+ Margin Floor Calculator (Offline)", "AI Product Opportunity Researcher (Groq)"])

    with t1:
        st.write("Calculate the minimum Daraz Nepal selling price needed to keep your target net margin.")
        c1, c2, c3 = st.columns(3)
        cogs = c1.number_input("Wholesale COGS (NPR)", min_value=10.0, value=350.0, step=10.0)
        packaging = c2.number_input("Packaging & Dispatch Cost (NPR)", min_value=0.0, value=60.0, step=5.0)
        target_margin = c3.number_input("Target Net Margin (%)", min_value=5.0, max_value=70.0, value=30.0, step=1.0)

        c4, c5, c6, c7 = st.columns(4)
        comm_pct = c4.number_input("Daraz Commission (%)", min_value=0.0, max_value=30.0, value=12.0, step=0.5)
        pay_pct = c5.number_input("Payment Fee (%)", min_value=0.0, max_value=10.0, value=2.5, step=0.5)
        ret_pct = c6.number_input("Return Reserve (%)", min_value=0.0, max_value=25.0, value=6.0, step=0.5)
        ad_pct = c7.number_input("Ad Spend Reserve (%)", min_value=0.0, max_value=30.0, value=5.0, step=0.5)

        try:
            res = calculate_margin_floor(
                cogs_npr=cogs,
                packaging_npr=packaging,
                commission_pct=comm_pct,
                payment_fee_pct=pay_pct,
                return_reserve_pct=ret_pct,
                ad_spend_pct=ad_pct,
                target_margin_pct=target_margin,
            )
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Minimum Selling Price", f"NPR {res['recommended_price_npr']:,.0f}")
            m2.metric("Net Profit / Unit", f"NPR {res['net_profit_per_unit_npr']:,.0f}")
            m3.metric("Daraz Fees + Reserves", f"NPR {res['daraz_fees_npr'] + res['reserves_and_ads_npr']:,.0f}")
            m4.metric("Net Margin", f"{res['actual_net_margin_%']:.1f}%")
        except ValueError as e:
            st.error(str(e))

    with t2:
        st.write("Generate 6 lightweight, high-margin Daraz Nepal product opportunities using your free Groq key.")
        col1, col2 = st.columns([2, 1])
        groq_key = col1.text_input(
            "Groq API Key (gsk_...)",
            value=get_secret_or_env("GROQ_API_KEY"),
            type="password",
            key="opp_groq_key",
        )
        model_choice = col2.selectbox(
            "Free Groq Model",
            ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"],
            key="opp_groq_model",
        )
        niche = st.text_input("Target Niche / Category", value="Home & Kitchen Utility")
        nc1, nc2 = st.columns(2)
        max_cogs = nc1.number_input("Max Sourcing Cost / Unit (NPR)", min_value=50.0, value=500.0, step=50.0)
        min_margin = nc2.number_input("Min Net Margin Target (%)", min_value=15.0, value=30.0, step=1.0)

        if st.button("🔎 Find High-Margin Product Ideas", type="primary"):
            if not groq_key:
                st.error("Please paste your free Groq API key above.")
            else:
                with st.spinner(f"Researching {niche} opportunities with {model_choice}..."):
                    try:
                        ideas = research_trending_opportunities_with_groq(
                            niche=niche,
                            api_key=groq_key,
                            max_cogs_npr=max_cogs,
                            min_margin_pct=min_margin,
                            model=model_choice,
                        )
                        if ideas:
                            df_ideas = pd.DataFrame(ideas)
                            st.dataframe(df_ideas, use_container_width=True, hide_index=True)
                            st.download_button(
                                "⬇️ Download Product Ideas (CSV)",
                                data=df_ideas.to_csv(index=False).encode("utf-8"),
                                file_name="daraz_high_margin_ideas.csv",
                                mime="text/csv",
                            )
                        else:
                            st.warning("No ideas returned. Try broadening the niche.")
                    except Exception as e:
                        st.error(f"Groq API error: {e}")
# ---------------------------------------------------------------------------
# PAGE 6: COD RISK ALERTS
# ---------------------------------------------------------------------------
elif page == "🚨 COD Risk Alerts":
    st.title("🚨 City-Wise & SKU-Wise COD Risk Alerts")
    if orders_df.empty:
        st.info("Upload `orderRecord.xlsx` first.")
    else:
        min_ord = st.slider("Minimum COD orders to include", 5, 50, 10)
        city_risk, sku_risk = analyze_cod_risk(orders_df, min_orders=min_ord)
        t1, t2 = st.tabs(["By City", "By SKU"])
        with t1:
            st.dataframe(city_risk, use_container_width=True, hide_index=True)
        with t2:
            st.dataframe(sku_risk, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# PAGE 7: RESTOCK FORECASTER
# ---------------------------------------------------------------------------
elif page == "📦 Restock Forecaster":
    st.title("📦 Automatic Inventory Restock Forecaster")
    if orders_df.empty:
        st.info("Upload `orderRecord.xlsx` first.")
    else:
        c1, c2, c3 = st.columns(3)
        lookback = c1.number_input("Lookback Days", 30, 365, 90)
        lead_time = c2.number_input("Supplier Lead Time (Days)", 1, 60, 14)
        safety = c3.number_input("Safety Stock (Days)", 1, 30, 7)
        fc = forecast_restock(orders_df, lookback, lead_time, safety)
        st.dataframe(fc, use_container_width=True, hide_index=True)
        if not fc.empty:
            st.download_button(
                "⬇️ Download Restock Plan (CSV)",
                data=fc.to_csv(index=False).encode("utf-8"),
                file_name="daraz_restock_plan.csv",
                mime="text/csv",
            )

# ---------------------------------------------------------------------------
# PAGE 8: ADS & ROAS TRACKER
# ---------------------------------------------------------------------------
elif page == "📣 Ads & ROAS Tracker":
    st.title("📣 Sponsored Ads & ROAS Tracker")
    if ads_df.empty:
        st.info("Upload `advertisement.xlsx` first.")
    else:
        df = ads_df.sort_values("stat_date")
        total_spend = float(df["spend"].sum())
        total_rev = float(df["revenue"].sum())
        total_clicks = int(df["clicks"].sum())
        total_imp = int(df["impressions"].sum())
        roas = (total_rev / total_spend) if total_spend > 0 else 0.0
        ctr = (total_clicks / total_imp * 100) if total_imp > 0 else 0.0

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Spend (NPR)", f"{total_spend:,.2f}")
        c2.metric("Attributed Revenue (NPR)", f"{total_rev:,.2f}")
        c3.metric("Overall ROAS", f"{roas:.2f}x")
        c4.metric("Overall CTR", f"{ctr:.2f}%")

        fig = px.line(df, x="stat_date", y=["spend", "revenue"], markers=True, title="Daily Ad Spend vs Revenue")
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(df, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# PAGE 9: COGS & UNIT ECONOMICS
# ---------------------------------------------------------------------------
elif page == "💰 COGS & Unit Economics":
    st.title("💰 COGS & True Net Profit per SKU")
    if orders_df.empty:
        st.info("Upload `orderRecord.xlsx` first to populate your SKU list.")
    else:
        top_skus = (
            orders_df.groupby("seller_sku")
            .agg(
                product_name=("item_name", lambda s: s.mode().iloc[0] if not s.mode().empty else ""),
                total_orders=("order_item_id", "count"),
                avg_selling_price=("paid_price", "mean"),
            )
            .reset_index()
            .sort_values("total_orders", ascending=False)
        )
        merged = top_skus.merge(cogs_df, on="seller_sku", how="left")
        merged["cogs"] = merged["cogs"].fillna(0.0)
        merged["packaging_cost"] = merged["packaging_cost"].fillna(0.0)
        merged["notes"] = merged["notes"].fillna("")
        merged["avg_selling_price"] = merged["avg_selling_price"].round(2)

        st.write(
            "Edit wholesale cost (`cogs`) and `packaging_cost` below, then click **Save COGS to Database**."
        )
        edited = st.data_editor(
            merged,
            use_container_width=True,
            hide_index=True,
            disabled=["seller_sku", "product_name", "total_orders", "avg_selling_price"],
        )

        if st.button("💾 Save COGS to Database", type="primary"):
            session = get_session()
            try:
                for _, row in edited.iterrows():
                    session.merge(
                        SkuCost(
                            seller_sku=str(row["seller_sku"]),
                            cogs=float(row["cogs"] or 0.0),
                            packaging_cost=float(row["packaging_cost"] or 0.0),
                            notes=str(row["notes"] or ""),
                        )
                    )
                session.commit()
                st.cache_data.clear()
                st.success("COGS saved!")
            finally:
                session.close()

        priced = edited[edited["cogs"] > 0].copy()
        if not priced.empty:
            priced["est_daraz_fees_33pct"] = (priced["avg_selling_price"] * 0.334).round(2)
            priced["est_net_profit_per_unit"] = (
                priced["avg_selling_price"]
                - priced["est_daraz_fees_33pct"]
                - priced["cogs"]
                - priced["packaging_cost"]
            ).round(2)
            priced["net_margin_%"] = (
                priced["est_net_profit_per_unit"] / priced["avg_selling_price"].replace(0, 1) * 100
            ).round(1)
            st.subheader("Estimated Unit Economics (SKUs with COGS)")
            st.dataframe(
                priced[
                    [
                        "seller_sku",
                        "avg_selling_price",
                        "cogs",
                        "packaging_cost",
                        "est_daraz_fees_33pct",
                        "est_net_profit_per_unit",
                        "net_margin_%",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )

# ---------------------------------------------------------------------------
# PAGE 10: UPLOAD DARAZ REPORTS
# ---------------------------------------------------------------------------
elif page == "📤 Upload Daraz Reports":
    st.title("📤 Upload Weekly / Monthly Daraz Exports")
    st.write("All uploads automatically deduplicate and update your database—safe to re-upload anytime.")

    c1, c2 = st.columns(2)
    with c1:
        ord_file = st.file_uploader("1. Orders Report (`orderRecord.xlsx`)", type=["xlsx", "xls"])
        if ord_file and st.button("Import Orders", type="primary"):
            session = get_session()
            try:
                with st.spinner("Importing orders..."):
                    res = ingest_orders(ord_file, session)
                st.cache_data.clear()
                st.success(f"Orders imported: {res['inserted']:,} new, {res['updated']:,} updated.")
            except Exception as e:
                st.error(f"Order import error: {e}")
            finally:
                session.close()

        ad_file = st.file_uploader("3. Ads Report (`advertisement.xlsx`)", type=["xlsx", "xls"])
        if ad_file and st.button("Import Ads", type="primary"):
            session = get_session()
            try:
                with st.spinner("Importing ads..."):
                    res = ingest_ads(ad_file, session)
                st.cache_data.clear()
                st.success(f"Ads imported: {res['upserted']:,} daily rows saved.")
            except Exception as e:
                st.error(f"Ads import error: {e}")
            finally:
                session.close()

    with c2:
        fin_file = st.file_uploader("2. Finance Report (`finance.xlsx`)", type=["xlsx", "xls"])
        if fin_file and st.button("Import Finance", type="primary"):
            session = get_session()
            try:
                with st.spinner("Importing finance..."):
                    res = ingest_finance(fin_file, session)
                st.cache_data.clear()
                st.success(
                    f"Finance imported: {res['inserted']:,} new, {res['skipped_duplicates']:,} duplicates skipped."
                )
            except Exception as e:
                st.error(f"Finance import error: {e}")
            finally:
                session.close()

        prod_file = st.file_uploader("4. Product Catalog (`productList.xlsx`)", type=["xlsx", "xls"])
        if prod_file and st.button("Import Catalog", type="primary"):
            session = get_session()
            try:
                with st.spinner("Importing catalog..."):
                    res = ingest_products(prod_file, session)
                st.cache_data.clear()
                st.success(f"Catalog imported: {res['upserted']:,} products saved.")
            except Exception as e:
                st.error(f"Catalog import error: {e}")
            finally:
                session.close()