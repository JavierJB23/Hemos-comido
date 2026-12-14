"""FIX01 direct HTTP and optical protocol. No real personal data."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import base64, gzip, hashlib, json, unittest, time, random, copy, io
from contextlib import redirect_stderr, redirect_stdout
from app.mobile_snapshot import seal
from app.mobile_snapshot import parse_snapshot, MAX_BYTES
from app.mobile_snapshot_qr import Collector, encode_frames, session_code, CHUNK, MAX_FRAMES
from app.mobile_snapshot_transfer import SnapshotSession, PWA_ORIGIN
from app.shopping_export import _json
import qrcode

FIXTURE=Path(__file__).resolve().parents[1]/'TEST_DATA'/'block11'

def sample(mode='weekly'):return parse_snapshot((FIXTURE/f'{mode}.hcdata.json').read_bytes())

def synthetic_frames(raw):
    z=gzip.compress(raw,mtime=0);h=hashlib.sha256(z).hexdigest();s=base64.urlsafe_b64encode(z).decode().rstrip('=');parts=[s[i:i+CHUNK] for i in range(0,len(s),CHUNK)]
    return [f'HCD1:r:{h}:{i+1}:{len(parts)}:{x}' for i,x in enumerate(parts)]

class MobileTransportTests(unittest.TestCase):
    def test_roundtrip_three_periods_and_real_qr(self):
        for mode,slots in [('weekly',14),('biweekly',28),('monthly',60)]:
            with self.subTest(mode=mode):
                p=sample(mode);f=encode_frames(p);c=Collector();self.assertEqual(f,encode_frames(p));self.assertIsNone(c.add(f[-1]));self.assertIsNone(c.add(f[-1]));self.assertEqual(len(c.parts),1)
                for frame in reversed(f[:-1]):result=c.add(frame)
                self.assertEqual(result,p);self.assertEqual(len(result['plan']['slots']),slots);self.assertEqual(c.parts,{})
                for frame in f:
                    qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,border=4);qr.add_data(frame);qr.make(fit=True);self.assertLessEqual(qr.version,30)
    def test_missing_duplicate_conflict_foreign_and_bounds(self):
        frames=encode_frames(sample());c=Collector();self.assertIsNone(c.add(frames[0]));self.assertIsNone(c.add(frames[0]));self.assertEqual(len(c.parts),1)
        changed=frames[0][:-1]+('A' if frames[0][-1]!='A' else 'B')
        for f in (changed,encode_frames(sample('monthly'))[0],encode_frames(sample(),True)[0],frames[0].replace('HCD1','HCD9'),frames[0].replace(':1:',':0:',1),'X'*1000,'HCD1:r:'+('0'*64)+':1:257:'+('A'*900)):
            with self.assertRaises(ValueError):c.add(f)
        self.assertEqual(len(c.parts),1)
        # Valid, high-entropy note exceeds the optical ceiling; file remains valid.
        big=copy.deepcopy(sample());rng=random.Random(42);big['recipes'][0]['preparation']={'format':'plain','content':''.join(rng.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_',k=250000))};big=seal(big)
        self.assertEqual(parse_snapshot(_json(big)),big)
        with self.assertRaisesRegex(ValueError,'QR. Máximo'):encode_frames(big)
    def test_integrity_decompression_and_invalid_snapshot(self):
        frames=encode_frames(sample());c=Collector();changed=frames[-1][:-1]+('A' if frames[-1][-1]!='A' else 'B')
        # Alter a significant character rather than unused base64 padding bits.
        prefix,part=frames[-1].rsplit(':',1);changed=prefix+':'+('A' if part[0]!='A' else 'B')+part[1:]
        for f in frames[:-1]:c.add(f)
        with self.assertRaises(ValueError):c.add(changed)
        self.assertFalse(c.parts)
        for raw in (b'A'*(MAX_BYTES+1),b'{"bad":true}'):
            c=Collector()
            with self.assertRaises(ValueError):
                for f in synthetic_frames(raw):c.add(f)
    def test_session_envelope_private_and_distinct(self):
        raw=_json(sample());token='A'*43;sha=hashlib.sha256(raw).hexdigest()
        for host in ('10.1.2.3','172.31.0.1','192.168.1.8'):
            self.assertEqual(session_code(host,1234,token,raw),f'HCS1:r:{host}:1234:{token}:{sha}')
        self.assertTrue(session_code('192.168.1.8',1234,token,raw,True).startswith('HCS1:d:'))
        for host in ('127.0.0.1','8.8.8.8','172.32.0.1','localhost','192.168.01.2','http://192.168.1.2'):
            with self.assertRaises(ValueError):session_code(host,1234,token,raw)
        for port in (0,65536):
            with self.assertRaises(ValueError):session_code('10.0.0.1',port,token,raw)
    def test_direct_cors_concurrent_and_legacy(self):
        p=sample();s=SnapshotSession(p,host='127.0.0.1');url=s.start();self.addCleanup(s.close);direct=url+'direct';headers={'Origin':PWA_ORIGIN}
        with urlopen(Request(direct,method='OPTIONS',headers={**headers,'Access-Control-Request-Method':'GET','Access-Control-Request-Private-Network':'true'}),timeout=3) as r:
            self.assertEqual(r.status,204);self.assertEqual(r.headers['Access-Control-Allow-Origin'],PWA_ORIGIN);self.assertEqual(r.headers['Access-Control-Allow-Private-Network'],'true');self.assertEqual(r.headers['Access-Control-Allow-Methods'],'GET');self.assertIsNone(r.headers.get('Access-Control-Allow-Credentials'))
        def receive():
            with urlopen(Request(direct,headers=headers),timeout=3) as r:
                self.assertEqual(r.headers['Access-Control-Allow-Origin'],PWA_ORIGIN);self.assertEqual(r.headers['Cache-Control'],'no-store');return parse_snapshot(r.read())
        with ThreadPoolExecutor(max_workers=2) as pool:self.assertEqual(list(pool.map(lambda _:receive(),range(2))),[p,p])
        with urlopen(url+'data',timeout=3) as r:self.assertEqual(parse_snapshot(r.read()),p);self.assertIsNone(r.headers.get('Access-Control-Allow-Origin'))
        deadline=time.monotonic()+2
        while s.downloads<3 and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(s.downloads,3)
        logs=io.StringIO()
        with redirect_stderr(logs),redirect_stdout(logs):
            with urlopen(Request(direct,headers=headers),timeout=3) as r:r.read()
        self.assertNotIn(s.token,logs.getvalue());self.assertNotIn(direct,logs.getvalue());self.assertEqual(logs.getvalue(),'')
        demo=SnapshotSession(p,host='127.0.0.1',demo=True);self.addCleanup(demo.close);demo_url=demo.start()
        with urlopen(demo_url+'data',timeout=3) as r:self.assertIn('ENSAYO_',r.headers['Content-Disposition'])
        for req,code in [(Request(direct),403),(Request(direct,headers={'Origin':'https://evil.invalid'}),403),(Request(direct,headers={**headers,'Host':'evil.invalid'}),403),(Request(url.replace(s.token,'x')+'direct',headers=headers),403),(Request(direct+'?x=1',headers=headers),403),(Request(direct,method='POST',data=b'x',headers=headers),405),(Request(direct,method='OPTIONS',headers={**headers,'Access-Control-Request-Method':'POST'}),403),(Request(direct,method='OPTIONS',headers={**headers,'Access-Control-Request-Method':'GET','Access-Control-Request-Headers':'authorization'}),403)]:
            with self.assertRaises(HTTPError) as err:urlopen(req,timeout=3)
            self.assertEqual(err.exception.code,code)
    def test_direct_expiry_and_cancel(self):
        t=[0];s=SnapshotSession(sample(),host='127.0.0.1',clock=lambda:t[0]);url=s.start();self.addCleanup(s.close);t[0]=901
        with self.assertRaises(HTTPError) as err:urlopen(Request(url+'direct',headers={'Origin':PWA_ORIGIN}),timeout=2)
        self.assertEqual(err.exception.code,410);s.close();self.assertTrue(s.closed);self.assertEqual(s.remaining,0)
        with self.assertRaises(OSError):urlopen(Request(url+'direct',headers={'Origin':PWA_ORIGIN}),timeout=2)
