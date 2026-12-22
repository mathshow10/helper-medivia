r"""Testes offline do "Conjurar até o cap" (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_conjurar.py
No Windows também lê ferramentas\capacidade_exemplo.png com o OCR de verdade.
"""
import json, os, queue, sys, tempfile
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C, tela
from app.funcoes import FUNCOES, conjurar as CJ
from app.funcoes.base import Contexto

# 1) texto da cap
check(CJ.interpretar_cap("Capacity: 1120") == 1120, "Capacity: 1120")
check(CJ.interpretar_cap("1120") == 1120, "só o número")
check(CJ.interpretar_cap("Capacity:1O5") == 105, "O no lugar de zero")
check(CJ.interpretar_cap("") is None and CJ.interpretar_cap("Capacity:") is None, "sem número: None")

# 2) estrutura
check(CJ.Conjurar in FUNCOES and CJ.Conjurar.aba == "treino", "na lista, aba Treino")
check("magia" in CJ.Conjurar.conflitos, "não liga junto com o Magic Level")
chaves = {c for linha in CJ.Conjurar.ajustes for c in linha if c in C.ESQUEMA}
check({"conjurar_tecla", "conjurar_mana", "conjurar_cap_min"} <= chaves, "cartão tem tecla, custo e cap mínima")
check(C.ESQUEMA["conjurar_tecla"][0] == "f11", "tecla padrão f11")

# 3) OCR de verdade numa captura (só no Windows)
exemplo = RAIZ / "ferramentas" / "capacidade_exemplo.png"
if sys.platform == "win32" and exemplo.exists():
    from app import ocr_windows
    leitor = CJ.LeitorCap()
    leitor.area = lambda img: img
    lido = leitor.ler(tela.carregar_imagem(exemplo))
    check(lido == 1120, f"OCR lê a cap da captura ({lido})")
    cap2 = tela.carregar_imagem(RAIZ / "ferramentas" / "capacidade_exemplo2.png")[:, 67:]  # "Capacity: 396"
    lido = leitor.ler(cap2)
    # O OCR muda com a versão do Windows, e o do GitHub Actions não lê este recorte. Não ler pode (a função
    # tenta de novo na rodada seguinte); ler um número errado, nunca.
    aceitos = (396, None) if os.environ.get("GITHUB_ACTIONS") else (396,)
    check(lido in aceitos, f"OCR lê 'Capacity: 396' ({lido}; antes lia '3%' = 3)")
    from app.funcoes import magia as MG
    mana = tela.carregar_imagem(RAIZ / "ferramentas" / "mana_exemplo.png")  # "367 / 995" em cima do roxo
    lido = MG.interpretar(ocr_windows.ler(MG.preparar_texto(mana), pronta=True))
    check(lido == (367, 995), f"OCR lê a mana máxima da barra ({lido}; antes lia 195)")
check(MG.interpretar("195", 0.37) is None if sys.platform == "win32" else True,
      "número solto não vira mana máxima")

# 4) função com jogo falso
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({"mana_total": 900}), encoding="utf-8")
cfg = C.Config(tmp)
cfg.definir("conjurar_mana", 80); cfg.definir("conjurar_reserva", 70); cfg.definir("reserva_combate", 0); cfg.definir("conjurar_cap_min", 30)

class H:
    def entre(self, a, b): return a
    def reacao(self): return 0
    def tempo(self, b): return 0
    def distracao(self): return 0
    def chance(self, p): return False
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def tecla(self, jogo, t): self.feito.append(t); return True

leituras = []
CJ.tela.bip = lambda *a, **k: None  # sem barulho no teste
import app.funcoes.base as _B; _B.EXHAUST = 0.0  # passos seguidos sem esperar o exhaust de verdade
def montar():
    ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
    f = CJ.Conjurar(ctx); f.jogo = object()
    with mock.patch.object(CJ, "conferir_mana_total"):
        f.capturar = lambda: None
        f.preparar()
    f.ler = lambda: leituras.pop(0)
    f.esperar = lambda s: not f.parar.is_set()
    return f, ent

f, ent = montar()
leituras[:] = [(100, 500)]
f.passo()
check(ent.feito == [], "mana 100 < 80+70: espera, não aperta")

leituras[:] = [(400, 500), (330, 479)]
f.passo()
check(ent.feito == ["f11"] and f.stats.get("conjuradas") == 1, "mana e cap caíram: conta 1")

leituras[:] = [(400, None)]
f.passo()
check(len(ent.feito) == 1 and f.falhas_leitura == 1, "não leu a cap: não aperta")

leituras[:] = [(400, 479), (400, 479)]
f.passo()
check(f.falhas == 1, "nada caiu: falha")

leituras[:] = [(400, 479), (320, 479)]
f.passo()
check(f.sem_cap == 1 and not f.parar.is_set(), "mana caiu e cap não (1x): continua")
leituras[:] = [(400, 479), (320, 479)]
f.passo()
check(f.parar.is_set(), "mana caiu e cap não (2x): para")

f, ent = montar()
leituras[:] = [(400, 25), (400, 25)]
f.passo()
check(f.parar.is_set() and ent.feito == [], "cap 25 < 30 (lida 2x): para sem apertar")

f, ent = montar()
leituras[:] = [(400, 5), (400, 500), (400, 500), (330, 480)]
f.passo()
check(not f.parar.is_set(), "cap baixa lida 1x só: não para")
f.passo()
check(ent.feito == ["f11"], "e segue conjurando")

f, ent = montar()
for _ in range(cfg["max_tentativas"]):
    leituras[:] = [(400, 500), (400, 500)]
    f.passo()
leituras[:] = [(400, 500)]
try:
    f.passo(); parou = False
except CJ.Parada:
    parou = True
check(parou, "tecla nunca funciona: desliga com aviso")

# 4b) cap acabou: liga o Magic Level sozinho (16/12)
def eventos(f):
    evs = []
    while not f.ctx.fila.empty():
        evs.append(f.ctx.fila.get_nowait())
    return [e for e in evs if e[0] == "ligar"]
f, ent = montar()
f.ctx.funcoes = {"magia": object()}
leituras[:] = [(400, 25), (400, 25)]
f.passo()
ev = eventos(f)
check(f.parar.is_set() and len(ev) == 1 and ev[0][1] == "magia", f"cap acabou: para e pede para ligar o Magic Level ({ev})")
f, ent = montar()
f.ctx.funcoes = {"magia": object()}
cfg.definir("conjurar_depois_magia", False)
leituras[:] = [(400, 25), (400, 25)]
f.passo()
check(f.parar.is_set() and eventos(f) == [], "chave desligada: só para, não liga nada")
cfg.definir("conjurar_depois_magia", True)
f, ent = montar()
f.ctx.funcoes = {"magia": object()}
for _ in range(cfg["max_tentativas"]):
    leituras[:] = [(400, 500), (400, 500)]
    f.passo()
leituras[:] = [(400, 500)]
try:
    f.passo()
except CJ.Parada:
    pass
check(eventos(f) == [], "parada por erro (hotkey): não liga o Magic Level")
check("conjurar_depois_magia" in {c for l in CJ.Conjurar.ajustes for c in l}, "caixinha no cartão")

# 5) rodadas com mana sorteada
class H2(H):
    def __init__(self, pct): self.pct = pct
    def entre(self, a, b): return self.pct if a >= 1 else a
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent); ctx.humano = H2(90)
f = CJ.Conjurar(ctx); f.jogo = object()
with mock.patch.object(CJ, "conferir_mana_total"):
    f.capturar = lambda: None
    f.preparar()
f.ler = lambda: leituras.pop(0); f.esperar = lambda s: not f.parar.is_set()
check(f.gatilho == 810, f"sorteou 90% de 900 = 810 ({f.gatilho})")
leituras[:] = [(400, 500)]
f.passo()
check(ent.feito == [], "mana 400 < 810: espera encher")
f.mana_vista, f.cap_vista = 400, 500
dica = "\n".join(f.detalhes())
check("conjura com mana 810 (faltam 410)" in dica and "Mana agora: 400" in dica and "Cap: 500" in dica,
      "dica do cartão mostra a mana alvo, a atual e a cap")
leituras[:] = [(820, 500), (740, 480)]
f.passo()
check(ent.feito == ["f11"] and f.gastando, "chegou em 810: começa a rodada")
leituras[:] = [(300, 480), (220, 460)]
f.passo()
check(len(ent.feito) == 2, "na rodada conjura mesmo abaixo de 810")
f.h.pct = 20
leituras[:] = [(140, 460)]
f.passo()
check(not f.gastando and f.stats.get("rodadas") == 1 and f.gatilho == 180, f"mana acabou: nova rodada sorteada ({f.gatilho})")
f.h.pct = 5
f.sortear()
check(f.gatilho == 150, "sorteio abaixo do custo + reserva vira 150")

# 6) magia não sai na beirada da mana (09/12: desligava 3x com mana 182, custo 110 + reserva 70)
f, ent = montar()
for _ in range(cfg["max_tentativas"] + 1):
    leituras[:] = [(200, 500), (200, 500)]
    f.passo()
check(not f.parar.is_set() and f.falhas == 0, "beirada da mana: não conta como hotkey errada")
check(f.precisa() >= 210, f"sobe o piso e espera mais mana ({f.precisa()})")
n = len(ent.feito)
leituras[:] = [(205, 500)]
f.passo()
check(len(ent.feito) == n, "abaixo do piso: não aperta")
leituras[:] = [(400, 500), (290, 480)]
f.passo()
check(len(ent.feito) == n + 1 and f.stats.get("conjuradas") == 1, "com mana sobrando conjura")
leituras[:] = [(240, 500), (240, 500)]
f.passo()
check(f.falhas == 1, "com mana longe da beirada e nada cai: aí conta como falha")

# 7) custo de verdade maior que o do cartão (aprende pela mana que cai)
f, ent = montar()
for _ in range(3):
    leituras[:] = [(600, 500), (480, 480)]
    f.passo()
check(f.custo() == 120 and f.precisa() == 190, f"aprendeu custo 120 ({f.custo()})")
cfg.definir("conjurar_mana", 90); f.ao_mudar_config("conjurar_mana")
check(f.custo() == 90 and f.piso == 0, "mexeu no custo: aprende de novo")
cfg.definir("conjurar_mana", 80)

# 8) mana lida no número da barra (13/12: a fração × mana_total velha não batia com o jogo)
f, ent = montar()
class LeitorFalso:
    def __init__(self): self.texto = None; self.fracao_ = 0.5
    def ler_texto(self, img): return self.texto
    def mana(self, img, total): return round(self.fracao_ * total)
f.leitor = LeitorFalso()
f.leitor.texto = (578, 900)
check(f.ler_mana(object()) == 578 and f.mana_do_texto, "usa o número escrito na barra")
f.leitor.texto = None
check(f.ler_mana(object()) == 450 and not f.mana_do_texto, "sem OCR: volta para a barra × mana_total")
f.leitor.texto = (600, 950)
f.ler_mana(object())
check(cfg["mana_total"] == 900, "máxima nova lida 1x: ainda não troca")
f.ler_mana(object())
check(cfg["mana_total"] == 950, f"máxima nova lida 2x: atualiza mana_total ({cfg['mana_total']})")
f.leitor.texto = (600, 990); f.ler_mana(object()); f.leitor.texto = (600, 950); f.ler_mana(object())
check(cfg["mana_total"] == 950 and f.maxima_nova is None, "leitura solta diferente não troca")
cfg.definir("mana_total", 900)

sys.exit(0 if ok else 1)
