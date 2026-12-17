from pathlib import Path
from io import BytesIO
import re
import numpy as np
import pandas as pd

REQUIRED = ['station','latitude','longitude','time','reference','satellite']
OPTIONAL = ['matchup_id','experiment','product','surface','reference_aod550','valid_pixel_fraction','n_pixels','n_pixels_available','n_reference','meets_requirement','chi2','nv_ref','nv_dolp','country','city','i','j','granule']

def discover(directory):
    """Discover internally supplied matchup CSV files, including named experiments."""
    return sorted(p for p in Path(directory).glob("*.csv") if p.is_file())

def compact(source, destination):
    df = pd.read_csv(source,dtype={'matchup_id':'string','station':'string'})
    if wide_products(df):
        df=normalize_wide_diagnostics(df)
        keep=[c for c in df if c in REQUIRED+OPTIONAL or c in wide_columns(df)]
        df[keep].to_csv(destination,index=False); return
    missing = set(REQUIRED)-set(df)
    if missing: raise ValueError(f'Missing columns: {missing}')
    df[REQUIRED+[c for c in OPTIONAL if c in df]].to_csv(destination,index=False)

PRODUCT_LABELS = {'aod550':'AOD 550 nm','ssa550':'SSA 550 nm','aaod550':'AAOD 550 nm','unspecified':'Unspecified product'}
PRODUCT_ALIASES = {
    'aod':'aod550','aod550':'aod550','aot':'aod550','aot550':'aod550',
    'ssa':'ssa550','ssa550':'ssa550','aaod':'aaod550','aaod550':'aaod550',
    'aaot':'aaod550','aaot550':'aaod550',
}

def normalize_product(value):
    key = re.sub(r'[^a-z0-9]', '', str(value).lower())
    return PRODUCT_ALIASES.get(key, str(value).strip().lower())

def infer_product(name):
    match = re.search(r'(?:^|[^a-z0-9])(aaod|aaot|aod|aot|ssa)[_-]?550(?:[^a-z0-9]|$)',str(name).lower())
    return normalize_product(match.group(1)) if match else 'unspecified'

def products(d):
    order = list(PRODUCT_LABELS)
    return sorted(d['product'].unique(),key=lambda p:(order.index(p) if p in order else len(order),p))

# Wide CSV: one row per matchup, with shared retrieval diagnostics and product-specific measurements.
META=['station','latitude','longitude','time','surface','matchup_id','experiment','i','j','granule','city','country']
SHARED_DIAGNOSTICS=['chi2','nv_ref','nv_dolp']
DIAGNOSTICS=['valid_pixel_fraction','n_pixels','n_pixels_available','n_reference','meets_requirement','actual_wavelength_nm','reference_wavelength_nm']
SUFFIXES={'ref':'reference','sat':'satellite','reference':'reference','satellite':'satellite',**{k:k for k in DIAGNOSTICS+SHARED_DIAGNOSTICS}}

def wide_columns(d):
    result={}
    for col in d:
        match=re.fullmatch(r'(aod|aot|ssa|aaod|aaot)_?550_(.+)',str(col).lower())
        if not match or match[2] not in SUFFIXES: continue
        key=(normalize_product(match[1]),SUFFIXES[match[2]])
        if key in result.values(): raise ValueError(f'Duplicate wide column for {key}')
        result[col]=key
    return result

def wide_products(d):
    cols=wide_columns(d).values()
    pairs={p:{f for pp,f in cols if p==pp} for p,_ in cols}
    # Reject a one-sided measurement pair rather than silently ignoring it.
    for p,fields in pairs.items():
        if fields & {'reference','satellite'} and not {'reference','satellite'}<=fields:
            raise ValueError(f'{p} requires both reference and satellite columns.')
    return [p for p,fields in pairs.items() if {'reference','satellite'}<=fields]

def normalize_wide_diagnostics(d):
    """Coalesce legacy prefixed diagnostics; reject contradictory pixel values."""
    d=d.copy()
    cols=wide_columns(d)
    for key in SHARED_DIAGNOSTICS:
        aliases=[c for c,(_,field) in cols.items() if field==key]
        candidates=([key] if key in d else [])+aliases
        if not candidates: continue
        values=d[candidates].apply(pd.to_numeric,errors='coerce').replace([np.inf,-np.inf],np.nan)
        if values.nunique(axis=1,dropna=True).gt(1).any():
            raise ValueError(f'Conflicting shared pixel diagnostic {key} in wide CSV.')
        d[key]=values.bfill(axis=1).iloc[:,0]
        d=d.drop(columns=aliases)
    return d

def normalize_linked_diagnostics(d, group_key):
    """Fill missing shared values within exact linked matchups, never average."""
    d=d.copy()
    for key in SHARED_DIAGNOSTICS:
        if key not in d: continue
        group=d.groupby(group_key,sort=False,dropna=False)[key]
        if group.nunique(dropna=True).gt(1).any():
            raise ValueError(f'Conflicting shared pixel diagnostic {key} for linked matchup.')
        d[key]=group.transform('first')
    return d

def expand_wide(d):
    if not wide_products(d): return d
    d=normalize_wide_diagnostics(d)
    cols=wide_columns(d)
    if 'reference' in d or 'satellite' in d:
        raise ValueError('Use either wide product columns or long reference/satellite columns, not both.')
    base=d.drop(columns=list(cols)).copy()
    base['_wide_row']=np.arange(len(d)).astype(str)
    aod_ref=next((c for c,k in cols.items() if k==('aod550','reference')),None)
    if aod_ref is not None:
        if 'reference_aod550' not in base: base['reference_aod550']=d[aod_ref]
        else: base['reference_aod550']=base.reference_aod550.fillna(d[aod_ref])
    frames=[]
    for p in wide_products(d):
        f=base.copy()
        for c,(pp,key) in cols.items():
            if pp==p: f[key]=d[c]  # explicit NaN overrides shared diagnostics
        f['product']=p
        frames.append(f)
    return pd.concat(frames,ignore_index=True)

def assign_matchup_ids(d):
    """Stable shared IDs for exact wide rows or unambiguous legacy metadata."""
    metadata=['station','time','surface','latitude','longitude']
    if '_wide_row' in d:
        group=d['_wide_row']
        # A wide row is the identity, even when external IDs are absent.
        d['matchup_uid']=group.astype(str)
        d=d.drop(columns='_wide_row')
    else:
        explicit='matchup_id' in d and d.matchup_id.notna().all() and d.matchup_id.str.strip().ne('').all()
        keys=(['matchup_id','surface'] if explicit else metadata)+[c for c in ['experiment'] if c in d]
        if not explicit: keys += [c for c in ['granule','i','j'] if c in d]
        group=d.groupby(keys,dropna=False,sort=False).ngroup()
        tmp=d.assign(_link=group)
        # No occurrence-order pairing if multiple rows of the same product have identical keys.
        ambiguous=tmp.duplicated(['_link','product'],keep=False)
        if explicit and ambiguous.any(): raise ValueError('Duplicate matchup_id/surface/experiment/product rows.')
        # Explicit IDs with inconsistent core metadata are not legitimate links.
        if explicit:
            conflicting=tmp.groupby('_link')[metadata+[c for c in ['granule','i','j'] if c in tmp]].nunique(dropna=True).gt(1).any(axis=1)
            if conflicting.any(): raise ValueError('Conflicting station/time/coordinates for the same matchup_id.')
        bad=set(group[ambiguous])
        first=tmp.groupby('_link',sort=False).uid.transform('first')
        d['matchup_uid']=first.where(~group.isin(bad),d.uid)
    return d

def screen_products(d, selected, surfaces, dates, coverage=0, rules=None, common=False, product_rules=None):
    frames={}
    for p in selected:
        rows=d.loc[d['product'].eq(p)].copy()
        # A requested screening diagnostic missing from one product cannot pass that rule.
        active_rules=[*(rules or []),*((product_rules or {}).get(p,[]))]
        for col,_,_ in active_rules:
            if col not in rows: rows[col]=np.nan
        frames[p]=screen(rows,surfaces,dates,coverage,active_rules)
    if common and frames:
        shared=set.intersection(*(set(f.uid) for f in frames.values()))
        frames={p:f.loc[f.uid.isin(shared)].copy() for p,f in frames.items()}
    return frames

def matchup_table(rows, selected):
    """One row per linked observation, preserving product-level values/quality."""
    if rows.empty: return pd.DataFrame(columns=['uid',*META])
    rows=normalize_linked_diagnostics(rows,'uid')
    shared=[c for c in META+SHARED_DIAGNOSTICS+['station_label','location_inferred','reference_aod550'] if c in rows]
    base=rows.groupby('uid',sort=False)[shared].first()
    for p in selected:
        f=rows.loc[rows['product'].eq(p)].set_index('uid')
        for src,dst in [('reference','ref'),('satellite','sat'),('error','error'),('coverage','coverage')]+[(c,c) for c in DIAGNOSTICS]:
            if src in f:
                base[f'{p}_{dst}']=f[src].reindex(base.index)
    return base.reset_index()

def load_upload(payload, name):
    # No disk write or shared cache for user uploads.
    return load(BytesIO(payload), name=name)

def load(path, name=None):
    d = pd.read_csv(path, dtype={'station':'string','product':'string','granule':'string','matchup_id':'string','experiment':'string'})
    d=expand_wide(d)
    missing = set(REQUIRED)-set(d)
    if missing: raise ValueError(f'Missing columns: {missing}')
    d = d.copy()
    d['uid'] = np.arange(len(d)).astype(str)
    fallback = infer_product(name if name is not None else getattr(path,'name',path))
    if 'product' not in d:
        d['product'] = fallback
    else:
        labels=d['product'].astype('string').str.strip().replace('',pd.NA)
        known=labels.dropna().map(normalize_product).unique()
        if labels.isna().any() and len(known)>1:
            raise ValueError('Combined datasets must specify product on every row.')
        d['product']=labels.fillna(known[0] if len(known)==1 else fallback).map(normalize_product)
    d['station']=d['station'].str.strip().replace('',pd.NA)
    d['time'] = pd.to_datetime(d.time,utc=True,errors='coerce',format='mixed')
    for c in ['latitude','longitude','reference','satellite','reference_aod550','valid_pixel_fraction','n_pixels','n_pixels_available','n_reference','chi2','nv_ref','nv_dolp']:
        if c in d: d[c] = pd.to_numeric(d[c],errors='coerce').replace([np.inf,-np.inf],np.nan)
    for c in ['i','j']:
        if c in d:
            v=pd.to_numeric(d[c],errors='coerce').replace([np.inf,-np.inf],np.nan)
            d[c]=v.where(v.ge(0)&v.mod(1).eq(0)&v.lt(2**63)).astype('Int64')
    d = d.dropna(subset=REQUIRED)
    d = d[d.latitude.between(-90,90)&d.longitude.between(-180,180)].copy()
    if 'surface' not in d: d['surface']='unknown'
    d['surface']=d.surface.fillna('unknown').astype(str).str.lower()
    if 'valid_pixel_fraction' in d: d['coverage']=100*d.valid_pixel_fraction
    else: d['coverage']=np.nan
    if {'n_pixels','n_pixels_available'}<=set(d):
        d['coverage']=d.coverage.fillna(100*d.n_pixels/d.n_pixels_available.where(d.n_pixels_available>0))
    d['coverage']=d.coverage.where(d.coverage.between(0,100))
    d['error']=d.satellite-d.reference
    return normalize_linked_diagnostics(assign_matchup_ids(d),'matchup_uid')

def screen(d, surfaces, dates, coverage=0, rules=None):
    start,end=(pd.Timestamp(x,tz='UTC') for x in dates)
    mask=d.surface.isin(surfaces)&(d.time>=start)&(d.time<end+pd.Timedelta(days=1))
    if coverage>0: mask &= d.coverage.ge(coverage)
    for key,lo,hi in rules or []:
        if lo is not None: mask &= d[key].ge(lo)
        if hi is not None: mask &= d[key].le(hi)
    return d.loc[mask].copy()
