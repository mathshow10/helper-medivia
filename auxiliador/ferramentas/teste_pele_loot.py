r"""Testes offline da Pele ao lootear (clique direito seu no corpo -> F10). Não aperta nada no jogo.

Uso (de dentro de auxiliador\):  python ferramentas\teste_pele_loot.py
"""
import sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
import queue
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app.funcoes import FUNCOES, pele_loot as PL
from app.funcoes.pele import Mapa

# 1) quais cliques merecem F10
def clique(**k):
    base = dict(t_desce=10.0, t_sobe=10.12, tile=(1, 0))
    base.update(k)
    return PL.Clique(**base)

m = lambda c, dist=1, ult=0.0, iv=0.8: PL.motivo_ignorar(c, dist, ult, iv)
check(m(clique()) is None, "corpo do lado, clique rápido, jogo em foco: F10")
check(m(clique(tile=(-1, 1))) is None, "diagonal também conta")
check(m(clique(helper=True)) == "clique do helper", "clique do próprio helper: não")
check(m(clique(foco=False)) == "jogo fora de foco", "jogo fora de foco: não")
check(m(clique(junto=True)) is not None, "shift/ctrl/alt ou esquerdo junto: não")
check(m(clique(t_sobe=10.9)) == "botão segurado", "botão segurado (arrasto): não")
check(m(clique(t_sobe=None)) == "botão segurado", "ainda não soltou: não")
check(m(clique(tile=None)) == "fora do mapa", "clique na mochila/Battlelist: não")
check(m(clique(tile=(2, 0))) == "longe", "corpo a 2 tiles com distância 1: não")
check(m(clique(tile=(2, 0)), dist=3) is None, "corpo a 2 tiles com distância 3: F10")
check(m(clique(vivo=True)) == "bicho vivo no tile (ataque)", "bicho vivo no tile (clique de atacar): não")
check(m(clique(tile=(0, 0), vivo=True)) is not None, "o seu próprio tile (tem barra de vida): não")
check(m(clique(), ult=9.8) == "faca de agora há pouco", "F10 de 0,3 s atrás: não repete")
check(m(clique(), ult=9.0) is None, "F10 de 1,1 s atrás: pode")

# 2) tile do ponto do mapa (o clique vira tile em relação ao personagem)
mp = Mapa(0, 0, 15 * 32, 11 * 32)
check(mp.tile_do_ponto(7 * 32 + 16, 5 * 32 + 16) == (0, 0), "meio do mapa = seu tile")
check(mp.tile_do_ponto(8 * 32 + 3, 5 * 32 + 30) == (1, 0), "tile da direita")
check(mp.tile_do_ponto(-5, 10) is None, "fora do mapa: None")

# 3) a função está no painel, na aba Caçada, e o laço vê o clique de ponta a ponta
check(PL.PeleLoot in FUNCOES, "Pele ao lootear está na lista de funções")
from app.config import ESQUEMA
for k in ("pele_loot_atraso_min", "pele_loot_atraso_max", "pele_loot_dist"):
    check(k in ESQUEMA, f"{k} no config")

class Cfg(dict):
    def faixa(self, a, b):
        x, y = self[a], self[b]
        return (x, y) if x <= y else (y, x)

check(PL.ESPERA_SERVIDOR >= 0.25, "faca espera o servidor depois de abrir o corpo (antes saía cedo demais e era ignorada)")

cfg = Cfg(pele_tecla="x", pele_loot_atraso_min=0.0, pele_loot_atraso_max=0.0, pele_loot_dist=1)

class Entrada:
    def __init__(self):
        self.direito = False
        self.teclas = []
        self.pos = (8 * 32 + 10, 5 * 32 + 10)  # tile (1, 0)
    def ocupada(self): return False
    def cursor(self): return self.pos
    def apertado(self, vk): return vk == PL.VK_RBUTTON and self.direito
    def tecla_em_foco(self, jogo, nome): self.teclas.append(nome); return True
    def mouse_ocupado(self): return False

class Jogo:
    def achar(self): return 1
    def em_foco(self): return True
    def da_tela(self, x, y): return x, y
    def capturar(self): return "img"

class Humano:
    def entre(self, a, b): return a

class Ctx:
    pass

ctx = Ctx(); ctx.cfg = cfg; ctx.fila = queue.Queue(); ctx.entrada = Entrada(); ctx.humano = Humano()
import threading
ctx.pausado = threading.Event(); ctx.funcoes = {}
f = PL.PeleLoot(ctx); f.jogo = Jogo(); f.preparar()
f.achar_mapa = lambda img: setattr(f, "mapa", mp) or mp
with mock.patch.object(PL, "tem_criatura", return_value=False):
    c = f.apertou()
    check(c.tile == (1, 0) and not c.vivo, "apertou: viu o tile do corpo")
    c.t_desce -= 0.1
    f.soltou(c)
check(ctx.entrada.teclas == ["x"], "soltou: apertou a faca (X) uma vez")
with mock.patch.object(PL, "tem_criatura", return_value=False):
    c = f.apertou(); f.soltou(c)
check(ctx.entrada.teclas == ["x"], "segundo clique logo em seguida: não repete")
f.t_f10 = 0.0
with mock.patch.object(PL, "tem_criatura", return_value=True):
    c = f.apertou(); f.soltou(c)
check(ctx.entrada.teclas == ["x"], "clique em bicho vivo: nada")
with mock.patch.object(PL, "tem_criatura", return_value=False):
    c = f.apertou()
    ctx.entrada.pos = (12 * 32, 5 * 32)  # mexeu o mouse para longe antes do F10
    f.soltou(c)
check(ctx.entrada.teclas == ["x"], "mouse saiu do corpo antes do F10: nada")

print("TUDO OK" if ok else "ALGO FALHOU")
sys.exit(0 if ok else 1)
