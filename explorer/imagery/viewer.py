"""Streamlit panel for inspecting a selected validation matchup."""
import json
from pathlib import Path

import streamlit as st
import pandas as pd

from .geometry import scene_bbox
from .gibs import annotate_rgb, fetch_rgb
from .review import active_uid, review_rows
from .worldview import worldview_url

CONFIG = json.loads(Path(__file__).with_name("config.json").read_text())


@st.cache_data(ttl=86400, max_entries=100, show_spinner=False)
def cached_rgb(date, layer, bbox, width, height):
    return fetch_rgb(date, layer, bbox, width, height)


def render_rgb(population, focus, selected, all_products=None, screened=None, product_labels=None, rank_population=None, primary_product=None):
    ss = st.session_state
    st.subheader("Matchup RGB")
    if ss.pop("rgb_reset_scope", False):
        ss.rgb_scope = "Automatic"
    scope = st.selectbox("Review population", ["Automatic", "Highlighted", "Best |error|", "Worst |error|"],
                         key="rgb_scope", on_change=lambda: ss.update(rgb_uid=None), help="Rankings use individual absolute retrieval minus reference errors "
                         "in the current screened population, independently of the station ranking.")
    percent = st.slider("Matchup percentage", 1, 100, 5, key="rgb_percent", on_change=lambda: ss.update(rgb_uid=None)) if scope in (
        "Best |error|", "Worst |error|") else 5
    ranking = scope in ('Best |error|','Worst |error|')
    if ranking and primary_product is not None: st.caption('Ranking product: '+(product_labels or {}).get(primary_product,primary_product))
    review_source=rank_population if ranking and rank_population is not None else population
    rows = review_rows(review_source, focus, selected.uid.tolist(), ss.get("rgb_review_ids", []), scope, percent)
    if rows.empty:
        st.info("Select a scatter point, station, or highlighted group, or choose a best/worst error ranking.")
        return
    current = active_uid(rows, ss.get("rgb_uid"))
    ids = rows.uid.tolist()
    lookup = rows.set_index("uid")
    ss.rgb_uid = current
    ss.rgb_choice = current

    def label(uid):
        r = lookup.loc[uid]
        return f"{r.station} · {r.time:%Y-%m-%d %H:%M:%S} UTC · {(product_labels or {}).get(r.get('product'),r.get('product',''))} Δ {r.error:+.3f}"

    def choose():
        ss.rgb_uid = ss.rgb_choice

    def step(uid):
        ss.rgb_uid = uid

    i = ids.index(current)
    prev, nxt, count = st.columns([1, 1, 2])
    prev.button("Previous", key="rgb_prev", disabled=i == 0,
                on_click=step, args=(ids[max(0, i-1)],))
    nxt.button("Next", key="rgb_next", disabled=i == len(ids)-1,
               on_click=step, args=(ids[min(len(ids)-1, i+1)],))
    count.caption(f"Matchup {i+1:,} / {len(ids):,}")
    uid = st.selectbox("Review matchup", ids, format_func=label, key="rgb_choice", on_change=choose)
    row = lookup.loc[uid]
    lon, lat = float(row.longitude), float(row.latitude)
    date = row.time.strftime("%Y-%m-%d")

    cols = st.columns(3)
    for c, name, val in zip(cols, ["Satellite", "AERONET", "Difference"],
                            [row.satellite, row.reference, row.error]):
        c.metric(name, f"{val:.4f}")
    st.caption(f"{row.get('station_label',row.station)} · {row.time:%Y-%m-%d %H:%M:%S} UTC · "
               f"{lat:.4f}°, {lon:.4f}° · {row.surface}")

    if all_products is not None and all_products['product'].nunique()>1:
        values=all_products.loc[all_products.uid.eq(uid)].copy()
        retained=set(screened.loc[screened.uid.eq(uid),'product']) if screened is not None else set(values['product'])
        values['screened']=values['product'].isin(retained)
        values=values.set_index('product').reindex(all_products['product'].unique()).reset_index()
        values['product']=values['product'].map(lambda p:(product_labels or {}).get(p,p))
        values['screened']=values['screened'].map({True:'Retained',False:'Excluded'}).fillna('Unavailable')
        cols=['product','reference','satellite','error','screened']
        st.dataframe(values[[c for c in cols if c in values]],hide_index=True,use_container_width=True)
        st.caption('All supplied selected-product values for this exact matchup. Excluded values are shown for inspection only.')
    shared=['granule','i','j','chi2','nv_ref','nv_dolp']
    if any(pd.notna(row.get(c)) for c in shared):
        st.caption(' · '.join(f'{c}={row[c]}' for c in shared if c in row and pd.notna(row[c])))
    layers, extents = CONFIG["layers"], CONFIG["extents"]
    a, b = st.columns(2)
    layer = a.selectbox("Imagery", list(layers), format_func=layers.get,
                        index=list(layers).index(CONFIG["default_layer"]), key="rgb_layer")
    extent = b.selectbox("Scene extent", list(extents),
                         index=list(extents).index(CONFIG["default_extent"]), key="rgb_extent")
    bbox = scene_bbox(lon, lat, extents[extent])
    height = CONFIG["height"] if extents[extent] is None else CONFIG["width"]
    show_window = st.checkbox("Show approximate matchup window", key="rgb_window")
    window_km = st.number_input("Approximate window width (km)", min_value=1., max_value=200.,
                                value=25., step=1., key="rgb_window_km") if show_window else None
    st.caption("Daily browse imagery; the timestamp above is the exact validation matchup, "
               "not a verified image granule time. Red marker = station; orange box, if enabled, "
               "is an approximate geographic window, not the measured pixel footprint.")
    st.link_button("Open in NASA Worldview", worldview_url(lon, lat, row.time, layer, bbox))
    if not st.toggle("Load RGB imagery", value=True, key="rgb_enabled"):
        return
    try:
        with st.spinner("Loading NASA GIBS imagery…"):
            raw = cached_rgb(date, layer, bbox, CONFIG["width"], height)
            annotated = annotate_rgb(raw, lon, lat, bbox, window_km)
    except (OSError, ValueError):
        st.warning("GIBS imagery could not be loaded for this date/layer/region. "
                   "Check network access, try a different layer, or open Worldview.")
        if st.button("Retry imagery", key="rgb_retry"):
            st.rerun()
        return
    st.image(annotated, caption=f"{layers[layer]} · {date} · NASA GIBS / ESDIS",
             use_container_width=True)
    st.download_button("Download RGB PNG", annotated, f"rgb_{layer}_{date}_{uid}.png", "image/png")
