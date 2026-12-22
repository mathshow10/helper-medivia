r"""Lembrar o painel entre aberturas: quais funções religar (travas de andar sozinho e conflitos),
encaixe da posição salva nos monitores e o painel de verdade (sem mostrar a janela) gravando ao
fechar e religando ao abrir. Não liga nenhuma função de verdade e não mexe no config.json de verdade.

Uso (de dentro de auxiliador\):  python ferramentas\teste_sessao.py
"""
import json, sys, tempfile
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import sessao as S
from app.funcoes import FUNCOES


class Falsa:
    def __init__(self, classe, ligada=False):
        self.chave, self.nome, self.conflitos = classe.chave, classe.nome, classe.conflitos
        self.religar_ao_abrir = classe.religar_ao_abrir
        self.ligada = ligada


fns = [Falsa(c) for c in FUNCOES]
por = {f.chave: f for f in fns}

# ----- travas
na_mao_classes = {c.chave for c in FUNCOES if not c.religar_ao_abrir}
check(na_mao_classes == {"cavebot", "rota_gravar", "kite", "offline"},
      f"só Cavebot, Gravar rota, Kite e Ciclo offline não religam sozinhas ({sorted(na_mao_classes)})")

ligar, na_mao, pul = S.plano_religar(["ataque", "cura", "cavebot", "kite", "comida", "nao_existe"], fns)
check([f.chave for f in ligar] == [f.chave for f in fns if f.chave in ("ataque", "cura", "comida")],
      "religa as comuns, na ordem do painel")
check({f.chave for f in na_mao} == {"cavebot", "kite"} and not pul, "Cavebot e Kite ficam para ligar na mão")
frase = S.resumo(ligar, na_mao, pul)
check("religuei" in frase and "ligue na mão" in frase, f"frase do registro ({frase})")

ligar, _, pul = S.plano_religar(["spear", "magia", "conjurar"], fns)
check({f.chave for f in ligar} == {"spear", "magia"} and [(a.chave, b.chave) for a, b in pul] == [("conjurar", "magia")],
      "Magic Level e Conjurar salvas juntas: só a primeira do painel liga")

por["magia"].ligada = True  # ligou na mão antes do religar
ligar, _, pul = S.plano_religar(["magia", "conjurar", "comida"], fns)
check([f.chave for f in ligar] == ["comida"] and [(a.chave, b.chave) for a, b in pul] == [("conjurar", "magia")],
      "não religa a já ligada nem a que briga com uma ligada na mão")
por["magia"].ligada = False

check(S.plano_religar(None, fns) == ([], [], []) and S.plano_religar("ataque", fns) == ([], [], []),
      "lista estragada no config não religa nada")
check(S.resumo([], [], []) is None, "nada a religar = nada no registro")

# ----- encaixe na tela
um = [(0, 0, 1920, 1040)]
dois = [(0, 0, 1920, 1040), (1920, 0, 3840, 1040)]
check(S.encaixar(1500, 60, 380, 560, um) == (1500, 60, 380, 560), "posição que cabe fica igual")
check(S.encaixar(2400, 100, 380, 560, dois) == (2400, 100, 380, 560), "posição no 2º monitor vale")
x, y, w, h = S.encaixar(2400, 100, 380, 560, um)
check((x, y) == (1920 - 380, 100), f"2º monitor desligado: volta para dentro do 1º ({x}, {y})")
x, y, w, h = S.encaixar(-900, -300, 380, 560, um)
check((x, y) == (0, 0), f"fora pela esquerda/cima: canto do monitor ({x}, {y})")
x, y, w, h = S.encaixar(100, 900, 380, 560, um, h_min=260)
check(y + h <= 1040 and h >= 260, f"perto do fim da tela: sobe/corta e mantém a altura mínima ({y}, {h})")
x, y, w, h = S.encaixar(100, 700, 380, 560, um, h_min=260)
check((x, y, h) == (100, 700, 340), f"cabe a barra de cima: só corta a altura ({y}, {h})")
check(S.encaixar(5, 5, 10, 10, []) == (5, 5, 10, 10), "sem monitores conhecidos devolve igual")
mons = S.monitores()
check(isinstance(mons, list), f"lista os monitores do Windows ({mons})")

# ----- painel (sem mostrar a janela)
try:
    import tkinter as tk
    tk.Tk().destroy()
except Exception as e:
    print(f"OK    (sem tela para o tkinter: pulei a parte da janela — {e})")
    sys.exit(0 if ok else 1)

from app import config as C
from app.ui import janela as J
from app.ui import minimal as M

tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({"painel_ligadas": ["spear", "comida", "cavebot", "conjurar", "magia"]}), encoding="utf-8")
M.Config = lambda: C.Config(tmp)
J.keyboard.add_hotkey = lambda t, cbk: t
J.keyboard.remove_hotkey = lambda h: None
J.keyboard.unhook_all = lambda: None
M.PainelMinimalista._aparecer_na_barra = lambda self: None


class Viva:
    def is_alive(self): return True
    def join(self, timeout=None): pass


p = M.PainelMinimalista()
p.raiz.withdraw()
p.raiz.after_cancel = lambda *a: None
ligadas = []
def alternar_de_mentira(f, v):
    ligadas.append(f.chave)
    f.parar.clear()
    f.thread = Viva() if v else None
p.alternar = alternar_de_mentira

class Jogo:
    estado_ = "fechado"
    nome = p.cfg["janela"]
    def estado(self): return self.estado_
p.jogo = Jogo()
p.religar_salvas()
check(not ligadas and p.cfg["painel_ligadas"], "jogo fechado: espera, não liga nada ainda")
p.religar_salvas(J.Painel.RELIGAR_TENTATIVAS)
check(not ligadas and p.cfg["painel_ligadas"] == [] and "não abriu" in p.txt.get("1.0", "end"),
      "jogo não abriu a tempo: desiste e avisa")

p.cfg.definir("painel_ligadas", ["spear", "comida", "cavebot", "conjurar", "magia"])
p.jogo.estado_ = "ok"
p.religar_salvas()
check(sorted(ligadas) == ["comida", "magia", "spear"], f"jogo aberto: religa as que pode ({ligadas})")
log = p.txt.get("1.0", "end")
check("Cavebot" in log and "ligue na mão" in log and "briga com" in log, "registro conta o que ficou de fora")
check(p.cfg["painel_ligadas"] == [], "religa uma vez só (lista apagada)")

ligadas.clear()
p.cfg.definir("painel_religar", False)
p.cfg.definir("painel_ligadas", ["spear"])
p.religar_salvas()
check(not ligadas and p.cfg["painel_ligadas"] == [], "com a chave desligada não religa nada")

p.raiz.update_idletasks()
p.fechar()
salvo = json.loads(tmp.read_text(encoding="utf-8"))
check(sorted(salvo["painel_ligadas"]) == ["comida", "magia", "spear"], f"fechar grava as ligadas ({salvo['painel_ligadas']})")
check(salvo.get("painel_geometria", "") != "", f"fechar grava a posição ({salvo.get('painel_geometria')})")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
