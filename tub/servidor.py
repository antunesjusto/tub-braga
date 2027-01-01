"""Servidor local: páginas em tub/web e dados em /api/."""
import gzip
import json
import logging
import mimetypes
import re
import socket
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import analise, ligacoes
from .config import LISBOA
from .horario import inicio_servico
from .recolha import abrir_bd

log = logging.getLogger("tub")
WEB = Path(__file__).resolve().parent / "web"


def rede(h):
    """Todas as linhas com os percursos usados pelas viagens; "principal" é o mais frequente de cada sentido."""
    usados = {}
    for v in h.viagens.values():
        f = usados.setdefault(v["route_id"], {}).setdefault(v["direction_id"], {})
        f[v["shape_id"]] = f.get(v["shape_id"], 0) + 1
    linhas = []
    for l in sorted(h.linhas, key=lambda x: analise.ordem_linha(h, x)):
        percursos = [{"principal": forma == max(f, key=f.get), "pontos": h.formas[forma]}
                     for _, f in sorted(usados.get(l, {}).items()) for forma in f if forma in h.formas]
        paragens = sorted({p for v in h.viagens.values() if v["route_id"] == l
                           for p, _ in h.passagens.get(v["trip_id"], {}).values()})
        linhas.append({"id": l, **h.linhas[l], "percursos": percursos, "paragens": paragens})
    return {"linhas": linhas, "paragens": h.paragens}


def agora(bd, h, avancos):
    ts = bd.execute("SELECT max(ts) FROM posicoes").fetchone()[0]
    autocarros = []
    frente = avancos[1] if avancos[0] == ts else {}
    for v, viagem, linha, lat, lon, seq, par, atraso in bd.execute(
            "SELECT veiculo, viagem, linha, lat, lon, seq, paragem, atraso FROM posicoes WHERE ts=?", (ts,)):
        autocarros.append({"v": v, "viagem": viagem, "linha": linha, "lat": lat, "lon": lon, "atraso": atraso,
                           "destino": h.viagens.get(viagem, {}).get("trip_headsign", ""),
                           "paragem": par, "avanco": frente.get(v)})
    return {"ts": ts, "relogio": time.time(), "autocarros": autocarros}


def movimento(bd, h, dia):
    """Posições do dia inteiro, compactas: um registo por recolha."""
    ini, fim = analise.limites(dia)
    quadros = []
    for ts, v, viagem, linha, lat, lon, atraso, par in bd.execute(
            "SELECT ts, veiculo, viagem, linha, lat, lon, atraso, paragem FROM posicoes WHERE ts>=? AND ts<? ORDER BY ts",
            (ini, fim)):
        if not quadros or quadros[-1][0] != ts:
            quadros.append([ts, []])
        quadros[-1][1].append([v, linha, lat, lon, atraso, viagem, par])
    destinos = {q[5]: h.viagens.get(q[5], {}).get("trip_headsign", "") for _, qs in quadros for q in qs}
    return {"inicio": ini, "fim": fim, "quadros": quadros, "destinos": destinos}


def dias(bd):
    hoje = datetime.now(LISBOA).strftime("%Y%m%d")
    r = {datetime.fromtimestamp(t, LISBOA).strftime("%Y%m%d")
         for (t,) in bd.execute("SELECT min(ts) FROM recolhas GROUP BY ts/3600")}
    return sorted(r | {hoje}, reverse=True)


def ocupada(porta):
    """Há outro programa nesta porta? "localhost" pode ser IPv4 ou IPv6, por isso vê os dois."""
    for endereco in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((endereco, porta), timeout=0.5):
                return True
        except OSError:
            pass
    return False


def porta_livre(porta):
    for p in range(porta, min(porta + 50, 65536)):
        if not ocupada(p):
            return p
        log.info("A porta %d já está a ser usada por outro programa", p)
    raise SystemExit("Nenhuma porta livre. Escolhe outra com --porta.")


def ponto(texto):
    lat, lon = (float(x) for x in (texto or "").split(","))
    if not (41.3 < lat < 41.8 and -8.7 < lon < -8.1):
        raise ValueError("fora da zona de Braga")
    return lat, lon


def ligacao(rede_dia, dia, de, para):
    viagens = rede_dia.viagens(de, para)
    r = ligacoes.avaliar(viagens, ligacoes.metros(de, para))
    return {**r, "dia": dia, "base": inicio_servico(dia), "feriado": ligacoes.feriado(dia), "vespera": dia[4:] in ("1224", "1231"), "viagens": viagens,
            "sem_paragem": [n for n, p in (("partida", de), ("destino", para)) if not rede_dia.perto(p)]}


def servir(recolha, porta):
    porta = porta_livre(porta)
    cache = {}

    class Pedido(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def enviar(self, corpo, tipo, codigo=200):
            comprimir = len(corpo) > 1000 and "gzip" in self.headers.get("Accept-Encoding", "")
            if comprimir:
                corpo = gzip.compress(corpo, 5)
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-cache")
            if comprimir:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            url = urlparse(self.path)
            try:
                if url.path.startswith("/api/"):
                    return self.api(url.path[5:], {k: v[0] for k, v in parse_qs(url.query).items()})
                f = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
                if not f.is_relative_to(WEB) or not f.is_file():
                    return self.enviar(b"Nao encontrado", "text/plain", 404)
                self.enviar(f.read_bytes(), (mimetypes.guess_type(f.name)[0] or "application/octet-stream")
                            + "; charset=utf-8")
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                log.exception("pedido falhou: %s", self.path)
                self.enviar(b'{"erro":"falha interna"}', "application/json", 500)

        def api(self, nome, q):
            h = recolha.horario
            dia = q.get("dia") or datetime.now(LISBOA).strftime("%Y%m%d")
            if not re.fullmatch(r"20\d{6}", dia):
                return self.enviar(b'{"erro":"dia invalido"}', "application/json", 400)
            if nome == "rede":
                if cache.get("h") is not h:
                    cache.update(h=h, rede=json.dumps(rede(h), ensure_ascii=False).encode())
                return self.enviar(cache["rede"], "application/json")
            if nome == "ligacao":
                try:
                    de, para = ponto(q.get("de")), ponto(q.get("para"))
                    datetime.strptime(dia, "%Y%m%d")
                except ValueError:
                    return self.enviar(b'{"erro":"pontos ou dia invalidos"}', "application/json", 400)
                guardada = cache.get("dia")  # lido uma só vez: há pedidos em paralelo
                if not guardada or guardada[:2] != (h, dia):
                    guardada = cache["dia"] = (h, dia, ligacoes.Rede(h, dia))
                r = ligacao(guardada[2], dia, de, para)
                return self.enviar(json.dumps(r, ensure_ascii=False).encode(), "application/json")
            if nome == "traco":
                r = recolha.percursos.traco(q.get("viagem", ""), int(q["a"]), int(q["b"]))
                return self.enviar(json.dumps(r).encode(), "application/json")
            bd = abrir_bd()
            try:
                if nome == "agora":
                    recolha.mapa_visto = time.time()
                    r = agora(bd, h, recolha.avancos)
                elif nome == "dias":
                    r = dias(bd)
                elif nome == "movimento":
                    r = movimento(bd, h, dia)
                elif nome == "analise":
                    r = analise.dia_completo(bd, h, dia)
                elif nome == "linha" and q.get("id") in h.linhas:
                    r = analise.linha_no_dia(bd, h, dia, q["id"])
                else:
                    return self.enviar(b'{"erro":"desconhecido"}', "application/json", 404)
            finally:
                bd.close()
            self.enviar(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode(), "application/json")

    s = ThreadingHTTPServer(("127.0.0.1", porta), Pedido)
    log.info("Abre http://127.0.0.1:%d", porta)
    s.serve_forever()
