#!/usr/bin/env python3
"""
Toko Ayam Potong — versi server (untuk VPS, mis. Biznet Gio NEO Lite)
=====================================================================
Hanya butuh Python 3.9+ bawaan (tanpa instal library apa pun).
Tampilan aplikasinya sama dengan versi di claude.ai; datanya disimpan
di file SQLite: data/toko.db

Jalankan:   python3 server.py
Buka:       http://localhost:8000

Pengaturan (environment variable):
  PORT=8000            port
  HOST=127.0.0.1       alamat (pakai 0.0.0.0 kalau tanpa nginx)
  DB_PATH=data/toko.db lokasi database
  COOKIE_SECURE=1      isi 1 kalau sudah https
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "data", "toko.db"))
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "127.0.0.1")
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
COOKIE = "toko_sesi"
SESSION_DAYS = 60
MAX_DOC = 256 * 1024

SEG_RE = re.compile(r"^[A-Za-z0-9_\-.~:@+]{1,200}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  nama TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('pemilik','kasir')),
  aktif INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS docs (
  path TEXT PRIMARY KEY,
  coll TEXT NOT NULL,
  data TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  seq INTEGER NOT NULL,
  updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_docs_coll ON docs(coll);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""

_lock = threading.Lock()
_leases = {}  # path -> (holder, expires)
_attempts = {}


def db():
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = db()
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    c.execute("INSERT OR IGNORE INTO meta(k,v) VALUES ('seq','0')")
    c.commit()
    c.close()


class ApiError(Exception):
    def __init__(self, msg, status=400, code="invalid_argument"):
        super().__init__(msg)
        self.msg, self.status, self.code = msg, status, code


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex(), salt


def check_pw(pw, h, salt):
    return hmac.compare_digest(hash_pw(pw, salt)[0], h)


def check_path(path, even):
    segs = str(path or "").split("/")
    if not path or len(segs) > 16 or any(not SEG_RE.match(s) or s in (".", "..") for s in segs):
        raise ApiError("Path tidak valid")
    if (len(segs) % 2 == 0) != even:
        raise ApiError("Path tidak valid (jumlah segmen)")
    return path


def next_seq(c):
    v = int(c.execute("SELECT v FROM meta WHERE k='seq'").fetchone()[0]) + 1
    c.execute("UPDATE meta SET v=? WHERE k='seq'", (str(v),))
    return v


def write_doc(c, path, data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode()) > MAX_DOC:
        raise ApiError("Dokumen terlalu besar")
    seq = next_seq(c)
    coll = path.rsplit("/", 1)[0]
    c.execute(
        """INSERT INTO docs(path,coll,data,version,seq,updated_at) VALUES (?,?,?,1,?,?)
           ON CONFLICT(path) DO UPDATE SET data=excluded.data, version=docs.version+1,
           seq=excluded.seq, updated_at=excluded.updated_at""",
        (path, coll, raw, seq, time.time()),
    )


def deep_merge(a, b):
    out = dict(a)
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------- routes
ROUTES = []


def route(method, path, auth="any"):
    def deco(fn):
        ROUTES.append((method, path, auth, fn))
        return fn
    return deco


@route("GET", "/api/status", auth=None)
def r_status(r):
    n = r.c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return {"perlu_setup": n == 0, "user": r.user}


def _new_user(r, role, login=False):
    b = r.body
    username = str(b.get("username") or "").strip().lower()[:40]
    nama = str(b.get("nama") or "").strip()[:60] or username
    pw = str(b.get("password") or "")
    if not re.match(r"^[a-z0-9_.]{3,40}$", username):
        raise ApiError("Username minimal 3 huruf/angka, tanpa spasi")
    if len(pw) < 6:
        raise ApiError("Password minimal 6 karakter")
    h, s = hash_pw(pw)
    try:
        cur = r.c.execute("INSERT INTO users(username,nama,password_hash,salt,role) VALUES (?,?,?,?,?)", (username, nama, h, s, role))
    except sqlite3.IntegrityError:
        raise ApiError("Username sudah dipakai")
    r.c.commit()
    res = {"ok": True, "id": cur.lastrowid}
    if login:
        res["_session"] = cur.lastrowid
    return res


@route("POST", "/api/setup", auth=None)
def r_setup(r):
    with _lock:
        if r.c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            raise ApiError("Akun pemilik sudah ada", 403)
        res = _new_user(r, "pemilik", login=True)
        toko = str(r.body.get("nama_toko") or "").strip()[:80]
        if toko:
            write_doc(r.c, "pengaturan/toko", {"nama_toko": toko, "alamat_toko": "", "telepon_toko": ""})
            r.c.commit()
        return res


@route("POST", "/api/login", auth=None)
def r_login(r):
    u = str(r.body.get("username") or "").strip().lower()
    now = time.time()
    tries = [t for t in _attempts.get(u, []) if now - t < 600]
    if len(tries) >= 8:
        raise ApiError("Terlalu banyak percobaan. Coba lagi 10 menit lagi.", 429)
    row = r.c.execute("SELECT * FROM users WHERE username=? AND aktif=1", (u,)).fetchone()
    if not row or not check_pw(str(r.body.get("password") or ""), row["password_hash"], row["salt"]):
        tries.append(now)
        _attempts[u] = tries
        raise ApiError("Username atau password salah", 401)
    _attempts.pop(u, None)
    return {"ok": True, "_session": row["id"]}


@route("POST", "/api/logout")
def r_logout(r):
    return {"ok": True, "_logout": True}


@route("POST", "/api/ganti-password")
def r_pw(r):
    row = r.c.execute("SELECT * FROM users WHERE id=?", (r.user["id"],)).fetchone()
    if not check_pw(str(r.body.get("lama") or ""), row["password_hash"], row["salt"]):
        raise ApiError("Password lama salah")
    baru = str(r.body.get("baru") or "")
    if len(baru) < 6:
        raise ApiError("Password baru minimal 6 karakter")
    h, s = hash_pw(baru)
    r.c.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?", (h, s, row["id"]))
    r.c.commit()
    return {"ok": True}


@route("GET", "/api/users/nama")
def r_names(r):
    return {str(x["id"]): x["nama"] for x in r.c.execute("SELECT id,nama FROM users")}


@route("GET", "/api/users", auth="pemilik")
def r_users(r):
    return [dict(x) for x in r.c.execute("SELECT id,username,nama,role,aktif FROM users ORDER BY id")]


@route("POST", "/api/users", auth="pemilik")
def r_user_add(r):
    if r.body.get("role") not in ("pemilik", "kasir"):
        raise ApiError("Peran tidak valid")
    return _new_user(r, r.body["role"])


@route("PUT", "/api/users", auth="pemilik")
def r_user_edit(r):
    b = r.body
    uid = int(b.get("id") or 0)
    if not r.c.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
        raise ApiError("Pengguna tidak ditemukan", 404)
    if uid == r.user["id"] and (b.get("aktif") == 0 or b.get("role") == "kasir"):
        raise ApiError("Tidak bisa menonaktifkan / menurunkan peran akun sendiri")
    if b.get("nama"):
        r.c.execute("UPDATE users SET nama=? WHERE id=?", (str(b["nama"])[:60], uid))
    if b.get("role") in ("pemilik", "kasir"):
        r.c.execute("UPDATE users SET role=? WHERE id=?", (b["role"], uid))
    if "aktif" in b:
        r.c.execute("UPDATE users SET aktif=? WHERE id=?", (1 if b["aktif"] else 0, uid))
        if not b["aktif"]:
            r.c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    if b.get("password"):
        if len(b["password"]) < 6:
            raise ApiError("Password minimal 6 karakter")
        h, s = hash_pw(b["password"])
        r.c.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?", (h, s, uid))
        r.c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    r.c.commit()
    return {"ok": True}


# ----- penyimpanan dokumen (meniru penyimpanan aplikasi claude.ai)
@route("GET", "/api/db/seq")
def r_seq(r):
    return {"seq": int(r.c.execute("SELECT v FROM meta WHERE k='seq'").fetchone()[0])}


@route("GET", "/api/db/doc")
def r_doc_get(r):
    path = check_path(r.q("path"), True)
    row = r.c.execute("SELECT data, version FROM docs WHERE path=?", (path,)).fetchone()
    return {"exists": bool(row), "data": json.loads(row["data"]) if row else None, "version": row["version"] if row else 0}


@route("GET", "/api/db/coll")
def r_coll(r):
    coll = check_path(r.q("path"), False)
    return [{"id": x["path"].rsplit("/", 1)[1], "data": json.loads(x["data"])}
            for x in r.c.execute("SELECT path, data FROM docs WHERE coll=? ORDER BY path", (coll,))]


@route("POST", "/api/db/set")
def r_set(r):
    path = check_path(r.body.get("path"), True)
    data = r.body.get("data")
    mode = r.body.get("mode", "set")
    if not isinstance(data, dict):
        raise ApiError("Data harus berupa objek")
    with _lock:
        if mode == "update":
            row = r.c.execute("SELECT data FROM docs WHERE path=?", (path,)).fetchone()
            if not row:
                raise ApiError("Dokumen belum ada")
            data = deep_merge(json.loads(row["data"]), data)
        write_doc(r.c, path, data)
        r.c.commit()
    return {"ok": True}


@route("POST", "/api/db/delete")
def r_del(r):
    path = check_path(r.body.get("path"), True)
    with _lock:
        if r.c.execute("DELETE FROM docs WHERE path=?", (path,)).rowcount:
            next_seq(r.c)
        r.c.commit()
    return {"ok": True}


@route("POST", "/api/db/acquire")
def r_acquire(r):
    path = check_path(r.body.get("path"), True)
    holder = str(r.body.get("holder") or "")[:200]
    ttl = min(max(int(r.body.get("ttlMs") or 30000), 1000), 600000) / 1000
    now = time.time()
    with _lock:
        cur = _leases.get(path)
        if cur and cur[1] > now and cur[0] != holder:
            return {"acquired": False}
        _leases[path] = (holder, now + ttl)
        return {"acquired": True, "holder": holder}


@route("POST", "/api/db/import", auth="pemilik")
def r_import(r):
    """Pulihkan dari file backup (.json) yang diunduh dari aplikasi claude.ai / server."""
    b = r.body.get("backup")
    if not isinstance(b, dict) or not isinstance(b.get("hari"), dict):
        raise ApiError("File backup tidak dikenali")
    n = 0
    with _lock:
        for x in b.get("barang") or []:
            if isinstance(x, dict) and x.get("id"):
                d = {k: v for k, v in x.items() if k != "id"}
                write_doc(r.c, check_path("barang/" + str(x["id"]), True), d); n += 1
        for x in b.get("customer") or []:
            if isinstance(x, dict) and x.get("id"):
                d = {k: v for k, v in x.items() if k != "id"}
                write_doc(r.c, check_path("customer/" + str(x["id"]), True), d); n += 1
        for day, d in b["hari"].items():
            if isinstance(d, dict) and re.match(r"^\d{4}-\d{2}-\d{2}$", day):
                write_doc(r.c, "hari/" + day, d); n += 1
        if isinstance(b.get("toko"), dict):
            write_doc(r.c, "pengaturan/toko", b["toko"]); n += 1
        r.c.commit()
    return {"ok": True, "dokumen": n}


# ---------------------------------------------------------------- http
class Req:
    def __init__(self, c, user, body, query):
        self.c, self.user, self.body, self.query = c, user, body or {}, query

    def q(self, k):
        v = self.query.get(k)
        return v[0] if v else None


class H(BaseHTTPRequestHandler):
    server_version = "TokoAyam/2"

    def log_message(self, *a):
        if os.environ.get("QUIET") != "1":
            super().log_message(*a)

    def send(self, status, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def cookie(self, tok, age):
        s = f"{COOKIE}={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}"
        return s + ("; Secure" if COOKIE_SECURE else "")

    def api(self, method):
        url = urlparse(self.path)
        for m, p, auth, fn in ROUTES:
            if m == method and p == url.path:
                break
        else:
            return self.send(404, {"error": "Tidak ditemukan"})
        c = db()
        try:
            tok = self.token()
            user = None
            if tok:
                row = c.execute(
                    "SELECT u.id,u.username,u.nama,u.role FROM sessions s JOIN users u ON u.id=s.user_id "
                    "WHERE s.token=? AND s.expires_at>? AND u.aktif=1", (tok, time.time())).fetchone()
                user = dict(row) if row else None
            if auth and not user:
                return self.send(401, {"error": "Silakan login dulu"})
            if auth == "pemilik" and user["role"] != "pemilik":
                return self.send(403, {"error": "Hanya pemilik"})
            body = None
            if method == "POST" or method == "PUT":
                if self.headers.get("X-Requested-With") != "toko":
                    return self.send(403, {"error": "Request ditolak"})
                n = int(self.headers.get("Content-Length") or 0)
                if n > 50_000_000:
                    return self.send(413, {"error": "Terlalu besar"})
                raw = self.rfile.read(n) if n else b""
                if raw:
                    try:
                        body = json.loads(raw)
                    except ValueError:
                        return self.send(400, {"error": "JSON tidak valid"})
                    if not isinstance(body, dict):
                        return self.send(400, {"error": "JSON tidak valid"})
            res = fn(Req(c, user, body, parse_qs(url.query)))
            headers = {"Cache-Control": "no-store"}
            if isinstance(res, dict) and "_session" in res:
                t = secrets.token_urlsafe(32)
                c.execute("DELETE FROM sessions WHERE expires_at<?", (time.time(),))
                c.execute("INSERT INTO sessions VALUES (?,?,?)", (t, res.pop("_session"), time.time() + SESSION_DAYS * 86400))
                c.commit()
                headers["Set-Cookie"] = self.cookie(t, SESSION_DAYS * 86400)
            if isinstance(res, dict) and res.pop("_logout", False):
                if tok:
                    c.execute("DELETE FROM sessions WHERE token=?", (tok,))
                    c.commit()
                headers["Set-Cookie"] = self.cookie("", 0)
            return self.send(200, res, headers=headers)
        except ApiError as e:
            c.rollback()
            return self.send(e.status, {"error": e.msg, "code": e.code})
        except Exception as e:  # noqa
            c.rollback()
            import traceback
            traceback.print_exc()
            return self.send(500, {"error": "Kesalahan server: " + str(e)})
        finally:
            c.close()

    def static(self):
        path = urlparse(self.path).path
        if path in ("/", "") or not os.path.splitext(path)[1]:
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not full.startswith(STATIC) or not os.path.isfile(full):
            return self.send(404, "Tidak ditemukan", "text/plain; charset=utf-8")
        ext = os.path.splitext(full)[1]
        ctype = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json",
                 ".png": "image/png"}.get(ext, "application/octet-stream")
        with open(full, "rb") as f:
            self.send(200, f.read(), ctype, {"Cache-Control": "no-cache"})

    def do_GET(self):
        return self.api("GET") if self.path.startswith("/api/") else self.static()

    def do_HEAD(self):
        return self.do_GET()

    def do_POST(self):
        return self.api("POST")

    def do_PUT(self):
        return self.api("PUT")


def main():
    init_db()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    print(f"Toko Ayam berjalan di http://{HOST}:{PORT}  (database: {DB_PATH})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
