r"""Testes offline do Auto-ataque: contorno do alvo (loot), contagem de mortes e fim da meta.

Uso (de dentro de auxiliador\):  python ferramentas\teste_mortes.py
"""
import queue, sys, tempfile, time, types
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import numpy as np
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C
from app.funcoes import ataque as A, kite as K
from app.funcoes.base import Contexto, Parada
from app.funcoes.pele import Mapa

# 1) o Auto-ataque acha o alvo pelo mesmo contorno vermelho-escuro do Kite (antes: vermelho puro)
check(A.tile_do_alvo is A.contorno_do_alvo and K.contorno_do_alvo is A.contorno_do_alvo,
      "Auto-ataque e Kite usam o mesmo contorno")
mp = Mapa(0, 0, 1125, 825)
img = np.full((825, 1125, 3), (30, 40, 50), np.uint8)
A.cv2.ellipse(img, (int(9.5 * 75 - 19), int(5.5 * 75 - 19)), (30, 34), 0, 0, 360, (0, 0, 90), 2)
check(A.tile_do_alvo(img, mp) == (2, 0), f"contorno escuro: alvo no tile +2,0 ({A.tile_do_alvo(img, mp)})")

# 2) contagem
tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp); cfg.definir("ataque_task", "-"); cfg.definir("ataque_meta", 3); cfg.definir("ataque_mortos", 0)
class H:
    def entre(self, a, b): return a
ctx = Contexto(cfg, queue.Queue(), types.SimpleNamespace(h=H()))
at = A.AutoAtaque(ctx)
class Outra:
    def __init__(self): self.ligada, self.logs = True, []
    def log(self, m, n="info"): self.logs.append(m)
    def desligar(self): self.ligada = False
kite, cave = Outra(), Outra()
ctx.funcoes = {"ataque": at, "kite": kite, "cavebot": cave}
at.log = lambda m, n="info": None
at.n_bichos, at.tinha_alvo = 0, False

def morte(tile=None):
    at.n_bichos, at.atacando_desde, at.tinha_alvo = 2, time.monotonic(), True
    at.alvo_tile, at.t_alvo = tile, time.monotonic()
    return at.contar_mortes(1, False)

check(morte((2, 1)) and cfg["ataque_mortos"] == 1, "alvo perto sumiu: morreu (1)")
check(not morte((7, 0)) and cfg["ataque_mortos"] == 1, "alvo visto na beirada (x=7) sumiu: saiu da tela, não conta")
check(not morte((-3, -5)) and cfg["ataque_mortos"] == 1, "alvo na beirada de cima (y=-5): não conta")
at.n_bichos, at.atacando_desde, at.tinha_alvo = 2, time.monotonic(), False
check(not at.contar_mortes(1, False), "bicho que não era o alvo saiu: não conta")
check(morte(None) and cfg["ataque_mortos"] == 2, "sem ver o contorno: conta (2)")
try:
    morte((1, 1)); check(False, "meta 3/3 deveria parar")
except Parada as p:
    check(p.nivel == "ok", f"meta cumprida para com aviso verde, não erro ({p})")
check(not kite.ligada and not cave.ligada, "meta cumprida desliga o Kite e o Cavebot")
check(cfg["ataque_mortos"] == 0, "contador zerado")

# 2b) o contador não é gravado no arquivo a cada morte
import json as _json
cfg.definir("ataque_task", "-"); cfg.definir("ataque_meta", 0); cfg.definir("ataque_mortos", 5)
at.t_salvou = 0.0
morte((1, 0))
gravado = _json.loads(tmp.read_text(encoding="utf-8"))["ataque_mortos"]
morte((1, 0)); morte((1, 0))
check(gravado == 6 and _json.loads(tmp.read_text(encoding="utf-8"))["ataque_mortos"] == 6 and cfg["ataque_mortos"] == 8,
      "1ª morte grava; as seguintes (no mesmo minuto) só na memória")
at.encerrar()
check(_json.loads(tmp.read_text(encoding="utf-8"))["ataque_mortos"] == 8, "ao desligar, grava o contador")

# 3) com a task: não desconta sozinho, só o painel vale
cfg.definir("ataque_task", "auto")
at.task_falta = 80
check(morte((1, 0)) and at.task_falta == 80 and cfg["ataque_mortos"] == 8,
      "com task: morte não mexe no número (vale o painel Tasks)")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
