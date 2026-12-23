r"""Testes offline do anel e amuleto (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_equipar.py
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

from app import tela
from app.config import RECURSOS
from app.funcoes import equipar as E

inv = tela.carregar_imagem(RECURSOS / "inventory_ref.png")
vazios = {p: tela.carregar_imagem(RECURSOS / arq) for p, arq, _ in E.PARTES}
pos = {p: d for p, _, d in E.PARTES}
def tela_com(vazio=()):
    img = np.full((600, 800, 3), 27, np.uint8)
    X, Y = 620, 100
    img[Y:Y + inv.shape[0], X:X + inv.shape[1]] = inv
    rng = np.random.default_rng(2)
    for p, (dx, dy) in pos.items():
        img[Y + dy:Y + dy + 34, X + dx:X + dx + 34] = vazios[p] if p in vazio else rng.integers(0, 255, (34, 34, 3))
    return img
l = E.LeitorEquip()
lido = l.ler(tela_com(("anel",)))
check(lido["anel"][0] and not lido["amuleto"][0], "anel vazio, amuleto ocupado")
lido = l.ler(tela_com(("amuleto",)))
check(lido["amuleto"][0] and not lido["anel"][0], "amuleto vazio, anel ocupado")
check(E.LeitorEquip().ler(np.full((600, 800, 3), 27, np.uint8)) is None, "sem Inventory: None")

cfg.definir("equipar_anel_tecla", "F7"); cfg.definir("equipar_amuleto_tecla", "-")
f = E.Equipar(ctx); f.jogo = object(); f.preparar()
telas = [tela_com(("anel", "amuleto"))]
f.capturar = lambda: telas[0]
def rodar(): ent.feito.clear(); f.passo(); return list(ent.feito)
check(rodar() == [], "1ª olhada vazia: confirma")
check(rodar() == ["F7"], "2ª: aperta só o anel (amuleto sem hotkey)")
check(rodar() == [], "espera o item aparecer")
telas[0] = tela_com(); check(rodar() == [] and f.falhas["anel"] == 0, "equipou: zera as falhas")
telas[0] = tela_com(("anel",)); total = 0; msg = ""
for _ in range(20):
    f.proxima["anel"] = 0
    try:
        total += len(rodar())
    except Parada as p:
        msg = str(p); break
check(total == 3 and "acabou" in msg, f"3 falhas: para avisando ({total}, {msg})")
f.preparar(); cfg.definir("equipar_amuleto_tecla", "F8"); telas[0] = tela_com(("anel",))
for _ in range(8):
    f.proxima = dict.fromkeys(f.proxima, 0); rodar()
telas[0] = tela_com(("anel", "amuleto")); rodar()
check(rodar() == ["F8"], "acabou o anel: continua cuidando do amuleto")
cfg.definir("equipar_amuleto_tecla", "-")
f.preparar(); cfg.definir("equipar_anel_ligado", False); rodar(); check(rodar() == [], "interruptor desligado: nada")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
