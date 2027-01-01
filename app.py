import streamlit as st, pandas as pd, matplotlib.pyplot as plt, matplotlib.patches as patches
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
st.caption("AI Vision Floor Plan Parser • 2D/3D RCC Framing • IS 456:2000 Load Check • 6-Layer AutoCAD (.DXF) & 3-Sheet QS Excel (.XLSX) | By Anusri R (B.E. Civil, SKCET)")

st.sidebar.header("⚙️ IS 456:2000 Settings")
preset_choice = st.sidebar.selectbox("Building Preset", tuple(PRESETS.keys()))
if st.session_state.get("last_preset") != preset_choice:
    st.session_state["rooms_df"] = pd.DataFrame(PRESETS.get(preset_choice), columns=("Room", "X", "Y", "W", "D"))
    st.session_state["last_preset"] = preset_choice
col_size = st.sidebar.selectbox("RCC Column (mm)", ("230 x 300", "230 x 380", "300 x 300", "300 x 450"))
concrete_grade = st.sidebar.selectbox("Concrete Grade", ("M20 (1:1.5:3)", "M25 (1:1:2)", "M30 (Design Mix)"))
n_fl = st.sidebar.selectbox("Storeys (G+1 = 2)", (1, 2, 3), index=1)
footing_size = st.sidebar.slider("Footing Size (m)", 1.0, 2.2, 1.2, 0.1)
max_span = st.sidebar.slider("Max Safe Span (m)", 3.0, 5.5, 4.2, 0.1)
story_h = st.sidebar.number_input("Floor Height (m)", 2.8, 4.2, 3.0, 0.1)
api_key = st.sidebar.text_input("🤖 Gemini API Key", type="password")

c1, c2 = st.columns((1, 1.5))
with c1:
    st.subheader("1️⃣ Upload Sketch")
    up_img = st.file_uploader("Upload paper plan (JPG/PNG)", type=("png", "jpg", "jpeg"))
    if up_img is not None:
        pil_img = Image.open(up_img)
        st.image(pil_img, use_container_width=True)
        if st.button("🤖 Extract Room Grid (AI Vision)", type="primary", use_container_width=True):
            if not api_key.strip(): st.error("Paste Gemini API Key in sidebar!")
            else:
                try:
                    client = genai.Client(api_key=api_key.strip())
                    prompt = 'Convert this floor plan sketch into a clean non-overlapping rectangular grid of rooms (round to 0.5m, min 2.0m). Return ONLY a JSON array with keys: "Room", "X", "Y", "W", "D".'
                    res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=(prompt, pil_img), config=types.GenerateContentConfig(response_mime_type="application/json"))
                    st.session_state["rooms_df"] = pd.DataFrame(json.loads(res.text))
                    st.success("Rooms extracted!")
                except Exception as e: st.error(f"AI Error: {e}")

with c2:
    st.subheader("2️⃣ Room Dimensions (Editable)")
    df = st.data_editor(st.session_state.get("rooms_df"), num_rows="dynamic", use_container_width=True)

for c in ("X", "Y", "W", "D"): df[c] = pd.to_numeric(df[c], errors="coerce")
df = df.dropna()
col_w, col_d = int(col_size.split(" x ").pop(0)) / 1000.0, int(col_size.split(" x ").pop(1)) / 1000.0
fck = int(concrete_grade.split().pop(0).replace("M", ""))
rate_mult, total_h, g_tag = {20: 1.0, 25: 1.08, 30: 1.16}.get(fck, 1.0), story_h * n_fl, concrete_grade.split().pop(0)

corners, segs = set(), []
for _, r in df.iterrows():
    x, y, w, d = float(r.get("X")), float(r.get("Y")), float(r.get("W")), float(r.get("D"))
    pts = ((round(x,2),round(y,2)), (round(x+w,2),round(y,2)), (round(x+w,2),round(y+d,2)), (round(x,2),round(y+d,2)))
    corners.update(pts); segs.extend(((pts[0],pts[1]), (pts[1],pts[2]), (pts[2],pts[3]), (pts[3],pts[0])))

p_cols = []
for cx, cy in sorted(list(corners)):
    if not any(math.hypot(cx - px, cy - py) < 0.65 for px, py in p_cols): p_cols.append((cx, cy))
i_cols, alerts, seen = [], [], set()
for a, b in segs:
    edge = tuple(sorted((a, b)))
    if edge in seen: continue
    seen.add(edge); span = math.hypot(b[0] - a[0], b[1] - a[1])
    if span > max_span:
        div = math.ceil(span / max_span)
        alerts.append(f"Span {span:.2f}m > {max_span}m -> Added {div-1} intermediate col(s)")
        for i in range(1, div):
            pt = (round(a[0] + (b[0] - a[0]) * i / div, 2), round(a[1] + (b[1] - a[1]) * i / div, 2))
            if not any(math.hypot(pt[0] - qx, pt[1] - qy) < 0.65 for qx, qy in p_cols + i_cols): i_cols.append(pt)

all_cols, n_cols = p_cols + i_cols, len(p_cols) + len(i_cols)
area, w_len = round(sum(df["W"] * df["D"]), 2), round(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in seen), 2)
min_x, max_x, min_y, max_y = float(df["X"].min()), float((df["X"] + df["W"]).max()), float(df["Y"].min()), float((df["Y"] + df["D"]).max())

Ag = (col_w * 1000) * (col_d * 1000)
safe_pu = round((0.4 * fck * (0.985 * Ag) + 0.67 * 550 * (0.015 * Ag)) / 1000.0, 1)
col_check_df = pd.DataFrame([{"Col": f"C{i}", "Coord": f"({cx},{cy})", "Trib(m²)": round((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1),2), "Load Pu(kN)": round((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1)*12.5*n_fl,1), "Cap(kN)": safe_pu, "Util%": round(((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1)*12.5*n_fl/safe_pu)*100,1), "Status": "SAFE" if ((area/n_cols)*(1.25 if i<=len(p_cols) else 1.1)*12.5*n_fl/safe_pu)*100<=95 else "RESIZE"} for i, (cx, cy) in enumerate(all_cols, 1)])

exc_l = round(footing_size + 0.3, 2)
q_exc, q_pcc, q_ftg, q_col = round(n_cols*exc_l**2*1.5,2), round(n_cols*exc_l**2*0.15,2), round(n_cols*footing_size**2*0.45,2), round(n_cols*col_w*col_d*(total_h+1.35),2)
q_bm, q_slb, q_brk, q_pls = round(w_len*0.23*0.45*n_fl,2), round(area*0.15*n_fl,2), round(w_len*0.23*(story_h-0.45)*n_fl,2), round(w_len*2*story_h*n_fl,2)
meas_df = pd.DataFrame(((1,"Earthwork Excavation",n_cols,exc_l,exc_l,1.5,q_exc,"cum"),(2,"PCC (1:4:8) Bed",n_cols,exc_l,exc_l,0.15,q_pcc,"cum"),(3,f"RCC ({g_tag}) Footings",n_cols,footing_size,footing_size,0.45,q_ftg,"cum"),(4,f"RCC ({g_tag}) Columns",n_cols,col_w,col_d,round(total_h+1.35,2),q_col,"cum"),(5,f"RCC ({g_tag}) Beams",n_fl,w_len,0.23,0.45,q_bm,"cum"),(6,f"RCC ({g_tag}) Roof Slab",n_fl,round(math.sqrt(area),2),round(math.sqrt(area),2),0.15,q_slb,"cum"),(7,"Brick Masonry CM 1:6",n_fl,w_len,0.23,round(story_h-0.45,2),q_brk,"cum"),(8,"12mm Plastering CM 1:5",n_fl*2,w_len,1.0,story_h,q_pls,"sqm")), columns=("Sl.No","Description","Nos","L(m)","B(m)","D/H(m)","Qty","Unit"))

nf_b, nt_b = int(round((footing_size-0.1)/0.15))+1, int(round((total_h+1.35)/0.15))+1
bbs_df = pd.DataFrame((("Footings","F1 Mesh",12,n_cols*nf_b*2,round(footing_size+0.08,2),round(n_cols*nf_b*2*(footing_size+0.08)*0.889,1)),("Columns","C1 Main",16,n_cols*6,round(total_h+1.95,2),round(n_cols*6*(total_h+1.95)*1.58,1)),("Columns","C2 Ties",8,n_cols*nt_b,round(2*(col_w+col_d)+0.16,2),round(n_cols*nt_b*(2*(col_w+col_d)+0.16)*0.395,1)),("Beams","B1 Bars",12,n_fl*4,round(w_len*1.12,2),round(n_fl*4*w_len*1.12*0.889,1)),("Slabs","S1 Mesh",10,n_fl,round(area*12.5,2),round(n_fl*area*12.5*0.617,1))), columns=("Member","Mark","Dia(mm)","Total Bars","Cut Len(m)","Steel Wt(kg)"))
tot_steel, tot_conc = round(bbs_df["Steel Wt(kg)"].sum(), 1), round(q_ftg + q_col + q_bm + q_slb, 2)

abs_items = [(1,"Earthwork Excavation",q_exc,"cum",380,round(q_exc*380)),(2,"PCC 1:4:8 Bed",q_pcc,"cum",5400,round(q_pcc*5400)),(3,f"RCC ({g_tag}) Footings",q_ftg,"cum",round(7400*rate_mult),round(q_ftg*7400*rate_mult)),(4,f"RCC ({g_tag}) Columns",q_col,"cum",round(8600*rate_mult),round(q_col*8600*rate_mult)),(5,f"RCC ({g_tag}) Beams",q_bm,"cum",round(8400*rate_mult),round(q_bm*8400*rate_mult)),(6,f"RCC ({g_tag}) Slabs",q_slb,"cum",round(8100*rate_mult),round(q_slb*8100*rate_mult)),(7,"Fe550D TMT Rebar",tot_steel,"kg",78,round(tot_steel*78)),(8,"Brick Masonry",q_brk,"cum",6800,round(q_brk*6800)),(9,"Cement Plastering",q_pls,"sqm",340,round(q_pls*340))]
sub_t = sum(r[5] for r in abs_items); cont = round(sub_t * 0.05); grand_t = sub_t + cont
abs_items.extend((("-","Sub-Total","-","-","-",sub_t),("-","5% Contingencies","-","-","-",cont),("-","GRAND TOTAL COST","-","-","-",grand_t)))
abs_df = pd.DataFrame(abs_items, columns=("Sl.No","Item Description","Qty","Unit","Rate(Rs)","Amount(Rs)"))

st.markdown("---")
m1, m2, m3, m4 = st.columns(4)
m1.metric("RCC Columns", f"{n_cols} Nos"); m2.metric("RCC Concrete", f"{tot_conc} m³"); m3.metric("Steel (Fe550D)", f"{tot_steel} kg"); m4.metric("Grand Total Cost", f"₹ {grand_t:,}")
if alerts:
    for a in alerts: st.warning(f"⚠️ {a}")
else: st.success(f"✅ IS 456:2000 Passed: Max span <= {max_span}m | Safe Column Pu = {safe_pu} kN")

tab1, tab2, tab3 = st.tabs(("📐 1. 2D/3D Structural CAD Viewport", "🛡️ 2. IS 456 Column Load Check", "📋 3. Detailed QS Measurement, BBS & Exports"))
with tab1:
    fig = plt.figure(figsize=(13, 5.6)); fig.patch.set_facecolor("#0b0f19")
    ax1 = fig.add_subplot(121); ax1.set_facecolor("#0f172a")
    x_grids, y_grids = sorted(list(set(round(c[0], 1) for c in all_cols))), sorted(list(set(round(c[1], 1) for c in all_cols)))
    for i, gx in enumerate(x_grids):
        ax1.axvline(gx, color="#334155", ls="-.", lw=0.7); ax1.text(gx, max_y+0.9, chr(65+i), color="#38bdf8", fontsize=8, ha="center", bbox=dict(boxstyle="circle,pad=0.2", fc="#1e293b", ec="#38bdf8"))
    for j, gy in enumerate(y_grids):
