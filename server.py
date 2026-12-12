#!/usr/bin/env python3
"""Backend for Direktori Layanan Gratis (Python standard library only)."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
from datetime import date
import json, os, sqlite3, threading, time, uuid, hmac, re

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get('DIRECTORY_DB', ROOT / 'data' / 'directory.sqlite3'))
ADMIN_KEY = os.environ.get('DIRECTORY_ADMIN_KEY', '')
MAX_BODY = 32_000
CATEGORIES = {'Kesehatan', 'Pendidikan', 'Pangan', 'Air', 'Komunitas', 'Lainnya'}
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
lock = threading.Lock()
rate = {}

def connect():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db

def initialize():
    with connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS services (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
          area TEXT NOT NULL, description TEXT NOT NULL, source TEXT NOT NULL,
          checked_at TEXT NOT NULL, eligibility TEXT NOT NULL DEFAULT '',
          hours TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL CHECK(status IN ('pending','verified','rejected')),
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reports (
          id TEXT PRIMARY KEY, service_id TEXT NOT NULL, reason TEXT NOT NULL,
          details TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'open',
          FOREIGN KEY(service_id) REFERENCES services(id)
        );
        CREATE INDEX IF NOT EXISTS idx_services_status ON services(status, category, area);
        CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status);
        ''')

def now(): return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
def clean(value, limit, required=False):
    if not isinstance(value, str): raise ValueError('Format data tidak valid.')
    value = value.strip()
    if required and not value: raise ValueError('Kolom wajib belum diisi.')
    if len(value) > limit: raise ValueError(f'Teks melebihi batas {limit} karakter.')
    return value

def valid_date(value):
    if not re.fullmatch(r'20\d\d-\d\d-\d\d', value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False

def valid_source(value):
    parsed = urlparse(value)
    return (parsed.scheme in ('http', 'https') and bool(parsed.hostname)
            and parsed.username is None and parsed.password is None)

def validate_service(data):
    if not isinstance(data, dict): raise ValueError('Format data tidak valid.')
    name = clean(data.get('name'), 100, True)
    category = clean(data.get('category'), 40, True)
    if category not in CATEGORIES: raise ValueError('Kategori tidak dikenal.')
    area = clean(data.get('area'), 120, True)
    description = clean(data.get('description', ''), 800)
    source = clean(data.get('source'), 500, True)
    if not valid_source(source):
        raise ValueError('Sumber harus berupa URL http/https yang valid tanpa kredensial tertanam.')
    checked = clean(data.get('checkedAt'), 10, True)
    if not valid_date(checked): raise ValueError('Tanggal pengecekan harus berformat YYYY-MM-DD.')
    eligibility = clean(data.get('eligibility', ''), 400)
    hours = clean(data.get('hours', ''), 200)
    contact = clean(data.get('contact', ''), 200)
    return dict(name=name, category=category, area=area, description=description,
                source=source, checked_at=checked, eligibility=eligibility,
                hours=hours, contact=contact)

def row_service(r):
    return { 'id':r['id'], 'name':r['name'], 'category':r['category'], 'area':r['area'],
      'description':r['description'], 'source':r['source'], 'checkedAt':r['checked_at'],
      'eligibility':r['eligibility'], 'hours':r['hours'], 'contact':r['contact'],
      'updatedAt':r['updated_at'] }

class Handler(BaseHTTPRequestHandler):
    server_version = 'DirectoryBackend/1.0'
    def log_message(self, fmt, *args): print(f'{self.address_string()} - {fmt % args}')
    def send_json(self, code, value):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(body)
    def body(self):
        try:
            length = int(self.headers.get('Content-Length','0'))
        except (TypeError, ValueError):
            raise ValueError('Ukuran permintaan tidak valid.')
        if length < 1 or length > MAX_BODY: raise ValueError('Ukuran permintaan tidak valid.')
        if self.headers.get_content_type() != 'application/json':
            raise ValueError('Permintaan harus menggunakan application/json.')
        try:
            return json.loads(self.rfile.read(length).decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError('JSON tidak valid.')
    def admin(self):
        key = self.headers.get('X-Admin-Key','')
        return bool(ADMIN_KEY) and hmac.compare_digest(key, ADMIN_KEY)
    def limited(self):
        ip = self.client_address[0]; t = time.monotonic()
        with lock:
            window = [v for v in rate.get(ip, []) if t-v < 60]
            if len(window) >= 20: rate[ip] = window; return True
            window.append(t); rate[ip] = window
        return False
    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/api/health': return self.send_json(200, {'ok':True,'database':'sqlite','adminConfigured':bool(ADMIN_KEY)})
        if path == '/api/services':
            with connect() as db:
                rows = db.execute("SELECT * FROM services WHERE status='verified' ORDER BY updated_at DESC").fetchall()
            return self.send_json(200, {'services':[row_service(r) for r in rows]})
        if path == '/api/admin/queue':
            if not self.admin(): return self.send_json(403, {'error':'Akses admin tidak tersedia.'})
            with connect() as db:
                services = [row_service(r) | {'createdAt':r['created_at']} for r in db.execute("SELECT * FROM services WHERE status='pending' ORDER BY created_at").fetchall()]
                reports = [dict(r) for r in db.execute("SELECT r.*, s.name AS service_name FROM reports r JOIN services s ON s.id=r.service_id WHERE r.status='open' ORDER BY r.created_at").fetchall()]
            return self.send_json(200, {'contributions':services,'reports':reports})
        if path == '/api/admin/backup':
            if not self.admin(): return self.send_json(403, {'error':'Akses admin tidak tersedia.'})
            with connect() as db:
                services = [dict(r) for r in db.execute('SELECT * FROM services ORDER BY created_at').fetchall()]
                reports = [dict(r) for r in db.execute('SELECT * FROM reports ORDER BY created_at').fetchall()]
            return self.send_json(200, {'format':'direktori-layanan-gratis-backup-v1','exportedAt':now(),'services':services,'reports':reports})
        return self.static(path)
    def static(self, path):
        if path == '/': path = '/index.html'
        safe = (ROOT / path.lstrip('/')).resolve()
        if ROOT.resolve() not in safe.parents or not safe.is_file(): return self.send_json(404, {'error':'Tidak ditemukan.'})
        mime = 'text/html; charset=utf-8' if safe.suffix == '.html' else 'text/plain; charset=utf-8'
        data = safe.read_bytes(); self.send_response(200); self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data))); self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if self.limited(): return self.send_json(429, {'error':'Terlalu banyak permintaan. Coba lagi sebentar.'})
            data = self.body()
            if not isinstance(data, dict): raise ValueError('Format data harus berupa objek JSON.')
            if path == '/api/contributions':
                item = validate_service(data); t=now(); sid=str(uuid.uuid4())
                with connect() as db:
                    db.execute("INSERT INTO services(id,name,category,area,description,source,checked_at,eligibility,hours,contact,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'pending',?,?)",
                      (sid,item['name'],item['category'],item['area'],item['description'],item['source'],item['checked_at'],item['eligibility'],item['hours'],item['contact'],t,t))
                return self.send_json(201, {'ok':True,'message':'Kiriman masuk antrean dan belum tampil sampai diverifikasi.','id':sid})
            if path == '/api/reports':
                sid=clean(data.get('serviceId'),64,True); reason=clean(data.get('reason'),80,True); details=clean(data.get('details',''),600)
                with connect() as db:
                    if not db.execute("SELECT 1 FROM services WHERE id=? AND status='verified'",(sid,)).fetchone(): return self.send_json(404, {'error':'Layanan tidak ditemukan.'})
                    db.execute("INSERT INTO reports(id,service_id,reason,details,created_at) VALUES(?,?,?,?,?)",(str(uuid.uuid4()),sid,reason,details,now()))
                return self.send_json(201, {'ok':True,'message':'Laporan diterima untuk ditinjau.'})
            if path == '/api/admin/decision':
                if not self.admin(): return self.send_json(403, {'error':'Akses admin tidak tersedia.'})
                sid=clean(data.get('id'),64,True); decision=data.get('decision')
                if decision not in ('verify','reject'): raise ValueError('Keputusan tidak valid.')
                t=now()
                with connect() as db:
                    cur=db.execute("UPDATE services SET status=?,updated_at=? WHERE id=? AND status='pending'",('verified' if decision=='verify' else 'rejected',t,sid))
                    if cur.rowcount != 1: return self.send_json(404, {'error':'Kiriman tidak ditemukan atau sudah diproses.'})
                return self.send_json(200, {'ok':True,'message':'Keputusan disimpan.'})
            if path == '/api/admin/report-decision':
                if not self.admin(): return self.send_json(403, {'error':'Akses admin tidak tersedia.'})
                rid=clean(data.get('id'),64,True); status=data.get('status')
                if status not in ('resolved','dismissed'): raise ValueError('Status laporan tidak valid.')
                with connect() as db:
                    cur=db.execute("UPDATE reports SET status=? WHERE id=? AND status='open'",(status,rid))
                    if cur.rowcount != 1: return self.send_json(404, {'error':'Laporan tidak ditemukan atau sudah diproses.'})
                return self.send_json(200, {'ok':True,'message':'Laporan diperbarui.'})
            return self.send_json(404, {'error':'Tidak ditemukan.'})
        except ValueError as e: return self.send_json(400, {'error':str(e) or 'Permintaan tidak valid.'})
        except sqlite3.Error: return self.send_json(500, {'error':'Penyimpanan mengalami masalah.'})

if __name__ == '__main__':
    initialize()
    host=os.environ.get('HOST','127.0.0.1'); port=int(os.environ.get('PORT','8000'))
    print(f'Direktori Layanan Gratis berjalan di http://{host}:{port} (database: {DB_PATH})')
    ThreadingHTTPServer((host,port),Handler).serve_forever()
