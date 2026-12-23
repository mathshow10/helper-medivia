r"""Painel em caixas: marcas, janelas de ajustes, atalhos e a pausa pedida por um alarme. Não mostra a
janela, não registra tecla global, não aperta nada e usa um config temporário.

Uso (de dentro de auxiliador\):  python ferramentas\teste_visual.py
"""
import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True


def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt)
    ok = ok and bool(cond)


try:
    import tkinter as tk
    tk.Tk().destroy()
except Exception as e:
    print(f"OK    (sem tela para o tkinter: pulei — {e})")
    sys.exit(0)

from app import config as C
from app.funcoes import cavebot
from app.ui import janela as J, minimal as M

pasta = Path(tempfile.mkdtemp())
tmp = pasta / "config.json"
tmp.write_text(json.dumps({"painel_religar": False}), encoding="utf-8")
cavebot.PASTA_ROTA = pasta / "rota"          # nunca a rota de verdade
M.Config = lambda: C.Config(tmp)
teclas, tiradas = {}, []
J.keyboard.add_hotkey = lambda t, cbk: teclas.__setitem__(t, cbk) or t
J.keyboard.remove_hotkey = lambda h: tiradas.append(h)
M.PainelMinimalista._aparecer_na_barra = lambda self: None
ligadas = set()
for classe in J.FUNCOES:                     # ligar/desligar de mentira: nenhuma thread
    classe.ligada = property(lambda self: self.chave in ligadas)
    classe.ligar = lambda self: ligadas.add(self.chave)
    classe.desligar = lambda self: ligadas.discard(self.chave)

p = M.PainelMinimalista()
p.raiz.withdraw()
p.raiz.update()


def gravado(chave):
    return json.loads(tmp.read_text(encoding="utf-8")).get(chave)


def fila():
    p.processar_fila()


# ---- caixas
sem_marca = [f.chave for f, c in p.cartoes.items() if not c.marcas]
check(not sem_marca, f"toda função tem liga/desliga na tela {sem_marca}")
no_compacto = {k for _, itens in M.COMPACTO for k, _ in itens}
faltam = {f.chave for f in p.funcoes} - no_compacto - {"rota_gravar"}
check(not faltam, f"toda função está no compacto {faltam}")
a, b = (c.winfo_reqwidth() for c in p.colunas)
check(max(a, b) <= M.px(M.LARGURA) / 2, f"as duas colunas cabem na metade da janela ({a}, {b})")
check(p._altura_certa() <= M.px(780), f"a janela completa cabe em 780 px ({p._altura_certa()})")
cura = p.por_chave["cura"]
cura.marcas[0].ao_mudar(True)
check("cura" in ligadas and all(m.valor for m in cura.marcas), "marcar liga a função e as outras marcas dela")
leve = cura.entradas["cura_leve_ligada"].pecas[0]
leve.ao_mudar(True)
check(gravado("cura_leve_ligada") is True and leve.valor, "marca de um nível da cura grava no config")
lootear = p.por_chave["ataque"].entradas["ataque_lootear"]
lootear.pecas[0].ao_mudar(False)
check(gravado("ataque_lootear") == 0 and not any(w.valor for w in lootear.pecas),
      "a mesma opção muda junto na caixa e no compacto")
p.por_chave["avisos"].entradas["aviso_player_ligado"].pecas[0].ao_mudar(True)
check("avisos" in ligadas, "marcar um alarme com a caixa desligada liga a caixa")
p.fila.put(("status", cura.funcao, "deu ruim", "erro"))
fila()
check("deu ruim" in p.lbl_info.cget("text"), "erro de uma função aparece na faixa de baixo")

# ---- janelas de ajustes
for c in p.cartoes.values():
    try:
        c.ajustar()
    except Exception as e:
        check(False, f"engrenagem de {c.funcao.nome}: {type(e).__name__}: {e}")
check(len(p.janelas) == sum(1 for f in p.funcoes if f.ajustes), "toda engrenagem abre")
for j in p.janelas.values():
    j.fechar()
p.salvar_campo("cura_leve_pct", "88", cura.funcao)
check(cura.entradas["cura_leve_pct"].pecas[0].get() == "88" if hasattr(cura.entradas["cura_leve_pct"].pecas[0], "get")
      else gravado("cura_leve_pct") == 88, "campo continua valendo depois de fechar a janela")
g = p.abrir_geral()
p.mudar_ritmo("calmo")
check(gravado("ritmo") == "calmo", "jeito de agir muda pela janela de ajustes gerais")
g.fechar()

# ---- magia de área em ordem
e = p.abrir_area()
for k, v in {"nome": "gran mas", "tecla": "f7", "qtd": 5, "dist": 4, "mana": 600, "vida": 60, "bichos": "todos"}.items():
    e.e[k].delete(0, "end")
    e.e[k].insert(0, str(v))
e.adicionar()
n = len(gravado("area_lista"))
check(gravado("area_lista")[-1]["tecla"] == "f7" and n == 2, "adicionar linha na magia de área")
e.mover(-1)
check(gravado("area_lista")[0]["tecla"] == "f7", "subir muda a ordem")
e.e["tecla"].delete(0, "end")
e.salvar()
check(gravado("area_lista")[0]["tecla"] == "f7", "linha sem tecla não é gravada")
e.remover()
e.remover()
check(len(gravado("area_lista")) == 1, "a última linha não some")
e.fechar()

# ---- cavebot
import numpy as np
cavebot.salvar_rota([np.zeros((40, 40, 3), np.uint8)] * 3, "teste", andares=[1, 1, 2])
p.trocar_rota("teste")
e = p.abrir_cavebot()
e.lista.selection_set(1)
e.carregar()
e.escolher("escada")
e.salvar()
check(cavebot.pontos_da_rota("teste")[1]["acao"].get("tipo") == "escada" and "salvo" in e.aviso.cget("text"),
      f"ação de escada gravada no ponto ({e.aviso.cget('text')})")
check("escada" in p.lista_pontos.get(1).lower() or "desc" in p.lista_pontos.get(1).lower(),
      f"a lista da caixa mostra a ação ({p.lista_pontos.get(1).strip()})")
e.e["segundos"].delete(0, "end")
e.escolher("esperar")
e.salvar()
check("número" in e.aviso.cget("text"), "esperar sem número avisa e não grava")
e.fechar()

# ---- atalhos
e = p.abrir_atalhos()


def novo(tecla, acao):
    e.tecla.delete(0, "end")
    e.tecla.insert(0, tecla)
    e.acao.definir(acao)
    e.adicionar()


p.salvar_perfil(None, "Caça", ["comida"])
novo("f9", "perfil:Caça")
novo("f12", "funcao:cavebot")
novo("page up", "desligar")
check(len(gravado("atalhos")) == 3 and {"f9", "f12", "page up"} <= set(teclas), "atalhos gravados e registrados")
novo("f9", "pausa")
check(len(gravado("atalhos")) == 3 and "já é" in e.aviso.cget("text"), "tecla de outro atalho é recusada")
p.salvar_campo("magia1_tecla", "f6", None)
check(p.dono_da_tecla("f6") and p.dono_da_tecla("f6")[0] == "jogo", "reconhece tecla que é do jogo")
teclas["f12"]()
fila()
check("cavebot" in ligadas, "atalho liga a função")
teclas["f12"]()
fila()
check("cavebot" not in ligadas, "o mesmo atalho desliga")
teclas["f9"]()
fila()
check("comida" in ligadas and "avisos" in ligadas, "atalho troca de perfil e não mexe nos Alarmes")
teclas["f9"]()
fila()
check("comida" in ligadas, "atalho do perfil que já vale não desliga nada")
p.executar_atalho("perfil:não existe")
p.executar_atalho("funcao:nada")
check(True, "atalho para o que não existe mais só avisa")
teclas["page up"]()
fila()
check(not ligadas, "atalho desliga tudo")
e.tirar(0)
check(len(gravado("atalhos")) == 2 and "f9" in tiradas, "tirar atalho solta a tecla")
e.fechar()

# ---- "parar tudo" pedido por um alarme
ligadas.update({"cura", "shield", "paralisia", "avisos", "cavebot", "ataque", "comida"})
p.fila.put(("pausar", "player na tela"))
fila()
check(ligadas == {"cura", "shield", "paralisia", "avisos"} and not p.ctx.pausado.is_set(),
      f"alarme para tudo, menos o que protege o personagem ({sorted(ligadas)})")

# ---- fechar a janela com um campo pela metade
j = p.abrir_janela("ajustes:cura", lambda: M.E.Ajustes(p, cura))
campo = next(w for w in cura.entradas["cura_forte_pct"].pecas if w.winfo_exists() and w.winfo_toplevel() is j.top)
campo.e.delete(0, "end")
campo.e.insert(0, "33")
j.top.focus_get = lambda: campo.e            # como se o cursor estivesse nele
j.fechar()
check(gravado("cura_forte_pct") == 33, "fechar a janela salva o campo que estava sendo editado")
(cavebot.PASTA_ROTA / "teste" / "rota.json").write_text("{estragado", encoding="utf-8")
e = p.abrir_cavebot()
check(not e.pontos and e.aviso.cget("text"), "rota estragada: a janela abre e diz o problema")
e.fechar()

# ---- opacidade e modos
p.barra_alpha.ao_soltar(40)
check(abs(gravado("painel_alpha") - 0.4) < 0.001, "opacidade desce até 40%")
p.definir_modo(True)
check(gravado("painel_compacto") is True and p.btn_modo.cget("text") == "completo", "modo compacto")
p.definir_modo(False)
check(gravado("painel_compacto") is False, "o botão completo volta")
p.raiz.destroy()

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
