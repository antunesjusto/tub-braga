import argparse
import logging
import threading
import time

from .recolha import Recolha, juntar


def main():
    p = argparse.ArgumentParser(prog="python -m tub", description="Autocarros de Braga em directo e análise de 24 horas")
    p.add_argument("modo", nargs="?", choices=["tudo", "recolher", "ver", "juntar"], default="tudo",
                   help="tudo: grava e mostra (predefinição); recolher: só grava; ver: só mostra; juntar: junta gravações")
    p.add_argument("ficheiros", nargs="*", help="gravações a juntar")
    p.add_argument("--ate", type=float, help="recolher: pára neste instante (segundos Unix)")
    p.add_argument("--minutos", type=float, help="recolher: pára ao fim destes minutos")
    p.add_argument("--porta", type=int, default=8000)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    if a.modo == "juntar":
        return print(f"{juntar(a.ficheiros)} minutos gravados")
    r = Recolha()
    try:
        if a.modo == "recolher":
            fins = [x for x in (a.ate, a.minutos and time.time() + a.minutos * 60) if x]
            return r.correr(min(fins) if fins else None)
        if a.modo == "tudo":
            threading.Thread(target=r.correr, daemon=True).start()
        from .servidor import servir
        servir(r, a.porta)
    except KeyboardInterrupt:
        print("\nTerminado.")


if __name__ == "__main__":
    main()
