"""Optional desktop Chromium end-to-end check, not an iPhone test.
Usage: python scripts/test_shopping_pwa.py PATH_TO_STATIC_PACKAGE
Development only: Playwright and local Chromium. Not a runtime dependency.
"""
import argparse, copy, functools, json, sys, tempfile, threading
from datetime import date, timedelta
from decimal import Decimal
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.mobile_transfer import MobileTransferService
from app.models import MealType
from app.planning_models import WeeklyPlan, PlanSlot
from app.shopping_export import export_list
from app.shopping_models import ShoppingList, ShoppingListItem, RequirementKind


def make(start=date(2026,12,7), seed=12, qty='5.5', name='Calabacín'):
    slots=tuple(PlanSlot(i,start+timedelta(days=i),meal,rid,'private') for i in range(7) for meal,rid in [(MealType.COMIDA,1),(MealType.CENA,2)])
    p=WeeklyPlan(start,seed,slots)
    rows=ShoppingList((ShoppingListItem('1',name,RequirementKind.QUANTIFIED,Decimal(qty),'unidades'),ShoppingListItem('2','Curry',RequirementKind.PANTRY),ShoppingListItem('3','Pechuga de pollo de corral con un nombre largo',RequirementKind.QUANTIFIED,Decimal('750'),'g')))
    return export_list(p,rows)


def main():
    from playwright.sync_api import sync_playwright, expect
    parser=argparse.ArgumentParser();parser.add_argument('web',type=Path);parser.add_argument('--chromium',default='/usr/bin/chromium');args=parser.parse_args()
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self,*a):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(args.web)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();origin=f'http://127.0.0.1:{server.server_port}/'
    service=MobileTransferService(host='127.0.0.1');qr=service.open(allow_upload=False);payload=make();service.manager.prepare_shopping(payload,'https://example.invalid/hemos-comprado/')
    results=[]
    def ok(name):results.append(name);print('OK:',name,flush=True)
    try:
        with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
            folder=Path(temp);profile=folder/'profile';download_path=folder/'received.json'
            def launch():return pw.chromium.launch_persistent_context(str(profile),executable_path=args.chromium,headless=True,args=['--no-sandbox'],viewport={'width':390,'height':844},accept_downloads=True,is_mobile=True,has_touch=True,device_scale_factor=2)
            context=launch();page=context.pages[0];page.goto(qr)
            expect(page.locator('#shoppingPanel')).to_be_visible();expect(page.locator('#form')).to_be_hidden();ok('QR shopping-only UI, no unauthorized recipe upload')
            with page.expect_download() as info:page.locator('#shoppingDownload').click()
            info.value.save_as(download_path);assert json.loads(download_path.read_text())==payload
            for _ in range(40):
                if service.manager.status()['shopping_receipts']:break
                page.wait_for_timeout(50)
            assert service.manager.status()['shopping_receipts']==1;ok('Actual HTTP download and browser receipt')
            assert service.open()==qr;expect(page.locator('#form')).to_be_visible();ok('Live session reused for recipe operation')
            page.goto(origin);expect(page.locator('#offline')).to_contain_text('Interfaz offline preparada',timeout=15000)
            page.locator('#file').set_input_files(str(download_path));expect(page.locator('#count')).to_have_text('0 de 3 productos comprados');expect(page.locator('#offline')).to_contain_text('Disponible sin conexión');ok('Service worker controls page, shell cached, JSON stored in IndexedDB')
            expect(page.locator('.product').nth(0)).to_contain_text('5,5 unidades');expect(page.locator('.product').nth(1).locator('.amount')).to_have_text('');assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');ok('Exact Spanish quantities, pantry item and narrow mobile geometry')
            page.locator('.product').nth(0).locator('.name').click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');expect(page.locator('.product').first).to_have_class('product checked');assert page.locator('.product .name').first.evaluate("el=>getComputedStyle(el).textDecorationLine.includes('line-through')");ok('Whole row marks, strike-through and progress')
            page.locator('#hidePurchased').check();expect(page.locator('.product')).to_have_count(2);page.locator('#hidePurchased').uncheck();expect(page.locator('.product')).to_have_count(3);ok('Hide and restore purchased entries')
            page.locator('#file').set_input_files(str(download_path));expect(page.locator('#status')).to_contain_text('Conservamos tus marcas');expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');ok('Duplicate preserves marks')
            def import_data(obj, name):
                f=folder/name;f.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8');page.locator('#file').set_input_files(str(f));return f
            modified=make(qty='6.25');modified_path=import_data(modified,'modified.json');expect(page.locator('#conflict')).to_be_visible();page.locator('#cancelConflict').click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');ok('Modified same period can be cancelled')
            page.locator('#file').set_input_files(str(modified_path));expect(page.locator('#conflict')).to_be_visible();page.locator('#keepNew').click();expect(page.locator('#count')).to_have_text('0 de 3 productos comprados');expect(page.locator('.product').first).to_contain_text('6,25 unidades');page.locator('#openLists').click();expect(page.locator('.choice')).to_have_count(2);ok('Modified list stored independently')
            page.locator('.choice').last.click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');ok('Older list restored with marks')
            corrupt=copy.deepcopy(payload);corrupt['items'][0]['name']='Changed';import_data(corrupt,'bad.json');expect(page.locator('#error')).to_be_visible();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');ok('Corrupt fingerprint rejected without loss')
            invalid=copy.deepcopy(payload);invalid['schema_version']=99;import_data(invalid,'invalid.json');expect(page.locator('#error')).to_be_visible();ok('Incompatible schema rejected')
            inject=make(start=date(2026,12,14),name='<img src=x onerror=alert(1)>');import_data(inject,'literal.json');expect(page.locator('.product .name').first).to_have_text('<img src=x onerror=alert(1)>');assert page.locator('.product img').count()==0;ok('Names treated as text, not markup')
            page.locator('#openLists').click();expect(page.locator('.choice')).to_have_count(3);page.locator('.choice').last.click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados')
            service.close();server.shutdown();server.server_close();thread.join();context.close()
            context=launch();context.set_offline(True);page=context.pages[0];page.goto(origin,wait_until='load');expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');expect(page.locator('#offline')).to_contain_text('Disponible sin conexión',timeout=15000);ok('FULL browser close, both servers off, offline fresh launch retains list and marks')
            page.locator('.product').nth(1).locator('.name').click();expect(page.locator('#count')).to_have_text('2 de 3 productos comprados');page.locator('.product').first.locator('.name').click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');page.locator('#hidePurchased').check();expect(page.locator('.product')).to_have_count(2);ok('Offline mark, unmark and hide')
            context.close();context=launch();context.set_offline(True);page=context.pages[0];page.goto(origin);expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');expect(page.locator('#hidePurchased')).to_be_checked();expect(page.locator('.product')).to_have_count(2);ok('Second offline fresh launch preserves new marks and preferences')
            page.locator('#hidePurchased').uncheck();page.locator('.product').nth(0).locator('.name').click();expect(page.locator('#count')).to_have_text('2 de 3 productos comprados');page.locator('.product').nth(2).locator('.name').click();expect(page.locator('#completed')).to_be_visible();ok('Offline completion')
            page.once('dialog',lambda d:d.dismiss());page.locator('#reset').click();expect(page.locator('#completed')).to_be_visible();page.once('dialog',lambda d:d.accept());page.locator('#reset').click();expect(page.locator('#count')).to_have_text('0 de 3 productos comprados');ok('Reset cancellation and confirmation')
            page.locator('.product').first.locator('.name').click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados')
            with page.expect_download() as b:page.locator('#backup').click()
            backup_path=folder/'backup.json';b.value.save_as(backup_path);backup=json.loads(backup_path.read_text());assert len(backup['checked'])==1;ok('Offline backup contains progress')
            page.once('dialog',lambda d:d.dismiss());page.locator('#remove').click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados')
            page.once('dialog',lambda d:d.accept());page.locator('#remove').click();expect(page.locator('#count')).to_have_text('0 de 3 productos comprados');page.locator('#file').set_input_files(str(backup_path));expect(page.locator('#conflict')).to_be_visible();page.locator('#keepNew').click();expect(page.locator('#count')).to_have_text('1 de 3 productos comprados');ok('Offline delete and restore backup preserves other lists')
            changed=make(qty='7.25');import_data(changed,'changed.json');expect(page.locator('#conflict')).to_be_visible();page.once('dialog',lambda d:d.accept());page.locator('#replaceOld').click();expect(page.locator('#count')).to_have_text('0 de 3 productos comprados');expect(page.locator('.product').first).to_contain_text('7,25 unidades');ok('Explicit replacement resets marks')
            empty=export_list(WeeklyPlan(date(2027,1,1),123,()),ShoppingList(()));import_data(empty,'empty.json');expect(page.locator('#noRows')).to_have_text('No necesitamos comprar nada.');expect(page.locator('#count')).to_have_text('0 de 0 productos comprados');ok('Empty list no divide by zero')
            page.locator('#openLists').click();page.locator('.choice').nth(1).click();page.evaluate("window.__oldTransaction=IDBDatabase.prototype.transaction;IDBDatabase.prototype.transaction=function(stores,mode){const t=window.__oldTransaction.call(this,stores,mode);if(mode==='readwrite')t.abort();return t;}")
            page.locator('.product').first.locator('.name').click();expect(page.locator('#error')).to_be_visible();page.evaluate('IDBDatabase.prototype.transaction=window.__oldTransaction');ok('Storage failure surfaced; no fake confirmation')
            context.close()
    finally:
        service.close()
        if thread.is_alive():server.shutdown();server.server_close();thread.join()
    print(f'{len(results)} browser checks passed. Chromium desktop, not Safari/iOS.',flush=True)

if __name__=='__main__':main()
