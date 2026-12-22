r"""Testes offline da Cura separada do Cavebot (não precisa do jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_cura.py
"""
import json, queue, sys, tempfile, time, types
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

# 1) migração: a cura velha do Cavebot vira a Magia da Cura
from app import config as C
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({"cavebot_cura_tecla": "F1", "cavebot_cura_pct": 60, "cavebot_alerta_pct": 30}),
               encoding="utf-8")
cfg = C.Config(tmp)
d = json.loads(tmp.read_text(encoding="utf-8"))
check(cfg["cura_magia_tecla"] == "F1" and cfg["cura_magia_pct"] == 60, "F1/60% migrados para a magia")
check("cavebot_cura_tecla" not in d and "cavebot_cura_pct" not in d, "chaves velhas somem do config.json")
check(cfg["cavebot_alerta_pct"] == 30, "alerta continua no Cavebot")
check(cfg["cura_pocao_tecla"] == "-" and cfg["cura_runa_tecla"] == "-", "poção e runa começam desligadas")
check(cfg["cura_tecla_liga"] == "home", "tecla global padrão home")
check(not cfg.avisos, f"sem avisos ({cfg.avisos})")

# 2) estrutura
from app.funcoes import cura as CU, cavebot as CB, FUNCOES
check(CU.Cura in FUNCOES and CU.Cura.aba == "cura" and CU.Cura.tecla_liga == "cura_tecla_liga", "Cura na lista, aba Cura, tecla global")
chaves = {c for linha in CU.Cura.ajustes for c in linha if c in C.ESQUEMA}
check({"cura_magia_tecla", "cura_pocao_tecla", "cura_runa_tecla", "cura_magia_pct", "cura_pocao_pct",
       "cura_runa_pct", "cura_tecla_liga"} <= chaves, "cartão tem hotkey e % dos 3 tipos")
check(not any("cura" in c for linha in CB.Cavebot.ajustes for c in linha if c in C.ESQUEMA), "Cavebot não tem mais campo de cura")
check(CB.vida is CU.vida, "Cavebot usa a mesma leitura de vida da Cura")

# 3) leitura da vida em imagem sintética (barra de mana em y=50, vida 15 px acima)
img = np.zeros((80, 220, 3), np.uint8)
img[40:45, 10:10 + 120] = (0, 0, 200)   # 120 de 200 px vermelhos = 60%
leitor = types.SimpleNamespace(barra=lambda im: (10, 210, 50))
v = CU.vida(leitor, img)
check(v is not None and abs(v - 0.6) < 0.01, f"vida 60% ({v})")
check(CU.vida(types.SimpleNamespace(barra=lambda im: None), img) is None, "sem Health: None")

# 4) escolha
cfg.definir("cura_magia_tecla", "f1"); cfg.definir("cura_magia_pct", 70)
cfg.definir("cura_pocao_tecla", "f2"); cfg.definir("cura_pocao_pct", 50)
cfg.definir("cura_runa_tecla", "f3"); cfg.definir("cura_runa_pct", 35)
todos = {"magia", "item"}
check(CU.escolher(cfg, 80, todos) == [], "vida 80%: nada")
check(CU.escolher(cfg, 65, todos) == ["magia"], "vida 65%: só magia")
check(sorted(CU.escolher(cfg, 45, todos)) == ["magia", "pocao"], "vida 45%: magia + poção")
check(sorted(CU.escolher(cfg, 30, todos)) == ["magia", "runa"], "vida 30%: magia + runa (item de limite menor)")
check(CU.escolher(cfg, 30, {"item"}) == ["runa"], "magia esperando: só a runa")
check(CU.escolher(cfg, 30, set()) == [], "tudo esperando: nada")
cfg.definir("cura_runa_tecla", "-")
check(sorted(CU.escolher(cfg, 30, todos)) == ["magia", "pocao"], "runa desligada (-): usa a poção")

# 4b) pouca mana: runa (UH) no lugar da magia, sem poção de mana (09/12)
cfg.definir("cura_runa_tecla", "f3"); cfg.definir("cura_mana_tecla", "f4"); cfg.definir("cura_mana_pct", 10)
cfg.definir("cura_mana_ligada", True)
check(sorted(CU.escolher(cfg, 65, todos, 8)) == ["magia", "mana"], "sem o aviso de pouca mana: como antes (magia + poção de mana)")
check(CU.escolher(cfg, 65, todos, 8, True) == ["runa"], "pouca mana, vida 65%: runa no lugar da magia, sem poção de mana")
check(CU.escolher(cfg, 65, {"magia"}, 8, True) == [], "pouca mana e runa esperando: nem magia nem poção de mana")
check(CU.escolher(cfg, 45, todos, 8, True) == ["runa"], "pouca mana, vida 45%: runa (entre poção e runa, a de limite menor)")
check(CU.escolher(cfg, 90, todos, 8, True) == ["mana"], "pouca mana mas vida cheia: aí sim poção de mana")
cfg.definir("cura_runa_tecla", "-")
check(sorted(CU.escolher(cfg, 65, todos, 8, True)) == ["magia", "mana"], "sem runa configurada: como antes")
cfg.definir("cura_mana_tecla", "-"); cfg.definir("cura_mana_ligada", False)

# 4c) interruptor de cada tipo (10/12): desligado = como hotkey -, a hotkey fica guardada
cfg.definir("cura_runa_tecla", "f3")
check(cfg["cura_magia_ligada"] and cfg["cura_pocao_ligada"] and cfg["cura_runa_ligada"], "magia, poção e runa começam ligadas")
cfg.definir("cura_magia_ligada", False)
check(CU.escolher(cfg, 30, todos) == ["runa"], "magia desligada: só a runa")
check(cfg["cura_magia_tecla"] == "f1", "desligar não apaga a hotkey")
cfg.definir("cura_runa_ligada", False)
check(CU.escolher(cfg, 30, todos) == ["pocao"], "magia e runa desligadas: só a poção de vida")
cfg.definir("cura_pocao_ligada", False)
check(CU.escolher(cfg, 30, todos) == [], "tudo desligado: nada")
cfg.definir("cura_magia_ligada", True)
check(CU.escolher(cfg, 30, todos) == ["magia"], "religou a magia: volta a usar")
cfg.definir("cura_pocao_ligada", True); cfg.definir("cura_runa_ligada", True); cfg.definir("cura_runa_tecla", "-")
check(not CU.runa_no_lugar(cfg, 50, True) and not CU.usa(cfg, "cura_runa_tecla"), "runa com hotkey -: fora")
cfg.definir("cura_runa_tecla", "f3"); cfg.definir("cura_runa_ligada", False)
check(not CU.runa_no_lugar(cfg, 50, True), "runa desligada: pouca mana não troca a magia pela runa")
cfg.definir("cura_runa_ligada", True); cfg.definir("cura_runa_tecla", "-")
chaves = {c for linha in CU.Cura.ajustes for c in linha if c in C.ESQUEMA}
check({"cura_magia_ligada", "cura_pocao_ligada", "cura_runa_ligada", "cura_mana_ligada"} <= chaves, "cartão tem os 4 interruptores")

# 5) função com jogo falso
from app.funcoes.base import Contexto
class H:
    def entre(self, a, b): return a
    def reacao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def tecla(self, jogo, t): self.feito.append(t); return True
import app.funcoes.base as _B; _B.EXHAUST = 0.0  # passos seguidos sem esperar o exhaust de verdade
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
cu = CU.Cura(ctx); cu.jogo = object(); cu.preparar()
cu.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
vidas = []
CU.vida = lambda leitor, img: vidas.pop(0)
vidas += [0.45]; cu.passo()
check(sorted(ent.feito) == ["f1", "f2"], f"45%: aperta magia e poção ({ent.feito})")
ent.feito.clear(); vidas += [0.45]; cu.passo()
check(ent.feito == [], "logo depois: espera o exhaust (não repete)")
cu.t = {"magia": 0.0, "item": 0.0}
vidas += [0.9]; cu.passo(); check(ent.feito == [], "vida 90%: não aperta")
vidas += [None]; cu.passo(); check(ent.feito == [], "sem Health: não aperta")
ctx.pausado.set(); vidas += [0.2]; cu.passo(); check(ent.feito == [], "pausado: não aperta"); ctx.pausado.clear()
espera = cu.espera["magia"]
check(1.0 <= espera <= 1.5, f"espera entre curas sorteada na faixa ({espera})")

# 5b) magia sem mana: tenta uma vez, vê que a mana não caiu e espera
cfg.definir("cura_pocao_tecla", "-"); cfg.definir("cura_runa_tecla", "-"); cfg.definir("cura_magia_mana", 0)
cfg.definir("mana_total", 500)
cu.preparar(); cu.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
manas = []
cu.health = types.SimpleNamespace(fracao=lambda img: manas[0])
def rodar(v, m):
    vidas.append(v); manas[:] = [m]; cu.t["magia"] = 0.0; cu.passo()
CU.CONFERIR_MAGIA = (0.0, 0.0)
ent.feito.clear()
rodar(0.5, 0.05); check(ent.feito == ["f1"], "1ª vez: tenta a magia")
rodar(0.5, 0.05); check(ent.feito == ["f1"] and cu.magia_esperar is not None, "mana não caiu: marca sem mana e não repete")
rodar(0.5, 0.08); rodar(0.5, 0.10); check(ent.feito == ["f1"], "mana subindo pouco: continua esperando")
rodar(0.5, 0.20); check(ent.feito == ["f1", "f1"], "mana subiu ~10%: tenta de novo")
rodar(0.5, 0.14); check(abs((cu.magia_custo or 0) - 0.06) < 0.001, f"mana caiu 6%: aprende o custo ({cu.magia_custo})")
ent.feito.clear()
rodar(0.5, 0.04); check(ent.feito == [], "mana abaixo do custo aprendido: nem tenta")
rodar(0.5, 0.07); check(ent.feito == ["f1"], "mana chegou no custo: solta")
cfg.definir("cura_magia_mana", 50); cu.preparar(); cu.health = types.SimpleNamespace(fracao=lambda img: manas[0])
ent.feito.clear()
rodar(0.5, 0.09); check(ent.feito == [], "custo 50 de 500 (10%) com 9%: não tenta")
rodar(0.5, 0.11); check(ent.feito == ["f1"], "com 11%: solta")
cfg.definir("cura_pocao_tecla", "f2"); cu.preparar(); cu.health = types.SimpleNamespace(fracao=lambda img: manas[0])
ent.feito.clear(); cu.t["item"] = 0.0
rodar(0.4, 0.02); check(ent.feito == ["f2"], "sem mana p/ magia: a poção continua funcionando")
manas[:] = [None]; cu.health = types.SimpleNamespace(fracao=lambda img: None); ent.feito.clear(); cu.t = {"magia": 0.0, "item": 0.0}
vidas.append(0.6); cu.passo(); check(ent.feito == ["f1"], "sem ler a mana: comporta como antes")

# 5c) pouca mana na função: runa no lugar da magia e da poção de mana
cfg.definir("cura_pocao_tecla", "-"); cfg.definir("cura_runa_tecla", "f3"); cfg.definir("cura_runa_pct", 35)
cfg.definir("cura_mana_tecla", "f4"); cfg.definir("cura_mana_pct", 10); cfg.definir("cura_runa_mana_pct", 15)
cfg.definir("cura_magia_mana", 35); cfg.definir("mana_total", 1115)
cu.preparar(); cu.health = types.SimpleNamespace(fracao=lambda img: manas[0])
def rodar2(v, m):
    vidas.append(v); manas[:] = [m]; cu.t = {"magia": 0.0, "item": 0.0}; cu.passo()
ent.feito.clear(); rodar2(0.6, 0.08)
check(ent.feito == ["f3"], f"vida 60%, mana 8%: só a runa ({ent.feito})")
ent.feito.clear(); rodar2(0.6, 0.5)
check(ent.feito == ["f1"], f"vida 60%, mana 50%: magia normal ({ent.feito})")
check(cfg["cura_mana_ligada"] is False, "poção de mana começa desligada")
ent.feito.clear(); cu.magia_conferir = None; rodar2(0.95, 0.02)
check(ent.feito == [], f"chave desligada: nunca toma poção de mana, nem sem mana ({ent.feito})")
cfg.definir("cura_mana_ligada", "sim")
ent.feito.clear(); cu.magia_conferir = None; rodar2(0.95, 0.08)
check(ent.feito == [], f"ligada, mana 8% (dá p/ magia de 35): não toma, só em último caso ({ent.feito})")
ent.feito.clear(); cu.magia_conferir = None; rodar2(0.95, 0.02)
check(ent.feito == ["f4"], f"ligada, mana 2% (não dá p/ magia): toma ({ent.feito})")
ent.feito.clear(); cu.magia_conferir = None; rodar2(0.6, 0.02)
check(ent.feito == ["f3"], f"mana 2% e vida 60%: runa, poção de mana espera ({ent.feito})")
ent.feito.clear(); cfg.definir("cura_runa_mana_pct", 0); cu.magia_conferir = None; rodar2(0.6, 0.09)
check(ent.feito == ["f1"], f"limite 0 e mana dá p/ magia: só a magia ({ent.feito})")
ent.feito.clear(); cu.magia_conferir = None; rodar2(0.6, 0.02)
check(ent.feito == ["f3"], f"limite 0 mas sem mana nem p/ magia (35 de 1115): runa ({ent.feito})")
cfg.definir("cura_runa_mana_pct", 15)

# 6) Cavebot: sem cura, só o alerta
cb = CB.Cavebot(ctx); cb.jogo = object(); cb.t_alerta = 0.0; cb.health = None
CB.vida = lambda leitor, img: 0.2
CB.tela.bip = lambda: None
ent.feito.clear()
check(cb.cuidar_vida(np.zeros((1, 1, 3), np.uint8)) is False and ent.feito == [], "Cavebot com 20%: para de andar e não aperta cura")
CB.vida = lambda leitor, img: 0.5
check(cb.cuidar_vida(np.zeros((1, 1, 3), np.uint8)) is True and ent.feito == [], "Cavebot com 50%: anda e não aperta cura")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
