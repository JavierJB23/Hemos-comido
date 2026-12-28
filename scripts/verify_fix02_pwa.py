"""Integration with UNMODIFIED FIX01 PWA; run with Playwright and local site.
Usage: python scripts/verify_fix02_pwa.py PATH_TO_SITE HC_SCREEN_DIR
First run Qt acceptance with HC_SCREEN_DIR pointing at the synthetic evidence.
"""
import argparse,base64,functools,json,shutil,tempfile,threading,time
from pathlib import Path
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright,expect

def wait(page,expression):
    deadline=time.monotonic()+25
    while not page.evaluate(expression):
        if time.monotonic()>deadline:raise AssertionError(expression)
        page.wait_for_timeout(100)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('site',type=Path);parser.add_argument('evidence',type=Path)
    args=parser.parse_args()
    expected={'A_antes':'0'*14,'A_despues':'2002'+'0'*10,'B_despues':'20022'+'0'*9,
              'D_despues':'20021'+'0'*9,'E_despues':'0'*14}
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        d=Path(temp);site=d/'site';shutil.copytree(args.site,site)
        class Handler(SimpleHTTPRequestHandler):
            def log_message(self,*a):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(d)))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        origin=f'http://127.0.0.1:{server.server_port}/site/'
        ctx=None;closed=False
        def launch(offline=False):
            nonlocal ctx
            ctx=pw.chromium.launch_persistent_context(str(d/'profile'),headless=True,viewport={'width':390,'height':844},is_mobile=True,has_touch=True,args=['--no-sandbox'])
            ctx.set_offline(offline);page=ctx.pages[0];page.goto(origin);wait(page,'()=>storageReady&&cacheReady');return page
        try:
            page=launch()
            for i,(name,mask) in enumerate(expected.items()):
                packet=json.loads((args.evidence/(name+'.json')).read_text(encoding='utf-8'))
                data=base64.b64encode((args.evidence/(name+'.qr.png')).read_bytes()).decode()
                decoded=page.evaluate("""async data=>{const b=Uint8Array.from(atob(data),x=>x.charCodeAt(0)),im=await createImageBitmap(new Blob([b],{type:'image/png'})),canvas=document.createElement('canvas');canvas.width=im.width;canvas.height=im.height;const g=canvas.getContext('2d');g.drawImage(im,0,0);const pixels=g.getImageData(0,0,canvas.width,canvas.height);return jsQR(pixels.data,pixels.width,pixels.height,{inversionAttempts:'dontInvert'})?.data;}""",data)
                assert decoded==packet['frame'] and packet['wire'][0]==4
                actual=page.evaluate('async f=>await HCCompact.decode(f,validate)',decoded)
                assert actual['plan']['rations_v4']==mask==packet['packet']['plan']['rations_v4']
                assert actual['pantry']==packet['packet']['pantry']
                assert actual['shopping']==packet['packet']['shopping']
                if i:page.once('dialog',lambda msg:msg.accept())
                page.evaluate('async f=>{const p=await HCCompact.decode(f,validate);await run(()=>HCMobile.importPacket(p));}',decoded)
                expect(page.locator('#status')).to_contain_text('Datos guardados')
                page.locator('#mobileTabs [data-tab=pantry]').click()
                expect(page.locator('#mobileTabs [data-tab]')).to_have_count(3)
                expect(page.locator('.hc-ration-row')).to_have_count(14)
                expect(page.locator('.hc-rations-block input,.hc-rations-block select,.hc-rations-block button')).to_have_count(0)
                assert page.locator('.hc-ration-state').all_text_contents()==[n+(' ración' if n=='1' else ' raciones') for n in mask]
                if name=='D_despues':
                    page.screenshot(path=str(args.evidence/'PWA_D_reparto.png'),full_page=True)
                print('OK:',name,'PNG → jsQR → HCM1 v4 → IndexedDB + tres pestañas, cantidades y compra exactas',flush=True)
            ctx.close();ctx=None;server.shutdown();server.server_close();thread.join();closed=True
            page=launch(True);page.locator('#mobileTabs [data-tab=pantry]').click()
            expect(page.locator('.hc-ration-row')).to_have_count(14)
            assert all(x=='0 raciones' for x in page.locator('.hc-ration-state').all_text_contents())
            print('OK: reapertura offline sin servidor conserva último guardado',flush=True)
        finally:
            if ctx:ctx.close()
            if not closed:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':main()
