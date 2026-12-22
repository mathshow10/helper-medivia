r"""Gera o config.exemplo.json (os padrões de app\config.py ESQUEMA) para quem clonar o projeto.

O config.json de verdade não fica no git: o painel o regrava o tempo todo e ele guarda as escolhas
pessoais (teclas, geometria da janela, contadores). Criar chave nova em ESQUEMA? Rode isto de novo
(o teste_exemplo.py avisa quando o exemplo ficou para trás).

Uso (de dentro de auxiliador\):  python ferramentas\gerar_config_exemplo.py
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
EXEMPLO = RAIZ / "config.exemplo.json"


def padroes():
    from app.config import ESQUEMA
    return {chave: spec[0] for chave, spec in ESQUEMA.items()}


def texto():
    return json.dumps(padroes(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    # newline="\n": o arquivo é sempre LF, em qualquer máquina (ver .gitattributes)
    with open(EXEMPLO, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto())
    print(f"gravei {EXEMPLO.name} com {len(padroes())} chaves")
