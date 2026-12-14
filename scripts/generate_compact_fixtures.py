"""Synthetic SQLite fixtures for FIX02 capacity. Never reads a user's database."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
import argparse, csv, gzip, json, random, sys, tempfile
import qrcode
from app.mobile_snapshot import capture,parse_snapshot
from app.mobile_compact import project,expand,pack,frame_for,encode,decode,MAX_SINGLE_CHARS,MODES
from app.shopping_export import _json
from app.models import MealType
from app.recipe_extraction import RecipeDraft, IngredientDraft
from app.recipe_library_service import RecipeLibraryService
from app.planning_models import WeeklyPlan,PlanSlot,PERIOD_DAYS
from app.shopping_models import PantryEntry,RequirementKind
from scripts.generate_mobile_transport_fixtures import realistic
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from test_block07_sync import services
from test_mobile_snapshot import make_synthetic,STAMP,ORIGIN

# Ordinary groceries, not private recipes. Stable shuffled subsets by period.
GROCERIES='Pechuga de pollo|Ternera|Salmón|Merluza|Pavo|Tofu|Bacalao|Costillas de cerdo|Garbanzos secos|Lentejas secas|Arroz|Patata|Calabacín|Pasta|Quinoa|Zanahoria|Espinacas|Brócoli|Tomate|Cebolla|Champiñón|Aguacate|Maíz|Guisantes|Judías verdes|Berenjena|Pimiento rojo|Puerro|Apio|Coliflor|Batata|Acelga|Lechuga|Pepino|Rúcula|Repollo|Remolacha|Espárragos|Alcachofa|Calabaza|Jamón cocido|Bacon|Chorizo|Atún|Sardinas|Gambas|Pulpo|Mejillones|Lenguado|Dorada|Lubina|Bonito|Cordero|Lomo de cerdo|Huevos|Clara de huevo|Queso crema|Mozzarella|Queso emmental|Queso feta|Queso de cabra|Yogur|Leche|Nata|Mantequilla|Pan|Harina|Harina integral|Cuscús|Avena|Fideos|Pasta de lentejas|Tortillas de trigo|Pipas de girasol|Semillas de chía|Limón|Naranja|Manzana|Plátano|Pera|Kiwi|Mango|Uvas|Piña|Fresas|Frambuesas|Arándanos|Aceitunas|Alcaparras|Salsa de soja|Salsa de tomate|Mostaza|Miel|Vinagre|Aceite de oliva|Aceite de girasol|Cacao|Chocolate|Leche de coco|Alubias secas|Edamame|Setas|Pistacho|Almendra|Nueces|Avellanas|Pasas|Dátiles|Pan rallado|Sémola|Tapioca|Curry|Pimentón|Comino|Orégano|Jengibre|Cilantro|Perejil|Albahaca|Ajo'.split('|')

def stress(path,mode,count):
    rng=random.Random(347+count);repo,plans,_,shop,_=services(path);lib=RecipeLibraryService(repo);names=GROCERIES.copy();rng.shuffle(names)
    names=(names+[f'Producto ficticio {i:03d} de variedad especial' for i in range(1,151)])[:count]
    start=date(2026,12,28);slots=[];mains=['pollo al horno','guiso casero','pescado a la plancha','ensalada templada','arroz con verduras','cazuela de invierno','tortilla con guarnición'];extras=['con verduras asadas y salsa suave','con guarnición de patatas y hierbas','al limón con arroz y pimiento','con tomate, cebolla y salsa casera','con especias y verduras de temporada'];k=0
    for n in range(PERIOD_DAYS[mode]*2):
        meal=(MealType.COMIDA,MealType.CENA)[n%2];title=f'{["🍲","🥘","🍽","🥗","🐟","🍚"][n%6]} {mains[n%len(mains)].capitalize()} {extras[(n//len(mains))%len(extras)]} · {n+1}'
        rows=[]
        for j in range(6):
            name=names[k%len(names)];k+=1;amount=str(D(rng.randint(10,250000))/D(1000));unit='g' if j%4 else 'ml';rows.append(IngredientDraft(name,amount,unit))
        rows.extend([IngredientDraft('Sal','','al gusto'),IngredientDraft('Pimienta negra','','al gusto'),IngredientDraft('Pechuga de pollo','2','filetes'),IngredientDraft('Salsa de soja','1','cucharada'),IngredientDraft('Decoración ficticia','','al gusto')])
        rid=lib.create(RecipeDraft('manual',title,'',meal,rows,preparation='Preparación ficticia que no debe salir del PC. '+('Cortar, mezclar y cocinar. '*40)))
        slots.append(PlanSlot(n//2,start+timedelta(days=n//2),meal,rid,title,False))
    plans.replace_active(WeeklyPlan(start,456,tuple(slots),period_type=mode));_,req,_=shop.load_active_context();entries=[]
    for i,r in enumerate(req):
        if r.kind==RequirementKind.QUANTIFIED and i%3==0:entries.append(PantryEntry(r.key,r.kind,D(rng.randint(0,123456))/D(1000),unit=r.unit))
        elif r.kind==RequirementKind.PANTRY and i%2:entries.append(PantryEntry(r.key,r.kind,have=True))
    shop.save_pantry(tuple(entries));keys={};p=capture(path,source_label='Ensayo sintético',source_id=ORIGIN,captured_at=STAMP,item_preimages=keys);return p,keys

def make(out,metrics):
    out.mkdir(parents=True,exist_ok=True);data=[];rows=[]
    def add(label,p,keys,demo=False):
        w=project(p,keys,demo);expected=expand(w);packed=pack(w);f=frame_for(packed);fits=len(f)<=MAX_SINGLE_CHARS
        qrver=None;size=None
        if fits:
            assert encode(w)==f and decode(f)==expected
            q=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=6,border=4);q.add_data(f,optimize=0);q.make(fit=True);qrver=q.version;size=len(q.get_matrix());q.make_image().save(out/(label+'.png'))
        else:
            from app.shopping_qr import SingleQRCapacityError
            try:encode(w);raise AssertionError('overflow emitted')
            except SingleQRCapacityError:pass
        assert expected['shopping']==p['shopping'] and expected['pantry']==p['pantry'] and expected['shopping_presentation']==p['shopping_presentation']
        data.append(dict(label=label,wire=w,expected=expected,frame=f if fits else None))
        rows.append([label,len(p['recipes']),len(p['pantry']),len(p['shopping']['items']),len(_json(p)),len(gzip.compress(_json(p),mtime=0,compresslevel=9)),len(_json(w)),len(packed),len(f),qrver or '',size or '',(size*6) if size else '',MAX_SINGLE_CHARS-len(f),fits])
        print(*rows[-1],sep='\t',flush=True)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d)
        for mode in MODES:
            path=d/(mode+'-small.db');make_synthetic(path,mode);keys={};capture(path,source_id=ORIGIN,captured_at=STAMP,item_preimages=keys)
            original=parse_snapshot((ROOT/'TEST_DATA'/'block11'/f'{mode}.hcdata.json').read_bytes());add(mode+'-demo',original,keys)
            keys={};p=realistic(d/(mode+'-large.db'),mode,item_preimages=keys);add(mode+'-distinct',p,keys)
        for mode,count in [('weekly',30),('weekly',60),('biweekly',45),('monthly',45),('monthly',80),('monthly',120)]:
            p,keys=stress(d/(mode+str(count)+'.db'),mode,count);add(mode+'-products-'+str(count),p,keys)
            if (mode,count) in (('weekly',60),('monthly',45)):add(mode+'-probe-'+str(count),p,keys,True)
        original=parse_snapshot((ROOT/'TEST_DATA'/'block11'/'weekly.hcdata.json').read_bytes());add('isolated-probe',original,{},True)
    (out/'cases.json').write_bytes(_json(data));
    with metrics.open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f,delimiter='\t');writer.writerow(['case','recipes','pantry_rows','purchase_rows','full_bytes','full_gzip','compact_bytes','compact_gzip','base45_chars_including_prefix','qr_version_M','modules_with_border','pixels_6_per_module','margin_chars','fits']);writer.writerows(rows)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);p.add_argument('metrics',type=Path);a=p.parse_args();make(a.out,a.metrics)
