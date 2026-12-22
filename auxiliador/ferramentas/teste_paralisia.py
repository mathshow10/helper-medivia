r"""Testes offline do Anti-paralyze (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_paralisia.py
"""
import json, queue, sys, tempfile
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import numpy as np
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C, tela
from app.config import RECURSOS
from app.funcoes import paralisia as P, FUNCOES
from app.funcoes.base import Contexto, PRIORIDADE_MAGIA, RelogioMagias

tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({}), encoding="utf-8")
cfg = C.Config(tmp)

# 1) estrutura e config
check(P.AntiParalyze in FUNCOES and P.AntiParalyze.aba == "cura", "na lista de funções, aba Cura")
check(cfg["paralisia_vida_pct"] == 80, "limite padrão 80%")
check(cfg["paralisia_tecla"].lower() == "shift+f2", "hotkey padrão Shift+F2 (incuro no client)")
check(PRIORIDADE_MAGIA["cura"] < PRIORIDADE_MAGIA["paralisia"] < PRIORIDADE_MAGIA["spear"],
      "no exhaust: Cura primeiro, depois o anti-paralyze, depois o resto")
r = RelogioMagias(); r.pedidos["cura"] = 10.0
check(not r.reservar("paralisia", 10.1), "Cura esperando: o anti-paralyze não passa na frente")

# 2) decisão
check(P.decidir(False, 90, 80) == "nada", "sem paralyze: nada")
check(P.decidir(True, 90, 80) == "incuro", "paralisado com 90%: incuro")
check(P.decidir(True, 80, 80) == "cura", "paralisado com 80% (não é acima): deixa a Cura")
check(P.decidir(True, 50, 80) == "cura", "paralisado com 50%: deixa a Cura")
check(P.decidir(True, 95, 80, emergencia=True) == "cura", "Cura em emergência: não aperta")
check(P.decidir(True, None, 80) == "cego", "sem ler a vida: não aperta")

# 3) o ícone é achado na tela (montada com a imagem de referência) e a fome não confunde
ref = tela.carregar_imagem(RECURSOS / "paralisia_ref.png")
fome = tela.carregar_imagem(RECURSOS / "fome_ref.png")
img = np.full((400, 600, 3), 26, np.uint8)
img[100:115, 560:575] = fome
loc = lambda: tela.Localizador(ref, P.MATCH_ICONE, area_frac=(0.78, 0, 1, 0.65))
check(loc().buscar(img)[0] is None, "só o ícone de fome: não é paralyze")
img2 = img.copy(); img2[100:115, 540:555] = ref
check(loc().buscar(img2)[0] == (540, 100), "ícone de paralyze achado")

# 4) função com jogo falso
class H:
    def entre(self, a, b): return a
    def reacao(self): return 0
    def tempo(self, s): return s
    def distracao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def tecla(self, jogo, t): self.feito.append(t); return True
import app.funcoes.base as _B; _B.EXHAUST = 0.0
cfg.definir("reacao_min", 0.0); cfg.definir("reacao_max", 0.0)
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
f = P.AntiParalyze(ctx); f.jogo = object(); f.preparar()
estado = {"par": True, "vida": 0.9}
f.capturar = lambda: img2 if estado["par"] else img
P.vida = lambda leitor, im: estado["vida"]
f.loc = loc()

f.passo(); check(ent.feito == ["Shift+F2"], f"paralisado 90%: aperta o incuro ({ent.feito})")
ent.feito.clear(); f.passo(); check(ent.feito == [], "logo depois: espera o incuro fazer efeito")
f.t_ultima = 0.0; estado["vida"] = 0.7; f.passo(); check(ent.feito == [], "vida 70%: não aperta (Cura)")
estado["vida"] = None; f.passo(); check(ent.feito == [], "sem ler a vida: não aperta")
estado["vida"] = 0.95; ctx.pausado.set(); f.passo(); check(ent.feito == [], "pausado: não aperta"); ctx.pausado.clear()
cura = mock.MagicMock(); cura.ligada = True; cura.emergencia.return_value = True
ctx.funcoes["cura"] = cura
f.passo(); check(ent.feito == [], "Cura em emergência: não aperta")
cura.emergencia.return_value = False
f.passo(); check(ent.feito == ["Shift+F2"], "Cura sem emergência: aperta")
estado["par"] = False; ent.feito.clear(); f.passo()
check(ent.feito == [] and f.falhas == 0, "paralyze saiu: para e zera as tentativas")
estado["par"] = True; f.t_ultima = 0.0
cfg.definir("paralisia_tecla", "-"); f.passo(); check(ent.feito == [], "hotkey -: só mostra")
cfg.definir("paralisia_tecla", "Shift+F2")
# não sai: avisa depois de FALHAS_AVISO e fica mais devagar
for _ in range(P.FALHAS_AVISO + 1):
    f.t_ultima = 0.0; f.passo()
logs = []
while not ctx.fila.empty():
    e = ctx.fila.get()
    if e[0] == "log": logs.append(e[2])
check(any("não saiu" in l for l in logs), "não saiu depois de várias: avisa no registro")
check(f.espera == P.ESPERA_FALHANDO[0], "e espera mais entre as tentativas")

check(tmp.exists(), "config de teste intacto")
print("tudo OK" if ok else "HOUVE FALHA")
sys.exit(0 if ok else 1)
