r"""Testes offline da Magia de área (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_area.py
"""
import json, queue, sys, tempfile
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
from app.funcoes import area as A, FUNCOES
from app.funcoes.base import Contexto, PRIORIDADE_MAGIA

tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({}), encoding="utf-8")
cfg = C.Config(tmp)

# 1) estrutura e config
check(A.AreaMagia in FUNCOES and A.AreaMagia.aba == "ataque", "na lista de funções, aba Ataque")
check(cfg["area_nome"] == "minotaur guard" and cfg["area_qtd"] == 3, "padrão: 3 minotaur guard")
check(cfg["area_tecla"] == "-", "hotkey padrão desligada (só mostra)")
check(PRIORIDADE_MAGIA["paralisia"] < PRIORIDADE_MAGIA["area"] < PRIORIDADE_MAGIA["spear"], "exhaust: depois da Cura/anti-paralyze")

# 2) quais nomes contam
guard = "minotaur guard"
check(A.bate(["minotaur guard", "minotaur guard", "minotaur guar"], guard), "nome certo")
check(A.bate(["minotaur gaurd", "minotaur guard", "mlnotaur guard"], guard), "OCR errando letra: conta")
check(not A.bate(["minotaur mage", "minotaur mage", "minotaur mag"], guard), "minotaur mage não conta")
check(not A.bate(["minotaur archer", "minotaur archer"], guard), "minotaur archer não conta")
check(not A.bate(["minotaur", "minotaur"], guard), "minotaur simples não conta")
check(not A.bate(["dwarf guard", "dwarf guard"], guard), "dwarf guard não conta")
check(not A.bate([], guard) and not A.bate(None, guard), "sem leitura: não conta")
check(not A.bate(["minotaur mage", "minotaur mage", "minotaur guard"], guard), "uma leitura solta não decide")

# 3) contagem
g, m = ["minotaur guard"] * 3, ["minotaur mage"] * 3
check(A.contar([(g, False), (g, False), (g, False), (m, False)], guard) == (3, 0), "3 guards + 1 mage = 3")
check(A.contar([(g, False), (None, False), (g, False)], guard) == (2, 1), "nome ainda no OCR: pendente, não conta")
check(A.contar([(g, False), (g, True), (g, False)], guard) == (2, 0), "player com skull não conta")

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
cfg.definir("area_tecla", "F7"); cfg.definir("area_intervalo_min", 1.0); cfg.definir("area_intervalo_max", 1.0)
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
f = A.AreaMagia(ctx); f.jogo = object(); f.preparar()
estado = {"linhas": [(g, False)] * 3, "alvo": True}
f.capturar = lambda: object()
f.bl = mock.MagicMock()
f.bl.bichos.side_effect = lambda img: [(10, 10 + 20 * i, estado["alvo"] and i == 0) for i in range(len(estado["linhas"]))]
f.bl.com_skull.side_effect = lambda img, b: {i for i, (_, p) in enumerate(estado["linhas"]) if p}
f.nomes = mock.MagicMock()
f.nomes.leituras.side_effect = lambda img, x, y: (None, estado["linhas"][(y - 10) // 20][0])
f.mana = mock.MagicMock()

f.passo(); check(ent.feito == [], "1ª olhada batendo: ainda confirma (não solta)")
f.passo(); check(ent.feito == ["F7"], f"2ª olhada seguida: solta ({ent.feito})")
f.passo(); f.passo(); check(ent.feito == ["F7"], "logo depois: espera o intervalo")
f.proxima = 0.0; f.passo(); f.passo(); check(ent.feito == ["F7", "F7"], "passou o intervalo: solta de novo")
ent.feito.clear(); f.proxima = 0.0
estado["linhas"] = [(g, False)] * 2
f.passo(); f.passo(); f.passo(); check(ent.feito == [], "só 2 de 3: não solta")
estado["linhas"] = [(g, False)] * 2 + [(m, False)] * 3
f.passo(); f.passo(); check(ent.feito == [], "2 guards + 3 mages: não solta")
estado["linhas"] = [(g, False)] * 3; f.passo()
estado["linhas"] = [(g, False)] * 2; f.passo()   # caiu para 2: zera a confirmação
estado["linhas"] = [(g, False)] * 3; f.passo(); check(ent.feito == [], "quantidade piscou: recomeça a confirmar")
f.passo(); check(ent.feito == ["F7"], "e solta quando firma")
ent.feito.clear(); f.proxima = 0.0; f.seguidas = 5
estado["alvo"] = False; f.passo(); check(ent.feito == [], "sem alvo marcado: não solta (area_exigir_alvo=1)")
cfg.definir("area_exigir_alvo", 0); f.passo(); check(ent.feito == ["F7"], "area_exigir_alvo=0: solta sem alvo")
ent.feito.clear(); f.proxima = 0.0; f.seguidas = 5
cura = mock.MagicMock(); cura.ligada = True; cura.emergencia.return_value = True; ctx.funcoes["cura"] = cura
f.passo(); check(ent.feito == [], "Cura em emergência: não solta")
cura.emergencia.return_value = False
cfg.definir("area_mana", 500); f.mana.ler_texto.return_value = (300, 1000)
f.passo(); check(ent.feito == [], "mana 300 < 500: não solta")
f.mana.ler_texto.return_value = (600, 1000); f.passo(); check(ent.feito == ["F7"], "mana 600 >= 500: solta")
ent.feito.clear(); f.proxima = 0.0; f.seguidas = 5
ctx.pausado.set(); f.passo()
ctx.pausado.clear()
cfg.definir("area_tecla", "-"); f.passo(); check(ent.feito == [], "hotkey -: só mostra")
cfg.definir("area_tecla", "F7"); cfg.definir("area_nome", "-"); f.passo(); check(ent.feito == [], "nome -: desligado")

# 5) lista de magias em ordem (23/12)
check(A.normalizar_lista("lixo") == [] and A.normalizar_lista([1, None]) == [], "lista com lixo: vazia")
n = A.normalizar_lista([{"qtd": "99", "dist": -3, "vida": "x", "mana": 10}])[0]
check(n["qtd"] == 20 and n["dist"] == 0 and n["vida"] == 0 and n["mana"] == 10 and n["tecla"] == "-", "fora da faixa: ajustado")
check(A.texto_linha({"nome": "exori gran", "qtd": 3, "mana": 300, "vida": 50}) ==
      "exori gran · 3+ bichos · mana 300 · vida > 50%", "texto da linha")
cfg.definir("area_nome", "minotaur guard"); cfg.definir("area_tecla", "F7")
v = A.linhas_valendo(cfg)
check(len(v) == 1 and v[0]["tecla"] == "F7" and v[0]["bichos"] == "minotaur guard", "lista vazia: campos antigos")
check(A.contar([(g, False), (m, False), (None, False), (g, True)], "todos") == (3, 0), "todos: sem OCR, sem skull")
check(A.contar([(g, False), (m, False)], ["minotaur guard", "minotaur mage"]) == (2, 0), "vários nomes")
cfg.definir("area_lista", [
    {"nome": "forte", "tecla": "F1", "qtd": 4, "bichos": "todos", "mana": 300, "vida": 50},
    {"nome": "fraca", "tecla": "F2", "qtd": 2, "bichos": "todos"}])
cfg.definir("area_exigir_alvo", 0); cura.ligada = False
falsos = f.bl, f.nomes; f.preparar(); f.bl, f.nomes = falsos; f.capturar = lambda: object()
atual = {"vida": 90, "mana": 600}
f.ler_vida = lambda img: atual["vida"]
f.ler_mana = lambda img: atual["mana"]
def duas(qtd):
    estado["linhas"] = [(g, False)] * qtd; ent.feito.clear(); f.proxima = 0.0; f.seguidas = 0
    f.passo(); f.passo(); return list(ent.feito)
check(duas(4) == ["F1"] and f.linha_atual == 0, "4 bichos: a 1ª linha")
check(duas(3) == ["F2"] and f.linha_atual == 1, "3 bichos: a 2ª")
check(duas(1) == [], "1 bicho: nenhuma")
atual["mana"] = 200; check(duas(4) == ["F2"], "sem mana para a 1ª: a 2ª")
atual["mana"] = None; check(duas(4) == ["F2"], "mana sem leitura: não solta a linha que exige")
atual["mana"] = 600; atual["vida"] = 50; check(duas(4) == ["F2"], "vida não passa de 50%: pula a 1ª")
atual["vida"] = None; check(duas(4) == ["F2"], "vida sem leitura: pula a 1ª")
cfg.definir("area_lista", [{"nome": "sem tecla", "tecla": "-", "qtd": 2, "bichos": "todos"},
                           {"nome": "com tecla", "tecla": "F2", "qtd": 2, "bichos": "todos"}])
check(duas(3) == ["F2"] and f.linha_atual == 1, "linha sem hotkey não segura a de baixo")
cfg.definir("area_lista", [{"nome": "sem tecla", "tecla": "-", "qtd": 2, "bichos": "todos"}])
check(duas(3) == [] and f.linha_atual == 0, "só a linha sem hotkey: mostra e não solta")
cfg.definir("area_lista", [{"nome": "perto", "tecla": "F3", "qtd": 2, "dist": 2, "bichos": "todos"}])
f.achar_mapa = lambda img: None
check(duas(4) == [], "dist > 0 sem game window: não solta")
f.achar_mapa = lambda img: object()
quantos = {(1, 0)}
A.tem_criatura = lambda img, mapa, dx, dy: (dx, dy) in quantos or (dx, dy) == (0, 0) or (dx, dy) == (5, 0)
check(duas(4) == [], "só 1 perto (o do personagem e o longe não contam)")
quantos.add((-2, 2)); check(duas(4) == ["F3"], "2 perto e 4 na Battlelist: solta")
check(duas(1) == [], "2 perto mas 1 na Battlelist: não solta")

check(tmp.exists(), "config de teste intacto")
# "todos" não conta player (com o bestiário) nem nome ainda não lido
import app.leitor_avisos as LA
cr = {"minotaur guard", "minotaur mage"}
check(LA.linha_e_player(["fulano teste"], False, cr, []) is True, "nome fora do bestiário = player")
check(A.contar([(["minotaur guard"], False), (["fulano teste"], True), (None, False)], "todos", True) == (1, 1),
      "todos: player e nome sem ler ficam de fora")

print("tudo OK" if ok else "HOUVE FALHA")
sys.exit(0 if ok else 1)
