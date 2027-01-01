import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import ezdxf, json, math, io
from PIL import Image
from google import genai
from google.genai import types

st.set_page_config(page_title="Sketch2CAD-IS PRO v4.0", page_icon="🏗️", layout="wide")

PRESETS = {
    "2BHK Standard Residence (7.8m x 7.6m)": [
        {"Room": "Living Hall", "X": 0.0, "Y": 0.0, "W": 4.8, "D": 4.0},
        {"Room": "Kitchen", "X": 4.8, "Y": 0.0, "W": 3.0, "D": 3.0},
        {"Room": "Utility", "X": 4.8, "Y": 3.0, "W": 3.0, "D": 1.0},
        {"Room": "Master Bedroom", "X": 0.0, "Y": 4.0, "W": 3.8, "D": 3.6},
        {"Room": "Bedroom 2", "X": 3.8, "Y": 4.0, "W": 4.0, "D": 3.6},
    ],
    "3BHK Duplex Ground Floor (9.5m x 8.5m)": [
        {"Room": "Grand Living", "X": 0.0, "Y": 0.0, "W": 5.5, "D": 4.5},
        {"Room": "Dining & Kitchen", "X": 5.5, "Y": 0.0, "W": 4.0, "D": 4.5},
        {"Room": "Guest Bedroom", "X": 0.0, "Y": 4.5, "W": 3.5, "D": 4.0},
        {"Room": "Master Suite", "X": 3.5, "Y": 4.5, "W": 4.2, "D": 4.0},
        {"Room": "Sit-out / Porch", "X": 7.7, "Y": 4.5, "W": 1.8, "D": 4.0},
    ],
    "Compact 1BHK Smart Home (6.0m x 5.5m)": [
        {"Room": "Living + Dining", "X": 0.0, "Y": 0.0, "W": 3.6, "D": 3.0},
        {"Room": "Open Kitchen", "X": 3.6, "Y": 0.0, "W": 2.4, "D": 3.0},
        {"Room": "Bedroom", "X": 0.0, "Y": 3.0, "W": 3.8, "D": 2.5},
        {"Room": "Attached Bath", "X": 3.8, "Y": 3.0, "W": 2.2, "D": 2.5},
    ]
}

st.title("🏗️ Sketch2CAD-IS PRO v4.0 — Structural CAD & QS Estimation Studio")
st.caption("AI Vision Hand-Drawn Floor Plan Parser • 2D Centerline & 3D Isometric RCC Framing • IS 456:2000 Load Check • 6-Layer AutoCAD (.DXF) & 3-Sheet QS Excel (.XLSX) | Engineered by Anusri R (B.E. Civil, SKCET)")

# --- SIDEBAR CONTROLS ---
st.sidebar.header("⚙️ IS 456:2000 Design Settings")
preset_choice = st.sidebar.selectbox("Load Building Preset", list(PRESETS.keys()))
if "last_preset" not in st.session_state or st.session_state["last_preset"] != preset_choice:
    st.session_state["rooms_df"] = pd.DataFrame(PRESETS[preset_choice])
    st.session_state["last_preset"] = preset_choice

col_size = st.sidebar.selectbox("RCC Column Size (mm)", ["230 x 300", "230 x 380", "300 x 300", "300 x 450"])
concrete_grade = st.sidebar.selectbox("Concrete Grade", ["M20 (1:1.5:3)", "M25 (1:1:2)", "M30 (Design Mix)"])
n_fl = st.sidebar.selectbox("No. of Storeys (G+1 = 2)", [1, 2, 3], index=1)
footing_size = st.sidebar.slider("Isolated Footing Size (m)", 1.0, 2.2, 1.2, 0.1)
max_span = st.sidebar.slider("Max Safe Beam Span (IS 456, m)", 3.0, 5.5, 4.2, 0.1)
story_h = st.sidebar.number_input("Floor-to-Floor Height (m)", 2.8, 4.2, 3.0, 0.1)

st.sidebar.markdown("---")
st.sidebar.subheader("🤖 AI Sketch Vision Key")
api_key = st.sidebar.text_input("Gemini API Key (from https://google.com)", type="password")

def extract_ai_rooms(image: Image.Image, key: str):
    client = genai.Client(api_key=key.strip())
    prompt = 'You are a Senior Structural Engineer. Convert this hand-drawn floor plan sketch into a clean, strictly aligned rectangular grid of rooms (no overlapping rooms, snap shared walls to exact same X or Y coordinates, round all coordinates and dimensions to nearest 0.5m, minimum room width/depth 2.0m). Return ONLY a JSON array with exact keys: "Room", "X", "Y", "W", "D".'
    res = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=,
        config=types.GenerateContentConfig(response_mime_type="application/json")
    )
    return pd.DataFrame(json.loads(res.text))

# --- INPUT ROW ---
c1, c2 = st.columns([1, 1.5])
with c1:
    st.subheader("1️⃣ Upload Hand-Drawn Sketch")
    up_img = st.file_uploader("Upload clear paper floor plan (JPG/PNG)", type=["png", "jpg", "jpeg"])
    if up_img is not None:
        pil_img = Image.open(up_img)
        st.image(pil_img, caption="Hand-Drawn Sketch", use_container_width=True)
        if st.button("🤖 Extract Aligned Room Grid (AI Vision)", type="primary", use_container_width=True):
            if not api_key.strip():
                st.error("Please paste your Gemini API Key in the left sidebar first!")
            else:
                with st.spinner("AI Vision reading room boundaries & snapping grid..."):
                    try:
                        st.session_state["rooms_df"] = extract_ai_rooms(pil_img, api_key)
                        st.success("Rooms extracted & grid-aligned!")
                    except Exception as e:
                        st.error(f"AI Error: {e}")

with c2:
    st.subheader("2️⃣ Room Coordinates & Dimensions (Editable)")
    st.caption("Edit any value below—all CAD drawings, column grids, BBS, and Excel estimates update live.")
    df = st.data_editor(st.session_state["rooms_df"], num_rows="dynamic", use_container_width=True)

for col_name in ["X", "Y", "W", "D"]:
    df[col_name] = pd.to_numeric(df[col_name], errors="coerce")
df = df.dropna()

# --- STRUCTURAL ENGINE ---
col_w = int(col_size.split(" x ")[0]) / 1000.0
col_d = int(col_size.split(" x ")[1]) / 1000.0
fck = int(concrete_grade.split()[0][1:])
rate_mult = {20: 1.0, 25: 1.08, 30: 1.16}[fck]
total_h = story_h * n_fl

corners, segs = set(), []
for _, r in df.iterrows():
    x, y, w, d = float(r["X"]), float(r["Y"]), float(r["W"]), float(r["D"])
    pts = [(round(x,2),round(y,2)), (round(x+w,2),round(y,2)), (round(x+w,2),round(y+d,2)), (round(x,2),round(y+d,2))]
    corners.update(pts)
    segs.extend([(pts[i], pts[(i+1)%4]) for i in range(4)])

raw_cols = sorted(list(corners))
p_cols = []
for cx, cy in raw_cols:
    if not any(math.hypot(cx - px, cy - py) < 0.65 for px, py in p_cols):
        p_cols.append((cx, cy))

i_cols, alerts, seen = [], [], set()
for a, b in segs:
    edge = tuple(sorted([a, b]))
    if edge in seen: continue
    seen.add(edge)
    span = math.hypot(b[0]-a[0], b[1]-a[1])
    if span > max_span:
        div = math.ceil(span / max_span)
        alerts.append(f"Span {span:.2f}m ({edge[0]} to {edge[1]}) > {max_span}m -> Inserted {div-1} intermediate column(s)")
        for i in range(1, div):
            pt = (round(a[0]+(b[0]-a[0])*i/div, 2), round(a[1]+(b[1]-a[1])*i/div, 2))
            if not any(math.hypot(pt[0]-qx, pt[1]-qy) < 0.65 for qx, qy in p_cols + i_cols):
                i_cols.append(pt)

all_cols = p_cols + i_cols
n_cols = len(all_cols)
area = round(sum(df["W"] * df["D"]), 2)
w_len = round(sum(math.hypot(b[0]-a[0], b[1]-a[1]) for a,b in seen), 2)
min_x, max_x = float(df["X"].min()), float((df["X"] + df["W"]).max())
min_y, max_y = float(df["Y"].min()), float((df["Y"] + df["D"]).max())

# --- IS 456 COLUMN LOAD CHECK ---
Ag = (col_w * 1000) * (col_d * 1000)
safe_pu = round((0.4 * fck * (0.985*Ag) + 0.67 * 550 * (0.015*Ag)) / 1000.0, 1)
col_rows = []
for idx, (cx, cy) in enumerate(all_cols, 1):
    trib = round((area / n_cols) * (1.25 if idx <= len(p_cols) else 1.1), 2)
    pu = round(trib * 12.5 * n_fl, 1)
    util = round((pu / safe_pu) * 100, 1)
    col_rows.append({"Col ID": f"C{idx}", "Coord (m)": f"({cx}, {cy})", "Trib Area (m²)": trib, "Factored Load Pu (kN)": pu, "Safe Capacity (kN)": safe_pu, "Utilization %": util, "Status": "SAFE" if util <= 95 else "RESIZE"})
col_check_df = pd.DataFrame(col_rows)

# --- QS MEASUREMENT SHEET, BBS & ABSTRACT OF COST ---
exc_l, exc_b, exc_d = round(footing_size+0.3, 2), round(footing_size+0.3, 2), 1.50
q_exc = round(n_cols * exc_l * exc_b * exc_d, 2)
q_pcc = round(n_cols * exc_l * exc_b * 0.15, 2)
q_ftg = round(n_cols * footing_size * footing_size * 0.45, 2)
q_col = round(n_cols * col_w * col_d * (total_h + 1.35), 2)
q_bm  = round(w_len * 0.23 * 0.45 * n_fl, 2)
q_slb = round(area * 0.15 * n_fl, 2)
q_brk = round(w_len * 0.23 * (story_h - 0.45) * n_fl, 2)
q_pls = round(w_len * 2 * story_h * n_fl, 2)

meas_df = pd.DataFrame([
    [1, "Earthwork Excavation in Foundation Trenches", n_cols, exc_l, exc_b, exc_d, q_exc, "cum"],
    [2, "Plain Cement Concrete (PCC 1:4:8) Bed below Footings", n_cols, exc_l, exc_b, 0.15, q_pcc, "cum"],
    [3, f"RCC ({concrete_grade.split()[0]}) in Isolated Pad Footings", n_cols, footing_size, footing_size, 0.45, q_ftg, "cum"],
    [4, f"RCC ({concrete_grade.split()[0]}) in Columns (Footing Top to Terrace)", n_cols, col_w, col_d, round(total_h+1.35,2), q_col, "cum"],
    [5, f"RCC ({concrete_grade.split()[0]}) in Plinth & Roof Beams", n_fl, w_len, 0.23, 0.45, q_bm, "cum"],
    [6, f"RCC ({concrete_grade.split()[0]}) in Roof Slabs (150mm thick)", n_fl, round(math.sqrt(area),2), round(math.sqrt(area),2), 0.15, q_slb, "cum"],
    [7, "First Class Brick Masonry in CM (1:6) Superstructure", n_fl, w_len, 0.23, round(story_h-0.45,2), q_brk, "cum"],
    [8, "Cement Plastering 12mm thick in CM (1:5) Internal & External", n_fl*2, w_len, 1.00, story_h, q_pls, "sqm"],
], columns=["Sl.No", "Description of Work", "Nos", "Length (m)", "Breadth (m)", "Depth/Ht (m)", "Quantity", "Unit"])

n_ftg_bars = int(round((footing_size - 0.1) / 0.15)) + 1
cl_ftg = round(footing_size - 0.1 + 0.18, 2)
tl_ftg = round(n_cols * n_ftg_bars * 2 * cl_ftg, 2)
wt_ftg = round(tl_ftg * (144/162), 1)

cl_col = round(total_h + 1.35 + 0.60, 2)
tl_col = round(n_cols * 6 * cl_col, 2)
wt_col = round(tl_col * (256/162), 1)

n_ties = int(round((total_h + 1.35) / 0.15)) + 1
cl_tie = round(2*(col_w + col_d) + 0.16, 2)
tl_tie = round(n_cols * n_ties * cl_tie, 2)
wt_tie = round(tl_tie * (64/162), 1)

tl_bm = round(n_fl * 4 * w_len * 1.12, 2)
wt_bm = round(tl_bm * (144/162), 1)

tl_slb = round(n_fl * area * 12.5, 2)
wt_slb = round(tl_slb * (100/162), 1)

bbs_df = pd.DataFrame([
    ["Isolated Footings", "F1 (Bottom Mesh)", 12, n_cols, n_ftg_bars*2, n_cols*n_ftg_bars*2, cl_ftg, tl_ftg, 0.889, wt_ftg],
    ["RCC Columns", "C1 (Main Vertical)", 16, n_cols, 6, n_cols*6, cl_col, tl_col, 1.580, wt_col],
