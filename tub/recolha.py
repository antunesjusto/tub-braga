"""Grava, a cada minuto, a posição dos autocarros e as passagens nas paragens."""
import logging
import sqlite3
import threading
import time

from google.transit import gtfs_realtime_pb2

from .config import BD, INTERVALO_MAPA_S, INTERVALO_S, URL_RT
from .horario import Horario, atualizar_zip, ir_buscar
from .percurso import Percursos

log = logging.getLogger("tub")

ESQUEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS posicoes(
  ts INTEGER, veiculo TEXT, viagem TEXT, linha TEXT, sentido INTEGER, dia TEXT,
  lat REAL, lon REAL, seq INTEGER, paragem TEXT, atraso INTEGER,
  PRIMARY KEY(ts, veiculo)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS passagens(
  dia TEXT, viagem TEXT, seq INTEGER, linha TEXT, paragem TEXT,
  hora INTEGER, previsto INTEGER, visto INTEGER,
  PRIMARY KEY(dia, viagem, seq)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS recolhas(ts INTEGER PRIMARY KEY, autocarros INTEGER, erro TEXT);
"""

# Uma previsão só conta como passagem se foi feita já perto da paragem.
ANTECEDENCIA_MAX_S = 150


def abrir_bd(caminho=BD):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    bd = sqlite3.connect(caminho, timeout=30)
    bd.executescript(ESQUEMA)
    return bd


def ler_feed(nome):
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(ir_buscar(URL_RT + nome + ".pb"))
    return feed


def guardar(bd, horario, posicoes, previsoes):
    """Grava um par de feeds. Devolve o número de autocarros."""
    proximas = {}
    agora = previsoes.header.timestamp or int(time.time())
    for e in previsoes.entity:
        t = e.trip_update.trip
        for i, s in enumerate(e.trip_update.stop_time_update):
            hora = s.arrival.time or s.departure.time
            previsto = horario.previsto(t.start_date, t.trip_id, s.stop_sequence)
            if not hora:
                continue
            hora = max(hora, agora)  # ainda está na lista, logo ainda não passou
            a_espera = previsto and s.stop_sequence <= 2 and agora < previsto
            if i == 0 and previsto and not a_espera:
                proximas[(t.start_date, t.trip_id)] = hora - previsto
            if hora - agora <= ANTECEDENCIA_MAX_S:
                # A última previsão antes de a paragem sair do feed é a hora de passagem.
                bd.execute("INSERT OR REPLACE INTO passagens VALUES(?,?,?,?,?,?,?,?)",
                           (t.start_date, t.trip_id, s.stop_sequence, t.route_id, s.stop_id,
                            hora, previsto, agora))
    ts = posicoes.header.timestamp or int(time.time())
    n = 0
    for e in posicoes.entity:
        v = e.vehicle
        if not (41.3 < v.position.latitude < 41.8 and -8.7 < v.position.longitude < -8.1):
            continue
        if v.timestamp and ts - v.timestamp > 600:
            continue  # sem sinal há mais de 10 minutos
        n += 1
        bd.execute("INSERT OR REPLACE INTO posicoes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (ts, v.vehicle.id, v.trip.trip_id, v.trip.route_id, v.trip.direction_id,
                    v.trip.start_date, round(v.position.latitude, 5), round(v.position.longitude, 5),
                    v.current_stop_sequence, v.stop_id,
                    proximas.get((v.trip.start_date, v.trip.trip_id))))
    bd.execute("INSERT OR REPLACE INTO recolhas VALUES(?,?,NULL)", (ts, n))
    bd.commit()
    return n


class Recolha:
    def __init__(self):
        atualizar_zip()
        self.horario = Horario()
        self.parar = threading.Event()

        self.percursos = Percursos(self.horario)
        self.avancos = (None, {})  # (ts, {veículo: posição prevista nos próximos segundos})
        self.mapa_visto = 0

    def estimar(self, posicoes):
        avancos = {}
        for e in posicoes.entity:
            v = e.vehicle
            a = self.percursos.avanco(v.trip.trip_id, v.position.latitude, v.position.longitude,
                                      v.current_stop_sequence, v.position.speed)
            if a:
                avancos[v.vehicle.id] = {"t0": v.timestamp or posicoes.header.timestamp, "pontos": a}
        self.avancos = (posicoes.header.timestamp, avancos)

    def uma_vez(self, bd):
        try:
            posicoes, previsoes = ler_feed("vehicle_positions"), ler_feed("trip_updates")
            n = guardar(bd, self.horario, posicoes, previsoes)
            log.info("%d autocarros", n)
        except Exception as erro:  # a recolha tem de sobreviver a falhas de rede
            bd.rollback()
            log.warning("recolha falhou: %s", erro)
            bd.execute("INSERT OR REPLACE INTO recolhas VALUES(?,NULL,?)", (int(time.time()), str(erro)))
            bd.commit()
            return
        try:
            self.estimar(posicoes)
        except Exception:  # a estimativa é só para o mapa; a gravação já está feita
            log.exception("estimativa falhou")

    def esperar(self, inicio, ate=None):
        """Espera pela próxima recolha; mais curta se alguém abrir o mapa entretanto."""
        while not self.parar.wait(1):
            agora = time.time()
            intervalo = INTERVALO_MAPA_S if agora - self.mapa_visto < 20 else INTERVALO_S
            if agora - inicio >= intervalo or (ate and agora >= ate):
                return

    def correr(self, ate=None):
        """Grava até ser interrompido ou até ao instante `ate`."""
        bd = abrir_bd()
        while not self.parar.is_set():
            inicio = time.time()
            if ate and inicio >= ate:
                break
            self.uma_vez(bd)
            try:
                if atualizar_zip():
                    self.horario = Horario()
                    self.percursos = Percursos(self.horario)
            except Exception as erro:
                log.warning("horário não recarregado: %s", erro)
            self.esperar(inicio, ate)
        bd.close()


def juntar(ficheiros, destino=BD):
    """Junta gravações parciais, por ordem, na base de dados de destino."""
    bd = abrir_bd(destino)
    for f in ficheiros:
        bd.execute("ATTACH ? AS parte", (str(f),))
        for t in ("posicoes", "passagens", "recolhas"):
            # Numa passagem repetida vale a observação mais recente.
            onde = ("WHERE NOT EXISTS (SELECT 1 FROM main.passagens m WHERE m.dia=p.dia AND m.viagem=p.viagem "
                    "AND m.seq=p.seq AND m.visto>p.visto)") if t == "passagens" else ""
            bd.execute(f"INSERT OR REPLACE INTO main.{t} SELECT * FROM parte.{t} p {onde}")
        bd.commit()
        bd.execute("DETACH parte")
    n = bd.execute("SELECT count(DISTINCT ts/60) FROM recolhas WHERE autocarros IS NOT NULL").fetchone()[0]
    bd.close()
    return n
