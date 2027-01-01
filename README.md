# Daraz Growth System (Groq Edition)

Complete 9-page Streamlit + SQLAlchemy + Plotly dashboard for Daraz sellers using the **free Groq API** (no credit card required), with optional Gemini support.

## Run Locally
```bash
pip3 install -r requirements.txt
export GROQ_API_KEY="gsk_your_free_groq_key"   # optional (or paste inside the UI)
streamlit run app/main.py
```

## Deploy Free on Streamlit Community Cloud
1. Push this folder to a **private** GitHub repo.
2. Open https://share.streamlit.io -> **Create app** -> Main file path: `app/main.py`.
3. In **App Settings -> Secrets**, add:
```toml
GROQ_API_KEY = "gsk_your_free_groq_key"
# Optional persistent cloud DB:
# DARAZ_DB_URL = "postgresql://user:password@host/dbname?sslmode=require"
```
4. Click **Deploy**, then upload your 4 Daraz Excel files in **Upload Daraz Reports**.
