"""FIX02 HCM1 regression: read-only projection, identity, strict and bounded transport."""
import copy, gzip, hashlib, json, sqlite3, tempfile, unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from app.mobile_snapshot import capture,parse_snapshot
from app.mobile_compact import project,expand,pack,encode,decode,frame_for,MAX_RAW,MAX_SINGLE_CHARS
from app.shopping_export import _json,_id
from app.shopping_qr import SingleQRCapacityError,qr_matrix
from app.recipe_notes import RecipeNote
from test_mobile_snapshot import make_synthetic,STAMP,ORIGIN
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from app.mobile_snapshot_transfer import SnapshotSession,PWA_ORIGIN

class CompactTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.path=Path(t.name)/'synthetic.db'
        self.repo,self.plans,self.shop,self.rid=make_synthetic(self.path);self.keys={};self.p=capture(self.path,source_id=ORIGIN,captured_at=STAMP,item_preimages=self.keys);self.w=project(self.p,self.keys)
    def test_exact_projection_and_hcq2_id(self):
        r=expand(self.w);self.assertEqual(r['shopping'],self.p['shopping']);self.assertEqual(r['pantry'],self.p['pantry']);self.assertEqual(r['shopping_presentation'],self.p['shopping_presentation']);self.assertEqual(decode(encode(self.w)),r)
        self.assertEqual(len(r['plan']['slots']),14);self.assertEqual(set(r['plan']['slots'][0]),{'date','meal','title'});self.assertTrue(any('🥩' in s['title'] for s in r['plan']['slots']));self.assertNotIn('recipes',r);self.assertNotIn(b'Calentar',_json(self.w))
        for h,k in self.keys.items():self.assertEqual(h,_id(k))
        from app.shopping_qr import encode_single
        self.assertTrue(encode_single(self.p['shopping'],[self.keys[i['item_id']] for i in self.p['shopping']['items']]).startswith('HCQ2:'))
    def test_notes_and_capture_metadata_do_not_change_consultation_id(self):
        old=expand(self.w);self.repo.save_note(self.rid,RecipeNote('Otra preparación no transmitida'));keys={};q=capture(self.path,source_label='Otro PC',source_id=ORIGIN,captured_at=STAMP+timedelta(hours=1),item_preimages=keys)
        self.assertNotEqual(q['snapshot_id'],self.p['snapshot_id']);self.assertEqual(expand(project(q,keys))['snapshot_id'],old['snapshot_id']);self.assertEqual(expand(project(q,keys))['shopping']['list_id'],old['shopping']['list_id'])
    def test_all_periods_exact_dates_and_no_database_write(self):
        from datetime import date
        for mode,days in [('weekly',7),('biweekly',14),('monthly',30)]:
            path=self.path.with_name(mode+'.db');make_synthetic(path,mode,date(2028,2,16));keys={}
            with closing(sqlite3.connect(path)) as c:before=tuple(c.iterdump())
            p=capture(path,source_id=ORIGIN,captured_at=STAMP,item_preimages=keys);r=decode(encode(project(p,keys)))
            self.assertEqual(len(r['plan']['slots']),2*days);self.assertEqual(r['plan']['end_date'],(date(2028,2,16)+timedelta(days=days-1)).isoformat());self.assertEqual(r['pantry'],p['pantry'])
            with closing(sqlite3.connect(path)) as c:self.assertEqual(before,tuple(c.iterdump()))
    def test_explicit_hash_fallback_and_wrong_preimage(self):
        self.assertEqual(expand(project(self.p))['shopping'],self.p['shopping']);bad=dict(self.keys);bad[next(iter(bad))]='wrong'
        with self.assertRaises(ValueError):project(self.p,bad)
    def test_invalid_structure(self):
        for f in [lambda w:w.__setitem__(0,True),lambda w:w.__setitem__(3,'2026-02-31'),lambda w:w[8].pop(),lambda w:w[8].__setitem__(0,999),lambda w:w[12].append(w[12][0]),lambda w:w[12][0].__setitem__(8,8),lambda w:w[13].append(w[13][0]),lambda w:w[13][0].__setitem__(0,999),lambda w:w.__setitem__(14,'A'*43),lambda w:w[7].__setitem__(0,'\ud800')]:
            w=copy.deepcopy(self.w);f(w)
            with self.assertRaises((ValueError,TypeError)):expand(w)
    def test_qr_exact_capacity_no_partial_and_matrix(self):
        for n in (2224,2225):
            with patch('app.mobile_compact.pack',return_value=b'X'*n):
                f=encode(self.w);self.assertLessEqual(len(f),MAX_SINGLE_CHARS);m=qr_matrix(f);self.assertLessEqual(len(m),185)
        with patch('app.mobile_compact.pack',return_value=b'X'*2225):self.assertEqual(len(encode(self.w)),3391)
        with patch('app.mobile_compact.pack',return_value=b'X'*2226):
            with self.assertRaises(SingleQRCapacityError):encode(self.w)
    def test_invalid_integrity_utf8_and_bounded_gzip(self):
        f=encode(self.w)
        for bad in ['HCQ2:'+f[5:],f+'!',f[:40]+('A' if f[40]!='A' else 'B')+f[41:],frame_for(gzip.compress(b'A'*(MAX_RAW+1))),frame_for(gzip.compress(b'\xff\xfe')),frame_for(gzip.compress(_json(self.w)+b'\n'))]:
            with self.assertRaises((ValueError,UnicodeError)):decode(bad)
    def test_same_identity_on_linked_pcs(self):
        import logging
        from app.peer_sync import SyncStore
        from app.peer_transport import Pairing,PeerEndpoint,set_pairing
        from app.recipe_library_service import RecipeLibraryService
        from app.recipe_extraction import RecipeDraft,IngredientDraft
        from app.models import MealType
        from test_block07_sync import services
        other=self.path.with_name('other.db');repo,plans,_,_,_=services(other)
        lib=RecipeLibraryService(repo);rid=lib.create(RecipeDraft('manual','Temporal','',MealType.COMIDA,[IngredientDraft('Arroz','1','g')]));repo.delete_recipe(rid)
        a,b=SyncStore(self.path),SyncStore(other);pair=Pairing.generate();set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        logger=logging.getLogger('compact-linked');ea,eb=PeerEndpoint(a,pair,logger,host='127.0.0.1',port=0,discovery=False),PeerEndpoint(b,pair,logger,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        for _ in range(3):b.reconcile(eb.pull('127.0.0.1',ea.port));a.reconcile(ea.pull('127.0.0.1',eb.port))
        ka,kb={},{};p=capture(self.path,source_label='A',captured_at=STAMP,item_preimages=ka);q=capture(other,source_label='B',captured_at=STAMP,item_preimages=kb)
        x,y=decode(encode(project(p,ka))),decode(encode(project(q,kb)))
        self.assertEqual(x['snapshot_id'],y['snapshot_id']);self.assertEqual(x['shopping'],y['shopping']);self.assertEqual(x['pantry'],y['pantry']);self.assertNotEqual(self.plans.load_active().slots[0].recipe_id,plans.load_active().slots[0].recipe_id)

    def test_wifi_diagnostic_counts_without_sensitive_content(self):
        s=SnapshotSession(self.p,host='127.0.0.1',demo=True);url=s.start();self.addCleanup(s.close);headers={'Origin':PWA_ORIGIN,'Access-Control-Request-Method':'GET','Access-Control-Request-Private-Network':'true'}
        with urlopen(Request(url+'direct',headers=headers,method='OPTIONS'),timeout=3) as r:self.assertEqual(r.status,204)
        with self.assertRaises(HTTPError):urlopen(Request(url+'direct',headers={'Origin':'https://example.invalid'}),timeout=3)
        with urlopen(Request(url+'direct',headers={'Origin':PWA_ORIGIN}),timeout=3) as r:self.assertEqual(parse_snapshot(r.read()),self.p)
        self.assertEqual(s.diagnostic_counts(),{('OPTIONS',204):1,('GET',403):1,('GET',200):1})

if __name__=='__main__':unittest.main()
