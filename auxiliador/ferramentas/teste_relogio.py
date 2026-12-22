r"""Testes offline do relógio de magias (exhaust compartilhado) e dos avisos de funções juntas.

Uso (de dentro de auxiliador\):  python ferramentas\teste_relogio.py
"""
import queue, sys, tempfile, types
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C
from app.funcoes import base as B

# 1) exhaust compartilhado
r = B.RelogioMagias()
check(r.reservar("magia", 100.0), "nada solto: o Magic Level pode")
r.soltou("magia", 100.0)
check(not r.reservar("cura", 100.5), "0,5 s depois: a Cura espera o exhaust")
check(r.reservar("cura", 101.1), "passou o exhaust: a Cura solta")
r.soltou("cura", 101.1)
check(not r.reservar("magia", 101.5), "o Magic Level espera o exhaust da Cura")
check(not r.reservar("cura", 102.0), "(a Cura quer de novo, ainda no exhaust: fica o pedido)")
check(not r.reservar("magia", 102.3), "exhaust passou mas a Cura está esperando: o Magic Level cede a vez")
check(r.reservar("cura", 102.4), "a Cura passa na frente")
r.soltou("cura", 102.4)
check(r.reservar("spear", 104.0) and not r.reservar("comida", 104.1), "reserva vale até soltar: a comida espera a spear")
r.cancelar("spear")
check(r.reservar("comida", 104.2), "spear desistiu (cancelou): a comida pode")
r.soltou("comida", 104.2)
check(r.atrapalhou("cura", 104.6, 105.0), "a Cura apertou 0,4 s depois da comida: pode ter caído no exhaust")
check(not r.atrapalhou("cura", 107.0, 107.5), "longe de outra magia: não atrapalhou (mana não caiu = sem mana)")
check(not r.atrapalhou("comida", 104.2, 105.0), "a própria magia não conta")

# 2) avisos de funções ligadas juntas
from app.funcoes import FUNCOES
tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)
class H:
    def entre(self, a, b): return a
fila = queue.Queue()
ctx = B.Contexto(cfg, fila, types.SimpleNamespace(h=H()))
fs = {F.chave: F(ctx) for F in FUNCOES}
ctx.funcoes = fs
check(isinstance(ctx.magias, B.RelogioMagias) and fs["cura"].relogio is fs["magia"].relogio,
      "um relógio só para todas as funções")
type(fs["magia"]).ligada = property(lambda s: getattr(s, "_ligada_teste", False))
fs["magia"]._ligada_teste = True
logs = []
fs["cura"].log = lambda m, n="info": logs.append((m, n))
fs["cura"].avisar_junto()
check(any("Magic Level" in m and n == "aviso" for m, n in logs), f"Cura com o Magic Level ligado: avisa ({logs})")
type(fs["spear"]).ligada = property(lambda s: getattr(s, "_ligada_teste", False))
fs["spear"]._ligada_teste = True
logs2 = []
fs["spear"].log = lambda m, n="info": logs2.append((m, n))
fs["spear"].avisar_junto()
check(logs2 == [], "Spear sozinha (Conjurar desligado): sem aviso")
fs["conjurar"].log = lambda m, n="info": logs2.append((m, n))
cfg.definir("conjurar_reserva", 20)
fs["conjurar"].avisar_junto()
check(any("reserva" in m for m, _ in logs2), "Conjurar com reserva 20 e a Spear ligada: avisa da reserva")
logs2.clear(); cfg.definir("conjurar_reserva", 70)
fs["conjurar"].avisar_junto()
check(logs2 == [], f"reserva 70 já cobre a spear (35): sem aviso ({logs2})")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
