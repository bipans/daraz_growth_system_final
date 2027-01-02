import json
import os
import re
from openai import OpenAI


def generate_full_daraz_listing(
    product_idea: str,
    api_key: str | None = None,
    brand: str = "",
    sku: str = "",
    price_npr: float = 0.0,
    key_specs: str = "",
    model: str = "openai/gpt-oss-120b",
) -> dict:
    """
    Generates a complete Daraz Nepal product listing package using the free Groq API.
    Returns a dictionary containing every field required in Daraz Seller Center.
    """
    key = (api_key or os.getenv("GROQ_API_KEY") or "").strip()
    if not key:
        raise ValueError("Missing Groq API key. Paste your gsk_... key or set GROQ_API_KEY.")

    client = OpenAI(
        api_key=key,
        base_url="https://api.groq.com/openai/v1",
    )

    brand_instruction = (
        f"Use '{brand.strip()}' as the Brand."
        if brand.strip()
        else "Use 'No Brand' unless a real brand is explicitly stated in the input."
    )

    system_prompt = (
        "You are an expert e-commerce catalog manager for Daraz Nepal. "
        "Generate a complete, copy-paste-ready Daraz Seller Center product listing.\n"
        "Strict Rules:\n"
        "1. Title (English): [Brand if given] + [Product Type] + [Key Material/Feature] + [Size/Color/Pack] + [Use Case]. "
        "Length MUST be between 75 and 145 characters (strictly <= 150). No fluff ('Best Quality', '100% Original', ALL CAPS).\n"
        "2. Highlights: 4 to 5 concise bullet points focusing on material, durability, size, and buyer benefit.\n"
        "3. Description: Clear, structured product description with short intro, key benefits, specifications, and care/usage note.\n"
        "4. Category: Provide the closest realistic Daraz category hierarchy (e.g., 'Home & Living > Bath > Bathroom Accessories').\n"
        "5. Never invent false certifications or fake warranties. Default warranty to 'No Warranty' or 'Seller Warranty (7 Days Checking)' if unspecified.\n"
        f"6. {brand_instruction}\n"
        "7. Return ONLY a valid JSON object with these exact keys:\n"
        "{\n"
        '  "product_title_en": "string",\n'
        '  "product_title_np": "string (short Nepali translation/summary)",\n'
        '  "category_path": "string",\n'
        '  "seller_sku_suggestion": "string",\n'
        '  "brand": "string",\n'
        '  "highlights": ["bullet 1", "bullet 2", "bullet 3", "bullet 4"],\n'
        '  "product_description": "string (clean multi-paragraph text with bullet specs)",\n'
        '  "whats_in_the_box": "string (e.g., 1 x Item Name, 1 x Manual)",\n'
        '  "attributes": {"Material": "...", "Color": "...", "Dimensions/Size": "...", "Use Case": "..."},\n'
        '  "shipping_estimate": {"package_weight_kg": 0.5, "length_cm": 20, "width_cm": 15, "height_cm": 8, "dangerous_goods": "None"},\n'
        '  "warranty_type": "string",\n'
        '  "seo_keywords": ["keyword 1", "keyword 2", "keyword 3", "keyword 4", "keyword 5"]\n'
        "}"
    )

    user_prompt = (
        f"Product Idea / Rough Name: {product_idea}\n"
        f"Preferred SKU: {sku or 'Auto-suggest'}\n"
        f"Target Price (NPR): {price_npr if price_npr > 0 else 'Not specified'}\n"
        f"Known Specs / Notes: {key_specs or 'None provided — infer realistic standard specs conservatively'}\n"
    )

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
    )

    text = (response.choices[0].message.content or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
    return json.loads(text)