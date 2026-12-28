"""Authenticated encrypted peer transport, LAN only; never serves SQLite files.

A high-entropy invitation is a shared capability. Once the first authenticated
peer is accepted, its device identity is pinned. Each TCP exchange uses a fresh
server challenge, separate request/response AEAD contexts and random nonces.
UDP broadcasts are authenticated discovery hints, not authority to change data.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import socketserver
import struct
import threading
import time
import uuid
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from .unicode_names import valid_name
from .culinary import CATALOG_VERSION, CATALOG_SHA256

def catalog_token():
    return f"{CATALOG_VERSION}:{CATALOG_SHA256}"
from .peer_sync import SyncStore, canonical, valid_uuid, valid_hash, require, fields, MAX_BYTES, PROTOCOL

DISCOVERY_PORT=47872
TCP_PORT=47873
MAGIC=b'HC7SYNC8'
DOMAIN=b'HemosComido peer protocol v1\0'
MAX_REQUEST=2*1024*1024
SOCKET_TIMEOUT=3.0
PRESENCE_MAGIC=b"HC7PRES1"
PRESENCE_TIMEOUT=8.0

class IncompatiblePeer(ValueError):
    pass

def clean_name(value):
    require(valid_name(value,32),"Nombre de ordenador no válido")
    return value.strip()

def read_names(store):
    if not store.enabled():return "",""
    with store.transaction(False) as c:
        local=store._get(c,"display_name","")
        peer=store._get(c,"peer","")
        remote=store._get(c,"peer_name","") if peer and store._get(c,"peer_name_device","")==peer else ""
    return clean_name(local),clean_name(remote)

def save_name(store,value):
    value=clean_name(value)
    with store.transaction() as c:
        if store._get(c,"display_name","")!=value:store._set(c,"display_name",value)
    return value



@dataclass(frozen=True, repr=False)
class Pairing:
    house: str
    secret: bytes

    @classmethod
    def generate(cls):
        return cls(uuid.uuid4().hex,secrets.token_bytes(32))

    def code(self):
        return 'HC7-'+base64.urlsafe_b64encode(bytes.fromhex(self.house)+self.secret).decode('ascii')

    @classmethod
    def parse(cls,code):
        code=code.strip()
        require(code.startswith('HC7-') and len(code)==68,'Código de vinculación no válido')
        try: raw=base64.b64decode(code[4:],altchars=b'-_',validate=True)
        except (ValueError,TypeError): raise ValueError('Código de vinculación no válido') from None
        require(len(raw)==48,'Código de vinculación no válido')
        return cls(raw[:16].hex(),raw[16:])

    def key(self,purpose):
        # Independent derived keys, domain separated from other QR systems.
        return hmac.digest(self.secret,DOMAIN+bytes.fromhex(self.house)+purpose,'sha256')


def load_pairing(store):
    if not store.enabled(): return None
    with store.transaction(False) as c:
        require(store._get(c,'protocol')==str(PROTOCOL),'Versión de sincronización incompatible')
        code=store._get(c,'pairing')
    return Pairing.parse(code) if code else None


def set_pairing(store,pairing,*,creator=False,replace=False):
    store.activate(preserve_legacy=creator)
    with store.transaction() as c:
        old=store._get(c,'pairing')
        require(not old or replace,'Este ordenador ya está vinculado')
        # A previously synchronized data set must not silently join another home.
        previous=store._get(c,'house')
        require(previous is None or previous==pairing.house,'Este ordenador pertenece a otro hogar. Conservar su copia local y revisar antes de vincular.')
        store._set(c,'house',pairing.house);store._set(c,'pairing',pairing.code());store._set(c,'peer','');store._set(c,'peer_public','');store._set(c,'paused','0');store._set(c,'last_peer','');store._set(c,'peer_name','');store._set(c,'peer_name_device','')


def pause_pairing(store):
    # Keep every data record, revision and pairing credential; explicit pause is reversible.
    with store.transaction() as c: store._set(c,'paused','1')


def resume_pairing(store):
    with store.transaction() as c: store._set(c,'paused','0')


def is_paused(store):
    with store.transaction(False) as c: return store._get(c,'paused','0')=='1'


def local_address(ip):
    try:
        a=ipaddress.ip_address(ip)
        return a.version==4 and (a.is_loopback or a.is_link_local or any(a in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))
    except ValueError: return False


def read_exact(sock,count):
    # Absolute budget, not just an idle socket timeout, to bound slow clients.
    end=time.monotonic()+SOCKET_TIMEOUT+max(0,count/(1024*1024))*0.5
    buf=bytearray()
    while len(buf)<count:
        remaining=end-time.monotonic()
        if remaining<=0: raise TimeoutError('Tiempo de conexión agotado')
        sock.settimeout(min(SOCKET_TIMEOUT,remaining))
        data=sock.recv(min(count-len(buf),65536))
        if not data: raise ConnectionError('Conexión interrumpida')
        buf.extend(data)
    return bytes(buf)


def aad(pairing,challenge,direction):
    return DOMAIN+bytes.fromhex(pairing.house)+challenge+direction


def seal(pairing,challenge,direction,value):
    nonce=secrets.token_bytes(12)
    return nonce+AESGCM(pairing.key(b'transport')).encrypt(nonce,canonical(value),aad(pairing,challenge,direction))


def unseal(pairing,challenge,direction,data):
    require(len(data)>=28,'Mensaje cifrado incompleto')
    plain=AESGCM(pairing.key(b'transport')).decrypt(data[:12],data[12:],aad(pairing,challenge,direction))
    return json.loads(plain.decode('utf-8'))


def device_signer(store):
    with store.transaction() as c:
        raw=store._get(c,'device_private')
        if raw is None:
            key=Ed25519PrivateKey.generate();store._set(c,'device_private',key.private_bytes_raw().hex());return key
        require(valid_hash(raw),'Identidad local no válida')
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(raw))


def signed(pairing,key,challenge,direction,body):
    public=key.public_key().public_bytes_raw().hex()
    payload=dict(body,public=public)
    signature=key.sign(aad(pairing,challenge,direction)+canonical(payload)).hex()
    return dict(payload,signature=signature)


def verify_signed(pairing,challenge,direction,value):
    require(isinstance(value,dict) and 'signature' in value and 'public' in value,'Firma de dispositivo ausente')
    public=value['public'];sig=value['signature']
    require(valid_hash(public) and isinstance(sig,str) and len(sig)==128 and all(x in '0123456789abcdef' for x in sig),'Firma de dispositivo no válida')
    body={k:v for k,v in value.items() if k!='signature'}
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(bytes.fromhex(sig),aad(pairing,challenge,direction)+canonical(body))
    return body


def send_frame(sock,data,limit):
    require(len(data)<=limit,'Mensaje demasiado grande')
    sock.settimeout(SOCKET_TIMEOUT); sock.sendall(struct.pack('!I',len(data))+data)


def read_frame(sock,limit):
    size=struct.unpack('!I',read_exact(sock,4))[0]; require(28<=size<=limit,'Tamaño de mensaje no válido')
    return read_exact(sock,size)


class _Server(socketserver.TCPServer):
    allow_reuse_address=True
    request_queue_size=8
    def __init__(self,address,owner):
        self.owner=owner;super().__init__(address,_Handler)
    def verify_request(self,request,address): return local_address(address[0])
    def handle_error(self,request,address):
        # Deliberately omit packet contents, key, IP and recipe data.
        self.owner.logger.debug('Conexión local de sincronización rechazada o interrumpida')


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        o=self.server.owner;s=self.request
        s.settimeout(SOCKET_TIMEOUT)
        challenge=PRESENCE_MAGIC+secrets.token_bytes(24) if o.presence_capable else secrets.token_bytes(32);s.sendall(MAGIC+challenge+bytes.fromhex(CATALOG_SHA256))
        req=verify_signed(o.pairing,challenge,b'request',unseal(o.pairing,challenge,b'request',read_frame(s,MAX_REQUEST)))
        extended=o.presence_capable and 'name' in req
        fields(req,('device','target','have','port','public','catalog')+ (('name',) if extended else ()));require(valid_uuid(req['device']) and req['device']!=o.device)
        if req['catalog']!=catalog_token():raise IncompatiblePeer('Actualiza el otro ordenador para continuar sincronizando (catálogo incompatible)')
        name=clean_name(req['name']) if extended else None
        require(type(req['port']) is int and 1<=req['port']<=65535)
        require(req['target'] in ('',o.device),'El destinatario no coincide')
        o.store.authorize_peer(req['device'],req['public'])
        o.remember(req['device'],self.client_address[0],req['port'])
        o.store.capture()
        body=dict(device=o.device,bundle=o.store.bundle(req['have']),catalog=catalog_token())
        if extended:body['name']=o.local_name()
        value=signed(o.pairing,o.signer,challenge,b'response',body)
        send_frame(s,seal(o.pairing,challenge,b'response',value),MAX_BYTES+4096)
        o.authenticated_contact(req['device'],name)


class PeerEndpoint:
    def __init__(self,store:SyncStore,pairing:Pairing,logger=None,*,host='0.0.0.0',port=TCP_PORT,discovery=True,presence_capable=True):
        self.store=store; self.pairing=pairing; self.device=store.device(); self.signer=device_signer(store); self.logger=logger or logging.getLogger(__name__)
        self.host=host;self.port=port;self.discovery=discovery;self.server=None;self.thread=None;self.udp=None;self.discovery_thread=None
        self.stop_event=threading.Event();self.lock=threading.Lock();self._peers={}
        self.discovery_error=False
        self.presence_capable=presence_capable
        self._local_name,self._remote_name=read_names(store);self._last_contact=None
        self._name_lock=threading.Lock();self._network_available=True

    def local_name(self):
        with self.lock:return self._local_name

    def set_name(self,value):
        value=save_name(self.store,value)
        with self.lock:self._local_name=value

    def authenticated_contact(self,device,name):
        # Called only after signature, pinned identity and encrypted exchange succeeded.
        # Do not hold the presence-reader lock while waiting for SQLite.
        with self._name_lock:
            with self.lock:changed=name is not None and name!=self._remote_name
            if changed:
                with self.store.transaction() as c:
                    require(self.store._get(c,"peer","")==device,"Dispositivo no vinculado")
                    self.store._set(c,"peer_name",name);self.store._set(c,"peer_name_device",device)
            with self.lock:
                if changed:self._remote_name=name
                self._last_contact=time.monotonic();self._network_available=True

    def check_network(self):
        if self.host.startswith('127.'):return
        try:
            from .mobile_transfer import local_ipv4
            hint=local_ipv4()
        except Exception:hint=''
        with self.lock:self.local_hint=hint;self._network_available=bool(hint)

    def available(self):
        with self.lock:return self.server is not None and not self.stop_event.is_set() and self._network_available

    def presence(self,now=None):
        with self.lock:
            now=time.monotonic() if now is None else now
            return self._local_name,self._remote_name,bool(self.server is not None and not self.stop_event.is_set() and self._last_contact is not None and now-self._last_contact<PRESENCE_TIMEOUT)

    def start(self):
        if self.server is not None: return
        self.stop_event.clear()
        with self.lock:self._last_contact=None
        self.server=_Server((self.host,self.port),self);self.port=self.server.server_address[1]
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':0.1},name='hc-peer-tcp',daemon=True);self.thread.start()
        if self.discovery:
            try:
                self.udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);self.udp.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);self.udp.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
                self.udp.bind(('',DISCOVERY_PORT));self.udp.settimeout(0.35)
                self.discovery_thread=threading.Thread(target=self._discover,name='hc-peer-discovery',daemon=True);self.discovery_thread.start()
            except OSError:
                self.discovery_error=True
                if self.udp: self.udp.close();self.udp=None
                self.logger.warning('No se pudo iniciar el descubrimiento; se admite dirección local manual.')

    def advertisement(self):
        body=signed(self.pairing,self.signer,b'\0'*32,b'discovery',dict(house=self.pairing.house,device=self.device,port=self.port))
        return canonical(dict(body=body,mac=hmac.digest(self.pairing.key(b'discovery'),canonical(body),'sha256').hex()))

    def receive_advertisement(self,data,address):
        if len(data)>1024 or not local_address(address): return False
        try:
            packet=json.loads(data);fields(packet,('body','mac'));b=packet['body'];fields(b,('house','device','port','public','signature'))
            if b['house']!=self.pairing.house or b['device']==self.device or not valid_uuid(b['device']) or type(b['port']) is not int or not 1<=b['port']<=65535: return False
            expected=hmac.digest(self.pairing.key(b'discovery'),canonical(b),'sha256').hex()
            if not isinstance(packet['mac'],str) or not hmac.compare_digest(expected,packet['mac']): return False
            verify_signed(self.pairing,b'\0'*32,b'discovery',b)
            pinned=self.store.peer()
            if pinned and (b['device']!=pinned or b['public']!=self.store.peer_public()): return False
            with self.lock: self._peers[b['device']]=(address,b['port'],time.monotonic())
            return True
        except (ValueError,TypeError,KeyError,UnicodeError,InvalidSignature): return False

    def _discover(self):
        next_send=0
        while not self.stop_event.is_set():
            if time.monotonic()>=next_send:
                try: self.udp.sendto(self.advertisement(),('255.255.255.255',DISCOVERY_PORT))
                except OSError: pass
                next_send=time.monotonic()+2
            try:
                data,addr=self.udp.recvfrom(1025);self.receive_advertisement(data,addr[0])
            except socket.timeout: pass
            except OSError: break
            except Exception: self.logger.debug('Anuncio local descartado')

    def remember(self,device,ip,port):
        with self.lock: self._peers[device]=(ip,port,time.monotonic())
        value=json.dumps([device,ip,port])
        with self.store.transaction() as c:
            if self.store._get(c,'last_peer')!=value: self.store._set(c,'last_peer',value)

    def last_peer(self):
        with self.store.transaction(False) as c: raw=self.store._get(c,'last_peer','')
        if raw:
            d,ip,port=json.loads(raw); return d,ip,port
        return None

    def set_manual_address(self,ip):
        require(local_address(ip),'Dirección IPv4 privada no válida')
        value=json.dumps([self.store.peer(),ip,TCP_PORT])
        with self.store.transaction() as c: self.store._set(c,'last_peer',value)

    def candidate(self):
        with self.lock:
            fresh=[(t,d,ip,port) for d,(ip,port,t) in self._peers.items() if time.monotonic()-t<9]
        if not fresh:return None
        _,d,ip,port=max(fresh);return d,ip,port

    def pull(self,ip,port=TCP_PORT,target=''):
        require(local_address(ip) and type(port) is int and 1<=port<=65535,'Solo se admiten direcciones IPv4 locales')
        pinned=self.store.peer()
        if pinned and target: require(target==pinned,'Dispositivo distinto al vinculado')
        with socket.create_connection((ip,port),timeout=SOCKET_TIMEOUT) as s:
            hello=read_exact(s,len(MAGIC)+32)
            if hello.startswith((b'HC7SYNC1',b'HC7SYNC2',b'HC7SYNC3',b'HC7SYNC4',b'HC7SYNC5',b'HC7SYNC6',b'HC7SYNC7')):
                raise IncompatiblePeer('Actualiza el otro ordenador para continuar sincronizando (versiones incompatibles)')
            require(hello.startswith(MAGIC),'Servicio incompatible')
            challenge=hello[len(MAGIC):]
            if read_exact(s,32)!=bytes.fromhex(CATALOG_SHA256):
                raise IncompatiblePeer('Actualiza el otro ordenador para continuar sincronizando (catálogo incompatible)')
            extended=self.presence_capable and challenge.startswith(PRESENCE_MAGIC)
            body=dict(device=self.device,target=target or pinned,have=self.store.manifest(),port=self.port,catalog=catalog_token())
            if extended:body['name']=self.local_name()
            req=signed(self.pairing,self.signer,challenge,b'request',body)
            send_frame(s,seal(self.pairing,challenge,b'request',req),MAX_REQUEST)
            result=verify_signed(self.pairing,challenge,b'response',unseal(self.pairing,challenge,b'response',read_frame(s,MAX_BYTES+4096)))
            fields(result,('device','bundle','public','catalog')+(('name',) if extended else ()));d=result['device'];require(valid_uuid(d) and d!=self.device)
            if result['catalog']!=catalog_token():raise IncompatiblePeer('Actualiza el otro ordenador para continuar sincronizando (catálogo incompatible)')
            name=clean_name(result['name']) if extended else None
            fields(result['bundle'],('head','revisions'));require(valid_hash(result['bundle']['head']) and isinstance(result['bundle']['revisions'],list))
            require(not (target or pinned) or d==(target or pinned),'Dispositivo distinto al vinculado')
            self.store.authorize_peer(d,result['public'])
            self.remember(d,ip,port)
            self.authenticated_contact(d,name)
            return result['bundle']

    def close(self):
        self.stop_event.set()
        if self.udp:
            self.udp.close()
            if self.discovery_thread:self.discovery_thread.join(timeout=2)
            self.udp=None;self.discovery_thread=None
        if self.server:
            self.server.shutdown();self.server.server_close()
            if self.thread:self.thread.join()
            self.server=None;self.thread=None
