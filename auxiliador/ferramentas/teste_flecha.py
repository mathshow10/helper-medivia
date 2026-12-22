r"""Testes offline do Repor flecha: leitura da quantidade no slot de munição (não precisa do jogo).

Uso (de dentro de auxiliador\):  python ferramentas\teste_flecha.py

flecha_slot_exemplo.png: recorte do slot com 74 Hunting Arrows (15/12/2026). O canto do item fica em
(10, 10). As penas claras das flechas encostam na faixa do número e antes eram lidas como "????74".
"""
import sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import tela
from app.funcoes.spear import LeitorSpear

img = tela.carregar_imagem(Path(__file__).parent / "flecha_slot_exemplo.png")
L = LeitorSpear()

n, texto = L.ler_cargas(img, (10, 10), slot=True)
check(n == 74, f"slot com 74 flechas lido como {n} ('{texto}')")

# sem o número (1 flecha: o client não escreve nada): só sobram as penas, que não são dígito
sem_numero = img.copy()
sem_numero[10 + 18:10 + 29, 10 + 16:10 + 31] = 0
n, texto = L.ler_cargas(sem_numero, (10, 10), slot=True)
check(n is None and texto == "", f"slot sem número: nada lido (deu {n}, '{texto}')")

sys.exit(0 if ok else 1)
