"use strict";
// Ir de A a B: escolher dois pontos e ver se há autocarros que os liguem bem.
const Viagem = (() => {
  const pontos = {de: null, para: null}, marcas = {};
  const camada = L.layerGroup(), NOME = {de: "partida", para: "destino"};
  let activo = false, dados = null, escolhida = null, pedido = 0;

  const TITULO = {
    a_pe: "É mais fácil ir a pé", facil: "Fácil de autocarro", razoavel: "Dá para ir, com algum esforço",
    dificil: "Difícil de autocarro", so_fora_de_horas: "Só há autocarros antes das 7h ou depois das 20h", sem: "Sem ligação de autocarro"
  };
  const NOTAS = ["bom", "aceitável", "mau"];
  const minutos = s => s >= 5400 ? `${Math.floor(s / 3600)} h ${String(Math.round(s % 3600 / 60)).padStart(2, "0")} min` : `${Math.round(s / 60)} min`;
  const h = s => hora(dados.base + s);
  const paragem = p => App.rede.paragens[p];

  function ajuda() {
    const falta = !pontos.de ? "de" : !pontos.para ? "para" : null;
    $("#v-ajuda").textContent = falta ? `Clica no mapa para marcar ${falta === "de" ? "a partida" : "o destino"}, ou escreve o nome de uma paragem.`
      : "Arrasta os pontos no mapa para experimentar outros sítios.";
  }
  function marcar(qual, lat, lon, texto) {
    pontos[qual] = [lat, lon];
    $(`#v-${qual}`).value = texto ?? "Ponto no mapa";
    if (!marcas[qual]) {
      marcas[qual] = L.marker([lat, lon], {draggable: true, zIndexOffset: 5000, title: qual === "de" ? "Partida" : "Destino",
        icon: L.divIcon({className: "ponto", html: qual === "de" ? "A" : "B", iconSize: [30, 30]})}).addTo(camada);
      marcas[qual].on("dragend", e => { const p = e.target.getLatLng(); marcar(qual, p.lat, p.lng); });
    } else marcas[qual].setLatLng([lat, lon]).addTo(camada);
    ajuda(); calcular();
  }

  async function calcular() {
    limparTraco(); dados = null; escolhida = null;
    if (!pontos.de || !pontos.para || !$("#v-dia").value) { $("#v-resultado").innerHTML = ""; return; }
    const n = ++pedido, f = p => p.map(x => x.toFixed(5)).join(",");
    $("#v-resultado").innerHTML = "<p>A procurar ligações…</p>";
    try {
      const r = await pedir("ligacao", {de: f(pontos.de), para: f(pontos.para), dia: $("#v-dia").value.replaceAll("-", "")});
      if (n !== pedido) return;
      dados = r; mostrar();
    } catch (e) {
      if (n === pedido) $("#v-resultado").innerHTML = `<p class="aviso">Não foi possível calcular. Confirma que os dois pontos ficam na zona de Braga e que o programa está a correr.</p>`;
    }
  }

  const pedidas = () => {
    const [a, b] = ($("#v-hora").value || "00:00").split(":");
    const t = a * 3600 + b * 60;
    return {t, lista: dados.viagens.filter(v => v.sai >= t).slice(0, 5)};
  };
  function directo(e) {
    const b = Mapa.emDirecto(e.viagem);
    return b ? ` (agora: ${textoAtraso(b[4]).toLowerCase()})` : "";
  }
  function mostrar() {
    const d = dados;
    let s = `<div class="veredicto ${d.nivel}"><h2>${TITULO[d.nivel]}</h2>`;
    if (d.nivel === "a_pe") s += `<p>São cerca de ${minutos(d.a_pe)} a andar.</p>`;
    if (d.nivel === "sem") s += d.sem_paragem.length ? `<p>Não há nenhuma paragem com autocarros neste dia a menos de 800 m ${d.sem_paragem.map(x => x === "partida" ? "da partida" : "do destino").join(" nem ")}.</p>`
      : "<p>Não há viagem com até 2 transbordos e 3 horas neste dia.</p>";
    if (d.notas) {
      const l = [["Transbordos", d.transbordos === 0 ? "Nenhum" : num(d.transbordos)], ["Boas viagens", `De ${minutos(d.intervalo)} em ${minutos(d.intervalo)}`],
        ["A pé", minutos(d.andar)], ["Duração", minutos(d.duracao)]];
      s += `<p>O habitual entre as 7h e as 20h:</p><dl>${l.map(([k, v], i) => `<dt>${k}</dt><dd>${v}</dd><dd class="nota">${NOTAS[d.notas[i]]}</dd>`).join("")}</dl>
        <p>${num(d.directas)}% das viagens são directas. A maior espera é de ${minutos(d.pior_espera)}. Primeira saída às ${h(d.primeira)}, última às ${h(d.ultima)}.</p>`;
    }
    s += "</div>";
    if (d.feriado) s += `<p class="aviso">Este dia é feriado, mas o horário publicado pelos TUB não o tem em conta. Confirma com os TUB antes de ires.</p>`;
    if (d.vespera) s += `<p class="aviso">Neste dia pode haver bem menos autocarros do que no horário publicado. Em 31/12/2026 deixaram de aparecer por volta das 19h. Confirma com os TUB antes de ires.</p>`;
    if (d.viagens.length) {
      const {t, lista} = pedidas();
      s += `<h3>Sair a partir das ${$("#v-hora").value}</h3>`;
      s += lista.length ? lista.map(v => {
        const i = d.viagens.indexOf(v);
        return `<button type="button" class="opcao" data-i="${i}" aria-pressed="false"><b>${h(v.sai)} – ${h(v.chega)}</b>, ${minutos(v.chega - v.sai)}` +
          v.etapas.map(e => `<span><i class="n" style="font-style:normal">${esc(App.linhas[e.linha]?.nome ?? e.linha)}</i>${h(e.parte)} ${esc(paragem(e.de)[0])} até ${esc(paragem(e.para)[0])}, ${h(e.chega)}${esc(directo(e))}</span>`).join("") +
          `<span>${minutos(v.a_pe)} a pé no total</span></button>`;
      }).join("") : `<p>Já não há viagens depois dessa hora. A última sai às ${h(d.viagens.at(-1).sai)}.</p>`;
      s += `<h3>Viagens em cada hora</h3>${barras(d.por_hora)}`;
      if (lista.length) setTimeout(() => dados === d && escolher(d.viagens.indexOf(lista[0])));
    }
    $("#v-resultado").innerHTML = s;
  }
  function barras(v) {
    const W = 320, H = 92, b = 18, m = Math.max(4, ...v), w = W / 24;
    let s = `<line x1="0" x2="${W}" y1="${H - b}" y2="${H - b}" stroke="#d3dde3"/>`;
    v.forEach((n, i) => {
      const a = (H - b - 14) * n / m, r = Math.min(3, a);
      if (n) s += `<path fill="#257de0" d="M${i * w + 1} ${H - b}v${-(a - r)}q0 ${-r} ${r} ${-r}h${w - 2 - 2 * r}q${r} 0 ${r} ${r}v${a - r}z"/>`;
      if (n === Math.max(...v) && v.indexOf(n) === i) s += `<text x="${(i + .5) * w}" y="${H - b - a - 4}" text-anchor="middle">${n}</text>`;
      if (i % 6 === 0) s += `<text x="${i * w + 1}" y="${H - 4}">${i}h</text>`;
      s += `<rect x="${i * w}" y="0" width="${w}" height="${H - b}" fill="transparent" data-dica="${i}h às ${i + 1}h: ${n} ${n === 1 ? "viagem" : "viagens"}"/>`;
    });
    return `<svg class="grafico" viewBox="0 0 ${W} ${H}" role="img" aria-label="Viagens por hora: ${v.map((n, i) => `${i}h ${n}`).join(", ")}">${s}</svg>`;
  }

  // ---- mapa
  const traco = L.layerGroup();
  function limparTraco() { traco.clearLayers(); if (activo) Mapa.filtrar(null); }
  async function escolher(i) {
    const v = dados?.viagens[i], d = dados;
    if (!v) return;
    escolhida = i;
    document.querySelectorAll(".opcao").forEach(b => b.setAttribute("aria-pressed", +b.dataset.i === i));
    const formas = await Promise.all(v.etapas.map(e => pedir("traco", {viagem: e.viagem, a: e.seqs[0], b: e.seqs[1]})));
    if (dados !== d || escolhida !== i || !activo) return;
    limparTraco();
    Mapa.filtrar(v.etapas.map(e => e.linha));
    const pe = (a, b) => L.polyline([a, b], {color: "#10293b", weight: 4, dashArray: "1 8", interactive: false}).addTo(traco);
    let antes = pontos.de;
    v.etapas.forEach((e, k) => {
      const a = paragem(e.de).slice(1), b = paragem(e.para).slice(1);
      pe(antes, a);
      L.polyline(formas[k], {color: "#fff", weight: 9, interactive: false}).addTo(traco);
      L.polyline(formas[k], {color: ["#0b4f7d", "#f47230", "#00b894"][k], weight: 5, interactive: false}).addTo(traco);
      for (const [p, t] of [[a, `${h(e.parte)} Entrar no ${App.linhas[e.linha]?.nome}: ${paragem(e.de)[0]}`], [b, `${h(e.chega)} Sair: ${paragem(e.para)[0]}`]])
        L.circleMarker(p, {radius: 6, color: "#10293b", weight: 2, fillColor: "#fff", fillOpacity: 1}).bindTooltip(esc(t)).addTo(traco);
      antes = b;
    });
    pe(antes, pontos.para);
    Mapa.mapa.fitBounds(L.latLngBounds([pontos.de, pontos.para, ...formas.flat()]), {padding: [40, 40]});
  }

  // ---- controlos
  Mapa.mapa.on("click", e => {
    if (!activo) return;
    if (!pontos.de) marcar("de", e.latlng.lat, e.latlng.lng);
    else if (!pontos.para) marcar("para", e.latlng.lat, e.latlng.lng);
  });
  for (const q of ["de", "para"]) $(`#v-${q}`).onchange = e => {
    const texto = e.target.value.trim(), p = nomes.get(texto.toLowerCase());
    if (p) return marcar(q, paragem(p)[1], paragem(p)[2], paragem(p)[0]);
    pontos[q] = null; marcas[q]?.remove(); ajuda(); calcular();
    if (texto) $("#v-ajuda").textContent = `Não encontrei a paragem "${texto}". Escolhe uma da lista ou clica no mapa para marcar ${NOME[q] === "partida" ? "a partida" : "o destino"}.`;
  };
  $("#v-trocar").onclick = () => {
    const a = pontos.de, b = pontos.para, ta = $("#v-de").value, tb = $("#v-para").value;
    if (!a || !b) return;
    pontos.de = b;                       // evita um cálculo com os dois pontos iguais
    marcas.de.setLatLng(b); $("#v-de").value = tb;
    marcar("para", a[0], a[1], ta);
  };
  $("#v-aqui").onclick = () => {
    const falhou = () => $("#v-ajuda").textContent = "Não consegui saber onde estás. Autoriza a localização no browser ou clica no mapa.";
    if (!navigator.geolocation) return falhou();
    navigator.geolocation.getCurrentPosition(p => marcar("de", p.coords.latitude, p.coords.longitude, "A minha posição"), falhou, {timeout: 10000});
  };
  $("#v-dia").onchange = calcular;
  $("#v-hora").onchange = () => { if (dados) { limparTraco(); mostrar(); } };
  $("#painel-viagem").onsubmit = e => e.preventDefault();
  $("#v-resultado").onclick = e => { const b = e.target.closest(".opcao"); if (b) escolher(+b.dataset.i); };

  const nomes = new Map();
  function preparar() {
    for (const [id, [nome]] of Object.entries(App.rede.paragens)) if (!nomes.has(nome.toLowerCase())) nomes.set(nome.toLowerCase(), id);
    $("#paragens").innerHTML = [...nomes.values()].map(p => paragem(p)[0]).sort((a, b) => a.localeCompare(b, "pt")).map(n => `<option value="${esc(n)}">`).join("");
  }
  function activar(sim) {
    if (sim === activo) return;
    activo = sim;
    if (!sim) { camada.remove(); traco.remove(); Mapa.filtrar(null); return; }
    if (!nomes.size && App.rede) preparar();
    if (!$("#v-dia").value) {
      const a = App.hoje ?? "";
      $("#v-dia").value = `${a.slice(0, 4)}-${a.slice(4, 6)}-${a.slice(6)}`;
      $("#v-hora").value = hora(Date.now() / 1000);
    }
    if (App.dia !== App.hoje) { $("#dia").value = App.hoje; $("#dia").onchange({target: $("#dia")}); }
    else Mapa.irDirecto();
    Mapa.largarLinha(); camada.addTo(Mapa.mapa); traco.addTo(Mapa.mapa); ajuda();
    if (escolhida != null) escolher(escolhida);
  }
  return {activar};
})();
