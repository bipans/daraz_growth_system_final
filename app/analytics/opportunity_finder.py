import json
import os
import re
from openai import OpenAI


def calculate_margin_floor(
    cogs_npr: float,
    packaging_npr: float = 50.0,
    commission_pct: float = 12.0,
    payment_fee_pct: float = 2.5,
    return_reserve_pct: float = 6.0,
    ad_spend_pct: float = 5.0,
    target_margin_pct: float = 30.0,
) -> dict:
    """
    Calculate the exact minimum Daraz Nepal selling price required to hit
    a target net profit margin after all variable platform deductions.
    """
    total_pct = (
        commission_pct + payment_fee_pct + return_reserve_pct + ad_spend_pct + target_margin_pct
    ) / 100.0
    fixed_cost = float(cogs_npr) + float(packaging_npr)

    if total_pct >= 0.95:
        raise ValueError("Combined fee percentages + target margin cannot reach 95% or higher.")

    floor_price = fixed_cost / (1.0 - total_pct)
    daraz_fees = floor_price * ((commission_pct + payment_fee_pct) / 100.0)
    reserves = floor_price * ((return_reserve_pct + ad_spend_pct) / 100.0)
    net_profit = floor_price - fixed_cost - daraz_fees - reserves

    return {
        "fixed_cost_npr": round(fixed_cost, 2),
        "recommended_price_npr": round(floor_price, 0),
        "daraz_fees_npr": round(daraz_fees, 2),
        "reserves_and_ads_npr": round(reserves, 2),
        "net_profit_per_unit_npr": round(net_profit, 2),
        "actual_net_margin_%": round((net_profit / floor_price) * 100, 1) if floor_price else 0.0,
    }


def research_trending_opportunities_with_groq(
    niche: str,
    api_key: str | None = None,
    max_cogs_npr: float = 500.0,
    min_margin_pct: float = 30.0,
    model: str = "openai/gpt-oss-120b",
) -> list[dict]:
    """
    Uses the free Groq API to propose high-margin, low-return product opportunities
    suited for Daraz Nepal buyers.
    """
    key = (api_key or os.getenv("GROQ_API_KEY") or "").strip()
    if not key:
        raise ValueError("Missing Groq API key. Paste your gsk_... key or set GROQ_API_KEY.")

    client = OpenAI(
        api_key=key,
        base_url="https://api.groq.com/openai/v1",
    )

    system_prompt = (
        "You are an e-commerce product researcher specializing in Daraz Nepal. "
        "Suggest practical, lightweight, low-return-rate trending product ideas that can achieve "
        f"at least {min_margin_pct}% net profit margin after Daraz commission (6-15%), payment fees (~2.5%), "
        "and Kathmandu packaging/courier costs.\n"
        "Return ONLY a JSON object with a single key 'products' containing an array of 6 objects with keys:\n"
        "- 'product_name'\n"
        "- 'est_cogs_npr' (number)\n"
        "- 'est_daraz_price_npr' (number)\n"
        "- 'est_net_margin_pct' (number)\n"
        "- 'return_risk' ('Low', 'Medium', or 'High')\n"
        "- 'bundle_idea' (short suggestion to lift AOV above NPR 600)\n"
        "- 'why_it_sells_in_nepal' (one short sentence)"
    )

    user_prompt = (
        f"Target Niche / Category: {niche}\n"
        f"Max Sourcing Cost (COGS) per unit: NPR {max_cogs_npr:,.0f}\n"
        f"Minimum Net Profit Margin Target: {min_margin_pct}%\n"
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
    data = json.loads(text)
    return data.get("products", []) if isinstance(data, dict) else data