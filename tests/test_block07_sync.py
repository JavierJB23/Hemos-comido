"""Real v6 SQLite repositories and encrypted TCP, no network mocks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import logging, socket, sqlite3, tempfile, time, unittest
from cryptography.exceptions import InvalidTag
from app.peer_sync import SyncStore,SyncConflict,ROOT,canonical
from app.peer_transport import Pairing,PeerEndpoint,set_pairing,load_pairing,pause_pairing,resume_pairing,is_paused,seal,unseal,local_address
from app.repository import RecipeRepository
from app.recipe_notes import RecipeNote
from app.models import MealType
from app.models import LIBRARY_TYPES
from app.planning_repository import SQLiteActiveWeeklyPlanRepository,SQLiteRecipeCatalogRepository
from app.planning_service import WeeklyPlanningService
from app.classification import RecipeClassifier
from app.weekly_generator import WeeklyPlanGenerator,GeneratorConfig
from app.shopping_repository import SQLiteActivePlanPantryRepository,SQLiteShoppingIngredientRepository
from app.shopping_service import ShoppingApplicationService,ShoppingRequirementService,ShoppingListService,PantryService
from app.shopping_models import PantryEntry,RequirementKind
from app.pantry_catalog import PantryCatalog
from app.shopping_export import export_list
from app.shopping_qr import encode_single,qr_matrix
from test_block05 import create_context,synthetic,START,C,D,S

LOG=logging.getLogger('hc07_test')


def services(path,repo=None):
    repo=repo or RecipeRepository(path,LOG)
    plan=SQLiteActiveWeeklyPlanRepository(path,LOG)
    pantry=SQLiteActivePlanPantryRepository(path,LOG)
    shopping=ShoppingApplicationService(plan,ShoppingRequirementService(SQLiteShoppingIngredientRepository(path),PantryCatalog()),PantryService(pantry),ShoppingListService(),LOG)
    svc=WeeklyPlanningService(SQLiteRecipeCatalogRepository(path),plan,RecipeClassifier(),WeeklyPlanGenerator(config=GeneratorConfig(candidate_count=35)),LOG)
    return repo,plan,pantry,shopping,svc


class PeerSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=Path(self.tmp.name)
        self.a=p/'a.sqlite3';self.b=p/'b.sqlite3'
        self.ra,self.pa,self.sta,self.sha,self.ga,_=create_context(self.a,10)
        self.rb,self.pb,self.stb,self.shb,self.gb=services(self.b)
        self.sa=SyncStore(self.a);self.sb=SyncStore(self.b);self.pair=Pairing.generate()
        self.old_export=export_list(*self.sha.build_active_shopping_list())
        set_pairing(self.sa,self.pair,creator=True);set_pairing(self.sb,Pairing.parse(self.pair.code()))
        self.ea=PeerEndpoint(self.sa,self.pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.eb=PeerEndpoint(self.sb,self.pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(self.ea.close);self.addCleanup(self.eb.close)
        self.ea.start();self.eb.start()
        self.sync()
    def sync(self):
        for _ in range(3):
            b=self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port));a=self.sa.reconcile(self.ea.pull('127.0.0.1',self.eb.port))
            if a['head']==b['head']==a['peer_head']==b['peer_head']:break
        self.assertEqual(self.sa.capture(),self.sb.capture());self.assertEqual(self.sa.state(),self.sb.state())
    def rid(self,repo,k,n):return repo.find_recipe_id(k,synthetic(k,n).name_key)
    def edit(self,repo,k,n,name):
        recipe=synthetic(k,n);repo.edit_recipe(self.rid(repo,k,n),replace(recipe,name=name,name_key=name.casefold(),fingerprint='changed-'+name))
    def add(self,repo,k,n):repo.apply_import([synthetic(k,n)],[])
    def integrity(self):
        for db in (self.a,self.b):
            with closing(sqlite3.connect(db)) as c:
                self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[]);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11)
    def payload(self,store,service):return export_list(*service.build_active_shopping_list(),recipe_keys=store.export_recipe_ids())
    def stock(self,shop,entries):shop.save_pantry(entries)
    def test_initial_pairing_preserves_recipes_plan_qr_and_backup(self):
        self.assertEqual(self.sa.peer(),self.sb.device());self.assertEqual(self.sb.peer(),self.sa.device())
        self.assertEqual(len(self.sb.state()['recipes']),21);self.assertEqual(len(self.pb.load_active().slots),14)
        for k in LIBRARY_TYPES:self.assertEqual([x['name'] for x in self.ra.list_recipes(k)],[x['name'] for x in self.rb.list_recipes(k)])
        self.assertEqual(self.old_export['list_id'],self.payload(self.sa,self.sha)['list_id']);self.assertEqual(self.payload(self.sa,self.sha)['list_id'],self.payload(self.sb,self.shb)['list_id'])
        for db in (self.a,self.b):
            backup=list(db.parent.glob(db.name+'.pre-sync-*.bak'));self.assertEqual(len(backup),1)
            with closing(sqlite3.connect(backup[0])) as c:self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='hc_sync_meta'").fetchone())
        self.integrity()
    def test_offline_both_add_with_colliding_numeric_ids(self):
        self.ea.close();self.eb.close();self.add(self.ra,C,100);self.add(self.rb,D,100)
        a=self.rid(self.ra,C,100);b=self.rid(self.rb,D,100);self.assertEqual(a,b)
        self.ea.start();self.eb.start();self.sync()
        for repo in (self.ra,self.rb):self.assertIsNotNone(self.rid(repo,C,100));self.assertIsNotNone(self.rid(repo,D,100))
        self.assertEqual(self.rid(self.ra,C,100),a);self.assertEqual(self.rid(self.rb,D,100),b)
        self.assertNotEqual(self.rid(self.ra,C,100),self.rid(self.ra,D,100));self.integrity()
    def test_independent_edits_and_html(self):
        self.edit(self.ra,C,0,'Comida nueva ñ');self.edit(self.rb,D,0,'Cena nueva á')
        self.ra.save_note(self.rid(self.ra,S,0),RecipeNote('<p><b>Calentar</b> <i>suavemente</i></p><ul><li>Sal</li></ul>','html'))
        self.sync()
        for repo in (self.ra,self.rb):
            self.assertIsNotNone(repo.find_recipe_id(C,'comida nueva ñ'));self.assertIsNotNone(repo.find_recipe_id(D,'cena nueva á'))
        self.assertEqual(self.ra.note_for(self.rid(self.ra,S,0)),self.rb.note_for(self.rid(self.rb,S,0)));self.assertIn('<b>',self.rb.note_for(self.rid(self.rb,S,0)).content)
        self.integrity()
    def test_note_and_ingredients_same_recipe_merge(self):
        rid=self.rid(self.ra,S,0);rec=synthetic(S,0)
        self.ra.edit_recipe(rid,replace(rec,kcal=Decimal('240'),fingerprint='new-kcal'))
        self.rb.save_note(self.rid(self.rb,S,0),RecipeNote('Nota independiente'))
        self.sync();self.assertEqual(self.rb.get_recipe(self.rid(self.rb,S,0))[0]['kcal'],240);self.assertEqual(self.ra.note_for(rid).content,'Nota independiente')
    def test_delete_is_not_resurrected_by_stale_peer(self):
        rid=self.rid(self.ra,S,0);self.ra.delete_recipe(rid);self.add(self.rb,C,102);self.sync();self.assertIsNone(self.rid(self.rb,S,0));self.assertIsNone(self.rid(self.ra,S,0))
        self.sync();self.assertIsNone(self.rid(self.rb,S,0));self.integrity()
    def test_used_recipe_remains_protected(self):
        with self.assertRaises(ValueError):self.rb.delete_recipe(self.pb.load_active().slots[0].recipe_id)
        self.sync();self.integrity()
    def test_all_modes_and_qr_same_from_both(self):
        import test_shopping_qr
        for k,n in [('weekly',14),('biweekly',28),('monthly',60)]:
            self.ga.generate_and_persist(START+timedelta(days=n),n,period_type=k);self.sync()
            self.assertEqual(len(self.pb.load_active().slots),n)
            x,y=self.payload(self.sa,self.sha),self.payload(self.sb,self.shb);self.assertEqual(x['list_id'],y['list_id']);self.assertEqual(x['items'],y['items'])
            _,rows=self.shb.build_active_shopping_list();code=encode_single(y,[i.key for i in rows.items]);self.assertEqual(test_shopping_qr.SingleQRTests().decode(code),y);self.assertTrue(qr_matrix(code))
        self.integrity()
    def test_independent_locks_same_plan(self):
        self.ga.set_locked(START,C,True);self.gb.set_locked(START+timedelta(days=6),D,True);self.sync()
        for p in (self.pa,self.pb):self.assertEqual([i for i,s in enumerate(p.load_active().slots) if s.is_locked],[0,13])
    def test_lock_and_substitute_different_slot(self):
        self.ga.set_locked(START,C,True);changed=self.gb.substitute(START+timedelta(days=1),D,88);self.sync()
        self.assertTrue(self.pa.load_active().slots[0].is_locked);self.assertEqual(self.pa.load_active().slots[3].recipe_name,changed.slots[3].recipe_name);self.integrity()
    def test_independent_stock_complete_forms_and_pantry(self):
        # Full-form saves include implicit zeros for every other requirement.
        p,reqs,old=self.sha.load_active_context();a=list(old.values());b=list(old.values())
        def change(entries,key,**kw):return [replace(x,**kw) if x.key==key else x for x in entries]
        a=change(a,'ingredient:huevos:count',available_quantity=Decimal('6'))
        b=change(b,'ingredient:tomate:mass',available_quantity=Decimal('500.5'));b=change(b,'pantry:ACEITE',have=True)
        self.sha.save_pantry(a);self.shb.save_pantry(b);self.sync()
        for pantry in (self.sta,self.stb):
            values=pantry.load_for_plan();self.assertEqual(values['ingredient:huevos:count'].available_quantity,Decimal(6));self.assertEqual(values['ingredient:tomate:mass'].available_quantity,Decimal('500.5'));self.assertTrue(values['pantry:ACEITE'].have)
        self.assertEqual(self.payload(self.sa,self.sha)['items'],self.payload(self.sb,self.shb)['items'])
    def test_stock_conflict_explicit_and_independent_changes_kept(self):
        eggs=lambda n:PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal(n),unit='unidades')
        self.sha.save_pantry([eggs('4')]);self.shb.save_pantry([eggs('9'),PantryEntry('pantry:ACEITE',RequirementKind.PANTRY,have=True)])
        self.add(self.ra,S,200);packet=self.eb.pull('127.0.0.1',self.ea.port)
        with self.assertRaises(SyncConflict) as ctx:self.sb.reconcile(packet)
        self.assertEqual(self.stb.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal(9))
        self.sb.reconcile({'head':ctx.exception.heads[1],'revisions':[]},'local',ctx.exception.heads);self.sync()
        self.assertEqual(self.sta.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal(9));self.assertTrue(self.sta.load_for_plan()['pantry:ACEITE'].have);self.assertIsNotNone(self.rid(self.rb,S,200))
    def test_conflicting_recipe_edits_preserve_branches_and_require_choice(self):
        self.edit(self.ra,S,0,'Mi dulce');self.edit(self.rb,S,0,'Su dulce');self.add(self.ra,C,105);self.add(self.rb,D,105)
        packet=self.eb.pull('127.0.0.1',self.ea.port)
        with self.assertRaises(SyncConflict) as ctx:self.sb.reconcile(packet)
        self.assertIsNotNone(self.rb.find_recipe_id(S,'su dulce'));self.assertIsNone(self.rb.find_recipe_id(S,'mi dulce'))
        versions=self.sb.conflict_states(ctx.exception.heads);self.assertNotEqual(versions[0],versions[1]);self.sb.reconcile({'head':ctx.exception.heads[1],'revisions':[]},'remote',ctx.exception.heads);self.sync()
        self.assertIsNotNone(self.rb.find_recipe_id(S,'mi dulce'));self.assertIsNotNone(self.rid(self.ra,D,105));self.assertIsNotNone(self.rid(self.rb,C,105));self.integrity()
    def test_competing_plans_preserve_chosen_plan_and_library_syncs_first(self):
        self.ga.generate_and_persist(START+timedelta(days=1),11,period_type='weekly');self.gb.generate_and_persist(START+timedelta(days=2),22,period_type='monthly');self.gb.set_locked(START+timedelta(days=2),C,True)
        self.shb.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('7'),unit='unidades')]);self.add(self.ra,S,901);self.add(self.rb,S,902)
        with self.assertRaises(SyncConflict) as ctx:self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port))
        self.assertEqual(self.pb.load_active().period_type,'monthly');self.assertTrue(ctx.exception.changed);self.assertIsNotNone(self.rid(self.rb,S,901))
        self.sb.reconcile({'head':ctx.exception.heads[1],'revisions':[]},'local',ctx.exception.heads);self.sync()
        p=self.pa.load_active();self.assertEqual(p.period_type,'monthly');self.assertEqual(p.generation_seed,22);self.assertTrue(p.slots[0].is_locked);self.assertEqual(self.sta.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal(7));self.assertIsNotNone(self.rid(self.ra,S,902));self.integrity()
    def test_conflict_confirmation_rejects_stale_preview(self):
        self.edit(self.ra,S,0,'Mi versión');self.edit(self.rb,S,0,'Otra versión')
        with self.assertRaises(SyncConflict) as ctx:self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port))
        self.add(self.rb,D,109)
        with self.assertRaises(SyncConflict):self.sb.reconcile({'head':ctx.exception.heads[1],'revisions':[]},'remote',ctx.exception.heads)
        self.assertIsNotNone(self.rb.find_recipe_id(S,'otra versión'));self.assertIsNotNone(self.rid(self.rb,D,109))
    def test_replay_duplicate_and_delta_no_full_library(self):
        self.add(self.ra,C,111);packet=self.eb.pull('127.0.0.1',self.ea.port);self.assertEqual(len(packet['revisions']),1)
        rev=packet['revisions'][0];self.assertEqual(len(rev['body']['delta']['recipes']),1);self.assertNotIn('plan',rev['body']['delta'])
        first=self.sb.reconcile(packet);second=self.sb.reconcile(packet);self.assertTrue(first['changed']);self.assertFalse(second['changed']);self.sync()
        self.assertEqual(self.eb.pull('127.0.0.1',self.ea.port)['revisions'],[])
    def test_failed_sql_transaction_rolls_back_received_records(self):
        self.add(self.ra,C,118);self.add(self.ra,D,118);before=self.sb.state()
        with closing(sqlite3.connect(self.b)) as c:c.execute("CREATE TRIGGER hc_fail BEFORE INSERT ON recipes WHEN NEW.name LIKE '%118' BEGIN SELECT RAISE(ABORT,'fallo'); END");c.commit()
        packet=self.eb.pull('127.0.0.1',self.ea.port)
        with self.assertRaises(sqlite3.IntegrityError):self.sb.reconcile(packet)
        self.assertEqual(before,self.sb.state());self.integrity()
        with closing(sqlite3.connect(self.b)) as c:c.execute('DROP TRIGGER hc_fail');c.commit()
        self.sb.reconcile(packet);self.sync()
    def test_invalid_revision_hash_rejected(self):
        self.add(self.ra,C,119);packet=self.eb.pull('127.0.0.1',self.ea.port);before=self.sb.state()
        packet['revisions'][0]['body']['delta']['recipes'].clear()
        with self.assertRaises(ValueError):self.sb.reconcile(packet)
        self.assertEqual(self.sb.state(),before);self.integrity()
    def test_reopen_after_offline_edit(self):
        self.eb.close();self.add(self.rb,S,120);self.rb.save_note(self.rid(self.rb,S,120),RecipeNote('Antes de cerrar'))
        reopened=SyncStore(self.b);self.assertEqual(load_pairing(reopened).code(),self.pair.code());self.assertEqual(reopened.device(),self.sb.device())
        self.eb.start();self.sync();self.assertEqual(self.ra.note_for(self.rid(self.ra,S,120)).content,'Antes de cerrar')
    def test_recovery_new_install_and_revocation(self):
        self.add(self.rb,S,125);self.sync();self.ea.close();self.eb.close()
        newer=Pairing(self.pair.house,Pairing.generate().secret);set_pairing(self.sb,newer,replace=True)
        self.eb=PeerEndpoint(self.sb,newer,LOG,host='127.0.0.1',port=0,discovery=False);self.addCleanup(self.eb.close);self.eb.start()
        path=Path(self.tmp.name)/'replacement.db';repo=RecipeRepository(path,LOG);store=SyncStore(path);set_pairing(store,newer)
        endpoint=PeerEndpoint(store,newer,LOG,host='127.0.0.1',port=0,discovery=False);self.addCleanup(endpoint.close);endpoint.start()
        store.reconcile(endpoint.pull('127.0.0.1',self.eb.port));self.assertEqual(store.state(),self.sb.state());self.assertIsNotNone(self.rid(repo,S,125))
        with self.assertRaises((OSError,ValueError,InvalidTag)):self.ea.pull('127.0.0.1',self.eb.port)
    def test_unauthorized_wrong_secret_and_third_device(self):
        path=Path(self.tmp.name)/'third.db';RecipeRepository(path,LOG);store=SyncStore(path);wrong=Pairing(self.pair.house,Pairing.generate().secret);set_pairing(store,wrong)
        endpoint=PeerEndpoint(store,wrong,LOG,host='127.0.0.1',port=0,discovery=False);self.addCleanup(endpoint.close);endpoint.start()
        with self.assertRaises((OSError,ValueError,InvalidTag)):endpoint.pull('127.0.0.1',self.ea.port)
        endpoint.close();set_pairing(store,self.pair,replace=True);endpoint=PeerEndpoint(store,self.pair,LOG,host='127.0.0.1',port=0,discovery=False);self.addCleanup(endpoint.close);endpoint.start()
        with self.assertRaises((OSError,ValueError,InvalidTag)):endpoint.pull('127.0.0.1',self.ea.port)
        self.assertEqual(self.sa.peer(),self.sb.device());self.assertEqual(store.state()['recipes'],{})
    def test_stolen_invitation_cannot_impersonate_pinned_device(self):
        path=Path(self.tmp.name)/'impersonator.db';RecipeRepository(path,LOG);store=SyncStore(path);set_pairing(store,self.pair)
        with store.transaction() as c:store._set(c,'device',self.sb.device())
        endpoint=PeerEndpoint(store,self.pair,LOG,host='127.0.0.1',port=0,discovery=False);self.addCleanup(endpoint.close);endpoint.start()
        self.assertNotEqual(endpoint.signer.public_key().public_bytes_raw().hex(),self.sa.peer_public())
        self.assertFalse(self.ea.receive_advertisement(endpoint.advertisement(),'192.168.10.77'))
        with self.assertRaises((OSError,ValueError,InvalidTag)):endpoint.pull('127.0.0.1',self.ea.port)
        self.assertEqual(self.sa.peer(),self.sb.device());self.sync()
    def test_connection_interrupted_then_retries(self):
        from app.peer_transport import read_exact,MAGIC
        with socket.create_connection(('127.0.0.1',self.ea.port),timeout=3) as sock:
            self.assertTrue(read_exact(sock,len(MAGIC)+32).startswith(MAGIC))
        self.add(self.ra,S,135);self.sync();self.assertIsNotNone(self.rid(self.rb,S,135));self.integrity()
    def test_delete_versus_use_in_plan_requires_explicit_choice(self):
        target=self.rid(self.ra,C,9);self.ra.delete_recipe(target)
        old=self.pb.load_active();slots=list(old.slots);rid=self.rid(self.rb,C,9);slots[0]=replace(slots[0],recipe_id=rid,recipe_name=synthetic(C,9).name)
        self.pb.update_active(old,replace(old,slots=tuple(slots),generation_seed=900))
        with self.assertRaises(SyncConflict) as ctx:self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port))
        self.assertIsNotNone(self.rid(self.rb,C,9));self.assertIsNone(self.rid(self.ra,C,9))
        self.sb.reconcile({'head':ctx.exception.heads[1],'revisions':[]},'local',ctx.exception.heads);self.sync();self.assertIsNotNone(self.rid(self.ra,C,9));self.assertEqual(self.pa.load_active().slots[0].recipe_name,synthetic(C,9).name);self.integrity()
    def test_reject_join_to_different_house_without_overwrite(self):
        before=self.sa.state();other=Pairing.generate()
        with self.assertRaises(ValueError):set_pairing(self.sa,other,replace=True)
        self.assertEqual(before,self.sa.state());self.assertEqual(load_pairing(self.sa),self.pair);self.sync()
    def test_signed_discovery_rejects_tampering_and_remembers_ip(self):
        self.assertTrue(self.eb.receive_advertisement(self.ea.advertisement(),'192.168.10.11'));self.assertEqual(self.eb.candidate()[1],'192.168.10.11')
        self.assertFalse(self.eb.receive_advertisement(self.ea.advertisement().replace(b'port',b'xxxx'),'192.168.10.12'));self.assertFalse(self.eb.receive_advertisement(self.ea.advertisement(),'8.8.8.8'))
        self.assertTrue(self.eb.receive_advertisement(self.ea.advertisement(),'192.168.10.20'));self.assertEqual(self.eb.candidate()[1],'192.168.10.20')
    def test_simultaneous_pull_and_merge_deterministic(self):
        self.add(self.ra,C,130);self.add(self.rb,D,130)
        with ThreadPoolExecutor(2) as pool:
            a=pool.submit(self.ea.pull,'127.0.0.1',self.eb.port);b=pool.submit(self.eb.pull,'127.0.0.1',self.ea.port);ap,bp=a.result(10),b.result(10)
            a=pool.submit(self.sa.reconcile,ap);b=pool.submit(self.sb.reconcile,bp);self.assertEqual(a.result(10)['head'],b.result(10)['head'])
        self.sync();self.integrity()
    def test_pause_resume_keeps_local_functionality(self):
        self.eb.close();pause_pairing(self.sb);self.assertTrue(is_paused(self.sb));self.add(self.rb,S,134);self.gb.generate_and_persist(START+timedelta(days=2),55,period_type='biweekly');resume_pairing(self.sb);self.assertFalse(is_paused(self.sb));self.eb.start();self.sync();self.assertEqual(self.pa.load_active().period_type,'biweekly')


    def test_idle_stage_exchange_is_stable_across_real_polls(self):
        a_head,b_head=self.sa.capture(),self.sb.capture();a_hist,b_hist=self.sa.manifest(),self.sb.manifest()
        for _ in range(12):
            for store,endpoint,other in ((self.sa,self.ea,self.eb),(self.sb,self.eb,self.ea)):
                packet=endpoint.pull('127.0.0.1',other.port)
                self.assertEqual(packet['revisions'],[])
                local,confirmed,needs=store.stage_exchange(packet)
                self.assertEqual(local,confirmed);self.assertFalse(needs)
        self.assertEqual(self.sa.capture(),a_head);self.assertEqual(self.sb.capture(),b_head)
        self.assertEqual(self.sa.manifest(),a_hist);self.assertEqual(self.sb.manifest(),b_hist)
        self.integrity()

    def test_stage_older_head_and_persist_received_history_without_applying(self):
        self.add(self.ra,C,300);packet=self.eb.pull('127.0.0.1',self.ea.port)
        local,confirmed,needs=self.sb.stage_exchange(packet)
        self.assertTrue(needs);self.assertIn(packet['head'],self.sb.manifest())
        self.assertIsNone(self.rid(self.rb,C,300));self.assertNotEqual(local,packet['head'])
        # Reopening preserves history even while a UI form is dirty.
        reopened=SyncStore(self.b);self.assertIn(packet['head'],reopened.manifest())
        self.assertIsNone(self.rid(self.rb,C,300));self.assertTrue(reopened.stage_exchange(self.eb.pull('127.0.0.1',self.ea.port))[2])
        result=reopened.reconcile({'head':packet['head'],'revisions':[]});self.assertTrue(result['changed'])
        self.add(self.rb,D,301);head=self.sb.capture()
        stale=self.eb.pull('127.0.0.1',self.ea.port);self.assertFalse(self.sb.stage_exchange(stale)[2]);self.assertEqual(self.sb.capture(),head)
        self.sync();self.assertIsNotNone(self.rid(self.ra,D,301));self.integrity()

    def test_stage_newer_packet_supersedes_deferred_packet(self):
        self.add(self.ra,C,310);old=self.eb.pull('127.0.0.1',self.ea.port);self.sb.stage_exchange(old)
        self.add(self.ra,D,311);fresh=self.eb.pull('127.0.0.1',self.ea.port);self.assertNotEqual(old['head'],fresh['head'])
        self.sb.stage_exchange(fresh);self.add(self.rb,S,312)
        r=self.sb.reconcile({'head':fresh['head'],'revisions':[]});self.assertTrue(r['changed']);self.sync()
        for repo in (self.ra,self.rb):
            self.assertIsNotNone(self.rid(repo,C,310));self.assertIsNotNone(self.rid(repo,D,311));self.assertIsNotNone(self.rid(repo,S,312))

    def test_functional_change_classification_uses_local_ids(self):
        self.ga.set_locked(START,C,True);r=self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port))
        self.assertEqual(r['changes'],dict(detail_ids=set(),note_ids=set(),plan=True,shopping=False))
        self.sync();rid=self.rid(self.ra,S,0);self.ra.save_note(rid,RecipeNote('<p><b>Texto remoto</b></p>','html'))
        r=self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port));self.assertEqual(r['changes'],dict(detail_ids=set(),note_ids={self.rid(self.rb,S,0)},plan=False,shopping=False))
        self.sync();self.add(self.ra,C,320);r=self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port));self.assertEqual(r['changes'],dict(detail_ids={self.rid(self.rb,C,320)},note_ids=set(),plan=False,shopping=False))
        self.sync();self.sha.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal(5),unit='unidades')]);r=self.sb.reconcile(self.eb.pull('127.0.0.1',self.ea.port));self.assertTrue(r['changes']['shopping']);self.assertFalse(r['changes']['plan'])

    def test_presence_names_persist_without_functional_revision(self):
        from app.peer_transport import read_names,clean_name
        a_head,b_head=self.sa.capture(),self.sb.capture();hist=self.sa.manifest();pair_before=load_pairing(self.sa);device_before=self.sa.device();peer_before=self.sa.peer()
        self.ea.set_name('Javier');self.eb.set_name('Alba');self.eb.pull('127.0.0.1',self.ea.port)
        # The server records authenticated presence after sending the TCP response.
        # Wait for that real asynchronous write, not just for the client's return.
        deadline=time.monotonic()+2
        while self.ea.presence()!=('Javier','Alba',True) and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertEqual(self.ea.presence(),('Javier','Alba',True));self.assertEqual(self.eb.presence(),('Alba','Javier',True))
        self.assertEqual(read_names(SyncStore(self.a)),('Javier','Alba'));self.assertEqual(read_names(SyncStore(self.b)),('Alba','Javier'))
        self.eb.set_name('Alba nueva');self.ea.pull('127.0.0.1',self.eb.port);self.assertEqual(self.ea.presence()[1],'Alba nueva')
        self.assertEqual(self.sa.capture(),a_head);self.assertEqual(self.sb.capture(),b_head);self.assertEqual(self.sa.manifest(),hist)
        self.assertEqual(load_pairing(self.sa),pair_before);self.assertEqual(self.sa.device(),device_before);self.assertEqual(self.sa.peer(),peer_before)
        for bad in ('x'*33,'a\nb','\x00',None):
            with self.assertRaises(ValueError):clean_name(bad)

    def test_presence_expires_without_authentication_and_recovers(self):
        from app.peer_transport import PRESENCE_TIMEOUT
        self.eb.pull('127.0.0.1',self.ea.port);last=self.eb._last_contact
        self.assertTrue(self.eb.presence(now=last+PRESENCE_TIMEOUT-.1)[2]);self.assertFalse(self.eb.presence(now=last+PRESENCE_TIMEOUT+.1)[2])
        # A fresh signed discovery advertisement is still not authenticated TCP contact.
        self.assertTrue(self.eb.receive_advertisement(self.ea.advertisement(),'127.0.0.1'))
        self.assertEqual(self.eb._last_contact,last);self.assertFalse(self.eb.presence(now=last+PRESENCE_TIMEOUT+.1)[2])
        self.ea.close();self.assertFalse(self.ea.available());self.assertFalse(self.ea.presence()[2]);self.ea.start()
        self.eb.pull('127.0.0.1',self.ea.port);self.assertTrue(self.eb.presence()[2]);self.assertTrue(self.ea.available())

    def test_presence_stays_green_during_pending_and_conflicting_data(self):
        self.ea.set_name('Uno');self.eb.set_name('Dos');self.edit(self.ra,S,0,'Mi versión');self.edit(self.rb,S,0,'Su versión')
        packet=self.eb.pull('127.0.0.1',self.ea.port);self.assertTrue(self.sb.stage_exchange(packet)[2]);self.assertTrue(self.eb.presence()[2])
        with self.assertRaises(SyncConflict):self.sb.reconcile({'head':packet['head'],'revisions':[]})
        self.assertTrue(self.ea.presence()[2]);self.assertTrue(self.eb.presence()[2]);self.assertEqual(self.eb.presence()[1],'Uno')

    def test_mixed_build01_wire_shape_keeps_pairing_and_data(self):
        # Negotiate the original strict message fields in both directions.
        self.ea.presence_capable=False;self.eb.set_name('Nuevo');pair_before=load_pairing(self.sa)
        self.add(self.ra,C,330);self.sync();self.assertIsNotNone(self.rid(self.rb,C,330))
        self.add(self.rb,D,331);self.sync();self.assertIsNotNone(self.rid(self.ra,D,331))
        self.assertEqual(load_pairing(self.sa),pair_before);self.assertEqual(self.sa.peer(),self.sb.device());self.assertTrue(self.eb.presence()[2])
        self.assertEqual(self.ea.presence()[1],'');self.ea.presence_capable=True;self.ea.set_name('Actualizado');self.sync()
        self.assertEqual(self.ea.presence()[1],'Nuevo');self.assertEqual(self.eb.presence()[1],'Actualizado')

    def test_short_apply_lock_timeout_keeps_history_and_local_data(self):
        self.add(self.ra,C,340);packet=self.eb.pull('127.0.0.1',self.ea.port);self.sb.stage_exchange(packet)
        with self.sb.transaction():
            started=time.monotonic()
            with self.assertRaises(sqlite3.OperationalError):self.sb.reconcile({'head':packet['head'],'revisions':[]},timeout=.05)
            self.assertLess(time.monotonic()-started,1)
        self.assertIsNone(self.rid(self.rb,C,340));self.assertIn(packet['head'],self.sb.manifest());self.sync();self.assertIsNotNone(self.rid(self.rb,C,340))


    def test_stage_rejects_tampered_revision_and_rolls_back_history(self):
        from copy import deepcopy
        self.add(self.ra,C,350);packet=self.eb.pull('127.0.0.1',self.ea.port)
        before=self.sb.capture();hist=self.sb.manifest();bad=deepcopy(packet)
        bad['revisions'][-1]['body']['version']=999
        with self.assertRaises(ValueError):self.sb.stage_exchange(bad)
        self.assertEqual(self.sb.capture(),before);self.assertEqual(self.sb.manifest(),hist);self.assertIsNone(self.rid(self.rb,C,350))
        self.assertTrue(self.sb.stage_exchange(packet)[2]);self.sync();self.assertIsNotNone(self.rid(self.rb,C,350));self.integrity()


class InitialLibrariesTests(unittest.TestCase):
    def test_initial_two_nonempty_libraries_merge_real_tcp(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=(Path(d)/f'{x}.db' for x in 'ab');ra=RecipeRepository(a,LOG);rb=RecipeRepository(b,LOG)
            from app.import_service import ImportService
            imp=ImportService(ra,LOG);fixture=Path(__file__).resolve().parents[1]/'TEST_DATA/recetas_aprobadas.xlsx';imp.apply(imp.analyze(str(fixture)))
            rb.apply_import([synthetic(S,999)],[]);rb.save_note(rb.find_recipe_id(S,synthetic(S,999).name_key),RecipeNote('<p><u>Nota</u></p>','html'))
            sa,sb=SyncStore(a),SyncStore(b);pair=Pairing.generate();set_pairing(sa,pair,creator=True);set_pairing(sb,pair)
            ea=PeerEndpoint(sa,pair,host='127.0.0.1',port=0,discovery=False);eb=PeerEndpoint(sb,pair,host='127.0.0.1',port=0,discovery=False)
            try:
                ea.start();eb.start();sb.reconcile(eb.pull('127.0.0.1',ea.port));sa.reconcile(ea.pull('127.0.0.1',eb.port));self.assertEqual(sa.state(),sb.state())
                self.assertIsNotNone(ra.find_recipe_id(S,synthetic(S,999).name_key));self.assertGreater(len(rb.list_recipes(C)),0)
            finally:ea.close();eb.close()


class PeerCryptoTests(unittest.TestCase):
    def test_encrypted_packet_tamper_replay_and_direction(self):
        p=Pairing.generate();a=b'a'*32;b=b'b'*32;message={'secret_recipe':'Tomate y ñ'};cipher=seal(p,a,b'request',message)
        self.assertNotIn('Tomate'.encode(),cipher);self.assertEqual(unseal(p,a,b'request',cipher),message)
        for challenge,direction,data in [(b,b'request',cipher),(a,b'response',cipher),(a,b'request',cipher[:-1]+bytes([cipher[-1]^1]))]:
            with self.assertRaises(InvalidTag):unseal(p,challenge,direction,data)
    def test_pairing_code_roundtrip_and_private_only(self):
        p=Pairing.generate();self.assertEqual(Pairing.parse(p.code()),p);self.assertEqual(len(p.secret),32)
        for code in ('123456','HC7-'+'!'*64):
            with self.assertRaises(ValueError):Pairing.parse(code)
        for ip in ('192.168.1.1','10.2.3.4','172.16.0.1','127.0.0.1'):self.assertTrue(local_address(ip))
        for ip in ('8.8.8.8','0.0.0.0','224.0.0.1','2001:db8::1','192.0.2.1'):self.assertFalse(local_address(ip))
