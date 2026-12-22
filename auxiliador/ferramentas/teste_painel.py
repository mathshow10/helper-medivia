r"""Monta o painel inteiro sem mostrar a janela (não registra teclas globais, não mexe no config.json
de verdade) e confere que a tela e a lógica se falam.

Uso (de dentro de auxiliador\):  python ferramentas\teste_painel.py
"""
import json, sys, tempfile
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

try:
    import tkinter as tk
    tk.Tk().destroy()
except Exception as e:
    print(f"OK    (sem tela para o tkinter: pulei — {e})")
    sys.exit(0)

from app import config as C
from app.ui import janela as J, minimal as M

tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
M.Config = lambda: C.Config(tmp)
hot = []
J.keyboard.add_hotkey = lambda t, cbk: hot.append(t) or t
J.keyboard.remove_hotkey = lambda h: None
M.PainelMinimalista._aparecer_na_barra = lambda self: None

p = M.PainelMinimalista()
p.raiz.withdraw()
check(len(p.cartoes) == len(J.FUNCOES), f"um cartão por função ({len(p.cartoes)})")
check("insert" in hot and "pause" in hot, f"teclas globais registradas ({hot})")
check("painel_visual" not in C.ESQUEMA, "sem a escolha de visual (só o minimalista)")
p.escrever_log("teste", "ok")
check("teste" in p.txt.get("1.0", "end"), "registro escreve")
at = next(f for f in p.funcoes if f.chave == "ataque")
ok_, final = p.salvar_campo("ataque_loot_dist", "5", at)
check(ok_ and final == 5 and json.loads(tmp.read_text(encoding="utf-8"))["ataque_loot_dist"] == 5,
      "campo do cartão grava no config")
p.fila.put(("status", at, "x", "erro")); p.fila.put(("desligou", at)); p.fila.put(("config", "ataque_mortos", 3))
p.processar_fila()
p.atualizar_stats(); p.contar_ligadas(); p.atualizar_cabecalho()
p.alternar_pausa(); p.alternar_pausa()
p.definir_modo(True, salvar=False); p.definir_modo(False, salvar=False)
check(True, "fila, stats, pausa e modo compacto rodam sem erro")
cj = next(f for f in p.funcoes if f.chave == "conjurar")
cc = p.cartoes[cj]
check(cc.texto_dica() == "", "dica do cartão vazia com a função desligada")
cj.ligada_teste = True
type(cj).ligada = property(lambda self: getattr(self, "ligada_teste", False))
cj.detalhes = lambda: ["Próxima rodada conjura com mana 516"]
p.fila.put(("status", cj, "cap 1312  ·  mana 469, conjura em 516 e um texto bem comprido", "ok"))
p.processar_fila()
d = cc.texto_dica()
check("conjura em 516 e um texto bem comprido" in d and "mana 516" in d,
      "dica mostra o status inteiro e os detalhes da função")
dc = M.Dica(cc.lbl_status, cc.texto_dica, espera=0)
dc._mostrar(); p.raiz.update(); check(dc.janela is not None and "516" in dc.lbl.cget("text"), "dica abre")
dc._refazer(); dc._esconder(); check(dc.janela is None, "dica fecha")
p.raiz.destroy()

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
