r"""Testes offline do Auto-ataque separado do Cavebot (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_ataque.py
"""
import json, queue, sys, tempfile, threading, time, types
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import numpy as np
import keyboard
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

# 1) migração das chaves
from app import config as C
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({"cavebot_mortos": 55, "cavebot_meta": 400, "cavebot_ataque": "space",
                           "cavebot_cura_tecla": "F1", "cavebot_loot_dist": 2}), encoding="utf-8")
cfg = C.Config(tmp)
d = json.loads(tmp.read_text(encoding="utf-8"))
check(cfg["ataque_mortos"] == 55 and cfg["ataque_loot_dist"] == 2, "contagem 55 e loot_dist migrados")
check("cavebot_mortos" not in d and "ataque_mortos" in d, "chave velha some do config.json")
check(cfg["cura_magia_tecla"] == "F1", "cura do Cavebot migrou para a Cura (magia)")
check(cfg["ataque_tecla_liga"] == "insert", "tecla padrão insert")
check(not cfg.avisos, f"sem avisos ({cfg.avisos})")

# 2) leitura da Battlelist em imagem sintética
from app.funcoes import ataque as A, cavebot as CB, FUNCOES
img = np.full((120, 175, 3), 26, np.uint8)
for i, alvo in enumerate((False, True)):
    y = 20 + i * 25
    img[y:y + 5, 10:111] = 0                      # retângulo de borda preta
    img[y + 1:y + 4, 11:110] = (75, 224, 0)
    if alvo:
        img[y - 10:y - 4, 12:40] = (0, 0, 230)
b = A.bichos_no_recorte(img, 0, 0)
check(len(b) == 2 and [x[2] for x in b] == [False, True], f"2 bichos, 2º é o alvo ({b})")
# bicho quase morto (1 px vermelho escuro) e com 0 de vida (miolo todo preto) continuam na lista
for vida in (1, 0):
    q = img.copy()
    q[46:49, 11:110] = 0
    q[46:49, 11:11 + vida] = (0, 0, 120)
    b = A.bichos_no_recorte(q, 0, 0)
    check(len(b) == 2 and b[1][2], f"alvo com {vida} px de vida continua na Battlelist e marcado ({b})")
check(A.bichos_no_recorte(np.full((60, 175, 3), 26, np.uint8), 0, 0) == [], "painel vazio: nenhum bicho")
check(A.AutoAtaque in FUNCOES and FUNCOES.index(A.AutoAtaque) < FUNCOES.index(CB.Cavebot), "Auto-ataque na lista antes do Cavebot")
check(A.AutoAtaque.aba == "ataque" and A.AutoAtaque.tecla_liga == "ataque_tecla_liga", "aba Ataque + tecla global")
check(not hasattr(CB, "Battlelist") and not hasattr(CB.Cavebot, "lutar"), "Cavebot não ataca mais sozinho")

# 3) lógica do Auto-ataque com jogo falso
from app.funcoes.base import Contexto, Parada
class H:
    def entre(self, a, b): return a
    def chance(self, p): return False
    def inteiro(self, a, b): return a
    def reacao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def tecla(self, jogo, t): self.feito.append(("tecla", t)); return True
    def clique(self, jogo, x, y, r=None): self.feito.append(("clique", x, y)); return True
    def clique_direito(self, jogo, x, y, r=None): self.feito.append(("direito", round(x), round(y))); return True
    def mouse_ocupado(self): return False
class Mapa:
    tw = th = 75; x0 = y0 = 0
    def tile(self, dx, dy): return (100 + dx * 75, 100 + dy * 75, 175 + dx * 75, 175 + dy * 75)
ent = Ent(); fila = queue.Queue()
ctx = Contexto(cfg, fila, ent)
at = A.AutoAtaque(ctx); cb = CB.Cavebot(ctx)
ctx.funcoes = {"ataque": at, "cavebot": cb}
cfg.definir("ataque_task", "-")  # sem ler a tela de verdade (a task tem teste próprio)
at.jogo = object(); at.preparar()
at.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
at.mapa = Mapa(); at.t_mapa = time.monotonic()
seq = []
at.bl = types.SimpleNamespace(bichos=lambda img: seq.pop(0), com_skull=lambda img, b: set())
alvo = [None]
A.tile_do_alvo = lambda img, mapa: alvo[0]
at.parar.clear()
at.thread = types.SimpleNamespace(is_alive=lambda: True)  # finge ligada
cfg.definir("ataque_meta", 57)
seq += [[(1, 1, False)]]; at.passo()
check(("tecla", "space") not in ent.feito, "1ª olhada sem alvo marcado: ainda não troca de alvo")
seq += [[(1, 1, False)]]; at.passo()
check(("tecla", "space") in ent.feito and at.ocupado(), "bicho sem alvo: aperta space e fica ocupado")
alvo[0] = (1, 0)
seq += [[(1, 1, True)]]; at.passo()
n = len(ent.feito)
seq += [[]]; at.passo()
check(cfg["ataque_mortos"] == 56 and ent.feito[n:] == [("direito", 212, 138)], f"morte contada e loot no tile +1,0 ({ent.feito[n:]})")
check(at.ocupado(), "segura o Cavebot logo depois do loot")
time.sleep(0.65)
seq += [[]]; at.passo()
check(not at.ocupado(), "Battlelist vazia: libera o Cavebot")
# longe: não looteia
alvo[0] = (5, 0); seq += [[(1, 1, True)], []]; n = len(ent.feito)
cb.thread = types.SimpleNamespace(is_alive=lambda: True); cb.parar.clear()
at.passo()
try:
    at.passo(); check(False, "meta deveria parar")
except Parada as p:
    check("57" in str(p) and cfg["ataque_mortos"] == 0, f"meta 57: para e zera ({p})")
check(not any(f[0] == "direito" for f in ent.feito[n:]), "corpo a 5 tiles: não looteia")
check(cb.parar.is_set(), "meta desliga o Cavebot também")

# bicho preso: ignora e libera o Cavebot
cfg.definir("ataque_meta", 0); at.preparar(); at.mapa = Mapa(); at.t_mapa = time.monotonic()
at.bl = types.SimpleNamespace(bichos=lambda img: seq.pop(0), com_skull=lambda img, b: set())
at.atacando_desde = time.monotonic() - 999
seq += [[(1, 1, True)]]; at.passo()
check(not at.ocupado() and at.ignorar_ate > time.monotonic(), "bicho preso: ignora e deixa o Cavebot andar")
seq += [[]]; at.passo()
check(cfg["ataque_meta"] == 0, "meta 0 = sem meta")

# 4) Cavebot respeita o Auto-ataque
cb.parar.clear(); cb.jogo = object(); cb.pontos = [1, 2]; cb.i = 0
cb.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
cb.cuidar_vida = lambda img: True
andou = []
cb.andar = lambda img: andou.append(1) or 0.0
at.ocupado_ate = time.monotonic() + 5
cb.passo(); check(not andou, "Auto-ataque ocupado: Cavebot não anda")
at.ocupado_ate = 0; cb.passo(); check(andou, "Auto-ataque livre: Cavebot anda")
at.thread = types.SimpleNamespace(is_alive=lambda: False); at.ocupado_ate = time.monotonic() + 5
andou.clear(); cb.passo(); check(andou, "Auto-ataque desligado: Cavebot só anda")
ctx.pausado.set(); at.thread = types.SimpleNamespace(is_alive=lambda: True)
check(not at.ocupado(), "pausado: não segura o Cavebot"); ctx.pausado.clear()

# 5) teclas globais do painel (sem abrir janela)
try:
    import tkinter  # noqa
except ImportError:
    sys.modules["tkinter"] = mock.MagicMock()
from app.ui import janela as J
registradas = {}
J.keyboard.add_hotkey = lambda t, cbk: registradas.setdefault(t, cbk) or t
J.keyboard.remove_hotkey = lambda h: registradas.pop(h, None)
logs = []
falso = types.SimpleNamespace(cfg=cfg, funcoes=[at, cb], fila=queue.Queue(), hotkey=None, hotkeys_funcao={},
                              escrever_log=lambda m, n="info": logs.append((n, m)),
                              lbl_sessao=types.SimpleNamespace(config=lambda **k: logs.append(("rotulo", k["text"]))))
J.Painel.registrar_hotkey(falso)
check(set(registradas) == {"pause", "insert"}, f"registra pause e insert ({set(registradas)})")
registradas["insert"]()
check(falso.fila.get_nowait() == ("alternar", at), "Insert manda ligar/desligar o Auto-ataque")
check("insert = Auto-ataque" in logs[-1][1], f"topo mostra a tecla ({logs[-1][1]})")
cfg.definir("ataque_tecla_liga", "pause"); registradas.clear()
J.Painel.registrar_hotkey(falso)
check(set(registradas) == {"pause"} and any(n == "erro" for n, _ in logs), "tecla repetida: avisa e não registra")
cfg.definir("ataque_tecla_liga", "insert")

# 6) evento "alternar" na fila da janela
alternados = []
falso2 = types.SimpleNamespace(fila=queue.Queue(), cfg=cfg, escrever_log=lambda *a: None,
                               alternar=lambda f, l: alternados.append((f, l)),
                               raiz=types.SimpleNamespace(after=lambda *a: None), processar_fila=None)
at.thread = types.SimpleNamespace(is_alive=lambda: False)
falso2.fila.put(("alternar", at)); J.Painel.processar_fila(falso2)
check(alternados == [(at, True)], "evento alternar liga a função desligada")
print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
