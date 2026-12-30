"use strict";
const Analise = (() => {
  let dados = null, linha = null, sentido = 0, detalhe = null, ordem = ["nome", 1];
  const PONT = [["adiantado", "Adiantado"], ["pontual", "À tabela"], ["atrasado", "Atrasado"]];
  const min = s => s == null ? "–" : num(s / 60, 1);
  const sinal = s => s == null ? "–" : (s > 0 ? "+" : "") + num(s / 60, 1);
  const tabela = (cab, linhas) => `<details><summary>Ver em tabela</summary><div class="tabela"><table><tr>${cab.map(c => `<th>${c}</th>`).join("")}</tr>${linhas.map(l => `<tr>${l.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</table></div></details>`;
  const coluna = (x, y, w, h, cor) => { const r = Math.min(4, h, w / 2); return `<path fill="${cor}" d="M${x} ${y + h}v${-(h - r)}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${h - r}z"/>`; };

  function graficoHoras(tipo) {
    const W = 560, H = 250, e = 44, b = 26, t = 12, pw = (W - e - 8) / 24, alto = H - t - b;
    const hs = dados.horas, max = tipo === "autocarros" ? Math.max(40, Math.ceil(Math.max(...hs.flatMap(h => [h.previstos, h.reais ?? 0])) / 20) * 20) : 100;
    const y = v => t + alto * (1 - v / max);
    let s = "";
    for (let i = 0; i <= 4; i++) { const v = max * i / 4; s += `<line x1="${e}" x2="${W - 8}" y1="${y(v)}" y2="${y(v)}" stroke="#d3dde3"/><text x="${e - 6}" y="${y(v) + 4}" text-anchor="end">${num(v)}${tipo === "autocarros" ? "" : "%"}</text>`; }
    for (const h of hs) {
      const x = e + h.hora * pw;
      let d = `${h.hora}h às ${h.hora + 1}h`;
      if (tipo === "autocarros") {
        if (h.reais != null) s += coluna(x + 2, y(h.reais), pw - 4, y(0) - y(h.reais), "#257de0");
        d += `\nEm circulação: ${num(h.reais, 1)}\nPrevistos no horário: ${num(h.previstos, 1)}\nMinutos registados: ${h.minutos}`;
      } else if (h.pontualidade) {
        let base = 0;
        for (const [k, n] of PONT) {
          const v = h.pontualidade[k], topo = y(base + v), alt = y(base) - topo;
          if (alt > 2.5) s += `<rect x="${x + 2}" y="${topo}" width="${pw - 4}" height="${alt - 2}" fill="${COR[k]}"/>`;
          base += v; d += `\n${n}: ${num(v)}%`;
        }
        d += `\nDesvio mediano: ${sinal(h.pontualidade.mediana)} min\nPassagens: ${num(h.pontualidade.n)}`;
      } else d += "\nSem registo";
      s += `<rect x="${x}" y="${t}" width="${pw}" height="${alto}" fill="transparent" data-dica="${d}"/>`;
      if (h.hora % 3 === 0) s += `<text x="${x + pw / 2}" y="${H - 8}" text-anchor="middle">${h.hora}h</text>`;
    }
    if (tipo === "autocarros") s += `<polyline fill="none" stroke="#10293b" stroke-width="2" stroke-linejoin="round" pointer-events="none" points="${hs.map(h => `${e + (h.hora + .5) * pw},${y(h.previstos)}`).join(" ")}"/>`;
    return `<svg class="grafico" viewBox="0 0 ${W} ${H}" role="img" aria-label="${tipo === "autocarros" ? "Autocarros em circulação por hora" : "Pontualidade por hora"}">${s}</svg>`;
  }

  // Gráfico de marcha: hora na horizontal, paragens na vertical, uma linha por viagem.
  function graficoMarcha(s) {
    const W = 1140, n = s.paragens.length, H = Math.max(320, Math.min(720, n * 13 + 50)), e = 190, t = 14, b = 28;
    const todos = s.viagens.flatMap(v => v.plano.concat(v.real).map(p => p[0]));
    if (!todos.length || n < 2) return "";
    const a = Math.floor(Math.min(...todos) / 3600) * 3600, z = Math.ceil(Math.max(...todos) / 3600) * 3600;
    const x = h => e + (h - a) / (z - a) * (W - e - 12), y = i => t + i / (n - 1) * (H - t - b);
    let g = "";
    const passo = Math.max(1, Math.ceil(n / 24));
    s.paragens.forEach((p, i) => {
      const mostra = i === n - 1 || (i % passo === 0 && n - 1 - i >= passo);
      if (mostra) g += `<line x1="${e}" x2="${W - 12}" y1="${y(i)}" y2="${y(i)}" stroke="#e3eaee"/><text x="${e - 8}" y="${y(i) + 4}" text-anchor="end">${esc(p.length > 27 ? p.slice(0, 26) + "…" : p)}</text>`;
    });
    const ph = (z - a) / 3600 > 14 ? 2 : 1;
    for (let h = a; h <= z; h += 3600 * ph) g += `<line x1="${x(h)}" x2="${x(h)}" y1="${t}" y2="${H - b}" stroke="#d3dde3"/><text x="${x(h)}" y="${H - 9}" text-anchor="middle">${hora(h).slice(0, 2)}h</text>`;
    const pts = ps => ps.map(p => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
    for (const v of s.viagens) g += `<polyline fill="none" stroke="#a9b8c2" stroke-width="1.2" points="${pts(v.plano)}"/>`;
    for (const v of s.viagens) {
      const d = `Partida das ${hora(v.partida)}` + (v.duracao ? `\nDemorou ${min(v.duracao[0])} min\nPrevisto ${min(v.duracao[1])} min` : v.real.length ? "\nViagem registada só em parte" : "\nSem registo");
      if (v.real.length > 1) g += `<polyline fill="none" stroke="#257de0" stroke-width="2" stroke-linejoin="round" points="${pts(v.real)}"/>`;
      g += `<polyline fill="none" stroke="transparent" stroke-width="10" data-dica="${d}" points="${pts(v.real.length > 1 ? v.real : v.plano)}"/>`;
    }
    return `<svg class="grafico" viewBox="0 0 ${W} ${H}" role="img" aria-label="Viagens da linha ao longo do dia">${g}</svg>`;
  }

  function blocoLinha() {
    if (!detalhe) return "<p>A carregar a linha…</p>";
    const s = detalhe.sentidos[sentido] ?? detalhe.sentidos[0];
    if (!s) return "<p>Esta linha não tem viagens neste dia.</p>";
    const med = s.viagens.filter(v => v.duracao);
    return `<div class="escolha">${detalhe.sentidos.map((x, i) => `<button data-sentido="${i}" aria-pressed="${x === s}">Para ${esc(x.destino)}</button>`).join("")}</div>
      <div class="chave"><span><i class="traco" style="color:#a9b8c2"></i>Horário</span><span><i class="traco" style="color:#257de0"></i>Real</span></div>
      ${graficoMarcha(s)}
      ${med.length ? tabela(["Partida", "Demorou (min)", "Previsto (min)", "Diferença (min)"], med.map(v => [hora(v.partida), min(v.duracao[0]), min(v.duracao[1]), sinal(v.duracao[0] - v.duracao[1])]))
        : "<p>Ainda não há nenhuma viagem registada do princípio ao fim neste sentido.</p>"}`;
  }

  const COLS = [["nome", "Linha", l => +l.nome || 1e6], ["previstas", "Viagens previstas", l => l.previstas], ["vistas", "Registadas", l => l.vistas],
    ["mediana", "Desvio mediano (min)", l => l.pontualidade?.mediana], ["adiantado", "Adiantado", l => l.pontualidade?.adiantado],
    ["pontual", "À tabela", l => l.pontualidade?.pontual], ["atrasado", "Atrasado", l => l.pontualidade?.atrasado],
    ["real", "Duração real (min)", l => l.duracao?.real], ["prevista", "Duração prevista (min)", l => l.duracao?.prevista]];
  function tabelaLinhas() {
    const f = COLS.find(c => c[0] === ordem[0])[2];
    const ls = [...dados.linhas].sort((a, b) => { const x = f(a), y = f(b); return x == null ? (y == null ? 0 : 1) : y == null ? -1 : (x - y) * ordem[1]; });
    const pc = v => v == null ? "–" : num(v) + "%";
    return `<table><thead><tr>${COLS.map(([k, n], i) => `<th class="${i ? "" : "t"}" ${ordem[0] === k ? `aria-sort="${ordem[1] > 0 ? "ascending" : "descending"}"` : ""}><button data-ordem="${k}">${n}</button></th>`).join("")}</tr></thead><tbody>
      ${ls.map(l => `<tr class="clicavel ${l.linha === linha ? "activa" : ""}" data-linha="${esc(l.linha)}"><td class="t"><button class="ligacao">${esc(l.nome)}</button> ${esc(l.descricao)}</td><td>${l.previstas}</td><td>${l.vistas}</td><td>${sinal(l.pontualidade?.mediana)}</td><td>${pc(l.pontualidade?.adiantado)}</td><td>${pc(l.pontualidade?.pontual)}</td><td>${pc(l.pontualidade?.atrasado)}</td><td>${min(l.duracao?.real)}</td><td>${min(l.duracao?.prevista)}</td></tr>`).join("")}</tbody></table>`;
  }

  function desenhar() {
    const d = dados, p = d.total, horasReg = d.minutos / 60;
    const decorrido = Math.min(Date.now() / 1000, d.fim) - d.inicio;
    $("#conteudo").innerHTML = `
      <h2>${fmtDia(d.dia)}</h2>
      ${p ? `<p class="frase">${num(p.pontual)}% das passagens à tabela, ${num(p.adiantado)}% adiantadas e ${num(p.atrasado)}% atrasadas.</p>` : `<p class="frase">Ainda não há passagens registadas neste dia.</p>`}
      <p>${num(p?.n ?? 0)} passagens em paragens, em ${num(d.viagens_vistas)} das ${num(d.viagens_previstas)} viagens previstas. À tabela quer dizer entre 1 minuto antes e 5 minutos depois da hora publicada.</p>
      ${d.minutos * 60 < decorrido * .95 ? `<p class="aviso">Este dia só tem ${num(horasReg, 1)} horas de registo. Os valores referem-se apenas a esse período.</p>` : ""}
      <div class="par">
        <section><h2>Autocarros em circulação</h2><p>Média em cada hora.</p>
          <div class="chave"><span><i style="background:#257de0"></i>Registados</span><span><i class="traco" style="color:#10293b"></i>Previstos no horário</span></div>
          ${graficoHoras("autocarros")}${tabela(["Hora", "Registados", "Previstos"], d.horas.map(h => [h.hora + "h", num(h.reais, 1), num(h.previstos, 1)]))}</section>
        <section><h2>Pontualidade</h2><p>Passagens em paragens, pela hora publicada.</p>
          <div class="chave">${PONT.map(([k, n]) => `<span><i style="background:${COR[k]}"></i>${n}</span>`).join("")}</div>
          ${graficoHoras("pontualidade")}${tabela(["Hora", ...PONT.map(x => x[1]), "Desvio mediano (min)"], d.horas.filter(h => h.pontualidade).map(h => [h.hora + "h", ...PONT.map(([k]) => num(h.pontualidade[k]) + "%"), sinal(h.pontualidade.mediana)]))}</section>
      </div>
      <h2>Linhas</h2><p>Escolhe uma linha para veres as viagens dela. A duração só conta viagens registadas quase por inteiro.</p>
      <div class="tabela longa" id="tab-linhas">${tabelaLinhas()}</div>
      <h2 id="titulo-linha"></h2><p>Cada traço é uma viagem. Quanto mais deitado, mais devagar anda o autocarro.</p>
      <div id="bloco-linha"></div>
      <h2>Onde se perde mais tempo</h2><p>Troços entre paragens seguidas que demoram mais do que o horário prevê, com 3 ou mais passagens.</p>
      ${d.trocos.length ? `<div class="tabela"><table><tr><th class="t">De</th><th class="t">Para</th><th>Passagens</th><th>Tempo a mais (min)</th></tr>${d.trocos.map(t => `<tr><td class="t">${esc(t.de)}</td><td class="t">${esc(t.para)}</td><td>${t.n}</td><td>${sinal(t.perda)}</td></tr>`).join("")}</table></div>` : "<p>Ainda não há passagens suficientes.</p>"}`;
    pintarLinha();
  }
  const pintarLinha = () => {
    if (!$("#bloco-linha")) return;
    const l = App.linhas[linha];
    $("#titulo-linha").textContent = `Linha ${l?.nome ?? linha}`;
    $("#bloco-linha").innerHTML = blocoLinha();
  };
  async function escolher(id) {
    linha = id; sentido = 0; detalhe = null; pintarLinha();
    const topo = $("#tab-linhas").scrollTop;
    $("#tab-linhas").innerHTML = tabelaLinhas(); $("#tab-linhas").scrollTop = topo;
    const r = await pedir("linha", {id, dia: App.dia});
    if (linha === id) { detalhe = r; pintarLinha(); }
  }
  async function abrir() {
    const dia = App.dia;
    if (!dados) $("#conteudo").innerHTML = "<p>A calcular…</p>";
    try {
      const d = await pedir("analise", {dia});
      if (dia !== App.dia) return;
      dados = d;
      linha ??= [...d.linhas].sort((a, b) => b.vistas - a.vistas || b.previstas - a.previstas)[0]?.linha;
      desenhar();
      if (linha) await escolher(linha);
    } catch (e) { $("#conteudo").innerHTML = `<p class="aviso">Não foi possível ler os dados (${esc(e.message)}). Confirma que o programa está a correr e recarrega a página.</p>`; }
  }
  $("#conteudo").onclick = e => {
    const o = e.target.closest("[data-ordem]"), s = e.target.closest("[data-sentido]"), l = e.target.closest("[data-linha]");
    if (o) { const k = o.dataset.ordem; ordem = [k, ordem[0] === k ? -ordem[1] : k === "nome" ? 1 : -1]; $("#tab-linhas").innerHTML = tabelaLinhas(); }
    else if (s) { sentido = +s.dataset.sentido; pintarLinha(); }
    else if (l) escolher(l.dataset.linha).then(() => $("#titulo-linha").scrollIntoView({behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"}));
  };
  return {abrir, visivel: () => !$("#vista-analise").hidden};
})();

// ---- arranque
async function iniciar() {
  const dias = await pedir("dias");
  App.hoje = App.dia = dias[0];
  $("#dia").innerHTML = dias.map(d => `<option value="${d}">${d === App.hoje ? "Hoje" : fmtDia(d)}</option>`).join("");
  await Mapa.carregarDia();
}
$("#dia").onchange = e => { App.dia = e.target.value; Mapa.carregarDia(); if (Analise.visivel()) Analise.abrir(); };
(async () => {
  try {
    App.rede = await pedir("rede");
    App.linhas = Object.fromEntries(App.rede.linhas.map(l => [l.id, l]));
    Mapa.desenharRede(); Mapa.listarLinhas();
    await iniciar();
    let ocupado = false;
    const vigiar = async () => {
      if (ocupado || document.hidden || Analise.visivel()) return;
      ocupado = true;
      try { await Mapa.actualizar(); }
      catch { $("#estado").textContent = "Sem ligação ao programa. Confirma que está a correr."; }
      finally { ocupado = false; }
    };
    vigiar();
    document.addEventListener("visibilitychange", vigiar);
    setInterval(vigiar, 3000);
  } catch (e) { $("#estado").textContent = `Não foi possível carregar (${e.message}).`; }
})();
