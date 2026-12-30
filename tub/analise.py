"""Contas sobre um dia: autocarros em circulação, pontualidade e tempos de percurso.

Um "dia" é o dia de serviço dos TUB (AAAAMMDD): uma viagem que acaba depois da
meia-noite pertence ao dia em que começou.
"""
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

from .config import LISBOA
from .horario import inicio_servico

ADIANTADO_S = -60   # mais de 1 min antes da hora
ATRASADO_S = 300    # mais de 5 min depois da hora
COBERTURA_MIN = 0.8  # parte da viagem que tem de ter sido observada para medir a duração


def limites(dia):
    """Meia-noite a meia-noite, hora de Lisboa (23 ou 25 h nas mudanças de hora)."""
    d = datetime.strptime(dia, "%Y%m%d")
    return (int(d.replace(tzinfo=LISBOA).timestamp()),
            int((d + timedelta(days=1)).replace(tzinfo=LISBOA).timestamp()))


def estado(atraso):
    return "adiantado" if atraso < ADIANTADO_S else "atrasado" if atraso > ATRASADO_S else "pontual"


def resumo_pontualidade(atrasos):
    if not atrasos:
        return None
    n = len(atrasos)
    c = defaultdict(int)
    for a in atrasos:
        c[estado(a)] += 1
    return {"n": n, "mediana": median(atrasos),
            **{k: round(100 * c[k] / n, 1) for k in ("adiantado", "pontual", "atrasado")}}


def ordem_linha(horario, linha):
    nome = horario.linhas.get(linha, {}).get("nome", linha)
    return (0, int(nome), nome) if nome.isdigit() else (1, 0, nome)


def passagens_do_dia(bd, dia, linha=None):
    """viagem -> [(seq, paragem, hora, previsto)], só passagens já feitas e no horário.

    Uma paragem que ainda vinha na última recolha ainda não foi servida.
    """
    sql = ("SELECT viagem, seq, paragem, hora, previsto FROM passagens WHERE dia=? AND previsto IS NOT NULL "
           "AND visto < (SELECT max(ts) FROM recolhas) - 20")
    args = [dia]
    if linha:
        sql += " AND linha=?"
        args.append(linha)
    r = defaultdict(list)
    for v, *resto in bd.execute(sql + " ORDER BY viagem, seq", args):
        r[v].append(tuple(resto))
    return r


def duracao(horario, viagem, obs):
    """(real, prevista) em segundos entre a primeira e a última paragem observadas, ou None."""
    total = len(horario.passagens.get(viagem, ()))
    if len(obs) < 2 or not total or (obs[-1][0] - obs[0][0] + 1) < COBERTURA_MIN * total:
        return None
    real, prev = obs[-1][2] - obs[0][2], obs[-1][3] - obs[0][3]
    return (real, prev) if real > 0 and prev > 0 else None


def dia_completo(bd, horario, dia):
    ini, fim = limites(dia)
    base = inicio_servico(dia)
    viagens = horario.viagens_do_dia(dia)

    # Autocarros previstos, às :05, :15, ..., :55 de cada hora; média por hora.
    previstos = [0] * 24
    por_linha = defaultdict(int)
    for v in viagens:
        por_linha[v["route_id"]] += 1
        ts = [t for _, t in horario.passagens[v["trip_id"]].values()]
        for k in range(144):
            if ts[0] <= k * 600 + 300 <= ts[-1]:
                previstos[k // 6] += 1
    previstos = [round(x / 6, 1) for x in previstos]

    recolhidos, minutos = defaultdict(list), defaultdict(set)
    for ts, n in bd.execute("SELECT ts, autocarros FROM recolhas WHERE ts>=? AND ts<? AND autocarros IS NOT NULL",
                            (ini, fim)):
        h = datetime.fromtimestamp(ts, LISBOA).hour
        recolhidos[h].append(n)
        minutos[h].add(ts // 60)

    obs = passagens_do_dia(bd, dia)
    atrasos_hora, atrasos_linha, tempos_linha = defaultdict(list), defaultdict(list), defaultdict(list)
    vistas, trocos = defaultdict(int), defaultdict(list)
    for v, ps in obs.items():
        linha = horario.viagens[v]["route_id"] if v in horario.viagens else None
        if linha is None:
            continue
        vistas[linha] += 1
        for seq, par, hora, prev in ps:
            atrasos_hora[(prev - base) // 3600 % 24].append(hora - prev)
            atrasos_linha[linha].append(hora - prev)
        for a, b in zip(ps, ps[1:]):
            if b[0] == a[0] + 1:
                trocos[(a[1], b[1])].append((b[2] - a[2]) - (b[3] - a[3]))
        d = duracao(horario, v, ps)
        if d:
            tempos_linha[linha].append(d)

    horas = [{"hora": h, "previstos": previstos[h],
              "reais": round(sum(recolhidos[h]) / len(recolhidos[h]), 1) if recolhidos[h] else None,
              "minutos": len(minutos[h]),
              "pontualidade": resumo_pontualidade(atrasos_hora[h])} for h in range(24)]
    linhas = []
    for l in sorted(set(por_linha) | set(vistas), key=lambda x: ordem_linha(horario, x)):
        t = tempos_linha[l]
        linhas.append({"linha": l, **horario.linhas.get(l, {"nome": l, "descricao": ""}),
                       "previstas": por_linha[l], "vistas": vistas[l],
                       "pontualidade": resumo_pontualidade(atrasos_linha[l]),
                       "duracao": {"n": len(t), "real": median(x[0] for x in t),
                                   "prevista": median(x[1] for x in t)} if t else None})
    nome = lambda p: horario.paragens.get(p, (p,))[0]
    lentos = sorted(((sum(x) / len(x), len(x), a, b) for (a, b), x in trocos.items() if len(x) >= 3), reverse=True)
    return {"dia": dia, "inicio": ini, "fim": fim, "minutos": sum(len(x) for x in minutos.values()),
            "horas": horas, "linhas": linhas,
            "total": resumo_pontualidade([x for v in atrasos_linha.values() for x in v]),
            "viagens_previstas": len(viagens), "viagens_vistas": sum(vistas.values()),
            "trocos": [{"de": nome(a), "para": nome(b), "n": n, "perda": round(m)}
                       for m, n, a, b in lentos[:12] if m > 0]}


def linha_no_dia(bd, horario, dia, linha):
    """Cada viagem da linha, com o horário e as passagens reais, para o gráfico hora × paragem."""
    base, obs = inicio_servico(dia), passagens_do_dia(bd, dia, linha)
    sentidos = {}
    for v in horario.viagens_do_dia(dia):
        if v["route_id"] != linha:
            continue
        s = sentidos.setdefault(v["direction_id"], {"destinos": defaultdict(int), "viagens": [], "modelo": []})
        plano = horario.passagens[v["trip_id"]]
        s["destinos"][v["trip_headsign"]] += 1
        if len(plano) > len(s["modelo"]):
            s["modelo"] = [p for p, _ in plano.values()]
        s["viagens"].append((v["trip_id"], plano, obs.get(v["trip_id"], [])))
    saida = []
    for sid, s in sorted(sentidos.items()):
        # Posição de cada paragem no eixo: a ordem na viagem mais comprida deste sentido.
        def eixo(plano):
            pos, onde, i = {}, {}, 0
            for k, p in enumerate(s["modelo"]):
                onde.setdefault(p, []).append(k)
            for seq, (p, _) in plano.items():
                cand = [k for k in onde.get(p, ()) if k >= i]
                if cand:
                    pos[seq] = cand[0]
                    i = cand[0] + 1
            return pos
        viagens = []
        for v, plano, ps in s["viagens"]:
            pos = eixo(plano)
            d = duracao(horario, v, ps)
            viagens.append({"id": v, "partida": base + next(iter(plano.values()))[1],
                            "plano": [[base + t, pos[q]] for q, (_, t) in plano.items() if q in pos],
                            "real": [[h, pos[q]] for q, _, h, _ in ps if q in pos],
                            "duracao": d})
        viagens.sort(key=lambda x: x["partida"])
        saida.append({"sentido": sid, "destino": max(s["destinos"], key=s["destinos"].get),
                      "paragens": [horario.paragens.get(p, (p,))[0] for p in s["modelo"]], "viagens": viagens})
    return {"linha": linha, **horario.linhas.get(linha, {}), "sentidos": saida}
