import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import ezdxf, json, math, io
from PIL import Image
from google import genai
from google.genai import types

st.set_page_config(page_title="Sketch2CAD-IS PRO v4.1", page_icon="🏗️", layout="wide")

PRESETS = {
    "2BHK Standard Residence (7.8m x 7.6m)": (
        ("Living Hall", 0.0, 0.0, 4.8, 4.0),
        ("Kitchen", 4.8, 0.0, 3.0, 3.0),
        ("Utility", 4.8, 3.0, 3.0, 1.0),
        ("Master Bedroom", 0.0, 4.0, 3.8, 3.6),
        ("Bedroom 2", 3.8, 4.0, 4.0, 3.6),
    ),
    "3BHK Duplex Ground Floor (9.5m x 8.5m)": (
        ("Grand Living", 0.0, 0.0, 5.5, 4.5),
        ("Dining & Kitchen", 5.5, 0.0, 4.0, 4.5),
        ("Guest Bedroom", 0.0, 4.5, 3.5, 4.0),
        ("Master Suite", 3.5, 4.5, 4.2, 4.0),
        ("Sit-out / Porch", 7.7, 4.5, 1.8, 4.0),
    ),
    "Compact 1BHK Smart Home (6.0m x 5.5m)": (
        ("Living + Dining", 0.0, 0.0, 3.6, 3.0),
        ("Open Kitchen", 3.6, 0.0, 2.4, 3.0),
        ("Bedroom", 0.0, 3.0, 3.8, 2.5),
        ("Attached Bath", 3.8, 3.0, 2.2, 2.5),
    ),
}

st.title("🏗️ Sketch2CAD-IS PRO v4.1 — Structural CAD & QS Estimation Studio")
st.caption("AI Vision Floor Plan Parser • Clean Double-Wall & Grid CAD (.DXF) • 3D Isometric RCC Framing • IS 456 Load Check • 3-Sheet Excel (.XLSX) | By Anusri R (B.E. Civil, SKCET)")

st.sidebar.header("⚙️ IS 456:2000 Settings")
preset_choice = st.sidebar.selectbox("Building Preset", tuple(PRESETS.keys()))
if st.session_state.get("last_preset") != preset_choice:
    st.session_state["rooms_df"] = pd.DataFrame(PRESETS.get(preset_choice), columns=("Room", "X", "Y", "W", "D"))
    st.session_state["last_preset"] = preset_choice

col_size = st.sidebar.selectbox("RCC Column (mm)", ("230 x 300", "230 x 380", "300 x 300", "300 x 450"))
concrete_grade = st.sidebar.selectbox("Concrete Grade", ("M20 (1:1.5:3)", "M25 (1:1:2)", "M30 (Design Mix)"))
n_fl = st.sidebar.selectbox("Storeys (G+1 = 2)", (1, 2, 3), index=1)
footing_size = st.sidebar.slider("Footing Size (m)", 1.0, 2.2, 1.2, 0.1)
max_span = st.sidebar.slider("Max Safe Span (m)", 3.0, 5.5, 4.5, 0.1)
story_h = st.sidebar.number_input("Floor Height (m)", 2.8, 4.2, 3.0, 0.1)
api_key = st.sidebar.text_input("🤖 Gemini API Key", type="password")

def clean_non_overlapping_rooms(raw_df):
    clean_rows = []
    for _, r in raw_df.iterrows():
        x = round(float(r.get("X")) * 2) / 2
        y = round(float(r.get("Y")) * 2) / 2
        w = max(2.5, round(float(r.get("W")) * 2) / 2)
        d = max(2.5, round(float(r.get("D")) * 2) / 2)
        overlap = any(not (x + w <= ox + 0.1 or x >= ox + ow - 0.1 or y + d <= oy + 0.1 or y >= oy + od - 0.1) for _, ox, oy, ow, od in clean_rows)
        if not overlap:
            clean_rows.append((str(r.get("Room")), x, y, w, d))
    return pd.DataFrame(clean_rows, columns=("Room", "X", "Y", "W", "D")) if clean_rows else raw_df

c1, c2 = st.columns((1, 1.5))
with c1:
    st.subheader("1️⃣ Upload Sketch")
    up_img = st.file_uploader("Upload paper plan (JPG/PNG)", type=("png", "jpg", "jpeg"))
    if up_img is not None:
        pil_img = Image.open(up_img)
        st.image(pil_img, use_container_width=True)
        if st.button("🤖 Extract Clean Room Grid (AI Vision)", type="primary", use_container_width=True):
            if not api_key.strip():
                st.error("Paste Gemini API Key in sidebar!")
            else:
                try:
                    client = genai.Client(api_key=api_key.strip())
                    prompt = 'Extract the 4 to 7 main rooms from this floor plan as a clean, non-overlapping rectangular layout starting at X=0, Y=0 (round all numbers to nearest 0.5m, min room size 2.5m, NO overlapping boxes). Return ONLY JSON array with keys: "Room", "X", "Y", "W", "D".'
                    res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=(prompt, pil_img), config=types.GenerateContentConfig(response_mime_type="application/json"))
                    st.session_state["rooms_df"] = clean_non_overlapping_rooms(pd.DataFrame(json.loads(res.text)))
                    st.success("Clean non-overlapping grid extracted!")
                except Exception as e:
                    st.error(f"AI Error: {e}")

with c2:
    st.subheader("2️⃣ Room Dimensions (Editable)")
    df = st.data_editor(st.session_state.get("rooms_df"), num_rows="dynamic", use_container_width=True)
for c in ("X", "Y", "W", "D"):
    df[c] = pd.to_numeric(df[c], errors="coerce")
df = df.dropna()

col_w = int(col_size.split(" x ").pop(0)) / 1000.0
col_d = int(col_size.split(" x ").pop(1)) / 1000.0
fck = int(concrete_grade.split().pop(0).replace("M", ""))
rate_mult = {20: 1.0, 25: 1.08, 30: 1.16}.get(fck, 1.0)
total_h, g_tag = story_h * n_fl, concrete_grade.split().pop(0)

corners, segs = set(), []
for _, r in df.iterrows():
    x, y, w, d = float(r.get("X")), float(r.get("Y")), float(r.get("W")), float(r.get("D"))
    pts = ((round(x, 2), round(y, 2)), (round(x + w, 2), round(y, 2)), (round(x + w, 2), round(y + d, 2)), (round(x, 2), round(y + d, 2)))
    corners.update(pts)
    segs.extend(((pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[3]), (pts[3], pts[0])))

p_cols = []
for cx, cy in sorted(list(corners)):
    if not any(math.hypot(cx - px, cy - py) < 1.1 for px, py in p_cols):
        p_cols.append((cx, cy))

i_cols, alerts, seen = [], [], set()
for a, b in segs:
    edge = tuple(sorted((a, b)))
    if edge in seen:
        continue
    seen.add(edge)
    span = math.hypot(b[0] - a[0], b[1] - a[1])
    if span > max_span:
        div = math.ceil(span / max_span)
        alerts.append(f"Span {span:.2f}m > {max_span}m -> Added {div - 1} intermediate col(s)")
        for i in range(1, div):
            pt = (round(a[0] + (b[0] - a[0]) * i / div, 2), round(a[1] + (b[1] - a[1]) * i / div, 2))
            if not any(math.hypot(pt[0] - qx, pt[1] - qy) < 1.1 for qx, qy in p_cols + i_cols):
                i_cols.append(pt)

all_cols, n_cols = p_cols + i_cols, len(p_cols) + len(i_cols)
area = round(sum(df["W"] * df["D"]), 2)
w_len = round(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in seen), 2)
min_x, max_x = float(df["X"].min()), float((df["X"] + df["W"]).max())
min_y, max_y = float(df["Y"].min()), float((df["Y"] + df["D"]).max())

def filter_grid_lines(coords, min_gap=1.4):
    res = []
    for val in sorted(list(set(round(v, 1) for v in coords))):
        if not res or abs(val - res[-1]) >= min_gap:
            res.append(val)
    return res

x_grids = filter_grid_lines([c[0] for c in all_cols])
y_grids = filter_grid_lines([c[1] for c in all_cols])

Ag = (col_w * 1000) * (col_d * 1000)
safe_pu = round((0.4 * fck * (0.985 * Ag) + 0.67 * 550 * (0.015 * Ag)) / 1000.0, 1)
col_rows = []
for i, (cx, cy) in enumerate(all_cols, 1):
    trib = round((area / n_cols) * (1.25 if i <= len(p_cols) else 1.1), 2)
    pu = round(trib * 12.5 * n_fl, 1)
    util = round((pu / safe_pu) * 100, 1)
    col_rows.append({"Col": f"C{i}", "Coord": f"({cx},{cy})", "Trib(m²)": trib, "Load Pu(kN)": pu, "Cap(kN)": safe_pu, "Util%": util, "Status": "SAFE" if util <= 95 else "RESIZE"})
col_check_df = pd.DataFrame(col_rows)

exc_l = round(footing_size + 0.3, 2)
q_exc, q_pcc = round(n_cols * exc_l * exc_l * 1.5, 2), round(n_cols * exc_l * exc_l * 0.15, 2)
q_ftg, q_col = round(n_cols * footing_size * footing_size * 0.45, 2), round(n_cols * col_w * col_d * (total_h + 1.35), 2)
q_bm, q_slb = round(w_len * 0.23 * 0.45 * n_fl, 2), round(area * 0.15 * n_fl, 2)
q_brk, q_pls = round(w_len * 0.23 * (story_h - 0.45) * n_fl, 2), round(w_len * 2 * story_h * n_fl, 2)

meas_df = pd.DataFrame((
    (1, "Earthwork Excavation", n_cols, exc_l, exc_l, 1.5, q_exc, "cum"),
    (2, "PCC (1:4:8) Bed", n_cols, exc_l, exc_l, 0.15, q_pcc, "cum"),
    (3, f"RCC ({g_tag}) Footings", n_cols, footing_size, footing_size, 0.45, q_ftg, "cum"),
    (4, f"RCC ({g_tag}) Columns", n_cols, col_w, col_d, round(total_h + 1.35, 2), q_col, "cum"),
    (5, f"RCC ({g_tag}) Beams", n_fl, w_len, 0.23, 0.45, q_bm, "cum"),
    (6, f"RCC ({g_tag}) Roof Slab", n_fl, round(math.sqrt(area), 2), round(math.sqrt(area), 2), 0.15, q_slb, "cum"),
    (7, "Brick Masonry CM 1:6", n_fl, w_len, 0.23, round(story_h - 0.45, 2), q_brk, "cum"),
    (8, "12mm Plastering CM 1:5", n_fl * 2, w_len, 1.0, story_h, q_pls, "sqm"),
), columns=("Sl.No", "Description", "Nos", "L(m)", "B(m)", "D/H(m)", "Qty", "Unit"))

nf_b, nt_b = int(round((footing_size - 0.1) / 0.15)) + 1, int(round((total_h + 1.35) / 0.15)) + 1
bbs_df = pd.DataFrame((
    ("Footings", "F1 Mesh", 12, n_cols * nf_b * 2, round(footing_size + 0.08, 2), round(n_cols * nf_b * 2 * (footing_size + 0.08) * 0.889, 1)),
    ("Columns", "C1 Main", 16, n_cols * 6, round(total_h + 1.95, 2), round(n_cols * 6 * (total_h + 1.95) * 1.58, 1)),
    ("Columns", "C2 Ties", 8, n_cols * nt_b, round(2 * (col_w + col_d) + 0.16, 2), round(n_cols * nt_b * (2 * (col_w + col_d) + 0.16) * 0.395, 1)),
    ("Beams", "B1 Bars", 12, n_fl * 4, round(w_len * 1.12, 2), round(n_fl * 4 * w_len * 1.12 * 0.889, 1)),
    ("Slabs", "S1 Mesh", 10, n_fl, round(area * 12.5, 2), round(n_fl * area * 12.5 * 0.617, 1)),
), columns=("Member", "Mark", "Dia(mm)", "Total Bars", "Cut Len(m)", "Steel Wt(kg)"))

tot_steel, tot_conc = round(bbs_df["Steel Wt(kg)"].sum(), 1), round(q_ftg + q_col + q_bm + q_slb, 2)
abs_items = [
    (1, "Earthwork Excavation", q_exc, "cum", 380, round(q_exc * 380)),
    (2, "PCC 1:4:8 Bed", q_pcc, "cum", 5400, round(q_pcc * 5400)),
    (3, f"RCC ({g_tag}) Footings", q_ftg, "cum", round(7400 * rate_mult), round(q_ftg * 7400 * rate_mult)),
    (4, f"RCC ({g_tag}) Columns", q_col, "cum", round(8600 * rate_mult), round(q_col * 8600 * rate_mult)),
    (5, f"RCC ({g_tag}) Beams", q_bm, "cum", round(8400 * rate_mult), round(q_bm * 8400 * rate_mult)),
    (6, f"RCC ({g_tag}) Slabs", q_slb, "cum", round(8100 * rate_mult), round(q_slb * 8100 * rate_mult)),
    (7, "Fe550D TMT Rebar", tot_steel, "kg", 78, round(tot_steel * 78)),
    (8, "Brick Masonry", q_brk, "cum", 6800, round(q_brk * 6800)),
    (9, "Cement Plastering", q_pls, "sqm", 340, round(q_pls * 340)),
]
sub_t = sum(r[5] for r in abs_items)
cont = round(sub_t * 0.05)
grand_t = sub_t + cont
abs_items.extend((("-", "Sub-Total", "-", "-", "-", sub_t), ("-", "5% Contingencies", "-", "-", "-", cont), ("-", "GRAND TOTAL COST", "-", "-", "-", grand_t)))
abs_df = pd.DataFrame(abs_items, columns=("Sl.No", "Item Description", "Qty", "Unit", "Rate(Rs)", "Amount(Rs)"))
st.markdown("---")
m1, m2, m3, m4 = st.columns(4)
m1.metric("RCC Columns", f"{n_cols} Nos")
m2.metric("RCC Concrete", f"{tot_conc} m³")
m3.metric("Steel (Fe550D)", f"{tot_steel} kg")
m4.metric("Grand Total Cost", f"₹ {grand_t:,}")

if alerts:
    for a in alerts:
        st.warning(f"⚠️ {a}")
else:
    st.success(f"✅ IS 456:2000 Passed: Max span <= {max_span}m | Safe Column Pu = {safe_pu} kN")

tab1, tab2, tab3 = st.tabs(("📐 1. 2D/3D Structural CAD Viewport", "🛡️ 2. IS 456 Column Load Check", "📋 3. Detailed QS Measurement, BBS & Exports"))

with tab1:
    fig = plt.figure(figsize=(13, 5.6))
    fig.patch.set_facecolor("#0b0f19")
    ax1 = fig.add_subplot(121)
    ax1.set_facecolor("#0f172a")
    for i, gx in enumerate(x_grids):
        ax1.axvline(gx, color="#334155", ls="-.", lw=0.7)
        ax1.text(gx, max_y + 0.9, chr(65 + i), color="#38bdf8", fontsize=8, ha="center", bbox=dict(boxstyle="circle,pad=0.2", fc="#1e293b", ec="#38bdf8"))
    for j, gy in enumerate(y_grids):
        ax1.axhline(gy, color="#334155", ls="-.", lw=0.7)
        ax1.text(min_x - 0.9, gy, str(j + 1), color="#38bdf8", fontsize=8, ha="center", bbox=dict(boxstyle="circle,pad=0.2", fc="#1e293b", ec="#38bdf8"))
    for _, r in df.iterrows():
        x, y, w, d = float(r.get("X")), float(r.get("Y")), float(r.get("W")), float(r.get("D"))
        ax1.add_patch(patches.Rectangle((x - 0.115, y - 0.115), w + 0.23, d + 0.23, lw=1.2, ec="#38bdf8", fc="none"))
        ax1.add_patch(patches.Rectangle((x + 0.115, y + 0.115), max(0.1, w - 0.23), max(0.1, d - 0.23), lw=1.0, ec="#0284c7", fc="#1e293b", alpha=0.8))
        ax1.text(x + w / 2, y + d / 2, f"{str(r.get('Room')).upper()}\n{w:.2f}m x {d:.2f}m", color="white", fontsize=7.5, ha="center", va="center", fontweight="bold")
    for idx, (cx, cy) in enumerate(all_cols, 1):
        clr = "#f43f5e" if idx <= len(p_cols) else "#10b981"
        ax1.add_patch(patches.Rectangle((cx - footing_size / 2, cy - footing_size / 2), footing_size, footing_size, lw=0.9, ec="#facc15", fc="none", ls="--"))
        ax1.add_patch(patches.Rectangle((cx - col_w / 2, cy - col_d / 2), col_w, col_d, lw=1.2, ec="white", fc=clr, zorder=5))
        ax1.text(cx + 0.18, cy + 0.18, f"C{idx}", color="#fde047", fontsize=7, fontweight="bold", zorder=6)
    ax1.set_xlim(min_x - 1.5, max_x + 1.2)
    ax1.set_ylim(min_y - 1.0, max_y + 1.5)
    ax1.set_aspect("equal")
    ax1.tick_params(colors="#94a3b8", labelsize=7.5)
    ax1.set_title("2D CENTERLINE & DOUBLE-WALL PLAN", color="#38bdf8", fontsize=9.5, fontweight="bold")

    ax2 = fig.add_subplot(122, projection="3d")
    ax2.set_facecolor("#0f172a")
    for idx, (cx, cy) in enumerate(all_cols, 1):
        clr = "#f43f5e" if idx <= len(p_cols) else "#10b981"
        verts_f = (((cx - footing_size / 2, cy - footing_size / 2, -0.4), (cx + footing_size / 2, cy - footing_size / 2, -0.4), (cx + footing_size / 2, cy + footing_size / 2, -0.4), (cx - footing_size / 2, cy + footing_size / 2, -0.4)), ((cx - footing_size / 2, cy - footing_size / 2, -0.05), (cx + footing_size / 2, cy - footing_size / 2, -0.05), (cx + footing_size / 2, cy + footing_size / 2, -0.05), (cx - footing_size / 2, cy + footing_size / 2, -0.05)))
        ax2.add_collection3d(Poly3DCollection(verts_f, facecolors="#facc15", edgecolors="#ca8a04", alpha=0.6))
        ax2.plot((cx, cx), (cy, cy), (0, total_h), color=clr, lw=4)
    for fl in range(1, n_fl + 1):
        for a, b in seen:
            ax2.plot((a[0], b[0]), (a[1], b[1]), (fl * story_h - 0.38, fl * story_h - 0.38), color="#c084fc", lw=2.2)
    ax2.set_xlim(min_x - 1, max_x + 1)
    ax2.set_ylim(min_y - 1, max_y + 1)
    ax2.set_zlim(-0.5, total_h + 0.5)
    ax2.tick_params(colors="#94a3b8", labelsize=7.5)
    ax2.xaxis.pane.fill = False
    ax2.yaxis.pane.fill = False
    ax2.zaxis.pane.fill = False
    ax2.set_title(f"3D ISOMETRIC RCC FRAME (G+{n_fl - 1})", color="#10b981", fontsize=9.5, fontweight="bold")
    plt.tight_layout()
    st.pyplot(fig)

with tab2:
    st.subheader("🏛️ Tributary Area & Axial Load Capacity Check (IS 456:2000)")
    st.dataframe(col_check_df, use_container_width=True)

with tab3:
    st.subheader("1️⃣ Detailed Measurement Sheet (L × B × D)")
    st.dataframe(meas_df, use_container_width=True)
    st.subheader("2️⃣ Bar Bending Schedule (IS 2502)")
    st.dataframe(bbs_df, use_container_width=True)
    st.subheader("3️⃣ Abstract of Cost (TN PWD SOR)")
    st.dataframe(abs_df, use_container_width=True)

doc = ezdxf.new("R2010")
msp = doc.modelspace()
for name, c in (("A-WALL-OUTER", 4), ("A-WALL-INNER", 3), ("S-COLS", 1), ("S-FOOTINGS", 2), ("S-GRID", 8), ("A-TEXT-DIMS", 7)):
    doc.layers.add(name=name, color=c)

for i, gx in enumerate(x_grids):
    msp.add_line((gx, min_y - 1.0), (gx, max_y + 1.0), dxfattribs={"layer": "S-GRID"})
    msp.add_circle((gx, max_y + 1.45), 0.30, dxfattribs={"layer": "S-GRID"})
    gt = msp.add_text(chr(65 + i), dxfattribs={"height": 0.22, "layer": "A-TEXT-DIMS"})
    gt.dxf.insert = (gx - 0.08, max_y + 1.34)

for j, gy in enumerate(y_grids):
    msp.add_line((min_x - 1.0, gy), (max_x + 1.0, gy), dxfattribs={"layer": "S-GRID"})
    msp.add_circle((min_x - 1.45, gy), 0.30, dxfattribs={"layer": "S-GRID"})
    gt = msp.add_text(str(j + 1), dxfattribs={"height": 0.22, "layer": "A-TEXT-DIMS"})
    gt.dxf.insert = (min_x - 1.53, gy - 0.11)

for _, r in df.iterrows():
    x, y, w, d = float(r.get("X")), float(r.get("Y")), float(r.get("W")), float(r.get("D"))
    msp.add_lwpolyline(((x - 0.115, y - 0.115), (x + w + 0.115, y - 0.115), (x + w + 0.115, y + d + 0.115), (x - 0.115, y + d + 0.115)), close=True, dxfattribs={"layer": "A-WALL-OUTER"})
    msp.add_lwpolyline(((x + 0.115, y + 0.115), (x + w - 0.115, y + 0.115), (x + w - 0.115, y + d - 0.115), (x + 0.115, y + d - 0.115)), close=True, dxfattribs={"layer": "A-WALL-INNER"})
    t1 = msp.add_text(str(r.get("Room")).upper(), dxfattribs={"height": 0.18, "layer": "A-TEXT-DIMS"})
    t1.dxf.insert = (x + w * 0.20, y + d * 0.54)
    t2 = msp.add_text(f"{w:.2f}m x {d:.2f}m", dxfattribs={"height": 0.15, "layer": "A-TEXT-DIMS"})
    t2.dxf.insert = (x + w * 0.22, y + d * 0.36)

msp.add_line((min_x, min_y - 0.7), (max_x, min_y - 0.7), dxfattribs={"layer": "A-TEXT-DIMS"})
tw = msp.add_text(f"OVERALL WIDTH = {round(max_x - min_x, 2):.2f} m", dxfattribs={"height": 0.20, "layer": "A-TEXT-DIMS"})
tw.dxf.insert = ((min_x + max_x) / 2 - 1.4, min_y - 1.05)
td = msp.add_text(f"OVERALL DEPTH = {round(max_y - min_y, 2):.2f} m", dxfattribs={"height": 0.20, "layer": "A-TEXT-DIMS"})
td.dxf.insert = (max_x + 0.5, (min_y + max_y) / 2)

for idx, (cx, cy) in enumerate(all_cols, 1):
    msp.add_lwpolyline(((cx - footing_size / 2, cy - footing_size / 2), (cx + footing_size / 2, cy - footing_size / 2), (cx + footing_size / 2, cy + footing_size / 2), (cx - footing_size / 2, cy + footing_size / 2)), close=True, dxfattribs={"layer": "S-FOOTINGS"})
    c_pts = ((cx - col_w / 2, cy - col_d / 2), (cx + col_w / 2, cy - col_d / 2), (cx + col_w / 2, cy + col_d / 2), (cx - col_w / 2, cy + col_d / 2))
    msp.add_lwpolyline(c_pts, close=True, dxfattribs={"layer": "S-COLS"})
    hatch = msp.add_hatch(color=1, dxfattribs={"layer": "S-COLS"})
    hatch.paths.add_polyline_path(c_pts, is_closed=True)
    ct = msp.add_text(f"C{idx}", dxfattribs={"height": 0.13, "layer": "A-TEXT-DIMS"})
    ct.dxf.insert = (cx + col_w * 0.8, cy + col_d * 0.8)

leg_x, leg_y = max_x + 0.5, max_y - 0.5
msp.add_lwpolyline(((leg_x, leg_y - 2.4), (leg_x + 4.2, leg_y - 2.4), (leg_x + 4.2, leg_y + 0.3), (leg_x, leg_y + 0.3)), close=True, dxfattribs={"layer": "A-TEXT-DIMS"})
msp.add_text("STRUCTURAL SCHEDULE (IS 456)", dxfattribs={"height": 0.18, "layer": "A-TEXT-DIMS"}).dxf.insert = (leg_x + 0.2, leg_y)
msp.add_text(f"COLUMNS (C1-C{n_cols}): {int(col_w * 1000)}x{int(col_d * 1000)} mm", dxfattribs={"height": 0.15, "layer": "A-TEXT-DIMS"}).dxf.insert = (leg_x + 0.2, leg_y - 0.5)
msp.add_text(f"FOOTINGS: {footing_size:.2f}m x {footing_size:.2f}m PAD", dxfattribs={"height": 0.15, "layer": "A-TEXT-DIMS"}).dxf.insert = (leg_x + 0.2, leg_y - 1.0)
msp.add_text(f"CONCRETE GRADE: {g_tag}", dxfattribs={"height": 0.15, "layer": "A-TEXT-DIMS"}).dxf.insert = (leg_x + 0.2, leg_y - 1.5)
msp.add_text("MAIN STEEL: Fe550D TMT", dxfattribs={"height": 0.15, "layer": "A-TEXT-DIMS"}).dxf.insert = (leg_x + 0.2, leg_y - 2.0)

dxf_s = io.StringIO()
doc.write(dxf_s)
dxf_bytes = dxf_s.getvalue().encode("utf-8")

xlsx_b = io.BytesIO()
with pd.ExcelWriter(xlsx_b, engine="openpyxl") as writer:
    meas_df.to_excel(writer, sheet_name="1_Measurement_Sheet", index=False)
    bbs_df.to_excel(writer, sheet_name="2_Bar_Bending_Schedule", index=False)
    abs_df.to_excel(writer, sheet_name="3_Abstract_of_Cost", index=False)

st.markdown("---")
dl1, dl2 = st.columns(2)
with dl1:
    st.download_button("📥 Download Clean AutoCAD File (.DXF)", data=dxf_bytes, file_name="Sketch2CAD_IS_PRO_Clean.dxf", mime="application/dxf", type="primary", use_container_width=True)
with dl2:
    st.download_button("📊 Download 3-Sheet QS Excel (.XLSX)", data=xlsx_b.getvalue(), file_name="Sketch2CAD_IS_PRO_QS_Estimate.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
