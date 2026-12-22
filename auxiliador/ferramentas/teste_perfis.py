r"""Perfis do painel (Treino, Hunt...): padrões, limpeza do que vem do config, plano de ligar/desligar
e a tela (barra de perfis e editor) montada sem mostrar a janela. Não liga nenhuma função de verdade
e não mexe no config.json de verdade.

Uso (de dentro de auxiliador\):  python ferramentas\teste_perfis.py
"""
import json, sys, tempfile
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import perfis as P
from app.funcoes import FUNCOES
from app.ui import janela as J


class Falsa:
    def __init__(self, classe, ligada=False):
        self.chave, self.nome = classe.chave, classe.nome
        self.conflitos, self.aba = classe.conflitos, getattr(classe, "aba", None)
        self.ligada = ligada


fns = [Falsa(c) for c in FUNCOES]
por = {f.chave: f for f in fns}
chaves = [f.chave for f in fns]

# ----- padrões
pad = P.normalizar(P.padroes(fns, J.aba_de), chaves)
nomes = [p["nome"] for p in pad]
check(nomes == ["Treino", "Hunt"], f"padrões: Treino e Hunt ({nomes})")
treino, hunt = (set(p["funcoes"]) for p in pad)
check({"spear", "magia", "comida"} <= treino and not treino & {"offline", "conjurar", "ataque"},
      f"Treino = aba Treino que combina + comida ({sorted(treino)})")
check({"ataque", "cura", "flecha", "comida"} <= hunt and not hunt & {"cavebot", "rota_gravar", "spear"},
      f"Hunt = Caçada/Ataque/Cura sem cavebot + comida ({sorted(hunt)})")
for p in pad:
    _, _, pul = P.plano(p, fns)
    check(not pul, f"padrão {p['nome']} não tem funções que brigam")

# ----- normalizar
lixo = [{"nome": "  Hunt  ", "funcoes": ["ataque", "nao_existe", "ataque"]}, {"nome": "hunt", "funcoes": []},
        "x", {"nome": "", "funcoes": ["cura"]}, {"nome": "Boss", "funcoes": "cura"}]
n = P.normalizar(lixo, chaves)
check(n == [{"nome": "Hunt", "funcoes": ["ataque"]}, {"nome": "Boss", "funcoes": []}],
      f"normalizar tira repetido/vazio/desconhecido ({n})")
check(P.normalizar([], chaves) is None and P.normalizar("x", chaves) is None, "lista vazia ou estragada = padrões")

# ----- plano
for f in fns:
    f.ligada = f.chave in ("spear", "comida", "alarme")
ligar, desligar, pul = P.plano({"nome": "Hunt", "funcoes": ["ataque", "cura", "comida"]}, fns)
check({f.chave for f in ligar} == {"ataque", "cura"}, "liga só as do perfil que estavam desligadas")
check({f.chave for f in desligar} == {"spear", "alarme"}, "desliga as que não são do perfil")
for f in fns:
    f.ligada = f.chave in ("ataque", "cura", "comida")
check(P.valendo([{"nome": "Hunt", "funcoes": ["ataque", "cura", "comida"]}],
                [f.chave for f in fns if f.ligada]) == "Hunt", "perfil valendo = exatamente as ligadas")
ligar, desligar, _ = P.plano({"nome": "Hunt", "funcoes": ["ataque", "cura", "comida"]}, fns)
check(not ligar and {f.chave for f in desligar} == {"ataque", "cura", "comida"},
      "escolher de novo o perfil valendo desliga as dele")
for f in fns:
    f.ligada = False
ligar, _, pul = P.plano({"nome": "X", "funcoes": ["magia", "conjurar", "spear", "offline"]}, fns)
check([f.chave for f in ligar] == ["spear", "magia"] and {(a.chave, b.chave) for a, b in pul} ==
      {("conjurar", "magia"), ("offline", "spear")}, "funções que brigam: a primeira do painel fica")
check("liguei" in P.resumo("X", ligar, [], pul) and "briga com" in P.resumo("X", ligar, [], pul),
      "frase do registro")

# ----- painel (sem mostrar a janela)
try:
    import tkinter as tk
    tk.Tk().destroy()
except Exception as e:
    print(f"OK    (sem tela para o tkinter: pulei a parte da janela — {e})")
    sys.exit(0 if ok else 1)

from app import config as C
from app.ui import minimal as M

tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
M.Config = lambda: C.Config(tmp)
J.keyboard.add_hotkey = lambda t, cbk: t
J.keyboard.remove_hotkey = lambda h: None
M.PainelMinimalista._aparecer_na_barra = lambda self: None

p = M.PainelMinimalista()
p.raiz.withdraw()
gravado = json.loads(tmp.read_text(encoding="utf-8"))["perfis"]
check([x["nome"] for x in gravado] == ["Treino", "Hunt"], "1ª vez grava Treino e Hunt no config")
check(len(p.barras_perfis) == 2 and list(p.barras_perfis[0].botoes) == ["Treino", "Hunt"],
      "barra de perfis no completo e no compacto")

chamadas = []
p.alternar = lambda f, v: chamadas.append((f.chave, v))
p.aplicar_perfil("hunt")
check(chamadas and all(v for _, v in chamadas) and {c for c, _ in chamadas} == set(gravado[1]["funcoes"]),
      "clicar em Hunt liga as funções do Hunt")
check("perfil Hunt" in p.txt.get("1.0", "end"), "registro conta o que o perfil fez")

check(p.salvar_perfil(None, "Boss", ["cura", "kite"]) is None, "novo perfil salva")
check(p.salvar_perfil(None, "boss", []) is not None, "nome repetido é recusado")
check(p.salvar_perfil("Boss", "Boss 2", ["cura"]) is None and P.achar(p.perfis, "Boss 2")["funcoes"] == ["cura"],
      "editar muda nome e funções")
p.atualizar_perfis()
check(list(p.barras_perfis[1].botoes) == ["Treino", "Hunt", "Boss 2"], "barra mostra o perfil novo")
check(p.excluir_perfil("Boss 2") is None and [x["nome"] for x in json.loads(tmp.read_text(encoding="utf-8"))["perfis"]]
      == ["Treino", "Hunt"], "excluir tira do config")

p.editar_perfil("Treino")
ed = p.editor_perfil
check(ed is not None and ed.escolhidas() == gravado[0]["funcoes"], "editor abre com as funções do perfil")
ed.vars["conjurar"].set(True)
check("briga" in ed.lbl_aviso.cget("text"), "editor avisa quando marca duas que brigam")
ed.fechar()

# 💾: salvar o que está ligado agora
class Viva:
    def is_alive(self): return True
def ligar_de_mentira(*chaves):
    for fn in p.funcoes:
        fn.parar.clear()
        fn.thread = Viva() if fn.chave in chaves else None
ligar_de_mentira()
check(p.salvar_ligadas("Treino") == "nada ligado agora", "💾 sem nada ligado não salva")
ligar_de_mentira("spear", "conjurar", "comida")
check(p.salvar_ligadas("treino") is None and sorted(P.achar(p.perfis, "Treino")["funcoes"]) ==
      ["comida", "conjurar", "spear"] and p.perfis[0]["nome"] == "Treino",
      "💾 em Treino troca pelas ligadas agora (conjurar em vez de Magic Level)")
check(p.perfil_valendo() == "Treino", "depois de salvar, Treino fica verde")
check(p.salvar_ligadas("Hunt", novo=True) is not None, "💾 novo com nome que já existe é recusado")
check(p.salvar_ligadas("Treino ML", novo=True) is None and len(p.perfis) == 3, "💾 cria perfil novo")
p.salvar_ligadas_perguntar()
js = p.janela_salvar
check(js is not None and "Conjurar" in str([w.cget("text") for w in js.top.winfo_children()[0].winfo_children() if isinstance(w, tk.Label)]),
      "janela do 💾 mostra o que está ligado")
js.salvar("Hunt")
check(p.janela_salvar is None and sorted(P.achar(p.perfis, "Hunt")["funcoes"]) == ["comida", "conjurar", "spear"],
      "clicar num perfil da janela do 💾 salva nele e fecha")
ligar_de_mentira()
p.raiz.destroy()

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
