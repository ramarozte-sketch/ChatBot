// Testa uma pagina HTML gerada pela IA num browser simulado (jsdom): carrega-a, carrega no botao de iniciar,
// prime as setas e devolve os erros de JavaScript em JSON: {"erros": ["...", ...]}
const fs = require('fs');
const { JSDOM, VirtualConsole } = require('jsdom');
const ficheiro = process.argv[2];
const erros = [];
let fase = 'ao abrir a pagina';
const vc = new VirtualConsole();
vc.on('jsdomError', e => {
  const m = String((e && (e.detail && e.detail.message)) || (e && e.message) || e).split('\n')[0];
  if (!/Not implemented|Could not load|navigation/i.test(m)) erros.push(`Erro de execucao ${fase}: ${m}`);
});
const html = fs.readFileSync(ficheiro, 'utf8').replace(/<link[^>]+(fonts\.googleapis|fonts\.gstatic)[^>]*>/gi, '');
const nada = () => {};
function ctx2d() {
  const grad = () => ({ addColorStop: nada });
  const alvo = { measureText: t => ({ width: String(t).length * 8 }), createRadialGradient: grad, createLinearGradient: grad,
    createPattern: () => ({}), getImageData: () => ({ data: new Uint8ClampedArray(4) }), isPointInPath: () => false };
  return new Proxy(alvo, { get: (t, k) => (k in t ? t[k] : nada), set: (t, k, v) => ((t[k] = v), true) });
}
function audio() {
  const param = () => ({ value: 0, setValueAtTime: nada, linearRampToValueAtTime: nada, exponentialRampToValueAtTime: nada, setTargetAtTime: nada, cancelScheduledValues: nada });
  const no = () => ({ connect: nada, disconnect: nada, start: nada, stop: nada, type: '', frequency: param(), gain: param(), detune: param(), Q: param(), buffer: null, onended: null });
  return { state: 'running', currentTime: 0, sampleRate: 44100, destination: {}, resume: () => Promise.resolve(), suspend: () => Promise.resolve(), close: () => Promise.resolve(),
    createOscillator: no, createGain: no, createBiquadFilter: no, createBufferSource: no, createDynamicsCompressor: no, createStereoPanner: no, createDelay: no,
    createBuffer: () => ({ getChannelData: () => new Float32Array(1) }) };
}
let dom;
try {
  dom = new JSDOM(html, {
    url: 'http://localhost/', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.HTMLCanvasElement.prototype.getContext = function () { return ctx2d(); };
      w.HTMLCanvasElement.prototype.toDataURL = () => '';
      w.AudioContext = w.webkitAudioContext = function () { return audio(); };
      w.HTMLMediaElement.prototype.play = () => Promise.resolve();
      w.HTMLMediaElement.prototype.pause = nada;
      w.matchMedia = w.matchMedia || (() => ({ matches: false, addListener: nada, removeListener: nada, addEventListener: nada, removeEventListener: nada }));
      w.navigator.vibrate = () => true;
    },
  });
} catch (e) {
  console.log(JSON.stringify({ erros: ['Nao consegui abrir a pagina: ' + e.message] }));
  process.exit(0);
}
const w = dom.window, d = w.document;
const espera = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await espera(400);
  // Botao de iniciar (pelo texto ou pelo id); depois as setas e espaco
  const botoes = [...d.querySelectorAll('button, [onclick], .btn, [role=button]')];
  const iniciar = botoes.find(b => /start|iniciar|come[cç]ar|jogar|play|novo jogo/i.test((b.id || '') + ' ' + (b.textContent || '')));
  if (iniciar) {
    fase = `depois de carregar em "${(iniciar.textContent || iniciar.id).trim().slice(0, 30)}"`;
    try { iniciar.click(); } catch (e) { erros.push(`Erro ${fase}: ${e.message}`); }
    await espera(700);
  }
  fase = 'durante o jogo (teclas)';
  for (const k of ['ArrowUp', 'ArrowLeft', 'ArrowDown', ' ']) {
    try { d.dispatchEvent(new w.KeyboardEvent('keydown', { key: k, bubbles: true })); } catch (e) { erros.push(`Erro ${fase}: ${e.message}`); }
    await espera(150);
  }
  // Os outros botoes (musica, som, menus...)
  fase = 'ao carregar nos outros botoes';
  for (const b of botoes.filter(b => b !== iniciar).slice(0, 15)) {
    fase = `depois de carregar em "${(b.textContent || b.id || '').trim().slice(0, 30)}"`;
    try { b.click(); } catch (e) { erros.push(`Erro ${fase}: ${e.message}`); }
    await espera(60);
  }
  await espera(600);
  const unicos = [...new Set(erros)].slice(0, 8);
  console.log(JSON.stringify({ erros: unicos, botao_iniciar: iniciar ? (iniciar.id || iniciar.textContent.trim()) : null }));
  process.exit(0);
})();
setTimeout(() => { console.log(JSON.stringify({ erros: [...new Set(erros)].slice(0, 8) })); process.exit(0); }, 20000);
