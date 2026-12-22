r"""Testes offline do Kite (não precisa do jogo; não aperta nada de verdade).

Uso (de dentro de auxiliador\):  python ferramentas\teste_kite.py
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

from app import config as C
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({"kite_dist_min": 5, "kite_dist_max": 2}), encoding="utf-8")
cfg = C.Config(tmp)
check(cfg["kite_tecla_liga"] == "end" and cfg["kite_bichos"] == "dwarf guard", "padrões: tecla end, dwarf guard")
check((cfg["kite_dist_min"], cfg["kite_dist_max"]) == (2, 5), "faixa invertida é arrumada")
cfg.definir("kite_dist_min", 3); cfg.definir("kite_dist_max", 4)

from app.funcoes import FUNCOES, kite as K, ataque as A, cavebot as CB
check(K.Kite in FUNCOES and K.Kite.aba == "ataque" and K.Kite.tecla_liga == "kite_tecla_liga",
      "Kite na lista, aba Ataque, tecla global")

# 1) direções de fuga
check(K.distancia((2, -1)) == 2 and K.distancia((-3, 3)) == 3, "distância em SQM (maior eixo)")
check(K.ordem_fuga((2, 0))[0] == "esq", "bicho à direita: foge para a esquerda")
check(K.ordem_fuga((0, -2))[0] == "baixo", "bicho em cima: foge para baixo")
o = K.ordem_fuga((1, 0))
check("dir" not in o and o[0] == "esq", f"nunca anda na direção do bicho ({o})")
o = K.ordem_fuga((2, 1))
check(o[0] == "esq" and "cima" in o, f"bicho na diagonal: esq primeiro, cima também serve ({o})")
check(K.ordem_fuga((2, 0), {"esq"})[0] in ("cima", "baixo"), "esquerda bloqueada: vai pelo lado")

# 2) lista de bichos
check(K.lista_bichos("todos") is None and K.lista_bichos("") is None, "todos/vazio = qualquer alvo")
check(K.lista_bichos("Dwarf Guard, rotworm") == ["dwarf guard", "rotworm"], "lista separada por vírgula")

# 3) Nomes: usa o leitor da Battlelist do helper (OCR uma vez por desenho de nome)
from app.funcoes import alvos as AV
lidos = []
leitor = AV.NomesBattle(ocr=lambda g: lidos.append(1) or ["dwarf guard", "dvvarf guard"])
logs = []
n = K.Nomes(lambda m, nv="info": logs.append(m), leitor); n.definir_lista("dwarf guard")
img = np.full((60, 200, 3), 26, np.uint8)
img[20:29, 30:110:3] = (0, 0, 230)                  # "nome" vermelho na linha (60, 29)
def esperar_leitor():
    for _ in range(100):
        if leitor.vistos: return
        time.sleep(0.02)
check(n.faz_kite(img, 60, 29) is None, "1ª vez: ainda lendo")
esperar_leitor()
check(n.faz_kite(img, 60, 29) is True and n.faz_kite(img.copy(), 60, 29) is True and len(lidos) == 1,
      "lido 1 vez, depois na hora")
check(any("dwarf guard" in l for l in logs) and len(logs) == 1, f"avisa o nome uma vez ({logs})")
n.definir_lista("rotworm")
check(n.faz_kite(img, 60, 29) is False and len(lidos) == 1, "fora da lista: não faz kite (sem ler de novo)")
check(K.nome_bate(["dwarf guard"], "dvvaff guarc") and K.nome_bate(["dwarf guard"], "unwart guard"),
      "OCR com letra trocada ainda vale (dvvaff guarc)")
check(not K.nome_bate(["dwarf guard"], "rotworm"), "outro bicho não vale")
_c = types.SimpleNamespace()
check(AV.compartilhado(_c) is AV.compartilhado(_c), "um leitor só por helper (Auto-ataque e Kite)")

# 4b) contorno vermelho-escuro em volta do bicho (como no client, gravação de 08/12)
from app.funcoes.pele import Mapa as MapaReal
mp = MapaReal(0, 0, 1125, 825)
tela_ = np.full((825, 1125, 3), (30, 40, 50), np.uint8)
import cv2
cv2.ellipse(tela_, (int(7.5 * 75 - 19), int(8.5 * 75 - 19)), (30, 34), 0, 0, 360, (0, 0, 90), 2)  # alvo no tile 0,+3
tela_[300:390, 300:322] = (8, 12, 120)                              # barra de vida do HUD (cheia)
tela_[700:705, 100:110] = (0, 0, 90)                                # mancha pequena
check(K.contorno_do_alvo(tela_, mp) == (0, 3), f"contorno escuro: alvo no tile 0,+3 ({K.contorno_do_alvo(tela_, mp)})")
vazio = np.full((825, 1125, 3), (30, 40, 50), np.uint8); vazio[300:390, 300:322] = (0, 0, 120)
check(K.contorno_do_alvo(vazio, mp) is None, "só a barra do HUD: nenhum alvo")

# 5) passo do Kite com jogo falso
from app.funcoes.base import Contexto
class H:
    def entre(self, a, b): return a
    def chance(self, p): return False
    def inteiro(self, a, b): return b
    def reacao(self): return 0
class Ent:
    h = H()
    def __init__(self): self.feito = []
    def tecla(self, jogo, t): self.feito.append(t); return True
    def mouse_ocupado(self): return False
ent = Ent(); ctx = Contexto(cfg, queue.Queue(), ent)
kt = K.Kite(ctx); at = A.AutoAtaque(ctx); cb = CB.Cavebot(ctx)
ctx.funcoes = {"kite": kt, "ataque": at, "cavebot": cb}
kt.jogo = object(); cfg.definir("kite_bichos", "todos"); kt.preparar()
kt.thread = types.SimpleNamespace(is_alive=lambda: True); kt.parar.clear()
kt.capturar = lambda: np.zeros((10, 10, 3), np.uint8)
kt.jogo = types.SimpleNamespace(capturar=lambda: np.zeros((10, 10, 3), np.uint8))
kt.mapa = object(); kt.t_mapa = time.monotonic()
alvo = [None]; anda = [True]
K.contorno_do_alvo = lambda img, mapa: alvo[0]
K.tem_criatura = lambda img, mapa, dx, dy: False
K.mapa_mexeu = lambda a, b, mapa: anda[0]
kt.passo(); check(not ent.feito and not kt.ocupado(), "sem alvo: não anda nem segura o Cavebot")
alvo[0] = (5, 0); kt.passo(); check(not ent.feito and kt.ocupado(), "alvo longe: fica parado e segura o Cavebot")
alvo[0] = (2, 0); at.alvo_tile = (2, 0)
kt.passo(); check(ent.feito == ["a"], f"alvo a 2 SQM à direita: aperta A ({ent.feito})")
check(at.alvo_tile == (3, 0), "Auto-ataque fica sabendo do passo (loot no tile certo)")
ent.feito.clear(); anda[0] = False; alvo[0] = (0, 1)
kt.passo(); check(ent.feito[0] == "w" and len(ent.feito) == 3 and kt.encurralado,
                  f"parede atrás: tenta os lados, nenhum anda = encurralado ({ent.feito})")
ent.feito.clear(); anda[0] = True
K.tem_criatura = lambda img, mapa, dx, dy: (dx, dy) == (0, -1)
kt.passo(); check(ent.feito and ent.feito[0] != "w", f"bicho no tile de trás: não vai para lá ({ent.feito})")

# 6) Cavebot espera o Kite
cb.parar.clear(); cb.jogo = object(); cb.pontos = [1, 2]; cb.i = 0
cb.capturar = lambda: np.zeros((10, 10, 3), np.uint8); cb.cuidar_vida = lambda img: True
andou = []; cb.andar = lambda img: andou.append(1) or 0.0
kt.ocupado_ate = time.monotonic() + 5; cb.passo(); check(not andou, "Kite andando: Cavebot espera")
kt.ocupado_ate = 0; cb.passo(); check(andou, "Kite livre: Cavebot anda")
kt.thread = types.SimpleNamespace(is_alive=lambda: False); kt.ocupado_ate = time.monotonic() + 5
andou.clear(); cb.passo(); check(andou, "Kite desligado: não segura o Cavebot")

print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
