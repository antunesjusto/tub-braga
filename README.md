# Autocarros de Braga

Mapa em directo dos autocarros dos TUB e análise dos percursos e tempos ao longo de 24 horas.

## Correr

Precisa de Python 3.10 ou mais recente.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m tub
```

No Windows, os comandos são `.venv\Scripts\pip` e `.venv\Scripts\python`.

Abre o endereço que o programa escreve, normalmente <http://127.0.0.1:8020>. Se essa porta estiver ocupada,
usa a seguinte. **Só fica registado o tempo em que o programa está a correr.** Para teres
24 horas completas, deixa-o ligado (e o computador sem suspender) da meia-noite à meia-noite.

- `python -m tub recolher`: só grava, sem página (bom para um servidor ou Raspberry Pi).
- `python -m tub ver`: só mostra o que já foi gravado.

## Gravar 24 horas no GitHub

Em **Actions → Gravar um dia → Run workflow**. Começa logo e grava até ter um dia completo, da meia-noite à
meia-noite (hora de Lisboa): se começar depois da 1h, grava o resto de hoje e o dia de amanhã inteiro. Há uma
falha de um ou dois minutos entre partes, de 5 em 5 horas.

No fim, descarrega `gravacao-completa` da página da execução, põe o `tub.sqlite` na pasta `dados` e corre
`python -m tub ver`. As gravações ficam guardadas 90 dias.

Um dia gasta entre 1400 e 2900 minutos do GitHub Actions: grátis num repositório público; num privado, o plano
gratuito inclui 2000 por mês.

## O que mostra

**Mapa**: posição de cada autocarro, com o número da linha e a cor da pontualidade. Escolhe uma linha para ver
o percurso e as paragens; clica num autocarro para ver destino, próxima paragem e o rasto. A barra de baixo
percorre as 24 horas do dia.

Com o mapa aberto, as posições são pedidas de 30 em 30 segundos. Entre sinais, cada autocarro avança pelo seu
percurso à velocidade do último GPS (até 30 km/h), por isso o que vês é uma estimativa, corrigida a cada sinal.
No teste feito, a 30 segundos do último sinal o erro mediano foi de cerca de 50 metros. Autocarros sem percurso
no horário oficial só mexem quando chega um sinal.

**Ir de A a B**: marca dois pontos no mapa (ou escreve paragens) e vê se a viagem é fácil de autocarro, as próximas
opções e quantas há em cada hora. Usa o horário oficial, com até 2 transbordos e 800 m a pé até à paragem, em
linha recta. O veredicto olha para o habitual entre as 7h e as 20h:

| | Bom | Aceitável | Mau |
|---|---|---|---|
| Transbordos | 0 | 1 | 2 |
| Boas viagens de | 20 em 20 min | 45 em 45 min | mais espaçadas |
| A pé, no total | 10 min | 18 min | mais |
| Duração | 35 min | 60 min | mais |

"Fácil" admite um critério aceitável; "difícil" tem pelo menos um mau. O tempo a pé é estimado, sem contar com
subidas. Os feriados não estão actualizados no horário dos TUB, e nas vésperas de Natal e Ano Novo
pode haver bem menos autocarros do que o publicado (em 31/12/2026 deixaram de aparecer por volta das 19h).

**Análise**: autocarros em circulação por hora (registados e previstos), pontualidade por hora e por linha,
duração real e prevista, gráfico hora × paragem de cada viagem e troços onde se perde mais tempo.

## De onde vêm os dados

| Dados | Endereço |
|---|---|
| Horário oficial (GTFS) | `https://tub.pt/developer/gtfs/feed/tub.zip` |
| Posições em directo (GTFS-Realtime) | `https://mobibus-gateway.fleetaware.pt/gtfs-rt/feed/vehicle_positions.pb` |
| Previsões de chegada (GTFS-Realtime) | `https://mobibus-gateway.fleetaware.pt/gtfs-rt/feed/trip_updates.pb` |

São feeds públicos, sem chave. Os `.pb` são ficheiros binários para programas: no browser só fazem um download, e o
endereço da pasta, sem o nome do ficheiro, dá erro. A recolha faz um pedido por minuto a cada um, ou dois com o mapa
aberto; não baixes o intervalo, porque é um serviço partilhado e os TUB pediram moderação. O antigo `getbuses` de tub.pt não serve: as posições pararam em maio de 2023.

## Como se calculam os tempos

- **Hora de passagem**: última previsão dos TUB antes de a paragem sair do feed, com o autocarro a menos de
  2,5 minutos. É uma estimativa, com cerca de um minuto de margem.
- **À tabela**: de 1 minuto antes a 5 minutos depois da hora publicada.
- **Duração**: só viagens observadas em pelo menos 80% das paragens, comparadas com o horário entre as mesmas paragens.
- Autocarros "previstos" acima dos "registados" podem ser viagens não feitas ou sem GPS; os dados não distinguem.

Tudo fica em `dados/tub.sqlite`.

## Testes

```bash
.venv/bin/python -m unittest discover testes
```
