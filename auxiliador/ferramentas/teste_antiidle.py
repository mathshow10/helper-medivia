r"""Testes offline do anti-idle (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_antiidle.py
"""
import queue, sys, tempfile, time, types
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()
import numpy as np

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C
from app.funcoes.base import Contexto, Parada, PRIORIDADE_MAGIA
import app.funcoes.base as _B; _B.EXHAUST = 0.0  # passos seguidos sem esperar o exhaust de verdade

tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)

class H:
    def entre(self, a, b): return a
    def inteiro(self, a, b): return a
    def reacao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []; self.mouse = False
    def tecla(self, jogo, t): self.feito.append(t); return True
    def mouse_ocupado(self): return self.mouse
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
cfg.definir("reacao_min", 0.0); cfg.definir("reacao_max", 0.0)

from app.funcoes import antiidle as A
from app.funcoes.pele import Mapa

m = Mapa(0, 0, 300, 220)
rng = np.random.default_rng(1)
a = rng.integers(0, 255, (220, 300, 3), np.uint8)
b = a.copy(); b[80:100, 100:120] = 0
check(not A.andou(a, a, m) and not A.andou(a, b, m), "parado / um bicho mexendo: não andou")
check(A.andou(a, np.roll(a, 20, axis=1), m), "mapa inteiro mudou: andou")

f = A.AntiIdle(ctx); f.jogo = object(); f.preparar()
check(360 - 1 <= f.prazo - time.monotonic() <= 360, "prazo pelo idle_min (sorteio no mínimo)")
tela_ = [a]
f.capturar = lambda: tela_[0]
f.achar_mapa = lambda img: m
f.passo(); check(ent.feito == [], "antes do prazo: nada")
f.prazo = 0; tela_[0] = np.roll(a, 20, axis=1); f.passo()
check(ent.feito == [] and f.prazo > time.monotonic(), "andou: prazo recomeça")
f.prazo = 0; ent.mouse = True; f.passo(); check(ent.feito == [], "mouse seguro: não vira")
ent.mouse = False; f.passo()
check(len(ent.feito) == 2 and len(set(ent.feito)) == 2 and all(t.startswith("ctrl+") for t in ent.feito),
      f"prazo: duas viradas diferentes ({ent.feito})")
check(f.prazo > time.monotonic() + 300, "novo prazo sorteado")
ent.feito.clear(); f.prazo = 0; f.capturar = lambda: None; f.passo(); check(ent.feito == [], "jogo fechado: nada")
f.capturar = lambda: tela_[0]; ctx.pausado.set(); f.passo(); check(ent.feito == [], "pausado: nada"); ctx.pausado.clear()

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
