r"""config.exemplo.json tem de ser igual aos padrões do ESQUEMA (sem jogo; não aperta nada).

Uso (de dentro de auxiliador\):  python ferramentas\teste_exemplo.py
"""
import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "ferramentas"))

ok = True


def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt)
    ok = ok and cond


import gerar_config_exemplo as G
from app import config as C

dica = r"rode: python ferramentas\gerar_config_exemplo.py"
if not G.EXEMPLO.exists():
    check(False, f"config.exemplo.json não existe ({dica})")
else:
    achado = json.loads(G.EXEMPLO.read_text(encoding="utf-8"))
    padroes = G.padroes()
    faltam = sorted(set(padroes) - set(achado))
    sobram = sorted(set(achado) - set(padroes))
    difere = sorted(k for k in set(padroes) & set(achado) if achado[k] != padroes[k])
    check(not faltam, f"exemplo tem todas as chaves do ESQUEMA (faltam {faltam[:5]}; {dica})")
    check(not sobram, f"exemplo não tem chave que o ESQUEMA não conhece ({sobram[:5]}; {dica})")
    check(not difere, f"exemplo tem os valores padrão ({difere[:5]}; {dica})")
    check(G.EXEMPLO.read_bytes().count(b"\r") == 0, "exemplo usa só LF")

    # copiar o exemplo para config.json é um jeito válido de começar: abre sem aviso e sem mudar nada
    tmp = Path(tempfile.mkdtemp()) / "config.json"
    tmp.write_bytes(G.EXEMPLO.read_bytes())
    cfg = C.Config(tmp)
    check(not cfg.avisos, f"config.exemplo.json copiado para config.json abre sem avisos ({cfg.avisos})")
    check(json.loads(tmp.read_text(encoding="utf-8")) == achado, "e o Config não mudou nada nele")

print("RESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
