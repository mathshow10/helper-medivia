r"""Testes do OCR do Windows num processo só (não precisa do jogo; abre um PowerShell escondido).

Uso (de dentro de auxiliador\):  python ferramentas\teste_ocr.py
"""
import sys, time
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import cv2
import numpy as np

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

if sys.platform != "win32":
    print("OK    (fora do Windows: pulei)")
    sys.exit(0)

from app import ocr_windows as O

img = np.full((40, 260, 3), 20, np.uint8)
cv2.putText(img, "Dwarf Guard", (5, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (220, 220, 220), 2)

check(O.ler(img).lower() == "dwarf guard", "1ª leitura (abre o processo)")
proc = O._servidor.proc
t = time.time()
for _ in range(5):
    r = O.ler(img)
dt = (time.time() - t) / 5
check(r.lower() == "dwarf guard" and O._servidor.proc is proc, "as outras usam o mesmo processo")
check(dt < 0.25, f"leitura com o processo aberto é rápida (~{dt * 1000:.0f} ms; antes ~1-2 s)")
duas = np.full((90, 260, 3), 20, np.uint8)
cv2.putText(duas, "Slay 307", (5, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (220, 220, 220), 2)
cv2.putText(duas, "Dwarf Guard", (5, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (220, 220, 220), 2)
check(O.ler(duas, linhas=True).lower().splitlines() == ["slay 307", "dwarf guard"], "linhas=True: uma por linha")

proc.kill(); proc.wait()
check(O.ler(img).lower() == "dwarf guard", "processo morreu: a leitura ainda sai (jeito antigo)")
check(O.ler(img).lower() == "dwarf guard" and O._servidor.proc is not proc, "e a próxima reabre o processo")

try:
    O._servidor.ler(np.zeros((0, 0, 3), np.uint8), False, 10)
    check(False, "imagem vazia deveria dar erro")
except O.ErroOCR:
    check(False, "imagem vazia: erro do OCR (inesperado: o salvar devia falhar antes)")
except Exception:
    check(O._servidor.proc is not None and O._servidor.proc.poll() is None, "imagem ruim: o processo continua aberto")
check(O.ler(img).lower() == "dwarf guard", "depois de um erro continua lendo")

O._servidor.fechar()
check(O._servidor.proc is None, "fecha o processo no fim")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
