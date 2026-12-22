r"""Testes offline do Alarme de GM e PK. Não aperta nada e não toca som.

Uso (de dentro de auxiliador\):  python ferramentas\teste_alarme.py
Cola as skulls do client (recursos\skulls\) num quadro da gravação (logs\diagnostico\gravacao\, se
existir; senão numa tela de mentira) e confere onde o alarme acha e onde não acha.
"""
import json, queue, sys, tempfile, time, wave
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

import cv2
import numpy as np

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C, tela
from app.funcoes import FUNCOES, alarme as A
from app.funcoes.base import Contexto
from app.funcoes.pele import achar_mapa

# 1) textos
check(A.cores_da_lista("branca, Vermelha; black, xyz") == ["branca", "vermelha", "preta"],
      "lista de skulls (aceita inglês, ignora o que não conhece)")
check(A.cores_da_lista("-") == [], "'-' = nenhuma skull")
pref = A.prefixos_gm("GM, CM, God")
for nome, esperado in [("GM Fulano", True), ("[GM] Fulano", True), ("cm Beltrano", True), ("God Zeus", True),
                       ("» GM Fulano", True), ("Dwarf Guard", False), ("Goblin", False), ("Godzilla", False),
                       ("Gmork", False), ("", False)]:
    check(A.eh_gm(nome, pref) == esperado, f"GM? '{nome}' -> {esperado}")
check(A.eh_gm("Sir Fulano", ["Sir Fulano"]), "nome inteiro na lista também vale")

# 2) estrutura e config
check(A.Alarme in FUNCOES and A.Alarme.aba == "cacada", "na lista, aba Caçada")
chaves = {c for linha in A.Alarme.ajustes for c in linha if c in C.ESQUEMA}
check({"alarme_skulls", "alarme_gm", "alarme_gm_nomes", "alarme_volume", "alarme_repetir", "alarme_intervalo"} <= chaves,
      "cartão tem todas as chaves do alarme")
check("verde" not in A.cores_da_lista(C.ESQUEMA["alarme_skulls"][0]), "padrão não avisa de skull verde (party)")

# 3) som
with tempfile.TemporaryDirectory() as d:
    p = A.gerar_sirene(Path(d) / "s.wav", 0.7)
    with wave.open(str(p)) as w:
        dur = w.getnframes() / w.getframerate()
        dados = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    check(1.0 <= dur <= 2.0 and w.getnchannels() == 1, f"sirene de ~1,6 s ({dur:.2f} s)")
    pico = int(np.abs(dados).max())
    check(21000 < pico < 24000, f"volume 70% respeitado (pico {pico} de 32767)")

# 4) achar skull na tela
grav = sorted((RAIZ / "logs" / "diagnostico" / "gravacao").glob("*.png"))
if grav:
    fundo = tela.carregar_imagem(grav[10])
else:  # tela de mentira: game window com borda preta e chão marrom
    fundo = np.full((1009, 1920, 3), 40, np.uint8)
    fundo[47:872, 397:1523] = (30, 50, 70)
    fundo[46, 396:1524] = 0; fundo[872, 396:1524] = 0; fundo[46:873, 396] = 0; fundo[46:873, 1523] = 0
mapa = achar_mapa(fundo)
check(mapa is not None, "achou o game window")
coberto = fundo.copy(); coberto[870:875, 810:1110] = (200, 200, 200)  # texto em cima da borda de baixo
m2 = achar_mapa(coberto)
check(m2 is not None and (m2.x0, m2.y0, m2.x1, m2.y1) == (mapa.x0, mapa.y0, mapa.x1, mapa.y1),
      "acha o game window com texto do client em cima da borda de baixo")

def colar(img, cor, x, y):
    """Desenha a skull como o client: PNG com transparência por cima do que tiver."""
    dados = np.fromfile(str(A.PASTA_SKULLS / f"{A.ARQUIVOS[cor]}.png"), np.uint8)
    s = cv2.imdecode(dados, cv2.IMREAD_UNCHANGED).astype(np.float32)
    a = s[..., 3:] / 255
    pedaco = img[y:y + 11, x:x + 11].astype(np.float32)
    img[y:y + 11, x:x + 11] = (s[..., :3] * a + pedaco * (1 - a)).round().astype(np.uint8)
    return img

todas = A.AchaSkull(A.CORES)
padrao = A.AchaSkull(A.cores_da_lista(C.ESQUEMA["alarme_skulls"][0]))
area_gw = (mapa.x0, mapa.y0, mapa.x1, mapa.y1)
proprio = [A.area_propria(mapa)]

t0 = time.perf_counter()
check(padrao.procurar(fundo, area_gw, proprio) == [], "quadro sem PK: nenhuma skull no game window")
dt = time.perf_counter() - t0
if grav:
    falsos = sum(len(padrao.procurar(tela.carregar_imagem(g), area_gw, proprio)) for g in grav[::3])
    check(falsos == 0, f"gravação inteira (caçada de verdade, sem PK): nenhum alarme falso ({falsos})")

x1, y1 = mapa.tile(2, -2)[:2]
img = colar(fundo.copy(), "vermelha", int(x1 + 20), int(y1 - 12))
sk = padrao.procurar(img, area_gw, proprio)
check([c for c, _, _ in sk] == ["vermelha"], f"skull vermelha acima de um player no game window ({sk})")
for cor in ("branca", "amarela", "laranja", "preta"):
    sk = padrao.procurar(colar(fundo.copy(), cor, int(x1 + 20), int(y1 - 12)), area_gw, proprio)
    check([c for c, _, _ in sk] == [cor], f"skull {cor} reconhecida pela cor certa ({sk})")
sk = padrao.procurar(colar(fundo.copy(), "verde", int(x1 + 20), int(y1 - 12)), area_gw, proprio)
check(sk == [], "skull verde (party) não avisa no padrão")
xp, yp = mapa.tile(0, 0)[:2]
sk = padrao.procurar(colar(fundo.copy(), "branca", int(xp + 0.3 * mapa.tw), int(yp - 0.75 * mapa.th)), area_gw, proprio)
check(sk == [], f"a sua própria skull (acima do seu personagem) não conta ({sk})")

# Battlelist: o botão de filtro com a skull vermelha não pode contar; uma skull na lista conta
from app.funcoes.ataque import Battlelist
pos, _ = Battlelist().loc.buscar(fundo)
if pos is not None:
    tx, ty = pos
    area_bl = Battlelist().area(fundo, pos)
    toda = (tx - 40, ty - 10, tx + 200, ty + 300)
    check(any(c == "vermelha" for c, _, _ in padrao.procurar(fundo, toda)),
          "(conferência) o botão de filtro da Battlelist tem mesmo uma skull vermelha")
    check(padrao.procurar(fundo, area_bl) == [], "botão de filtro da Battlelist fica de fora")
    img = colar(fundo.copy(), "preta", tx + 2, ty + 70)
    sk = padrao.procurar(img, area_bl)
    check([c for c, _, _ in sk] == ["preta"], f"skull preta numa linha da Battlelist ({sk})")
    rec = A.nomes_da_battlelist(fundo, area_bl)
    check(rec is not None and rec.shape[1] >= 140, "recorte dos nomes da Battlelist (para o OCR do GM)")
print(f"      procurar skulls no game window: ~{dt * 1000:.0f} ms por olhada")

# 5) função com jogo falso
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text(json.dumps({}), encoding="utf-8")
cfg = C.Config(tmp)
cfg.definir("alarme_volume", 50); cfg.definir("alarme_repetir", 10)

class H:
    def entre(self, a, b): return a
    def reacao(self): return 0
    def tempo(self, b): return b
    def distracao(self): return 0
class Ent:
    h = H()
    def mouse_ocupado(self): return False

tocados = []
A.tocar = lambda c: tocados.append(c)
A.tela.bip = lambda *a, **k: None
relogio = [1000.0]
A.time.monotonic = lambda: relogio[0]

f = A.Alarme(Contexto(cfg, queue.Queue(), Ent()))
f.jogo = object()
with tempfile.TemporaryDirectory() as d, mock.patch.object(A, "LOGS", Path(d)), \
        mock.patch.object(A.threading, "Thread"):
    f.preparar()
    f.esperar = lambda s: True
    telas = []
    f.capturar = lambda: telas.pop(0)
    com_pk = colar(fundo.copy(), "vermelha", int(x1 + 20), int(y1 - 12))

    telas[:] = [fundo.copy()]; f.passo()
    check(tocados == [] and not f.alerta, "tela sem PK: silêncio")
    telas[:] = [com_pk]; relogio[0] += 0.6; f.passo()
    check(tocados == [], "PK em 1 olhada só: ainda não toca (evita quadro errado)")
    telas[:] = [com_pk]; relogio[0] += 0.6; f.passo()
    check(len(tocados) == 1 and f.alerta and f.stats.get("alarmes") == 1, "PK em 2 olhadas seguidas: toca a sirene")
    telas[:] = [com_pk]; relogio[0] += 5; f.passo()
    check(len(tocados) == 1, "PK continua, 5 s depois: não repete ainda")
    telas[:] = [com_pk]; relogio[0] += 6; f.passo()
    check(len(tocados) == 2 and f.stats.get("alarmes") == 1, "PK continua, passou alarme_repetir (10 s): toca de novo")
    telas[:] = [fundo.copy()]; relogio[0] += 0.6; f.passo()
    check(not f.alerta, "PK sumiu: para")
    f.gm_visto = "GM Fulano"
    telas[:] = [fundo.copy()]; relogio[0] += 0.6; f.passo()
    check(len(tocados) == 3 and f.alerta, "OCR leu um GM na Battlelist: toca na hora")
    cfg.definir("alarme_gm", 0); f.alerta = False
    telas[:] = [fundo.copy()]; relogio[0] += 0.6; f.passo()
    check(len(tocados) == 3 and not f.alerta, "alarme_gm = 0: GM não toca")
    cfg.definir("alarme_volume", 0); cfg.definir("alarme_gm", 1)
    telas[:] = [com_pk, com_pk]; relogio[0] += 0.6; f.passo(); relogio[0] += 0.6; f.passo()
    check(len(tocados) == 3 and f.alerta, "volume 0: não toca, mas registra")

sys.exit(0 if ok else 1)
