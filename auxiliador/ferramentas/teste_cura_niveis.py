r"""Testes offline da cura em 3 níveis (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_cura_niveis.py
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

from app.funcoes import cura as CU

# 1) quem só tinha a média fica igual
cfg.definir("cura_magia_tecla", "f1"); cfg.definir("cura_magia_pct", 70)
check(CU.niveis(cfg) == ["magia"], "leve e forte começam desligadas")
check(CU.escolher(cfg, 65, {"magia"}) == ["magia"] and CU.escolher(cfg, 80, {"magia"}) == [], "só a média: igual a antes")

# 2) três níveis
cfg.definir("cura_leve_ligada", True); cfg.definir("cura_leve_tecla", "f5"); cfg.definir("cura_leve_pct", 90)
cfg.definir("cura_forte_ligada", True); cfg.definir("cura_forte_tecla", "f6"); cfg.definir("cura_forte_pct", 40)
m = {"magia"}
check(CU.escolher(cfg, 85, m) == ["leve"], "85%: leve")
check(CU.escolher(cfg, 60, m) == ["magia"], "60%: média (limite menor entre leve e média)")
check(CU.escolher(cfg, 30, m) == ["forte"], "30%: forte")
check(CU.escolher(cfg, 30, m, sem_mana={"forte"}) == ["magia"], "sem mana para a forte: média")
check(CU.escolher(cfg, 30, m, sem_mana={"forte", "magia"}) == ["leve"], "sem forte nem média: leve")
check(CU.escolher(cfg, 30, m, sem_mana=set(CU.MAGIAS)) == [], "sem mana para nenhuma: nada")
check(CU.limite_magia(cfg) == 90, "limite da magia = o maior dos ligados")
cfg.definir("cura_runa_tecla", "f3"); cfg.definir("cura_runa_pct", 35)
check(CU.escolher(cfg, 85, {"magia", "item"}, None, True) == ["leve"],
      "pouca mana a 85%: a leve não faz gastar a runa")
check(CU.runa_no_lugar(cfg, 60, True) and CU.escolher(cfg, 60, {"magia", "item"}, None, True) == ["runa"],
      "pouca mana a 60%: a runa entra no lugar da média")

# 3) função: mana por nível
cfg.definir("cura_runa_tecla", "-"); cfg.definir("mana_total", 1000)
cfg.definir("cura_leve_mana", 20); cfg.definir("cura_magia_mana", 70); cfg.definir("cura_forte_mana", 160)
cu = CU.Cura(ctx); cu.jogo = object(); cu.preparar()
cu.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
v, mn = [0.3], [0.5]
CU.vida = lambda leitor, img: v[0]
cu.health = types.SimpleNamespace(fracao=lambda img: mn[0])
CU.CONFERIR_MAGIA = (0.0, 0.0)
def rodar(vida_, mana_, limpar=True):
    v[0], mn[0] = vida_, mana_; cu.t["magia"] = 0.0
    if limpar: cu.magia_conferir = None
    ent.feito.clear(); cu.passo(); return list(ent.feito)
check(rodar(0.3, 0.5) == ["f6"], "30% com mana: forte")
check(rodar(0.3, 0.1) == ["f1"], "30%, mana 100: média")
check(rodar(0.3, 0.05) == ["f5"], "30%, mana 50: leve")
check(rodar(0.3, 0.01) == [] and cu.falta_mana, "30%, mana 10: nenhuma, sem mana")
check(rodar(0.65, 0.05) == ["f5"] and not cu.falta_mana, "65%, mana 50: leve ainda dá")
rodar(0.95, 0.05); check(not cu.falta_mana, "vida cheia, mana dá para a leve: não é falta de mana")

# 4) custo aprendido e espera por nível
cfg.definir("cura_forte_mana", 0); cfg.definir("cura_magia_mana", 0); cu.preparar()
cu.health = types.SimpleNamespace(fracao=lambda img: mn[0])
check(rodar(0.3, 0.5) == ["f6"], "custo desconhecido: tenta a forte")
check(rodar(0.3, 0.5, limpar=False) == ["f1"] and "forte" in cu.esperas and "magia" not in cu.esperas,
      "a forte não saiu: espera só a forte e cai para a média")
rodar(0.3, 0.43, limpar=False)
check(abs((cu.magia_custo or 0) - 0.07) < 0.001, f"aprende o custo da média ({cu.magia_custo})")

# 4b) forte com custo conhecido e mana de sobra, mas que não sai (hotkey errada): não trava nela
cfg.definir("cura_forte_mana", 160); cfg.definir("cura_magia_mana", 70); cfg.definir("cura_leve_mana", 20)
def sequencia(n, mana_=0.5):
    cu.preparar(); cu.health = types.SimpleNamespace(fracao=lambda img: mn[0])
    return [t for _ in range(n) for t in rodar(0.3, mana_, limpar=False)]
s = sequencia(10)
check(s[:3] == ["f6", "f6", "f1"] and s.count("f1") >= 3, f"forte não sai 2 vezes com mana de sobra: usa a média ({s})")
check(set(cu.falhou) >= {"forte"} and not cu.falta_mana, "não confunde com falta de mana")
cu.falhou = {"forte": time.monotonic() - 1}
check(rodar(0.3, 0.5) == ["f6"], "passado o tempo, tenta a forte de novo")
cfg.definir("cura_leve_ligada", False); cfg.definir("cura_forte_ligada", False)
cfg.definir("cura_forte_ligada", True)
cu.preparar(); cu.health = types.SimpleNamespace(fracao=lambda img: mn[0])
s = []
for mana_ in (0.5, 0.5, 0.34, 0.34, 0.18):   # só a 1ª falha; as outras gastam a mana
    s += rodar(0.2, mana_, limpar=False)
check(s == ["f6"] * 5 and not cu.falhou, f"uma falha só (atraso): continua na forte ({s})")
cfg.definir("cura_forte_ligada", False)
s = sequencia(6)
check(s == ["f1"] * 6, f"um nível só: continua tentando, nunca fica sem curar ({s})")
cfg.definir("cura_leve_ligada", True); cfg.definir("cura_forte_ligada", True)

# 5) relógio único e conferir_valores
cfg.definir("cura_forte_pct", 40)
check(all(CU.info(t)[4] == "magia" for t in CU.MAGIAS), "os 3 níveis usam o mesmo relógio")
check(not cu.conferir_valores(), f"valores certos: sem aviso ({cu.conferir_valores()})")
cfg.definir("cura_forte_pct", 95)
check(any("devia ser menor" in a for a in cu.conferir_valores()), "forte com limite maior que leve: avisa")
chaves = {c for linha in CU.Cura.ajustes for c in linha if c in C.ESQUEMA}
check({f"cura_{n}_{s}" for n in ("leve", "magia", "forte") for s in ("ligada", "tecla", "pct", "mana")} <= chaves,
      "cartão tem os 3 níveis")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
