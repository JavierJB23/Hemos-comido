"""Shared recipe identity, Unicode, real v6 migration and encrypted TCP."""
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from copy import deepcopy
import logging, sqlite3, tempfile, time, unittest, json, socket, threading
from app.models import MealType, eligible
from app.recipe_library_service import RecipeLibraryService
from app.recipe_extraction import RecipeDraft, IngredientDraft, reviewed_recipe, analyze_recipes, extract_batch
from app.recipe_notes import RecipeNote
from app.import_service import ImportService
from app.repository import RecipeRepository
from app.planning_repository import SQLiteRecipeCatalogRepository
from app.weekly_generator import GenerationError
from app.peer_sync import SyncStore, SyncConflict, canonical, validate_state, merge_states
from app.peer_transport import Pairing, PeerEndpoint, set_pairing, load_pairing, clean_name, IncompatiblePeer, read_names
from app.shopping_export import export_list
from app.shopping_qr import encode_single, qr_matrix
from app.shopping_models import PantryEntry, RequirementKind
from app.unicode_names import decorative_key, valid_name
from test_block07_sync import services, LOG
from test_block05 import C,D,S,START
import test_shopping_qr

B=MealType.SHARED
DATA=Path(__file__).resolve().parents[1]/'TEST_DATA'
EMOJI='🍕 Pizza 👩🏽\u200d🍳 ❤️ 🇪🇸 1️⃣'

def draft(kind=B,name=EMOJI,amount='100'):
    return RecipeDraft('prueba',name,'',kind,[IngredientDraft('Harina',amount,'g'),IngredientDraft('Orégano','','al gusto')],preparation='<p><b>Preparación 🍕</b></p>',preparation_format='html',allow_unitless=True,allow_unquantified=True)

class SharedRecipesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'a.sqlite3'
        self.repo,self.plans,self.pantry,self.shop,self.planner=services(self.db);self.lib=RecipeLibraryService(self.repo);self.imp=ImportService(self.repo,LOG)
    def create(self,kind=B,name=EMOJI):return self.lib.create(draft(kind,name))
    def edit(self,rid,**changes):
        d=replace(self.lib.draft_for(rid),**changes);self.lib.edit(rid,reviewed_recipe(d))
    def ids(self,kind):return {r['id'] for r in self.repo.list_recipes(kind)}
    def assert_valid(self,plan):
        self.assertEqual(len(plan.slots),plan.days*2)
        for day in plan.by_day().values():
            self.assertEqual(set(day),{C,D});self.assertNotEqual(day[C].recipe_id,day[D].recipe_id)
            for k,s in day.items():self.assertTrue(eligible(self.repo.get_recipe(s.recipe_id)[0]['meal_type'],k))
    def test_one_identity_both_tabs_edit_and_delete(self):
        c=self.create(C,'Solo comida');d=self.create(D,'Solo cena');sweet=self.create(S,'Dulce');b=self.create()
        self.assertEqual(self.ids(C),{c,b});self.assertEqual(self.ids(D),{d,b});self.assertEqual(self.ids(S),{sweet})
        self.edit(b,name='👨🏽\u200d🍳 Pizza compartida ❤️',kcal='453');self.assertEqual(self.repo.get_recipe(b)[0]['kcal'],453)
        self.assertIn(b,self.ids(C)&self.ids(D));self.assertEqual(len(self.repo.get_recipe(b)[1]),2)
        self.edit(c,meal_type=B);self.assertIn(c,self.ids(D));self.edit(c,meal_type=C);self.assertNotIn(c,self.ids(D))
        self.edit(d,meal_type=B);self.assertIn(d,self.ids(C));self.edit(d,meal_type=D);self.assertNotIn(d,self.ids(C))
        self.lib.delete(b);self.assertNotIn(b,self.ids(C)|self.ids(D));self.assertIsNone(self.repo.get_recipe(b))
        with closing(sqlite3.connect(self.db)) as con:self.assertEqual(con.execute('SELECT count(*) FROM recipes').fetchone()[0],3)
    def test_unicode_roundtrip_and_validation(self):
        r=self.create();self.assertEqual(self.repo.get_recipe(r)[0]['name'],EMOJI);self.assertEqual(self.lib.draft_for(r).name,EMOJI)
        reopened=RecipeRepository(self.db,LOG);self.assertEqual(reopened.get_recipe(r)[0]['name'],EMOJI)
        for value in ('Javi 👨‍🍳','Alba ❤️','Javier 😊','👩🏽‍🍳🇪🇸'):
            self.assertEqual(clean_name(value),value);self.assertEqual(json.loads(canonical(value)),value)
        for value in ('bad\x00','bad\n','bad\u202e','a'*33):
            with self.assertRaises(ValueError):clean_name(value)
        with self.assertRaises(ValueError):self.lib.create(draft(B,'bad\x00'))
    def test_decorative_duplicate_and_reimport_preserve(self):
        r=self.create(C,'Pizza casera');self.edit(r,meal_type=B,name='🍕 Pizza casera ❤️')
        for name in ('Pizza casera','Pizza casera 🍕','🍕 Pizza casera'):
            self.assertEqual(decorative_key(name),'pizza casera')
            with self.assertRaises(ValueError):self.lib.create(draft(D,name))
        a=analyze_recipes(self.imp,[reviewed_recipe(draft(C,'Pizza casera','110'))]);self.assertFalse(a.has_errors);self.assertTrue(any(x.level=='WARNING' for x in a.issues));self.imp.apply(a)
        core,ingredients=self.repo.get_recipe(r);self.assertEqual(core['name'],'🍕 Pizza casera ❤️');self.assertEqual(core['meal_type'],B.value);self.assertEqual(ingredients[0]['quantity_value'],'110');self.assertEqual(self.ids(D),{r})
    def test_import_selection_no_silent_fusion(self):
        a=analyze_recipes(self.imp,[reviewed_recipe(draft(B,'Pizza')),reviewed_recipe(draft(C,'🍕 Pizza','200'))]);self.assertTrue(a.has_errors)
        with self.assertRaises(ValueError):self.imp.apply(a)
        a=analyze_recipes(self.imp,[reviewed_recipe(draft(C,'Pizza')),reviewed_recipe(draft(D,'Pizza','200'))]);self.assertFalse(a.has_errors);self.assertTrue(a.issues);self.imp.apply(a)
        self.assertEqual(len(self.ids(C)|self.ids(D)),2)
    def test_import_txt_and_old_excel_reimport(self):
        path=Path(self.tmp.name)/'receta.txt';path.write_text('🍕 Pizza nueva\nIngredientes\nHarina: 100 g\nPreparación\nMezclar.',encoding='utf-8')
        drafts,excel,errors=extract_batch([path],self.imp,B);self.assertFalse(errors);self.assertFalse(excel);self.assertEqual(drafts[0].meal_type,B)
        a=analyze_recipes(self.imp,[reviewed_recipe(drafts[0])]);self.imp.apply(a);self.assertEqual(self.ids(C),self.ids(D))
        path=DATA/'recetas_aprobadas.xlsx';a=self.imp.analyze(str(path));self.assertFalse(a.has_errors);self.imp.apply(a)
        row=next(x for x in self.repo.list_recipes(C) if x['name']!='🍕 Pizza nueva');rid=row['id'];self.edit(rid,meal_type=B,name='🍗 '+row['name']);a=self.imp.analyze(str(path));self.assertFalse(a.has_errors);self.imp.apply(a)
        self.assertEqual(self.repo.get_recipe(rid)[0]['meal_type'],B.value);self.assertEqual(self.repo.get_recipe(rid)[0]['name'],'🍗 '+row['name']);self.assertIn(rid,self.ids(D))
    def test_excel_additional_shared_section(self):
        from zipfile import ZipFile, ZIP_DEFLATED
        from xml.etree import ElementTree as ET
        ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}';dest=Path(self.tmp.name)/'compartidas.xlsx'
        with ZipFile(DATA/'recetas_aprobadas.xlsx') as old, ZipFile(dest,'w',ZIP_DEFLATED) as out:
            for f in old.namelist():
                content=old.read(f)
                if f=='xl/worksheets/sheet1.xml':
                    root=ET.fromstring(content);data=root.find(ns+'sheetData')
                    for rownum,values in ((3,{'L3':'COMIDA Y CENA'}),(4,{'L4':'Receta','M4':'Ingredientes','N4':'Kcal'}),(5,{'L5':EMOJI,'M5':'Harina: 100 g','N5':'-'})):
                        row=next(r for r in data if r.get('r')==str(rownum))
                        for ref,text in values.items():
                            c=ET.SubElement(row,ns+'c',{'r':ref,'t':'inlineStr'});ET.SubElement(ET.SubElement(c,ns+'is'),ns+'t').text=text
                    content=ET.tostring(root,encoding='utf-8')
                out.writestr(f,content)
        a=self.imp.analyze(str(dest));self.assertFalse(a.has_errors,a.issues);self.assertEqual(a.detected_counts[B],1);self.imp.apply(a)
        rid=self.repo.find_recipe_id(B,reviewed_recipe(draft()).name_key);self.assertIn(rid,self.ids(C)&self.ids(D));self.assertEqual(self.repo.get_recipe(rid)[0]['name'],EMOJI)

    def test_periods_seeds_and_variety(self):
        for i in range(5):self.create(B,f'Compartida {i}')
        self.create(C,'Solo comida');self.create(D,'Solo cena');sweet=self.create(S,'Dulce')
        pools=self.planner._profiles();g=self.planner.generator
        for mode,days in (('weekly',7),('biweekly',14),('monthly',30)):
            for seed in range(4):
                p=g.generate(date(2026,12,30),*pools,seed,period_type=mode);self.assert_valid(p);self.assertEqual(p,g.generate(date(2026,12,30),*pools,seed,period_type=mode));self.assertNotIn(sweet,p.recipe_counts());self.assertEqual(len(p.recipe_counts()),7)
    def test_seven_shared_distinct_with_seeds(self):
        for i in range(7):self.create(B,f'Compartida {i}')
        pools=self.planner._profiles();g=self.planner.generator
        for seed in range(12):
            plan=g.generate(START,*pools,seed);self.assert_valid(plan)
            for k in (C,D):self.assertEqual(len({s.recipe_id for s in plan.slots_for(k)}),7)

    def test_single_shared_impossible_then_forced_pair(self):
        b=self.create();pools=self.planner._profiles()
        with self.assertRaises(GenerationError):self.planner.generate_and_persist(START,11)
        self.assertIsNone(self.plans.load_active());c=self.create(C,'Solo comida');p=self.planner.generate_and_persist(START,11);self.assert_valid(p);self.assertEqual({s.recipe_id for s in p.slots_for(C)},{c});self.assertEqual({s.recipe_id for s in p.slots_for(D)},{b})
        before=self.plans.load_active();target=before.slots[0]
        with self.assertRaises(GenerationError):self.planner.substitute(target.slot_date,C,8)
        self.assertEqual(self.plans.load_active(),before)
    def test_two_shared_always_possible_and_shopping_qr(self):
        a=self.create();b=self.create(B,'Segunda');p=self.planner.generate_and_persist(START,12,period_type='monthly');self.assert_valid(p);self.assertEqual(p.recipe_counts(),{a:30,b:30})
        self.assertEqual({s.recipe_id for s in p.slots_for(C)},{a,b});self.assertEqual({s.recipe_id for s in p.slots_for(D)},{a,b})
        _,req,_=self.shop.load_active_context();harina=next(x for x in req if x.display_name.casefold()=='harina');self.assertEqual(harina.required_quantity,Decimal(6000));self.shop.save_pantry([PantryEntry(harina.key,RequirementKind.QUANTIFIED,Decimal(250),unit=harina.unit)])
        active,shopping=self.shop.build_active_shopping_list();self.assertEqual(next(x for x in shopping.items if x.key==harina.key).quantity,Decimal(5750));payload=export_list(active,shopping);code=encode_single(payload,[x.key for x in shopping.items]);self.assertEqual(test_shopping_qr.SingleQRTests().decode(code),payload);self.assertTrue(qr_matrix(code))
    def test_active_category_protection_all_60_slots(self):
        a=self.create(C,'Solo comida');b=self.create(D,'Solo cena');p=self.planner.generate_and_persist(START,1,period_type='monthly');self.edit(a,meal_type=B);self.edit(b,meal_type=B)
        self.assertEqual(self.plans.load_active(),p.__class__(p.start_date,p.generation_seed,p.slots,period_type=p.period_type))
        with self.assertRaises(ValueError):self.edit(a,meal_type=D)
        with self.assertRaises(ValueError):self.edit(b,meal_type=C)
        with self.assertRaises(ValueError):self.lib.delete(b)
        self.assertEqual(len(self.plans.load_active().slots),60)
    def test_refresh_and_regenerate_locks_and_final_validation(self):
        for i in range(4):self.create(B,f'Compartida {i}')
        p=self.planner.generate_and_persist(START,16,period_type='monthly');self.assert_valid(p)
        for i in (0,59):
            s=self.plans.load_active().slots[i];self.planner.set_locked(s.slot_date,s.meal_type,True)
        old=self.plans.load_active();p=self.planner.generate_and_persist(START,21,period_type='monthly');self.assert_valid(p);self.assertEqual(p.slots[0],old.slots[0]);self.assertEqual(p.slots[59],old.slots[59])
        for i in (1,58):
            old=self.plans.load_active();target=old.slots[i];p=self.planner.substitute(target.slot_date,target.meal_type,42);self.assert_valid(p);self.assertNotEqual(p.slots[i].recipe_id,target.recipe_id);self.assertEqual(p.slots[:i]+p.slots[i+1:],old.slots[:i]+old.slots[i+1:])
        old=self.plans.load_active();bad=replace(old,slots=(old.slots[0],replace(old.slots[1],recipe_id=old.slots[0].recipe_id))+old.slots[2:])
        with self.assertRaises(ValueError):self.plans.replace_active(bad)
        self.assertEqual(self.plans.load_active(),old)

class MigrationAndSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=Path(self.tmp.name);self.a=p/'a.sqlite3';self.b=p/'b.sqlite3'
        self.paths=(self.a,self.b)
    def snapshot(self,path):
        with closing(sqlite3.connect(path)) as c:
            names=[x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('schema_migrations','sqlite_sequence','freezer_inventory') ORDER BY name")]
            return {n:c.execute('SELECT '+('id,plan_id,day_index,slot_date,meal_type,recipe_id,is_locked' if n=='active_weekly_plan_slots' else '*')+' FROM '+n+' ORDER BY 1').fetchall() for n in names}
    def load_old(self):
        for path in self.paths:
            with closing(sqlite3.connect(path)) as c:c.executescript((DATA/'block09'/(path.stem+'.sql')).read_text(encoding='utf-8'))
        return [self.snapshot(p) for p in self.paths]
    def connect(self):
        self.sa,self.sb=(SyncStore(p) for p in self.paths);pair=load_pairing(self.sa)
        if pair is None:
            pair=Pairing.generate();set_pairing(self.sa,pair,creator=True);set_pairing(self.sb,pair)
        self.ea=PeerEndpoint(self.sa,pair,LOG,host='127.0.0.1',port=0,discovery=False);self.eb=PeerEndpoint(self.sb,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        for e in (self.ea,self.eb):self.addCleanup(e.close);e.start()
    def sync(self):
        for _ in range(3):self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port));self.sa.reconcile(self.ea.pull('127.0.0.1',self.eb.port))
        self.assertEqual(self.sa.capture(),self.sb.capture());self.assertEqual(self.sa.state(),self.sb.state())
    def test_two_real_v6_linked_databases_and_unicode_tcp(self):
        before=self.load_old();ra,pa,_,sha,ga=services(self.a);rb,pb,_,shb,gb=services(self.b)
        for p,old in zip(self.paths,before):
            self.assertEqual(self.snapshot(p),old)
            backups=list(p.parent.glob(p.name+'.pre-v7-*.bak'));self.assertEqual(len(backups),1);self.assertEqual(self.snapshot(backups[0]),old)
            with closing(sqlite3.connect(p)) as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM freezer_inventory').fetchone()[0],0);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11);self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        self.connect();oldhead=dict(before[0]['hc_sync_meta'])['head'];self.assertEqual(self.sa.capture(),oldhead);self.sync();self.assertEqual(self.sa.capture(),oldhead);self.assertEqual(len(pa.load_active().slots),60);self.assertTrue(pa.load_active().slots[-1].is_locked)
        self.assertEqual(self.sa.peer(),self.sb.device());self.assertEqual(self.sb.peer(),self.sa.device());oldids=self.sa.export_recipe_ids()
        a=RecipeLibraryService(ra);b=RecipeLibraryService(rb);rid=ra.list_recipes(C)[0]['id'];br=rb.find_recipe_id(C,ra.get_recipe(rid)[0]['name_key']);self.assertIsNotNone(br)
        d=a.draft_for(rid);d.meal_type=B;d.name=EMOJI;a.edit(rid,reviewed_recipe(d));rb.save_note(br,RecipeNote('<p><b>Alba ❤️</b></p>','html'));self.ea.set_name('Javi 👨‍🍳');self.eb.set_name('Alba 👩🏽‍🍳 ❤️');self.sync()
        self.assertEqual(self.sa.export_recipe_ids(),oldids);self.assertEqual(ra.get_recipe(rid)[0]['name'],EMOJI);self.assertEqual(rb.get_recipe(br)[0]['meal_type'],B.value);self.assertEqual(ra.note_for(rid),rb.note_for(br));self.assertIn('Alba ❤️',ra.note_for(rid).content)
        self.assertEqual(read_names(self.sa),('Javi 👨‍🍳','Alba 👩🏽‍🍳 ❤️'));self.assertEqual(read_names(self.sb),('Alba 👩🏽‍🍳 ❤️','Javi 👨‍🍳'))
        ga.generate_and_persist(date(2027,1,1),12,period_type='monthly');self.sync();self.assertEqual(len(pb.load_active().slots),60)
        stamp=datetime(2027,1,1,tzinfo=timezone.utc)
        self.assertEqual(export_list(*sha.build_active_shopping_list(),recipe_keys=self.sa.export_recipe_ids(),created_at=stamp),export_list(*shb.build_active_shopping_list(),recipe_keys=self.sb.export_recipe_ids(),created_at=stamp))
    def test_wire_rejects_v1_without_transmitting(self):
        services(self.a);services(self.b);self.connect();received=[]
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(3)
            def serve():
                with listener.accept()[0] as s:
                    s.settimeout(3);s.sendall(b'HC7SYNC1'+bytes(32));received.append(s.recv(1))
            t=threading.Thread(target=serve);t.start()
            try:
                with self.assertRaises(IncompatiblePeer):self.ea.pull('127.0.0.1',listener.getsockname()[1])
            finally:t.join(4)
        self.assertFalse(t.is_alive());self.assertEqual(received,[b''])
    def test_conflicting_category_edits_and_remote_plan_rejected(self):
        ra,*_=services(self.a);rb,*_=services(self.b);la=RecipeLibraryService(ra);lb=RecipeLibraryService(rb)
        rid=la.create(draft());self.connect();self.sync();br=rb.find_recipe_id(B,ra.get_recipe(rid)[0]['name_key']);base=self.sa.state()
        la.edit(rid,reviewed_recipe(replace(la.draft_for(rid),meal_type=C)));lb.edit(br,reviewed_recipe(replace(lb.draft_for(br),meal_type=D)))
        self.sa.capture();self.sb.capture();left=self.sa.state();right=self.sb.state()
        with self.assertRaises(SyncConflict):merge_states(base,left,right)
        self.assertEqual(merge_states(base,left,right,'local'),left);self.assertEqual(merge_states(base,left,right,'remote'),right)
        with self.assertRaises(SyncConflict):self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port))
        self.assertEqual(rb.get_recipe(br)[0]['meal_type'],D.value)
    def test_category_plan_conflict_real_tcp_and_offline(self):
        ra,*_=services(self.a);rb,pb,_,_,gb=services(self.b);la=RecipeLibraryService(ra)
        rid=la.create(draft(B,'Pizza'));la.create(draft(C,'Solo comida'));self.connect();self.sync()
        br=rb.find_recipe_id(B,'pizza');la.edit(rid,reviewed_recipe(replace(la.draft_for(rid),meal_type=C)))
        p=gb.generate_and_persist(START,91,period_type='monthly');self.assertEqual({s.recipe_id for s in p.slots_for(D)},{br})
        self.sa.capture();self.sb.capture();left=self.sa.state();right=self.sb.state()
        with self.assertRaises(SyncConflict):self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port))
        self.assertEqual(self.sb.state(),right);self.assertEqual(self.sa.state(),left);self.assertEqual(len(pb.load_active().slots),60)

    def test_invalid_remote_plan_and_duplicate_shared(self):
        self.load_old();ra,*_=services(self.a);services(self.b);self.connect();state=self.sa.state();bad=deepcopy(state);slot=bad['plan']['slots']['0:COMIDA'];gid=slot['recipe'];bad['recipes'][gid]['core']['meal_type']=B.value;bad['plan']['slots']['0:CENA']['recipe']=gid
        with self.assertRaisesRegex(ValueError,'mismo día'):validate_state(bad)
        bad=deepcopy(state);gid=next(iter(bad['recipes']));bad['recipes'][gid]['core']['meal_type']=B.value;clone=deepcopy(bad['recipes'][gid]);clone['export_id']='a'*32;bad['recipes']['a'*32]=clone;clone['core']['meal_type']=D.value if state['recipes'][gid]['core']['meal_type']==C.value else C.value
        with self.assertRaises(ValueError):validate_state(bad)
