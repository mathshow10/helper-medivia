r"""Testes offline do utani hur e do mana shield (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_reforco.py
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
from app.funcoes import reforco as R

for classe in (R.Haste, R.ManaShield):
    for c in {c for linha in classe.ajustes for c in linha if "_" in c and " " not in c}:
        check(c in C.ESQUEMA, f"{classe.chave}: chave {c} existe")
check(PRIORIDADE_MAGIA["shield"] < PRIORIDADE_MAGIA["area"] < PRIORIDADE_MAGIA["haste"], "prioridades no relógio")

# imagens: cada ícone colado numa tela sintética com o título Inventory
inv = tela.carregar_imagem(RECURSOS / "inventory_ref.png")
def tela_com(arquivo=None):
    img = np.full((600, 800, 3), 27, np.uint8)
    img[100:100 + inv.shape[0], 620:620 + inv.shape[1]] = inv
    if arquivo:
        r = tela.carregar_imagem(RECURSOS / arquivo); img[260:260 + r.shape[0], 740:740 + r.shape[1]] = r
    return img
for classe in (R.Haste, R.ManaShield):
    for a in classe.arquivos:
        check(R.LeitorEstado(classe.arquivos).ler(tela_com(a)) is True, f"{a}: reconhecido")
    check(R.LeitorEstado(classe.arquivos).ler(tela_com()) is False, f"{classe.chave}: sem ícone")
    for outro in ("paralisia_ref.png", "fome_ref.png"):
        check(R.LeitorEstado(classe.arquivos).ler(tela_com(outro)) is False, f"{classe.chave}: {outro} não casa")
check(R.LeitorEstado(("haste_ref.png",)).ler(np.full((600, 800, 3), 27, np.uint8)) is None, "sem Inventory: None")

cfg.definir("haste_tecla", "F4"); cfg.definir("haste_mana", 60)
f = R.Haste(ctx); f.jogo = object(); f.preparar()
f.capturar = lambda: object()
estado = {"icone": False, "mana": 500}
f.leitor = types.SimpleNamespace(ler=lambda img: estado["icone"])
f.ler_mana = lambda img: estado["mana"]
def rodar(): ent.feito.clear(); f.passo(); return list(ent.feito)
check(rodar() == [], "1ª olhada sem ícone: confirma")
check(rodar() == ["F4"], "2ª: aperta")
check(rodar() == [], "espera o ícone")
estado["icone"] = True; check(rodar() == [] and f.falhas == 0, "com o ícone: não aperta")
estado["icone"] = None; f.proxima = 0; rodar(); check(rodar() == [], "sem Inventory: não aperta")
estado["icone"] = False; estado["mana"] = 40; f.sem_icone = 5
check(rodar() == [], "mana 40 < 60: não aperta")
estado["mana"] = None; check(rodar() == [], "sem ler a mana: não aperta")
estado["mana"] = 500
cfg.definir("haste_so_andando", True); check(rodar() == [], "só andando e parado: não aperta")
ctx.funcoes["cavebot"] = types.SimpleNamespace(ligada=True); check(rodar() == ["F4"], "Cavebot ligado: aperta")
f.falhas = 0; total = 0; parou = False
for _ in range(20):
    f.proxima = 0
    try:
        total += len(rodar())
    except Parada:
        parou = True; break
check(parou and total == R.FALHAS_PARAR, f"ícone nunca vem: para depois de {total} apertadas")
cfg.definir("haste_tecla", "-"); f.falhas = 0; f.proxima = 0; check(rodar() == [], "hotkey -: só mostra")

cfg.definir("shield_tecla", "F5"); cfg.definir("shield_vida_pct", 50)
s = R.ManaShield(ctx); s.jogo = object(); s.preparar(); s.capturar = lambda: object()
s.leitor = types.SimpleNamespace(ler=lambda img: False); s.ler_mana = lambda img: 500
vd = [0.8]; R.vida = lambda leitor, img: vd[0]
def rs(): ent.feito.clear(); s.passo(); return list(ent.feito)
rs(); check(rs() == [], "vida 80% > 50%: não usa o mana shield")
vd[0] = None; check(rs() == [], "sem ler a vida: não usa")
vd[0] = 0.4; check(rs() == ["F5"], "vida 40%: usa")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
