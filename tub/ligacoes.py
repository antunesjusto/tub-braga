"""Como ir de um ponto a outro de autocarro, segundo o horário oficial.

Calcula de uma vez todas as boas viagens do dia (algoritmo RAPTOR, das partidas mais tardias para as
mais cedo): nenhuma outra sai mais tarde, chega mais cedo e tem menos transbordos.
"""
from collections import defaultdict
from datetime import date, timedelta
from math import cos, hypot, radians
from statistics import median

M_LAT = 111_195
M_LON = M_LAT * cos(radians(41.55))
A_PE_MAX_M = 800          # em linha recta, até à primeira paragem e desde a última
TRANSBORDO_MAX_M = 250    # em linha recta, entre paragens
RODEIO = 1.3              # as ruas são mais compridas do que a linha recta
PASSO_MS = 1.25           # 4,5 km/h
MARGEM_S = 120            # folga mínima para mudar de autocarro
MAX_AUTOCARROS = 3
DURACAO_MAX_S = 3 * 3600
CUSTO_TRANSBORDO_S = 600  # um transbordo só compensa se poupar 10 minutos
INF = float("inf")


def metros(a, b):
    return hypot((a[0] - b[0]) * M_LAT, (a[1] - b[1]) * M_LON)


def a_pe(m):
    return round(m * RODEIO / PASSO_MS)


def feriado(dia):
    """Feriado nacional ou de Braga (o horário oficial não os distingue)."""
    d = date(int(dia[:4]), int(dia[4:6]), int(dia[6:]))
    a, b, c = d.year % 19, d.year // 100, d.year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    pascoa = date(d.year, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)
    return (d.month, d.day) in {(1, 1), (4, 25), (5, 1), (6, 10), (6, 24), (8, 15), (10, 5), (11, 1), (12, 1),
                                (12, 8), (12, 25)} or d in {pascoa, pascoa - timedelta(2), pascoa + timedelta(60)}


class Rede:
    """Viagens de um dia, agrupadas por sequência de paragens."""

    def __init__(self, horario, dia):
        self.paragens = {p: (v[1], v[2]) for p, v in horario.paragens.items()}
        grupos = defaultdict(list)
        for v in horario.viagens_do_dia(dia):
            plano = horario.passagens[v["trip_id"]]
            grupos[tuple(p for p, _ in plano.values())].append(
                (tuple(t for _, t in plano.values()), v["trip_id"], v["route_id"], tuple(plano)))
        self.padroes = []  # (paragens, viagens por ordem, sem ultrapassagens)
        for paragens, viagens in grupos.items():
            filas = []
            for v in sorted(viagens):
                fila = next((f for f in filas if all(x <= y for x, y in zip(f[-1][0], v[0]))), None)
                if fila is None:
                    filas.append(fila := [])
                fila.append(v)
            self.padroes += [(paragens, f) for f in filas]
        self.por_paragem = defaultdict(list)
        for i, (paragens, _) in enumerate(self.padroes):
            for k, p in enumerate(paragens):
                self.por_paragem[p].append((i, k))
        usadas = {p: self.paragens[p] for p in self.por_paragem}
        lado, celulas = TRANSBORDO_MAX_M, defaultdict(list)
        chave = lambda c: (int(c[0] * M_LAT // lado), int(c[1] * M_LON // lado))
        for p, c in usadas.items():
            celulas[chave(c)].append(p)
        self.vizinhas = {}
        for p, c in usadas.items():
            i, j = chave(c)
            perto = ((q, metros(c, usadas[q])) for x in (i - 1, i, i + 1) for y in (j - 1, j, j + 1)
                     for q in celulas.get((x, y), ()) if q != p)
            self.vizinhas[p] = [(q, a_pe(m)) for q, m in perto if m <= lado]

    def perto(self, ponto):
        d = {p: metros(ponto, self.paragens[p]) for p in self.por_paragem}
        return {p: a_pe(m) for p, m in d.items() if m <= A_PE_MAX_M}

    def viagens(self, origem, destino):
        """Todas as boas viagens do dia: [{sai, chega, etapas}], por hora de saída."""
        inicio, fim = self.perto(origem), self.perto(destino)
        if not inicio or not fim:
            return []
        # hora de saída -> paragens onde se apanha um autocarro saindo exactamente a essa hora
        partidas = defaultdict(set)
        for p, s in inicio.items():
            for i, k in self.por_paragem[p]:
                if k < len(self.padroes[i][0]) - 1:
                    for v in self.padroes[i][1]:
                        partidas[v[0][k] - s].add(p)
        # melhor[n][paragem] = (chegada, etapas em lista ligada, veio a pé?) com n autocarros
        melhor = [{} for _ in range(MAX_AUTOCARROS + 1)]
        custo_fim = INF  # melhor chegada + custo dos transbordos, entre as viagens já achadas
        # Tempo que falta, no mínimo, de cada paragem ao destino (72 km/h, com 1 min de arredondamento).
        falta = {p: max(0, metros(self.paragens[p], destino) / 20 - 60) for p in self.por_paragem}
        achadas = []
        for sai in sorted(partidas, reverse=True):
            limite = sai + DURACAO_MAX_S
            marcadas = {p: (sai + inicio[p], None, True) for p in partidas[sai]}
            for n in range(1, MAX_AUTOCARROS + 1):
                tecto = min(limite, custo_fim - CUSTO_TRANSBORDO_S * n)
                feitas = melhor[1:n + 1]
                fila = {}
                for p in marcadas:
                    for i, k in self.por_paragem[p]:
                        if k < fila.get(i, INF):
                            fila[i] = k
                novas = {}
                for i, k0 in fila.items():
                    paragens, viagens = self.padroes[i]
                    atual, onde, antes = None, None, None
                    for k in range(k0, len(paragens)):
                        p = paragens[k]
                        if atual is not None:
                            t = viagens[atual][0][k]
                            if (t + falta[p] < tecto and (p not in novas or t < novas[p][0])
                                    and all(p not in m or t < m[p][0] for m in feitas)):
                                v = viagens[atual]
                                novas[p] = (t, (antes, (v[1], v[2], onde, k, v[3][onde], v[3][k],
                                                        paragens[onde], p, v[0][onde], t)), False)
                        e = marcadas.get(p)
                        if e and k < len(paragens) - 1:
                            pronto = e[0] if n == 1 else e[0] + MARGEM_S
                            ult = len(viagens) if atual is None else atual
                            if atual is None or viagens[atual - 1][0][k] >= pronto and atual > 0:
                                a, b = 0, ult
                                while a < b:
                                    m = (a + b) // 2
                                    a, b = (a, m) if viagens[m][0][k] >= pronto else (m + 1, b)
                                if a < ult:
                                    atual, onde, antes = a, k, e[1]
                a_andar = {}
                for p, (t, etapas, _) in novas.items():
                    for q, s in self.vizinhas[p]:
                        if (t + s < min(novas.get(q, (INF,))[0], a_andar.get(q, (INF,))[0])
                                and all(q not in m or t + s < m[q][0] for m in feitas)):
                            a_andar[q] = (t + s, etapas, True)
                for p, e in novas.items():
                    melhor[n][p] = e
                    if p in fim and e[0] + fim[p] <= limite:
                        custo = e[0] + fim[p] + CUSTO_TRANSBORDO_S * n
                        if custo < custo_fim:
                            custo_fim = custo
                            achadas.append((e[0] + fim[p], n, e[1]))
                for p, e in a_andar.items():
                    melhor[n][p] = e
                marcadas = {**novas, **a_andar}
                if not marcadas:
                    break
        return self._escolher(achadas, inicio, fim)

    def _escolher(self, achadas, inicio, fim):
        unicas = {}
        for chega, n, etapas in achadas:
            lista = []
            while etapas:
                etapas, e = etapas
                lista.append(e)
            lista.reverse()
            sai = lista[0][8] - inicio[lista[0][6]]
            unicas[(sai, chega, n)] = lista
        # Fica quem não é dominado, contando 10 min por cada transbordo.
        ordem = sorted(unicas, key=lambda x: (-x[0], x[1] + CUSTO_TRANSBORDO_S * x[2]))
        boas, custo = [], INF
        for sai, chega, n in ordem:
            c = chega + CUSTO_TRANSBORDO_S * n
            if c < custo:
                custo = c
                boas.append((sai, chega, unicas[(sai, chega, n)]))
        return [{"sai": s, "chega": c, "a_pe": inicio[l[0][6]] + fim[l[-1][7]]
                 + sum(self._entre(a[7], b[6]) for a, b in zip(l, l[1:])),
                 "etapas": [{"viagem": e[0], "linha": e[1], "seqs": [e[4], e[5]], "de": e[6], "para": e[7],
                             "parte": e[8], "chega": e[9]} for e in l]} for s, c, l in reversed(boas)]

    def _entre(self, p, q):
        return 0 if p == q else a_pe(metros(self.paragens[p], self.paragens[q]))


def avaliar(viagens, recta_m):
    """Resumo do dia e veredicto, com base no período das 7h às 20h."""
    direto_a_pe = a_pe(recta_m)
    dia = [v for v in viagens if 7 * 3600 <= v["sai"] < 20 * 3600]
    r = {"a_pe": direto_a_pe, "por_hora": [sum(v["sai"] // 3600 % 24 == h for v in viagens) for h in range(24)]}
    if direto_a_pe <= 15 * 60:
        return {**r, "nivel": "a_pe"}
    if not dia:
        return {**r, "nivel": "so_fora_de_horas" if viagens else "sem"}
    # Espera: tempo até à próxima boa viagem, para quem chega a qualquer minuto do período.
    saidas, i, espera = [v["sai"] for v in viagens], 0, []
    for t in range(7 * 3600, 20 * 3600, 60):
        while i < len(saidas) and saidas[i] < t:
            i += 1
        espera.append(saidas[i] - t if i < len(saidas) else 4 * 3600)
    duracao, transb = median(v["chega"] - v["sai"] for v in dia), median(len(v["etapas"]) - 1 for v in dia)
    andar, intervalo = median(v["a_pe"] for v in dia), 13 * 3600 / len(dia)
    pior = max(espera)
    # Cada critério vale 0 (bom), 1 (aceitável) ou 2 (mau).
    nota = lambda x, bom, aceitavel: 0 if x <= bom else 1 if x <= aceitavel else 2
    pontos = [nota(transb, 0, 1), nota(intervalo, 20 * 60, 45 * 60), nota(andar, 10 * 60, 18 * 60),
              nota(duracao, 35 * 60, 60 * 60)]
    nivel = "dificil" if max(pontos) == 2 else "facil" if sum(pontos) <= 1 else "razoavel"
    return {**r, "nivel": nivel, "duracao": duracao, "transbordos": transb, "andar": andar, "intervalo": intervalo,
            "pior_espera": pior, "notas": pontos, "directas": round(100 * sum(len(v["etapas"]) == 1 for v in dia) / len(dia)),
            "n": len(dia), "primeira": viagens[0]["sai"], "ultima": viagens[-1]["sai"]}
