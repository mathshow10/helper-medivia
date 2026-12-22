r"""Testes offline do Aviso de loot raro (linha "Loot of" colorida no chat). Não aperta nada e não toca som.

Uso (de dentro de auxiliador\):  python ferramentas\teste_loot.py
Usa ferramentas\loot_linha_exemplo.png (print da aba Loot com "a double axe" azul e "a battle
hammer" verde) colada no chat de um quadro da gravação (logs\diagnostico\gravacao\, se existir).
"""
import sys, tempfile, time, wave
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

import cv2
import numpy as np
from app import tela
from app.funcoes import loot as L

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

# 1) nomes das cores
check([L.nivel(n) for n in ("verde", "Azul", "blue", "roxa", "dourado", "xyz")] == [1, 2, 2, 3, 4, None],
      "nomes da raridade (azul/blue/roxa/dourado; desconhecido = None)")

# 2) som
with tempfile.TemporaryDirectory() as d:
    p = L.gerar_moeda(Path(d) / "m.wav", 0.35)
    with wave.open(str(p)) as w:
        dur = w.getnframes() / w.getframerate()
        dados = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    check(0.3 <= dur <= 0.5 and w.getnchannels() == 1, f"som de moeda curto ({dur:.2f} s)")
    pico = int(np.abs(dados).max())
    check(10000 < pico < 12500, f"volume 35% respeitado (pico {pico} de 32767)")

# 3) linhas de exemplo (só a 1ª linha da print)
exemplo = tela.carregar_imagem(RAIZ / "ferramentas" / "loot_linha_exemplo.png")[:21].copy()
exemplo[:3] = 25  # sobra da linha de cima na print
hsv = cv2.cvtColor(exemplo, cv2.COLOR_BGR2HSV)
colorido = (hsv[..., 1] >= 90) & (hsv[..., 2] >= 60)
azul = colorido & (hsv[..., 0] >= 86) & (hsv[..., 0] < 126)
verde = colorido & (hsv[..., 0] >= 35) & (hsv[..., 0] < 86)
texto = exemplo.max(axis=2) > 60

def recolorir(img, mascara, bgr):
    img = img.copy()
    brilho = img.max(axis=2, keepdims=True).astype(np.float32) / 255
    img[mascara] = (brilho * np.array(bgr, np.float32))[mascara].astype(np.uint8)
    return img

cinza = recolorir(exemplo, azul | verde, (220, 220, 220))          # corpo só com comum
so_verde = recolorir(exemplo, azul, (220, 220, 220))                # só o verde
com_azul = exemplo                                                  # azul + verde
laranja_azul = recolorir(exemplo, texto & ~azul & ~verde, (0, 110, 255))  # linha laranja (outra aba) com azul
roxo = recolorir(exemplo, azul, (220, 40, 170))

grav = sorted((RAIZ / "logs" / "diagnostico" / "gravacao").glob("*.png"))
if grav:
    fundo = tela.carregar_imagem(grav[20])
else:  # sem a gravação: um chat de mentira, com os tons medidos na tela de verdade
    fundo = np.full((1009, 1920, 3), 26, np.uint8)   # painéis dos dois lados do chat
    fundo[880:1000, 1500:1505] = 16   # vão entre o chat e a barra de rolagem
X, Y0 = 400, 905   # 1ª linha do chat da gravação

def chat(*linhas_img, extra_direita=False):
    img = fundo.copy()
    img[Y0:Y0 + 5 * L.ALTURA, X:1500] = 25  # mesmo fundo da print
    for i, li in enumerate(linhas_img):
        y = Y0 + i * L.ALTURA
        img[y:y + li.shape[0] - 4, X:X + li.shape[1]] = li[:-4]
    if extra_direita:  # algo azul depois da barra de rolagem (outro painel): não pode contar
        img[Y0:Y0 + 4 * L.ALTURA, 1530:1600] = (230, 120, 20)
    return img

leitor = L.LeitorChat()
check(leitor.linhas(fundo) == [] if grav else True, "gravação (aba Default, texto laranja): nenhuma linha 'Loot of'")
li = leitor.linhas(chat(cinza, so_verde, com_azul, roxo))
check([r for _, r, _ in li] == [0, 1, 2, 3], f"raridade de cada linha: comum, verde, azul, roxo ({[r for _, r, _ in li]})")
li = leitor.linhas(chat(laranja_azul))
check([r for _, r, _ in li] == [2], f"linha toda laranja com item azul: azul, o laranja da linha não conta ({[r for _, r, _ in li]})")
li = leitor.linhas(chat(cinza, extra_direita=True))
check([r for _, r, _ in li] == [0], f"azul fora do chat (depois da barra de rolagem) não conta ({[r for _, r, _ in li]})")

# linha cortada logo depois do "Loot of" (09/12: algo cobria o chat e a função caía com erro do OpenCV)
cortada = chat(cinza)
cortada[Y0:Y0 + L.ALTURA, X + 82:X + 85] = 120   # coluna "cheia" (borda de outra janela) logo depois do "Loot of"
try:
    li = leitor.linhas(cortada)
    check([r for _, r, _ in li] == [0], f"linha cortada depois do 'Loot of': lê como comum, sem erro ({[r for _, r, _ in li]})")
except Exception as e:
    check(False, f"linha cortada depois do 'Loot of' deu erro: {e}")
check(L.contar_cores(np.zeros((17, 0, 3), np.uint8)) == {}, "recorte vazio: nenhuma cor, sem erro")
baixo = np.full((60, 900, 3), 25, np.uint8); baixo[-8:, 40:40 + exemplo.shape[1]] = exemplo[3:11]
try:
    leitor.linhas(baixo); check(True, "linha cortada na borda de baixo da imagem: sem erro")
except Exception as e:
    check(False, f"linha cortada na borda de baixo deu erro: {e}")

# 4) memória: uma vez por corpo
t0 = time.perf_counter()
m = L.MemoriaLoot()
check(m.ver(leitor.linhas(chat(cinza)), 2, 0.0) == (0, 0), "ao ligar: linha que já estava no chat não avisa")
check(m.ver(leitor.linhas(chat(cinza, com_azul)), 2, 0.3) == (1, 2), "linha nova com azul: avisa")
check(m.ver(leitor.linhas(chat(cinza, com_azul)), 2, 0.6) == (0, 0), "mesma tela: não repete")
check(m.ver(leitor.linhas(chat(com_azul)), 2, 0.9) == (0, 0), "o chat rolou (linha subiu): não repete")
check(m.ver(leitor.linhas(chat(com_azul, so_verde)), 2, 1.2) == (1, 0), "corpo novo só com verde e mínimo azul: sem som")
check(m.ver(leitor.linhas(chat(com_azul, so_verde, roxo)), 3, 1.5) == (1, 3), "corpo novo com roxo e mínimo roxo: avisa")
m2 = L.MemoriaLoot(); m2.ver([], 2, 0.0)
check(m2.ver(leitor.linhas(chat(cinza, so_verde, com_azul)), 2, 0.3) == (0, 0),
      "3 linhas aparecem de uma vez (trocou para a aba Loot): não avisa")
check(L.MemoriaLoot().ver([], 2, 0) == (0, 0), "chat sem linhas: nada")
rng = np.random.RandomState(7)
def ruido(img):  # a captura de verdade varia uns tons de um quadro para o outro (medido: até 7)
    return np.clip(img.astype(int) + rng.randint(-7, 8, img.shape), 0, 255).astype(np.uint8)
m3 = L.MemoriaLoot(); m3.ver(leitor.linhas(ruido(chat(cinza, so_verde))), 2, 0.0)
check(m3.ver(leitor.linhas(ruido(chat(cinza, so_verde))), 2, 0.3) == (0, 0), "ruído da captura: as mesmas linhas não viram novas")
check(m3.ver(leitor.linhas(ruido(chat(so_verde, com_azul))), 2, 0.6) == (1, 2), "ruído + chat rolou + azul novo: avisa (só 1 linha nova)")
dt = (time.perf_counter() - t0) / 7
print(f"      leitura do chat: ~{dt * 1000:.0f} ms por olhada")

sys.exit(0 if ok else 1)
