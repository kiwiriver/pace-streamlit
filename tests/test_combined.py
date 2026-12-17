import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'explorer'))
from data import load_upload,products
from locations import add_locations,station_labels,nearest_places

def fixture():
    rows=[]
    for p,ref,sat,chi in [('aod_550',.2,.3,1.2),('ssa550',.95,.9,1.2),('aaod550',.01,.03,1.2)]:
        rows.append(dict(station='Example',latitude=48.8566,longitude=2.3522,time='2026-08-01T13:00:00Z',
                         product=p,reference=ref,satellite=sat,chi2=chi,nv_ref=34,nv_dolp=20,i=0,j=17,
                         granule='PACE.example.nc',surface='land',valid_pixel_fraction=.8))
    return pd.DataFrame(rows).to_csv(index=False).encode()

class CombinedTest(unittest.TestCase):
    def test_upload_and_products(self):
        d=load_upload(fixture(),'matchups.csv')
        self.assertEqual(products(d),['aod550','ssa550','aaod550'])
        self.assertEqual(d.loc[d['product']=='ssa550','chi2'].iloc[0],1.2)
        self.assertEqual(d.i.tolist(),[0,0,0])
        self.assertEqual(d.j.tolist(),[17,17,17])
        self.assertEqual(d.granule.tolist(),['PACE.example.nc']*3)
        self.assertEqual(d.uid.nunique(),3)
        with self.assertRaises(ValueError): load_upload(b'wrong,columns\n1,2','bad.csv')
        d=pd.read_csv(io.BytesIO(fixture()))
        d.loc[2,'product']=None
        with self.assertRaises(ValueError): load_upload(d.to_csv(index=False).encode(),'bad.csv')
        d=d.iloc[:1].drop(columns='product')
        self.assertEqual(products(load_upload(d.to_csv(index=False).encode(),'my_aot550.csv')),['aod550'])

    def test_shared_long_diagnostics(self):
        d=pd.read_csv(io.BytesIO(fixture()))
        d.loc[1,'chi2']=float('nan')
        out=load_upload(d.to_csv(index=False).encode(),'matchups.csv')
        self.assertEqual(out.chi2.tolist(),[1.2,1.2,1.2])
        d.loc[1,'chi2']=9
        with self.assertRaisesRegex(ValueError,'Conflicting shared pixel diagnostic chi2'):
            load_upload(d.to_csv(index=False).encode(),'conflict.csv')

    def test_offline_locations(self):
        d=load_upload(fixture(),'matchups.csv')
        d.loc[0,'city']='Provided city'
        d=add_locations(d)
        self.assertEqual(d.city.iloc[0],'Provided city')
        self.assertEqual(d.country.iloc[1],'France')
        self.assertTrue(d.location_inferred.all())
        self.assertIn('approx.',station_labels(d)['Example'])
        self.assertEqual(nearest_places([0],[-140])[0][:2],(None,None))

    def test_ui_product_change_and_upload(self):
        with tempfile.TemporaryDirectory() as temp:
            Path(temp,'combined.csv').write_bytes(fixture())
            with patch.dict(os.environ,{'MAPOL_DATA_DIR':temp}):
                app=AppTest.from_file(str(ROOT/'explorer/app.py'),default_timeout=30).run()
                self.assertFalse(app.exception)
                self.assertEqual(app.selectbox(key='selected_product').value,'aod550')
                self.assertEqual(app.metric[0].value,'1')
                app.selectbox(key='selected_product').set_value('ssa550').run()
                self.assertFalse(app.exception)
                self.assertEqual(app.metric[0].value,'1')
                self.assertEqual(app.metric[2].value,'-0.0500')
                app.checkbox(key='show_locations').check().run()
                self.assertFalse(app.exception)
                self.assertIn('France',app.selectbox(key='station_search').options[-1])
                # AppTest cannot set bytes on file_uploader in all Streamlit versions;
                # mock only the widget's returned file, exercise the full upload branch.
                uploaded=io.BytesIO(fixture());uploaded.name='user.csv'
                with patch('streamlit.delta_generator.DeltaGenerator.file_uploader',return_value=uploaded):
                    app.radio(key='data_source').set_value('Upload CSV').run()
                    self.assertFalse(app.exception)
                    self.assertEqual(app.selectbox(key='selected_product').value,'aod550')
                    app.selectbox(key='selected_product').set_value('aaod550').run()
                    self.assertFalse(app.exception)
                    self.assertEqual(app.metric[2].value,'0.0200')
                    self.assertEqual(app.session_state['uploaded_dataset'][1].shape[0],3)
