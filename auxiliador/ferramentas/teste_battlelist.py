r"""Testes offline da Battlelist: tamanho da lista, players com skull e "só atacar os da lista".

Usa ferramentas\battlelist_exemplo.png (print de 08/12: 2 Reinforced Dummy, 3 players sem skull).
Uso (de dentro de auxiliador\):  python ferramentas\teste_battlelist.py
"""
import sys
from pathlib import Path
RAIZ = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import cv2
import numpy as np
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app.funcoes import alarme as AL, alvos as AV, ataque as A

img = cv2.imread(str(RAIZ / "ferramentas" / "battlelist_exemplo.png"))
check(img is not None, "print de exemplo da Battlelist")
bl = A.Battlelist()
pos, _ = bl.loc.buscar(img)
check(pos == (40, 20), f"acha o título ({pos})")
tx, ty = pos
area = bl.area(img, pos)
check(area[1] == ty + A.BL_TOPO and area[3] == ty + 273,
      f"lista vai dos filtros até o painel de baixo (Bag), não um tamanho fixo ({area})")
b = bl.bichos(img)
check(len(b) == 5 and [x[2] for x in b] == [False, True, False, False, False], f"5 linhas, a 2ª marcada ({b})")

# painel mais alto: sem outro painel embaixo, olha até o fim da tela
alto = img.copy(); alto[ty + 260:] = alto[ty + 200]
check(A.fim_da_lista(alto, tx, ty) == min(alto.shape[0], ty + A.BL_ALTURA_MAX), "sem painel embaixo: até o fim")

# skull do lado do nome = player
check(bl.com_skull(img, b) == set(), "sem skull: nenhum player marcado")
def colar(im, cor, x, y):
    dados = np.fromfile(str(AL.PASTA_SKULLS / f"{AL.ARQUIVOS[cor]}.png"), np.uint8)
    s = cv2.imdecode(dados, cv2.IMREAD_UNCHANGED).astype(np.float32)
    a = s[..., 3:] / 255
    p = im[y:y + 11, x:x + 11].astype(np.float32)
    im[y:y + 11, x:x + 11] = (s[..., :3] * a + p * (1 - a)).round().astype(np.uint8)
    return im
com = colar(img.copy(), "branca", tx + 2, b[3][1] - 10)
check(bl.com_skull(com, b) == {3}, f"skull branca na 4ª linha: só ela é player ({bl.com_skull(com, b)})")
com = colar(img.copy(), "verde", tx + 2, b[0][1] - 10)
check(bl.com_skull(com, b) == {0}, "skull verde (party) também: nunca atacar")

# escolher
def ln(nome, player=False, lido=True, incerto=False, alvo=False):
    return {"nome": nome, "player": player, "lido": lido, "incerto": incerto, "alvo": alvo}
linhas = [ln("rotworm"), ln(None, player=True), ln(None), ln("dwarf guard")]
v, ig = AV.escolher(linhas, ["dwarf guard"], [])
check(linhas[1] in ig and linhas[1] not in v, "player com skull vai para as ignoradas")
check(v[0] is linhas[3] and linhas[2] in v, "sem 'só a lista': ataca qualquer bicho, prioridade primeiro")
v, ig = AV.escolher(linhas, ["dwarf guard"], [], so_lista=True)
check(v == [linhas[3]], f"'só a lista': só o dwarf guard ({[x['nome'] for x in v]})")
v, _ = AV.escolher([ln(None, lido=False), ln("dwarf guard")], ["dwarf guard"], [], so_lista=True)
check(len(v) == 1 and v[0]["nome"] == "dwarf guard", "'só a lista': nome ainda no OCR não é atacado (falha fechado)")
v, _ = AV.escolher([ln(None, incerto=True)], ["dwarf guard"], [], so_lista=True)
check(v == [], "'só a lista': nome que não deu para ler não é atacado")
v, _ = AV.escolher([ln(None)], [], [], so_lista=True)
check(len(v) == 1, "'só a lista' sem lista: vale como desligado")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
