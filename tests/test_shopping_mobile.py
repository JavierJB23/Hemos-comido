"""Read-only export and real HTTP delivery; preserve the real purchase service."""
import copy
import json
import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler, Request

from app.import_service import ImportService
from app.models import MealType
from app.pantry_catalog import PantryCatalog
from app.planning_models import WeeklyPlan, PlanSlot
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.repository import RecipeRepository
from app.shopping_models import PantryEntry, RequirementKind, ShoppingList, ShoppingListItem
from app.shopping_repository import SQLiteActivePlanPantryRepository, SQLiteShoppingIngredientRepository
from app.shopping_service import ShoppingApplicationService, ShoppingRequirementService, ShoppingListService, PantryService, display_quantity
from app.shopping_export import export_list, ShoppingListExportService, validate_export, validate_app_url, filename
from app.mobile_transfer import MobileTransferService, qr_png

ROOT=Path(__file__).resolve().parents[1]
URL='https://example.invalid/hemos-comprado/'


def example_plan(start=date(2026,12,7), seed=12, days=7):
    return WeeklyPlan(start,seed,tuple(PlanSlot(i,start+timedelta(days=i),meal,rid,'Recipe private') for i in range(days) for meal,rid in ((MealType.COMIDA,1),(MealType.CENA,2))))


def example_list(n=3):
    return ShoppingList(tuple(ShoppingListItem(f'key{i}',f'Producto {i}',RequirementKind.QUANTIFIED,Decimal('5.5'),'unidades') for i in range(n)))


class ShoppingExportTests(unittest.TestCase):
    def test_exact_display_and_no_private_fields(self):
        rows=ShoppingList((ShoppingListItem('key','Huevos',RequirementKind.QUANTIFIED,Decimal('5.500'),'unidades'),ShoppingListItem('pantry:CURRY','Curry',RequirementKind.PANTRY),ShoppingListItem('u','Sal especial',RequirementKind.UNQUANTIFIED,raw_texts=('Al gusto',)),ShoppingListItem('mass','Pollo',RequirementKind.QUANTIFIED,Decimal('1250'),'g')))
        p=export_list(example_plan(),rows)
        self.assertEqual([(i['quantity'],i['unit'],i['detail']) for i in p['items']],[('5.5','unidades',None),(None,None,None),(None,None,'Al gusto'),('1.25','kg',None)])
        self.assertNotIn('Recipe private',json.dumps(p));self.assertNotIn('pantry:CURRY',json.dumps(p))
        self.assertEqual(p['schema_version'],1)
    def test_stable_id_repeated_export(self):
        a,b=[export_list(example_plan(),example_list()) for _ in range(2)]
        self.assertEqual(a['list_id'],b['list_id']);self.assertEqual(a['items'],b['items'])
    def test_new_period_or_seed_changes_identity(self):
        a=export_list(example_plan(),example_list());b=export_list(example_plan(seed=13),example_list());c=export_list(example_plan(date(2026,12,14)),example_list())
        self.assertEqual(len({x['list_id'] for x in (a,b,c)}),3)
    def test_modified_purchase_preserves_plan_identity(self):
        a=export_list(example_plan(),example_list());b=export_list(example_plan(),example_list(2))
        self.assertEqual(a['plan_id'],b['plan_id']);self.assertNotEqual(a['list_id'],b['list_id']);self.assertEqual(a['items'][0]['item_id'],b['items'][0]['item_id'])
    def test_empty_and_variable_period(self):
        a=export_list(example_plan(days=30),ShoppingList(()),period_type='monthly')
        self.assertEqual(a['items'],[]);self.assertEqual(a['end_date'],'2027-01-05');self.assertEqual(filename(a),'HEMOS_COMPRADO_2026-12-07_2027-01-05.json')
    def test_reject_changed_data_and_duplicates(self):
        a=export_list(example_plan(),example_list())
        for change in (lambda x:x['items'][0].update(name='changed'),lambda x:x['items'].append(x['items'][0]),lambda x:x.update(schema_version=9),lambda x:x.update(end_date='2026-02-31'),lambda x:x.update(private='secret')):
            b=copy.deepcopy(a);change(b)
            with self.assertRaises(ValueError):validate_export(b)
    def test_url_only_https_no_private_parameters(self):
        self.assertEqual(validate_app_url('https://example.invalid/app'),'https://example.invalid/app/')
        for bad in ['http://example.invalid/','https://user:pass@example.invalid/','https://example.invalid/?x=1','https://example.invalid/#abc','javascript:alert(1)','https://example.invalid/\nabc','https://example.invalid:8000/']:
            with self.subTest(bad=bad),self.assertRaises(ValueError):validate_app_url(bad)
    def test_limits(self):
        with self.assertRaises(ValueError):export_list(example_plan(),example_list(2001))


class RealShoppingExportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.db=Path(tmp.name)/'test.sqlite3';log=logging.getLogger('test-shopping-export')
        r=RecipeRepository(self.db,log);imp=ImportService(r,log);imp.apply(imp.analyze(str(ROOT/'TEST_DATA'/'recetas_aprobadas.xlsx')))
        planrepo=SQLiteActiveWeeklyPlanRepository(self.db,log);slots=[];start=date(2026,12,7)
        for meal in (MealType.COMIDA,MealType.CENA):
            for i,row in enumerate(r.list_recipes(meal)[:7]):slots.append(PlanSlot(i,start+timedelta(days=i),meal,row['id'],row['name']))
        planrepo.replace_active(WeeklyPlan(start,123,tuple(slots)))
        from test_shopping import add_qualitative_pantry
        add_qualitative_pantry(self.db,slots[0].recipe_id)
        self.service=ShoppingApplicationService(planrepo,ShoppingRequirementService(SQLiteShoppingIngredientRepository(self.db),PantryCatalog(),log),PantryService(SQLiteActivePlanPantryRepository(self.db,log),log),ShoppingListService(),log)
    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as c:return tuple(c.iterdump())
    def test_real_purchase_deducts_and_exactly_matches_rendered_rows(self):
        _,requirements,_=self.service.load_active_context()
        full=next(r for r in requirements if r.kind==RequirementKind.QUANTIFIED and r.required_quantity>0)
        part=next(r for r in requirements if r.kind==RequirementKind.QUANTIFIED and r.key!=full.key and r.required_quantity>0)
        pantry=next(r for r in requirements if r.kind==RequirementKind.PANTRY)
        self.service.save_pantry((PantryEntry(full.key,full.kind,full.required_quantity,unit=full.unit),PantryEntry(part.key,part.kind,part.required_quantity/2,unit=part.unit),PantryEntry(pantry.key,pantry.kind,have=True)))
        before=self.snapshot();plan,actual=self.service.build_active_shopping_list();p=ShoppingListExportService(self.service).build()
        keys={i.key for i in actual.items};self.assertNotIn(full.key,keys);self.assertNotIn(pantry.key,keys)
        self.assertEqual(next(i.quantity for i in actual.items if i.key==part.key),part.required_quantity/2)
        self.assertEqual([i['name'] for i in p['items']],[i.display_name for i in actual.items])
        for pitem,item in zip(p['items'],actual.items):
            if item.quantity is not None:
                self.assertEqual((pitem['quantity'].replace('.',','),pitem['unit']),display_quantity(item.quantity,item.unit,item.approximate))
        self.assertEqual(before,self.snapshot());self.assertEqual(p['start_date'],plan.start_date.isoformat())
    def test_real_export_is_read_only_even_when_served(self):
        before=self.snapshot();p=ShoppingListExportService(self.service).build();s=MobileTransferService(host='127.0.0.1');self.addCleanup(s.close);url=s.open(allow_upload=False);s.manager.prepare_shopping(p,URL)
        with build_opener(ProxyHandler({})).open(url+'shopping?'+urlencode({'id':p['list_id']}),timeout=10) as r:self.assertEqual(json.loads(r.read()),p)
        self.assertEqual(before,self.snapshot())


class ShoppingTransferTests(unittest.TestCase):
    def setUp(self):
        self.now=100.;self.service=MobileTransferService(host='127.0.0.1',clock=lambda:self.now);self.addCleanup(self.service.close)
        self.url=self.service.open(allow_upload=False);self.manager=self.service.manager;self.p=export_list(example_plan(),example_list());self.manager.prepare_shopping(self.p,URL)
    def request(self,op='',query=None,post=False,url=None,headers=None):
        addr=(url or self.url)+op+('?' + urlencode(query) if query else '')
        request=Request(addr,data=b'' if post else None,headers=headers or ({'X-HC-Upload':'1'} if post else {}))
        with build_opener(ProxyHandler({})).open(request,timeout=10) as r:return r.status,r.read(),r.headers
    def fetch_list(self):return self.request('shopping',{'id':self.p['list_id']})
    def assert_http(self,code,fn):
        with self.assertRaises(HTTPError) as c:fn()
        self.assertEqual(c.exception.code,code);c.exception.close()
    def test_reuse_same_qr_and_deadline(self):
        self.now+=240;self.assertEqual(self.service.open(),self.url);self.assertEqual(qr_png(self.url),qr_png(self.service.open()));self.assertEqual(self.manager.status()['remaining'],660);self.assertTrue(self.manager.public_status(self.manager.session.token)['upload_allowed'])
    def test_only_authorized_operations(self):
        st=json.loads(self.request('status')[1]);self.assertFalse(st['upload_allowed']);self.assertFalse(st['can_send']);self.assertTrue(st['shopping']);self.assert_http(403,lambda:self.request('begin',{'count':1,'total':1},True))
        self.assertEqual(self.service.open(),self.url);self.assertTrue(json.loads(self.request('status')[1])['can_send'])
    def test_upload_session_then_shopping_reuses(self):
        self.service.open();self.now+=360;self.manager.prepare_shopping(self.p,URL)
        self.assertEqual(self.service.open(allow_upload=False),self.url);self.assertEqual(self.manager.status()['remaining'],540);self.assertTrue(json.loads(self.request('status')[1])['upload_allowed'])
    def test_exact_attachment_and_two_downloads(self):
        for _ in range(2):
            code,raw,headers=self.fetch_list();self.assertEqual(code,200);self.assertEqual(json.loads(raw),self.p);self.assertIn(filename(self.p),headers['Content-Disposition']);self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertEqual(self.manager.status()['shopping_receipts'],0)
    def test_receipt_not_persistence_and_duplicate_receipts(self):
        for receipt in ['a'*32,'a'*32,'b'*32]:self.request('shopping-received',{'id':self.p['list_id'],'receipt':receipt},True)
        self.assertEqual(self.manager.status()['shopping_receipts'],2)
        self.assert_http(403,lambda:self.request('shopping-received',{'id':self.p['list_id'],'receipt':'c'*32},True,headers={'X-HC-Upload':'1','Origin':'https://evil.invalid'}))
    def test_unauthorized_token_and_other_routes(self):
        bad=self.url.replace(self.manager.session.token,'a'*43)
        self.assert_http(410,lambda:self.request('shopping',{'id':self.p['list_id']},url=bad));self.assert_http(404,lambda:self.request('shopping',{'id':'a'*64}));self.assert_http(404,lambda:self.request('db.sqlite3'))
    def test_revocation_and_new_session_does_not_expose_snapshot(self):
        self.manager.cancel();self.assert_http(410,self.fetch_list);self.assert_http(410,lambda:self.request('shopping-received',{'id':self.p['list_id'],'receipt':'a'*32},True));new=self.service.open();self.assertNotEqual(new,self.url);self.assertIsNone(json.loads(self.request('status',url=new)[1])['shopping'])
    def test_expiry(self):
        self.now+=900;self.assert_http(410,self.fetch_list);self.assertFalse(self.manager.status()['shopping_available']);self.assertEqual(json.loads(self.request('status')[1])['state'],'expired')
    def test_snapshot_replacement_rejects_old_content_and_receipts(self):
        previous=self.p;self.p=export_list(example_plan(),example_list(4));self.manager.prepare_shopping(self.p,URL);self.assert_http(404,lambda:self.request('shopping',{'id':previous['list_id']}));self.assertEqual(json.loads(self.fetch_list()[1]),self.p)
    def test_many_items(self):
        self.p=export_list(example_plan(days=28),example_list(1200),period_type='monthly');self.manager.prepare_shopping(self.p,URL);self.assertEqual(len(json.loads(self.fetch_list()[1])['items']),1200)
    def test_recipe_transfer_still_works_in_shared_session(self):
        self.service.open();content=b'Patata: 100 g';batch=json.loads(self.request('begin',{'count':1,'total':len(content)},True)[1])['batch']
        r=Request(self.url+'upload?'+urlencode({'batch':batch,'name':'recipe.txt'}),data=content,headers={'X-HC-Upload':'1'});with_open=build_opener(ProxyHandler({})).open(r,timeout=10);with_open.close()
        self.request('finish',{'batch':batch},True);paths=self.manager.take();self.assertEqual(paths[0].read_bytes(),content);self.manager.release();self.assertEqual(json.loads(self.fetch_list()[1]),self.p)
    def test_snapshot_is_immutable_after_preparation(self):
        self.p['items'][0]['name']='Changed locally';raw=json.loads(self.request('shopping',{'id':self.p['list_id']})[1]);self.assertNotEqual(raw['items'][0]['name'],self.p['items'][0]['name'])

    def test_open_shopping_reuses_then_recreates_expired_session(self):
        self.now+=123;self.assertEqual(self.service.open_shopping(self.p,URL),self.url);self.assertEqual(self.manager.status()['remaining'],777)
        self.now+=777;new=self.service.open_shopping(self.p,URL);self.assertNotEqual(new,self.url);self.assertEqual(self.manager.status()['remaining'],900);self.assert_http(410,self.fetch_list)
        self.assertEqual(json.loads(self.request('shopping',{'id':self.p['list_id']},url=new)[1]),self.p)

    def test_interrupted_download_no_false_receipt_and_retry(self):
        import socket
        from urllib.parse import urlsplit
        p=urlsplit(self.url);self.p=export_list(example_plan(days=30),example_list(1200),period_type='monthly');self.manager.prepare_shopping(self.p,URL)
        with socket.create_connection((p.hostname,p.port),timeout=5) as s:
            request=f'GET {p.path}shopping?id={self.p["list_id"]} HTTP/1.1\r\nHost: {p.netloc}\r\nConnection: close\r\n\r\n'
            s.sendall(request.encode('ascii'));s.recv(256)
        self.assertEqual(self.manager.status()['shopping_receipts'],0);self.assertEqual(len(json.loads(self.fetch_list()[1])['items']),1200)


class MobileURLConfigTests(unittest.TestCase):
    def test_only_url_saved_and_reloaded_without_database(self):
        import os
        from unittest.mock import patch
        from app.shopping_export import save_app_url,load_app_url
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'HEMOS_COMIDO_DATA_DIR':tmp}):
            self.assertEqual(load_app_url(),'');self.assertEqual(save_app_url(URL),URL);self.assertEqual(load_app_url(),URL)
            self.assertEqual([x.name for x in Path(tmp).iterdir()],['shopping_mobile_url.txt'])
