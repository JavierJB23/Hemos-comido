"""Synthetic v7 SQLite, real read-only HTTP and unchanged legacy export."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from unittest.mock import patch
import copy
import json
import logging
import sqlite3
import tempfile
import unittest

from app.mobile_snapshot import capture, seal, parse_snapshot, validate_snapshot, save_file, filename, local_source_id
from app.mobile_snapshot_transfer import SnapshotSession
from app.models import MealType
from app.recipe_extraction import RecipeDraft, IngredientDraft
from app.recipe_library_service import RecipeLibraryService
from app.recipe_notes import RecipeNote
from app.planning_models import WeeklyPlan, PlanSlot, PERIOD_DAYS
from app.shopping_models import PantryEntry, RequirementKind
from app.shopping_export import export_list, _json
from test_block07_sync import services

LOG=logging.getLogger('snapshot-test')
STAMP=datetime(2026,12,14,10,tzinfo=timezone.utc)
ORIGIN='a'*64


def make_synthetic(path, mode='weekly', start=date(2026,12,16)):
    repo,plans,stock,shop,_=services(path); lib=RecipeLibraryService(repo)
    def recipe(name, category, ingredients, note='', fmt='plain'):
        return lib.create(RecipeDraft('manual',name,'',category,ingredients,preparation=note,preparation_format=fmt))
    a=recipe('🥩 Ternera de prueba',MealType.SHARED,[IngredientDraft('Ternera','2','filetes'),IngredientDraft('Sal','','al gusto')],'<p><b>Calentar</b> y servir.</p><ol><li>Mezclar.</li></ol>','html')
    b=recipe('🥘 Ternera con verduras',MealType.CENA,[IngredientDraft('Ternera','300','g'),IngredientDraft('Aceite de oliva','','al gusto')],'Texto legacy <sin HTML>')
    c=recipe('🍚 Arroz de prueba',MealType.COMIDA,[IngredientDraft('Arroz','100','g'),IngredientDraft('Producto desconocido','2','unidades')])
    d=recipe('Sopa de prueba',MealType.CENA,[IngredientDraft('Agua','250','ml'),IngredientDraft('Producto desconocido','200','g')])
    slots=[]
    for i in range(PERIOD_DAYS[mode]):
        for meal,rid in ((MealType.COMIDA,a if i==0 else c),(MealType.CENA,b if i==0 else d)):
            slots.append(PlanSlot(i,start+timedelta(days=i),meal,rid,repo.get_recipe(rid)[0]['name'],i==0))
    plans.replace_active(WeeklyPlan(start,123,tuple(slots),period_type=mode))
    _,req,stored=shop.load_active_context(); ternera=next(r for r in req if r.display_name.casefold()=='ternera')
    arroz=next(r for r in req if r.display_name.casefold()=='arroz')
    salt=next(r for r in req if r.kind==RequirementKind.PANTRY and 'sal' in r.display_name.lower())
    shop.save_pantry((PantryEntry(ternera.key,ternera.kind,D(100),unit=ternera.unit),PantryEntry(arroz.key,arroz.kind,arroz.required_quantity+D(50),unit=arroz.unit),PantryEntry(salt.key,salt.kind,have=True)))
    return repo,plans,shop,a


class MobileSnapshotTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.path=Path(t.name)/'synthetic.sqlite3'
        self.repo,self.plans,self.shop,self.rid=make_synthetic(self.path)
    def packet(self,**kw): return capture(self.path,source_id=ORIGIN,captured_at=STAMP,**kw)
    def dump(self):
        with closing(sqlite3.connect(self.path)) as c:return tuple(c.iterdump())
    def test_committed_snapshot_matches_legacy_and_no_write(self):
        before=self.dump();p=self.packet();self.assertEqual(before,self.dump())
        self.assertEqual(p['shopping'],export_list(*self.shop.build_active_shopping_list(),created_at=STAMP))
        r=next(r for r in p['pantry'] if r['name'].lower()=='ternera'); self.assertEqual((r['required'],r['available'],r['missing'],r['approximate']),('600','100','500',True))
        i=next(i for i in p['shopping']['items'] if i['name'].lower()=='ternera');self.assertEqual(i['quantity'],'500');self.assertTrue(p['shopping_presentation']['items'][i['item_id']]['approximate'])
        self.assertTrue(any(r['name'].lower()=='arroz' and D(r['available'])>D(r['required']) for r in p['pantry']))
        self.assertTrue(any(r['kind']=='PANTRY' and r['have'] for r in p['pantry']))
        self.assertEqual(len([r for r in p['pantry'] if 'desconocido' in r['name'].lower()]),2)
        self.assertTrue(any('🥩' in r['name'] and r['kcal'] is None and '<b>' in r['preparation']['content'] and r['ingredients'][0]['unit']=='filetes' for r in p['recipes']))
        self.assertEqual(parse_snapshot(_json(p)),p)
    def test_all_periods_civil_dates_and_referenced_recipes(self):
        for mode,start in [('biweekly',date(2026,12,29)),('monthly',date(2028,2,16))]:
            with self.subTest(mode=mode):
                path=self.path.with_name(mode+'.sqlite3');make_synthetic(path,mode,start)
                p=capture(path,source_id=ORIGIN,captured_at=STAMP);self.assertEqual(len(p['plan']['slots']),PERIOD_DAYS[mode]*2);self.assertEqual(p['plan']['end_date'],(start+timedelta(days=PERIOD_DAYS[mode]-1)).isoformat());self.assertEqual(len(p['recipes']),4)
    def test_duplicate_identity_and_note_revision(self):
        p=self.packet();q=capture(self.path,source_id=ORIGIN,captured_at=STAMP+timedelta(hours=1),source_label='Otro nombre')
        self.assertEqual(p['snapshot_id'],q['snapshot_id']);self.assertNotEqual(p['integrity'],q['integrity'])
        self.repo.save_note(self.rid,RecipeNote('Nueva preparación 🥩'))
        r=self.packet();self.assertNotEqual(p['snapshot_id'],r['snapshot_id']);self.assertEqual(p['shopping']['list_id'],r['shopping']['list_id'])
    def test_tampering_and_structural_errors(self):
        p=self.packet()
        for mutation in [lambda x:x.update(schema_version=2),lambda x:x['plan']['slots'].pop(),lambda x:x['plan']['slots'].append(x['plan']['slots'][0]),lambda x:x['plan'].update(end_date='2026-02-31'),lambda x:x['recipes'][0].update(id='f'*64),lambda x:x['recipes'][0].update(preparation={'format':'html','content':'<img src=x onerror=alert(1)>'}),lambda x:x['pantry'][0].update(required='-1'),lambda x:x['shopping_presentation']['items'].update({'f'*64:{'approximate':True}})]:
            q=copy.deepcopy(p);mutation(q)
            with self.assertRaises((ValueError,TypeError)):parse_snapshot(_json(seal(q)))
        q=copy.deepcopy(p);q['recipes'][0]['name']='Changed'
        with self.assertRaises(ValueError):parse_snapshot(_json(q))
        with self.assertRaises(ValueError):parse_snapshot(b'{"format":"x","format":"y"}')
        with self.assertRaises(ValueError):parse_snapshot(b'x'*(10*1024*1024+1))
    def test_no_plan_does_not_create_mobile_data(self):
        path=self.path.with_name('empty.sqlite3');services(path)
        with self.assertRaisesRegex(ValueError,'PLAN ACTIVO'):capture(path,source_id=ORIGIN)
    def test_local_identity_and_atomic_file(self):
        self.assertEqual(local_source_id(self.path),local_source_id(self.path));p=self.packet();target=self.path.parent/filename(p);save_file(target,p);self.assertEqual(parse_snapshot(target.read_bytes()),p)
        old=target.read_bytes()
        with patch('app.mobile_snapshot.os.replace',side_effect=OSError('disk error')):
            with self.assertRaises(OSError):save_file(target,p)
        self.assertEqual(target.read_bytes(),old);self.assertEqual(list(target.parent.glob('.hcdata-*')),[])
    def test_concurrent_commit_does_not_mix_stock_and_notes(self):
        with closing(sqlite3.connect(self.path)) as c:c.execute('PRAGMA journal_mode=WAL')
        before=self.packet();from app.mobile_snapshot import _ReadIngredients
        original=_ReadIngredients.ingredients_for_recipe_ids
        def concurrently(reader,ids):
            # Commit new values after the snapshot's plan/recipe reads but before stock read.
            with closing(sqlite3.connect(self.path,timeout=2)) as c:
                c.execute("UPDATE recipe_notes SET content='Cambio concurrente',content_format='plain' WHERE recipe_id=?",(self.rid,));c.execute("UPDATE active_plan_pantry SET available_quantity='250' WHERE item_key LIKE '%ternera%'");c.commit()
            return original(reader,ids)
        with patch.object(_ReadIngredients,'ingredients_for_recipe_ids',concurrently):during=self.packet()
        self.assertEqual(before,during);after=self.packet();self.assertNotEqual(after['snapshot_id'],before['snapshot_id'])
        self.assertEqual(next(r['available'] for r in after['pantry'] if r['name'].lower()=='ternera'),'250')
    def test_real_session_two_clients_and_authorization(self):
        p=self.packet();session=SnapshotSession(p,host='127.0.0.1');url=session.start();self.addCleanup(session.close)
        with urlopen(url,timeout=3) as r:self.assertIn(b'DESCARGAR DATOS',r.read());self.assertEqual(r.headers['Cache-Control'],'no-store')
        def download():
            with urlopen(url+'data',timeout=3) as r:return r.read(),r.headers['Content-Disposition'],r.headers['Referrer-Policy']
        with ThreadPoolExecutor(2) as e:result=list(e.map(lambda _:download(),range(2)))
        self.assertEqual(result[0],result[1]);self.assertEqual(parse_snapshot(result[0][0]),p);self.assertIn('.hcdata.json',result[0][1]);self.assertEqual(result[0][2],'no-referrer')
        for request,status in [(Request(session.origin+'/snapshot/wrong/data'),404),(Request(url+'data',headers={'Host':'bad.local'}),403),(Request(url+'data',headers={'Origin':'https://example.invalid'}),403),(Request(url+'../secret'),404),(Request(url+'data',method='POST',data=b'hi'),405),(Request(url+'data?x=1'),404)]:
            with self.subTest(status=status),self.assertRaises(HTTPError) as err:urlopen(request,timeout=3)
            self.assertEqual(err.exception.code,status)
        session.close();self.assertEqual(session.remaining,0)
    def test_expiry_and_immutable_data(self):
        p=self.packet();now=[100.0];s=SnapshotSession(p,host='127.0.0.1',clock=lambda:now[0]);url=s.start();self.addCleanup(s.close)
        self.repo.save_note(self.rid,RecipeNote('Otra nota'));self.assertNotEqual(self.packet()['snapshot_id'],p['snapshot_id'])
        with urlopen(url+'data',timeout=3) as r:self.assertEqual(parse_snapshot(r.read()),p)
        now[0]+=901
        with self.assertRaises(HTTPError) as e:urlopen(url+'data',timeout=3)
        self.assertEqual(e.exception.code,410)
    def test_same_capture_across_linked_pc_and_unchanged_legacy_peer(self):
        from app.peer_sync import SyncStore
        from app.peer_transport import Pairing, PeerEndpoint, set_pairing
        other=self.path.with_name('other.sqlite3');other_repo,_,_,_,_=services(other)
        # Bump local autoincrement before joining, so the recipe IDs differ.
        lib=RecipeLibraryService(other_repo)
        temporary=lib.create(RecipeDraft('manual','Temporal','',MealType.COMIDA,[IngredientDraft('Arroz','1','g')]))
        other_repo.delete_recipe(temporary)
        a,b=SyncStore(self.path),SyncStore(other);pair=Pairing.generate()
        set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        ea,eb=PeerEndpoint(a,pair,LOG,host='127.0.0.1',port=0,discovery=False),PeerEndpoint(b,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        for _ in range(3):
            b.reconcile(eb.pull('127.0.0.1',ea.port));a.reconcile(ea.pull('127.0.0.1',eb.port))
        p=capture(self.path,source_label='A',captured_at=STAMP);q=capture(other,source_label='B',captured_at=STAMP)
        self.assertNotEqual(p['source'],q['source']);self.assertEqual(p['snapshot_id'],q['snapshot_id']);self.assertEqual(p['shopping']['list_id'],q['shopping']['list_id'])
        self.assertNotEqual(self.plans.load_active().slots[0].recipe_id,services(other)[1].load_active().slots[0].recipe_id)

    def test_review_required_refuses_unreliable_purchase(self):
        # Two compatible historical stock identities require explicit reconciliation.
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("DELETE FROM active_plan_pantry WHERE item_key LIKE '%ternera%'")
            c.execute("INSERT INTO active_plan_pantry(plan_id,item_key,entry_kind,available_quantity,boolean_have,unit) VALUES (1,'ingredient:ternera:mass','QUANTIFIED','100',0,'g')")
            c.execute("INSERT INTO active_plan_pantry(plan_id,item_key,entry_kind,available_quantity,boolean_have,unit) VALUES (1,'ingredient:ternera:unit:filetes','QUANTIFIED','2',0,'filetes')")
            c.commit()
        before=self.dump()
        with self.assertRaisesRegex(ValueError,'Revisa'):self.packet()
        self.assertEqual(self.dump(),before)


if __name__=='__main__':unittest.main()
