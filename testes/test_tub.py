import io
import socket
import sqlite3
import tempfile
import unittest
import zipfile
from collections import defaultdict
from pathlib import Path
from unittest import mock

from google.transit import gtfs_realtime_pb2

from tub import analise, ligacoes, recolha, servidor
from tub import horario as modulo_horario
from tub.horario import Horario, inicio_servico
from tub.percurso import HORIZONTE_S, Percursos

DIA = "20261230"
BASE = inicio_servico(DIA)


def horario():
    h = Horario.__new__(Horario)
    h.linhas = {"2": {"nome": "2", "descricao": "A - C"}}
    h.paragens = {p: (p, 41.55, -8.42) for p in "ABC"}
    h.viagens = {"2_1": {"trip_id": "2_1", "route_id": "2", "service_id": "1", "direction_id": "0", "trip_headsign": "C"}}
    h.passagens = {"2_1": {1: ("A", 36000), 2: ("B", 36300), 3: ("C", 36600)}}
    h.calendario = [{"service_id": "1", "start_date": "20261201", "end_date": "20261231",
                     **{d: "1" for d in ("monday", "tuesday", "wednesday", "thursday", "friday")},
                     "saturday": "0", "sunday": "0"}]
    h.excecoes = defaultdict(dict, {"20261225": {"1": "2"}})
    return h


def feeds(ts, previsoes, lat=41.55):
    pos, tu = gtfs_realtime_pb2.FeedMessage(), gtfs_realtime_pb2.FeedMessage()
    for f in (pos, tu):
        f.header.gtfs_realtime_version = "2.0"
        f.header.timestamp = ts
    e = pos.entity.add(id="1")
    e.vehicle.trip.trip_id, e.vehicle.trip.start_date, e.vehicle.trip.route_id = "2_1", DIA, "2"
    e.vehicle.vehicle.id = "424"
    e.vehicle.position.latitude, e.vehicle.position.longitude = lat, -8.42
    e = tu.entity.add(id="1")
    e.trip_update.trip.trip_id, e.trip_update.trip.start_date, e.trip_update.trip.route_id = "2_1", DIA, "2"
    for seq, hora in previsoes:
        s = e.trip_update.stop_time_update.add(stop_sequence=seq, stop_id="ABC"[seq - 1])
        s.arrival.time = hora
    return pos, tu


class Testes(unittest.TestCase):
    def setUp(self):
        self.h, self.bd = horario(), sqlite3.connect(":memory:")
        self.addCleanup(self.bd.close)
        self.bd.executescript(recolha.ESQUEMA)

    def gravar(self, ts, previsoes, **k):
        return recolha.guardar(self.bd, self.h, *feeds(ts, previsoes, **k))

    def test_calendario(self):
        self.assertEqual(len(self.h.viagens_do_dia(DIA)), 1)
        self.assertEqual(self.h.viagens_do_dia("20261225"), [])  # feriado
        self.assertEqual(self.h.viagens_do_dia("20261227"), [])  # domingo

    def test_passagem_e_a_ultima_previsao(self):
        t = BASE + 36000
        self.gravar(t + 30, [(1, t + 60), (2, t + 500), (3, t + 900)])
        self.gravar(t + 450, [(2, t + 480), (3, t + 880)])
        self.gravar(t + 850, [(3, t + 900)])
        # a 3.ª paragem ainda está no feed: não conta
        self.assertEqual([p[2] - t for p in analise.passagens_do_dia(self.bd, DIA)["2_1"]], [60, 480])
        self.bd.execute("INSERT INTO recolhas VALUES(?,0,NULL)", (t + 960,))
        ps = analise.passagens_do_dia(self.bd, DIA)["2_1"]
        self.assertEqual(analise.duracao(self.h, "2_1", ps), (840, 600))
        d = analise.dia_completo(self.bd, self.h, DIA)
        self.assertEqual(d["total"]["mediana"], 180)
        self.assertEqual(d["linhas"][0]["duracao"], {"n": 1, "real": 840, "prevista": 600})
        self.assertEqual(len(analise.linha_no_dia(self.bd, self.h, DIA, "2")["sentidos"][0]["viagens"][0]["real"]), 3)

    def test_juntar_partes(self):
        t = BASE + 36000
        with tempfile.TemporaryDirectory() as d:
            partes = []
            for i, (ts, hora) in enumerate([(t, t + 100), (t + 60, t + 130)]):
                partes.append(Path(d) / f"{i}.sqlite")
                bd = recolha.abrir_bd(partes[-1])
                recolha.guardar(bd, self.h, *feeds(ts, [(1, hora)]))
                bd.close()
            for ordem in (partes, partes[::-1]):
                destino = Path(d) / f"junto{ordem is partes}.sqlite"
                self.assertEqual(recolha.juntar(ordem, destino), 2)
                bd = sqlite3.connect(destino)
                self.assertEqual(bd.execute("SELECT hora FROM passagens").fetchall(), [(t + 130,)])
                bd.close()

    def test_avanco_segue_o_percurso(self):
        self.h.formas = {"f": [(41.55, -8.42), (41.55, -8.41), (41.56, -8.41)]}  # leste, depois norte
        self.h.paragens = {"A": ("A", 41.55, -8.42), "B": ("B", 41.55, -8.41), "C": ("C", 41.56, -8.41)}
        self.h.viagens["2_1"]["shape_id"] = "f"
        p = Percursos(self.h)
        a = p.avanco("2_1", 41.5501, -8.4102, 2, 5)
        self.assertEqual(a[0], [0.0, 41.55, -8.4102])
        self.assertEqual(a[1][1:], [41.55, -8.41])                     # passa na esquina
        self.assertAlmostEqual(a[-1][0], HORIZONTE_S, delta=1)
        self.assertGreater(a[-1][1], 41.55)
        self.assertEqual(len(p.avanco("2_1", 41.55, -8.415, 2, 0)), 1)  # parado
        self.assertLessEqual(p.avanco("2_1", 41.5599, -8.41, 3, 8)[-1][1], 41.56)  # não passa do fim
        self.assertIsNone(p.avanco("2_1", 41.60, -8.41, 2, 5))          # fora do percurso
        self.assertIsNone(p.avanco("outra", 41.55, -8.41, 2, 5))

    def test_minutos_nao_contam_a_dobrar(self):
        t = BASE + 36000
        self.gravar(t, [(1, t + 60)])
        self.gravar(t + 30, [(1, t + 60)])
        self.assertEqual(analise.dia_completo(self.bd, self.h, DIA)["minutos"], 1)

    def test_salta_porta_ocupada(self):
        with socket.create_server(("127.0.0.1", 0)) as s:
            porta = s.getsockname()[1]
            self.assertTrue(servidor.ocupada(porta))
            self.assertGreater(servidor.porta_livre(porta), porta)

    def test_a_espera_da_partida_nao_e_adiantado(self):
        self.gravar(BASE + 35000, [(1, BASE + 35010)])
        self.assertIsNone(self.bd.execute("SELECT atraso FROM posicoes").fetchone()[0])

    def test_previsao_ultrapassada(self):
        t = BASE + 36300
        self.gravar(t + 400, [(2, t + 100)])
        self.assertEqual(self.bd.execute("SELECT atraso FROM posicoes").fetchone()[0], 400)

    def test_posicao_fora_de_braga(self):
        self.assertEqual(self.gravar(BASE + 36000, [(1, BASE + 36000)], lat=0.0), 0)

    def test_limites_na_mudanca_de_hora(self):
        horas = lambda d: (lambda i, f: (f - i) / 3600)(*analise.limites(d))
        self.assertEqual((horas("20260329"), horas(DIA), horas("20261025")), (23, 24, 25))

    def rede_ab(self):
        """Linha 1: A-B-C, de hora a hora; linha 2: C-D, 5 min depois de a 1 chegar a C."""
        h = self.h
        h.paragens = {p: (p, 41.50 + 0.02 * i, -8.42) for i, p in enumerate("ABCD")}
        h.viagens, h.passagens = {}, {}
        for k in range(6, 21):
            for linha, plano in (("1", {1: ("A", k * 3600), 2: ("B", k * 3600 + 300), 3: ("C", k * 3600 + 600)}),
                                 ("2", {1: ("C", k * 3600 + 900), 2: ("D", k * 3600 + 1200)})):
                v = f"{linha}_{k}"
                h.viagens[v] = {"trip_id": v, "route_id": linha, "service_id": "1"}
                h.passagens[v] = plano
        return ligacoes.Rede(h, DIA)

    def test_ligacao_directa_e_com_transbordo(self):
        r = self.rede_ab()
        a, c, d = r.paragens["A"], r.paragens["C"], r.paragens["D"]
        directas = r.viagens(a, c)
        self.assertEqual(len(directas), 15)
        self.assertEqual([e["linha"] for e in directas[0]["etapas"]], ["1"])
        v = r.viagens(a, d)[0]
        self.assertEqual((v["sai"], v["chega"]), (6 * 3600, 6 * 3600 + 1200))
        self.assertEqual([(e["linha"], e["de"], e["para"]) for e in v["etapas"]], [("1", "A", "C"), ("2", "C", "D")])
        self.assertEqual(r.viagens(d, a), [])                 # não há autocarros no sentido inverso
        self.assertEqual(r.viagens((41.7, -8.2), a), [])      # longe de tudo

    def test_veredicto(self):
        r = self.rede_ab()
        a, b, c = (r.paragens[p] for p in "ABC")
        x = ligacoes.avaliar(r.viagens(a, c), ligacoes.metros(a, c))
        self.assertEqual((x["nivel"], x["notas"]), ("dificil", [0, 2, 0, 0]))  # só de hora a hora
        self.assertEqual(ligacoes.avaliar([], 5000)["nivel"], "sem")
        self.assertEqual(ligacoes.avaliar(r.viagens(a, b), 500)["nivel"], "a_pe")

    def test_feriados(self):
        for d in ("20270101", "20270326", "20270328", "20270527", "20270624", "20261225"):
            self.assertTrue(ligacoes.feriado(d), d)
        self.assertFalse(ligacoes.feriado("20261230"))

    def test_horario_invalido_e_repetido(self):
        bom = io.BytesIO()
        with zipfile.ZipFile(bom, "w") as z:
            z.writestr("trips.txt", "x")
        with tempfile.TemporaryDirectory() as pasta, \
                mock.patch.object(modulo_horario, "GTFS_ZIP", Path(pasta) / "h.zip"), \
                mock.patch.object(modulo_horario.time, "sleep") as dormir, \
                mock.patch.object(modulo_horario, "ir_buscar", side_effect=[b"<html>", b"<html>", bom.getvalue()]):
            self.assertTrue(modulo_horario.atualizar_zip())
            self.assertTrue(modulo_horario.GTFS_ZIP.exists())
            self.assertEqual(dormir.call_count, 2)


if __name__ == "__main__":
    unittest.main()
