"""BLOCK 13 production services, SQLite, protocol + real local TCP peers."""
import copy,sqlite3,tempfile,unittest
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch
from app import freezer
from app.mobile_snapshot import capture,seal
from app.mobile_compact import project,encode,decode,expand
from app.planning_models import PERIOD_DAYS
from app.shopping_models import PantryEntry,RequirementKind
from app.peer_sync import SyncStore,SyncConflict
from app.peer_transport import Pairing,PeerEndpoint,set_pairing
from test_block12 import setup,services,START,C,N,LOG,STAMP,ORIGIN

class Block13(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=Path(tmp.name)/'a.db'
        self.repo,self.plans,self.stock,self.shop,self.svc,self.ids=setup(self.path)
        self.f=self.shop.freezer()
    def available(self,rid=None):
        return self.f.balances().get(rid or self.ids[0],0)
    def draft(self,changes):
        p=self.plans.load_active()
        return p,replace(p,slots=tuple(replace(s,frozen_used=changes[i],ration_stored=False) if i in changes else s for i,s in enumerate(p.slots)))
    def save(self,changes,amounts=None):
        old,p=self.draft(changes);_,req,stored=self.shop.draft_context(p)
        entries=[PantryEntry(r.key,r.kind,D((amounts or {}).get(r.display_name.lower(),0)) if r.kind==RequirementKind.QUANTIFIED else None,unit=r.unit) for r in req if r.kind!=RequirementKind.UNQUANTIFIED]
        self.shop.save_draft(old,p,entries,(p.period_key,req,stored))
    def test_inventory_and_idempotence(self):
        self.assertEqual(len(self.f.inventory()),6);self.assertEqual(self.available(),0)
        self.f.set_balance(self.ids[0],8)
        for n,b in [(2,6),(2,6),(1,7),(0,8),(2,6)]:
            self.save({0:n});self.assertEqual(self.available(),b)
        again=services(self.path)[3];self.assertEqual(again.freezer().balances()[self.ids[0]],6)
        data=next(x[2] for x in self.f.inventory() if x[0]==self.ids[0])
        self.assertEqual(freezer.last_expense(data),(2,START.isoformat(),(START+timedelta(days=6)).isoformat()))
        self.assertEqual(len(data['moves']),5)  # manual initial + four actual changes
        for bad in (-1,1.5,True):
            with self.assertRaises(ValueError):self.f.set_balance(self.ids[0],bad)
    def test_proportional_shared_and_stock(self):
        # Original fixture repeats two dishes. Legacy covers other appearances,
        # leaving exact mandatory example for first two slots.
        for i in range(2,14):
            p=self.plans.load_active();s=p.slots[i];self.shop.set_ration(p,s.slot_date,s.meal_type,True)
        self.f.set_balance(self.ids[0],3);self.save({0:1},{'pollo':100,'pimiento rojo':1})
        _,req,_=self.shop.load_active_context()
        q={r.display_name.lower():r.required_quantity for r in req}
        self.assertEqual(q['pollo'],D(350));self.assertEqual(q['cebolla'],D('0.5'));self.assertEqual(q['pimiento rojo'],D('2.5'))
        buy={r.display_name.lower():r.quantity for r in self.shop.build_active_shopping_list()[1].items}
        self.assertEqual(buy['pollo'],D(250));self.assertEqual(buy['pimiento rojo'],D('1.5'))
        self.assertEqual(self.available(),2)
    def test_exact_curry_mandatory_example_and_rename(self):
        from app.recipe_library_service import RecipeLibraryService
        from app.recipe_extraction import RecipeDraft,IngredientDraft,reviewed_recipe
        lib=RecipeLibraryService(self.repo)
        rid=lib.create(RecipeDraft("manual","Pollo al curry","",C,[IngredientDraft("Pollo","300","g"),IngredientDraft("Arroz","200","g")]))
        self.svc.substitute_manual(START,C,rid)
        for i in range(2,14):
            p=self.plans.load_active();slot=p.slots[i];self.shop.set_ration(p,slot.slot_date,slot.meal_type,True)
        self.f.set_balance(rid,8);before=self.repo.get_recipe(rid)
        self.save({0:1},{"pollo":100,"pimiento rojo":1})
        q={r.display_name.lower():r.required_quantity for r in self.shop.load_active_context()[1]}
        self.assertEqual(q,{"pollo":D(350),"arroz":D(100),"pimiento rojo":D(2)})
        self.assertEqual({r.display_name.lower():r.quantity for r in self.shop.build_active_shopping_list()[1].items},{"pollo":D(250),"arroz":D(100),"pimiento rojo":D(1)})
        self.assertEqual(self.repo.get_recipe(rid),before)
        draft=lib.draft_for(rid);draft.name="Curry casero";lib.edit(rid,reviewed_recipe(draft))
        self.assertEqual(self.available(rid),7)
    def test_hidden_stock_and_complete_cover(self):
        from app.shopping_models import PantryEntry
        _,req,_=self.shop.load_active_context()
        self.shop.save_pantry([PantryEntry(r.key,r.kind,D(5),unit=r.unit) for r in req])
        original=self.stock.load_for_plan()
        self.f.set_balance(self.ids[0],14);self.f.set_balance(self.ids[1],14)
        self.save({i:2 for i in range(14)})
        self.assertEqual(self.shop.build_active_shopping_list()[1].items,())
        self.assertEqual(self.stock.load_for_plan(),original)
        self.assertEqual(self.available(),0)
        self.shop.reset_active_pantry()
        self.assertEqual(self.available(),14)
    def test_repeat_insufficient_and_atomic_failure(self):
        self.f.set_balance(self.ids[0],3)
        with self.assertRaises(ValueError):self.save({0:2,2:2})
        self.assertEqual(self.available(),3);self.assertEqual(self.plans.load_active().slots[0].frozen_used,0)
        with patch.object(self.shop.shopping_list_service,'build',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError):self.save({0:2,2:1})
        self.assertEqual(self.available(),3);self.assertEqual(self.plans.load_active().slots[0].frozen_used,0)
        self.save({0:2,2:1});self.assertEqual(self.available(),0)
        self.save({0:1,2:2});self.assertEqual(self.available(),0)
    def test_substitute_and_period_transitions(self):
        self.f.set_balance(self.ids[0],8);self.save({0:2,2:1})
        self.svc.substitute_manual(START,C,self.ids[2]);self.assertEqual(self.available(),7)
        old=self.plans.load_active();start=START+timedelta(days=1)
        slots=tuple(replace(s,slot_date=s.slot_date+timedelta(days=1),recipe_id=self.ids[0] if s.meal_type==C else self.ids[1],recipe_name=old.slots[2].recipe_name if s.meal_type==C else old.slots[1].recipe_name) for s in old.slots)
        new=replace(old,start_date=start,slots=slots)
        self.plans.replace_active(new);self.assertEqual(self.available(),7);self.assertEqual(self.plans.load_active().slots[0].frozen_used,1)
        self.save({0:2});self.assertEqual(self.available(),6)
        old=self.plans.load_active();new=replace(old,start_date=old.start_date+timedelta(days=7),slots=tuple(replace(s,slot_date=s.slot_date+timedelta(days=7)) for s in old.slots))
        self.plans.replace_active(new);self.assertEqual(self.available(),6)
        self.save({0:2});self.assertEqual(self.available(),4)
        self.shop.reset_active_pantry();self.assertEqual(self.available(),6)
    def test_historic_same_and_discrepant(self):
        self.f.set_balance(self.ids[0],8);self.save({0:2});old=self.plans.load_active()
        new=replace(old,start_date=START+timedelta(days=7),slots=tuple(replace(s,slot_date=s.slot_date+timedelta(days=7)) for s in old.slots))
        self.plans.replace_active(new)
        self.plans.replace_active(old);self.assertEqual(self.available(),6);self.assertEqual(self.plans.load_active().slots[0].frozen_used,2)
        self.plans.replace_active(new)
        different=replace(old,slots=(replace(old.slots[0],recipe_id=self.ids[2],recipe_name='Lasaña de carne'),)+old.slots[1:])
        with self.assertRaises(ValueError):self.plans.replace_active(different)
        self.plans.replace_active(different,allow_history=True);self.assertEqual(self.available(),6);self.assertEqual(self.plans.load_active().slots[0].frozen_used,0)
    def test_v8_migration_and_legacy_no_charge(self):
        p=self.plans.load_active();self.shop.set_ration(p,START,C,True)
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('DROP TABLE freezer_inventory');c.execute('ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_manual');c.execute('ALTER TABLE active_weekly_plan_slots DROP COLUMN frozen_used');c.execute('DELETE FROM schema_migrations WHERE version>=9');c.commit()
        self.repo,self.plans,self.stock,self.shop,self.svc=services(self.path);self.f=self.shop.freezer()
        self.assertEqual(self.plans.load_active().slots[0].covered_rations,2);self.assertEqual(self.available(),0)
        self.save({});self.assertEqual(self.available(),0);self.assertTrue(list(self.path.parent.glob('*.pre-v9-*.bak')))
    def test_delete_stock_protected(self):
        rid=self.ids[2];self.f.set_balance(rid,2)
        with self.assertRaises(ValueError):self.repo.delete_recipe(rid)
        self.f.set_balance(rid,0);self.repo.delete_recipe(rid)
        self.assertFalse(any(x[0]==rid for x in self.f.inventory()))
    def test_real_peer_idempotence_and_conflict(self):
        bpath=self.path.with_name('b.db');rb,pb,_,sb,_=services(bpath)
        a,b=SyncStore(self.path),SyncStore(bpath)
        pair=Pairing.generate();set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        ea,eb=PeerEndpoint(a,pair,LOG,host='127.0.0.1',port=0,discovery=False),PeerEndpoint(b,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        def sync():
            for _ in range(3):
                b.reconcile(eb.pull('127.0.0.1',ea.port));a.reconcile(ea.pull('127.0.0.1',eb.port))
            self.assertEqual(a.state(),b.state())
        self.f.set_balance(self.ids[0],8);sync();self.save({0:2});sync()
        bid=pb.load_active().slots[0].recipe_id
        self.assertEqual(sb.freezer().balances()[bid],6);sync();self.assertEqual(sb.freezer().balances()[bid],6)
        # Two compatible offline assignments to distinct appearances of the same recipe.
        self.save({2:1})
        old=pb.load_active();draft=replace(old,slots=tuple(replace(s,frozen_used=1) if i==4 else s for i,s in enumerate(old.slots)))
        _,req,st=sb.draft_context(draft)
        sb.save_draft(old,draft,[PantryEntry(r.key,r.kind,D(0),unit=r.unit) for r in req if r.kind==RequirementKind.QUANTIFIED])
        sync();self.assertEqual(self.available(),4);self.assertEqual(sb.freezer().balances()[bid],4)
        self.f.set_balance(self.ids[0],3);sb.freezer().set_balance(bid,5)
        with self.assertRaises(SyncConflict):b.reconcile(eb.pull('127.0.0.1',ea.port))
        self.assertEqual(sb.freezer().balances()[bid],5)
        b.reconcile(eb.pull('127.0.0.1',ea.port),prefer='local');sync();self.assertEqual(self.available(),5)
    def test_qr_all_periods_and_invalid_code(self):
        for mode,days in PERIOD_DAYS.items():
            repo,plans,_,shop,_,ids=setup(self.path.with_name(mode+'.db'),mode)
            shop.freezer().set_balance(ids[0],3)
            old=plans.load_active();p=replace(old,slots=tuple(replace(s,frozen_used=1 if i==0 else 2 if i==2 else 0) for i,s in enumerate(old.slots)))
            _,req,st=shop.draft_context(p)
            es=[PantryEntry(r.key,r.kind,D(0),unit=r.unit) for r in req if r.kind==RequirementKind.QUANTIFIED]
            shop.save_draft(old,p,es)
            keys={};packet=capture(repo.path,source_id=ORIGIN,captured_at=STAMP,item_preimages=keys)
            w=project(packet,keys);self.assertEqual(w[0],4);decoded=decode(encode(w))
            self.assertEqual(decoded['shopping'],packet['shopping']);self.assertEqual(decoded['plan']['rations_v4'],packet['plan']['rations_v4'])
            self.assertEqual(len(w[14]),2*days);self.assertEqual(w[14][:4],'1020')
            bad=copy.deepcopy(w);bad[14]='b'+bad[14][1:]
            with self.assertRaises(ValueError):expand(bad)
    def test_real_monthly_overflow_has_complete_json_recovery(self):
        import random,string
        from app.mobile_snapshot import save_file,parse_snapshot
        from app.shopping_qr import SingleQRCapacityError
        from app.planning_models import WeeklyPlan,PlanSlot
        from app.recipe_library_service import RecipeLibraryService
        from app.recipe_extraction import RecipeDraft,IngredientDraft
        rng=random.Random(13)
        def label():return ''.join(rng.choices(string.ascii_lowercase,k=36))
        repo,plans,_,shop,_=services(self.path.with_name("large.db"));lib=RecipeLibraryService(repo)
        slots=[]
        for day in range(30):
            for meal in (C,N):
                name="Receta prueba "+label()
                rid=lib.create(RecipeDraft("manual",name,"",meal,[IngredientDraft("Ingrediente "+label(),str(10+j),"g") for j in range(3)]))
                slots.append(PlanSlot(day,START+timedelta(days=day),meal,rid,name))
        plans.replace_active(WeeklyPlan(START,55,tuple(slots),period_type="monthly"))
        keys={};packet=capture(repo.path,source_id=ORIGIN,captured_at=STAMP,item_preimages=keys)
        w=project(packet,keys)
        with self.assertRaises(SingleQRCapacityError):encode(w)
        dest=self.path.with_name("recovery.json");save_file(dest,packet)
        self.assertEqual(parse_snapshot(dest.read_bytes()),packet)

if __name__=='__main__':unittest.main()
