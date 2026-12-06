/* Penghubung aplikasi ke server sendiri (pengganti fitur penyimpanan claude.ai).
   Menyediakan window.claude.use('db' | 'user' | 'downloads') + layar login. */
(function () {
  'use strict';
  window.TOKO_SERVER = true;
  const H = { 'X-Requested-With': 'toko' };
  async function api(method, path, body) {
    const opt = { method, headers: { ...H }, credentials: 'same-origin' };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(path, opt); } catch (e) { const er = new Error('Tidak bisa terhubung ke server. Cek internet.'); er.code = 'unavailable'; throw er; }
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && !path.startsWith('/api/login')) { location.reload(); }
    if (!res.ok) { const er = new Error(data.error || 'Terjadi kesalahan'); er.code = data.code || (res.status >= 500 ? 'unavailable' : 'invalid_argument'); throw er; }
    return data;
  }
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // ---------------- login
  let me = null;
  const ready = (async () => {
    const st = await api('GET', '/api/status');
    if (st.user) { me = st.user; return; }
    await new Promise((resolve) => {
      const box = document.createElement('div');
      box.className = 'auth-wrap';
      const setup = st.perlu_setup;
      box.innerHTML = `<div class="auth-box"><div class="auth-head"><span class="logo"></span><b>Toko Ayam Potong</b></div><div class="card">
        ${setup ? `<h2 style="margin:0 0 4px">Selamat datang</h2><p class="small muted">Buat akun pemilik dulu. Akun kasir bisa ditambah nanti.</p>
          <form><label>Nama toko<input name="nama_toko" value="Toko Ayam Potong" required></label><label>Nama Anda<input name="nama" required></label>
          <label>Username<input name="username" autocapitalize="none" placeholder="contoh: pemilik" required></label>
          <label>Password (min. 6)<input name="password" type="password" minlength="6" required></label>
          <label>Ulangi password<input name="password2" type="password" minlength="6" required></label>
          <p class="err small" style="color:var(--bad)"></p><button class="btn primary big" type="submit">Buat akun & mulai</button></form>`
        : `<h2 style="margin:0 0 4px">Masuk</h2><p class="small muted">Masukkan username dan password.</p>
          <form><label>Username<input name="username" autocapitalize="none" autocomplete="username" required></label>
          <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
          <p class="err small" style="color:var(--bad)"></p><button class="btn primary big" type="submit">Masuk</button></form>`}
      </div></div>`;
      document.body.appendChild(box);
      document.body.classList.add('perlu-login');
      const f = box.querySelector('form');
      f.addEventListener('submit', async (e) => {
        e.preventDefault();
        const d = Object.fromEntries(new FormData(f));
        const err = f.querySelector('.err'), btn = f.querySelector('button');
        err.textContent = ''; btn.disabled = true;
        try {
          if (setup) { if (d.password !== d.password2) throw new Error('Password tidak sama'); await api('POST', '/api/setup', d); }
          else await api('POST', '/api/login', d);
          me = (await api('GET', '/api/status')).user;
          box.remove(); document.body.classList.remove('perlu-login');
          resolve();
        } catch (x) { err.textContent = x.message; } finally { btn.disabled = false; }
      });
      f.querySelector('input').focus();
    });
  })();

  // ---------------- penyimpanan
  const subs = new Set();
  let seq = -1, timer = null;
  async function poll() {
    clearTimeout(timer);
    try {
      const r = await api('GET', '/api/db/seq');
      if (r.seq !== seq) { seq = r.seq; await Promise.all([...subs].map((s) => s.refresh().catch(() => {}))); }
    } catch (e) { /* coba lagi nanti */ }
    timer = setTimeout(poll, document.hidden ? 15000 : 3000);
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
  const meta = { fromCache: false, hasPendingWrites: false };
  const enc = encodeURIComponent;
  const randId = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

  function docRef(path) {
    const ref = {
      id: path.split('/').pop(), path,
      async get() { const r = await api('GET', '/api/db/doc?path=' + enc(path)); return { id: ref.id, exists: r.exists, data: () => (r.exists ? r.data : undefined), metadata: meta }; },
      async set(data) { await api('POST', '/api/db/set', { path, data }); poll(); },
      async update(data) { await api('POST', '/api/db/set', { path, data, mode: 'update' }); poll(); },
      async delete() { await api('POST', '/api/db/delete', { path }); poll(); },
      async acquire(o) { return api('POST', '/api/db/acquire', { path, holder: o.holder, ttlMs: o.ttlMs }); },
      onSnapshot(next, error) {
        const s = { refresh: async () => { try { next(await ref.get()); } catch (e) { error && error(e); } } };
        subs.add(s); s.refresh(); if (!timer) poll();
        return () => subs.delete(s);
      },
      collection(c) { return collRef(path + '/' + c); },
    };
    return ref;
  }
  function collRef(path) {
    const ref = {
      path,
      doc(id) { return docRef(path + '/' + (id || randId())); },
      async add(data) { const d = ref.doc(); await d.set(data); return d; },
      where() { return ref; }, orderBy() { return ref; }, limit() { return ref; },
      async get() {
        const list = await api('GET', '/api/db/coll?path=' + enc(path));
        const docs = list.map((x) => ({ id: x.id, exists: true, data: () => x.data, metadata: meta }));
        return { docs, size: docs.length, empty: !docs.length, docChanges: () => [], metadata: meta };
      },
      onSnapshot(next, error) {
        const s = { refresh: async () => { try { next(await ref.get()); } catch (e) { error && error(e); } } };
        subs.add(s); s.refresh(); if (!timer) poll();
        return () => subs.delete(s);
      },
    };
    return ref;
  }
  const db = { doc: docRef, collection: collRef };

  // ---------------- pengguna
  let names = null;
  const user = {
    async id() { return String(me.id); },
    async isOwner() { return me.role === 'pemilik'; },
    async canEdit() { return me.role === 'pemilik'; },
    async can() { return true; },
    async me() { return { id: String(me.id), name: me.nama }; },
    async profiles(ids) {
      if (!names || ids.some((i) => !(i in names))) names = await api('GET', '/api/users/nama').catch(() => names || {});
      const o = {}; ids.forEach((i) => (o[i] = { id: i, name: names[i] || '' })); return o;
    },
  };

  // ---------------- download
  const downloads = {
    async save({ filename, data }) {
      const blob = data instanceof Blob ? data : new Blob([data]);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      return { status: 'saved' };
    },
  };

  window.claude = { use: async (n) => { await ready; return { db, user, downloads }[n] || null; } };
  window.tokoServer = {
    api, esc,
    me: () => me,
    async logout() { await api('POST', '/api/logout'); location.hash = ''; location.reload(); },
    async gantiPassword(lama, baru) { return api('POST', '/api/ganti-password', { lama, baru }); },
    users: () => api('GET', '/api/users'),
    addUser: (d) => api('POST', '/api/users', d),
    editUser: (d) => api('PUT', '/api/users', d),
    importBackup: (backup) => api('POST', '/api/db/import', { backup }),
  };
})();
