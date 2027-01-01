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
    "2BHK Standard Residence (7.8m x 7.6m)": (("Living Hall",0.0,0.0,4.8,4.0),("Kitchen",4.8,0.0,3.0,3.0),("Utility",4.8,3.0,3.0,1.0),("Master Bedroom",0.0,4.0,3.8,3.6),("Bedroom 2",3.8,4.0,4.0,3.6)),
    "3BHK Duplex Ground Floor (9.5m x 8.5m)": (("Grand Living",0.0,0.0,5.5,4.5),("Dining & Kitchen",5.5,0.0,4.0,4.5),("Guest Bedroom",0.0,4.5,3.5,4.0),("Master Suite",3.5,4.5,4.2,4.0),("Sit-out / Porch",7.7,4.5,1.8,4.0)),
    "Compact 1BHK Smart Home (6.0m x 5.5m)": (("Living + Dining",0.0,0.0,3.6,3.0),("Open Kitchen",3.6,0.0,2.4,3.0),("Bedroom",0.0,3.0,3.8,2.5),("Attached Bath",3.8,3.0,2.2,2.5)),
}

st.title("🏗️ Sketch2CAD-IS PRO v4.0 — Structural CAD & QS Estimation Studio")
st.caption("AI Vision Floor Plan Parser • 2D Centerline & 3D Isometric RCC Framing • IS 456:2000 Load Check • 6-Layer AutoCAD (.DXF) & 3-Sheet QS Excel (.XLSX) | Engineered by Anusri R (B.E. Civil, SKCET)")

st.sidebar.header("⚙️ IS 456:2000 Design Settings")
preset_choice = st.sidebar.selectbox("Load Building Preset", tuple(PRESETS.keys()))
if st.session_state.get("last_preset") != preset_choice:
    st.session_state["rooms_df"] = pd.DataFrame(PRESETS.get(preset_choice), columns=("Room", "X", "Y", "W", "D"))
    st.session_state["last_preset"] = preset_choice

col_size = st.sidebar.selectbox("RCC Column Size (mm)", ("230 x 300", "230 x 380", "300 x 300", "300 x 450"))
concrete_grade = st.sidebar.selectbox("Concrete Grade", ("M20 (1:1.5:3)", "M25 (1:1:2)", "M30 (Design Mix)"))
n_fl = st.sidebar.selectbox("No. of Storeys (G+1 = 2)", (1, 2, 3), index=1)
footing_size = st.sidebar.slider("Isolated Footing Size (m)", 1.0, 2.2, 1.2, 0.1)
max_span = st.sidebar.slider("Max Safe Beam Span (IS 456, m)", 3.0, 5.5, 4.2, 0.1)
story_h = st.sidebar.number_input("Floor-to-Floor Height (m)", 2.8, 4.2, 3.0, 0.1)
st.sidebar.markdown("---")
api_key = st.sidebar.text_input("🤖 Gemini API Key (For AI Sketch Upload)", type="password")

def extract_ai_rooms(image, key):
    client = genai.Client(api_key=key.strip())
    prompt = 'You are a Senior Structural Engineer. Convert this hand-drawn floor plan sketch into a clean, strictly aligned rectangular grid of rooms (no overlapping rooms, snap shared walls to exact same X or Y coordinates, round all coordinates and dimensions to nearest 0.5m, minimum room width/depth 2.0m). Return ONLY a JSON array with exact keys: "Room", "X", "Y", "W", "D".'
    res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=(prompt, image), config=types.GenerateContentConfig(response_mime_type="application/json"))
    return pd.DataFrame(json.loads(res.text))

c1, c2 = st.columns((1, 1.5))
with c1:
    st.subheader("1️⃣ Upload Hand-Drawn Sketch")
    up_img = st.file_uploader("Upload clear paper floor plan (JPG/PNG)", type=("png", "jpg", "jpeg"))
    if up_img is not None:
        pil_img = Image.open(up_img)
        st.image(pil_img, caption="Hand-Drawn Sketch", use_container_width=True)
        if st.button("🤖 Extract Aligned Room Grid (AI Vision)", type="primary", use_container_width=True):
            if not api_key.strip(): st.error("Please paste your Gemini API Key in the left sidebar first!")
            else:
                with st.spinner("AI Vision reading room boundaries & snapping grid..."):
                    try:
                        st.session_state["rooms_df"] = extract_ai_rooms(pil_img, api_key)
                        st.success("Rooms extracted & grid-aligned!")
                    except Exception as e: st.error(f"AI Error: {e}")

with c2:
    st.subheader("2️⃣ Room Coordinates & Dimensions (Editable)")
    st.caption("Edit any value below—all CAD drawings, column grids, BBS, and Excel estimates update live.")
    df = st.data_editor(st.session_state.get("rooms_df"), num_rows="dynamic", use_container_width=True)

for c in ("X", "Y", "W", "D"): df[c] = pd.to_numeric(df[c], errors="coerce")
df = df.dropna()

col_w, col_d = int(col_size.split(" x ").pop(0)) / 1000.0, int(col_size.split(" x ").pop(1)) / 1000.0
fck = int(concrete_grade.split().pop(0).replace("M", ""))
rate_mult = {20: 1.0, 25: 1.08, 30: 1.16}.get(fck, 1.0)
total_h, g_tag = story_h * n_fl, concrete_grade.split().pop(0)

corners, segs = set(), []
for _, r in df.iterrows():
    x, y, w, d = float(r.get("X")), float(r.get("Y")), float(r.get("W")), float(r.get("D"))
    pts = ((round(x,2),round(y,2)), (round(x+w,2),round(y,2)), (round(x+w,2),round(y+d,2)), (round(x,2),round(y+d,2)))
    corners.update(pts)
    segs.extend(((pts[0],pts[1]), (pts[1],pts[2]), (pts[2],pts[3]), (pts[3],pts[0])))

p_cols = []
for cx, cy in sorted(list(corners)):
    if not any(math.hypot(cx - px, cy - py) < 0.65 for px, py in p_cols): p_cols.append((cx, cy))

i_cols, alerts, seen = [], [], set()
for a, b in segs:
    edge = tuple(sorted((a, b)))
    if edge in seen: continue
    seen.add(edge)
    span = math.hypot(b[0] - a[0], b[1] - a[1])
    if span > max_span:
        div = math.ceil(span / max_span)
        alerts.append(f"Span {span:.2f}m ({edge[0]} to {edge[1]}) > {max_span}m -> Inserted {div-1} intermediate column(s)")
        for i in range(1, div):
            pt = (round(a[0] + (b[0] - a[0]) * i / div, 2), round(a[1] + (b[1] - a[1]) * i / div, 2))
            if not any(math.hypot(pt[0] - qx, pt[1] - qy) < 0.65 for qx, qy in p_cols + i_cols): i_cols.append(pt)

all_cols, n_cols = p_cols + i_cols, len(p_cols) + len(i_cols)
area = round(sum(df["W"] * df["D"]), 2)
w_len = round(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in seen), 2)
min_x, max_x = float(df["X"].min()), float((df["X"] + df["W"]).max())
min_y, max_y = float(df["Y"].min()), float((df["Y"] + df["D"]).max())

Ag = (col_w * 1000) * (col_d * 1000)
safe_pu = round((0.4 * fck * (0.985 * Ag) + 0.67 * 550 * (0.015 * Ag)) / 1000.0, 1)
col_check_df = pd.DataFrame([{"Col ID": f"C{i}", "Coord (m)": f"({cx}, {cy})", "Trib Area (m²)": round((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1),2), "Factored Load Pu (kN)": round((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1)*12.5*n_fl,1), "Safe Capacity (kN)": safe_pu, "Utilization %": round(((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1)*12.5*n_fl/safe_pu)*100,1), "Status": "SAFE" if ((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1)*12.5*n_fl/safe_pu)*100<=95 else "RESIZE"} for i, (cx, cy) in enumerate(all_cols, 1)])

exc_l, exc_b = round(footing_size + 0.3, 2), round(footing_size + 0.3, 2)
q_exc, q_pcc = round(n_cols * exc_l * exc_b * 1.50, 2), round(n_cols * exc_l * exc_b * 0.15, 2)
q_ftg, q_col = round(n_cols * footing_size * footing_size * 0.45, 2), round(n_cols * col_w * col_d * (total_h + 1.35), 2)
q_bm, q_slb = round(w_len * 0.23 * 0.45 * n_fl, 2), round(area * 0.15 * n_fl, 2)
q_brk, q_pls = round(w_len * 0.23 * (story_h - 0.45) * n_fl, 2), round(w_len * 2 * story_h * n_fl, 2)

meas_df = pd.DataFrame((
    (1, "Earthwork Excavation in Foundation", n_cols, exc_l, exc_b, 1.50, q_exc, "cum"),
    (2, "PCC (1:4:8) Bed below Footings", n_cols, exc_l, exc_b, 0.15, q_pcc, "cum"),
    (3, f"RCC ({g_tag}) Isolated Footings", n_cols, footing_size, footing_size, 0.45, q_ftg, "cum"),
    (4, f"RCC ({g_tag}) Columns", n_cols, col_w, col_d, round(total_h + 1.35, 2), q_col, "cum"),
    (5, f"RCC ({g_tag}) Plinth & Roof Beams", n_fl, w_len, 0.23, 0.45, q_bm, "cum"),
    (6, f"RCC ({g_tag}) Roof Slabs (150mm)", n_fl, round(math.sqrt(area), 2), round(math.sqrt(area), 2), 0.15, q_slb, "cum"),
    (7, "Brick Masonry in CM (1:6)", n_fl, w_len, 0.23, round(story_h - 0.45, 2), q_brk, "cum"),
    (8, "12mm Cement Plastering in CM (1:5)", n_fl * 2, w_len, 1.00, story_h, q_pls, "sqm"),
), columns=("Sl.No", "Description of Work", "Nos", "Length (m)", "Breadth (m)", "Depth/Ht (m)", "Quantity", "Unit"))

n_ftg_bars = int(round((footing_size - 0.1) / 0.15)) + 1
cl_ftg = round(footing_size - 0.1 + 0.18, 2)
tl_ftg = round(n_cols * n_ftg_bars * 2 * cl_ftg, 2)
wt_ftg = round(tl_ftg * (144 / 162), 1)
cl_col = round(total_h + 1.35 + 0.60, 2)
tl_col = round(n_cols * 6 * cl_col, 2)
wt_col = round(tl_col * (256 / 162), 1)
n_ties = int(round((total_h + 1.35) / 0.15)) + 1
cl_tie = round(2 * (col_w + col_d) + 0.16, 2)
tl_tie = round(n_cols * n_ties * cl_tie, 2)
wt_tie = round(tl_tie * (64 / 162), 1)
tl_bm, wt_bm = round(n_fl * 4 * w_len * 1.12, 2), round(n_fl * 4 * w_len * 1.12 * (144 / 162), 1)
tl_slb, wt_slb = round(n_fl * area * 12.5, 2), round(n_fl * area * 12.5 * (100 / 162), 1)

bbs_df = pd.DataFrame((
    ("Isolated Footings", "F1 Mesh", 12, n_cols, n_ftg_bars * 2, n_cols * n_ftg_bars * 2, cl_ftg, tl_ftg, 0.889, wt_ftg),
    ("RCC Columns", "C1 Main", 16, n_cols, 6, n_cols * 6, cl_col, tl_col, 1.580, wt_col),
    ("RCC Columns", "C2 Ties", 8, n_cols, n_ties, n_cols * n_ties, cl_tie, tl_tie, 0.395, wt_tie),
    ("Plinth & Roof Beams", "B1 Bars", 12, n_fl, 4, n_fl * 4, round(w_len * 1.12, 2), tl_bm, 0.889, wt_bm),
    ("RCC Roof Slabs", "S1 Mesh", 10, n_fl, 1, n_fl, round(area * 12.5, 2), tl_slb, 0.617, wt_slb),
), columns=("Member", "Mark", "Dia(mm)", "Members", "Bars/Mem", "Total Bars", "Cut Len(m)", "Tot Len(m)", "Unit Wt", "Total Wt(kg)"))
tot_steel = round(bbs_df["Total Wt(kg)"].sum(), 1)

abs_items = [
    (1, "Earthwork Excavation", q_exc, "cum", 380, round(q_exc * 380)),
    (2, "PCC (1:4:8) Bed", q_pcc, "cum", 5400, round(q_pcc * 5400)),
    (3, f"RCC ({g_tag}) Footings", q_ftg, "cum", round(7400 * rate_mult), round(q_ftg * 7400 * rate_mult)),
    (4, f"RCC ({g_tag}) Columns", q_col, "cum", round(8600 * rate_mult), round(q_col * 8600 * rate_mult)),
    (5, f"RCC ({g_tag}) Beams", q_bm, "cum", round(8400 * rate_mult), round(q_bm * 8400 * rate_mult)),]
