r"""Testes offline do Ciclo offline, da Flecha e do Cavebot (não abre o jogo, não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_offline.py
"""
import queue, sys, tempfile, time, types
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
from app.funcoes import cavebot as CB, flecha as FL, offline as OF
from app.funcoes.base import Contexto, Parada

tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)
class H:
    def entre(self, a, b): return a
    def inteiro(self, a, b): return int(a)
    def reacao(self): return 0
    def chance(self, p): return p >= 0.5
ctx = Contexto(cfg, queue.Queue(), types.SimpleNamespace(h=H()))

def montar(Cls):
    f = Cls(ctx); f.jogo = object()
    f.log = lambda m, n="info": logs.append((m, n))
    f.status = lambda m, n="info": None
    f.esperar = lambda s: not f.parar.is_set()
    return f
logs = []

# ---------------------------------------------------------------- Ciclo offline
check(OF.tempo_em_minutos("You can train here for 7h 14m.") == 434, "Training Zone: 7h 14m = 434 min")
check(OF.tempo_em_minutos("You can train here for 45m.") == 45 and OF.tempo_em_minutos("for 2h") == 120,
      "só minutos ou só horas")
check(OF.tempo_em_minutos("Training Zone") is None, "sem o tempo: None")

of = montar(OF.CicloOffline)
of.abri = False
cfg.definir("offline_seg_carga", 2.0); cfg.definir("offline_margem_min", 20); cfg.definir("offline_margem_max", 100)
of.agendar(1000.0, 600)
check(of.prox == 1000.0 + 600 * 2 + 20 and cfg["offline_proximo"] == of.prox,
      "spear com 600 cargas: volta em 600 x 2 s + margem")
cfg.definir("offline_proximo", 0.0)

fechou = []
of.fechar = lambda: fechou.append(1) or True
of.falhas = 0
esperas = []
for _ in range(len(OF.ESPERAS_FALHA)):
    antes = time.time()
    of.falhou("server save")
    esperas.append(of.prox - antes)
# cada espera dentro da sua faixa (as duas últimas faixas são iguais: a ordem entre elas é sorteada)
check(len(fechou) == len(OF.ESPERAS_FALHA)
      and all(lo - 1 <= e <= hi + 1 for e, (lo, hi) in zip(esperas, OF.ESPERAS_FALHA)),
      f"login que falha: fecha o jogo e espera cada vez mais ({[int(e) for e in esperas]} s)")
check(sum(a for a, _ in OF.ESPERAS_FALHA) >= 45 * 60, "as esperas somam tempo para um server save (~1 h)")
try:
    of.falhou("server save"); check(False, "deveria desligar depois de todas as tentativas")
except Parada as p:
    check("server save" in str(p), f"depois de todas as tentativas, desliga ({p})")
cfg.definir("offline_proximo", 0.0)

fechou.clear(); of.abri = True; of.encerrar()
check(fechou == [1] and any("fechando o jogo que eu abri" in m for m, _ in logs),
      "desligado no meio do login: fecha o jogo que ele abriu")
fechou.clear(); of.abri = False; of.encerrar()
check(fechou == [], "jogo aberto por você: não fecha")

# ler_mao: duas leituras iguais; sem spear na mochila olha mais quadros
leit = []
of.capturar = lambda: object()
of.spear = types.SimpleNamespace(ler=lambda img: leit.pop(0), reservas=lambda img: [])
leit[:] = [(True, 800, "800", None)] * 8
check(of.ler_mao(8) == (True, 800, []), "mão com 800 e mochila vazia")
check(len(leit) == 4, f"sem spear na mochila: olhou metade dos quadros antes de acreditar ({8 - len(leit)})")
leit[:] = [(True, 0, "0", None)] * 8
check(of.ler_mao(8)[0] is False, "0 cargas = sem spear")
leit[:] = [(None, None, "", None)]
check(of.ler_mao(8) is None, "sem Inventory: None")

# ---------------------------------------------------------------- Flecha
fl = montar(FL.Flecha)
seq = []
fl.capturar = lambda: object()
fl.leitor = types.SimpleNamespace(ler=lambda img: seq.pop(0), estoque=lambda img: est.pop(0) if est else [])
seq[:] = [(True, None, "?"), (True, 40, "40"), (True, 40, "40")]
est = [[(10, (1, 1))], [], [(10, (1, 1)), (5, (2, 2))]]
check(fl.ler_confirmado() == (True, 40, [(10, (1, 1)), (5, (2, 2))]),
      "animação por cima numa leitura: espera duas iguais e fica com o maior estoque visto")
seq[:] = [(True, 40, "40"), (True, 39, "39"), (True, 39, "39")]; est = []
check(fl.ler_confirmado()[1] == 39, "número mudou entre leituras: vale o que repetiu")
seq[:] = [(None, None, "")]
check(fl.ler_confirmado() is None, "sem Inventory: None")

# ---------------------------------------------------------------- Cavebot
cb = montar(CB.Cavebot)
cfg.definir("cavebot_teclas", "w a s d")
check([cb.tecla_de(d) for d in ("cima", "esq", "baixo", "dir")] == ["w", "a", "s", "d"], "teclas WASD")
cfg.definir("cavebot_teclas", "setas")
check(cb.tecla_de("cima") == "up" and cb.tecla_de("dir") == "right", "'setas': as setas do teclado")
cfg.definir("cavebot_teclas", "x y")
check(cb.tecla_de("baixo") == "s", "configuração errada: volta para WASD")
check(CB.Cavebot.direcoes((10, -3)) == ["dir", "cima", "baixo"], "rota à direita: dir, cima, baixo")

class Outra:
    def __init__(self, oc): self.oc = oc
    def ocupado(self): return self.oc
ctx.funcoes = {"cavebot": cb, "ataque": Outra(False), "kite": Outra(False), "pele": Outra(False)}
check(not cb.ataque_ocupado(), "ninguém ocupado: anda")
ctx.funcoes["pele"] = Outra(True)
check(cb.ataque_ocupado(), "a Pele achou um corpo: o Cavebot espera")
ctx.funcoes["pele"] = Outra(False); ctx.funcoes["kite"] = Outra(True)
check(cb.ataque_ocupado(), "o Kite andando: o Cavebot espera")

from app.funcoes import pele as PE
pl = PE.Pele(ctx)
check(not pl.ocupado(), "Pele desligada: nunca ocupada")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
