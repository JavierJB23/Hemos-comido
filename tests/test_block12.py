"""BLOCK 12: real SQLite, production shopping engine, HCM1 and peer transport."""
from contextlib import closing
from datetime import date,timedelta
from decimal import Decimal as D
from pathlib import Path
import copy,sqlite3,tempfile,unittest
from app.models import MealType
from app.planning_models import PlanSlot,WeeklyPlan,PERIOD_DAYS
from app.recipe_extraction import RecipeDraft,IngredientDraft
from app.recipe_library_service import RecipeLibraryService
from app.shopping_models import PantryEntry,RequirementKind
from app.mobile_snapshot import capture,seal,parse_snapshot
from app.mobile_compact import project,encode,decode,expand
from app.shopping_export import _json
from app.peer_sync import SyncStore
from app.peer_transport import Pairing,PeerEndpoint,set_pairing
from test_block07_sync import services,LOG
from test_mobile_snapshot import STAMP,ORIGIN
C=MealType.COMIDA;N=MealType.CENA;B=MealType.SHARED
START=date(2027,1,1)

def setup(path,mode="weekly"):
    repo,plans,stock,shop,svc=services(path)
    lib=RecipeLibraryService(repo)
    def create(name,kind,ingredients):
        return lib.create(RecipeDraft("manual",name,"",kind,[IngredientDraft(*x) for x in ingredients]))
    a=create("Fajitas de pollo",B,[("Pollo","300","g"),("Cebolla","1","unidad"),("Pimiento rojo","1","unidad")])
    b=create("Pechugas de pollo con pimientos",B,[("Pollo","200","g"),("Pimiento rojo","2","unidades")])
    c=create("Lasaña de carne",C,[("Pasta","120","g")])
    d=create("Crema de calabacín",N,[("Calabacín","100","g")])
    e=create("Tortilla de patatas",B,[("Patata","200","g")])
    f=create("Dulce",MealType.DULCES,[("Harina","100","g")])
    slots=tuple(PlanSlot(i,START+timedelta(days=i),meal,rid,repo.get_recipe(rid)[0]["name"])
                for i in range(PERIOD_DAYS[mode]) for meal,rid in ((C,a),(N,b)) )
    plans.replace_active(WeeklyPlan(START,123,slots,period_type=mode))
    return repo,plans,stock,shop,svc,(a,b,c,d,e,f)

class Block12Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=Path(tmp.name)/"a.db"
        self.repo,self.plans,self.stock,self.shop,self.svc,self.ids=setup(self.path)
    def flag(self,i,value=True):
        p=self.plans.load_active();s=p.slots[i]
        return self.shop.set_ration(p,s.slot_date,s.meal_type,value)
    def requirements(self):
        return {r.display_name.lower():r.required_quantity for r in self.shop.load_active_context()[1]}
    def test_exact_fajitas_example_and_independent_occurrences(self):
        for i in range(2,14):self.flag(i)
        self.assertEqual(self.requirements(),{"pollo":D(500),"cebolla":D(1),"pimiento rojo":D(3)})
        self.flag(0)
        self.assertEqual(self.requirements(),{"pollo":D(200),"pimiento rojo":D(2)})
        self.assertTrue(self.plans.load_active().slots[2].ration_stored)
        self.flag(2,False);self.assertEqual(self.requirements()["pollo"],D(500));self.flag(2)
        req=self.shop.load_active_context()[1]
        self.shop.save_pantry([PantryEntry(r.key,r.kind,D(100) if r.display_name.lower()=="pollo" else D(1),unit=r.unit) for r in req])
        self.assertEqual({i.display_name.lower():i.quantity for i in self.shop.build_active_shopping_list()[1].items},{"pollo":D(100),"pimiento rojo":D(1)})
    def test_inventory_survives_hidden_save_and_all_stored(self):
        req=self.shop.load_active_context()[1]
        self.shop.save_pantry([PantryEntry(r.key,r.kind,D(2),unit=r.unit) for r in req])
        before=self.stock.load_for_plan()
        for i in range(14):self.flag(i)
        self.assertEqual(self.requirements(),{})
        self.assertEqual(self.shop.build_active_shopping_list()[1].items,())
        self.shop.save_pantry([])
        self.assertEqual(self.stock.load_for_plan(),before)
        self.flag(0,False);self.assertEqual(self.requirements()["cebolla"],D(1))
        self.assertEqual(self.stock.load_for_plan(),before)
    def test_manual_eligibility_locked_duplicate_and_reset(self):
        a,b,c,d,e,f=self.ids
        p=self.flag(0);p=self.flag(1)
        candidates=self.svc.manual_candidates(START,C,expected=p)
        self.assertEqual({r.recipe_id for r in candidates},{a,c,e})
        for excluded in (b,d,f):
            with self.assertRaises(RuntimeError):self.svc.substitute_manual(START,C,excluded,expected=p)
        self.assertEqual(self.plans.load_active(),p)
        p=self.svc.set_locked(START,C,True)
        with self.assertRaises(RuntimeError):self.svc.substitute_manual(START,C,c,expected=p)
        p=self.svc.set_locked(START,C,False)
        changed=self.svc.substitute_manual(START,C,c,expected=p)
        self.assertEqual(changed.slots[0].recipe_id,c)
        self.assertFalse(changed.slots[0].ration_stored)
        self.assertEqual(changed.slots[1:],p.slots[1:])
        self.assertEqual(changed.slots[1].ration_stored,True)
    def test_same_recipe_retains_flag_and_stale_write_rejected(self):
        p=self.flag(0)
        self.assertEqual(self.svc.substitute_manual(START,C,self.ids[0],expected=p),p)
        latest=self.flag(1)
        with self.assertRaises(RuntimeError):self.shop.set_ration(p,START,C,False)
        self.assertEqual(self.plans.load_active(),latest)
    def test_regeneration_and_automatic_substitute_reset_only_replaced(self):
        p=self.flag(0);p=self.flag(1)
        p=self.svc.set_locked(START,N,True)
        changed=self.svc.substitute(START,C,42,expected=p)
        self.assertNotEqual(changed.slots[0].recipe_id,p.slots[0].recipe_id)
        self.assertFalse(changed.slots[0].ration_stored);self.assertTrue(changed.slots[1].ration_stored)
        for i in range(2,14):self.flag(i)
        p=self.plans.load_active()
        changed=self.svc.generate_and_persist(START,51,expected=p)
        for old,new in zip(p.slots,changed.slots):
            self.assertEqual(new.ration_stored,old.ration_stored if old.recipe_id==new.recipe_id else False)
    def test_persistence_migration_v7_and_defaults(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_manual")
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN frozen_used")
            conn.execute("DROP TABLE freezer_inventory")
            conn.execute("DELETE FROM schema_migrations WHERE version>=9")
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_stored")
            conn.execute("DELETE FROM schema_migrations WHERE version=8");conn.commit()
            before=conn.execute("SELECT * FROM active_weekly_plan_slots").fetchall()
        repo,plans,stock,shop,svc=services(self.path)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT * FROM active_weekly_plan_slots").fetchall(),[x+(0,0,0) for x in before])
            self.assertEqual(conn.execute("SELECT DISTINCT ration_stored FROM active_weekly_plan_slots").fetchall(),[(0,)])
        self.assertTrue(list(self.path.parent.glob("*.pre-v8-*.bak")))
        p=plans.load_active();shop.set_ration(p,START,C,True)
        self.assertTrue(services(self.path)[1].load_active().slots[0].ration_stored)
    def test_hcm1_all_periods_states_integrity_and_old_packet(self):
        for mode,days in PERIOD_DAYS.items():
            repo,plans,stock,shop,svc,ids=setup(self.path.with_name(mode+".db"),mode)
            p=plans.load_active();p=shop.set_ration(p,START,C,True)
            p=shop.set_ration(p,p.end_date,N,True)
            p=svc.substitute_manual(START+timedelta(days=1),C,ids[2],expected=p)
            keys={};packet=capture(repo.path,source_id=ORIGIN,captured_at=STAMP,item_preimages=keys)
            wire=project(packet,keys);self.assertEqual(wire[0],4);result=decode(encode(wire))
            self.assertEqual(result["plan"]["rations_v4"],packet["plan"]["rations_v4"])
            self.assertEqual(result["shopping"],packet["shopping"])
            self.assertEqual(result["pantry"],packet["pantry"])
            self.assertEqual(len(result["plan"]["slots"]),2*days)
            invalid=copy.deepcopy(wire);invalid[14]="x"
            with self.assertRaises(ValueError):expand(invalid)
            old=copy.deepcopy(packet);del old["plan"]["rations_v4"];old=seal(old)
            self.assertEqual(parse_snapshot(_json(old)),old)
            self.assertNotIn("rations_v4",decode(encode(project(old,keys)))["plan"])
    def test_real_peer_manual_and_rations_both_directions(self):
        other=self.path.with_name("b.db");rb,pb,stb,shb,gb=services(other)
        a,b=SyncStore(self.path),SyncStore(other)
        pair=Pairing.generate();set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        ea,eb=PeerEndpoint(a,pair,LOG,host="127.0.0.1",port=0,discovery=False),PeerEndpoint(b,pair,LOG,host="127.0.0.1",port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        def sync():
            for _ in range(3):
                b.reconcile(eb.pull("127.0.0.1",ea.port));a.reconcile(ea.pull("127.0.0.1",eb.port))
            self.assertEqual(a.state(),b.state())
            self.assertEqual(self.shop.build_active_shopping_list()[1],shb.build_active_shopping_list()[1])
        sync()
        self.flag(0);sync();self.assertTrue(pb.load_active().slots[0].ration_stored)
        p=pb.load_active();shb.set_ration(p,START,C,False);sync();self.assertFalse(self.plans.load_active().slots[0].ration_stored)
        self.svc.substitute_manual(START,C,self.ids[2]);sync();self.assertEqual(pb.load_active().slots[0].recipe_name,"Lasaña de carne")

if __name__=="__main__":unittest.main()
