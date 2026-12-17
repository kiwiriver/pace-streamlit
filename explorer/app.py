from pathlib import Path
import os
import hashlib
import numpy as np
import pandas as pd
import streamlit as st
from data import discover,load,screen,load_upload,products,PRODUCT_LABELS,screen_products,matchup_table
from metrics import stats,station_stats,time_groups,temporal
from plots import map_fig,scatter,series,BLUE,ORANGE,PINK
from selection import map_selection,scatter_selection
from imagery.viewer import render_rgb
from locations import add_locations,station_labels

st.set_page_config(page_title='PACE Validation Explorer',layout='wide')
ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('MAPOL_DATA_DIR',str(ROOT/'data')))
@st.cache_data
def cached(path,mtime): return load(path)

def fmt(x): return f'{x:.4f}' if np.isfinite(x) else '—'
def cards(d):
    s=stats(d)
    for c,(label,v) in zip(st.columns(5),[('Matchups',f"{s['n']:,}"),('Sites',s['stations']),('Bias',fmt(s['bias'])),('RMSD',fmt(s['rmsd'])),('R',fmt(s['r']))]): c.metric(label,v)

def plot(fig,key,handler=None,review_mode=None,review_population=None):
    options=dict(key=key,use_container_width=True,theme=None,
                 config=dict(displaylogo=False,scrollZoom=True))
    if handler is not None:
        widget_key=f'{key}_{st.session_state.chart_epoch}'
        def callback():
            focus,ids=handler(st.session_state.get(widget_key,{}))
            if focus is not None: st.session_state.pending_focus=focus
            if ids is not None: st.session_state.pending_chosen=ids
            if review_mode and (focus is not None or ids is not None):
                # A map point represents a station, not an individual matchup.
                # A scatter/time-series point carries an exact row UID.
                review_ids = ids or []
                if review_mode == 'map' and review_population is not None:
                    if focus:
                        review_ids = review_population.loc[review_population.station.eq(focus),'uid'].tolist()
                    elif ids:
                        review_ids = review_population.loc[review_population.uid.isin(ids),'uid'].tolist()
                st.session_state.rgb_review_ids = review_ids
                st.session_state.rgb_uid = review_ids[0] if len(review_ids)==1 else None
                st.session_state.rgb_reset_scope = True
        options.update(key=widget_key,on_select=callback,selection_mode=('points','box','lasso'))
    return st.plotly_chart(fig,**options)

def matchup_columns(d):
    cols=['station','time','surface','product','reference','satellite','error','coverage',
          'chi2','nv_ref','nv_dolp','i','j','granule','city','country','location_inferred','n_pixels','n_reference','reference_aod550']
    return [c for c in cols if c in d]

def limit(g,metric):
    if product=='ssa550' and metric in ['reference','satellite'] and ssa_range is not None: return ssa_range
    if metric=='bias':
        m=max(.001,float(g.bias.abs().quantile(.98))); return -m,m
    if metric in ['reference','satellite']: return 0,max(.001,float(pd.concat([g.reference,g.satellite]).quantile(.98)))
    return 0,max(.001,float(g[metric].quantile(.98)))

st.title('PACE Validation Explorer')
st.caption('PACE polarimeter product validation and scientific exploration')
st.info('All results are preliminary and subject to revision.')
files=discover(DATA)
source=st.sidebar.radio('Data source',['Bundled / local dataset','Upload CSV'],index=0 if files else 1,key='data_source')
try:
    if source=='Upload CSV':
        upload=st.sidebar.file_uploader('Upload matchup CSV',type=['csv'],key='matchup_upload',
            help='Single or multi-product compact CSV. Files remain in this app session; only selected coordinates and dates are used for GIBS requests.')
        if upload is None:
            st.session_state.pop('uploaded_dataset',None)
            st.info('Upload a matchup CSV to begin, or select a bundled dataset if available.'); st.stop()
        payload=upload.getvalue()
        source_identity=('upload',upload.name,hashlib.sha256(payload).hexdigest())
        record=st.session_state.get('uploaded_dataset')
        if record is None or record[0]!=source_identity:
            st.session_state['uploaded_dataset']=(source_identity,load_upload(payload,upload.name))
        all_data=st.session_state['uploaded_dataset'][1]
    else:
        st.session_state.pop('uploaded_dataset',None)
        if not files:
            st.info('No internal datasets found. Upload a CSV or set MAPOL_DATA_DIR.'); st.stop()
        file=st.sidebar.selectbox('Dataset',files,format_func=lambda p:p.stem.replace('_matchups',''))
        source_identity=('local',str(file),file.stat().st_mtime_ns)
        all_data=cached(str(file),file.stat().st_mtime_ns)
except (ValueError, OSError, UnicodeError, pd.errors.ParserError) as exc:
    st.error(f'Cannot read matchup CSV: {exc}'); st.stop()
if all_data.empty: st.warning('Dataset has no valid matchups.'); st.stop()
available=products(all_data)
# Reset the product selector when switching files; no pooling across products.
if st.session_state.get('source_identity')!=source_identity:
    st.session_state.pop('selected_product',None)
    st.session_state.pop('selected_products',None)
    st.session_state.source_identity=source_identity
selected_products=st.sidebar.multiselect('Products',available,default=available,format_func=lambda p:PRODUCT_LABELS.get(p,p),key='selected_products')
if not selected_products: st.info('Select at least one product.'); st.stop()
if st.session_state.get('selected_product') not in selected_products:
    st.session_state.pop('selected_product',None)
product=st.sidebar.selectbox('Primary product (maps / rankings / temporal)',selected_products,format_func=lambda p:PRODUCT_LABELS.get(p,p),key='selected_product')
common=st.sidebar.radio('Matchup population',['Independent','Common'],key='matchup_population',disabled=len(selected_products)==1,
                        help='Common retains only linked matchups passing screening for every selected product.')=='Common' and len(selected_products)>1
d=all_data.loc[all_data['product'].isin(selected_products)].copy()
d['uid']=d.matchup_uid  # exact shared observation identifier within each product
dataset_identity=source_identity
st.caption('Primary product: '+PRODUCT_LABELS.get(product,product)+' · '+('Common' if common else 'Independent')+' matchup population')
if st.session_state.get('dataset')!=dataset_identity:
    for k in ['focus','chosen','pending_focus','pending_chosen','last_events','dates','surfaces','coverage','frame','time_mode','station_search','rgb_review_ids','rgb_uid','rgb_choice','rgb_scope','rgb_reset_scope','screen_chi2','max_chi2','rule_reference_aod550','rule_n_pixels','rule_n_reference','rule_nv_ref','rule_nv_dolp']:
        st.session_state.pop(k,None)
    st.session_state.dataset=dataset_identity
    st.session_state.chart_epoch=st.session_state.get('chart_epoch',0)+1
ss=st.session_state
show_locations=st.sidebar.checkbox('Show city and country with stations',value=False,key='show_locations',
    help='Use supplied city/country if present; otherwise use the nearest GeoNames populated place within 100 km (approximate, not a country-boundary lookup).')
labels={}
if show_locations:
    try:
        # Store results only in this session; uploaded coordinates never enter a shared cache.
        place_record=ss.get('place_record')
        if place_record is None or place_record[0]!=dataset_identity:
            ss.place_record=(dataset_identity,add_locations(all_data))
        d=ss.place_record[1].loc[ss.place_record[1]['product'].isin(selected_products)].copy()
        d['uid']=d.matchup_uid
    except (ImportError,OSError,ValueError) as exc:
        st.sidebar.warning(f'Offline location lookup unavailable: {exc}')
    labels=station_labels(d)
    d['station_label']=d.station.map(labels).fillna(d.station)
    st.sidebar.caption('Inferred city/country labels are approximate; near borders or offshore they may differ from the actual jurisdiction.')
else:
    ss.pop('place_record',None)
ss.setdefault('focus',''); ss.setdefault('chosen',[]); ss.setdefault('last_events',{}); ss.setdefault('chart_epoch',0)
if 'pending_focus' in ss: ss.focus=ss.pop('pending_focus'); ss.station_search=ss.focus
if 'pending_chosen' in ss: ss.chosen=ss.pop('pending_chosen')
surfaces=st.sidebar.multiselect('Surface',sorted(all_data.surface.unique()),default=sorted(all_data.surface.unique()),key='surfaces')
dates=st.sidebar.date_input('UTC date range',(all_data.time.min().date(),all_data.time.max().date()),min_value=all_data.time.min().date(),max_value=all_data.time.max().date(),key='dates')
has_coverage=d.coverage.notna().any()
if len(selected_products)>1 and any(not f.coverage.notna().any() for _,f in d.groupby('product')):
    st.sidebar.caption('A positive coverage threshold excludes products with no coverage information. Use 0% to inspect them.')
coverage=st.sidebar.slider('Minimum spatial coverage (%)',0,100,50 if has_coverage and all(f.coverage.notna().any() for _,f in d.groupby('product')) else 0,5,key='coverage',disabled=not has_coverage,help='Valid satellite pixels / available pixels within matchup window. Missing coverage is excluded when threshold > 0.')
rules=[]
product_rules={}
ssa_range=None
if 'ssa550' in selected_products:
    with st.sidebar.expander('SSA value range',expanded=True):
        lo=st.number_input('Minimum SSA',value=.6,step=.01,format='%.3f',key='ssa_min')
        hi=st.number_input('Maximum SSA',value=1.0,step=.01,format='%.3f',key='ssa_max')
        if lo>=hi: st.error('Minimum SSA must be smaller than maximum SSA.'); st.stop()
        ssa_range=(lo,hi)
        if st.checkbox('Apply SSA range as screening',value=False,key='ssa_screen',
                       help='Require both SSA reference and retrieval to be within the inclusive range. In Common mode, other selected products are also restricted to those matchups.'):
            product_rules['ssa550']=[('reference',lo,hi),('satellite',lo,hi)]
        else: st.caption('Display range only; all otherwise eligible pairs remain in statistics.')
with st.sidebar.expander('Advanced screening'):
    for key,label in [('n_pixels','Minimum valid pixels'),('n_reference','Minimum reference observations'),('reference_aod550','Minimum reference AOD'),('nv_ref','Minimum REF observations'),('nv_dolp','Minimum DoLP observations')]:
        if key in d and d[key].notna().any():
            if key=='reference_aod550':
                v=st.number_input(label,min_value=0.,value=0.,step=.01,format='%.3f',key='rule_'+key)
            else:
                v=st.number_input(label,min_value=0,value=0,step=1,key='rule_'+key)
            if v>0: rules.append((key,v,None))
    if 'chi2' in d and d.chi2.notna().any() and st.checkbox('Screen chi-square',key='screen_chi2'):
        rules.append(('chi2',0,st.number_input('Maximum chi-square',min_value=0.,value=3.,key='max_chi2')))
if len(dates)!=2: st.info('Choose both dates.'); st.stop()
precoverage=screen_products(d,selected_products,surfaces,dates,0,rules,common,product_rules)[product]
frames=screen_products(d,selected_products,surfaces,dates,coverage,rules,common,product_rules)
q=frames[product]
screened=pd.concat(frames.values(),ignore_index=True)
# Shared review population contains unique observations, primary product preferred.
review_population=pd.concat([q,*[frames[p] for p in selected_products if p!=product]],ignore_index=True).drop_duplicates('uid')
for p in selected_products:
    before=int(d['product'].eq(p).sum()); after=len(frames[p])
    st.sidebar.caption(f'{PRODUCT_LABELS.get(p,p)}: {after:,} / {before:,} retained')
if screened.empty: st.warning('No matchups remain. Relax screening or change the population mode.'); st.stop()
options=['']+sorted(d.station.unique())
if ss.focus not in options: ss.focus=''
if ss.get('station_search') not in options: ss.station_search=ss.focus
def reset_rgb_focus():
    ss.rgb_review_ids=[]; ss.rgb_uid=None; ss.rgb_reset_scope=True
focus=st.sidebar.selectbox('Find AERONET station',options,format_func=lambda x:labels.get(x,x) if x else 'All stations',
                           key='station_search',on_change=reset_rgb_focus)
ss.focus=focus
if st.sidebar.button('Clear focus'):
    ss.pending_focus=''; reset_rgb_focus(); ss.chart_epoch+=1; st.rerun()
if st.sidebar.button('Clear point selection'):
    ss.chosen=[]; reset_rgb_focus(); ss.chart_epoch+=1; st.rerun()
min_n=st.sidebar.number_input('Minimum map/ranking matchups',min_value=1,value=1)
g=station_stats(q); eligible=g[g.n>=min_n].copy()
rank=st.sidebar.selectbox('Highlight stations',['None','Highest RMSD','Lowest RMSD','Largest absolute bias'])
percent=st.sidebar.slider('Ranked station percentage',0,100,10,5,disabled=rank=='None')
ranked=[]
if rank!='None' and percent:
    order=eligible.assign(abs_bias=eligible.bias.abs()).sort_values('abs_bias' if rank=='Largest absolute bias' else 'rmsd',ascending=rank=='Lowest RMSD')
    ranked=order.head(int(np.ceil(len(order)*percent/100))).station.tolist()
selected=review_population[review_population.uid.isin(ss.chosen)|review_population.station.isin(ranked)]
selected_stations=selected.station.unique().tolist()
visible_map=g[(g.n>=min_n)|g.station.eq(focus)|g.station.isin(selected_stations)]
with st.sidebar.expander('About & contact'):
    st.markdown('**Developer and maintainer:** Meng Gao  \n**Contact:** [meng.gao@nasa.gov](mailto:meng.gao@nasa.gov)')
    st.markdown('This work is supported by the NASA PACE Team to facilitate PACE polarimeter product validation and scientific exploration.')
    st.markdown('[NASA PACE](https://pace.gsfc.nasa.gov/) · [AERONET](https://aeronet.gsfc.nasa.gov/) · [GitHub](https://github.com/kiwiriver/pace-streamlit)')
page=st.radio('View',['Overview','Temporal','Station'],horizontal=True,label_visibility='collapsed')
cards(q)
if q.empty: st.warning('The primary product has no retained matchups. Select another primary product to view its maps and temporal statistics.')
def multi_table(rows):
    if len(selected_products)==1: return rows[matchup_columns(rows)]
    return matchup_table(screened.loc[screened.uid.isin(rows.uid)],selected_products)

def export_table(rows):
    # Download one row per matchup in wide format when multiple products selected.
    if len(selected_products)==1:
        return rows.drop(columns=['uid','matchup_uid'],errors='ignore')
    out=multi_table(rows)
    if 'matchup_id' not in out: out=out.rename(columns={'uid':'matchup_id'})
    else: out=out.drop(columns='uid')
    return out.drop(columns=['station_label','location_inferred'],errors='ignore')

def rgb():
    render_rgb(review_population,focus,selected,all_products=d,screened=screened,
               product_labels=PRODUCT_LABELS,rank_population=q,primary_product=product)

if page=='Overview':
    cols=2 if st.radio('Map layout',['Full width','2 × 2'],horizontal=True)=='2 × 2' else 1
    for i,metric in enumerate(['reference','satellite','bias','rmsd'] if not q.empty else []):
        fig=map_fig(visible_map,metric,focus,selected_stations,limit(g,metric),full_width=cols==1)
        if cols==1:
            plot(fig,'map_'+metric,lambda event: map_selection(event,q),review_mode='map',review_population=q)
        else:
            if i%cols==0: cells=st.columns(cols)
            with cells[i%cols]:
                plot(fig,'map_'+metric,lambda event: map_selection(event,q),review_mode='map',review_population=q)
    st.caption('Click a map station or scatter point to focus its site. Use box/lasso selection on either chart to highlight matchups. Magenta = focused station; orange = selected or ranked matchups.')
    if len(selected_products)==1:
        log=st.toggle('Log–log scatter',value=product!='ssa550',key='single_log_'+product)
        if log and product=='ssa550' and ssa_range[0]<=0:
            st.caption('SSA range includes nonpositive values; using a linear scatter.'); log=False
        left,right=st.columns([1,1])
        with left:
            if log:
                omitted=int(((q.reference<=0)|(q.satellite<=0)).sum())
                if omitted: st.caption(f'{omitted:,} nonpositive matchups omitted from scatter only.')
            plot(scatter(q,focus,selected.uid.tolist(),log,selected_exact=ss.chosen,axis_range=ssa_range if product=='ssa550' else None),'scatter',
                 lambda event: scatter_selection(event,q),review_mode='matchup')
        with right: rgb()
    else:
        st.subheader('Linked product comparisons')
        layout=st.radio('Scatter layout',['Side by side','Stacked'],horizontal=True,key='scatter_layout')
        panels=st.columns(len(selected_products)) if layout=='Side by side' else [st.container() for p in selected_products]
        for p,panel in zip(selected_products,panels):
            f=frames[p]
            with panel:
                st.markdown('**'+PRODUCT_LABELS.get(p,p)+'**')
                log=st.toggle('Log–log',value=p!='ssa550',key='log_'+p)
                if log and p=='ssa550' and ssa_range[0]<=0:
                    st.caption('SSA range includes nonpositive values; using a linear scatter.'); log=False
                metrics=stats(f)
                st.caption(f"N={metrics['n']:,} · Bias={fmt(metrics['bias'])} · RMSD={fmt(metrics['rmsd'])} · R={fmt(metrics['r'])}")
                if f.empty:
                    st.info('No retained matchups for this product.')
                    continue
                if log:
                    omitted=int(((f.reference<=0)|(f.satellite<=0)).sum())
                    if omitted: st.caption(f'{omitted:,} nonpositive pairs omitted from scatter only.')
                plot(scatter(f,focus,selected.uid.tolist(),log,selected_exact=ss.chosen,axis_range=ssa_range if p=='ssa550' else None),'scatter_'+p,
                     lambda event,frame=f: scatter_selection(event,frame),review_mode='matchup')
        rgb()
        with st.expander('Cross-product diagnostics'):
            wide=matchup_table(screened,selected_products)
            choices={c:c for c in wide if (c in ('chi2','nv_ref','nv_dolp') or c.endswith(('_ref','_sat','_error')))}
            if 'reference_aod550' in wide: choices['reference_aod550']='reference_aod550'
            if len(choices)>=2:
                x=st.selectbox('X variable',list(choices),index=list(choices).index('reference_aod550') if 'reference_aod550' in choices else 0,key='cross_x')
                y=st.selectbox('Y variable',list(choices),index=next((i for i,c in enumerate(choices) if c=='ssa550_error'),1),key='cross_y')
                cross=wide.dropna(subset=[x,y]).copy()
                st.caption(f'{len(cross):,} exact linked matchups with both plotted values; screened product values only.')
                if not cross.empty:
                    import plotly.graph_objects as go
                    fig=go.Figure(go.Scattergl(x=cross[x],y=cross[y],mode='markers',text=cross.station,
                        customdata=cross[['uid','station']].to_numpy(),marker=dict(color=['#df852b' if u in ss.chosen else '#2475ac' for u in cross.uid],size=6),
                        hovertemplate='%{text}<br>%{x:.4g}, %{y:.4g}<extra></extra>'))
                    fig.update_layout(xaxis_title=x,yaxis_title=y,clickmode='event+select',dragmode='lasso',height=470)
                    plot(fig,'cross_product',lambda event: scatter_selection(event,cross),review_mode='matchup')
    if focus:
        st.subheader('Focused station: '+labels.get(focus,focus)); cards(q[q.station==focus])
    if len(selected): st.subheader('Highlighted matchups (primary product)'); cards(q[q.uid.isin(selected.uid)])
    with st.expander('Coverage sensitivity'):
        if precoverage.coverage.notna().any():
            sweep=pd.DataFrame([dict(threshold=x,**stats(screen_products(d,selected_products,surfaces,dates,x,rules,common,product_rules)[product])) for x in range(0,101,5)])
            sweep['retained_percent']=100*sweep.n/len(precoverage)
            plot(series(sweep,'threshold',[('bias','Bias',BLUE),('rmsd','RMSD',ORANGE)],'Error vs minimum coverage',True),'coverage_error')
            plot(series(sweep,'threshold',[('retained_percent','Retained (%)',BLUE)],'Matchups retained'),'coverage_retained')
            st.caption('Coverage threshold in percent; other screening rules and the selected matchup population mode are held fixed. Zero retains missing coverage.')
        else: st.info('Coverage unavailable in this dataset.')
    st.subheader('Station ranking')
    table=eligible.drop(columns='stations').sort_values('rmsd',ascending=False)
    ev=st.dataframe(table,hide_index=True,use_container_width=True,on_select='rerun',selection_mode='single-row',key=f'ranking_{ss.chart_epoch}_{product}')
    rows=ev.selection.rows; sig=repr(rows)
    if rows and rows[0]<len(table) and ss.last_events.get('ranking')!=sig:
        ss.last_events['ranking']=sig; ss.pending_focus=str(table.iloc[rows[0]].station); reset_rgb_focus(); st.rerun()
    with st.expander('Matchup data table'):
        table_rows=(selected if len(selected) else review_population[review_population.station.eq(focus)] if focus else review_population).sort_values('time')
        st.caption(f'Showing up to 1,000 of {len(table_rows):,} matchups; download filtered matchups for the full screened dataset.')
        table_rows=table_rows.head(1000)
        displayed=multi_table(table_rows)
        table_key=f'overview_matchups_{ss.chart_epoch}'
        def select_overview_row():
            rows=ss.get(table_key,{}).get('selection',{}).get('rows',[])
            if rows and 0<=rows[0]<len(displayed):
                uid=str(displayed.iloc[rows[0]].uid if 'uid' in displayed else table_rows.iloc[rows[0]].uid)
                ss.pending_chosen=[uid]; ss.rgb_review_ids=[uid]; ss.rgb_uid=uid; ss.rgb_reset_scope=True
        st.dataframe(displayed,hide_index=True,use_container_width=True,
                     key=table_key,on_select=select_overview_row,selection_mode='single-row')
    st.download_button('Download filtered matchups',export_table(review_population).to_csv(index=False),'filtered_matchups.csv','text/csv')
elif page=='Temporal':
    if q.empty: st.info('Choose a primary product with retained matchups.'); st.stop()
    kind=st.selectbox('Time bins',['Daily','Weekly','Monthly','Yearly'],key='time_mode')
    b=time_groups(q,kind); t=temporal(b); bins=t.bin.tolist()
    metric=st.selectbox('Map quantity',['bias','reference','satellite','rmsd'])
    if len(bins)>1: frame=st.select_slider('Time bin',options=bins,format_func=lambda x:x.strftime('%Y-%m-%d'),key='frame_'+kind)
    else: frame=bins[0]; st.caption('Only one time bin: '+frame.strftime('%Y-%m-%d'))
    h=station_stats(b[b.bin==frame]); h=h[(h.n>=min_n)|h.station.eq(focus)|h.station.isin(selected_stations)]
    bin_rows=b[b.bin==frame]
    plot(map_fig(h,metric,focus,selected_stations,limit(g,metric),full_width=True),
         'temporal_map',lambda event: map_selection(event,q),review_mode='map',review_population=bin_rows)
    rgb()
    plot(series(t,'bin',[('reference','AERONET',BLUE),('satellite','FastMAPOL',ORANGE)],'Temporal mean'),'time_mean')
    plot(series(t,'bin',[('bias','Bias',BLUE),('rmsd','RMSD',ORANGE)],'Error statistics',True),'time_error')
    plot(series(t,'bin',[('n','Matchups',BLUE),('stations','Stations',ORANGE)],'Sampling'),'time_n')
    st.caption('Matchup-weighted means. Changing spatial sampling can affect apparent temporal trends. Map colors are fixed across time bins.')
else:
    if not focus:
        st.info('Search an AERONET station in the sidebar or select one on the overview map.')
    else:
        h=q[q.station==focus].sort_values('time')
        st.subheader(labels.get(focus,focus))
        st.markdown('[Access reference observations at the AERONET website](https://aeronet.gsfc.nasa.gov/)')
        if h.empty:
            st.info('No primary-product matchups at this station under current screening.')
            site_rows=review_population.loc[review_population.station.eq(focus)]
            if not site_rows.empty:
                rgb()
                st.dataframe(multi_table(site_rows),hide_index=True,use_container_width=True)
                st.download_button('Download station matchups',export_table(site_rows).to_csv(index=False),'station_matchups.csv','text/csv')
        else:
            r=station_stats(h).iloc[0]; st.caption(f"Latitude {r.latitude:.4f}°, longitude {r.longitude:.4f}°")
            cards(h)
            def site_selection(event):
                _, ids=scatter_selection(event,h)
                return (focus,ids) if ids is not None else (None,None)
            left,right=st.columns([1,1])
            with left:
                plot(series(h,'time',[('reference','AERONET',BLUE),('satellite','FastMAPOL',ORANGE)],
                            'Matched AERONET and retrieval time series',matchup_ids=True),
                     'site_mean',site_selection,review_mode='matchup')
                plot(series(h,'time',[('error','Retrieval − AERONET',PINK)],
                            'Signed matchup difference',True,matchup_ids=True),
                     'site_error',site_selection,review_mode='matchup')
            with right:
                rgb()
            st.caption('Only collocated AERONET observations in the supplied matchup dataset are shown, not the full AERONET record.')
            table_key=f'site_matchups_{ss.chart_epoch}_{focus}'
            def select_matchup_row():
                event=ss.get(table_key,{})
                rows=event.get('selection',{}).get('rows',[])
                if rows and 0<=rows[0]<len(site_display):
                    uid=str(site_display.iloc[rows[0]].uid if 'uid' in site_display else site_rows.iloc[rows[0]].uid)
                    ss.pending_chosen=[uid]; ss.rgb_review_ids=[uid]; ss.rgb_uid=uid; ss.rgb_reset_scope=True
            site_rows=review_population.loc[review_population.station.eq(focus)].sort_values('time')
            site_display=multi_table(site_rows)
            st.dataframe(site_display,
                         hide_index=True,use_container_width=True,key=table_key,
                         on_select=select_matchup_row,selection_mode='single-row')
            st.download_button('Download station matchups',export_table(site_rows).to_csv(index=False),'station_matchups.csv','text/csv')

# Public attribution shared by all analysis views.
st.divider()
st.markdown('**PACE Validation Explorer** · Developed and maintained by Meng Gao')
st.markdown('This work is supported by the NASA PACE Team for PACE polarimeter product validation and scientific exploration.')
st.markdown('We gratefully acknowledge the AERONET team, site principal investigators, instrument operators and supporting staff for maintaining the global observation network, calibrating instruments and providing aerosol measurements. Geographical boundaries are provided by Natural Earth.')
st.markdown('**All results are preliminary and subject to revision.**')
st.markdown('[NASA PACE](https://pace.gsfc.nasa.gov/) · [AERONET](https://aeronet.gsfc.nasa.gov/) · [FastMAPOL documentation](https://fastmapol.github.io/mapol-doc/) · [GitHub](https://github.com/kiwiriver/pace-streamlit) · [Contact](mailto:meng.gao@nasa.gov)')
