"""Horário oficial dos TUB (GTFS): linhas, paragens, percursos e viagens."""
import csv
import io
import logging
import time
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta

from .config import AGENTE, GTFS_ZIP, LISBOA, URL_GTFS

log = logging.getLogger("tub")


def ir_buscar(url, limite=30):
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(pedido, timeout=limite) as r:
        return r.read()


def segundos(hms):
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def inicio_servico(dia):
    """Instante de referência das horas GTFS de um dia (AAAAMMDD): meio-dia menos 12 h."""
    meio_dia = datetime(int(dia[:4]), int(dia[4:6]), int(dia[6:]), 12, tzinfo=LISBOA)
    return int(meio_dia.timestamp()) - 12 * 3600


def atualizar_zip(max_idade_h=24):
    """Descarrega o GTFS se faltar ou estiver velho. Sem rede, usa a cópia existente."""
    if GTFS_ZIP.exists() and time.time() - GTFS_ZIP.stat().st_mtime < max_idade_h * 3600:
        return False
    for espera in (15, 60, 180, 300, None):
        try:
            conteudo = ir_buscar(URL_GTFS, 90)
            zipfile.ZipFile(io.BytesIO(conteudo)).getinfo("trips.txt")
            break
        except Exception as erro:  # o servidor às vezes devolve outra coisa durante alguns minutos
            if GTFS_ZIP.exists():
                log.warning("GTFS não atualizado (%s); continuo com a cópia local", erro)
                return False
            if espera is None:
                raise
            log.warning("Horário indisponível (%s); nova tentativa daqui a %d s", erro, espera)
            time.sleep(espera)
    GTFS_ZIP.parent.mkdir(parents=True, exist_ok=True)
    temp = GTFS_ZIP.with_suffix(".tmp")
    temp.write_bytes(conteudo)
    temp.replace(GTFS_ZIP)
    return True


class Horario:
    def __init__(self, caminho=GTFS_ZIP):
        with zipfile.ZipFile(caminho) as z:
            def ler(nome):
                texto = io.StringIO(z.read(nome).decode("utf-8-sig"))
                return csv.DictReader(texto, skipinitialspace=True)

            self.linhas = {r["route_id"]: {"nome": r["route_short_name"],
                                           "descricao": r["route_long_name"]}
                           for r in ler("routes.txt")}
            self.paragens = {r["stop_id"]: (r["stop_name"], float(r["stop_lat"]), float(r["stop_lon"]))
                             for r in ler("stops.txt")}
            self.viagens = {r["trip_id"]: r for r in ler("trips.txt")}
            formas = defaultdict(list)
            for r in ler("shapes.txt"):
                formas[r["shape_id"]].append((int(r["shape_pt_sequence"]),
                                              round(float(r["shape_pt_lat"]), 5),
                                              round(float(r["shape_pt_lon"]), 5)))
            self.formas = {k: [(a, b) for _, a, b in sorted(v)] for k, v in formas.items()}
            passagens = defaultdict(list)
            for r in ler("stop_times.txt"):
                passagens[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"],
                                                segundos(r["arrival_time"])))
            # viagem -> {sequência: (paragem, segundos desde o início do dia de serviço)}
            self.passagens = {k: {s: (p, t) for s, p, t in sorted(v)} for k, v in passagens.items()}
            self.calendario = list(ler("calendar.txt"))
            self.excecoes = defaultdict(dict)
            for r in ler("calendar_dates.txt"):
                self.excecoes[r["date"]][r["service_id"]] = r["exception_type"]

    def previsto(self, dia, viagem, seq):
        p = self.passagens.get(viagem, {}).get(seq)
        return inicio_servico(dia) + p[1] if p else None

    def servicos(self, dia):
        d = date(int(dia[:4]), int(dia[4:6]), int(dia[6:]))
        nome = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[d.weekday()]
        ativos = {c["service_id"] for c in self.calendario
                  if c[nome] == "1" and c["start_date"] <= dia <= c["end_date"]}
        for s, tipo in self.excecoes.get(dia, {}).items():
            ativos.add(s) if tipo == "1" else ativos.discard(s)
        return ativos

    def viagens_do_dia(self, dia):
        ativos = self.servicos(dia)
        return [v for v in self.viagens.values()
                if v["service_id"] in ativos and v["trip_id"] in self.passagens]


def dia_anterior(dia):
    return (datetime.strptime(dia, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")
