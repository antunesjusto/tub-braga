"use strict";
const Mapa = (() => {
  const mapa = L.map("mapa", {zoomControl: false, preferCanvas: true}).setView([41.549, -8.427], 13);
  L.control.zoom({position: "bottomright"}).addTo(mapa);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>, dados dos TUB'
  }).addTo(mapa);
  const camadaRede = L.layerGroup().addTo(mapa), camadaLinha = L.layerGroup().addTo(mapa);
  const rasto = L.polyline([], {color: "#f2a600", weight: 5, opacity: .9, interactive: false}).addTo(mapa);
  const marcas = new Map();
  let avancos = new Map(), acerto = 0;     // previsões do último sinal; diferença entre relógios
  const saltos = new Map();                // correcções a desfazer suavemente
  let mov = {quadros: [], destinos: {}}, instante = 0, directo = true, tocar = false, linha = null, escolhido = null, filtro = null;

  // ---- dados
  async function carregarDia() {
    const pedido = App.dia;
    const m = await pedir("movimento", {dia: pedido});
    if (pedido !== App.dia) return;
    mov = m;
    desenharFita();
    if (App.dia === App.hoje) irDirecto();
    else { directo = false; instante = mov.quadros[0]?.[0] ?? mov.inicio; pintar(); }
  }
  async function actualizar() {
    if (App.dia !== App.hoje) return;
    const a = await pedir("agora");
    acerto = a.relogio - Date.now() / 1000;
    if (!a.ts || App.dia !== App.hoje) return;
    if (a.ts >= mov.fim) return iniciar();      // passou a meia-noite
    if (a.ts < mov.inicio) return;
    const ultimo = mov.quadros.at(-1)?.[0] ?? 0;
    if (a.ts > ultimo || !avancos.size) {
      const antes = new Map([...marcas].map(([v, m]) => [v, m.getLatLng()]));
      avancos = new Map(a.autocarros.filter(b => b.avanco).map(b => [b.v, {...b.avanco, viagem: b.viagem}]));
      if (directo) for (const b of a.autocarros) {
        const m = antes.get(b.v), p = estimada(b.v, b.viagem) ?? [b.lat, b.lon];
        if (m && mapa.distance(m, p) < 800) saltos.set(b.v, {d: [m.lat - p[0], m.lng - p[1]], t: performance.now()});
      }
    }
    if (a.ts > ultimo) {
      for (const b of a.autocarros) mov.destinos[b.viagem] = b.destino;
      mov.quadros.push([a.ts, a.autocarros.map(b => [b.v, b.linha, b.lat, b.lon, b.atraso, b.viagem, b.paragem])]);
      desenharFita();
    }
    if (directo && instante !== a.ts) { instante = a.ts; pintar(); }
  }
  const irDirecto = () => { directo = true; tocar = false; instante = mov.quadros.at(-1)?.[0] ?? Date.now() / 1000; pintar(); };

  // Onde deve ir agora o autocarro, segundo a previsão feita no último sinal.
  function estimada(v, viagem) {
    const a = avancos.get(v);
    if (!a || a.viagem !== viagem) return null;
    const t = Date.now() / 1000 + acerto - a.t0, p = a.pontos;
    if (t <= 0) return p[0].slice(1);
    let i = 1;
    while (i < p.length && p[i][0] < t) i++;
    if (i >= p.length) return p.at(-1).slice(1);
    const f = (t - p[i - 1][0]) / ((p[i][0] - p[i - 1][0]) || 1);
    return [1, 2].map(k => p[i - 1][k] + f * (p[i][k] - p[i - 1][k]));
  }
  function posicaoViva(b) {
    const p = estimada(b[0], b[5]) ?? [b[2], b[3]], s = saltos.get(b[0]);
    if (!s) return p;
    const f = 1 - (performance.now() - s.t) / 2000;
    if (f <= 0) { saltos.delete(b[0]); return p; }
    const k = f * f * (3 - 2 * f);
    return [p[0] + s.d[0] * k, p[1] + s.d[1] * k];
  }
  // Move só as marcas; o resto da página é redesenhado quando chega um sinal novo.
  let ultimoPasso = 0;
  const calmo = matchMedia("(prefers-reduced-motion: reduce)");
  function animar(t) {
    requestAnimationFrame(animar);
    if (!directo || App.dia !== App.hoje || $("#vista-mapa").hidden || mapa._animatingZoom) return;
    if (t - ultimoPasso < (calmo.matches ? 5000 : 100)) return;
    ultimoPasso = t;
    for (const b of mov.quadros.at(-1)?.[1] ?? []) marcas.get(b[0])?.setLatLng(posicaoViva(b));
    escreverEstado();
  }
  function escreverEstado() {
    const q = directo ? mov.quadros.at(-1) : mov.quadros[indice(instante)], idade = Math.round(Date.now() / 1000 + acerto - (q?.[0] ?? 0));
    const texto = !q || (!directo && instante - q[0] > 300) ? `Sem registo às ${hora(instante)}`
      : !directo ? `${q[1].length} autocarros às ${hora(instante)}`
      : idade > 300 ? `A recolha parou. Última posição às ${hora(q[0])}`
      : `${q[1].length} autocarros, sinal de há ${idade} s`;
    if ($("#estado").textContent !== texto) $("#estado").textContent = texto;
  }
  requestAnimationFrame(animar);

  // Último quadro com hora <= t
  function indice(t) {
    let a = 0, b = mov.quadros.length - 1, r = -1;
    while (a <= b) { const m = (a + b) >> 1; if (mov.quadros[m][0] <= t) { r = m; a = m + 1; } else b = m - 1; }
    return r;
  }
  function autocarrosEm(t) {
    const i = indice(t), q = mov.quadros[i];
    if (!q || t - q[0] > 300) return null;       // sem registo nesta altura
    const s = mov.quadros[i + 1];
    if (!s || s[0] - q[0] > 180) return q[1];
    const f = (t - q[0]) / (s[0] - q[0]), seg = new Map(s[1].map(b => [b[0], b]));
    return q[1].map(b => {
      const n = seg.get(b[0]);
      return n && n[5] === b[5] ? [b[0], b[1], b[2] + (n[2] - b[2]) * f, b[3] + (n[3] - b[3]) * f, b[4], b[5], b[6]] : b;
    });
  }

  // ---- desenho
  const conteudoPopup = b => {
    const l = App.linhas[b[1]];
    return `<strong>${esc(l?.nome ?? b[1])} ${esc(mov.destinos[b[5]])}</strong><p>${textoAtraso(b[4])}</p>` +
      (b[6] ? `<p>Próxima paragem: ${esc(App.rede.paragens[b[6]]?.[0])}</p>` : "") + `<p>Autocarro n.º ${esc(b[0])}</p>`;
  };
  function pintar() {
    const todos = autocarrosEm(instante), lista = (todos ?? []).filter(b => filtro ? filtro.has(b[1]) : !linha || b[1] === linha);
    const vivos = new Set();
    for (const b of lista) {
      vivos.add(b[0]);
      const classe = `bus ${estadoDe(b[4])}${b[0] === escolhido ? " escolhido" : ""}`, nome = App.linhas[b[1]]?.nome ?? b[1];
      let m = marcas.get(b[0]);
      if (!m) {
        m = L.marker([b[2], b[3]], {keyboard: true, title: `Linha ${nome}`}).addTo(mapa).bindPopup("", {offset: [0, -4], minWidth: 170});
        m.on("popupopen", () => { escolhido = b[0]; pintar(); });
        m.on("popupclose", () => { if (escolhido === b[0]) { escolhido = null; pintar(); } });
        marcas.set(b[0], m);
      }
      m.setLatLng(directo ? posicaoViva(b) : [b[2], b[3]]);
      if (m._classe !== classe + nome) {
        m._classe = classe + nome;
        m.setIcon(L.divIcon({className: classe, html: esc(nome), iconSize: [14 + 9 * nome.length, 24]}));
      }
      if (m.isPopupOpen()) m.setPopupContent(conteudoPopup(b));
      else m.getPopup().setContent(conteudoPopup(b));
    }
    for (const [v, m] of marcas) if (!vivos.has(v)) { marcas.delete(v); m.remove(); }

    const alvo = lista.find(b => b[0] === escolhido), pontos = [];
    if (alvo) {
      for (let i = indice(instante); i >= 0; i--) {
        const b = mov.quadros[i][1].find(x => x[0] === escolhido);
        if (!b || b[5] !== alvo[5]) break;
        pontos.push([b[2], b[3]]);
      }
      pontos.unshift([alvo[2], alvo[3]]);
    }
    rasto.setLatLngs(pontos);

    const n = {};
    for (const b of todos ?? []) n[b[1]] = (n[b[1]] ?? 0) + 1;
    document.querySelectorAll("#linhas button").forEach(b => b.lastElementChild.textContent = n[b.dataset.id] ?? "");
    $("#relogio").textContent = hora(instante);
    $("#cursor").value = (instante - mov.inicio) / 60;
    $("#cursor").setAttribute("aria-valuetext", hora(instante));
    $("#fita-agora")?.setAttribute("transform", `translate(${xFita(instante)})`);
    $("#directo").setAttribute("aria-pressed", directo);
    $("#directo").hidden = App.dia !== App.hoje;
    $("#tocar").textContent = tocar ? "Parar" : "Reproduzir";
    escreverEstado();
  }

  const xFita = t => (t - mov.inicio) / (mov.fim - mov.inicio) * $("#fita").clientWidth;
  function desenharFita() {
    const w = $("#fita").clientWidth, H = 44;
    if (!w || !mov.fim) return;
    const max = Math.max(20, ...mov.quadros.map(q => q[1].length)), larg = Math.max(1, w / 288);
    const baldes = new Map();
    for (const q of mov.quadros) { const k = Math.floor((q[0] - mov.inicio) / 300); baldes.set(k, Math.max(baldes.get(k) ?? 0, q[1].length)); }
    let s = `<rect width="${w}" height="${H}" fill="#e9eff2"/>`;
    for (const [k, n] of baldes) s += `<rect x="${xFita(mov.inicio + k * 300)}" y="${H - H * n / max}" width="${larg}" height="${H * n / max}" fill="#7fa9c4"/>`;
    const passo = w < 500 ? 6 : w < 900 ? 3 : 2;
    for (let h = 0; h <= 24; h += passo)
      s += `<text x="${w * h / 24}" y="60" text-anchor="${h === 0 ? "start" : h === 24 ? "end" : "middle"}">${h}h</text>`;
    s += `<g id="fita-agora"><rect x="-1.5" y="-2" width="3" height="${H + 4}" fill="#10293b"/></g>`;
    $("#fita-grafico").innerHTML = s;
    $("#cursor").max = (mov.fim - mov.inicio) / 60;
    $("#fita-agora").setAttribute("transform", `translate(${xFita(instante)})`);
  }

  function escolherLinha(id, ajustar = true) {
    linha = linha === id ? null : id;
    camadaLinha.clearLayers();
    document.querySelectorAll("#linhas button").forEach(b => b.setAttribute("aria-pressed", b.dataset.id === linha));
    if (linha) {
      const l = App.linhas[linha];
      const tracos = l.percursos.map(p => L.polyline(p.pontos, {color: "#0b4f7d", weight: 4, opacity: .75, interactive: false}).addTo(camadaLinha));
      for (const p of l.paragens) {
        const [nome, lat, lon] = App.rede.paragens[p];
        L.circleMarker([lat, lon], {radius: 4, color: "#0b4f7d", weight: 2, fillColor: "#fff", fillOpacity: 1}).bindTooltip(esc(nome)).addTo(camadaLinha);
      }
      if (ajustar && tracos.length) mapa.fitBounds(L.featureGroup(tracos).getBounds(), {padding: [30, 30]});
    }
    pintar();
  }

  function listarLinhas() {
    const q = $("#procurar").value.trim().toLowerCase();
    $("#linhas").innerHTML = App.rede.linhas.filter(l => (l.nome + " " + l.descricao).toLowerCase().includes(q))
      .map(l => `<li><button data-id="${esc(l.id)}" aria-pressed="${l.id === linha}"><b>${esc(l.nome)}</b><span>${esc(l.descricao)}</span><em></em></button></li>`).join("");
    pintar();
  }

  // ---- controlos
  $("#procurar").oninput = listarLinhas;
  $("#linhas").onclick = e => { const b = e.target.closest("button"); if (b) escolherLinha(b.dataset.id); };
  $("#cursor").oninput = e => { directo = false; tocar = false; instante = mov.inicio + e.target.value * 60; pintar(); };
  $("#directo").onclick = irDirecto;
  $("#tocar").onclick = () => {
    if (!mov.quadros.length) return;
    tocar = !tocar;
    if (tocar) {
      if (directo || instante >= mov.quadros.at(-1)[0]) instante = mov.quadros[0][0];
      directo = false;
      let antes = performance.now();
      const passo = t => {
        if (!tocar) return;
        instante += Math.min(t - antes, 200) / 1000 * 120;     // 1 segundo = 2 minutos
        antes = t;
        const i = indice(instante);                              // salta períodos sem registo
        if (i >= 0 && instante - mov.quadros[i][0] > 300 && mov.quadros[i + 1]) instante = mov.quadros[i + 1][0];
        if (instante >= mov.quadros.at(-1)[0]) { instante = mov.quadros.at(-1)[0]; tocar = false; }
        pintar();
        requestAnimationFrame(passo);
      };
      requestAnimationFrame(passo);
    }
    pintar();
  };
  const redimensionar = () => { mapa.invalidateSize(); desenharFita(); };
  addEventListener("resize", redimensionar);

  function desenharRede() {
    camadaRede.clearLayers();
    for (const l of App.rede.linhas) for (const p of l.percursos) if (p.principal)
      L.polyline(p.pontos, {color: "#6d93ab", weight: 1.5, opacity: .45, interactive: false}).addTo(camadaRede);
  }
  // Limita os autocarros a um conjunto de linhas (null = todos).
  const filtrar = linhas => { filtro = linhas && new Set(linhas); pintar(); };
  const largarLinha = () => { if (linha) escolherLinha(linha); };
  // Atraso actual de uma viagem, se estiver a circular agora.
  const emDirecto = viagem => {
    const q = App.dia === App.hoje && mov.quadros.at(-1);
    return q && Date.now() / 1000 + acerto - q[0] < 180 ? q[1].find(b => b[5] === viagem) : null;
  };
  return {mapa, irDirecto, filtrar, largarLinha, emDirecto, carregarDia, actualizar, redimensionar, listarLinhas, desenharRede};
})();
