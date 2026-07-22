"""
384-Well Plate Designer (streamlined)
--------------------------------------
Click a well to toggle it, or click-and-drag across wells to paint a
pattern quickly - like a tiny pixel editor shaped like a 384-well plate.
Every painted well gets the same standard volume (25 uL by default).
Export the pattern as a CSV for an Opentrons Flex protocol.

Run with:
    streamlit run plate_designer_app.py
"""

from io import StringIO

import pandas as pd
import streamlit as st

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
ROW_LABELS = list("ABCDEFGHIJKLMNOP")  # 16 rows
N_ROWS = len(ROW_LABELS)
N_COLS = 24
DEFAULT_VOLUME_UL = 25.0
GRID_KEY = "plate_grid"

st.set_page_config(page_title="384-Well Plate Designer", layout="centered")


def empty_grid():
    return [[0] * N_COLS for _ in range(N_ROWS)]


# --------------------------------------------------------------------------
# Custom component: an interactive, click/drag-paintable plate grid
# Built with Streamlit Custom Components v2 (st.components.v2.component)
# --------------------------------------------------------------------------
_GRID_CSS = """
.plate-root {
  display: grid;
  gap: 3px;
  user-select: none;
  -webkit-user-select: none;
  font-family: var(--st-font, sans-serif);
  width: 100%;
  max-width: 760px;
  margin: 0 auto;
}
.corner { }
.col-header, .row-header {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 600;
  color: var(--st-text-color, #444);
}
.well {
  aspect-ratio: 1 / 1;
  border-radius: 50%;
  background: var(--st-secondary-background-color, #eee);
  border: 1px solid var(--st-border-color, rgba(0,0,0,0.15));
  cursor: pointer;
  box-sizing: border-box;
  transition: background-color 60ms ease, border-color 60ms ease;
}
.well:hover {
  border-color: var(--st-primary-color, #ff4b4b);
}
.well.on {
  background: var(--st-primary-color, #ff4b4b);
  border-color: var(--st-primary-color, #ff4b4b);
}
"""

_GRID_JS = """
const instances = new WeakMap();

export default function (component) {
  const { data, parentElement, setStateValue } = component;
  const rows = data.rows;
  const cols = data.cols;
  const rowLabels = data.row_labels;

  let state = instances.get(parentElement);

  if (!state) {
    const root = document.createElement("div");
    root.className = "plate-root";
    root.style.gridTemplateColumns = `28px repeat(${cols}, 1fr)`;
    root.style.gridTemplateRows = `20px repeat(${rows}, auto)`;
    parentElement.appendChild(root);

    const corner = document.createElement("div");
    corner.className = "corner";
    root.appendChild(corner);

    for (let c = 0; c < cols; c++) {
      const h = document.createElement("div");
      h.className = "col-header";
      h.textContent = String(c + 1);
      root.appendChild(h);
    }

    const cellEls = [];
    for (let r = 0; r < rows; r++) {
      const rh = document.createElement("div");
      rh.className = "row-header";
      rh.textContent = rowLabels[r];
      root.appendChild(rh);

      const rowArr = [];
      for (let c = 0; c < cols; c++) {
        const cell = document.createElement("div");
        cell.className = "well";
        root.appendChild(cell);
        rowArr.push(cell);
      }
      cellEls.push(rowArr);
    }

    state = {
      grid: data.grid.map((row) => row.slice()),
      cellEls,
      rows,
      cols,
      painting: false,
      paintValue: 1,
    };
    instances.set(parentElement, state);

    const paintCell = (r, c, value) => {
      if (state.grid[r][c] === value) return;
      state.grid[r][c] = value;
      state.cellEls[r][c].classList.toggle("on", value === 1);
    };

    const beginPaint = (r, c) => {
      const newVal = state.grid[r][c] ? 0 : 1;
      state.painting = true;
      state.paintValue = newVal;
      paintCell(r, c, newVal);
    };

    const continuePaint = (r, c) => {
      if (state.painting) paintCell(r, c, state.paintValue);
    };

    const endPaint = () => {
      if (state.painting) {
        state.painting = false;
        setStateValue("grid", state.grid);
      }
    };

    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const el = cellEls[r][c];
        el.addEventListener("mousedown", (e) => {
          e.preventDefault();
          beginPaint(r, c);
        });
        el.addEventListener("mouseenter", () => continuePaint(r, c));
        el.addEventListener(
          "touchstart",
          (e) => {
            e.preventDefault();
            beginPaint(r, c);
          },
          { passive: false }
        );
      }
    }

    root.addEventListener(
      "touchmove",
      (e) => {
        if (!state.painting) return;
        e.preventDefault();
        const touch = e.touches[0];
        const target =
          (parentElement.elementFromPoint &&
            parentElement.elementFromPoint(touch.clientX, touch.clientY)) ||
          document.elementFromPoint(touch.clientX, touch.clientY);
        if (target && target.classList && target.classList.contains("well")) {
          const r = cellEls.findIndex((row) => row.includes(target));
          if (r >= 0) {
            const c = cellEls[r].indexOf(target);
            continuePaint(r, c);
          }
        }
      },
      { passive: false }
    );

    window.addEventListener("mouseup", endPaint);
    window.addEventListener("touchend", endPaint);

    state.cleanup = () => {
      window.removeEventListener("mouseup", endPaint);
      window.removeEventListener("touchend", endPaint);
    };
  }

  // True sync: reflect Python-side changes (e.g. "Clear all") whenever
  // we are not in the middle of an active drag gesture.
  if (!state.painting) {
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const val = data.grid[r][c];
        if (state.grid[r][c] !== val) {
          state.grid[r][c] = val;
          state.cellEls[r][c].classList.toggle("on", val === 1);
        }
      }
    }
  }

  return state.cleanup;
}
"""

_PLATE_COMPONENT = st.components.v2.component(
    "plate_384_paint_grid",
    css=_GRID_CSS,
    js=_GRID_JS,
)


def plate_paint_grid(*, key, default_grid):
    """Mount the paintable plate grid and return its current 0/1 matrix."""
    component_state = st.session_state.get(key, {})
    current_grid = component_state.get("grid", default_grid)

    result = _PLATE_COMPONENT(
        key=key,
        data={
            "grid": current_grid,
            "rows": N_ROWS,
            "cols": N_COLS,
            "row_labels": ROW_LABELS,
        },
        on_grid_change=lambda: None,
    )
    # On the very first run (before any click/drag has happened yet), the
    # component hasn't emitted a state value, so result.grid is None.
    return result.grid if result.grid is not None else current_grid


# --------------------------------------------------------------------------
# Sidebar - kept minimal on purpose
# --------------------------------------------------------------------------
with st.sidebar:
    st.header("Plate Designer")
    if st.button("Clear all wells", width="stretch"):
        st.session_state.setdefault(GRID_KEY, {})["grid"] = empty_grid()

    with st.expander("Load a saved design"):
        uploaded = st.file_uploader("Design CSV (Well column)", type="csv", label_visibility="collapsed")
        if uploaded is not None:
            try:
                df_in = pd.read_csv(uploaded)
                new_grid = empty_grid()
                for well in df_in["Well"].astype(str):
                    well = well.strip().upper()
                    r_label, c_label = well[0], well[1:]
                    if r_label in ROW_LABELS and c_label.isdigit():
                        r = ROW_LABELS.index(r_label)
                        c = int(c_label) - 1
                        if 0 <= c < N_COLS:
                            new_grid[r][c] = 1
                st.session_state.setdefault(GRID_KEY, {})["grid"] = new_grid
                st.success("Design loaded.")
            except Exception as exc:
                st.error(f"Could not parse that file: {exc}")

# --------------------------------------------------------------------------
# Main: draw the design
# --------------------------------------------------------------------------
st.title("384-Well Plate Designer")
st.caption("Click a well to toggle it, or click and drag to paint a pattern.")

grid = plate_paint_grid(key=GRID_KEY, default_grid=empty_grid())

wells_used = sum(sum(row) for row in grid)
st.caption(f"**{wells_used} / {N_ROWS * N_COLS}** wells filled")

# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
st.divider()
st.subheader("Export for Opentrons Flex")

volume_per_well = st.number_input(
    "Volume per well (µL)", min_value=0.0, value=DEFAULT_VOLUME_UL, step=1.0
)

records = [
    {
        "Well": f"{ROW_LABELS[r]}{c + 1}",
        "Row": ROW_LABELS[r],
        "Column": c + 1,
        "Volume_uL": volume_per_well,
    }
    for r in range(N_ROWS)
    for c in range(N_COLS)
    if grid[r][c]
]

export_df = pd.DataFrame(records, columns=["Well", "Row", "Column", "Volume_uL"])

csv_buffer = StringIO()
export_df.to_csv(csv_buffer, index=False)

st.download_button(
    "Download design as CSV",
    data=csv_buffer.getvalue(),
    file_name="plate_384_design.csv",
    mime="text/csv",
    type="primary",
    disabled=wells_used == 0,
)

with st.expander(f"Preview export ({len(export_df)} wells)"):
    st.dataframe(export_df, width="stretch", height=220)
