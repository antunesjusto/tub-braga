"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const pedir = async (nome, q = {}) => {
  const r = await fetch(`api/${nome}?${new URLSearchParams(q)}`);
  if (!r.ok) throw new Error(`${nome}: ${r.status}`);
  return r.json();
};
const fmtHora = new Intl.DateTimeFormat("pt-PT", {timeZone: "Europe/Lisbon", hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
const hora = ts => fmtHora.format(ts * 1000);
const fmtDia = d => `${+d.slice(6)}/${d.slice(4, 6)}/${d.slice(0, 4)}`;
const num = (x, c = 0) => x == null ? "–" : x.toLocaleString("pt-PT", {minimumFractionDigits: c, maximumFractionDigits: c});
const estadoDe = a => a == null ? "sem" : a < -60 ? "adiantado" : a > 300 ? "atrasado" : "pontual";
const textoAtraso = a => {
  if (a == null) return "Sem previsão neste momento";
  const m = Math.round(Math.abs(a) / 60);
  return m === 0 ? "À hora certa" : `${m} min ${a < 0 ? "adiantado" : "atrasado"}`;
};
const COR = {adiantado: "#257de0", pontual: "#4b5b67", atrasado: "#dc3c3d"};

// Legendas flutuantes: qualquer elemento com data-dica.
const dica = $("#dica");
const mostrarDica = (alvo, x, y) => {
  if (!alvo) { dica.hidden = true; return; }
  dica.textContent = alvo.dataset.dica;
  dica.hidden = false;
  dica.style.left = Math.max(4, Math.min(x + 14, innerWidth - dica.offsetWidth - 8)) + "px";
  dica.style.top = Math.max(4, Math.min(y + 14, innerHeight - dica.offsetHeight - 8)) + "px";
};
document.addEventListener("pointermove", e => mostrarDica(e.target.closest?.("[data-dica]"), e.clientX, e.clientY));

const App = {dia: null, hoje: null, rede: null, linhas: {}};

function mudarVista(v) {
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-pressed", b.dataset.vista === v));
  $("#vista-mapa").hidden = v === "analise";
  $("#vista-mapa").classList.toggle("viagem", v === "viagem");
  $("#painel-linhas").hidden = v !== "mapa";
  $("#painel-viagem").hidden = v !== "viagem";
  $(".dia").hidden = v === "viagem";
  Viagem.activar(v === "viagem");
  $("#vista-analise").hidden = v !== "analise";
  if (v === "analise") Analise.abrir(); else Mapa.redimensionar();
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => mudarVista(b.dataset.vista));
