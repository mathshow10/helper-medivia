r"""Testes offline da Ethereal Spear: quando puxar a spear da mochila (não precisa do jogo).

Uso (de dentro de auxiliador\):  python ferramentas\teste_spear.py
"""
import queue, sys, tempfile, types
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C
from app.funcoes import spear as S
from app.funcoes.base import Contexto, Parada

tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)

class H:
    def entre(self, a, b): return a
    def inteiro(self, a, b): return int(b)
    def reacao(self): return 0
class Ent:
    h = H()

f = S.Spear(Contexto(cfg, queue.Queue(), Ent()))
f.jogo = object()
f.preparar()
f.leitor = types.SimpleNamespace(mao=(100, 100))
f.esperar = lambda s: True
leituras = []
f.ler_confirmado = lambda tentativas=6: leituras.pop(0)
arrastos = []
f.arrastar = lambda *a, **k: arrastos.append(a) or True
RES = [(1500, (10, 10))]

# 1) uma leitura de mão vazia (efeito por cima) não troca a spear
leituras[:] = [(True, 1499, "1499", RES), (False, None, "", RES), (True, 1446, "1446", RES)]
f.passo(); f.passo(); f.passo()
check(arrastos == [], "mão 'vazia' uma vez só: não puxa")

# 2) vazia de verdade (2 rodadas): puxa e confere que a mão tem spear
leituras[:] = [(False, None, "", RES), (False, None, "", RES), (True, 1500, "1500", [])]
f.passo(); f.passo()
check(len(arrastos) == 1 and f.falhas_puxar == 0, f"vazia 2x: puxou e deu certo ({len(arrastos)}, {f.falhas_puxar})")

# 3) falha de puxar zera quando a mão volta a ter spear boa
f.falhas_puxar = 2
leituras[:] = [(True, 900, "900", RES)]
f.passo()
check(f.falhas_puxar == 0, "spear boa na mão: zera as falhas antigas de puxar")

# 4) falhas seguidas de verdade ainda desligam
arrastos.clear(); f.falhas_puxar = cfg["max_tentativas"]
leituras[:] = [(False, None, "", RES), (False, None, "", RES)]
f.passo()
try:
    f.passo(); parou = False
except Parada:
    parou = True
check(parou and not arrastos, "várias falhas seguidas de puxar: desliga avisando")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
