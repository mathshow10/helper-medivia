"""Grava a tela do jogo por alguns segundos (só lê, não aperta nada).

Uso (de dentro de auxiliador\\): python ferramentas\\gravar_tela.py [segundos]
Salva ~4 capturas por segundo da janela do jogo em logs\\diagnostico\\gravacao\\ (apaga a gravação
anterior). Serve para medir coisas rápidas, como a morte de um bicho de 1 hit e o corpo brilhando.
"""
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import tela  # noqa: E402
from app.config import LOGS, Config  # noqa: E402


def main():
    segundos = float(sys.argv[1]) if len(sys.argv) > 1 else 15
    pasta = LOGS / "diagnostico" / "gravacao"
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True, exist_ok=True)
    jogo = tela.JanelaJogo(Config()["janela"])
    print(f"gravando {segundos:.0f} s em {pasta} ... mate um bicho do seu lado e aperte F10 nele")
    inicio = time.monotonic()
    n = 0
    while time.monotonic() - inicio < segundos:
        t = time.monotonic()
        img = jogo.capturar()
        if img is not None:
            tela.salvar_imagem(pasta / f"{n:03d}_{t - inicio:05.2f}.png", img)
            n += 1
        time.sleep(max(0.0, 0.25 - (time.monotonic() - t)))
    print(f"pronto: {n} capturas")


if __name__ == "__main__":
    main()
