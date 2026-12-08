import base64,gzip,hashlib,json,unittest,copy
from app.shopping_qr import encode_frames,qr_matrix,CHUNK,MAX_PARTS
from app.shopping_export import export_list
from test_shopping_mobile import example_list,example_plan
import test_shopping_mobile as data

# Shared wire format independently parsed here; JS verifies the exact generated fixtures.
def decode(frames):
    pieces={};ident=None;total=None
    for f in frames:
        magic,h,i,n,data=f.split(':');assert magic=='HCQ1';i=int(i);n=int(n)
        if ident is not None:assert (ident,total)==(h,n)
        ident,total=h,n;pieces[i]=data
    assert len(pieces)==total
    b=''.join(pieces[i] for i in range(1,total+1));raw=base64.urlsafe_b64decode(b+'='*(-len(b)%4));assert hashlib.sha256(raw).hexdigest()==ident
    return json.loads(gzip.decompress(raw))

class ShoppingQRTests(unittest.TestCase):
    def test_single_and_exact_strings(self):
        p=export_list(example_plan(),example_list(3));frames=encode_frames(p);self.assertEqual(len(frames),1);self.assertEqual(decode(frames),p)
    def test_multi_and_order(self):
        p=export_list(example_plan(days=30),example_list(100),period_type='monthly');f=encode_frames(p);self.assertGreater(len(f),1);self.assertEqual(decode(f[::-1]+f[:1]),p);self.assertTrue(all(len(x.split(':')[-1])<=CHUNK for x in f));self.assertLessEqual(len(f),MAX_PARTS)
    def test_invalid_export(self):
        p=export_list(example_plan(),example_list());p['items'][0]['name']='Ñ';self.assertRaises(ValueError,encode_frames,p)
    def test_matrix_has_quiet_zone_and_capacity(self):
        p=export_list(example_plan(),example_list(25));f=encode_frames(p)
        for frame in f:
            matrix=qr_matrix(frame);self.assertLessEqual(len(matrix),121);self.assertTrue(all(not v for row in matrix[:4] for v in row));self.assertTrue(all(not v for row in matrix for v in row[:4]));self.assertEqual(len(matrix),len(matrix[0]))
    def test_empty_payload(self):
        p=export_list(example_plan(),example_list(0));self.assertEqual(decode(encode_frames(p)),p)
    def test_compressed_limit(self):
        from unittest.mock import patch
        p=export_list(example_plan(),example_list(25))
        with patch('app.shopping_qr.MAX_PARTS',1):self.assertRaises(ValueError,encode_frames,p)
    def test_real_purchase_readonly(self):
        helper=data.RealShoppingExportTests();helper.setUp();self.addCleanup(helper.doCleanups)
        before=helper.snapshot();plan,rows=helper.service.build_active_shopping_list();p=export_list(plan,rows);self.assertEqual(decode(encode_frames(p)),p);self.assertEqual(helper.snapshot(),before)

class SingleQRTests(unittest.TestCase):
    def decode(self, code):
        from app.shopping_export import _id, validate_export
        prefix,text=code.split(':',1);self.assertEqual(prefix,'HCQ2')
        alphabet='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:'
        data=bytearray()
        for i in range(0,len(text),3):
            part=text[i:i+3];n=sum(alphabet.index(c)*45**j for j,c in enumerate(part));data.extend(n.to_bytes(2 if len(part)==3 else 1,'big'))
        digest,raw=bytes(data[:32]),bytes(data[32:]);self.assertEqual(hashlib.sha256(raw).digest(),digest)
        plan_id,period,start,end,created,rows=json.loads(gzip.decompress(raw))
        items=[dict(item_id=_id(k),name=n,quantity=q,unit=u,detail=d) for k,n,q,u,d in rows]
        content=dict(schema_version=1,plan_id=plan_id,period_type=period,start_date=start,end_date=end,items=items)
        return validate_export(dict(content,list_id=_id(content),created_at=created))
    def test_single_4_30_100(self):
        from app.shopping_qr import encode_single,MAX_SINGLE_CHARS
        for n in (4,30,100):
            with self.subTest(n=n):
                rows=example_list(n);p=export_list(example_plan(days=30 if n==100 else 7),rows,period_type='monthly' if n==100 else 'weekly');code=encode_single(p,[i.key for i in rows.items]);self.assertEqual(self.decode(code),p);self.assertLessEqual(len(code),MAX_SINGLE_CHARS);self.assertLessEqual(len(qr_matrix(code)),185)
    def test_reject_mismatched_keys(self):
        from app.shopping_qr import encode_single
        rows=example_list(4);p=export_list(example_plan(),rows)
        for keys in ([],['wrong']*4,['key1','key0','key2','key3']):
            with self.assertRaises(ValueError):encode_single(p,keys)
    def test_overflow_no_sequence(self):
        from app.shopping_qr import encode_single
        from unittest.mock import patch
        rows=example_list(4);p=export_list(example_plan(),rows)
        with patch('app.shopping_qr.MAX_SINGLE_CHARS',100):
            with self.assertRaisesRegex(ValueError,'único QR'):encode_single(p,[i.key for i in rows.items])
    def test_real_purchase_exact_identity_readonly(self):
        from app.shopping_qr import encode_single
        helper=data.RealShoppingExportTests();helper.setUp();self.addCleanup(helper.doCleanups)
        before=helper.snapshot();plan,rows=helper.service.build_active_shopping_list();p=export_list(plan,rows);self.assertEqual(self.decode(encode_single(p,[i.key for i in rows.items])),p);self.assertEqual(helper.snapshot(),before)
    def test_unicode_details_quantities(self):
        from app.shopping_qr import encode_single
        from app.shopping_models import ShoppingList,ShoppingListItem,RequirementKind
        from decimal import Decimal
        rows=ShoppingList((ShoppingListItem('key:ñ','Ñame — "grande"',RequirementKind.QUANTIFIED,Decimal('1.25'),'g'),ShoppingListItem('key:es','Especias',RequirementKind.UNQUANTIFIED,raw_texts=('Al gusto / pizca',))))
        p=export_list(example_plan(),rows);self.assertEqual(self.decode(encode_single(p,[i.key for i in rows.items])),p)

    def test_real_purchase_after_pantry_update_and_stable_identity(self):
        from app.shopping_qr import encode_single
        from app.shopping_models import PantryEntry, RequirementKind
        helper=data.RealShoppingExportTests();helper.setUp();self.addCleanup(helper.doCleanups)
        plan,original=helper.service.build_active_shopping_list();p0=export_list(plan,original)
        _,requirements,_=helper.service.load_active_context()
        full,part=[r for r in requirements if r.kind==RequirementKind.QUANTIFIED and r.required_quantity>0][:2]
        pantry=next(r for r in requirements if r.kind==RequirementKind.PANTRY)
        helper.service.save_pantry((PantryEntry(full.key,full.kind,full.required_quantity,unit=full.unit),PantryEntry(part.key,part.kind,part.required_quantity/2,unit=part.unit),PantryEntry(pantry.key,pantry.kind,have=True)))
        before=helper.snapshot();plan,actual=helper.service.build_active_shopping_list();keys=[i.key for i in actual.items]
        p=export_list(plan,actual);self.assertEqual(self.decode(encode_single(p,keys)),p)
        self.assertNotIn(full.key,keys);self.assertNotIn(pantry.key,keys)
        self.assertEqual(next(i.quantity for i in actual.items if i.key==part.key),part.required_quantity/2)
        self.assertEqual(p['plan_id'],p0['plan_id']);self.assertNotEqual(p['list_id'],p0['list_id'])
        self.assertEqual(export_list(plan,actual)['list_id'],p['list_id']);self.assertEqual(helper.snapshot(),before)

    def test_representative_domestic_names_and_units(self):
        from app.shopping_qr import encode_single
        from app.shopping_models import ShoppingList,ShoppingListItem,RequirementKind
        from decimal import Decimal
        names=('Pechuga de pollo de corral','Ñame','Merluza del Cantábrico','Calabacín','Pimiento rojo','Garbanzos en conserva','Lentejas pardinas','Tomate cherry','Espárragos verdes','Yogur natural','Aceite de oliva virgen extra','Queso de cabra','Pan integral de centeno','Atún en lata al natural','Huevos','Salmón fresco','Boniato','Cebolla morada','Fideos de arroz','Vinagre de Jerez','Zanahoria','Brócoli','Manzana reineta','Aguacate','Nata para cocinar','Alubias blancas','Harina de trigo')
        units=('g','ml','unidades','latas','cucharadas','cucharaditas')
        items=[ShoppingListItem('purchase:'+name.casefold()+':'+units[i%len(units)],name,RequirementKind.QUANTIFIED,Decimal(i+1)/Decimal(8),units[i%len(units)]) for i,name in enumerate(names)]
        items += [ShoppingListItem('pantry:curry','Curry',RequirementKind.PANTRY),ShoppingListItem('other:orégano','Orégano seco',RequirementKind.UNQUANTIFIED,raw_texts=('Al gusto',)),ShoppingListItem('pantry:pimienta','Pimienta negra molida',RequirementKind.PANTRY)]
        rows=ShoppingList(tuple(items));p=export_list(example_plan(days=14),rows,period_type='biweekly');code=encode_single(p,[i.key for i in rows.items]);self.assertEqual(self.decode(code),p);self.assertEqual(len(p['items']),30)
        matrix=qr_matrix(code);self.assertLessEqual(len(matrix),185);self.assertTrue(all(not v for row in matrix[:4]+matrix[-4:] for v in row));self.assertTrue(all(not v for row in matrix for v in row[:4]+row[-4:]))
        more='Patata|Puerro|Apio|Coliflor|Judías verdes|Guisantes|Pepino|Remolacha|Col lombarda|Rúcula|Berros|Canónigos|Lechuga romana|Espinacas|Berenjena|Acelga|Nabo|Rábano|Alcachofas|Setas shiitake|Champiñones|Piña|Limón|Naranja|Mandarina|Pera|Uvas|Melón|Sandía|Mango|Kiwi|Arándanos|Frambuesas|Plátano|Ciruelas|Granada|Moras|Trucha|Bacalao|Sardinas|Anchoas|Calamares|Sepia|Mejillones|Gambas|Solomillo de cerdo|Pavo|Ternera|Jamón cocido|Queso fresco|Requesón|Mantequilla|Leche semidesnatada|Kéfir|Arroz integral|Cuscús|Bulgur|Quinoa|Pasta integral|Avena|Harina de maíz|Tortillas de trigo|Pasta de lentejas|Alubias pintas|Edamame|Tofu firme|Sésamo|Pipas de girasol|Pistachos|Nueces'.split('|')
        items.extend(ShoppingListItem('purchase:'+name.casefold()+':g',name,RequirementKind.QUANTIFIED,Decimal(13*i+17)/Decimal(2),'g') for i,name in enumerate(more))
        rows=ShoppingList(tuple(items));p=export_list(example_plan(days=30),rows,period_type='monthly');self.assertEqual(len(p['items']),100)
        code=encode_single(p,[i.key for i in rows.items]);self.assertEqual(self.decode(code),p);self.assertLessEqual(len(qr_matrix(code)),185)

    def test_actual_capacity_overflow_preserves_backup(self):
        from app.shopping_qr import encode_single, SingleQRCapacityError
        from app.shopping_export import _json,validate_export
        from app.shopping_models import ShoppingList,ShoppingListItem,RequirementKind
        from decimal import Decimal
        rows=ShoppingList(tuple(ShoppingListItem(hashlib.sha256(str(i).encode()).hexdigest(),'Ingrediente '+hashlib.sha256(('name'+str(i)).encode()).hexdigest(),RequirementKind.QUANTIFIED,Decimal('3.125'),'g') for i in range(120)))
        p=export_list(example_plan(days=30),rows,period_type='monthly');before=_json(p)
        with self.assertRaises(SingleQRCapacityError):encode_single(p,[i.key for i in rows.items])
        self.assertEqual(_json(p),before);self.assertEqual(validate_export(json.loads(before)),p);self.assertEqual(len(p['items']),120)
