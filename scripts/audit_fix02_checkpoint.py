import os,sys,subprocess,tempfile,json,time,sqlite3
from pathlib import Path
from contextlib import closing
BASE=Path(sys.argv[1]).resolve();NEW=Path(sys.argv[2]).resolve()
def run(root,code,*args):
    env=os.environ.copy();env['PYTHONPATH']=str(root)+os.pathsep+str(root/'tests');env['PYTHONDONTWRITEBYTECODE']='1'
    p=subprocess.run([sys.executable,'-c',code,*map(str,args)],cwd=root,env=env,capture_output=True,text=True,timeout=30)
    if p.returncode:raise RuntimeError(p.stdout+'\n'+p.stderr)
    return p.stdout.strip()
def proc(root,code,*args):
    env=os.environ.copy();env['PYTHONPATH']=str(root)+os.pathsep+str(root/'tests');env['PYTHONDONTWRITEBYTECODE']='1'
    return subprocess.Popen([sys.executable,'-u','-c',code,*map(str,args)],cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
common='''from test_block07_sync import services, LOG
from app.peer_sync import SyncStore
from app.peer_transport import Pairing, PeerEndpoint, set_pairing, load_pairing
from app.recipe_library_service import RecipeLibraryService
from app.recipe_extraction import IngredientDraft,RecipeDraft,reviewed_recipe
from app.models import MealType
from app.shopping_models import PantryEntry
from app.shopping_export import export_list
from app.shopping_qr import encode_single,qr_matrix
from test_block05 import START
from decimal import Decimal as D
from pathlib import Path
from datetime import datetime,timezone
import sys,json,sqlite3
from contextlib import closing
'''
acceptance='''from test_block10 import requirements,parsed
from test_shopping import ing
import json
cases=[('Ternera',[(2,'filete'),(300,'g')]),('Carne picada de pollo',[(250,'g'),('.5','kg')]),('Clara de huevo',[(7,'unidad'),(630,'g')]),('Queso crema',[(50,'g'),(15,'ml')]),('Salsa de soja',[(2,'cucharada'),(3,'cucharadita'),(20,'ml')]),('Harina',[(100,'g'),(3,'cucharada')]),('Miel',[(20,'g'),(1,'cucharada')]),('Merluza',[(200,'g'),(2,'filete')]),('Huevos',[(2,'unidad'),(3,'unidad')]),('XYZ',[(200,'g'),(2,'piezas')])]
res={n:[(r.key,str(r.required_quantity),r.unit,r.approximate,r.conversion_details) for r in requirements(*(ing(1,n,q,u) for q,u in rows))] for n,rows in cases}
res['Peso explícito']=[(r.key,str(r.required_quantity),r.unit,r.approximate,r.conversion_details) for r in requirements(parsed('2 filetes de pollo (300 g en total)'))]
print(json.dumps(res,ensure_ascii=False,sort_keys=True))'''
old=run(BASE,acceptance);new=run(NEW,acceptance);assert old==new
print('11 escenarios de aceptación: resultados, identidades, aproximación y trazabilidad idénticos FIX01/FIX02.')
for n,rows in json.loads(new).items():print(n,':','; '.join(('≈ ' if x[3] else '')+x[1]+' '+x[2] for x in rows))
with tempfile.TemporaryDirectory() as td:
    td=Path(td);a,b=td/'a.sqlite3',td/'b.sqlite3'
    init=common+'''from app.recipe_extraction import _ingredient
ra,pa,sta,sha,ga=services(Path(sys.argv[1]));rb,pb,stb,shb,gb=services(Path(sys.argv[2]));la=RecipeLibraryService(ra)
for n,rows in [('Ternera A',[IngredientDraft('Ternera','2','filete'),_ingredient('2 filetes de pollo (300 g en total)')]),('Ternera B',[IngredientDraft('Ternera','300','g'),IngredientDraft('Harina','0,5','kg')])]:la.create(RecipeDraft('manual',n,'',MealType.SHARED,rows,preparation='<p><b>Texto</b></p>',preparation_format='html'))
p=ga.generate_and_persist(START,12,period_type='monthly');ga.set_locked(p.slots[0].slot_date,p.slots[0].meal_type,True)
_,reqs,_=sha.load_active_context();q=next(r for r in reqs if r.display_name=='Ternera');sha.save_pantry([PantryEntry(q.key,q.kind,D(100),unit='g')])
sa,sb=SyncStore(ra.path),SyncStore(rb.path);pair=Pairing.generate();set_pairing(sa,pair,creator=True);set_pairing(sb,pair);ea=PeerEndpoint(sa,pair,LOG,host='127.0.0.1',port=0,discovery=False);eb=PeerEndpoint(sb,pair,LOG,host='127.0.0.1',port=0,discovery=False)
try:
    ea.start();eb.start()
    for _ in range(3):sb.reconcile(eb.pull('127.0.0.1',ea.port));sa.reconcile(ea.pull('127.0.0.1',eb.port))
    assert sa.capture()==sb.capture()
finally:ea.close();eb.close()
print('OK')'''
    assert run(BASE,init,a,b)=='OK'
    print('Dos bases con recetas compartidas, pesos explícitos, HTML, plan mensual y existencias creadas/vinculadas por FIX01 exacto.')
    def dump(db):
        with closing(sqlite3.connect(db)) as c:return tuple(c.iterdump())
    before=dump(b)
    inspect=common+'''r,p,st,sh,g=services(Path(sys.argv[1]));s=SyncStore(r.path);plan,buy=sh.build_active_shopping_list();data=export_list(plan,buy,recipe_keys=s.export_recipe_ids(),created_at=datetime(2027,1,1,tzinfo=timezone.utc));print(json.dumps(data,ensure_ascii=False,sort_keys=True))'''
    baseline=run(BASE,inspect,b); assert run(NEW,inspect,b)==baseline;assert dump(b)==before
    print('Abrir la base B con FIX02 no altera el volcado SQLite; exportación mensual exacta idéntica FIX01/FIX02.')
    # Separate interpreters: old transport and code remain running on A.
    server=common+'''r,p,st,sh,g=services(Path(sys.argv[1]));s=SyncStore(r.path);e=PeerEndpoint(s,load_pairing(s),LOG,host='127.0.0.1',port=0,discovery=False);e.start();print(e.port,flush=True)
try:
    for line in sys.stdin:
        command=line.strip()
        if command=='exit':break
        if command.startswith('pull '):s.reconcile(e.pull('127.0.0.1',int(command.split()[1])));print('OK',flush=True)
        elif command=='edit':
            lib=RecipeLibraryService(r);rid=r.list_recipes(MealType.SHARED)[0]['id'];d=lib.draft_for(rid);d.preparation='<p><b>Edición desde FIX01</b></p>';lib.edit(rid,reviewed_recipe(d));print('OK',flush=True)
        elif command=='capture':print(s.capture(),flush=True)
finally:e.close()'''
    x=proc(BASE,server,a);y=proc(NEW,server,b)
    try:
        px=int(x.stdout.readline());py=int(y.stdout.readline())
        def cmd(p,s):p.stdin.write(s+'\n');p.stdin.flush();return p.stdout.readline().strip()
        # Offline independent change on FIX02 through its exact library service.
        assert cmd(x,'edit')=='OK'
        changed=common+'''r,p,st,sh,g=services(Path(sys.argv[1]));lib=RecipeLibraryService(r);lib.create(RecipeDraft('manual','🧂 Receta FIX02','',MealType.SHARED,[IngredientDraft('Arroz','0,5','kg'),IngredientDraft('XYZ','2','montoncitos')],preparation='<p><b>Original</b></p>',preparation_format='html'));print('OK')'''
        assert run(NEW,changed,b)=='OK'
        for _ in range(3):assert cmd(y,f'pull {px}')=='OK';assert cmd(x,f'pull {py}')=='OK'
        assert cmd(x,'capture')==cmd(y,'capture')
        print('TCP real entre intérpretes FIX01 y FIX02: autenticación, cambios independientes, convergencia y credenciales conservadas.')
    finally:
        for p in (x,y):
            try:p.stdin.write('exit\n');p.stdin.flush();p.wait(timeout=5)
            except Exception:p.kill();p.wait()
        for p in (x,y):
            if p.returncode:raise RuntimeError(p.stderr.read())
    verify=common+'''r,p,st,sh,g=services(Path(sys.argv[1]));s=SyncStore(r.path);rid=r.find_recipe_id(MealType.SHARED,'🧂 receta fix02');assert rid is not None;rows=r.get_recipe(rid)[1];assert (rows[0]['quantity_value'],rows[0]['unit_raw'],rows[1]['unit_raw'])==('0.5','kg','montoncitos');assert '<b>Original</b>' in r.note_for(rid).content
with closing(sqlite3.connect(r.path)) as c:assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok';assert c.execute('PRAGMA foreign_key_check').fetchall()==[];assert c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]==7
plan,buy=sh.build_active_shopping_list();payload=export_list(plan,buy,recipe_keys=s.export_recipe_ids(),created_at=datetime(2027,1,1,tzinfo=timezone.utc));code=encode_single(payload,[i.key for i in buy.items]);from test_shopping_qr import SingleQRTests;assert SingleQRTests().decode(code)==payload;assert qr_matrix(code);print(json.dumps(payload,ensure_ascii=False,sort_keys=True))'''
    assert run(BASE,verify,a)==run(NEW,verify,b)
    print('Ambas bases SQLite v7 íntegras; unidad kg y montoncitos preservadas; compra idéntica; HCQ2 codificado/decodificado y matriz generada. No se ha usado iPhone físico.')
