r"""Testes offline dos Alarmes (app/funcoes/avisos.py e app/leitor_avisos.py). Não aperta nada, não
toca som e não usa o OCR. Telas e nomes são inventados.

Uso (de dentro de auxiliador\):  python ferramentas\teste_avisos.py
"""
import queue
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import cv2
import numpy as np

from app import config as C
from app import leitor_avisos as L
from app.funcoes import avisos as A
from app.funcoes.base import Contexto

ok = True


def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt)
    ok = ok and bool(cond)


# ----- textos -----
CRIATURAS = {"dwarf guard", "dwarf soldier", "orc", "rat", "dummy target", "reinforced dummy target"}
check(not L.eh_criatura(["fulano teste"], CRIATURAS), "nome de fora do bestiário não é criatura")
for lida in ("dwarf guard", "duvarf guard", "reinforced dummy t", "reinforced dummy t...", "elite dwarf soldier"):
    check(L.eh_criatura([lida], CRIATURAS), f"criatura: '{lida}'")
check(L.linha_e_player(["fulano teste"], False, CRIATURAS, []) is True, "nome desconhecido = player")
check(L.linha_e_player(["dwarf guard"], False, CRIATURAS, []) is False, "bicho não é player")
check(L.linha_e_player(["dwarf guard"], True, CRIATURAS, []) is True, "com skull = player")
check(L.linha_e_player(["fulano teste"], True, CRIATURAS, ["fulano teste"]) is False, "amigo não toca")
check(L.linha_e_player(None, False, CRIATURAS, []) is None, "nome ainda não lido = não sei")
check(L.linha_e_player([], False, CRIATURAS, []) is False, "leitura vazia nunca vira alarme")
check(L.linha_e_player(["fulano teste"], False, set(), []) is False, "sem bestiário: só skull")
check(L.carregar_criaturas(Path("nao_existe.json")) == set(), "sem arquivo do bestiário: vazio")
guardado, contas, original = L.Criaturas(CRIATURAS), [], L._parece_criatura
L._parece_criatura = lambda *a: contas.append(1) or original(*a)
res = [L.eh_criatura([n], guardado) for n in ("fulano teste", "fulano teste", "dwarf guard", "dwarf guard")]
check(res == [False, False, True, True] and len(contas) == 2, f"nome repetido: não compara de novo ({len(contas)} contas)")
L._parece_criatura = original

for nome in ("Default", "Server Log", "Damage Log", "Portuguese-Chat", "Game-Chat", "Trade", "NPC", "Help", "Loot"):
    check(not L.aba_privada(nome), f"aba do jogo: {nome}")
check(L.aba_privada("Fulano Teste"), "aba com outro nome = conversa privada")

texto = ("14:10 You lose 25 hitpoints due to an attack by a dwarf guard.\n"
         "14:11 You lose 132 hitpoints due to an attack by Fulano Teste.\n"
         "14:12 You lose 1 hitpoint due to an attack by an orc.\n"
         "14:12 You deal 40 damage to a dwarf guard.\n"
         "14:13 Beltrano [10]: you lose")
check(L.ataques_no_texto(texto, CRIATURAS) == [("1411", "fulano teste")], "só o ataque de player")

# ----- barra de abas sintética -----
tela_f = np.full((1009, 1920, 3), 38, np.uint8)
cv2.rectangle(tela_f, (404, 888), (411, 894), (40, 200, 140), -1)
cv2.putText(tela_f, "Default   Server Log", (460, 896), 0, 0.45, (175, 175, 165), 1)
cv2.putText(tela_f, "Fulano Teste", (900, 896), 0, 0.45, (63, 129, 175), 1)
barra = L.barra_abas(tela_f)
check(barra is not None and abs(barra[0] - 408) <= 2 and abs(barra[1] - 891) <= 2, f"achei a barra de abas {barra}")
check(barra is not None and len(L.grupos(L.mascara_abas(tela_f, barra))) == 1, "uma aba laranja (as cinzas não)")
check(L.barra_abas(np.full((1009, 1920, 3), 38, np.uint8)) is None, "sem console: None")


# ----- função -----
class Humano:
    def entre(self, a, b):
        return a


class Entrada:
    h = Humano()


class Falsa:
    def __init__(self, nome):
        self.nome, self.ligada, self.parou_por, self.ultimo_motivo = nome, False, None, ""
        self.ultimo_passo, self.i, self.voltas, self.lutando = 0.0, 0, 0, False

    def ataque_ocupado(self):
        return self.lutando

    def desligar(self):
        self.ligada, self.parou_por = False, "usuario"


def eventos(fila):
    saida = []
    while not fila.empty():
        saida.append(fila.get())
    return saida


def alarmes(fila):
    return [e[2].split("ALARME: ")[1] for e in eventos(fila) if e[0] == "log" and "ALARME: " in e[2]]


tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)
cfg.definir("alarme_volume", 0)
for chave in ("player", "msg", "atacou", "item"):
    cfg.definir(f"aviso_{chave}_ligado", True)
chaves = {c for linha in A.Avisos.ajustes for c in linha if c in C.ESQUEMA}
check({k for k in C.ESQUEMA if k.startswith("aviso_")} <= chaves, "cartão tem todas as chaves aviso_*")

fila = queue.Queue()
ctx = Contexto(cfg, fila, Entrada())
for n in ("cavebot", "kite", "offline", "flecha", "spear", "comida"):
    ctx.funcoes[n] = Falsa(n)
f = A.Avisos(ctx)
f.preparar()
f.criaturas = CRIATURAS
eventos(fila)

# estado contínuo
e = A.Estado()
seq = [e.ver(c, t, 15) for c, t in ((True, 0), (True, 1), (True, 5), (None, 6), (True, 16.5),
                                      (False, 17), (False, 18), (False, 19))]
check(seq == [None, "comecou", None, None, "repete", None, None, "acabou"],
      "começa na 2ª olhada, repete no tempo, acaba na 3ª sem o problema")

# queda
cheia = np.zeros((10, 10, 3), np.uint8)
dentro = [True]
f.inventory = type("I", (), {"buscar": lambda s, i: ((1, 1) if dentro[0] else None, 1.0)})()
check(f.ver_queda("ok", None, 0) is False and f.ver_queda("fechado", None, 100) is False,
      "queda: sem ter visto dentro, não toca")
f.ver_queda("ok", cheia, 0)
dentro[0] = False
check(f.ver_queda("ok", cheia, 1) is None and f.ver_queda("ok", cheia, 7) is True, "sumiu o Inventory por 5 s")
check(f.ver_queda("minimizado", None, 20) is None, "minimizado = não sei")
f.ver_queda("fechado", None, 30)
check(f.ver_queda("fechado", None, 36) is True, "client fechado = queda")
ctx.funcoes["offline"].ligada = True
check(f.ver_queda("fechado", None, 50) is False, "Ciclo offline ligado: não é queda")
ctx.funcoes["offline"].ligada = False

# cavebot
cb = ctx.funcoes["cavebot"]
cb.ligada, cb.ultimo_passo = True, 1000.0
check(f.ver_cavebot(1000) is False and f.ver_cavebot(1029) is False, "cavebot andando: nada")
cb.ultimo_passo = 1089.0
check(f.ver_cavebot(1091) is True, "90 s no mesmo ponto sem luta = travado")
cb.lutando = True
check(f.ver_cavebot(1092) is False, "lutando não é travado")
cb.lutando = False
check(f.ver_cavebot(1130) is True, "thread parada há mais de 30 s")
cb.ultimo_passo = 1250.0
cb.fazendo = {"acao": {"tipo": "esperar"}}
check(f.ver_cavebot(1251) is False, "parado num ponto \"esperar\" não é travado")
cb.fazendo = None
cb.ligada, cb.parou_por = False, "erro"
check(f.ver_cavebot(1200) is True, "parou por erro")
cb.parou_por = "usuario"
check(f.ver_cavebot(1201) is False, "desligado na mão: nada")
toques, sirene = [], f.sirene
f.sirene = lambda: toques.append(1)
cb.parou_por = "erro"
for s in range(1300, 1300 + 3600):
    f.continuo("cavebot", f.ver_cavebot(s), s)
check(len(toques) == 1 + A.REPETIR_PARADO and f.estados["cavebot"].ativo,
      f"parou por erro: a sirene repete pouco e o aviso fica no cartão ({len(toques)} em 1 h)")
cb.ligada, cb.parou_por, cb.ultimo_passo = True, None, 5000.0
f.continuo("cavebot", f.ver_cavebot(5000), 5000)
cb.ligada, cb.parou_por = False, "erro"
f.continuo("cavebot", f.ver_cavebot(5001), 5001)
check(len(toques) == 2 + A.REPETIR_PARADO, "religou e parou de novo: toca outra vez")
f.sirene = sirene
cb.parou_por = "usuario"
f.continuo("cavebot", f.ver_cavebot(5002), 5002)
eventos(fila)

# vida
v = [None]
original, A.vida = A.vida, lambda leitor, img: v[0]
res = []
for x in (None, 0.0, 0.2, 0.8):
    v[0] = x
    res.append(f.ver_vida(cheia))
check(res == [None, None, True, False], "vida: sem leitura e 0% não tocam; 20% toca; 80% não")
f.fora_desde, v[0] = 1.0, 0.2          # Inventory coberto, mas a barra de vida aparece
cfg.definir("aviso_queda_ligado", False)
eventos(fila)
f.olhar("ok", cheia, 2.0)
f.olhar("ok", cheia, 3.0)
check(any("vida" in t for t in alarmes(fila)), "Inventory coberto não cega o alarme de vida")
cfg.definir("aviso_queda_ligado", True)
A.vida = original

# ações
def ligar_andar():
    for n in ("cavebot", "kite"):
        ctx.funcoes[n].ligada = True


ligar_andar()
f.disparar("atacou")   # padrão: pausar_cavebot
check(not ctx.funcoes["cavebot"].ligada and not ctx.funcoes["kite"].ligada, "pausar_cavebot desliga Cavebot e Kite")
eventos(fila)
cfg.definir("aviso_item_acao", "pausar_tudo")
f.disparar("item")
check(any(x[0] == "pausar" for x in eventos(fila)), "pausar_tudo manda o evento de pausa")
ligar_andar()
cfg.definir("aviso_msg_acao", "qualquer coisa")
f.disparar("msg")
check(ctx.funcoes["cavebot"].ligada and not any(x[0] == "pausar" for x in eventos(fila)),
      "ação desconhecida = só tocar")

# item: uma vez por evento
fl = ctx.funcoes["flecha"]
fl.parou_por, fl.ultimo_motivo = "erro", "sem o slot de munição encher"
f.ver_item()
f.ver_item()
check(alarmes(fila) == ["acabou item"], "item toca uma vez só")
fl.parou_por = None
f.ver_item()
fl.parou_por, fl.ultimo_motivo = "erro", "ERRO repetido: x"
f.ver_item()
check(alarmes(fila) == [], "erro de programa não é falta de item")

# mensagem privada
f.chegaram_abas(["Server Log", "Trade"])
check(alarmes(fila) == [], "abas do jogo laranja: nada")
f.chegaram_abas(["Trade", "Fulano Teste"])
f.chegaram_abas(["Fulano Teste"])
ev = eventos(fila)
check(sum("ALARME: mensagem privada" in str(x) for x in ev) == 1, "aba privada nova toca uma vez")
check(not any("fulano" in str(x).lower() for x in ev), "o nome não vai para o registro")

# atacou
velha = "14:11 You lose 9 hitpoints due to an attack by Fulano Teste."
f.chegou_texto([velha], 0)
check(alarmes(fila) == [], "o que já estava na tela ao ligar não toca")
f.chegou_texto([velha + "\n14:12 You lose 9 hitpoints due to an attack by Fulano Teste."], 1)
ev = eventos(fila)
check(sum("ALARME: um player te atacou" in str(x) for x in ev) == 1, "linha nova toca")
check(not any("fulano" in str(x).lower() for x in ev), "o nome do atacante não vai para o registro")
f.chegou_texto([velha], 2)
check(alarmes(fila) == [], "a mesma linha não toca de novo")

# player: 2 olhadas
linhas = [(100, 100, False)]
f.bl = type("B", (), {"bichos": lambda s, i: linhas, "com_skull": lambda s, i, b: set()})()
lidas = [["fulano teste"]]
f.nomes = type("N", (), {"leituras": lambda s, i, x, y: (None, lidas[0])})()
f.continuo("player", f.ver_player(cheia), 0)
check(alarmes(fila) == [], "player: 1 olhada não basta")
f.continuo("player", f.ver_player(cheia), 1)
check(alarmes(fila) == ["player na tela"], "player na 2ª olhada")
lidas[0] = ["dwarf guard"]
check(f.ver_player(cheia) is False, "só bicho na lista")

# pausado continua olhando
ctx.pausado.set()
vezes = []
f.passo = lambda: (vezes.append(1), f.parar.set())
f._laco()
check(vezes == [1], "pausado, os alarmes continuam olhando")

print("tudo certo" if ok else "houve falhas")
sys.exit(0 if ok else 1)
