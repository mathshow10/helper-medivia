"""Teste da leitura de mana (rodar de dentro de auxiliador\\): python ferramentas\\teste_magia.py"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import tela, ocr_windows
from app.config import Config
from app.funcoes.magia import LeitorMana, ENCHIMENTO_DY

cfg = Config()
jogo = tela.JanelaJogo(cfg["janela"])
L = LeitorMana()
for n in range(4):
    img = jogo.capturar()
    if img is None:
        sys.exit("não consegui ver o jogo")
    b = L.barra(img)
    if b is None:
        print("não achei a barra de mana"); continue
    f = L.fracao(img)
    x0, x1, y = b
    area, _, _ = tela.recorte(img, x0, y + 1, x1, y + ENCHIMENTO_DY[1] + 1)
    if n == 0:
        pasta = Path(__file__).resolve().parent.parent / "logs" / "diagnostico"
        pasta.mkdir(parents=True, exist_ok=True)
        tela.salvar_imagem(pasta / "mana_texto.png", area)
        tela.salvar_imagem(pasta / "mana_texto_ocr.png", ocr_windows.preparar(area))
    t = time.monotonic()
    texto = ocr_windows.ler(area)
    print(f"barra {b}  fração {f:.3f}  OCR {texto!r}  ({time.monotonic() - t:.1f}s)  "
          f"ler_total -> {L.ler_total(img)}")
