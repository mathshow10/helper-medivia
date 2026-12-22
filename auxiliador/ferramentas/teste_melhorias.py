r"""Testes offline das melhorias de 08/12 na Cura, no Auto-ataque e no Cavebot (sem jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_melhorias.py
"""
import json, queue, sys, tempfile, time, types
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import numpy as np
import cv2
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

# 1) config: padrões e chaves novas. Parte de um config vazio (só padrões), nunca do config.json
# pessoal, que tem os valores que o usuário escolheu (emergência 20%, teclas, geometria do painel...).
from app import config as C
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)
check(not cfg.avisos, f"config novo (só padrões) abre sem avisos ({cfg.avisos})")
check(C.ESQUEMA["cura_mana_tecla"][0] == "-" and C.ESQUEMA["cura_mana_pct"][0] == 30,
      "poção de mana começa desligada (-), 30% (padrão; o config.json pode ter outro valor)")
check(cfg["cura_emergencia_pct"] == 40 and cfg["cavebot_perdido_seg"] == 10.0, "emergência 40% e perdido 10 s")
check(cfg["ataque_mortos"] == 0, "contagem de mortes começa em 0")

# 2) Cura: escolha com mana
from app.funcoes import cura as CU, ataque as A, cavebot as CB
for k, v in (("cura_magia_tecla", "f1"), ("cura_magia_pct", 70), ("cura_pocao_tecla", "f2"), ("cura_pocao_pct", 50),
             ("cura_runa_tecla", "-"), ("cura_mana_tecla", "f3"), ("cura_mana_pct", 30), ("cura_emergencia_pct", 40),
             ("cura_mana_ligada", True), ("cura_magia_ligada", True), ("cura_pocao_ligada", True),
             ("cura_runa_ligada", True)):  # interruptores do config.json de verdade não valem aqui
    cfg.definir(k, v)
todos = {"magia", "item"}
check(CU.escolher(cfg, 90, todos, 20) == ["mana"], "vida cheia, mana 20%: poção de mana")
check(CU.escolher(cfg, 90, todos, 50) == [], "vida cheia, mana 50%: nada")
check(sorted(CU.escolher(cfg, 45, todos, 10)) == ["magia", "pocao"], "vida 45% e mana 10%: vida primeiro (poção de vida)")
check(sorted(CU.escolher(cfg, 65, todos, 10)) == ["magia", "mana"], "vida 65%: magia + poção de mana no item")
check(CU.escolher(cfg, 90, {"magia"}, 10) == [], "item esperando: sem poção de mana")
check(CU.escolher(cfg, 90, todos, None) == [], "sem leitura de mana: nada")
cfg.definir("cura_mana_tecla", "-")
check(CU.escolher(cfg, 90, todos, 5) == [], "poção de mana desligada (-)")
cfg.definir("cura_mana_tecla", "f3")

# 3) Cura com jogo falso
from app.funcoes.base import Contexto, Parada
class H:
    def entre(self, a, b): return a
    def chance(self, p): return False
    def inteiro(self, a, b): return a
    def reacao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []; self.mouse = False
    def tecla(self, jogo, t): self.feito.append(("tecla", t)); return True
    def clique(self, jogo, x, y, r=None): self.feito.append(("clique", x, y)); return True
    def clique_direito(self, jogo, x, y, r=None): self.feito.append(("direito", round(x), round(y))); return True
    def mouse_ocupado(self): return self.mouse
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
CU.tela.bip = lambda: None
cu = CU.Cura(ctx); cu.jogo = object(); cu.preparar()
cu.thread = types.SimpleNamespace(is_alive=lambda: True); cu.parar.clear()
cu.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
vidas, manas = [], []
CU.vida = lambda leitor, img: vidas.pop(0)
cu.health = types.SimpleNamespace(fracao=lambda img: manas.pop(0))
ml = types.SimpleNamespace(ligada=False)
ctx.funcoes = {"cura": cu, "magia": ml}
def zerar(): cu.t = {"magia": 0.0, "item": 0.0}; cu.espera = {"magia": 0.0, "item": 0.0}; ent.feito.clear()
zerar(); vidas += [0.3]; manas += [0.9]; cu.passo()
check(cu.emergencia() and sorted(ent.feito) == [("tecla", "f1"), ("tecla", "f2")], f"vida 30%: emergência + magia e poção ({ent.feito})")
cfg.definir("cura_mana_ligada", True); cfg.definir("cura_magia_mana", 50); cfg.definir("mana_total", 500)
cu.magia_conferir = None  # a magia de cima já foi conferida
zerar(); vidas += [0.95]; manas += [0.2]; cu.passo()
check(ent.feito == [], f"vida 95%, mana 20% (dá p/ magia): poção de mana só em último caso ({ent.feito})")
zerar(); vidas += [0.95]; manas += [0.05]; cu.passo()
check(ent.feito == [("tecla", "f3")], f"vida 95%, mana 5% (não dá p/ magia de 10%): poção de mana ({ent.feito})")
zerar(); ml.ligada = True; vidas += [0.95]; manas += [0.2]; cu.passo()
check(ent.feito == [] and not manas, "Magic Level ligado: não usa poção de mana (a mana é lida só para a magia de cura)")
ml.ligada = False
zerar(); vidas += [0.0]; cu.passo()
check(ent.feito == [] and not cu.emergencia(), "vida lida 0%: não aperta nada")
zerar(); cu.emergencia_ate = 0; vidas += [0.8]; manas += [0.9]; cu.passo()
check(not cu.emergencia(), "vida 80%: sem emergência")
ctx.pausado.set(); cu.emergencia_ate = time.monotonic() + 5
check(not cu.emergencia(), "pausado: emergência não segura ninguém"); ctx.pausado.clear()

# 4) Auto-ataque: conta só o alvo; loot respeita a Cura e o seu mouse
class Mapa:
    tw = th = 75; x0 = y0 = 0
    def tile(self, dx, dy): return (100 + dx * 75, 100 + dy * 75, 175 + dx * 75, 175 + dy * 75)
cfg.definir("ataque_meta", 0); cfg.definir("ataque_mortos", 10)
cfg.definir("ataque_lootear", 1); cfg.definir("ataque_task", "-")  # loot ligado no teste; não ler o painel Tasks do jogo aberto (a task tem teste próprio)
at = A.AutoAtaque(ctx); ctx.funcoes["ataque"] = at
at.jogo = object(); at.preparar(); at.mapa = Mapa(); at.t_mapa = time.monotonic()
at.thread = types.SimpleNamespace(is_alive=lambda: True); at.parar.clear()
at.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
seq = []; at.bl = types.SimpleNamespace(bichos=lambda img: seq.pop(0), com_skull=lambda img, b: set())
alvo = [(1, 0)]; A.tile_do_alvo = lambda img, mapa: alvo[0]
cu.emergencia_ate = 0
seq += [[(1, 1, True), (1, 26, False)]]; at.passo()
seq += [[(1, 1, True)]]; at.passo()
check(cfg["ataque_mortos"] == 10, "bicho que não era o alvo saiu da Battlelist: não conta")
ent.feito.clear(); seq += [[]]; at.passo()
check(cfg["ataque_mortos"] == 11 and ("direito", 212, 138) in ent.feito, f"alvo sumiu: conta 1 e looteia ({ent.feito})")
seq += [[(1, 1, True), (1, 26, False), (1, 51, False)]]; at.passo()
ent.feito.clear(); seq += [[(1, 1, False)]]; at.passo()
check(cfg["ataque_mortos"] == 12, "alvo morreu e outro saiu junto: conta 1 só")
cu.emergencia_ate = time.monotonic() + 5
seq += [[(1, 1, True)]]; at.passo(); ent.feito.clear(); seq += [[]]; at.passo()
check(cfg["ataque_mortos"] == 13 and not any(f[0] == "direito" for f in ent.feito), "Cura em emergência: conta mas não looteia")
cu.emergencia_ate = 0; ent.mouse = True
seq += [[(1, 1, True)]]; at.passo(); ent.feito.clear(); seq += [[]]; at.passo()
check(not any(f[0] == "direito" for f in ent.feito), "você segurando o mouse: não looteia")
ent.mouse = False

# 5) Cavebot: zoom (com a rota de verdade, se existir) e rota perdida
rota = RAIZ / "recursos" / "rota"
atuais = [cv2.imread(str(p)) for p in sorted(rota.glob("ponto_*.png"))]
antigos = [cv2.imread(str(p)) for p in sorted((rota / "anterior").glob("ponto_*.png"))]
if atuais:
    P = atuais[len(atuais) // 2]
    check(CB.zoom_mudou(P, atuais) is None, "mesmo zoom: não acusa zoom")
    H_, W_ = P.shape[:2]
    perto = cv2.resize(P[H_ // 4:H_ // 4 + H_ // 2, W_ // 4:W_ // 4 + W_ // 2], (W_, H_), interpolation=cv2.INTER_NEAREST)
    check(CB.zoom_mudou(perto, atuais) == 2, "minimapa 2x mais perto: acusa fator 2")
    longe = np.zeros_like(P); s = cv2.resize(P, (W_ // 2, H_ // 2), interpolation=cv2.INTER_AREA)
    longe[H_ // 4:H_ // 4 + s.shape[0], W_ // 4:W_ // 4 + s.shape[1]] = s
    check(CB.zoom_mudou(longe, atuais) == 0.5, "minimapa 2x mais longe: acusa fator 0.5")
    if antigos:
        fs = [CB.zoom_mudou(a, atuais) for a in antigos[:6]]
        check(sum(f == 0.25 for f in fs) >= 4 and all(f in (None, 0.25) for f in fs),
              f"rota antiga (gravada em outro zoom) vs atual: fator 0.25 ({fs})")
    check("MAIS LONGE" in CB.texto_zoom(0.25) and "MAIS PERTO" in CB.texto_zoom(2), "mensagem do zoom diz o que fazer")
else:
    print("(sem rota gravada: pulei o teste de zoom)")

cb = CB.Cavebot(ctx); ctx.funcoes["cavebot"] = cb
cb.jogo = object(); cb.pontos = [np.zeros((4, 4, 3), np.uint8)] * 5; cb.i = 2
cb.mini = types.SimpleNamespace(recorte=lambda img: (np.zeros((4, 4, 3), np.uint8), (0, 0, 4, 4)))
cb.falhas_passo = cb.perdido = cb.pulados = cb.desvios = 0
cb.perdido_desde = None; cb.px_tile = None; cb.amostras_tile = []; cb.voltas = 0
CB.tela.bip = lambda: None
CB.zoom_mudou = lambda mm, pontos: None
notas = {}
CB.onde_esta = lambda mm, p: notas.get(id(p), ((0, 0), 0.0))
cb.pontos = [np.zeros((4, 4, 3), np.uint8) + i for i in range(5)]
cfg.definir("cavebot_perdido_seg", 2.0)
img = np.zeros((4, 4, 3), np.uint8)
for _ in range(3): cb.andar(img)
check(cb.perdido_desde is not None, "nenhum ponto: começa a procurar (não desliga na hora)")
cb.perdido_desde -= 1.0
try:
    cb.andar(img); check(True, "1 s perdido: ainda procurando")
except Parada:
    check(False, "1 s perdido: ainda procurando")
cb.perdido_desde -= 5.0
try:
    cb.andar(img); check(False, "passou do tempo: deveria desligar")
except Parada as p:
    check("perdi a rota" in str(p), f"passou de cavebot_perdido_seg: desliga ({p})")
CB.zoom_mudou = lambda mm, pontos: 0.25
cb.perdido = 0; cb.perdido_desde = None
try:
    for _ in range(3): cb.andar(img)
    check(False, "zoom mudou: deveria desligar avisando")
except Parada as p:
    check("MAIS LONGE" in str(p), f"zoom mudou: desliga e diz o que fazer ({p})")
# volta pelo ponto mais perto (não só os da frente)
cb.perdido = 0; cb.perdido_desde = None; cb.i = 2
notas = {id(cb.pontos[0]): ((40, 0), 0.9), id(cb.pontos[4]): ((90, 0), 0.9)}
cb.andar(img)
check(cb.i == 0, f"rota sumiu: segue do ponto mais perto (ponto 1), não do primeiro da frente ({cb.i + 1})")
# luta zera o relógio de perdido
cb.perdido_desde = time.monotonic() - 99; cb.perdido = 5
cb.capturar = lambda: img; cb.cuidar_vida = lambda im: True
at.ocupado_ate = time.monotonic() + 5
cb.passo()
check(cb.perdido_desde is None and cb.perdido == 0, "Auto-ataque lutando: não conta como perdido")

# 6) Entrada espera você soltar o mouse
from app import entrada as E
en = E.Entrada(cfg)
estados = [True, True, False]
E.Entrada.mouse_ocupado = staticmethod(lambda: estados.pop(0) if estados else False)
t0 = time.monotonic(); r = en._esperar_mouse(2.0)
check(r and not estados, "clique espera você soltar o botão do mouse")
E.Entrada.mouse_ocupado = staticmethod(lambda: True)
check(en._esperar_mouse(0.2) is False, "botão preso: desiste do clique (não rouba o mouse)")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
