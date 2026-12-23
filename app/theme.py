import streamlit as st

def apply_theme():
    st.markdown("""
    <style>
    :root { color-scheme: dark; }
    html, body, [data-testid="stAppViewContainer"], .stApp {
        background: #030303 !important;
        color: #f7f0dc !important;
    }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stSidebar"] { display:none !important; }

    /* Desktop/laptop intentionally renders the app inside a centered phone-shaped canvas. */
    [data-testid="stMainBlockContainer"] {
        width: min(100% - 24px, 468px) !important;
        max-width: 468px !important;
        min-width: 0 !important;
        margin: 18px auto 36px !important;
        padding: 22px 15px 28px !important;
        border: 2px solid #a98229;
        border-radius: 34px;
        background: linear-gradient(180deg,#090806 0%,#020202 100%);
        box-shadow: 0 0 0 5px #161109, 0 0 26px #b1842533, inset 0 0 18px #9c741b18;
    }

    h1,h2,h3 { color:#f3cf70 !important; letter-spacing:.3px; }
    p, label, span { color:#f4efdf; }
    .brand-row { display:flex; align-items:center; justify-content:space-between; gap:8px; min-height:66px; }
    .brand-mark { color:#f5cc55; font-size:34px; line-height:1; text-shadow:0 0 14px #d69c2a; }
    .brand { color:#f7d36f; font-size:25px; font-weight:950; letter-spacing:1.4px; text-shadow:0 0 12px #d69c2a66; white-space:nowrap; }
    .subbrand { color:#d8d0bd; font-size:8px; letter-spacing:.55px; line-height:1.35; }
    .vryx { border:1px solid #a98229; border-radius:50%; padding:9px 5px; color:#ffdc80; font-weight:900; text-align:center; width:58px; min-width:58px; font-size:11px; box-shadow:0 0 12px #a9822944; }
    .vryx small { font-size:7px; }
    .gold-rule { height:1px; background:linear-gradient(90deg,transparent,#c99b35,transparent); margin:9px 0 13px; }
    .section-title { color:#f4cf6a; font-size:19px; font-weight:900; margin:13px 0 8px; }
    .panel-title { color:#f3cf70; font-size:15px; font-weight:900; border-bottom:1px solid #76591c; padding:5px 0 8px; margin:5px 0 9px; }
    .gold-card { background:linear-gradient(145deg,#17130a,#050505); border:1px solid #a98229; border-radius:14px; padding:12px; margin:6px 0 9px; min-height:75px; box-shadow:0 0 14px #8b681d22; }
    .card-heading { color:#f5d16e; font-size:14px; font-weight:900; margin-bottom:6px; }
    .card-copy { color:#f4efdf; font-size:12px; line-height:1.4; }
    div[data-testid="stMetric"] { background:linear-gradient(145deg,#17130a,#050505); border:1px solid #8b681d; padding:9px; border-radius:12px; min-width:0; }
    div[data-testid="stMetricLabel"] { font-size:10px; }
    div[data-testid="stMetricValue"] { color:#ffd76a; font-size:23px; }
    div[data-testid="stHorizontalBlock"] { gap:8px; }
    div[data-testid="stColumn"] { min-width:0; }

    /* Compact horizontal phone navigation. */
    div[role="radiogroup"] { display:flex; flex-wrap:nowrap; gap:4px; overflow-x:auto; padding:2px 0 8px; }
    div[role="radiogroup"] label { flex:0 0 auto; background:#090909; border:1px solid #8b681d; border-radius:12px; padding:6px 8px; font-size:10px; }
    div[role="radiogroup"] label:has(input:checked) { background:linear-gradient(145deg,#f4ce59,#c18a19); }
    div[role="radiogroup"] label:has(input:checked) * { color:#080600 !important; }

    /* Gold controls always use readable black text. */
    div.stButton > button, div.stButton > button *,
    [data-testid="stFormSubmitButton"] > button, [data-testid="stFormSubmitButton"] > button * {
        color:#080600 !important; -webkit-text-fill-color:#080600 !important;
        font-weight:950 !important; text-shadow:none !important;
    }
    div.stButton > button, [data-testid="stFormSubmitButton"] > button {
        border:1px solid #bd9130 !important; border-radius:12px !important;
        background:linear-gradient(145deg,#f4ce59,#c18a19) !important;
        min-height:42px; font-size:12px; box-shadow:0 2px 8px #0008;
        white-space:normal;
    }
    div.stButton > button:hover { background:linear-gradient(145deg,#ffe58a,#d9a52c) !important; border-color:#ffe39a !important; }
    [data-baseweb="select"] > div, [data-baseweb="input"] > div, [data-baseweb="textarea"] > div { background:#090909; border-color:#8b681d; }
    .small-note { color:#b9ae91; font-size:10px; }
    [data-testid="stAlert"] { padding:9px 11px; }
    [data-testid="stPlotlyChart"] { overflow:hidden; }
    @media (max-width: 520px) {
      [data-testid="stMainBlockContainer"] {
        width:100% !important; max-width:100% !important; margin:0 auto !important;
        border-radius:0; border-left:0; border-right:0; box-shadow:none;
        padding:15px 10px 25px !important;
      }
      .brand { font-size:23px; }
      .section-title { font-size:18px; }
    }
    </style>
    """, unsafe_allow_html=True)
