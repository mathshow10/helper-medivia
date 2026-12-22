r"""Testes offline da Comida: quando um desenho novo pode virar "comida" (não precisa do jogo).

Uso (de dentro de auxiliador\):  python ferramentas\teste_comida.py
Usa uma pasta temporária no lugar de recursos\comidas (não grava nada de verdade).
"""
import json, queue, sys, tempfile, time
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import numpy as np

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C
from app.funcoes import comida as CM
from app.funcoes.base import Contexto

pasta = Path(tempfile.mkdtemp())
CM.COMIDAS = pasta
tmp = pasta / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp)

class H:
    def entre(self, a, b): return a
    def inteiro(self, a, b): return int(a)
    def reacao(self): return 0
    def tempo(self, b): return 0
    def distracao(self): return 0
    def chance(self, p): return False
class Ent:
    h = H()

f = CM.Comida(Contexto(cfg, queue.Queue(), Ent()))
f.preparar()
f.leitor.comidas = {}
base = np.full((28, 28, 3), 30, np.int16)
maca = base.copy(); maca[5:20, 5:20] = (40, 40, 200)
arco = base.copy(); arco[2:26, 2:26] = (160, 160, 160)

# 1) logo depois da magia: desenho novo vira comida provisória
f.base, f.t_tecla = base, time.monotonic()
nome = f.comida_no_slot(maca)
check(nome is not None and nome in f.provisorias and (pasta / f"{nome}.png").exists(),
      "desenho novo logo depois da magia: aprendido (provisório)")
f.conferir_provisoria(True, True, nome)
check(not f.provisorias and nome in f.leitor.comidas, "Fed subiu e a comida saiu do slot: fica")

# 2) muito depois da magia: não aprende (é loot / item mexido)
time.sleep(1.1)
f.base, f.t_tecla = base, time.monotonic() - (CM.APRENDER_ATE + 1)
check(f.comida_no_slot(arco) is None and len(list(pasta.glob("*.png"))) == 1,
      "item novo bem depois da magia: não vira comida")

# 3) aprendido mas o Fed não sobe: apaga
f.t_tecla = time.monotonic()
nome2 = f.comida_no_slot(arco)
check(nome2 is not None and nome2 != nome, "aprendeu o desenho errado (provisório)")
f.conferir_provisoria(True, False, nome2)
check(nome2 in f.leitor.comidas, "1º clique: o Fed subiu mas o slot não mudou (mochila?): ainda em prova")
f.conferir_provisoria(False, False, nome2)
check(nome2 not in f.leitor.comidas and not (pasta / f"{nome2}.png").exists() and not f.provisorias,
      "Fed não subiu: apagou o desenho errado")

# 4) sem tecla apertada (base None): nunca aprende
f.base = None
check(f.comida_no_slot(arco) is None, "sem magia apertada: não aprende nada")

# 5) comida pequena: o timer (minutos) não mexe, mas o slot mudou = comeu (não é "cheio")
f.comendo, f.sem_efeito = True, 0
f.provisorias.clear()
cfg.definir("comida_alvo", 30)
lidos = []
f.ler = lambda: lidos.pop(0)
slots = {}
f.leitor.slot1 = lambda img: ((19, 39), slots[img])
f.leitor.patch_em = lambda img, canto: slots[img]
f.comida_no_slot = lambda patch, img=None: "maca"
f.clicar_direito = lambda *a, **k: True
f.comer_resto_do_monte = lambda pos, canto, patch: True
f.esperar = lambda s: True
f.log = lambda m, n="info": None
slots.update({"a": maca, "b": base})
lidos[:] = [("a", False, True, 10, "10m"), ("b", False, True, 10, "10m")]
f.passo()
check(f.sem_efeito == 0, "timer igual mas a comida saiu do slot: comeu (não conta como sem efeito)")
slots.update({"c": maca, "d": maca.copy()})
lidos[:] = [("c", False, True, 10, "10m"), ("d", False, True, 10, "10m")]
f.passo()
check(f.sem_efeito == 1, "timer igual e o slot igual: não comeu (conta para o \"cheio\")")


# 6) dois desenhos aprendidos no mesmo instante: os dois ficam em prova (antes o 2º apagava a prova
#    do 1º, e uma mochila roxa ficou guardada como comida para sempre)
g = CM.Comida(Contexto(cfg, queue.Queue(), Ent()))
g.preparar()
g.leitor.comidas = {}
g.log = lambda m, n="info": None
mochila = base.copy(); mochila[3:25, 4:24] = (150, 40, 120)
g.base, g.t_tecla = base, time.monotonic()
n1 = g.comida_no_slot(mochila)
n2 = g.comida_no_slot(maca)
check(n1 and n2 and {n1, n2} <= g.provisorias, "dois desenhos novos seguidos: os dois em prova")
g.conferir_provisoria(False, False, n1)
g.conferir_provisoria(False, False, n1)
check(n1 not in g.leitor.comidas and n2 in g.provisorias, "o 1º não era comida: apagado, o 2º segue em prova")

# 7) desenho conhecido nunca é apagado: com fome e nada mudou, fica de lado por um tempo
g.provisorias.clear()
g.leitor.comidas["comida_velha"] = mochila
(pasta / "comida_velha.png").write_bytes(b"x")
g.conferir_provisoria(False, False, "comida_velha", com_fome=False)
check("comida_velha" not in g.leitor.ignorar, "sem fome (pode ser só cheio): nada muda")
g.conferir_provisoria(False, False, "comida_velha", com_fome=True)
check("comida_velha" in g.leitor.comidas and (pasta / "comida_velha.png").exists()
      and "comida_velha" in g.leitor.ignorar, "com fome e nada mudou: fica de lado, sem apagar")
check(g.leitor.qual_comida(mochila) is None, "desenho de lado não é reconhecido")
g.ignorados["comida_velha"] = time.monotonic() - 1
g.soltar_ignorados()
check(g.leitor.qual_comida(mochila) == "comida_velha", "depois do tempo volta a valer")

# 7b) nunca desliga: 3x F6 sem comida vira pausa e tenta de novo depois
g.falhas_tecla = 99
g.pausar("teste")
check(g.pausa_ate > time.monotonic() and g.falhas_tecla == 0, "falha vira pausa com tentativa depois")

# 8) comida fora do 1º slot (monte que já estava na mochila) e item pequeno que não é comida
from app import tela as T
L = CM.LeitorComida()
L.comidas = {"maca": maca}
ref_bp = L.loc_bp.ref.astype(np.int16)
img = np.full((400, 600, 3), 25, np.int16)
tx, ty = 380, 40
img[ty:ty + ref_bp.shape[0], tx:tx + ref_bp.shape[1]] = ref_bp
for r in range(2):
    for c in range(5):
        sx, sy = tx + 1 + 34 * c, ty + 20 + 34 * r
        img[sy - 2, sx - 2:sx + 30] = 43
        img[sy + 29, sx - 2:sx + 30] = 43
        img[sy - 2:sy + 30, sx - 2] = 55
        img[sy:sy + 28, sx:sx + 28] = 20
def por(r, c, desenho):
    sx, sy = tx + 1 + 34 * c, ty + 20 + 34 * r
    img[sy:sy + 28, sx:sx + 28] = desenho
couro = np.full((28, 28, 3), 20, np.int16); couro[10:16, 6:22] = (60, 80, 110)
arco2 = np.full((28, 28, 3), 20, np.int16); arco2[2:26, 12:15] = (160, 160, 160)
por(0, 0, arco2); por(0, 1, couro); por(1, 3, np.where(maca == 30, 20, maca))
img8 = img.clip(0, 255).astype(np.uint8)
check(len(L.slots(img8)) == 10, f"acha os 10 slots da Backpack ({len(L.slots(img8))})")
achado = L.achar_comida(img8)
esperado = (tx + 1 + 34 * 3 + 14, ty + 20 + 34 + 14)
check(achado is not None and achado[2] == "maca" and achado[0] == esperado,
      f"comida na 2ª linha / 4º slot é achada e clicada no lugar certo ({achado and achado[0]})")
check(L.comida_em(img8, (tx + 1 + 34, ty + 20))[0] is None, "item pequeno (couro) não vira maçã")


# 9) o número do monte mudou (54 -> 55): mudou_algo vê, mudou() (que ignora o número) não
monte = maca.copy()
monte2 = maca.copy(); monte2[20:27, 18:26] = 230
check(CM.mudou_algo(monte2, monte) and not CM.mudou(monte2, monte), "número do monte mudou: conta como mudança")

# 10) mochila principal = a sem seta de subir; magia fez crescer um monte desconhecido: aprende ele
seta = L.seta_ref.astype(np.int16)
img = np.full((400, 600, 3), 25, np.int16)
def mochila(tx, ty, com_seta):
    img[ty:ty + ref_bp.shape[0], tx:tx + ref_bp.shape[1]] = ref_bp
    if com_seta:
        img[ty + 1:ty + 1 + seta.shape[0], tx + 119:tx + 119 + seta.shape[1]] = seta
    for r in range(2):
        for c in range(5):
            sx, sy = tx + 1 + 34 * c, ty + 20 + 34 * r
            img[sy - 2, sx - 2:sx + 30] = 43
            img[sy + 29, sx - 2:sx + 30] = 43
            img[sy - 2:sy + 30, sx - 2] = 55
            img[sy:sy + 28, sx:sx + 28] = 20
mochila(30, 30, True)     # sub-mochila em cima, à esquerda
mochila(330, 140, False)  # a principal (sem seta)
L2 = CM.LeitorComida()
L2.comidas = {}
im8 = img.clip(0, 255).astype(np.uint8)
check(L2.titulos(im8)[0] == (330, 140), f"principal é a sem seta ({L2.titulos(im8)})")
cog = np.full((28, 28, 3), 20, np.int16); cog[4:20, 4:22] = (150, 170, 190)
sx, sy = 330 + 1 + 34, 140 + 20
img[sy:sy + 28, sx:sx + 28] = cog
g2 = CM.Comida(Contexto(cfg, queue.Queue(), Ent()))
g2.preparar()
g2.leitor = L2
g2.log = lambda m, n="info": None
im8 = img.clip(0, 255).astype(np.uint8)
g2.fotografar_mochila(im8)
g2.t_tecla = time.monotonic()
img[sy + 20:sy + 27, sx + 18:sx + 26] = 230  # o número do monte mudou
im8b = img.clip(0, 255).astype(np.uint8)
L2._cache_titulos = (None, [])
achado = g2.aprender_monte(im8b)
check(achado is not None and achado[1] == (sx, sy) and achado[2] in g2.provisorias,
      f"monte desconhecido cresceu com a magia: vira comida em prova ({achado and achado[1]})")


# 11) desenho descartado (mochila) nunca é aprendido de novo
L3 = CM.LeitorComida()
roxa = base.copy(); roxa[3:25, 4:24] = (150, 40, 120)
L3.nao_comidas = [roxa]
check(L3.aprender_comida(roxa) is None, "mochila já descartada não vira comida de novo")

# 12) Dragon Ham: prioridade sobre as outras comidas e sem rajada
L4 = CM.LeitorComida()
L4.comidas = {}
check(not L4.tem_prioritaria(), "sem imagem do Dragon Ham: não há prioritária")
ham = np.full((28, 28, 3), 20, np.int16); ham[4:24, 4:24] = (40, 160, 50)
tom = np.full((28, 28, 3), 20, np.int16); tom[6:22, 6:22] = (200, 40, 40)
L4.comidas = {"tomate": tom, CM.PRIORITARIA: ham}
check(L4.tem_prioritaria(), "com dragon_ham.png: há prioritária")
fundo = np.full((600, 800, 3), 10, np.uint8)
def slot(x, y):  # slot com bordas como o jogo desenha
    fundo[y - 2, x:x + 28] = 43; fundo[y + 29, x:x + 28] = 43; fundo[y:y + 28, x - 2] = 55
for c in range(2):
    slot(100 + 34 * c, 100)
fundo[100:128, 100:128] = tom.astype(np.uint8)          # tomate no 1º slot
fundo[100:128, 134:162] = ham.astype(np.uint8)          # ham no 2º
L4.slots = lambda im: [(100, 100), (134, 100)]
ach = L4.achar_comida(fundo)
check(ach is not None and ach[2] == "tomate", "sem prefixo: acha a 1ª comida (tomate)")
ach = L4.achar_comida(fundo, CM.PRIORITARIA)
check(ach is not None and ach[2] == CM.PRIORITARIA and ach[1] == (134, 100),
      f"com prefixo: acha o Dragon Ham mesmo no 2º slot ({ach and ach[1]})")
fundo[100:128, 134:162] = 20
check(L4.achar_comida(fundo, CM.PRIORITARIA) is None, "sem Dragon Ham na mochila: None (aí vale o fluxo normal)")

# ---- limites contra F6 sem fim (15/12) ----
from app.funcoes.base import Parada
f.logs = []
f.log = lambda m, n="info": f.logs.append(m)
f.ciclos_falhos = 0
f.pausar("teste")
check(f.ciclos_falhos == 1 and f.pausa_ate > time.monotonic() + 29, "1ª pausa: ~30 s")
f.pausa_ate = 0; f.pausar("teste")
check(f.pausa_ate > time.monotonic() + 59, "2ª pausa: dobra (~60 s)")
try:
    for _ in range(5):
        f.pausar("teste")
    check(False, "5 pausas seguidas desligam a Comida")
except Parada:
    check(True, "5 pausas seguidas desligam a Comida (Parada)")
f.terminar_refeicao("ok")
check(f.ciclos_falhos == 0, "refeição terminada zera o contador de falhas")
check(CM.Comida.CRITICA, "Comida é função crítica (se cair, o Cavebot para)")
f.ciclos_falhos = 1
f.base = np.zeros((28, 28, 3), np.int16); f.t_tecla = time.monotonic()
novo_d = np.full((28, 28, 3), 20, np.int16); novo_d[3:20, 3:20] = (10, 90, 200)
L5 = CM.LeitorComida(); L5.comidas = {}; f.leitor = L5
check(CM.Comida.comida_no_slot(f, novo_d) is None and not L5.comidas, "enquanto o clique falha, não aprende desenho novo")
# conta comidas e slots livres
fundo2 = np.full((600, 800, 3), 10, np.uint8)
for c in range(3):
    x, y = 100 + 34 * c, 100
    fundo2[y - 2, x:x + 28] = 43; fundo2[y + 29, x:x + 28] = 43; fundo2[y:y + 28, x - 2] = 55
fundo2[100:128, 100:128] = tom.astype(np.uint8)
L5.comidas = {"tomate": tom}; L5.slots = lambda im: [(100, 100), (134, 100), (168, 100)]
check(L5.contar_comidas(fundo2) == 1, "contar_comidas acha 1 tomate")
check(L5.slots_livres(fundo2) == (2, 3), f"slots_livres: 2 de 3 ({L5.slots_livres(fundo2)})")
L5.ignorar = {"tomate"}
check(L5.contar_comidas(fundo2) == 1 and L5.ignorar == {"tomate"}, "contar_comidas conta também as postas de lado")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
