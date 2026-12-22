"""Loot do corpo: anda até o corpo, clica e leva a faca. Sem jogo, sem apertar tecla."""
import json, queue, sys, tempfile, time, types
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
falhou = []
def check(ok, msg):
    print(("OK    " if ok else "FALHA ") + msg)
    if not ok: falhou.append(msg)
from app import config as C
from app.funcoes import corpo as K, FUNCOES
from app.funcoes.base import Contexto
tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}")
cfg = C.Config(tmp)
class H:
    def entre(self, a, b): return a
    def chance(self, p): return False
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def segurar_tecla(self, jogo, t, seg): self.feito.append(("segura", t, round(seg, 2))); return True
    def tecla(self, jogo, t): self.feito.append(("tecla", t)); return True
    def clique_direito(self, jogo, x, y, r=None): self.feito.append(("direito", round(x), round(y))); return True
    def mouse_ocupado(self): return False
class Mapa:
    tw = th = 75
    def tile(self, dx, dy): return (100 + dx * 75, 100 + dy * 75, 175 + dx * 75, 175 + dy * 75)
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
lc = K.LootCorpo(ctx); ctx.funcoes = {"loot_corpo": lc}
check(K.LootCorpo in FUNCOES, "registrada em FUNCOES")
lc.jogo = types.SimpleNamespace(capturar=lambda: np.zeros((10, 10, 3), np.uint8))
lc.preparar(); lc.parar.clear()
lc.mapa = Mapa(); lc.achar_mapa = lambda img: lc.mapa
pos = [0, 0]   # deslocamento simulado
def fake_andou(antes, depois, mapa, alcance=3): return tuple(fake_andou.mov)
fake_andou.mov = (0, 0)
K.quanto_andou = fake_andou
K.mapa_mexeu = lambda a, b, m: False
# anda de uma vez: corpo a 4 tiles à direita -> segura "d" (3 tiles) e fica colado
fake_andou.mov = (3, 0)
n = len(ent.feito); r = lc.ir_ao_corpo((4, 0))
check(r == (1, 0) and ent.feito[n][0] == "segura" and ent.feito[n][1] == "d" and len(ent.feito) - n == 1, f"4 tiles: UMA tecla segurada, sem parar a cada tile ({ent.feito[n:]}, {r})")
fake_andou.mov = (1, 0)
n = len(ent.feito); r = lc.ir_ao_corpo((2, 0))
check(r == (1, 0) and ent.feito[n][0] == "tecla", f"falta 1 tile: um toque ({ent.feito[n:]})")
n = len(ent.feito); check(lc.ir_ao_corpo((0, 1)) == (0, 1) and len(ent.feito) == n, "corpo colado: não anda")
fake_andou.mov = (0, 0)
n = len(ent.feito); check(lc.ir_ao_corpo((4, 0)) is None and lc.somar and len(ent.feito) - n <= 6, "bloqueado: desiste depois de poucas tentativas")
lc.seg = 0.25
fake_andou.mov = (3, 0); lc.ir_ao_corpo((4, 0))
check(lc.seg != 0.25 and 0.1 <= lc.seg <= 0.6, f"calibra segundos por tile ({lc.seg:.3f})")
# modo teclas
cfg.definir('corpo_andar', 1)
# lootear de longe: anda e clica
fake_andou.mov = (2, 0)
n = len(ent.feito); lc.lootear((3, 0))
check(ent.feito[n][0] in ("segura", "tecla") and ent.feito[-1][0] == "direito", f"anda e clica ({ent.feito[n:]})")
n = len(ent.feito); lc.lootear((6, 0))
check(not ent.feito[n:], "corpo além de corpo_dist: não faz nada")
lc.corpo_morreu((2, 0), time.monotonic())
lc.corpo_morreu((2, 0), time.monotonic() - 5)
check(lc.fila_corpos.qsize() == 1, "alvo visto há muito tempo não vale")
# modo padrão: clica de longe, jogo anda sozinho, mede onde o corpo ficou
cfg.definir("corpo_andar", 0)
fake_andou.mov = (2, 0)
n = len(ent.feito); lc.lootear((3, 0))
check([f[0] for f in ent.feito[n:]] == ["direito"], f"de longe: só o clique, sem teclas ({ent.feito[n:]})")
check(lc.esperar_chegar(None, (3, 0)) == (1, 0), "depois de andar 2 tiles o corpo fica em +1,0")
fake_andou.mov = None
K.quanto_andou = lambda *a, **k: None
check(lc.esperar_chegar(None, (3, 0)) is None, "não mediu: devolve None (sem faca)")
sys.exit(1 if falhou else 0)
