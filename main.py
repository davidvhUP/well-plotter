"""
384-Well Plate Designer
------------------------
A Streamlit app for visually designing a volume-distribution pattern across a
standard 384-well plate (16 rows A-P x 24 columns 1-24) and exporting the
result as a long-format CSV that can be consumed directly by an Opentrons
Flex protocol via a CSV runtime parameter (add_csv_file / parse_as_csv()).

Run locally with:
    streamlit run plate_designer_app.py
"""

from io import StringIO

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
ROWS = list("ABCDEFGHIJKLMNOP")          # 16 rows
COLS = list(range(1, 25))                # 24 columns
COL_LABELS = [str(c) for c in COLS]      # dataframe column names as strings

st.set_page_config(page_title="384-Well Plate Designer", layout="wide")

# --------------------------------------------------------------------------
# Session state
# --------------------------------------------------------------------------
if "plate" not in st.session_state:
    st.session_state.plate = pd.DataFrame(0.0, index=ROWS, columns=COL_LABELS)

if "editor_version" not in st.session_state:
    # Bumped whenever we programmatically change the plate, so the
    # st.data_editor widget below is forced to re-read the new values
    # instead of clinging to its own cached widget state.
    st.session_state.editor_version = 0


def bump_editor():
    st.session_state.editor_version += 1


# --------------------------------------------------------------------------
# Sidebar: quick-fill tools
# --------------------------------------------------------------------------
with st.sidebar:
    st.header("Quick-fill tools")
    default_vol = st.number_input("Volume to apply (µL)", min_value=0.0, value=25.0, step=1.0)

    st.subheader("Apply to a range")
    r1, r2 = st.select_slider("Row range", options=ROWS, value=(ROWS[0], ROWS[-1]))
    c1, c2 = st.select_slider("Column range", options=COLS, value=(COLS[0], COLS[-1]))
    if st.button("Fill range"):
        r_start, r_end = sorted((ROWS.index(r1), ROWS.index(r2)))
        c_start, c_end = sorted((COLS.index(c1), COLS.index(c2)))
        for r in ROWS[r_start:r_end + 1]:
            for c in COL_LABELS[c_start:c_end + 1]:
                st.session_state.plate.loc[r, c] = default_vol
        bump_editor()

    st.subheader("Patterns")
    pcol1, pcol2 = st.columns(2)
    with pcol1:
        if st.button("Fill all"):
            st.session_state.plate.loc[:, :] = default_vol
            bump_editor()
        if st.button("Checkerboard"):
            for i, r in enumerate(ROWS):
                for j, c in enumerate(COL_LABELS):
                    st.session_state.plate.loc[r, c] = default_vol if (i + j) % 2 == 0 else 0.0
            bump_editor()
    with pcol2:
        if st.button("Clear all"):
            st.session_state.plate.loc[:, :] = 0.0
            bump_editor()
        if st.button("Border only"):
            st.session_state.plate.loc[:, :] = 0.0
            for c in COL_LABELS:
                st.session_state.plate.loc[ROWS[0], c] = default_vol
                st.session_state.plate.loc[ROWS[-1], c] = default_vol
            for r in ROWS:
                st.session_state.plate.loc[r, COL_LABELS[0]] = default_vol
                st.session_state.plate.loc[r, COL_LABELS[-1]] = default_vol
            bump_editor()

    if st.button("Left → right gradient"):
        for j, c in enumerate(COL_LABELS):
            vol = round(default_vol * (j + 1) / len(COL_LABELS), 2)
            st.session_state.plate.loc[:, c] = vol
        bump_editor()

    st.divider()
    st.subheader("Import a saved design")
    uploaded = st.file_uploader("Load design CSV (Well, Volume_uL columns)", type="csv")
    if uploaded is not None:
        try:
            df_in = pd.read_csv(uploaded)
            new_plate = pd.DataFrame(0.0, index=ROWS, columns=COL_LABELS)
            for _, row in df_in.iterrows():
                well = str(row["Well"]).strip().upper()
                r, c = well[0], well[1:]
                if r in ROWS and c in COL_LABELS:
                    new_plate.loc[r, c] = float(row["Volume_uL"])
            st.session_state.plate = new_plate
            bump_editor()
            st.success("Design loaded into the grid below.")
        except Exception as exc:
            st.error(f"Could not parse that file: {exc}")

# --------------------------------------------------------------------------
# Main: editable grid ("draw" the design)
# --------------------------------------------------------------------------
st.title("384-Well Plate Designer")
st.caption(
    "Design a volume-distribution pattern for a 384-well plate (16 x 24) and "
    "export it as a CSV for an Opentrons Flex protocol."
)

st.subheader("1. Draw your design")
st.caption(
    "Values are µL per well. Type directly, paste a block copied from Excel, "
    "or drag the fill handle to extend a value — or use the quick-fill tools "
    "in the sidebar for whole rows, columns, or patterns."
)

edited = st.data_editor(
    st.session_state.plate,
    use_container_width=True,
    height=620,
    column_config={
        col: st.column_config.NumberColumn(col, min_value=0.0, step=1.0, format="%.1f")
        for col in COL_LABELS
    },
    key=f"plate_editor_{st.session_state.editor_version}",
)
st.session_state.plate = edited

# --------------------------------------------------------------------------
# Visual preview (heatmap)
# --------------------------------------------------------------------------
st.subheader("2. Preview")

z = st.session_state.plate.values
fig = go.Figure(
    data=go.Heatmap(
        z=z,
        x=COL_LABELS,
        y=ROWS,
        colorscale="Blues",
        hovertemplate="Well %{y}%{x}<br>Volume: %{z:.1f} µL<extra></extra>",
        colorbar=dict(title="µL"),
        zmin=0,
    )
)
fig.update_yaxes(autorange="reversed")  # so row A renders at the top
fig.update_xaxes(side="top", type="category")
fig.update_layout(height=480, margin=dict(l=10, r=10, t=30, b=10))
st.plotly_chart(fig, use_container_width=True)

wells_used = int((z > 0).sum())
total_volume = float(z.sum())
m1, m2, m3 = st.columns(3)
m1.metric("Wells with liquid", f"{wells_used} / 384")
m2.metric("Total volume", f"{total_volume:.1f} µL")
m3.metric("Max well volume", f"{z.max():.1f} µL")

# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
st.subheader("3. Export for Opentrons Flex")

include_empty = st.checkbox("Include empty (0 µL) wells in the export", value=False)

records = []
for r in ROWS:
    for c_label, c_num in zip(COL_LABELS, COLS):
        vol = float(st.session_state.plate.loc[r, c_label])
        if vol > 0 or include_empty:
            records.append(
                {
                    "Well": f"{r}{c_num}",
                    "Row": r,
                    "Column": c_num,
                    "Volume_uL": round(vol, 2),
                }
            )

export_df = pd.DataFrame(records, columns=["Well", "Row", "Column", "Volume_uL"])
st.dataframe(export_df, use_container_width=True, height=220)

csv_buffer = StringIO()
export_df.to_csv(csv_buffer, index=False)

st.download_button(
    "Download design as CSV",
    data=csv_buffer.getvalue(),
    file_name="plate_384_design.csv",
    mime="text/csv",
    type="primary",
)

st.caption(
    "This CSV has the columns Well, Row, Column, Volume_uL. Well names "
    "(e.g. A1, P24) match the naming used by Opentrons 384-well labware "
    "definitions, so it can be read directly with `parse_as_csv()` inside "
    "a Flex protocol's `add_csv_file` runtime parameter."
)
