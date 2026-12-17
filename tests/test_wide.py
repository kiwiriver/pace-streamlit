import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'explorer'))
from data import load_upload,products,screen_products,matchup_table
from selection import scatter_selection
from imagery.gibs import png_bytes
from PIL import Image

def fixture():
    return pd.DataFrame({
        'matchup_id':['m1','m2','m3'],'station':['A','A','B'],'time':['2026-08-01T12:00:00Z','2026-08-02T12:00:00Z','2026-08-03T12:00:00Z'],
        'latitude':[39,39,40],'longitude':[-77,-77,-76],'surface':['land']*3,
        'aod550_ref':[.2,.3,.4],'aod550_sat':[.3,.4,.5],'aod550_chi2':[1,4,1],
        'ssa550_ref':[.95,.92,np.nan],'ssa550_sat':[.9,.91,np.nan],'ssa550_chi2':[1,4,np.nan],
        'aaod550_ref':[.01,np.nan,.02],'aaod550_sat':[.03,np.nan,.04],
        'aaod550_chi2':[np.nan,np.nan,1],'chi2':[1,4,1], 'nv_ref':[34,35,36], 'nv_dolp':[20,21,22],
        'aod550_valid_pixel_fraction':[.8,.8,.8],'ssa550_valid_pixel_fraction':[.8,.8,np.nan],
        'aaod550_valid_pixel_fraction':[np.nan,np.nan,.8],
        'i':[0,1,2],'j':[5,6,7],'granule':['PACE.1.nc','PACE.2.nc','PACE.3.nc']}).to_csv(index=False).encode()

class WideTest(unittest.TestCase):
    def test_wide_and_common(self):
        d=load_upload(fixture(),'wide.csv')
        self.assertEqual(len(d),7)
        self.assertEqual(products(d),['aod550','ssa550','aaod550'])
        self.assertEqual(d[d.matchup_id.eq('m1')].matchup_uid.nunique(),1)
        self.assertEqual(d.loc[d.matchup_id.eq('m1')&d['product'].eq('aaod550'),'chi2'].iloc[0],1)
        d['uid']=d.matchup_uid
        dates=[pd.Timestamp('2026-08-01').date(),pd.Timestamp('2026-08-03').date()]
        frames=screen_products(d,products(d),['land'],dates)
        self.assertEqual([len(f) for f in frames.values()],[3,2,2])
        common=screen_products(d,products(d),['land'],dates,common=True)
        self.assertEqual([len(f) for f in common.values()],[1,1,1])
        screened=screen_products(d,products(d),['land'],dates,rules=[('chi2',0,3)],common=True)
        self.assertEqual([len(f) for f in screened.values()],[1,1,1])
        ssa_only=screen_products(d,products(d),['land'],dates,product_rules={'ssa550':[('reference',.93,1),('satellite',.89,1)]})
        self.assertEqual([len(f) for f in ssa_only.values()],[3,1,2])
        from plots import scatter
        fig=scatter(frames['ssa550'],log=False,axis_range=(.6,1))
        self.assertEqual(tuple(fig.layout.xaxis.range),(.6,1))
        f=frames['ssa550']
        focus,ids=scatter_selection({'selection':{'points':[{'customdata':[f.iloc[0].uid,'A']}]}},f)
        self.assertEqual(focus,'A')
        self.assertIn(ids[0],set(frames['aod550'].uid))
        out=matchup_table(pd.concat(frames.values()),products(d))
        self.assertEqual(len(out),3)
        self.assertTrue(pd.isna(out.loc[out.matchup_id.eq('m2'),'aaod550_ref'].iloc[0]))
        self.assertEqual(out.loc[out.matchup_id.eq('m2'),'chi2'].iloc[0],4)
        self.assertEqual(out.loc[out.matchup_id.eq('m1'),'nv_ref'].iloc[0],34)
        self.assertEqual(out.loc[out.matchup_id.eq('m1'),'nv_dolp'].iloc[0],20)
        self.assertEqual(out.loc[out.matchup_id.eq('m1'),'i'].iloc[0],0)
        self.assertEqual(out.loc[out.matchup_id.eq('m1'),'j'].iloc[0],5)
        for p in products(d):
            for key in ('chi2','nv_ref','nv_dolp','i','j'):
                self.assertNotIn(f'{p}_{key}',out.columns)
        # Reload screened wide CSV without losing product population or diagnostics.
        back=load_upload(out.drop(columns='uid').to_csv(index=False).encode(),'download.csv')
        self.assertEqual(len(back),7)

    def test_conflicting_wide_pixel_diagnostics(self):
        d=pd.read_csv(io.BytesIO(fixture()))
        d.loc[0,'ssa550_chi2']=9
        with self.assertRaisesRegex(ValueError,'Conflicting shared pixel diagnostic chi2'):
            load_upload(d.to_csv(index=False).encode(),'conflict.csv')

    def test_legacy_ambiguous_rows(self):
        d=pd.DataFrame(dict(station=['X']*3,time=['2026-08-01T12:00:00Z']*3,latitude=[1]*3,longitude=[2]*3,
                            product=['aod550','aod550','ssa550'],reference=[.2,.3,.9],satellite=[.3,.4,.8]))
        r=load_upload(d.to_csv(index=False).encode(),'legacy.csv')
        self.assertEqual(r.matchup_uid.nunique(),3)

    def test_ui_linked_population(self):
        with tempfile.TemporaryDirectory() as temp:
            Path(temp,'wide.csv').write_bytes(fixture())
            def fake_rgb(*args): return png_bytes(Image.new('RGB',(900,600),'#123456'))
            with patch.dict(os.environ,{'MAPOL_DATA_DIR':temp}),patch('imagery.viewer.fetch_rgb',side_effect=fake_rgb):
                app=AppTest.from_file(str(ROOT/'explorer/app.py'),default_timeout=30).run()
                self.assertFalse(app.exception)
                self.assertEqual(app.multiselect(key='selected_products').value,['aod550','ssa550','aaod550'])
                app.slider(key='coverage').set_value(0).run()
                self.assertFalse(app.exception)
                self.assertEqual(app.metric[0].value,'3')
                self.assertEqual(app.number_input(key='ssa_min').value,.6)
                self.assertEqual(app.number_input(key='ssa_max').value,1.)
                app.number_input(key='ssa_min').set_value(.93).run()
                self.assertFalse(app.exception)
                self.assertEqual(app.metric[0].value,'3')
                app.checkbox(key='ssa_screen').check().run()
                self.assertFalse(app.exception)
                app.checkbox(key='ssa_screen').uncheck().run()
                app.number_input(key='ssa_min').set_value(.6).run()
                app.radio(key='matchup_population').set_value('Common').run()
                self.assertFalse(app.exception)
                self.assertEqual(app.metric[0].value,'1')
                app.radio(key='matchup_population').set_value('Independent').run()
                app.session_state['pending_chosen']=['0']
                app.session_state['pending_focus']='A'
                app.session_state['rgb_review_ids']=['0']
                app.session_state['rgb_uid']='0'
                app.session_state['rgb_reset_scope']=True
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual(app.session_state['rgb_uid'],'0')
                self.assertTrue(any('screened' in getattr(t.value,'columns',[]) for t in app.dataframe))
                app.multiselect(key='selected_products').set_value(['ssa550','aaod550']).run()
                self.assertFalse(app.exception)
                self.assertEqual(app.selectbox(key='selected_product').value,'ssa550')
