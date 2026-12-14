"""Deterministic synthetic fixture generator (not a production export tool)."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import argparse, gzip, hashlib, json, tempfile, time, sys
import qrcode
from app.mobile_snapshot import capture, parse_snapshot
from app.mobile_snapshot_qr import encode_frames, session_code
from app.shopping_export import _json
from app.models import MealType
from app.recipe_extraction import RecipeDraft, IngredientDraft
from app.recipe_library_service import RecipeLibraryService
from app.planning_models import WeeklyPlan, PlanSlot, PERIOD_DAYS


def realistic(path, mode, *, item_preimages=None):
    # Use the same SQLite services as BUILD01 tests, not hand-crafted packets.
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
    from test_block07_sync import services
    repo,plans,_,_,_=services(path);lib=RecipeLibraryService(repo)
    mains=['Pollo','Ternera','Salmón','Merluza','Pavo','Tofu','Bacalao','Cerdo','Garbanzos','Lentejas']
    sides=['Arroz','Patata','Calabacín','Pasta','Quinoa','Zanahoria','Espinacas','Brócoli','Tomate','Cebolla']
    techniques=['horno','plancha','guiso','vapor','salteado','cazuela']
    steps=['Lavar las verduras y cortar en piezas del mismo tamaño.','Secar el ingrediente principal antes de cocinarlo.','Comprobar el punto de cocción y ajustar el fuego.','Reservar un poco de líquido antes de servir.','Mezclar la guarnición con el aliño y servir caliente.','Dejar reposar unos minutos y rectificar la sal.','Conservar las sobras en un recipiente cerrado una vez frías.']
    start=date(2027,1,6);slots=[]
    for i in range(PERIOD_DAYS[mode]):
        for j,meal in enumerate((MealType.COMIDA,MealType.CENA)):
            n=2*i+j;main=mains[n%len(mains)];side=sides[(n*3+i)%len(sides)];tech=techniques[(n+i)%len(techniques)]
            name=f'🍽 {main} con {side} · {tech} {n+1}'
            paragraphs=[f'<p><b>Paso {k+1}.</b> {steps[(n+k*3)%len(steps)]} Preparar {main.lower()} con {side.lower()}, en la variante {tech}; usar {120+n+k} g para esta ración. Nota {n+1}-{k+1}: revisar textura y temperatura.</p>' for k in range(10+(n%5))]
            note=''.join(paragraphs)
            rid=lib.create(RecipeDraft('manual',name,'',meal,[IngredientDraft(main,str(100+n*3),'g'),IngredientDraft(side,str(70+n),'g'),IngredientDraft('Aceite de oliva','1','cucharada'),IngredientDraft('Sal','','al gusto')],preparation=note,preparation_format='html'))
            slots.append(PlanSlot(i,start+timedelta(days=i),meal,rid,name,i==0))
    plans.replace_active(WeeklyPlan(start,456,tuple(slots),period_type=mode))
    return capture(path,source_label='Ensayo sintético',source_id='b'*64,captured_at=datetime(2027,1,5,12,tzinfo=timezone.utc),item_preimages=item_preimages)


def make(out):
    out.mkdir(parents=True,exist_ok=True);data=[];metrics=[]
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as d:
        for mode in ('weekly','biweekly','monthly'):
            for large in (False,True):
                p=realistic(Path(d)/(mode+'.sqlite3'),mode) if large else parse_snapshot((root/'TEST_DATA'/'block11'/f'{mode}.hcdata.json').read_bytes())
                raw=_json(p);t=time.perf_counter();frames=encode_frames(p);elapsed=(time.perf_counter()-t)*1000
                label=mode+('-distinct' if large else '-demo')
                data.append({'label':label,'packet':p,'frames':frames});metrics.append((label,len(p['recipes']),len(raw),len(gzip.compress(raw,compresslevel=9,mtime=0)),len(frames),round(elapsed,2)))
                if mode=='weekly' and large:
                    code=session_code('192.168.10.21',23456,'A'*43,raw);qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=8,border=4);qr.add_data(code);qr.make(fit=True);qr.make_image().save(out/'session-new.png')
                if mode=='weekly' and not large:
                    for i,f in enumerate(frames):
                        qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=6,border=4);qr.add_data(f);qr.make(fit=True);qr.make_image().save(out/f'frame-{i+1}.png')
                    for demo in (False,True):
                        code=session_code('192.168.10.21',23456,'A'*43,raw,demo);qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=8,border=4);qr.add_data(code);qr.make(fit=True);qr.make_image().save(out/('session-demo.png' if demo else 'session.png'))
    (out/'cases.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    for row in metrics:print(*row,sep='\t')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);make(p.parse_args().out)
