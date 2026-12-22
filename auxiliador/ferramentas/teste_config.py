r"""Testes do config.json (sem jogo): painel velho aberto não apaga ajustes de uma versão nova.

Uso (de dentro de auxiliador\):  python ferramentas\teste_config.py
"""
import json, sys, tempfile
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C

tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
velho = C.Config(tmp)                      # "painel aberto" carregado antes da chave nova existir
d = json.loads(tmp.read_text(encoding="utf-8"))
d["chave_de_versao_nova"] = 42             # código novo gravou um ajuste que o painel velho não conhece
tmp.write_text(json.dumps(d), encoding="utf-8")
velho.definir("intervalo", 5.0)            # painel velho salva
d2 = json.loads(tmp.read_text(encoding="utf-8"))
check(d2.get("chave_de_versao_nova") == 42, "painel velho salvou sem apagar a chave nova")
check(d2.get("intervalo") == 5.0, "e gravou a mudança dele")

d2["cavebot_meta"] = 9                     # chave antiga renomeada não volta
tmp.write_text(json.dumps(d2), encoding="utf-8")
velho.definir("intervalo", 6.0)
check("cavebot_meta" not in json.loads(tmp.read_text(encoding="utf-8")), "chave renomeada não é mantida")

tmp.write_text("{ quebrado", encoding="utf-8")
check(velho.definir("intervalo", 7.0) == 7.0 and json.loads(tmp.read_text(encoding="utf-8"))["intervalo"] == 7.0,
      "arquivo ilegível no disco: salva o que tem")

# hotkey: nome que o teclado não conhece não é gravado (09/12: 'F3www' derrubou a Cura)
try:
    velho.definir("cura_mana_tecla", "F3www"); aceitou = True
except ValueError:
    aceitou = False
check(not aceitou if sys.platform == "win32" else True, "hotkey desconhecida (F3www) é recusada")
check(velho.definir("cura_mana_tecla", "F3") == "F3", "hotkey F3 vale")
check(velho.definir("cura_mana_tecla", "") == "-", "hotkey apagada vira - (não usa)")
check(velho.definir("conjurar_tecla", "shift+f1") == "shift+f1", "combinação vale")

from app.ui import janela as J
check(J.versao_codigo() > 0, "acha a hora da última mudança no código")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
