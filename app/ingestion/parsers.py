import hashlib
from typing import BinaryIO
import pandas as pd
from sqlalchemy.orm import Session

from app.database import AdDailyStat, FinanceTransaction, OrderItem, ProductCatalog


def _find_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    lookup = {str(c).lower().strip(): c for c in df.columns}
    for cand in candidates:
        if cand.lower().strip() in lookup:
            return lookup[cand.lower().strip()]
    return None


def _to_float(val, default: float = 0.0) -> float:
    if pd.isna(val):
        return default
    if isinstance(val, str):
        val = val.replace(",", "").replace("%", "").replace("NPR", "").strip()
        if not val or val == "-":
            return default
    try:
        return float(val)
    except Exception:
        return default


def _to_int(val, default: int = 0) -> int:
    return int(round(_to_float(val, float(default))))


def _read_excel_sheet(file_obj: BinaryIO | str, preferred_sheets: list[str], header: int = 0) -> pd.DataFrame:
    xls = pd.ExcelFile(file_obj)
    target = xls.sheet_names[0]
    lower_map = {s.lower(): s for s in xls.sheet_names}
    for pref in preferred_sheets:
        if pref.lower() in lower_map:
            target = lower_map[pref.lower()]
            break
    return pd.read_excel(xls, sheet_name=target, header=header)


def ingest_orders(file_obj: BinaryIO | str, session: Session) -> dict:
    """Parse Daraz orderRecord.xlsx (sheet1), strip PII, and upsert by orderItemId."""
    df = _read_excel_sheet(file_obj, ["sheet1", "orders", "Sheet1"])

    id_col = _find_col(df, ["orderItemId", "order_item_id", "Order Item Id"])
    ord_col = _find_col(df, ["orderNumber", "order_number", "Order Number"])
    sku_col = _find_col(df, ["sellerSku", "seller_sku", "Seller SKU"])
    laz_col = _find_col(df, ["lazadaSku", "lazada_sku", "Lazada SKU"])
    name_col = _find_col(df, ["itemName", "item_name", "Product Name"])
    status_col = _find_col(df, ["status", "Order Status"])
    pay_col = _find_col(df, ["payMethod", "pay_method", "Payment Method"])
    city_col = _find_col(
        df,
        ["shippingCity", "billingCity", "shippingAddress3", "shippingAddress4", "shipping_city", "City", "shippingRegion"],
    )
    unit_col = _find_col(df, ["unitPrice", "unit_price", "Unit Price"])
    paid_col = _find_col(df, ["paidPrice", "paid_price", "Paid Price"])
    ship_col = _find_col(df, ["shippingFee", "shipping_fee", "Shipping Fee"])
    ctime_col = _find_col(df, ["createTime", "create_time", "Created at"])
    utime_col = _find_col(df, ["updateTime", "update_time", "Updated at"])

    if not id_col:
        raise ValueError(f"Could not find 'orderItemId' column. Found: {list(df.columns)[:15]}")

    existing_ids = {r[0] for r in session.query(OrderItem.order_item_id).all()}
    inserted, updated = 0, 0

    for _, row in df.iterrows():
        item_id = str(row[id_col]).strip() if pd.notna(row[id_col]) else ""
        if not item_id or item_id.lower() == "nan":
            continue

        ctime = pd.to_datetime(row[ctime_col], errors="coerce") if ctime_col else pd.NaT
        utime = pd.to_datetime(row[utime_col], errors="coerce") if utime_col else pd.NaT

        record = OrderItem(
            order_item_id=item_id,
            order_number=str(row[ord_col]).strip() if ord_col and pd.notna(row[ord_col]) else "",
            seller_sku=str(row[sku_col]).strip() if sku_col and pd.notna(row[sku_col]) else "UNKNOWN",
            lazada_sku=str(row[laz_col]).strip() if laz_col and pd.notna(row[laz_col]) else "",
            item_name=str(row[name_col]).strip() if name_col and pd.notna(row[name_col]) else "",
            status=str(row[status_col]).strip() if status_col and pd.notna(row[status_col]) else "Unknown",
            pay_method=str(row[pay_col]).strip() if pay_col and pd.notna(row[pay_col]) else "Unknown",
            shipping_city=str(row[city_col]).strip() if city_col and pd.notna(row[city_col]) else "Unknown",
            unit_price=_to_float(row[unit_col]) if unit_col else 0.0,
            paid_price=_to_float(row[paid_col]) if paid_col else 0.0,
            shipping_fee=_to_float(row[ship_col]) if ship_col else 0.0,
            create_time=ctime.to_pydatetime() if pd.notna(ctime) else None,
            update_time=utime.to_pydatetime() if pd.notna(utime) else None,
        )
        session.merge(record)
        if item_id in existing_ids:
            updated += 1
        else:
            inserted += 1
            existing_ids.add(item_id)

    session.commit()
    return {"inserted": inserted, "updated": updated, "total_rows": len(df)}


def ingest_finance(file_obj: BinaryIO | str, session: Session) -> dict:
    """Parse Daraz finance.xlsx (Income Overview, auto-detecting header row)."""
    raw = _read_excel_sheet(file_obj, ["Income Overview", "Sheet1"], header=None)

    header_row = 0
    for idx in range(min(10, len(raw))):
        row_vals = [str(v).strip().lower() for v in raw.iloc[idx].tolist()]
        if "fee name" in row_vals or "statement period" in row_vals:
            header_row = idx
            break

    df = raw.iloc[header_row + 1 :].copy()
    df.columns = [str(c).strip() for c in raw.iloc[header_row].tolist()]
    df = df.dropna(how="all")

    period_col = _find_col(df, ["Statement Period"])
    stmt_col = _find_col(df, ["Statement Number"])
    date_col = _find_col(df, ["Transaction Date"])
    fee_col = _find_col(df, ["Fee Name"])
    amt_col = _find_col(df, ["Est Release Amount(Include Tax)", "Amount", "Amount(Include Tax)"])
    vat_col = _find_col(df, ["VAT Amount"])
    rel_col = _find_col(df, ["Release Status"])
    ord_col = _find_col(df, ["Order Number"])
    line_col = _find_col(df, ["Order Line ID"])
    sku_col = _find_col(df, ["Seller SKU"])
    status_col = _find_col(df, ["Order Status"])
    prod_col = _find_col(df, ["Product Name"])

    if not fee_col or not amt_col:
        raise ValueError(f"Could not detect Daraz finance headers. Found: {list(df.columns)[:12]}")

    existing_hashes = {r[0] for r in session.query(FinanceTransaction.tx_hash).all()}
    inserted, skipped = 0, 0

    for _, row in df.iterrows():
        fee_name = str(row[fee_col]).strip() if pd.notna(row[fee_col]) else ""
        if not fee_name or fee_name.lower() == "nan":
            continue

        tx_date = pd.to_datetime(row[date_col], errors="coerce") if date_col else pd.NaT
        order_num = str(row[ord_col]).strip() if ord_col and pd.notna(row[ord_col]) else ""
        line_id = str(row[line_col]).strip() if line_col and pd.notna(row[line_col]) else ""
        stmt_num = str(row[stmt_col]).strip() if stmt_col and pd.notna(row[stmt_col]) else ""
        amount = _to_float(row[amt_col])

        key_str = f"{stmt_num}|{tx_date}|{order_num}|{line_id}|{fee_name}|{amount:.4f}"
        tx_hash = hashlib.md5(key_str.encode("utf-8")).hexdigest()

        if tx_hash in existing_hashes:
            skipped += 1
            continue

        rec = FinanceTransaction(
            tx_hash=tx_hash,
            statement_period=str(row[period_col]).strip() if period_col and pd.notna(row[period_col]) else "",
            statement_number=stmt_num,
            transaction_date=tx_date.date() if pd.notna(tx_date) else None,
            fee_name=fee_name,
            amount_incl_tax=amount,
            vat_amount=_to_float(row[vat_col]) if vat_col else 0.0,
            release_status=str(row[rel_col]).strip() if rel_col and pd.notna(row[rel_col]) else "",
            order_number=order_num,
            order_line_id=line_id,
            seller_sku=str(row[sku_col]).strip() if sku_col and pd.notna(row[sku_col]) else "",
            order_status=str(row[status_col]).strip() if status_col and pd.notna(row[status_col]) else "",
            product_name=str(row[prod_col]).strip() if prod_col and pd.notna(row[prod_col]) else "",
        )
        session.merge(rec)
        existing_hashes.add(tx_hash)
        inserted += 1

    session.commit()
    return {"inserted": inserted, "skipped_duplicates": skipped, "total_rows": len(df)}


def ingest_ads(file_obj: BinaryIO | str, session: Session) -> dict:
    """Parse Daraz advertisement.xlsx (Sheet0) and upsert daily ad stats by Date."""
    df = _read_excel_sheet(file_obj, ["Sheet0", "Sheet1"])

    date_col = _find_col(df, ["Date", "Stat Date"])
    if not date_col:
        raise ValueError(f"Could not find 'Date' column in ads file. Found: {list(df.columns)}")

    spend_col = _find_col(df, ["Spend", "Ad Spend"])
    rev_col = _find_col(df, ["Revenue", "Direct Guided GMV", "GMV"])
    ord_col = _find_col(df, ["Orders", "Direct Orders"])
    roas_col = _find_col(df, ["ROAS"])
    imp_col = _find_col(df, ["Impression", "Impressions"])
    clk_col = _find_col(df, ["Clicks", "Click"])
    unit_col = _find_col(df, ["Units Sold", "Direct Units Sold"])
    atc_col = _find_col(df, ["Add To Cart Units", "Direct Add To Cart Units"])
    ctr_col = _find_col(df, ["CTR"])
    cpc_col = _find_col(df, ["CPC"])
    cvr_col = _find_col(df, ["CVR"])

    upserted = 0
    for _, row in df.iterrows():
        dt = pd.to_datetime(row[date_col], errors="coerce")
        if pd.isna(dt):
            continue

        rec = AdDailyStat(
            stat_date=dt.date(),
            spend=_to_float(row[spend_col]) if spend_col else 0.0,
            revenue=_to_float(row[rev_col]) if rev_col else 0.0,
            orders=_to_int(row[ord_col]) if ord_col else 0,
            roas=_to_float(row[roas_col]) if roas_col else 0.0,
            impressions=_to_int(row[imp_col]) if imp_col else 0,
            clicks=_to_int(row[clk_col]) if clk_col else 0,
            units_sold=_to_int(row[unit_col]) if unit_col else 0,
            add_to_cart=_to_int(row[atc_col]) if atc_col else 0,
            ctr=_to_float(row[ctr_col]) if ctr_col else 0.0,
            cpc=_to_float(row[cpc_col]) if cpc_col else 0.0,
            cvr=_to_float(row[cvr_col]) if cvr_col else 0.0,
        )
        session.merge(rec)
        upserted += 1

    session.commit()
    return {"upserted": upserted, "total_rows": len(df)}


def ingest_products(file_obj: BinaryIO | str, session: Session) -> dict:
    """Parse Daraz productList.xlsx (template sheet) and upsert catalog records."""
    df = _read_excel_sheet(file_obj, ["template", "Sheet1"])

    pid_col = _find_col(df, ["Product ID", "product_id"])
    sku_col = _find_col(df, ["Seller SKU", "SellerSKU", "sellerSku", "seller_sku", "SKU"])
    cat_col = _find_col(df, ["catId", "Category", "Primary Category"])
    en_col = _find_col(df, ["Product Name(English)", "Product Name", "Name", "originalLocalName"])
    np_col = _find_col(df, ["*Product Name(Nepali) look function", "Product Name(Nepali)"])
    wbg_col = _find_col(df, ["White Background Image"])
    desc_col = _find_col(df, ["Long Description", "Description", "Main Description"])
    hl_col = _find_col(df, ["Highlights", "Short Description", "Key Features"])
    price_col = _find_col(df, ["Price", "Special Price", "price"])
    stock_col = _find_col(df, ["Quantity", "Stock", "Available Stock"])

    img_cols = [c for c in df.columns if "product images" in str(c).lower()]

    upserted = 0
    for _, row in df.iterrows():
        pid = str(row[pid_col]).strip() if pid_col and pd.notna(row[pid_col]) else ""
        if pid.lower() in {"", "nan", "product id", "required"}:
            continue

        sku = str(row[sku_col]).strip() if sku_col and pd.notna(row[sku_col]) else pid
        en_name = str(row[en_col]).strip() if en_col and pd.notna(row[en_col]) else ""
        np_name = str(row[np_col]).strip() if np_col and pd.notna(row[np_col]) else ""
        final_name = en_name or np_name
        if not final_name:
            continue

        img_count = sum(
            1 for c in img_cols if pd.notna(row[c]) and str(row[c]).strip() not in {"", "nan"}
        )
        has_wbg = int(
            bool(wbg_col and pd.notna(row[wbg_col]) and str(row[wbg_col]).strip() not in {"", "nan"})
        )
        has_desc = int(
            bool(desc_col and pd.notna(row[desc_col]) and len(str(row[desc_col]).strip()) > 20)
        )
        has_hl = int(
            bool(hl_col and pd.notna(row[hl_col]) and len(str(row[hl_col]).strip()) > 10)
        )

        product_key = f"{pid}__{sku}" if sku != pid else pid
        rec = ProductCatalog(
            product_key=product_key,
            product_id=pid,
            seller_sku=sku,
            category_id=str(row[cat_col]).strip() if cat_col and pd.notna(row[cat_col]) else "",
            product_name=final_name,
            nepali_name=np_name,
            image_count=img_count,
            has_white_bg=has_wbg,
            has_description=has_desc,
            has_highlights=has_hl,
            price=_to_float(row[price_col]) if price_col else 0.0,
            stock=_to_int(row[stock_col]) if stock_col else 0,
        )
        session.merge(rec)
        upserted += 1

    session.commit()
    return {"upserted": upserted, "total_rows": len(df)}
