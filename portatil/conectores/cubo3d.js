/*motor:cubo3d*/
/* Cubo3D: motor do cubo de Rubik 3x3 (CSS 3D, sem bibliotecas). Uso:
   const cubo = new Cubo3D(document.getElementById('cubo'), { aoMudar(c, mov) {}, aoResolver(c) {} });
   Arrastar um autocolante roda a camada; arrastar fora do cubo roda a vista. */
class Cubo3D {
  static CORES = { U: '#ffffff', D: '#ffd500', F: '#009b48', B: '#0046ad', R: '#b71234', L: '#ff5800' };
  static NORMAIS = { U: [0, -1, 0], D: [0, 1, 0], F: [0, 0, 1], B: [0, 0, -1], R: [1, 0, 0], L: [-1, 0, 0] };
  /* letra -> [eixo, camadas, sentido]; x para a direita, y para baixo, z para quem ve */
  static MOVS = {
    R: [0, [1], 1], L: [0, [-1], -1], M: [0, [0], -1], x: [0, [-1, 0, 1], 1], D: [1, [1], 1], U: [1, [-1], -1], E: [1, [0], 1], y: [1, [-1, 0, 1], -1],
    F: [2, [1], 1], B: [2, [-1], -1], S: [2, [0], 1], z: [2, [-1, 0, 1], 1]
  };
  constructor(el, op = {}) {
    this.el = el; this.op = op; this.rx = -28; this.ry = -35; this.historia = []; this.jogadas = 0;
    this.fila = Promise.resolve(); this.ocupado = 0; this.baralhado = false; this.bloqueado = false;
    this.cores = Object.assign({}, Cubo3D.CORES, op.cores);
    el.style.touchAction = 'none'; el.style.userSelect = 'none'; el.style.position = el.style.position || 'relative';
    this.cena = document.createElement('div');
    this.cena.style.cssText = 'position:absolute;left:50%;top:50%;width:0;height:0;transform-style:preserve-3d';
    el.style.perspective = 'none'; el.appendChild(this.cena);
    this._criar(); this.ajustar();
    if (window.ResizeObserver) new ResizeObserver(() => this.ajustar()).observe(el);
    el.addEventListener('pointerdown', e => this._baixo(e)); el.addEventListener('pointermove', e => this._move(e));
    el.addEventListener('pointerup', e => this._cima(e)); el.addEventListener('pointercancel', e => this._cima(e));
  }
  /* ---------- modelo: posicao e orientacao de cada peca, sempre em numeros inteiros ---------- */
  static _rot(eixo, k) {
    const c = [1, 0, -1, 0][((k % 4) + 4) % 4], s = [0, 1, 0, -1][((k % 4) + 4) % 4];
    return eixo === 0 ? [[1, 0, 0], [0, c, -s], [0, s, c]] : eixo === 1 ? [[c, 0, s], [0, 1, 0], [-s, 0, c]] : [[c, -s, 0], [s, c, 0], [0, 0, 1]];
  }
  static _mv(m, v) { return m.map(l => l[0] * v[0] + l[1] * v[1] + l[2] * v[2] + 0); }
  static _mm(a, b) { return a.map(l => [0, 1, 2].map(j => l[0] * b[0][j] + l[1] * b[1][j] + l[2] * b[2][j] + 0)); }
  _criar() {
    this.cena.textContent = ''; this.pecas = [];
    for (let x = -1; x <= 1; x++) for (let y = -1; y <= 1; y++) for (let z = -1; z <= 1; z++) {
      if (!x && !y && !z) continue;
      const d = document.createElement('div'); d.style.cssText = 'position:absolute;transform-style:preserve-3d';
      const pc = { p: [x, y, z], m: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], el: d, faces: [] };
      for (const f in Cubo3D.NORMAIS) {
        const n = Cubo3D.NORMAIS[f], fora = n[0] * x + n[1] * y + n[2] * z === 1;
        const e = document.createElement('div'); e.style.cssText = 'position:absolute;background:#111;backface-visibility:hidden;box-sizing:border-box';
        if (fora) {
          const s = document.createElement('div');
          s.style.cssText = `position:absolute;inset:5%;border-radius:14%;background:${this.cores[f]};box-shadow:inset 0 0 12px rgba(0,0,0,.25)`;
          e.appendChild(s); e._cubo = { pc, n };
        }
        d.appendChild(e); pc.faces.push({ f, n, fora, el: e });
      }
      this.cena.appendChild(d); this.pecas.push(pc);
    }
  }
  ajustar() {
    const lado = Math.min(this.el.clientWidth, this.el.clientHeight) || 320, t = this.t = Math.max(16, Math.floor(lado / 5.4));
    const g = { U: 'rotateX(90deg)', D: 'rotateX(-90deg)', F: '', B: 'rotateY(180deg)', R: 'rotateY(90deg)', L: 'rotateY(-90deg)' };
    for (const pc of this.pecas) for (const f of pc.faces) Object.assign(f.el.style, { width: t + 'px', height: t + 'px', left: -t / 2 + 'px', top: -t / 2 + 'px', transform: `${g[f.f]} translateZ(${t / 2}px)` });
    this.desenhar();
  }
  desenhar(eixo = -1, camadas = [], graus = 0) {
    this.cena.style.transform = `rotateX(${this.rx}deg) rotateY(${this.ry}deg)`;
    for (const { p, m, el } of this.pecas) {
      const r = eixo >= 0 && camadas.includes(p[eixo]) ? `rotate${'XYZ'[eixo]}(${graus}deg) ` : '', t = this.t;
      el.style.transform = `${r}matrix3d(${m[0][0]},${m[1][0]},${m[2][0]},0,${m[0][1]},${m[1][1]},${m[2][1]},0,${m[0][2]},${m[1][2]},${m[2][2]},0,${p[0] * t},${p[1] * t},${p[2] * t},1)`;
    }
  }
  _aplicar(eixo, camadas, k) {
    const r = Cubo3D._rot(eixo, k);
    for (const pc of this.pecas) if (camadas.includes(pc.p[eixo])) { pc.p = Cubo3D._mv(r, pc.p); pc.m = Cubo3D._mm(r, pc.m); }
  }
  /* cor (letra) de cada autocolante, pela face onde esta agora: {U:[...9], ...} */
  estado() {
    const o = { U: [], D: [], F: [], B: [], R: [], L: [] };
    for (const pc of this.pecas) for (const f of pc.faces) if (f.fora) {
      const n = Cubo3D._mv(pc.m, f.n).join();
      for (const g in Cubo3D.NORMAIS) if (Cubo3D.NORMAIS[g].join() === n) o[g].push([pc.p[1] * 9 + pc.p[2] * 3 + pc.p[0], f.f]);
    }
    for (const g in o) o[g] = o[g].sort((a, b) => a[0] - b[0]).map(v => v[1]);
    return o;
  }
  resolvido() { return Object.values(this.estado()).every(v => v.length === 9 && v.every(c => c === v[0])); }
  /* ---------- jogadas ---------- */
  static inverso(mov) { return mov.endsWith('2') ? mov : mov.endsWith("'") ? mov.slice(0, -1) : mov + "'"; }
  _ler(mov) {
    const d = Cubo3D.MOVS[mov[0]];
    if (!d || !/^.(2|')?$/.test(mov)) throw new Error('jogada desconhecida: ' + mov);
    return [d[0], d[1], d[2] * (mov[1] === '2' ? 2 : mov[1] === "'" ? -1 : 1)];
  }
  _animar(eixo, camadas, de, ate, ms) {
    return new Promise(fim => {
      if (ms <= 0) return fim();
      const t0 = performance.now(), passo = t => {
        const f = Math.min(1, Math.max(0, (t - t0) / ms)), s = 1 - Math.pow(1 - f, 3);
        this.desenhar(eixo, camadas, de + (ate - de) * s);
        f < 1 ? requestAnimationFrame(passo) : fim();
      };
      requestAnimationFrame(passo);
    });
  }
  /* roda uma ou mais jogadas ("R U R' U'"), por ordem; devolve uma promessa que acaba quando a animacao acaba */
  rodar(movs, { ms = 220, conta = true, regista = true } = {}) {
    for (const mov of String(movs).trim().split(/\s+/).filter(Boolean)) {
      const [eixo, camadas, k] = this._ler(mov);
      this.ocupado++;
      this.fila = this.fila.then(async () => {
        await this._animar(eixo, camadas, 0, 90 * k, ms * (Math.abs(k) === 2 ? 1.5 : 1));
        this._feita(mov, eixo, camadas, k, conta, regista); this.ocupado--;
      });
    }
    return this.fila;
  }
  _feita(mov, eixo, camadas, k, conta, regista) {
    this._aplicar(eixo, camadas, k); this.desenhar();
    if (regista) this.historia.push(mov);
    if (conta && camadas.length < 3) this.jogadas++;
    if (this.op.aoMudar) this.op.aoMudar(this, mov);
    if (conta && this.baralhado && this.resolvido()) { this.baralhado = false; this.historia = []; if (this.op.aoResolver) this.op.aoResolver(this); }
  }
  /* baralha com n jogadas; poe as jogadas a zero */
  async baralhar(n = 22, ms = 60) {
    const l = []; let ant = -1;
    while (l.length < n) {
      const m = 'RLUDFB'[Math.floor(Math.random() * 6)], e = Cubo3D.MOVS[m][0];
      if (e === ant) continue;
      ant = e; l.push(m + ['', "'", '2'][Math.floor(Math.random() * 3)]);
    }
    this.bloqueado = true;
    try { await this.rodar(l.join(' '), { ms, conta: false }); } finally { this.bloqueado = false; }
    this.jogadas = 0; this.baralhado = !this.resolvido();
    if (this.op.aoMudar) this.op.aoMudar(this, '');
    return l;
  }
  anular() { if (this.ocupado || !this.historia.length) return this.fila; return this.rodar(Cubo3D.inverso(this.historia.pop()), { regista: false, conta: false }); }
  /* resolve sozinho, desfazendo tudo o que se fez desde que estava resolvido (nao conta como vitoria) */
  async resolver(ms = 90) {
    await this.fila; const l = this.historia.slice().reverse().map(Cubo3D.inverso); this.historia = []; this.baralhado = false; this.bloqueado = true;
    try { await this.rodar(l.join(' '), { ms, regista: false, conta: false }); } finally { this.bloqueado = false; }
  }
  repor() { if (this.ocupado) return; this.historia = []; this.jogadas = 0; this.baralhado = false; this._criar(); this.ajustar(); }
  /* para guardar e voltar a abrir o mesmo jogo */
  guardar() { return JSON.stringify({ h: this.historia, j: this.jogadas, b: this.baralhado }); }
  carregar(txt) {
    if (this.ocupado) return;
    const d = JSON.parse(txt); this.repor();
    for (const m of d.h) this._aplicar(...this._ler(m));
    this.historia = d.h.slice(); this.jogadas = d.j; this.baralhado = d.b; this.desenhar();
  }
  /* ---------- dedo e rato ---------- */
  _ecra(v) { /* direcao no ecra de um vetor do cubo, com a vista atual */
    const a = this.ry * Math.PI / 180, b = this.rx * Math.PI / 180, x = Math.cos(a) * v[0] + Math.sin(a) * v[2], z = -Math.sin(a) * v[0] + Math.cos(a) * v[2];
    return [x, Math.cos(b) * v[1] - Math.sin(b) * z];
  }
  _baixo(e) {
    if (this._d) return;
    let a = e.target; while (a && a !== this.el && !a._cubo) a = a.parentElement;
    this._d = { id: e.pointerId, x: e.clientX, y: e.clientY, face: a && a._cubo && !this.ocupado && !this.bloqueado ? a._cubo : null, rx: this.rx, ry: this.ry, t: performance.now() };
    try { this.el.setPointerCapture(e.pointerId); } catch (x) { }
  }
  _move(e) {
    const d = this._d; if (!d || e.pointerId !== d.id) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.face) { this.ry = d.ry + dx * 0.5; this.rx = Math.max(-85, Math.min(85, d.rx - dy * 0.5)); if (!this.ocupado) this.desenhar(); else this.cena.style.transform = `rotateX(${this.rx}deg) rotateY(${this.ry}deg)`; return; }
    if (d.eixo === undefined) {
      if (Math.hypot(dx, dy) < 8) return;
      const n = Cubo3D._mv(d.face.pc.m, d.face.n), p = d.face.pc.p, r = p.map((v, i) => v + n[i] * 0.5); let melhor = 0;
      for (let i = 0; i < 3; i++) if (!n[i]) {
        const q = i === 0 ? [0, -r[2], r[1]] : i === 1 ? [r[2], 0, -r[0]] : [-r[1], r[0], 0];   /* para onde vai o autocolante se esta camada rodar */
        const s = this._ecra(q.map((v, j) => n[j] ? 0 : v)), c = Math.hypot(...s) || 1e-6, f = Math.abs(dx * s[0] + dy * s[1]) / c;
        if (f > melhor) { melhor = f; d.eixo = i; d.dir = [s[0] / c, s[1] / c]; d.esc = 90 / (c * this.t * 1.1); }
      }
      if (d.eixo === undefined) return;
      d.camada = p[d.eixo]; this.ocupado++;
    }
    d.g = Math.max(-180, Math.min(180, (dx * d.dir[0] + dy * d.dir[1]) * d.esc)); this.desenhar(d.eixo, [d.camada], d.g);
  }
  _cima(e) {
    const d = this._d; if (!d || e.pointerId !== d.id) return; this._d = null;
    if (d.eixo === undefined) return;
    let k = Math.round((d.g || 0) / 90); const rapido = performance.now() - d.t < 260;
    if (!k && rapido && Math.abs(d.g) > 12) k = Math.sign(d.g);
    this.fila = this.fila.then(async () => {
      await this._animar(d.eixo, [d.camada], d.g || 0, k * 90, 120);
      if (k) {
        const l = Object.keys(Cubo3D.MOVS).find(m => { const v = Cubo3D.MOVS[m]; return v[0] === d.eixo && v[1].length === 1 && v[1][0] === d.camada; }), s = k * Cubo3D.MOVS[l][2];
        this._feita(l + (Math.abs(k) === 2 ? '2' : s < 0 ? "'" : ''), d.eixo, [d.camada], k, true, true);
      } else this.desenhar();
      this.ocupado--;
    });
  }
}
/*fim:cubo3d*/
