import unittest
import hashlib
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from app.recipe_extraction import identify_recipe, reviewed_recipe
from app.document_extraction import extract_text, _decode_ocr_stdout, ExtractionError
from app.resources import resource_path
from app.models import MealType

DATA = Path(__file__).resolve().parents[1] / 'TEST_DATA' / 'block04a'

def _ocr_environment():
    # The same executable/model selection as document_extraction for this test.
    bundled = resource_path('ocr/tesseract.exe')
    executable = str(bundled) if bundled.is_file() else shutil.which('tesseract')
    print('OCR_DIAG platform=' + ascii(sys.platform) + ' python=' + ascii(sys.version))
    if not executable:
        print('OCR_DIAG executable not found')
        return
    from PIL import __version__ as pillow_version
    print('OCR_DIAG pillow=' + ascii(pillow_version))
    args = [executable]
    if bundled.is_file():
        args += ['--tessdata-dir', str(bundled.parent / 'tessdata')]
    try:
        for flag in ('--version', '--list-langs'):
            r = subprocess.run(args + [flag], capture_output=True, timeout=15,
                               cwd=str(Path(executable).resolve().parent))
            if flag == '--version':
                print('OCR_DIAG version_bytes=' + ascii(r.stdout + r.stderr))
            else:
                output = (r.stdout + r.stderr).decode('utf-8', 'backslashreplace')
                # Windows bundled path is known; Linux Tesseract reports its path.
                match = re.search(r'"([^"\r\n]+)"', output)
                folder = bundled.parent / 'tessdata' if bundled.is_file() else Path(match.group(1)) if match else None
                for lang in ('spa', 'eng'):
                    model = folder / (lang + '.traineddata') if folder else None
                    if model and model.is_file():
                        print('OCR_DIAG model=' + lang + ' sha256=' + hashlib.sha256(model.read_bytes()).hexdigest())
                    else:
                        print('OCR_DIAG model=' + lang + ' hash unavailable')
    except (OSError, subprocess.SubprocessError) as exc:
        print('OCR_DIAG environment error=' + ascii(str(exc)))


def _describe(text):
    return ascii(text) + ' | ' + ' '.join(f'U+{ord(ch):04X}({unicodedata.name(ch, "UNKNOWN")})' for ch in text)


class OCRMarkerTests(unittest.TestCase):
    def draft(self, lines, source='captura.png'):
        return identify_recipe('Ensalada de prueba\n450 kcal\nCantidades para dos\n'+ '\n'.join(lines), source, MealType.COMIDA)

    def test_symbols_and_raw_preserved(self):
        lines=['• Pechuga de pollo: 300 gramos','· Calabacín: 2 unidades','- Tomate cherry: 150 gramos','* Garbanzos: 200 gramos']
        d=self.draft(lines)
        self.assertEqual([x.name for x in d.ingredients],['Pechuga de pollo','Calabacín','Tomate cherry','Garbanzos'])
        self.assertEqual([x.raw for x in d.ingredients],lines)
        self.assertEqual(d.kcal,'450'); self.assertEqual([x.quantity for x in d.ingredients],['300','2','150','200'])
        self.assertEqual([x.unit for x in d.ingredients],['g','unidad','g','g'])
        self.assertEqual([x.name for x in reviewed_recipe(d).ingredients],[x.name for x in d.ingredients])

    def test_isolated_ocr_e_and_o_with_list_evidence(self):
        d=self.draft(['e Pechuga de pollo: 300 gramos','e Calabacín: 2 unidades','o Tomate cherry: 150 gramos'])
        self.assertEqual([x.name for x in d.ingredients],['Pechuga de pollo','Calabacín','Tomate cherry'])

    def test_ambiguous_marker_and_non_ocr_preserved(self):
        self.assertEqual(self.draft(['o Tomate cherry: 150 g']).ingredients[0].name,'o Tomate cherry')
        self.assertEqual(self.draft(['e Pollo: 150 g'],'receta.txt').ingredients[0].name,'e Pollo')
        self.assertEqual(self.draft(['e Especie desconocida: 2 g']).ingredients[0].name,'e Especie desconocida')

    def test_legitimate_names_and_decimal(self):
        names=['Edamame','Espárragos verdes','Endivias','Aceite de oliva virgen extra','Pan sin-gluten']
        d=self.draft([n+': 0,5 kg' for n in names])
        self.assertEqual([x.name for x in d.ingredients],names)
        self.assertEqual([x.quantity for x in d.ingredients],['0.5']*5)

    def test_real_ocr_representative_bullet_image(self):
        p=DATA/'vinetas_ocr.png'
        _ocr_environment()
        print('OCR_DIAG fixture_sha256=' + hashlib.sha256(p.read_bytes()).hexdigest(), flush=True)
        raw=extract_text(p)
        print('OCR_DIAG raw=' + ascii(raw), flush=True)
        d=identify_recipe(raw,p.name,MealType.COMIDA)
        for i, x in enumerate(d.ingredients):
            print(f'OCR_DIAG ingredient {i} raw: ' + _describe(x.raw))
            print(f'OCR_DIAG ingredient {i} name: ' + _describe(x.name), flush=True)
        expected=['Pechuga de pollo','Calabacín','Tomate cherry','Garbanzos','Edamame','Espárragos verdes']
        self.assertEqual([x.name for x in d.ingredients],expected,
                         'OCR_DIAG names=' + ascii([x.name for x in d.ingredients]) + ' raw=' + ascii(raw))
        self.assertEqual([x.quantity for x in d.ingredients],['300','2','150','200','0.5','100'])
        self.assertEqual([x.unit for x in d.ingredients],['g','unidad','g','g','kg','g'])
        self.assertEqual(d.kcal,'450'); self.assertEqual(d.source_text,raw)
        self.assertEqual([x.raw for x in d.ingredients], [line.strip() for line in raw.splitlines() if any(name in line for name in expected)])

    def test_negative_sign_not_treated_as_bullet(self):
        self.assertEqual(self.draft(['-200 g Patata']).ingredients[0].quantity,'')


    def test_detached_unicode_symbol_clusters(self):
        # Representative possibilities, not claims about the Windows OCR output.
        for marker in ('»¢', '«»', '©', '°', '¨', '®', '■', '•+¢', '» ¢', '◆\ufe0f', '\ufffd\ufffd', '€', '●\u200b'):
            with self.subTest(marker=ascii(marker)):
                names=['Pechuga de pollo','Edamame','Queso','Ñame']
                lines=[marker+'\u00a0'+name+': 0,5 kg' for name in names]
                d=self.draft(lines)
                self.assertEqual([x.name for x in d.ingredients],names)
                self.assertEqual([x.raw for x in d.ingredients],lines)
                self.assertEqual([(x.quantity,x.unit) for x in d.ingredients],[('0.5','kg')]*4)
                self.assertEqual(d.kcal,'450')

    def test_protect_meaningful_or_ambiguous_characters(self):
        names=['Edamame','Espárragos verdes','Endivias','Aceite de oliva virgen extra','Queso','Ñame','Pan sin-gluten','Queso D.O.P.','(sin sal) Queso','Queso ® edición','Queso \ufffd especial','©Queso','o Queso','e Especie desconocida']
        # A detached ambiguous 'o' with no supporting list evidence stays intact.
        for name in names:
            with self.subTest(name=ascii(name)):
                self.assertEqual(self.draft([name+': 1,25 g']).ingredients[0].name,name)
        self.assertEqual(self.draft(['© Queso: 200 g'],'receta.txt').ingredients[0].name,'© Queso')

    def test_negative_quantities_including_unicode_spacing(self):
        for line in ('-200 g Patata','- 200 g Patata','−\u00a0200 g Patata','Patata: - 200 g','• Patata: −200 g','»¢ Patata: −\u00a0200 g'):
            with self.subTest(line=ascii(line)):
                d=self.draft([line]); self.assertEqual(d.ingredients[0].quantity,'')
                self.assertEqual(d.ingredients[0].raw,line)
                self.assertRaises(ValueError,reviewed_recipe,d)

    def test_joint_amounts_and_markers(self):
        raw='Ensalada\n450 kcal\nIngredientes individuales\nPollo: 150 g\nCantidades para dos\n»¢ Pollo: 300 g\n© Queso: 0,5 kg\nPreparación\nMezclar.'
        d=identify_recipe(raw,'captura.png',MealType.COMIDA)
        self.assertEqual([(x.name,x.quantity,x.unit) for x in d.ingredients],[('Pollo','300','g'),('Queso','0.5','kg')])
        self.assertEqual(d.kcal,'450'); self.assertEqual(d.source_text,raw)

    def test_utf8_decoder_preserves_unicode(self):
        raw='»¢ Pechuga de pollo\nCalabacín\nÑame\nEspárragos\n\ufffd Edamame\n'
        self.assertEqual(_decode_ocr_stdout(raw.encode('utf-8')),raw)
        self.assertEqual(_decode_ocr_stdout(b'\xef\xbb\xbf'+raw.encode('utf-8')),raw)

    def test_utf8_decoder_reports_invalid_bytes_without_replacement(self):
        with self.assertRaises(ExtractionError) as caught:
            _decode_ocr_stdout(b'\xbb Pechuga de pollo')
        self.assertIn('offset=0',str(caught.exception))
        self.assertIn('bytes_hex=bb 20 50',str(caught.exception))
