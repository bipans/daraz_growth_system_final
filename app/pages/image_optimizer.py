import streamlit as st
from groq import Groq
from PIL import Image
import base64
import io
import json
import os
import re

# Page Configuration
st.set_page_config(page_title="AI Product Image-to-Title Optimizer", layout="wide")

st.markdown("## 📸 Daraz AI Image-to-Title Optimizer (Groq Vision)")
st.caption("Upload a product photo to extract visual attributes and generate high-converting Daraz SEO titles using your free Groq API key.")

# Initialize Groq Client using existing Secret or Env Var
try:
    GROQ_KEY = st.secrets.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY")
except Exception:
    GROQ_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_KEY:
    st.info("💡 Add `GROQ_API_KEY` to your Streamlit Secrets or paste it below:")
    user_key = st.text_input("Enter Groq API Key:", type="password")
    if user_key:
        GROQ_KEY = user_key

# Current Groq Multimodal Vision Model
VISION_MODEL = "qwen/qwen3.8-27b"

def encode_image_to_base64(pil_img: Image.Image, max_size: int = 1024) -> str:
    """Resizes image slightly for faster upload and encodes it as base64 JPEG."""
    img_copy = pil_img.copy()
    if img_copy.mode in ("RGBA", "P"):
        img_copy = img_copy.convert("RGB")
    img_copy.thumbnail((max_size, max_size))
    buffer = io.BytesIO()
    img_copy.save(buffer, format="JPEG", quality=85)
    return base64.b64encode(buffer.getvalue()).decode("utf-8")

def parse_json_safely(raw_text: str) -> dict:
    """Strips markdown code fences and extracts the JSON object cleanly."""
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise

# Two-column Layout
col1, col2 = st.columns([1, 2], gap="large")

with col1:
    st.subheader("📤 Upload Product Image")
    uploaded_file = st.file_uploader("Drag & drop product photo...", type=["jpg", "jpeg", "png", "webp"])

    if uploaded_file:
        img = Image.open(uploaded_file)
        st.image(img, caption="Product Preview", use_container_width=True)

        st.markdown("### 🎯 Optional Context")
        target_category = st.text_input(
            "Target Category / Brand (Optional):",
            placeholder="e.g. Smart Watch, Men's Fashion, Kitchen"
        )
        target_audience = st.selectbox(
            "Target Audience:",
            ["General", "Men", "Women", "Kids", "Unisex", "Tech Enthusiasts", "Home/Kitchen"]
        )

        analyze_btn = st.button(
            "✨ Analyze & Generate Best Daraz SEO Titles",
            type="primary",
            use_container_width=True
        )

with col2:
    st.subheader("🏆 Optimized Daraz SEO Titles & Insights")

    if uploaded_file and analyze_btn:
        if not GROQ_KEY:
            st.error("Please provide your Groq API Key to run vision analysis.")
        else:
            with st.spinner("Analyzing image features with Groq Vision and generating Daraz SEO titles..."):
                try:
                    base64_image = encode_image_to_base64(img)
                    client = Groq(api_key=GROQ_KEY)

                    prompt = f"""
You are an expert e-commerce SEO copywriter specializing in Daraz (Nepal, Pakistan, Bangladesh).
Analyze the uploaded product image and return ONLY a valid JSON object with NO markdown fences and NO extra text.

Additional context:
- Category/Brand hint: {target_category or "Auto-detect"}
- Target Audience: {target_audience}

Rules for titles:
- Follow Daraz SEO format: [Brand/Keywords] + [Core Product Name] + [Key Specs/Model] + [Material/Size/Color] + [Search Terms].
- Keep each title between 80 and 120 characters.
- Do NOT use unescaped double quotes inside any string value.

Return this exact JSON structure:
{{
  "product_attributes": {{
    "category": "Extracted main category",
    "product_type": "Exact product name/type",
    "color": "Visible colors",
    "key_features": ["Feature 1", "Feature 2", "Feature 3"],
    "materials_or_build": "Build description"
  }},
  "seo_titles": [
    {{
      "type": "Recommended (Best Overall)",
      "title": "Optimized title string",
      "seo_score": 98,
      "why_it_works": "Why this title converts well on Daraz"
    }},
    {{
      "type": "Feature-Rich SEO",
      "title": "Optimized title string",
      "seo_score": 94,
      "why_it_works": "Why this title targets specific feature searches"
    }},
    {{
      "type": "High-Volume Search Terms",
      "title": "Optimized title string",
      "seo_score": 91,
      "why_it_works": "Short, punchy high-volume keyword focus"
    }}
  ],
  "high_volume_keywords": ["keyword1", "keyword2", "keyword3", "keyword4", "keyword5"],
  "daraz_seller_tips": [
    "Tip 1 on search terms",
    "Tip 2 on description and tags"
  ]
}}
"""

                    completion = client.chat.completions.create(
                        model=VISION_MODEL,
                        messages=[
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": prompt},
                                    {
                                        "type": "image_url",
                                        "image_url": {
                                            "url": f"data:image/jpeg;base64,{base64_image}"
                                        },
                                    },
                                ],
                            }
                        ],
                        temperature=0.2,
                        max_tokens=1024,
                    )

                    raw_text = completion.choices[0].message.content
                    data = parse_json_safely(raw_text)

                    # 1. Extracted Attributes
                    st.markdown("#### 🔍 Extracted Product Attributes")
                    attr = data.get("product_attributes", {})
                    cols_attr = st.columns(3)
                    cols_attr[0].metric("Type", attr.get("product_type", "N/A"))
                    cols_attr[1].metric("Category", attr.get("category", "N/A"))
                    cols_attr[2].metric(
                        "Color / Build",
                        f"{attr.get('color', '')} | {attr.get('materials_or_build', '')}"
                    )
                    st.markdown(
                        "**Key Identified Features:** "
                        + ", ".join([f"`{f}`" for f in attr.get("key_features", [])])
                    )
                    st.divider()

                    # 2. SEO Titles
                    st.markdown("#### 🎯 Best Daraz SEO Titles")
                    for idx, t in enumerate(data.get("seo_titles", [])):
                        with st.container(border=True):
                            st.caption(f"⭐ {t.get('type')} — SEO Score: **{t.get('seo_score')}/100**")
                            st.code(t.get("title", ""), language=None)
                            st.info(f"💡 *{t.get('why_it_works')}*", icon="📈")

                    st.divider()

                    # 3. Keywords & Tips
                    st.markdown("#### 🔑 Recommended Search Keywords & Tags")
                    st.markdown("  ".join([f"`{kw}`" for kw in data.get("high_volume_keywords", [])]))

                    st.markdown("#### 💡 Daraz Ranking & Conversion Tips")
                    for tip in data.get("daraz_seller_tips", []):
                        st.markdown(f"- {tip}")

                except Exception as e:
                    st.error(f"Error analyzing image: {e}")
                    st.info("Verify your `GROQ_API_KEY` is valid and try a clear product photo.")
    else:
        st.info("👈 Upload an image on the left and click 'Analyze' to generate titles.")