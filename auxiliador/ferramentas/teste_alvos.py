r"""Testes da escolha de alvo do Auto-ataque: prioridade, lista de nunca atacar e segurar alvo.

Não aperta nada no jogo. Usa ferramentas\battle_nomes_exemplo.png (duas linhas da Battlelist com
"Dwarf Guard": a de cima marcada em vermelho, a de baixo cinza; x=42, y=15 e y=45).
Uso (de dentro de auxiliador\):  python ferramentas\teste_alvos.py
"""
import json, queue, sys, tempfile, time, types
from pathlib import Path
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
RAIZ = Path(ARGS[0]) if ARGS else Path(__file__).resolve().parent.parent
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

from app import tela
from app.funcoes import alvos as AL

# 1) listas e comparação de nomes
check(AL.lista_nomes(" Dwarf Guard, rat; cave rat ,, ") == ["dwarf guard", "rat", "cave rat"], "lista de nomes")
nomes = ["dwarf", "dwarf guard", "dwarf soldier", "rat"]
check(AL.qual_nome(["duarf guard", "dwaff guard", "duvarf guard"], nomes) == "dwarf guard", "leitura torta acha dwarf guard")
check(AL.qual_nome(["guard"], ["dwarf guard", "rat"]) is None, "leitura curta demais não decide")
check(AL.qual_nome(["dwarf soldier"], ["dwarf guard"]) is None, "bicho fora da lista não vira dwarf guard")
check(AL.qual_nome(["dwarf"], ["dwarf", "dwarf guard"]) == "dwarf", "dwarf x dwarf guard")
check(AL.lista_nomes("-") == [] and AL.qual_nome([], nomes) is None and AL.qual_nome(["rat"], []) is None, "sem leitura/sem lista: None")

# 2) recorte do nome na imagem de verdade
img = tela.carregar_imagem(RAIZ / "ferramentas" / "battle_nomes_exemplo.png")
g1, g2 = AL.nome_cinza(img, 42, 15), AL.nome_cinza(img, 42, 45)
check(g1 is not None and g2 is not None, "acha as letras nas duas linhas")
check(AL.mesmo_desenho(g1 > 127, g2 > 127), "nome vermelho (alvo) e cinza têm o mesmo desenho")
outro = np.roll(g1 > 127, 6, axis=1)
check(not AL.mesmo_desenho(g1 > 127, outro), "desenho deslocado = outro nome")
check(AL.nome_cinza(np.full((60, 200, 3), 26, np.uint8), 42, 15) is None, "linha vazia: sem nome")
if sys.platform == "win32" and "--sem-ocr" not in sys.argv:
    t = time.monotonic()
    lei = AL.ocr_nome(g1)
    check(AL.qual_nome(lei, nomes) == "dwarf guard", f"OCR do Windows lê dwarf guard ({lei}, {time.monotonic() - t:.1f} s)")

# 3) NomesBattle: 1ª vez pede OCR, depois vem do guardado
chamadas = []
nb = AL.NomesBattle(ocr=lambda g: chamadas.append(1) or ["dwarf guard"])
m, lei = nb.leituras(img, 42, 15)
check(m is not None and lei is None, "nome novo: fica pendente")
nb.leituras(img, 42, 45)  # mesmo desenho: não pede de novo
for _ in range(50):
    if nb.leituras(img, 42, 15)[1] is not None:
        break
    time.sleep(0.02)
check(nb.leituras(img, 42, 45)[1] == ["dwarf guard"] and len(chamadas) == 1, f"OCR uma vez só ({len(chamadas)})")
check(nb.leituras(img, 42, 15, ler=False)[1] is None, "ler=False não pede OCR")
nb.fechar()
check(AL.quase(["rot"], ["rat"]) == "rat" and AL.quase(["troll"], ["rat"]) is None, "quase: rot ~ rat, troll não")

# 3b) OCR que falha não fica guardado para sempre (tenta de novo)
tent = []
nb = AL.NomesBattle(ocr=lambda g: tent.append(1) or ([] if len(tent) < 2 else ["troll"]))
for _ in range(100):
    if nb.leituras(img, 42, 15)[1]:
        break
    time.sleep(0.02)
check(nb.leituras(img, 42, 15)[1] == ["troll"] and len(tent) == 2, f"OCR falhou 1x: leu de novo ({len(tent)})")
nb.fechar()
tent.clear()
nb = AL.NomesBattle(ocr=lambda g: tent.append(1) or [])
for _ in range(100):
    if nb.leituras(img, 42, 15)[1] is not None:
        break
    time.sleep(0.02)
check(nb.leituras(img, 42, 15)[1] == [] and len(tent) == AL.FALHAS_OCR, f"falhou {AL.FALHAS_OCR}x: para de tentar ({len(tent)})")
nb.fechar()

# 4) Auto-ataque escolhendo o alvo (jogo falso)
from app import config as C
from app.funcoes import ataque as A
from app.funcoes.base import Contexto
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)
check(cfg["ataque_prioridade"] == "-" and cfg["ataque_ignorar"] == "-" and cfg["ataque_segurar"] == 1, "padrões")
class H:
    def entre(self, a, b): return a
    def chance(self, p): return False
    def inteiro(self, a, b): return a
    def reacao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def tecla(self, jogo, t): self.feito.append(("tecla", t)); return True
    def clique(self, jogo, x, y, r=None): self.feito.append(("clique", y)); return True
    def clique_direito(self, jogo, x, y, r=None): self.feito.append(("direito",)); return True
    def mouse_ocupado(self): return False
ent = Ent()
ctx = Contexto(cfg, queue.Queue(), ent)
at = A.AutoAtaque(ctx)
ctx.funcoes = {"ataque": at}
cfg.definir("ataque_task", "-")
at.jogo = object(); at.preparar()
at.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
A.tile_do_alvo = lambda img, mapa: None
at.parar.clear()
at.thread = types.SimpleNamespace(is_alive=lambda: True)
at.esperar = lambda s: True
DES = {n: np.eye(8, dtype=bool)[i] for i, n in enumerate(["rat", "dwarf", "dwarf guard", "troll"])}
LEI = {"rat": ["rat"], "dwarf": ["dwarf"], "dwarf guard": ["duarf guard"], "troll": ["troll"]}
pendente = set()
# a Battlelist falsa: lista de (nome, marcado); y = 10, 30, 50...
bl = []
at.bl = types.SimpleNamespace(bichos=lambda img: [(1, 10 + 20 * i, alvo) for i, (_, alvo) in enumerate(bl)], com_skull=lambda img, b: set())
def leituras(img, x, y, ler=True):
    n = bl[(y - 10) // 20][0]
    return DES[n], (None if (n in pendente or not ler) else LEI[n])
FALSA = at.bl
def reiniciar():
    at.preparar(); at.bl = FALSA; at.nomes.leituras = leituras
reiniciar()
def olhar(linhas, vezes=1):
    bl[:] = linhas
    n = len(ent.feito)
    for _ in range(vezes):
        at.t_ataque = 0.0
        at.passo()
    return ent.feito[n:]

cfg.definir("ataque_prioridade", "dwarf guard, dwarf")
cfg.definir("ataque_ignorar", "rat")
cfg.definir("ataque_modo", "battle")
f = olhar([("rat", False), ("dwarf", False), ("dwarf guard", False)], 2)
check(f == [("clique", 50)], f"battle: clica no dwarf guard (prioridade 1) ({f})")
f = olhar([("rat", False)], 3)
check(f == [] and not at.ocupado(), f"só rat (nunca atacar): não ataca e libera o Cavebot ({f})")
f = olhar([("rat", True), ("troll", False)], 1)
check(f == [("clique", 30)], f"rat marcado (nunca atacar): troca para o troll ({f})")

# segurar alvo
reiniciar()
f = olhar([("dwarf", True)], 1)
at.escolhido = None
f = olhar([("dwarf", True), ("dwarf guard", False)], 3)
check(f == [], f"segurar=1: continua no dwarf mesmo com dwarf guard na lista ({f})")
cfg.definir("ataque_segurar", 0)
f = olhar([("dwarf", True), ("dwarf guard", False)], 1)
check(f == [("clique", 30)], f"segurar=0: troca na hora para o dwarf guard ({f})")
cfg.definir("ataque_segurar", 1)
# alvo some de marcado: volta no mesmo bicho (mesmo desenho), não no 1º da lista
cfg.definir("ataque_prioridade", "-"); cfg.definir("ataque_ignorar", "-")
reiniciar()
olhar([("troll", False), ("dwarf", True)], 1)
f = olhar([("troll", False), ("dwarf", False)], 2)
check(f == [("clique", 30)], f"segurar: volta no dwarf que estava atacando ({f})")

# modo space: aperta de novo até marcar o da prioridade; se não der, clica
cfg.definir("ataque_prioridade", "dwarf guard"); cfg.definir("ataque_modo", "space")
reiniciar()
f = olhar([("dwarf", False), ("dwarf guard", False)], 2)
check(f == [("tecla", "space")], f"space: aperta ({f})")
f = olhar([("dwarf", True), ("dwarf guard", False)], 1)
check(f == [("tecla", "space")], f"space marcou o dwarf: aperta de novo ({f})")
f = olhar([("dwarf", False), ("dwarf guard", True)], 2)
check(f == [], f"marcou o dwarf guard: para de apertar ({f})")
reiniciar()
f = olhar([("dwarf", False), ("dwarf guard", False)], 2)
f = olhar([("dwarf", True), ("dwarf guard", False)], 4)
check(f[:2] == [("tecla", "space")] * 2 and ("clique", 30) in f, f"space não acha: clica na Battlelist ({f})")

# nome novo no OCR: espera antes de atacar
reiniciar()
pendente.add("troll")
f = olhar([("troll", False)], 3)
check(f == [], f"nome ainda sendo lido: espera ({f})")
at.lendo_desde = time.monotonic() - 5
f = olhar([("troll", False)], 1)
check(f == [("tecla", "space")], f"OCR demorou >3 s: ataca mesmo assim ({f})")
cfg.definir("ataque_ignorar", "rat")
at.lendo_desde = time.monotonic() - 5
f = olhar([("troll", False)], 2)
check(f == [], f"com lista de nunca atacar: nome não lido não é atacado ({f})")
pendente.clear()
LEI["troll"] = []
f = olhar([("troll", False)], 2)
check(f == [], f"com lista de nunca atacar: OCR sem leitura não é atacado ({f})")
LEI["troll"] = ["troll"]; LEI["rat"] = ["rot"]
bl[:] = [("rat", False), ("troll", False)]
lin = at.ler_linhas(None, at.bl.bichos(None), AL.lista_nomes("dwarf guard, rat"))
_, ign_ = AL.escolher(lin, ["dwarf guard"], ["rat"])
check([ln["nome"] for ln in ign_] == ["rat"], f"'rot' (rat mal lido) conta como nunca atacar ({[ln['nome'] for ln in lin]})")
LEI["rat"] = ["rat"]
cfg.definir("ataque_ignorar", "-")

# alvo específico (ataque_alvos): só o dwarf guard, o resto da Battlelist fica de fora
cfg.definir("ataque_prioridade", "-"); cfg.definir("ataque_ignorar", "-"); cfg.definir("ataque_modo", "battle")
cfg.definir("ataque_alvos", "Dwarf Guard")
check(at.listas() == (["dwarf guard"], [], True), f"alvo específico vira a lista e liga 'só a lista' ({at.listas()})")
reiniciar()
f = olhar([("rat", False), ("troll", False), ("dwarf", False)], 3)
check(f == [] and not at.ocupado(), f"alvo específico: só outros tipos, não ataca e libera o Cavebot ({f})")
f = olhar([("rat", False), ("dwarf guard", False), ("troll", False)], 2)
check(f == [("clique", 30)], f"alvo específico: clica só no dwarf guard ({f})")
f = olhar([("rat", True), ("dwarf guard", False)], 1)
check(f == [("clique", 30)], f"alvo específico: rat marcado, troca para o dwarf guard ({f})")
reiniciar()
pendente.add("troll")
at.lendo_desde = time.monotonic() - 5
f = olhar([("troll", False)], 3)
check(f == [], f"alvo específico: nome ainda no OCR nunca é atacado ({f})")
pendente.clear()
# o helper marcou outro tipo e o dwarf guard sumiu: solta com Esc
cfg.definir("ataque_modo", "space")
reiniciar()
f = olhar([("rat", False), ("dwarf guard", False)], 2)
check(f == [("tecla", "space")], f"alvo específico (space): aperta ({f})")
f = olhar([("rat", True)], 2)
check(f == [("tecla", "esc")], f"space marcou o rat e o dwarf guard sumiu: Esc uma vez ({f})")
reiniciar()
f = olhar([("rat", True)], 3)
check(f == [], f"rat marcado por você (não pelo helper): não solta ({f})")
cfg.definir("ataque_alvos", "-")
check(at.listas()[2] is False, "alvo específico em '-': desligado")
cfg.definir("ataque_so_lista", 1); cfg.definir("ataque_prioridade", "troll")
check(at.listas() == (["troll"], [], True), "sem alvo específico, 'só atacar os de Atacar primeiro' continua valendo")
cfg.definir("ataque_so_lista", 0)

# sem listas: igual a antes (não pede OCR)
cfg.definir("ataque_prioridade", "-"); cfg.definir("ataque_ignorar", "-")
reiniciar()
pediu = []
at.nomes.leituras = lambda img, x, y, ler=True: pediu.append(ler) or (None, None)
f = olhar([("dwarf", False)], 2)
check(f == [("tecla", "space")] and not any(pediu), f"sem listas: space e sem OCR ({f})")
check(json.loads(tmp.read_text(encoding="utf-8")).get("ataque_segurar", 1) == 1, "config de teste intacto")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
