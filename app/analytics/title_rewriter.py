import json
import os
import re
import pandas as pd
from openai import OpenAI


def _find_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    lookup = {c.lower().strip(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in lookup:
            return lookup[cand.lower()]
    return None


def _offline_clean_title(title: str, brand: str = "") -> str:
    """Fast local rule-based Daraz title cleanup (works 100% offline, $0)."""
    fluff = [
        r"\bbest quality\b",
        r"\b100%\s*original\b",
        r"\bhigh quality\b",
        r"\bhot sale\b",
        r"\bcheap\b",
        r"\bnew arrival\b",
        r"[!★☆🔥✅]+",
    ]
    cleaned = title
    for pattern in fluff:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    words = cleaned.split()
    seen = set()
    deduped = []
    for w in words:
        key = re.sub(r"[^a-z0-9]", "", w.lower())
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        deduped.append(w)

    cleaned = " ".join(deduped).strip(" ,-|")
    if brand.strip() and not cleaned.lower().startswith(brand.strip().lower()):
        cleaned = f"{brand.strip()} {cleaned}"
    return cleaned[:150]


def generate_title_suggestions(
    products_df: pd.DataFrame,
    orders_df: pd.DataFrame | None = None,
    brand: str = "",
) -> pd.DataFrame:
    """Offline audit + rule-based quick suggestion for every catalog listing."""
    if products_df.empty:
        return pd.DataFrame()

    sku_col = _find_col(products_df, ["seller_sku", "Seller SKU", "sku"])
    name_col = _find_col(products_df, ["product_name", "name", "Product Name", "title"])
    cat_col = _find_col(products_df, ["category_id", "category", "catId"])

    if not name_col:
        raise ValueError(f"Could not find a product title column in: {list(products_df.columns)}")

    rows = []
    for _, row in products_df.iterrows():
        sku = str(row[sku_col]).strip() if sku_col and pd.notna(row[sku_col]) else "N/A"
        title = str(row[name_col]).strip() if pd.notna(row[name_col]) else ""
        category = str(row[cat_col]).strip() if cat_col and pd.notna(row[cat_col]) else ""
        length = len(title)

        if length < 50:
            status = "Too Short — Needs Keywords"
        elif length > 150:
            status = "Too Long — Trim Fluff"
        elif len(set(title.lower().split())) < max(4, len(title.split()) * 0.7):
            status = "Can Be Improved — Repetitive"
        else:
            status = "Good"

        rows.append(
            {
                "seller_sku": sku,
                "category": category,
                "current_title": title,
                "char_count": length,
                "status": status,
                "offline_clean_title": _offline_clean_title(title, brand=brand),
            }
        )

    result = pd.DataFrame(rows).drop_duplicates(subset=["seller_sku", "current_title"])

    if orders_df is not None and not orders_df.empty:
        ord_sku_col = _find_col(orders_df, ["seller_sku", "Seller SKU", "sku"])
        if ord_sku_col:
            counts = orders_df[ord_sku_col].astype(str).str.strip().value_counts()
            result["total_orders"] = result["seller_sku"].map(counts).fillna(0).astype(int)
            result = result.sort_values(by=["total_orders", "char_count"], ascending=[False, True])

    return result.reset_index(drop=True)


def _build_system_prompt(brand: str, groq_mode: bool = False) -> str:
    brand_rule = (
        f"Start every title with the brand '{brand.strip()}'."
        if brand.strip()
        else "Do NOT invent a brand name; keep unbranded products unbranded."
    )
    fmt_rule = (
        "6. Return ONLY a JSON object with a single key 'items' containing an array of objects: "
        "[{'seller_sku': '...', 'rewritten_title': '...', 'reason': '...'}]."
        if groq_mode
        else "6. Return ONLY a JSON array of objects with keys: 'seller_sku', 'rewritten_title', 'reason'."
    )
    return (
        "You are an e-commerce SEO specialist for Daraz Nepal. "
        "Rewrite each product title to maximize Daraz search visibility and click-through rate.\n"
        "Rules:\n"
        "1. Structure: [Brand if given] + [Main Product Type] + [Key Material/Feature] + [Size/Color/Pack] + [Use Case].\n"
        "2. Keep each title between 75 and 145 characters (strictly <= 150 characters).\n"
        "3. Remove promotional fluff ('Best Quality', '100% Original', 'Cheap', 'Hot Sale', ALL CAPS).\n"
        "4. Preserve exact specs (dimensions, colors, materials, pack counts) from the original title.\n"
        f"5. {brand_rule}\n"
        f"{fmt_rule}"
    )


def rewrite_titles_with_groq(
    items_df: pd.DataFrame,
    api_key: str | None = None,
    brand: str = "",
    model: str = "openai/gpt-oss-120b",
    batch_size: int = 15,
) -> pd.DataFrame:
    """Rewrites product titles in batches using the free Groq API (no card required)."""
    key = (api_key or os.getenv("GROQ_API_KEY") or "").strip()
    if not key:
        raise ValueError("Missing Groq API key. Paste your gsk_... key in the UI or set GROQ_API_KEY.")

    client = OpenAI(
        api_key=key,
        base_url="https://api.groq.com/openai/v1",
    )
    system_prompt = _build_system_prompt(brand=brand, groq_mode=True)

    rewritten_map: dict[str, dict] = {}
    records = items_df[["seller_sku", "category", "current_title"]].to_dict(orient="records")

    for i in range(0, len(records), batch_size):
        batch = records[i : i + batch_size]
        user_payload = json.dumps(batch, ensure_ascii=False)

        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Rewrite these Daraz product titles:\n{user_payload}"},
            ],
            response_format={"type": "json_object"},
        )

        text = (response.choices[0].message.content or "").strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
        data = json.loads(text)
        parsed = data.get("items", data) if isinstance(data, dict) else data

        for entry in parsed:
            sku = str(entry.get("seller_sku", "")).strip()
            new_title = str(entry.get("rewritten_title", "")).strip()[:150]
            reason = str(entry.get("reason", "")).strip()
            rewritten_map[sku] = {"rewritten_title": new_title, "reason": reason}

    out = items_df.copy()
    out["rewritten_title"] = out["seller_sku"].map(
        lambda s: rewritten_map.get(s, {}).get("rewritten_title", "")
    )
    out["new_char_count"] = out["rewritten_title"].str.len()
    out["seo_notes"] = out["seller_sku"].map(
        lambda s: rewritten_map.get(s, {}).get("reason", "")
    )
    return out


def list_available_gemini_models(api_key: str) -> list[str]:
    """Fetch exact Gemini models enabled for this API key."""
    from google import genai

    client = genai.Client(api_key=api_key.strip())
    available = []
    for m in client.models.list():
        actions = (
            getattr(m, "supported_actions", None)
            or getattr(m, "supported_generation_methods", None)
            or []
        )
        name = (m.name or "").replace("models/", "")
        if "generateContent" in actions and "gemini" in name.lower():
            if any(skip in name.lower() for skip in ["tts", "image", "embed", "live", "transcribe"]):
                continue
            available.append(name)
    return sorted(available)


def rewrite_titles_with_gemini(
    items_df: pd.DataFrame,
    api_key: str | None = None,
    brand: str = "",
    model: str = "gemini-3.8-flash",
    batch_size: int = 15,
) -> pd.DataFrame:
    """Optional Gemini API fallback."""
    from google import genai
    from google.genai import types

    key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        raise ValueError("Missing Gemini API key.")

    client = genai.Client(api_key=key)
    system_prompt = _build_system_prompt(brand=brand, groq_mode=False)
    rewritten_map: dict[str, dict] = {}
    records = items_df[["seller_sku", "category", "current_title"]].to_dict(orient="records")

    for i in range(0, len(records), batch_size):
        batch = records[i : i + batch_size]
        user_payload = json.dumps(batch, ensure_ascii=False)
        response = client.models.generate_content(
            model=model,
            contents=f"Rewrite these Daraz product titles:\n{user_payload}",
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
            ),
        )
        text = (response.text or "").strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
        parsed = json.loads(text)
        for entry in parsed:
            sku = str(entry.get("seller_sku", "")).strip()
            new_title = str(entry.get("rewritten_title", "")).strip()[:150]
            reason = str(entry.get("reason", "")).strip()
            rewritten_map[sku] = {"rewritten_title": new_title, "reason": reason}

    out = items_df.copy()
    out["rewritten_title"] = out["seller_sku"].map(
        lambda s: rewritten_map.get(s, {}).get("rewritten_title", "")
    )
    out["new_char_count"] = out["rewritten_title"].str.len()
    out["seo_notes"] = out["seller_sku"].map(
        lambda s: rewritten_map.get(s, {}).get("reason", "")
    )
    return out
