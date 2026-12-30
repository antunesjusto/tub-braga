from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
BD = DADOS / "tub.sqlite"
GTFS_ZIP = DADOS / "gtfs.zip"
LISBOA = ZoneInfo("Europe/Lisbon")

URL_GTFS = "https://tub.pt/developer/gtfs/feed/tub.zip"
URL_RT = "https://mobibus-gateway.fleetaware.pt/gtfs-rt/feed/"

# Os feeds são um serviço público partilhado e os TUB pediram moderação: nunca menos de 30 s.
INTERVALO_S = 60       # a gravar
INTERVALO_MAPA_S = 30  # enquanto alguém tem o mapa aberto
AGENTE = "tub-braga/1.0"
