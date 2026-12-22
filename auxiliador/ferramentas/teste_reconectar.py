r"""Testes offline do Reconectar (não abre o jogo, não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_reconectar.py
"""
import queue, sys, tempfile, types
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C
from app.funcoes import reconectar as R
from app.funcoes.base import Contexto, Parada

tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)
class H:
    def entre(self, a, b): return a
check(not any("senha" in str(cfg[k]).lower() for k in cfg._d if k.startswith("reconectar")), "config não guarda senha")
ctx = Contexto(cfg, queue.Queue(), types.SimpleNamespace(h=H()))
ctx.humano = H()

# limite por hora
horas = [0, 10, 20]
check(not R.passou_do_limite(horas, 100, 6), "3 reconexões: dentro do limite")
horas = list(range(10))
check(R.passou_do_limite(horas, 100, 6), "10 reconexões em 1 h: passou do limite")
horas = [0, 1, 2]
check(not R.passou_do_limite(horas, 4000, 1) and horas == [], "reconexões velhas saem da conta")

# máquina de estados do passo()
class Jogo:
    def __init__(s): s.est = "ok"; s.img = object()
    def estado(s): return s.est
    def capturar(s): return s.img if s.est == "ok" else None
f = R.Reconectar(ctx)
f.jogo = Jogo()
msgs = []
f.log = lambda m, n="info": msgs.append(m); f.status = lambda m, n="info": None
f.esperar = lambda s: True
f.refs = {}; f.visto_dentro = None; f.fora_desde = None; f.espera = 0; f.falhas = 0
f.proxima = 0; f.dentro_desde = None; f.horas = []; f.abri = False
dentro = [False]
f.dentro = lambda img: dentro[0]
chamou = []
f.entrar = lambda: chamou.append(1) or True
R.tela.bip = lambda: None

f.passo(); check(not chamou and f.visto_dentro is None, "fora do jogo e nunca vi dentro: não faz nada")
dentro[0] = True; f.passo(); check(f.visto_dentro is not None, "vi o Inventory: começa a vigiar")
dentro[0] = False; f.passo()
check(f.fora_desde is not None and not chamou, "sumiu o Inventory: espera confirmar a queda")
f.espera = 0; f.passo()
check(len(chamou) == 1 and len(f.horas) == 1, "queda confirmada: tentou entrar e contou a reconexão")
# falhas seguidas desligam
f.entrar = lambda: False
try:
    for _ in range(len(R.ESPERAS_FALHA) + 2):
        f.visto_dentro = 1.0; f.fora_desde = 0.0; f.espera = 0; f.proxima = 0
        f.passo()
    check(False, "falhas seguidas deveriam desligar")
except Parada:
    check(True, "falhas seguidas desligam a função")
# client fechado, abrir desligado
f2 = f; f2.falhas = 0; f2.proxima = 0; f2.jogo.est = "fechado"; f2.fora_desde = 0.0; f2.espera = 0
abriu = []; f2.abrir = lambda: abriu.append(1) or True; f2.entrar = lambda: True
f2.passo(); check(not abriu, "client fechado e 'abrir' desligado: não abre")
cfg.definir("reconectar_abrir_client", True); f2.passo(); check(abriu, "com 'abrir' ligado: abre o client")
sys.exit(0 if ok else 1)
