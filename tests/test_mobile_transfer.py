"""Real loopback HTTP and deterministic session tests; no waiting 15 minutes."""
import io
import json
import logging
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, ProxyHandler

from app.mobile_transfer import (MobileTransferService, SessionManager, TransferError, SESSION_SECONDS,
                                 MAX_FILE, MAX_FILES, MAX_TOTAL, BATCH_IDLE_SECONDS, qr_png, safe_filename)
from app.models import MealType
from app.models import LIBRARY_TYPES
from app.recipe_extraction import extract_batch, reviewed_recipe, analyze_recipes
from app.repository import RecipeRepository
from app.import_service import ImportService

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'TEST_DATA' / 'block04a'
EXCEL = ROOT / 'TEST_DATA' / 'recetas_aprobadas.xlsx'
TEXT = b'Sopa de prueba\nIngredientes\nPatata: 200 g\nPreparacion\nMezclar.'


class Clock:
    def __init__(self): self.now = 100.0
    def __call__(self): return self.now
    def advance(self, seconds): self.now += seconds


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.manager = SessionManager(clock=self.clock)
        self.addCleanup(self.manager.close)
        self.session = self.manager.ensure()
        self.token = self.session.token
    def batch(self, count=1, total=len(TEXT)):
        return self.manager.begin(self.token, count, total)
    def receive(self, batch, name='test.txt', content=TEXT):
        return self.manager.receive(self.token, batch, name, len(content), io.BytesIO(content).read)
    def test_secure_token_and_15_minutes(self):
        self.assertRegex(self.token, r'^[A-Za-z0-9_-]{43}$')
        self.assertEqual(self.session.deadline, self.clock.now + SESSION_SECONDS)
        self.assertEqual(self.manager.status()['remaining'], 900)
    def test_reuse_remaining(self):
        self.clock.advance(300)
        self.assertIs(self.manager.ensure(), self.session)
        self.assertEqual(self.manager.status()['remaining'],600)
    def test_expiry_and_new_token(self):
        self.clock.advance(899)
        self.manager.authorize(self.token)
        self.clock.advance(1)
        with self.assertRaises(TransferError): self.manager.authorize(self.token)
        self.assertNotEqual(self.manager.ensure().token,self.token)
        self.assertEqual(self.manager.status()['remaining'],900)
    def test_incorrect_token_all_operations(self):
        for f,args in [(self.manager.connect,('wrong',)),(self.manager.begin,('wrong',1,5)),(self.manager.finish,('wrong','a')),(self.manager.receive,('wrong','a','test.txt',1,lambda n:b'a'))]:
            with self.subTest(f=f.__name__),self.assertRaises(TransferError): f(*args)
    def test_invalid_batch_id(self):
        self.batch()
        with self.assertRaises(TransferError): self.receive('wrong')
    def test_explicit_cancel_invalidates(self):
        batch=self.batch(); path=self.receive(batch); self.manager.finish(self.token,batch)
        self.manager.cancel()
        self.assertTrue(path.exists()); self.assertEqual(self.manager.status()['count'],1)
        self.assertEqual(self.manager.take(),(path,)); self.manager.release(); self.assertFalse(path.exists())
        with self.assertRaises(TransferError): self.manager.authorize(self.token)
    def test_limits(self):
        for n,total in [(0,1),(MAX_FILES+1,1),(1,0),(1,MAX_TOTAL+1)]:
            with self.subTest(n=n,total=total),self.assertRaises(TransferError): self.batch(n,total)
        batch=self.batch(2,MAX_TOTAL)
        with self.assertRaises(TransferError): self.manager.receive(self.token,batch,'x.txt',MAX_FILE+1,lambda n:self.fail('read invalid'))
    def test_total_declared_enforced(self):
        batch=self.batch(1,1)
        with self.assertRaises(TransferError): self.receive(batch)
    def test_count_declared_enforced(self):
        batch=self.batch(1,2*len(TEXT)); self.receive(batch)
        with self.assertRaises(TransferError): self.receive(batch)
    def test_path_names_and_windows_reserved(self):
        for bad in ['../x.txt','..\\x.txt','C:x.txt','x.heic','x\x00.txt','x.doc','x.xls']:
            with self.subTest(bad=bad),self.assertRaises(TransferError): safe_filename(bad)
        self.assertEqual(safe_filename('CON.txt'),'receta_CON.txt')
    def test_duplicate_names_no_overwrite(self):
        batch=self.batch(2,2*len(TEXT)); a=self.receive(batch); b=self.receive(batch)
        self.assertNotEqual(a,b); self.assertEqual(a.name,b.name)
        self.assertEqual(a.read_bytes(),b.read_bytes())
    def test_interrupted_upload_removes_partial(self):
        batch=self.batch(); stream=io.BytesIO(TEXT[:3])
        with self.assertRaises(TransferError): self.manager.receive(self.token,batch,'test.txt',len(TEXT),stream.read)
        self.assertFalse(list(Path(self.manager.temp.name).iterdir()))
        self.assertFalse(self.manager.status()['receiving'])
    def test_expiry_during_upload(self):
        batch=self.batch()
        def read(n): self.clock.advance(901); return TEXT
        with self.assertRaises(TransferError): self.manager.receive(self.token,batch,'test.txt',len(TEXT),read)
        self.assertFalse(list(Path(self.manager.temp.name).iterdir()))
    def test_abandoned_batch_releases_valid_files(self):
        batch=self.batch(2,2*len(TEXT)); path=self.receive(batch)
        self.assertFalse(self.manager.status()['can_review'])
        self.clock.advance(BATCH_IDLE_SECONDS)
        self.assertTrue(self.manager.status()['can_review']); self.assertTrue(self.manager.status()['interrupted'])
        self.assertEqual(self.manager.take(),(path,))
    def test_expiry_preserves_valid_pending(self):
        batch=self.batch(); path=self.receive(batch); self.manager.finish(self.token,batch)
        self.clock.advance(900)
        self.assertTrue(self.manager.status()['can_review']); self.assertEqual(self.manager.take(),(path,))
        self.assertTrue(path.exists())
    def test_lease_protects_files_and_cleanup(self):
        batch=self.batch(); path=self.receive(batch); self.manager.finish(self.token,batch)
        self.assertEqual(self.manager.take(),(path,)); self.assertEqual(self.manager.take(),())
        with self.assertRaises(TransferError): self.batch()
        self.manager.cancel(); self.assertTrue(path.exists())
        self.manager.release(); self.assertFalse(path.exists())
    def test_pc_guard_prevents_concurrent_pdfium(self):
        self.assertTrue(self.manager.pause_for_pc())
        with self.assertRaises(TransferError): self.batch()
        self.manager.resume_pc(); self.batch()
        self.assertFalse(self.manager.pause_for_pc())
    def test_disguised_formats_rejected(self):
        batch=self.batch(4,4*len(TEXT))
        for ext in ['png','jpg','docx','pdf']:
            with self.subTest(ext=ext),self.assertRaises(TransferError): self.receive(batch,'fake.'+ext)
        self.assertFalse(list(Path(self.manager.temp.name).iterdir()))
    def test_cancel_during_inflight_keeps_resources_until_done(self):
        batch=self.batch(); started=threading.Event(); release=threading.Event(); errors=[]
        def reader(n): started.set(); release.wait(5); return TEXT
        def run():
            try: self.manager.receive(self.token,batch,'test.txt',len(TEXT),reader)
            except TransferError as e: errors.append(e)
        th=threading.Thread(target=run); th.start()
        try:
            self.assertTrue(started.wait(5)); self.manager.cancel(); self.assertTrue(self.manager.status()['receiving'])
        finally:
            release.set(); th.join(5)
        self.assertFalse(th.is_alive()); self.assertEqual(len(errors),1)
        self.assertFalse(list(Path(self.manager.temp.name).iterdir()))


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock()
        self.svc=MobileTransferService(clock=self.clock,host='127.0.0.1')
        self.addCleanup(self.svc.close)
        self.url=self.svc.open()
    def request(self, op='', params=None, data=None, headers=None, url=None):
        u=(url or self.url)+op+('?' + urlencode(params) if params else '')
        r=Request(u,data=data,headers=headers or {})
        with build_opener(ProxyHandler({})).open(r,timeout=10) as response:
            return response.status,response.read()
    def post(self,op,params,data=b''):
        return json.loads(self.request(op,params,data,{'X-HC-Upload':'1'})[1])
    def send(self, files):
        batch=self.post('begin',{'count':len(files),'total':sum(len(b) for _,b in files)})['batch']
        for name,data in files: self.post('upload',{'name':name,'batch':batch},data)
        return self.post('finish',{'batch':batch})['pending']
    def test_page_and_connection(self):
        status,body=self.request(); self.assertEqual(status,200)
        self.assertIn(b'ENVIAR ARCHIVOS',body); self.assertIn(b'multiple',body)
        self.assertTrue(self.svc.manager.status()['connected'])
        self.assertEqual(self.request('icon')[0],200)
    def test_qr_png_real_and_session_reuse(self):
        from PIL import Image
        with Image.open(io.BytesIO(qr_png(self.url))) as im:
            self.assertEqual(im.format,'PNG'); self.assertEqual(im.width,im.height); self.assertGreater(im.width,200)
        self.clock.advance(120); self.assertEqual(self.svc.open(),self.url)
        self.assertEqual(qr_png(self.svc.open()),qr_png(self.url))
    def test_expired_http_requests_and_new_url(self):
        self.clock.advance(900)
        with self.assertRaises(HTTPError) as ctx: self.request()
        self.assertEqual(ctx.exception.code,410); ctx.exception.close()
        new=self.svc.open(); self.assertNotEqual(self.url,new); self.assertEqual(self.request(url=new)[0],200)
    def test_csrf_and_no_arbitrary_routes(self):
        for op,params,data,headers,code in [('begin',{'count':1,'total':1},b'',{},403),('begin',{'count':1,'total':1},b'',{'X-HC-Upload':'1','Origin':'http://evil.example'},403),('db.sqlite3',None,None,{},404),('begin',None,None,{},403)]:
            with self.subTest(op=op,code=code),self.assertRaises(HTTPError) as ctx: self.request(op,params,data,headers)
            self.assertEqual(ctx.exception.code,code); ctx.exception.close()
    def test_multiple_actual_formats_and_cleanup(self):
        files=[(p.name,p.read_bytes()) for p in (DATA/'receta.png',DATA/'receta.jpg',DATA/'receta.webp',DATA/'receta_texto.pdf',DATA/'receta_escaneada.pdf',DATA/'receta.docx',EXCEL,DATA/'receta.txt')]
        self.assertEqual(self.send(files),len(files)); paths=self.svc.manager.take()
        self.assertEqual([p.read_bytes() for p in paths],[data for _,data in files])
        root=Path(self.svc.manager.temp.name); self.svc.manager.release(); self.assertFalse(list(root.iterdir()))
        self.svc.close(); self.assertFalse(root.exists())
    def test_partial_failure_keeps_valid(self):
        batch=self.post('begin',{'count':3,'total':3*len(TEXT)})['batch']
        self.post('upload',{'batch':batch,'name':'a.txt'},TEXT)
        with self.assertRaises(HTTPError) as ctx: self.post('upload',{'batch':batch,'name':'fake.png'},TEXT)
        self.assertEqual(ctx.exception.code,422); ctx.exception.close()
        self.post('upload',{'batch':batch,'name':'b.txt'},TEXT)
        self.assertEqual(self.post('finish',{'batch':batch})['pending'],2)
    def test_real_socket_interruption(self):
        batch=self.post('begin',{'count':1,'total':len(TEXT)})['batch']
        address=urlsplit(self.url); sock=socket.create_connection((address.hostname,address.port),timeout=5)
        with sock:
            path=address.path+'upload?'+urlencode({'batch':batch,'name':'test.txt'})
            sock.sendall(f'POST {path} HTTP/1.1\r\nHost: {address.netloc}\r\nX-HC-Upload: 1\r\nContent-Length: {len(TEXT)}\r\nConnection: close\r\n\r\n'.encode()+TEXT[:4]); sock.shutdown(socket.SHUT_WR)
            with sock.makefile('rb') as reply:
                self.assertIn(b'400',reply.readline())
        self.assertEqual(self.post('finish',{'batch':batch})['pending'],0)
        self.assertFalse(list(Path(self.svc.manager.temp.name).iterdir()))
    def test_same_import_engine_no_writes_before_confirmation(self):
        self.send([('galletas.docx',(DATA/'galletas_de_mantequilla.docx').read_bytes()),('recetas.xlsx',EXCEL.read_bytes())])
        paths=self.svc.manager.take()
        with tempfile.TemporaryDirectory() as tmp:
            log=logging.getLogger('mobile-import-test'); repo=RecipeRepository(Path(tmp)/'db.sqlite3',log); service=ImportService(repo,log)
            drafts,excel,errors=extract_batch(paths,service,MealType.DULCES)
            self.assertFalse(errors); self.assertEqual(len(excel),21); self.assertEqual(len(drafts),1)
            self.assertEqual(drafts[0].meal_type,MealType.DULCES); self.assertEqual(drafts[0].name,'Galletas de mantequilla')
            drafts[0].name='Galletas corregidas'; drafts[0].preparation='Preparación revisada'
            recipe=reviewed_recipe(drafts[0]); analysis=analyze_recipes(service,excel+[recipe])
            self.assertEqual(sum(len(repo.list_recipes(k)) for k in LIBRARY_TYPES),0)
            # Simulate final user confirmation, then no dependency on original files.
            service.apply(analysis); self.svc.manager.release()
            rows=repo.list_recipes(MealType.DULCES); self.assertEqual(len(rows),1); self.assertEqual(rows[0]['name'],'Galletas corregidas')
            self.assertEqual(repo.preparation_for(rows[0]['id']),'Preparación revisada')
    def test_shared_unicode_recipe_received_and_confirmed(self):
        text='🍕 Pizza 👩🏽‍🍳 ❤️\nIngredientes\nHarina: 100 g\nPreparación\nMezclar.'.encode('utf-8')
        self.assertEqual(self.send([('pizza.txt',text)]),1);paths=self.svc.manager.take()
        with tempfile.TemporaryDirectory() as tmp:
            log=logging.getLogger('mobile-shared-test');repo=RecipeRepository(Path(tmp)/'db.sqlite3',log);service=ImportService(repo,log)
            drafts,excel,errors=extract_batch(paths,service,MealType.SHARED);self.assertFalse(errors);self.assertFalse(excel);self.assertEqual(drafts[0].meal_type,MealType.SHARED)
            recipe=reviewed_recipe(drafts[0]);analysis=analyze_recipes(service,[recipe]);self.assertEqual(repo.list_recipes(MealType.COMIDA),[]);service.apply(analysis)
            c=repo.list_recipes(MealType.COMIDA);d=repo.list_recipes(MealType.CENA);self.assertEqual(c,d);self.assertEqual(c[0]['name'],'🍕 Pizza 👩🏽‍🍳 ❤️');self.assertEqual(len(c),1)
        self.svc.manager.release()

    def test_cancel_import_without_database_changes(self):
        self.send([('sopa.txt',TEXT)]); paths=self.svc.manager.take()
        with tempfile.TemporaryDirectory() as tmp:
            log=logging.getLogger('mobile-cancel-test'); repo=RecipeRepository(Path(tmp)/'db.sqlite3',log); service=ImportService(repo,log)
            for meal in LIBRARY_TYPES:
                drafts,_,errors=extract_batch(paths,service,meal)
                self.assertFalse(errors); self.assertEqual(drafts[0].meal_type,meal)
            self.svc.manager.release()
            self.assertEqual(sum(len(repo.list_recipes(k)) for k in LIBRARY_TYPES),0)

    def test_received_png_runs_existing_ocr(self):
        self.send([('captura.png',(DATA/'receta.png').read_bytes())]); paths=self.svc.manager.take()
        with tempfile.TemporaryDirectory() as tmp:
            log=logging.getLogger('mobile-ocr-test'); repo=RecipeRepository(Path(tmp)/'db.sqlite3',log); service=ImportService(repo,log)
            drafts,excel,errors=extract_batch(paths,service,MealType.CENA)
            self.assertFalse(errors); self.assertFalse(excel); self.assertEqual(len(drafts),1)
            self.assertEqual(drafts[0].meal_type,MealType.CENA)
            self.assertEqual([(i.quantity,i.unit) for i in drafts[0].ingredients],[('300','g'),('120','g'),('200','g'),('16','unidad'),('25','ml'),('2','unidad')])
            self.assertEqual(sum(len(repo.list_recipes(k)) for k in LIBRARY_TYPES),0)
        self.svc.manager.release()

    def test_repeated_send_after_review_keeps_same_qr(self):
        self.send([('primera.txt',TEXT)]); self.svc.manager.take(); self.svc.manager.release()
        self.clock.advance(200); self.assertEqual(self.svc.open(),self.url)
        self.assertEqual(self.send([('segunda.txt',TEXT)]),1)
        self.assertEqual(self.svc.manager.status()['remaining'],700)

    def test_http_logs_never_include_tokens(self):
        logger=self.svc.manager.log; out=io.StringIO(); handler=logging.StreamHandler(out)
        old=logger.level; logger.setLevel(logging.INFO); logger.addHandler(handler)
        try:
            self.request(); self.send([('test.txt',TEXT)])
            self.svc.manager.cancel()
            self.assertIn('Lote móvil terminado',out.getvalue())
            self.assertNotIn(self.url,out.getvalue())
            self.assertNotIn(self.url.split('/')[-2],out.getvalue())
        finally:
            logger.removeHandler(handler); logger.setLevel(old); handler.close()


class SessionStatusTests(unittest.TestCase):
    setUp = HTTPTests.setUp
    request = HTTPTests.request
    post = HTTPTests.post
    send = HTTPTests.send

    def state(self, url=None):
        return json.loads(self.request('status',url=url)[1])

    def test_status_uses_original_deadline_after_late_scan_and_reload(self):
        self.clock.advance(180)
        self.request()
        self.assertEqual(self.state()['remaining'],720)
        self.request(); self.clock.advance(15)
        self.assertEqual(self.state()['remaining'],705)
        self.assertEqual(self.svc.open(),self.url)

    def test_closed_and_expired_distinct_and_no_permissions(self):
        self.svc.manager.cancel()
        self.assertEqual(self.state()['state'],'closed')
        new=self.svc.open(); self.assertNotEqual(new,self.url)
        self.clock.advance(900)
        self.assertEqual(self.state(new)['state'],'expired')
        self.assertEqual(self.state()['state'],'closed')
        for url in (self.url,new):
            for op,params in [('begin',{'count':1,'total':5}),('upload',{'name':'a.txt','batch':'a'}),('finish',{'batch':'a'})]:
                with self.assertRaises(HTTPError) as ctx: self.request(op,params,b'',{'X-HC-Upload':'1'},url=url)
                self.assertEqual(ctx.exception.code,410); ctx.exception.close()

    def test_terminal_receipt_expires_and_unknown_tokens_rejected(self):
        self.svc.manager.cancel(); self.clock.advance(1801)
        for url in (self.url,self.url.rsplit('/',2)[0]+'/'+'A'*43+'/'):
            with self.assertRaises(HTTPError) as ctx: self.state(url)
            self.assertEqual(ctx.exception.code,410); ctx.exception.close()

    def test_status_blocks_new_batch_until_review_released(self):
        self.send([('a.txt',TEXT)])
        self.assertFalse(self.state()['can_send'])
        paths=self.svc.manager.take(); self.assertTrue(self.state()['processing'])
        self.assertFalse(self.state()['can_send'])
        with self.assertRaises(HTTPError) as ctx: self.post('begin',{'count':1,'total':len(TEXT)})
        self.assertEqual(ctx.exception.code,409); ctx.exception.close()
        self.svc.manager.release(); self.assertFalse(paths[0].exists())
        self.assertTrue(self.state()['can_send']); self.assertEqual(self.send([('b.txt',TEXT)]),1)

    def test_disconnect_pending_and_leased_preserves_complete(self):
        self.send([('a.txt',TEXT)]); self.svc.manager.cancel()
        paths=self.svc.manager.take(); self.assertEqual(len(paths),1); self.assertTrue(paths[0].exists())
        self.assertEqual(self.state()['state'],'closed')
        self.svc.manager.release(); self.assertFalse(paths[0].exists())

    def test_finish_early_marks_incomplete_and_preserves_valid(self):
        b=self.post('begin',{'count':2,'total':2*len(TEXT)})['batch']
        self.post('upload',{'batch':b,'name':'a.txt'},TEXT)
        self.assertFalse(self.svc.manager.status()['can_review'])
        self.post('finish',{'batch':b})
        self.assertTrue(self.svc.manager.status()['interrupted'])
        self.assertEqual(len(self.svc.manager.take()),1)

    def test_page_single_picker_and_terminal_polling(self):
        _,page=self.request(); text=page.decode()
        self.assertEqual(text.count('type="file"'),1)
        for expected in ('ELEGIR ARCHIVOS','ENVIAR ARCHIVOS','HEMOS CERRADO SESIÓN','HEMOS AGOTADO EL TIEMPO','visibilitychange',"base+'status'"):
            self.assertIn(expected,text)
        self.assertNotIn('capture="environment"',text)

    def test_terminal_reload_is_read_only_receipt(self):
        self.svc.manager.cancel()
        with self.assertRaises(HTTPError) as ctx: self.request()
        with ctx.exception as response:
            self.assertEqual(response.code,410); body=response.read().decode()
            self.assertIn('HEMOS CERRADO SESIÓN',body); self.assertNotIn('type="file"',body)
        new=self.svc.open(); self.clock.advance(900)
        with self.assertRaises(HTTPError) as ctx: self.request(url=new)
        with ctx.exception as response:
            self.assertIn('HEMOS AGOTADO EL TIEMPO',response.read().decode())

    def test_disconnect_incomplete_batch_preserves_previously_received(self):
        b=self.post('begin',{'count':2,'total':2*len(TEXT)})['batch']
        self.post('upload',{'batch':b,'name':'a.txt'},TEXT)
        self.svc.manager.cancel()
        self.assertTrue(self.svc.manager.status()['interrupted'])
        paths=self.svc.manager.take(); self.assertEqual(len(paths),1); self.assertEqual(paths[0].read_bytes(),TEXT)
        self.svc.manager.release(); self.assertFalse(paths[0].exists())

    def test_ocr_marker_same_result_pc_and_mobile(self):
        p=DATA/'vinetas_ocr.png'; self.send([(p.name,p.read_bytes())]); paths=self.svc.manager.take()
        with tempfile.TemporaryDirectory() as tmp:
            log=logging.getLogger('marker-parity'); repo=RecipeRepository(Path(tmp)/'db.sqlite3',log); service=ImportService(repo,log)
            pc,_,errors=extract_batch([p],service,MealType.COMIDA); self.assertFalse(errors)
            mobile,_,errors=extract_batch(paths,service,MealType.COMIDA); self.assertFalse(errors)
            self.assertEqual(reviewed_recipe(pc[0]),reviewed_recipe(mobile[0]))
            self.assertEqual(sum(len(repo.list_recipes(k)) for k in LIBRARY_TYPES),0)
        self.svc.manager.release()
