import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import json, os
from reportlab.platypus import SimpleDocTemplate, Paragraph
from reportlab.lib.styles import getSampleStyleSheet

st.set_page_config(page_title="AI Analytics Co-Pilot", layout="wide")

# ---------------- UI ----------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600&display=swap');
html, body, [class*='css'] { font-family: 'Inter', sans-serif; }
.main { background: linear-gradient(135deg,#0b1220,#020617); color:#e5e7eb; }
h1,h2,h3 { font-weight:600; }
.block-container { padding-top:2rem; }
</style>
""", unsafe_allow_html=True)

st.title("AI Analytics Co-Pilot")
st.caption("Enterprise Decision Intelligence Platform")

# ---------------- HELPERS ----------------
def detect_schema(df):
    date_cols, num_cols = [], []

    for col in df.columns:
        try:
            series = df[col]

            # Already datetime
            if pd.api.types.is_datetime64_any_dtype(series):
                date_cols.append(col)
                continue

            # Try numeric safely
            cleaned = series.astype(str).str.replace(",", "", regex=False)
            numeric = pd.to_numeric(cleaned, errors="coerce")
            if numeric.notna().sum() > len(df) * 0.5:
                num_cols.append(col)

            # Try datetime safely (FIXED)
            parsed = pd.to_datetime(series, errors="coerce")
            if parsed.notna().sum() > len(df) * 0.5:
                date_cols.append(col)

        except Exception:
            continue

    return list(set(date_cols)), list(set(num_cols))


def ensure_datetime(series):
    s = pd.to_datetime(series, errors="coerce")

    if s.notna().sum() < 2:
        raise ValueError("Not enough valid datetime points to model a trend.")

    return s


def robust_forecast(series):
    y = series.values.astype("float64")

    if len(y) < 3:
        base = float(np.nanmean(y))
        sigma = float(np.nanstd(y)) if len(y) > 1 else 0.0
        return base, base - 1.96 * sigma, base + 1.96 * sigma

    x = np.arange(len(y), dtype="float64")
    X = np.column_stack([x, np.ones(len(x))])

    try:
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        m, c = coef
        base = m * (len(y)) + c
        resid = y - (m * x + c)
        sigma = float(np.nanstd(resid))
    except Exception:
        base = float(np.nanmean(y))
        sigma = float(np.nanstd(y))

    return base, base - 1.96 * sigma, base + 1.96 * sigma


def insights(last, base, best, worst):
    return [
        f"Latest period closed at {int(last):,}, forming the planning baseline.",
        f"Base forecast centers around {int(base):,} assuming trend continuity.",
        f"Upside scenario suggests potential to reach ~{int(best):,} with strong execution.",
        f"Downside scenario indicates possible decline toward ~{int(worst):,} under adverse conditions.",
        "Forecast outputs are intentionally presented as ranges to reflect uncertainty.",
        "Management actions should prioritize downside protection and volatility reduction."
    ]


def export_pdf(ins):
    os.makedirs("exports", exist_ok=True)
    path = "exports/executive_summary.pdf"
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(path)
    doc.build([Paragraph(i, styles["Normal"]) for i in ins])
    return path


def save_memory(ins):
    os.makedirs("memory", exist_ok=True)
    path = "memory/insights.json"

    if os.path.exists(path):
        with open(path, "r") as f:
            data = json.load(f)
    else:
        data = []

    data.append(ins)

    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# ---------------- SIDEBAR ----------------
view = st.sidebar.radio("View", ["Executive", "Analyst"])
llm_on = st.sidebar.toggle("Enable LLM (Future)", False)

uploaded = st.file_uploader("Upload CSV", type=["csv"])

if not uploaded:
    st.info("Upload a CSV file to begin.")
    st.stop()

# Read safely
df = pd.read_csv(uploaded)

# Clean column names
df.columns = df.columns.astype(str)

date_cols, num_cols = detect_schema(df)

st.expander("Detected schema").write({
    "date_candidates": date_cols,
    "numeric_candidates": num_cols
})

date_col = st.selectbox("Date column", date_cols if date_cols else df.columns)
metric = st.selectbox("Metric column", num_cols if num_cols else df.columns)

# Convert date safely
try:
    df[date_col] = ensure_datetime(df[date_col])
except Exception as e:
    st.error(str(e))
    st.stop()

# Clean numeric safely
df[metric] = df[metric].astype(str).str.replace(",", "", regex=False)
df[metric] = pd.to_numeric(df[metric], errors="coerce")

df = df.dropna(subset=[date_col, metric])

if df.empty:
    st.error("No valid rows remain after cleaning.")
    st.stop()

# Time aggregation
df["__period"] = df[date_col].dt.to_period("Q")
series = df.groupby("__period")[metric].sum().sort_index()

# Forecast
base, low, high = robust_forecast(series)

up = st.slider("Best case upside (%)", 0.0, 0.5, 0.1)
down = st.slider("Worst case downside (%)", 0.0, 0.5, 0.1)

best = base * (1 + up)
worst = base * (1 - down)

ins = insights(series.iloc[-1], base, best, worst)

# ---------------- EXECUTIVE ----------------
if view == "Executive":
    st.subheader("Executive Overview")

    col1, col2, col3 = st.columns(3)
    col1.metric("Last Period", f"{int(series.iloc[-1]):,}")
    col2.metric("Base Forecast", f"{int(base):,}")
    col3.metric("Forecast Range", "Best / Worst")

    fig, ax = plt.subplots()
    series.plot(ax=ax, label="Actual")
    ax.scatter(len(series), base, label="Forecast")
    ax.fill_between([len(series)], [low], [high], alpha=0.3)
    ax.legend()

    st.pyplot(fig)

    st.markdown("### Executive Insights")
    for i in ins:
        st.markdown(f"- {i}")

    if st.button("Save Insight"):
        save_memory(ins)
        st.success("Insight saved to memory.")

    if st.button("Export PDF"):
        st.success(f"PDF exported to {export_pdf(ins)}")

# ---------------- ANALYST ----------------
else:
    st.subheader("Analyst Workflow (ASK → ACT)")
    st.markdown("""
**ASK** – What is the trajectory and risk envelope?  
**PREPARE** – Data validated and coerced safely.  
**ANALYZE** – Robust least-squares trend with uncertainty.  
**ACT** – Scenario ranges guide planning and escalation.
""")

    for i in ins:
        st.markdown(f"- {i}")
