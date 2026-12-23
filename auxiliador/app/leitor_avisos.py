"""Leituras dos Alarmes (funcoes/avisos.py): abas do console, linhas de dano e player na Battlelist.
Só lê a imagem; não aperta nada.

Medido em 23/12 nas capturas de logs/diagnostico (1920x1009, escala 100%):
- Barra de abas do console: o "visto" verde (10x9 px, em 408,890) fica na ponta esquerda dela em
  todas as capturas; o outro verde parecido nos painéis da esquerda é 12x12.
- Texto de aba com mensagem não lida é LARANJA (BGR ~63,129,175); aba lida é cinza (~175,175,165).
  Aba de conversa privada tem o nome da pessoa (vista nas capturas, mas nunca laranja ali: o
  "privada não lida" NÃO foi confirmado com captura real).
- Linha de dano RECEBIDO: nenhuma captura tem. A regra usa o formato do jogo ("You lose N
  hitpoints due to an attack by X"); as capturas só confirmam o de dano causado ("You deal N
  damage to a dwarf guard."), com artigo "a/an" antes do bicho. NÃO confirmada.
- Player na Battlelist: a linha de player é desenhada igual à de bicho. O que dá para medir é a
  skull e o NOME: nome que não parece com nenhuma criatura do bestiário = player.

Nada do que é lido aqui (nomes, mensagens) pode ir para o registro.
"""
import json
import queue
import re
import threading

import cv2
import numpy as np

from .config import RECURSOS
from .funcoes.task import normalizar, parecido

BESTIARIO = RECURSOS.parent.parent / "docs" / "wiki" / "data" / "creatures_clean.json"
# na Battlelist e fora do bestiário (bonecos de treino)
CRIATURAS_EXTRAS = ("dummy target", "reinforced dummy target", "training monk")
NOTA_CRIATURA = 0.8      # leitura tão parecida com uma criatura = bicho (medido: bicho 0,88-1,0; player 0,56-0,71)
NOTA_AMIGO = 0.8         # parecido assim com um nome de `aviso_ignorar` = amigo
ABAS_PADRAO = ("default", "server log", "loot", "damage log", "help", "trade", "npc", "party", "guild",
               "console", "loot channel")
NOTA_ABA = 0.75


# ---------------------------------------------------------------- console
def barra_abas(img):
    """(x, y) do centro do "visto" verde na ponta esquerda da barra de abas, ou None."""
    H = img.shape[0]
    y0 = int(H * 0.45)          # o console pode ser alto, mas não passa do meio da tela
    s = img[y0:].astype(np.int16)
    b, g, r = s[..., 0], s[..., 1], s[..., 2]
    verde = ((g > 140) & (r > 80) & (r < 220) & (b < 80) & (g > r)).astype(np.uint8)
    n, _, st, c = cv2.connectedComponentsWithStats(cv2.dilate(verde, np.ones((3, 3), np.uint8)))
    achados = []
    for i in range(1, n):
        w, h = st[i][2], st[i][3]
        if not (9 <= w <= 11 and 8 <= h <= 10):
            continue
        x, y = int(c[i][0]), int(c[i][1]) + y0
        faixa = img[max(0, y - 9):y + 10, x + 20:x + 600]
        if faixa.size == 0:
            continue
        # barra de abas: fundo escuro e neutro, com texto claro em cima
        med = np.median(faixa.reshape(-1, 3), axis=0)
        if med.max() < 90 and med.max() - med.min() < 8 and int((faixa.max(axis=2) > 140).sum()) > 80:
            achados.append((y, x))
    if not achados:
        return None
    y, x = max(achados)        # o de mais embaixo
    return x, y


def _laranja(pedaco):
    p = pedaco.astype(np.int16)
    b, g, r = p[..., 0], p[..., 1], p[..., 2]
    return (r > 120) & (r - b > 60) & (g > 75) & (g < 175) & (r - g > 25)


def mascara_abas(img, barra):
    """Máscara do texto laranja na barra de abas."""
    x, y = barra
    return _laranja(img[max(0, y - 9):y + 10, x + 40:x + 1100])


def grupos(mascara, folga=14):
    """Recortes (preto no branco, ampliados 4x) de cada palavra/aba da máscara."""
    cols = np.flatnonzero(mascara.any(axis=0))
    saida = []
    if cols.size == 0:
        return saida
    ini = ant = cols[0]
    blocos = []
    for c in cols[1:]:
        if c - ant > folga:
            blocos.append((ini, ant + 1))
            ini = c
        ant = c
    blocos.append((ini, ant + 1))
    for a, b in blocos:
        m = mascara[:, a:b]
        if m.sum() < 20 or b - a > 300:
            continue
        p = np.where(m, 0, 255).astype(np.uint8)
        p = cv2.resize(p, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        p = cv2.copyMakeBorder(p, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
        saida.append(cv2.cvtColor(p, cv2.COLOR_GRAY2BGR))
    return saida


def aba_privada(nome):
    """O nome lido de uma aba NÃO é de canal do jogo = conversa privada."""
    n = normalizar(nome.replace("...", " "))
    if len(n) < 3 or "chat" in n:
        return False
    return all(parecido(n, p) < NOTA_ABA for p in ABAS_PADRAO)


def recortes_texto(img, barra):
    """[recorte do console abaixo das abas, recorte da mensagem no pé do game window]."""
    x, y = barra
    H = img.shape[0]
    console = img[y + 13:min(H - 26, y + 260), max(0, x - 10):x + 890]
    pe = img[max(0, y - 36):y - 13, x + 180:x + 940]
    return [console, pe]


def mascara_texto(recorte):
    """Só as letras (claras ou coloridas), para saber se o texto mudou e para o OCR."""
    p = recorte.astype(np.int16)
    return (p.max(axis=2) > 150)


def preparar_texto(mascara):
    """Preto no branco, 2x (o OCR do Windows não aceita imagem com mais de 2600 px)."""
    p = np.where(mascara, 0, 255).astype(np.uint8)
    p = cv2.resize(p, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    p = cv2.copyMakeBorder(p, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(p, cv2.COLOR_GRAY2BGR)


def mudou(a, b, pixels=12):
    if a is None or b is None or a.shape != b.shape:
        return a is not b
    return int((a ^ b).sum()) > pixels


# ---------------------------------------------------------------- dano recebido
_DANO = re.compile(
    r"[yv]ou\s+(?:lose|lost|lase|iose)\s+[\dOoIl]+\s+(?:hit\s*points?|health)\s+(?:due\s+to|by|from)\s+"
    r"(?:an?\s+)?attack\s+(?:by|from)\s+(?P<quem>.+)", re.I)
_HORA = re.compile(r"^\s*(\d{1,2})\s*[:.]\s*(\d{2})")


def ataques_no_texto(texto, criaturas):
    """[(hora, atacante)] das linhas de dano em que o atacante é player (sem artigo e fora do
    bestiário). Sem bestiário carregado, vale só a regra do artigo."""
    saida = []
    for linha in (texto or "").splitlines():
        m = _DANO.search(linha)
        if not m:
            continue
        quem = m.group("quem").strip().rstrip(" .!,'\"")
        if re.match(r"(a|an)\s+\S", quem, re.I):
            continue
        nome = normalizar(quem)
        if len(nome) < 3 or (criaturas and eh_criatura([nome], criaturas)):
            continue
        h = _HORA.match(linha)
        saida.append((f"{h.group(1)}{h.group(2)}" if h else "", nome))
    return saida


# ---------------------------------------------------------------- player
class Criaturas(set):
    """Nomes do bestiário, com a resposta de eh_criatura() guardada por nome lido: comparar um nome de
    player com a lista toda leva ~10 ms, e a mesma linha é olhada várias vezes por segundo."""
    CACHE_MAX = 2000

    def __init__(self, nomes=()):
        super().__init__(nomes)
        self.cache = {}


def carregar_criaturas(caminho=None):
    """Nomes das criaturas do bestiário (normalizados) ou set() se o arquivo não existe (a pasta
    docs/ não vai para o GitHub)."""
    try:
        dados = json.loads((caminho or BESTIARIO).read_text(encoding="utf-8"))
        nomes = {normalizar(str(c.get("name", ""))) for c in dados}
    except (OSError, ValueError, AttributeError):
        return set()
    nomes.discard("")
    return Criaturas(nomes | set(CRIATURAS_EXTRAS)) if nomes else set()


def eh_criatura(leituras, criaturas):
    """True se alguma leitura do nome parece com uma criatura (inclui nome cortado com "..." e
    prefixo tipo "elite")."""
    cache = getattr(criaturas, "cache", None)
    for lida in leituras:
        r = cache.get(lida) if cache is not None else None
        if r is None:
            r = _parece_criatura(lida, criaturas)
            if cache is not None:
                if len(cache) >= criaturas.CACHE_MAX:
                    cache.clear()
                cache[lida] = r
        if r:
            return True
    return False


def _parece_criatura(lida, criaturas):
    cortado = "..." in lida or "…" in lida
    n = normalizar(lida)
    if not n:
        return False
    if n in criaturas:
        return True
    palavras = n.split()
    for c in criaturas:
        if parecido(n, c) >= NOTA_CRIATURA:
            return True
        if (cortado or len(n) >= 15) and len(c) > len(n) - 2 and parecido(n, c[:len(n)]) >= 0.85:
            return True
        if len(palavras) > 1 and len(c) >= 4 and n.endswith(" " + c):
            return True
    return False


def eh_amigo(leituras, amigos):
    return any(parecido(l, a) >= NOTA_AMIGO for l in leituras for a in amigos)


def linha_e_player(leituras, skull, criaturas, amigos):
    """Uma linha da Battlelist é de player que deve tocar? True/False, ou None = não sei (nome
    ainda não lido)."""
    if leituras and eh_amigo(leituras, amigos):
        return False
    if skull:
        return None if (leituras is None and amigos) else True
    if leituras is None:
        return None
    if not criaturas or max((len(normalizar(l)) for l in leituras), default=0) < 3:
        return False            # sem bestiário ou leitura ruim: nunca vira alarme
    return not eh_criatura(leituras, criaturas)


# ---------------------------------------------------------------- OCR em linha própria
class LinhaOCR:
    """Uma thread que lê as imagens pedidas (o OCR demora). pedir(chave, imagens) e depois
    pegar() -> (chave, [textos]) das que ficaram prontas. Pedido novo da mesma chave substitui o
    que ainda está esperando."""

    def __init__(self, ocr=None, avisar=None):
        self.ocr = ocr
        self.avisar = avisar            # função(texto do erro)
        self.fila = queue.Queue()
        self.ultimos = {}
        self.prontos = queue.Queue()
        self.parar = threading.Event()
        self.linha = None
        self.trava = threading.Lock()   # pedir e processar mexem em `ultimos` ao mesmo tempo

    def pedir(self, chave, imagens):
        with self.trava:
            novo = chave not in self.ultimos
            self.ultimos[chave] = imagens
        if novo:
            self.fila.put(chave)
        if self.linha is None or not self.linha.is_alive():
            self.parar.clear()
            self.linha = threading.Thread(target=self._laco, name="avisos_ocr", daemon=True)
            self.linha.start()

    def processar(self, chave):
        with self.trava:
            imagens = self.ultimos.pop(chave, None)
        if imagens is None:
            return
        try:
            ler = self.ocr
            if ler is None:
                from . import ocr_windows
                ler = lambda i: ocr_windows.ler(i, linhas=True, pronta=True)
            self.prontos.put((chave, [ler(i) for i in imagens]))
        except Exception as e:
            if self.avisar:
                self.avisar(type(e).__name__)

    def _laco(self):
        while not self.parar.is_set():
            try:
                chave = self.fila.get(timeout=1.0)
            except queue.Empty:
                continue
            self.processar(chave)

    def pegar(self):
        saida = []
        while True:
            try:
                saida.append(self.prontos.get_nowait())
            except queue.Empty:
                return saida

    def fechar(self):
        self.parar.set()
        self.ultimos.clear()
