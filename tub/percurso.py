"""Estima o avanço de cada autocarro ao longo do seu percurso, entre dois sinais de GPS."""
from bisect import bisect_left, bisect_right
from math import cos, hypot, radians

M_LAT = 111_195
M_LON = M_LAT * cos(radians(41.55))
DESVIO_MAX_M = 80     # mais longe do percurso do que isto, não se estima
HORIZONTE_S = 60      # basta estimar até ao sinal seguinte
# Medido em 389 casos reais (30/12/2026): a 30 s do último sinal, avançar à velocidade do GPS com este
# limite deixa o autocarro a 51 m da posição verdadeira (mediana), contra 80 m se ficasse parado.
# Seguir as previsões de chegada dos TUB deu pior resultado.
VELOCIDADE_MAX = 8    # m/s


def _projetar(forma, dist, ponto, ini, fim):
    """Ponto da forma mais próximo, entre as distâncias ini e fim: (distância ao longo, desvio)."""
    melhor = (None, float("inf"))
    for i in range(max(0, bisect_right(dist, ini) - 1), len(forma) - 1):
        if dist[i] > fim:
            break
        (y1, x1), (y2, x2) = forma[i], forma[i + 1]
        dx, dy = (x2 - x1) * M_LON, (y2 - y1) * M_LAT
        px, py = (ponto[1] - x1) * M_LON, (ponto[0] - y1) * M_LAT
        n = dx * dx + dy * dy
        f = max(0, min(1, (px * dx + py * dy) / n)) if n else 0
        d = hypot(px - f * dx, py - f * dy)
        if d < melhor[1]:
            melhor = (max(ini, min(fim, dist[i] + f * (dist[i + 1] - dist[i]))), d)
    return melhor


class Percursos:
    def __init__(self, horario):
        self.h = horario
        self._viagens = {}

    def _viagem(self, viagem):
        """(forma, distâncias acumuladas, {seq: distância da paragem}); None se não houver percurso."""
        if viagem in self._viagens:
            return self._viagens[viagem]
        v, r = self.h.viagens.get(viagem), None
        forma = v and self.h.formas.get(v["shape_id"])
        if forma and len(forma) > 1:
            dist = [0.0]
            for (y1, x1), (y2, x2) in zip(forma, forma[1:]):
                dist.append(dist[-1] + hypot((x2 - x1) * M_LON, (y2 - y1) * M_LAT))
            paragens, s, antes = {}, 0.0, None
            for seq, (p, _) in self.h.passagens.get(viagem, {}).items():
                _, lat, lon = self.h.paragens[p]
                reta = hypot((lat - antes[0]) * M_LAT, (lon - antes[1]) * M_LON) if antes else 0
                # Janela limitada: alguns percursos passam duas vezes na mesma rua.
                onde, desvio = _projetar(forma, dist, (lat, lon), s, s + 3 * reta + 500)
                if onde is not None and desvio <= DESVIO_MAX_M:
                    paragens[seq] = s = onde
                antes = (lat, lon)
            r = (forma, dist, paragens)
        self._viagens[viagem] = r
        return r

    def traco(self, viagem, seq1, seq2):
        """Pontos do percurso entre duas paragens de uma viagem (linha recta entre paragens, se faltar)."""
        v, plano, meio = self._viagem(viagem), self.h.passagens.get(viagem, {}), None
        if v and seq1 in plano and seq2 in plano:
            forma, dist, paragens = v
            s1, s2 = paragens.get(seq1), paragens.get(seq2)
            if s1 is None or s2 is None:  # procura em todo o percurso
                s1, d1 = _projetar(forma, dist, self.h.paragens[plano[seq1][0]][1:], 0, dist[-1])
                s2, d2 = _projetar(forma, dist, self.h.paragens[plano[seq2][0]][1:], s1, dist[-1])
                if s2 is None or max(d1, d2) > DESVIO_MAX_M:
                    s1 = None
            if s1 is not None:
                meio = [list(p) for p in forma[bisect_right(dist, s1):bisect_left(dist, s2)]]
        pontos = [list(self.h.paragens[p][1:]) for s, (p, _) in plano.items() if seq1 <= s <= seq2]
        return pontos if meio is None or not pontos else [pontos[0], *meio, pontos[-1]]

    def avanco(self, viagem, lat, lon, seq, velocidade):
        """Posição estimada nos próximos segundos, a avançar pelo percurso: [[segundos, lat, lon], ...].

        `seq` é a próxima paragem. Devolve None se o autocarro não estiver no percurso conhecido.
        """
        v = self._viagem(viagem)
        if not v:
            return None
        forma, dist, paragens = v
        aqui, desvio = _projetar(forma, dist, (lat, lon), paragens.get(seq - 1, 0), paragens.get(seq, dist[-1]))
        if aqui is None or desvio > DESVIO_MAX_M:
            return None
        vel = max(0.0, min(VELOCIDADE_MAX, velocidade))
        fim = min(dist[-1], aqui + vel * HORIZONTE_S)

        def ponto(s):
            i = min(max(bisect_right(dist, s) - 1, 0), len(forma) - 2)
            f = (s - dist[i]) / ((dist[i + 1] - dist[i]) or 1)
            return [round((s - aqui) / vel, 1) if vel else 0,
                    *(round(forma[i][k] + f * (forma[i + 1][k] - forma[i][k]), 6) for k in (0, 1))]

        if fim - aqui < 1:
            return [ponto(aqui)]
        return [ponto(s) for s in (aqui, *dist[bisect_right(dist, aqui):bisect_left(dist, fim)], fim)]
