import streamlit as st
import google.generativeai as genai
from PIL import Image
import io
import json
import os

# Page Configuration
st.set_page_config(page_title="AI Product Image-to-Title Optimizer", layout="wide")

st.markdown("## 📸 Daraz AI Image-to-Title Optimizer")
st.caption("Upload a product photo to automatically extract visual attributes and generate high-converting Daraz SEO titles.")

# Initialize Gemini Client
GEMINI_KEY = st.secrets.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY")
if not GEMINI_KEY:
    st.info("💡 To use Vision capabilities, please add `GEMINI_API_KEY` to your Streamlit Secrets or enter it below:")
    user_key = st.text_input("Enter Gemini API Key:", type="password")
    if user_key:
        GEMINI_KEY = user_key

if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)

# Two-column Layout
col1, col2 = st.columns([1, 2], gap="large")

with col1:
    st.subheader("📤 Upload Product Image")
    uploaded_file = st.file_uploader("Drag & drop product photo...", type=["jpg", "jpeg", "png", "webp"])
    
    if uploaded_file:
        img = Image.open(uploaded_file)
        st.image(img, caption="Product Preview", use_container_width=True)
        
        # Additional Context Options
        st.markdown("### 🎯 Optional Context")
        target_category = st.text_input("Target Category / Brand (Optional):", placeholder="e.g. Smart Watch, Men's Fashion, Kitchen")
        target_audience = st.selectbox("Target Audience:", ["General", "Men", "Women", "Kids", "Unisex", "Tech Enthusiasts", "Home/Kitchen"])
        
        analyze_btn = st.button("✨ Analyze & Generate Best Daraz SEO Titles", type="primary", use_container_width=True)

with col2:
    st.subheader("🏆 Optimized Daraz SEO Titles & Insights")
    
    if uploaded_file and analyze_btn:
        if not GEMINI_KEY:
            st.error("Please provide a Gemini API Key to use vision analysis.")
        else:
            with st.spinner("Analyzing image features and computing Daraz SEO keywords..."):
                try:
                    # Prepare image bytes for Gemini Vision
                    img_byte_arr = io.BytesIO()
                    img.save(img_byte_arr, format='JPEG')
                    img_bytes = img_byte_arr.getvalue()
                    
                    model = genai.GenerativeModel('gemini-2.5-flash')
                    
                    prompt = f"""
                    You are an expert e-commerce SEO copywriter specializing in South Asian marketplaces, specifically Daraz (Nepal, Pakistan, Bangladesh).
                    Analyze the uploaded product image and provide a JSON response.
                    Additional context: Category: {target_category or "Auto-detect"}, Target Audience: {target_audience}.

                    Extract the product details and craft the top 3 best-performing Daraz titles following strict Daraz SEO naming conventions:
                    [Brand/Keywords] + [Core Product Name] + [Key Specs/Model] + [Material/Size/Color] + [Unique Selling Proposition / Daraz Search Terms].
                    Max length for each title is 80-120 characters. Keep them natural, high-CTR, and non-spammy.

                    Return ONLY a JSON object formatted exactly as below with NO conversational preamble or markdown code blocks:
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
                        "Tip 2 on description & tags"
                      ]
                    }}
                    """

                    response = model.generate_content([
                        {'mime_type': 'image/jpeg', 'data': img_bytes},
                        prompt
                    ])
                    
                    # Clean up response to ensure clean JSON
                    raw_text = response.text.strip()
                    if raw_text.startswith("```"):
                        raw_text = raw_text.split("```")[1]
                        if raw_text.startswith("json"):
                            raw_text = raw_text[4:]
                    raw_text = raw_text.strip()
                    
                    data = json.loads(raw_text)
                    
                    # 1. Attributes Badges
                    st.markdown("#### 🔍 Extracted Product Attributes")
                    attr = data.get("product_attributes", {})
                    
                    cols_attr = st.columns(3)
                    cols_attr[0].metric("Type", attr.get("product_type", "N/A"))
                    cols_attr[1].metric("Category", attr.get("category", "N/A"))
                    cols_attr[2].metric("Color/Build", f"{attr.get('color', '')} | {attr.get('materials_or_build', '')}")
                    
                    st.markdown("**Key Identified Features:** " + ", ".join([f"`{f}`" for f in attr.get("key_features", [])]))
                    st.divider()
                    
                    # 2. Titles Displays
                    st.markdown("#### 🎯 Best Daraz SEO Titles")
                    for t in data.get("seo_titles", []):
                        with st.container(border=True):
                            st.caption(f"⭐ {t.get('type')} — SEO Score: **{t.get('seo_score')}/100**")
                            st.markdown(f"**`{t.get('title')}`**")
                            st.info(f"💡 *{t.get('why_it_works')}*", icon="📈")
                            st.button("📋 Copy Title", key=t.get('title'), on_click=lambda t=t.get('title'): st.toast(f"Copied: {t}"))
                    
                    st.divider()
                    
                    # 3. Daraz High-Volume Keywords & Strategy
                    st.markdown("#### 🔑 Recommended Search Keywords & Tags")
                    kw_badges = "  ".join([f"`{kw}`" for kw in data.get("high_volume_keywords", [])])
                    st.markdown(kw_badges)
                    
                    st.markdown("#### 💡 Daraz Ranking & Conversion Tips")
                    for tip in data.get("daraz_seller_tips", []):
                        st.markdown(f"- {tip}")
                        
                except Exception as e:
                    st.error(f"Error analyzing image: {e}")
                    st.info("Double-check your API key or try an image with clear lighting.")
    else:
        st.info("👈 Upload an image on the left and click 'Analyze' to generate titles.")