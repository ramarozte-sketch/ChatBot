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
