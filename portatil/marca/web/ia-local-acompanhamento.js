/* Chatbot IA: na secção "Acompanhamento" (perguntas sugeridas no fim de cada resposta) cada pergunta ganha uma caixa
   de seleção; escolhes as que queres e envias todas de uma vez, ou pões na caixa de texto para editar antes.
   Carregar no texto da pergunta continua a enviá-la sozinha, como antes. */
(function () {
  'use strict';
  var TITULOS = ['acompanhamento', 'follow up', 'acompanhamentos'];

  function ehTitulo(el) {
    var t = (el.textContent || '').trim().toLowerCase();
    return TITULOS.indexOf(t) >= 0;
  }

  function caixaDoChat() {
    return document.querySelector('#chat-input[contenteditable="true"]') ||
      document.querySelector('#chat-input') ||
      document.querySelector('div.ProseMirror[contenteditable="true"]') ||
      document.querySelector('textarea#chat-textarea');
  }

  function porNaCaixa(texto) {
    var c = caixaDoChat();
    if (!c) return false;
    c.focus();
    if (c.tagName === 'TEXTAREA') {
      var set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
      set.call(c, texto);
      c.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    }
    try {
      var sel = window.getSelection();
      var r = document.createRange();
      r.selectNodeContents(c);
      sel.removeAllRanges();
      sel.addRange(r);
      document.execCommand('insertText', false, texto);
    } catch (e) {
      c.textContent = texto;
      c.dispatchEvent(new Event('input', { bubbles: true }));
    }
    return true;
  }

  function enviar() {
    var b = document.querySelector('#send-message-button');
    if (b && !b.disabled) { b.click(); return true; }
    var c = caixaDoChat();
    if (c) {
      c.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
      return true;
    }
    return false;
  }

  function textoPergunta(botao) {
    var d = botao.querySelector('div');
    return ((d ? d.textContent : botao.textContent) || '').trim();
  }

  function juntar(perguntas) {
    if (perguntas.length === 1) return perguntas[0];
    return 'Responde a estas perguntas, por ordem:\n' + perguntas.map(function (p, i) { return (i + 1) + '. ' + p; }).join('\n');
  }

  function preparar(titulo) {
    var bloco = titulo.parentElement;
    if (!bloco || bloco.getAttribute('data-ia-sel')) return;
    var lista = titulo.nextElementSibling;
    while (lista && !lista.querySelector('button')) lista = lista.nextElementSibling;
    if (!lista) return;
    var botoes = lista.querySelectorAll('button');
    if (!botoes.length) return;
    bloco.setAttribute('data-ia-sel', '1');

    var marcadas = [];
    var barra = document.createElement('div');
    barra.style.cssText = 'display:flex;gap:8px;margin-top:8px;flex-wrap:wrap';
    var bEnviar = document.createElement('button');
    var bCaixa = document.createElement('button');
    var bTodas = document.createElement('button');
    [bEnviar, bCaixa, bTodas].forEach(function (b) {
      b.type = 'button';
      b.style.cssText = 'font-size:13px;padding:4px 10px;border-radius:999px;border:1px solid rgba(139,92,246,.55);background:transparent;cursor:pointer;color:inherit';
    });
    bEnviar.style.background = 'rgba(139,92,246,.18)';
    bTodas.textContent = 'Selecionar todas';

    function atualizar() {
      var n = marcadas.filter(function (m) { return m.cb.checked; }).length;
      bEnviar.textContent = n ? 'Enviar selecionadas (' + n + ')' : 'Enviar selecionadas';
      bCaixa.textContent = 'Pôr na caixa de texto';
      bEnviar.disabled = bCaixa.disabled = !n;
      bEnviar.style.opacity = bCaixa.style.opacity = n ? '1' : '.45';
      bTodas.textContent = n === marcadas.length ? 'Limpar seleção' : 'Selecionar todas';
    }

    Array.prototype.forEach.call(botoes, function (botao) {
      var cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.title = 'Selecionar esta pergunta';
      cb.setAttribute('aria-label', 'Selecionar: ' + textoPergunta(botao));
      cb.style.cssText = 'width:16px;height:16px;flex:0 0 auto;cursor:pointer;accent-color:#8b5cf6';
      cb.addEventListener('click', function (e) { e.stopPropagation(); });
      cb.addEventListener('change', atualizar);
      // Ao lado do botao (sem o mudar de sitio: o Open WebUI continua a controlar a lista)
      var pai = botao.parentNode;
      pai.style.display = 'flex';
      pai.style.alignItems = 'center';
      pai.style.gap = '8px';
      pai.insertBefore(cb, botao);
      marcadas.push({ cb: cb, botao: botao });
    });

    function escolhidas() {
      return marcadas.filter(function (m) { return m.cb.checked; }).map(function (m) { return textoPergunta(m.botao); });
    }
    bEnviar.addEventListener('click', function () {
      var p = escolhidas(); if (!p.length) return;
      if (porNaCaixa(juntar(p))) setTimeout(enviar, 150);
    });
    bCaixa.addEventListener('click', function () {
      var p = escolhidas(); if (!p.length) return;
      porNaCaixa(juntar(p));
    });
    bTodas.addEventListener('click', function () {
      var todas = marcadas.every(function (m) { return m.cb.checked; });
      marcadas.forEach(function (m) { m.cb.checked = !todas; });
      atualizar();
    });
    barra.appendChild(bEnviar);
    barra.appendChild(bCaixa);
    barra.appendChild(bTodas);
    lista.parentNode.insertBefore(barra, lista.nextSibling);
    atualizar();
  }

  function procurar() {
    var cands = document.querySelectorAll('div.text-sm');
    for (var i = 0; i < cands.length; i++) {
      if (cands[i].children.length === 0 && ehTitulo(cands[i])) preparar(cands[i]);
    }
  }

  var pendente = false;
  new MutationObserver(function () {
    if (pendente) return;
    pendente = true;
    setTimeout(function () { pendente = false; procurar(); }, 250);
  }).observe(document.documentElement, { childList: true, subtree: true });
  procurar();
})();

/* Chatbot IA: enquanto a resposta esta a ser preparada, o logotipo da app ganha vida (as tres cores giram e a faisca pulsa) e vai dizendo o que
   esta a fazer. Assim que o texto comeca a aparecer fica so o logotipo, pequeno, no fim da resposta. */
(function () {
  'use strict';
  var PALAVRAS = ['A pensar', 'A juntar ideias', 'A ligar os pontos', 'A magicar', 'A escolher as palavras', 'A afinar pormenores', 'A dar a volta ao assunto', 'A cozinhar a resposta'];
  var DESENHO = ['A imaginar', 'A escolher as cores', 'A esboçar', 'A pintar', 'A dar os últimos retoques'];
  var css = document.createElement('style');
  css.textContent =
    '.ia-pensar{display:flex;align-items:center;gap:10px;min-height:30px;margin:6px 0 2px;font-size:.95rem}' +
    '.ia-pensar svg{width:30px;height:30px;flex:none;overflow:visible;transition:width .3s,height .3s}' +
    '.ia-pensar.ia-curto svg{width:20px;height:20px}.ia-pensar.ia-curto span{display:none}' +
    '.ia-pensar g{transform-origin:54px 52px;animation:ia-roda 3.6s cubic-bezier(.6,.1,.3,.95) infinite}' +
    '.ia-pensar circle{transform-origin:54px 52px;animation:ia-junta 1.8s ease-in-out infinite;mix-blend-mode:normal}' +
    '.ia-pensar circle:nth-child(2){animation-delay:-.6s}.ia-pensar circle:nth-child(3){animation-delay:-1.2s}' +
    '.ia-pensar path{transform-origin:54px 52px;animation:ia-faisca 1.8s ease-in-out infinite}' +
    '.ia-pensar span{background:linear-gradient(90deg,#8B5CF6,#22C3DD,#F472B6,#8B5CF6);background-size:300% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;font-weight:500;animation:ia-cor 4s linear infinite}' +
    '@keyframes ia-roda{0%{transform:rotate(0)}33%{transform:rotate(120deg)}66%{transform:rotate(240deg)}100%{transform:rotate(360deg)}}' +
    '@keyframes ia-junta{0%,100%{transform:scale(1)}50%{transform:scale(.82)}}' +
    '@keyframes ia-faisca{0%,100%{transform:scale(.8) rotate(0)}50%{transform:scale(1.25) rotate(45deg)}}' +
    '@keyframes ia-cor{to{background-position:-300% 0}}' +
    '.ia-passos{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;font-size:.82rem;margin:2px 0 6px;opacity:.95}' +
    '.ia-passos i{font-style:normal;opacity:.55}.ia-passos i.feito{opacity:.8}.ia-passos i.agora{opacity:1;font-weight:600}.ia-passos i.erro{color:#dc2626}.dark .ia-passos i.erro{color:#f87171}' +
    '.ia-passos b{font-weight:400;flex-basis:100%;opacity:.8}' +
    // o sinal de espera do proprio Open WebUI, para nao haver dois
    '.ia-tem-pensar .animate-cursor-pulse{display:none}' +
    '@media (prefers-reduced-motion:reduce){.ia-pensar *{animation:none!important}}';
  document.head.appendChild(css);

  function criar() {
    var d = document.createElement('div');
    d.className = 'ia-pensar';
    d.setAttribute('role', 'status');
    d.innerHTML = '<svg viewBox="22 18 64 68" aria-hidden="true"><g><circle cx="44.7" cy="46.6" r="19.2" fill="#8B5CF6" fill-opacity=".92"/>' +
      '<circle cx="63.3" cy="46.6" r="19.2" fill="#22C3DD" fill-opacity=".8"/><circle cx="54" cy="62.1" r="19.2" fill="#F472B6" fill-opacity=".8"/></g>' +
      '<path fill="#fff" d="M54 39.74C56.05 48.73 57.41 50.09 66.4 52.14C57.41 54.19 56.05 55.55 54 64.54C51.95 55.55 50.59 54.19 41.6 52.14C50.59 50.09 51.95 48.73 54 39.74Z"/></svg><span></span>';
    return d;
  }

  function aGerar() {
    var bs = document.querySelectorAll('[id="message-input-container"] button[aria-label]');
    for (var i = 0; i < bs.length; i++) if (/^(parar|stop)$/i.test(bs[i].getAttribute('aria-label').trim())) return true;
    return false;
  }

  // Trabalhos nos projetos do GitHub: em que passo vai (codigo, compilacao, revisao, entrega), dito pelos conectores do portatil
  var ETAPAS = [['codigo', 'Código'], ['compilar', 'Compilação'], ['rever', 'Revisão'], ['entregar', 'Entrega']];
  var passos = null, desde = 0, falhas = 0;
  function conversa() { var m = /\/c\/([^/?#]+)/.exec(location.pathname); return m ? m[1] : ''; }
  function perguntar() {
    var c = conversa();
    if (!el || !c || falhas > 2) return;
    fetch(location.protocol + '//' + location.hostname + ':8765/f/passo?c=' + encodeURIComponent(c)).then(function (r) { return r.json(); }).then(function (p) {
      falhas = 0;
      mostrar(p && p.etapa && p.ha < (Date.now() - desde) / 1000 + 2 ? p : null);
    }).catch(function () { falhas++; });
  }
  function mostrar(p) {
    if (!p || !el) { if (passos) passos.remove(); passos = null; return; }
    if (!passos) { passos = document.createElement('div'); passos.className = 'ia-passos'; passos.setAttribute('role', 'status'); }
    if (passos.parentElement !== el.parentElement) el.parentElement.insertBefore(passos, el);
    var k = ETAPAS.map(function (e) { return e[0]; }).indexOf(p.etapa);
    passos.textContent = '';
    ETAPAS.forEach(function (e, i) {
      var x = document.createElement('i');
      x.className = i < k ? 'feito' : i === k ? (p.erro ? 'agora erro' : 'agora') : '';
      x.textContent = (i < k ? '✓ ' : i === k ? (p.erro ? '! ' : '● ') : '○ ') + e[1];
      passos.appendChild(x);
    });
    var t = document.createElement('b'); t.textContent = p.texto; passos.appendChild(t);
  }
  setInterval(perguntar, 4000);

  var el = null, n = 0, pos = 0;
  function tirar() {
    if (passos) { passos.remove(); passos = null; }
    if (!el) return;
    if (el.parentElement) { el.parentElement.classList.remove('ia-tem-pensar'); el.remove(); }
    el = null;
  }
  function ver() {
    var todos = document.querySelectorAll('[id="response-content-container"]');
    var alvo = todos[todos.length - 1];
    if (!alvo || !aGerar()) { tirar(); return; }
    var pai = alvo.parentElement;
    if (el && el.parentElement !== pai) tirar();
    if (!el) { el = criar(); n = 0; desde = Date.now(); pos = Math.floor(Math.random() * PALAVRAS.length); pai.appendChild(el); pai.classList.add('ia-tem-pensar'); }
    else if (pai.lastElementChild !== el) pai.appendChild(el);
    var prosa = alvo.querySelector('.markdown-prose');
    var escreve = ((prosa || alvo).textContent || '').trim().length > 0;
    var desenha = /imagem|flux|v[ií]deo/i.test((pai.closest('[id^="message-"]') || pai.parentElement || pai).textContent.slice(0, 90));
    el.classList.toggle('ia-curto', escreve && !desenha);
    if (n++ % 8 === 0) { var l = desenha ? DESENHO : PALAVRAS; el.querySelector('span').textContent = l[pos++ % l.length] + '…'; }
  }
  setInterval(ver, 400);
})();
