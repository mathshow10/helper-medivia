"""Nomes dos bichos na Battlelist e escolha do alvo (prioridade, lista de ignorar, segurar alvo).

O OCR do Windows leva ~0,4 s por chamada e erra bastante a letra pequena da Battlelist ("Duvarf
Guard", "Guard"...). Por isso:
- cada nome é guardado pelo desenho (máscara das letras, igual para o nome vermelho e o cinza):
  o mesmo bicho aparece de novo e o nome já está pronto, sem OCR;
- o OCR roda numa linha própria, com algumas versões da imagem, e não atrasa a luta;
- as leituras não precisam sair perfeitas: só são comparadas com os nomes que você escreveu nas
  listas (prioridade/ignorar) e ganha o nome mais parecido, se for parecido o bastante.

Medido em 08/12 (tela 1920x1080): nome com ~10 px de altura, começa ~29 px à esquerda do x que a
Battlelist devolve; fundo cinza 26; nome vermelho (alvo) 255 no vermelho, nome cinza ~136.
"""
import queue
import threading

import cv2
import numpy as np

from .. import tela
from .task import normalizar, parecido

NOME_CAIXA = (-30, -10, 115, 5)     # recorte do nome em relação ao (x, y) da Battlelist
NOME_MIN_PX = 40                    # menos que isso de letra: não é um nome
DIFERENCA_MAX = 0.12                # fração de pixels de letra que pode mudar e ainda ser o mesmo nome
NOTA_MIN = 0.7                      # semelhança mínima entre leitura do OCR e nome da lista
NOTA_FOLGA = 0.08                   # o nome escolhido tem que ganhar do 2º por essa folga
NOTA_IGNORAR = 0.55                 # lista de nunca atacar: na dúvida, conta como dela (falha fechado)
FALHAS_OCR = 3                      # OCR sem leitura tantas vezes: guarda "sem leitura" (para de tentar)
VERSOES = ((2, cv2.INTER_LINEAR), (6, cv2.INTER_CUBIC), (8, cv2.INTER_NEAREST), (4, cv2.INTER_NEAREST))


def lista_nomes(texto):
    """'Dwarf Guard, rat; cave rat' -> ['dwarf guard', 'rat', 'cave rat']."""
    return [n for n in (normalizar(p) for p in texto.replace(";", ",").split(",")) if n]


def nome_cinza(img, x, y):
    """Recorte do nome em tons de cinza 0-255 (letra clara, fundo 0), igual para nome vermelho ou
    cinza, ou None se não tem letra ali."""
    dx0, dy0, dx1, dy1 = NOME_CAIXA
    pedaco, _, _ = tela.recorte(img, x + dx0, y + dy0, x + dx1, y + dy1)
    if pedaco.size == 0 or pedaco.shape[0] != dy1 - dy0 or pedaco.shape[1] != dx1 - dx0:
        return None
    m = pedaco.max(axis=2).astype(np.float32)
    fundo = float(np.median(m))
    pico = float(m.max())
    if pico - fundo < 40:
        return None
    g = np.clip((m - fundo) / (pico - fundo) * 255, 0, 255).astype(np.uint8)
    if int((g > 127).sum()) < NOME_MIN_PX:
        return None
    return g


def mesmo_desenho(a, b):
    """True se as duas máscaras de letra são do mesmo nome (com folga para ruído da captura)."""
    if a is None or b is None or a.shape != b.shape:
        return False
    return int((a ^ b).sum()) <= DIFERENCA_MAX * max(int(a.sum()), int(b.sum()))


def ocr_nome(cinza):
    """Lista de leituras do nome (uma por versão da imagem). Usa o OCR do Windows."""
    from .. import ocr_windows
    leituras = []
    for escala, modo in VERSOES:
        h = cv2.resize(cinza, None, fx=escala, fy=escala, interpolation=modo)
        h = cv2.copyMakeBorder(255 - h, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
        try:
            t = ocr_windows.ler(cv2.cvtColor(h, cv2.COLOR_GRAY2BGR), pronta=True)
        except Exception:
            continue
        t = normalizar(t.replace("\n", " "))
        if t:
            leituras.append(t)
    return leituras


def quase(leituras, nomes, nota=NOTA_IGNORAR):
    """O nome da lista mais parecido com as leituras, com uma nota mais baixa que qual_nome (para
    a lista de nunca atacar: melhor ignorar um bicho a mais do que atacar um da lista)."""
    if not leituras or not nomes:
        return None
    nota_max, nome = max((max(parecido(l, n) for l in leituras), n) for n in nomes)
    return nome if nota_max >= nota else None


def qual_nome(leituras, nomes):
    """O nome da lista que as leituras do OCR mais parecem, ou None se nenhum bate de verdade."""
    if not leituras or not nomes:
        return None
    notas = sorted(((max(parecido(l, n) for l in leituras), n) for n in nomes), reverse=True)
    melhor, nome = notas[0]
    if melhor < NOTA_MIN:
        return None
    if len(notas) > 1 and melhor - notas[1][0] < NOTA_FOLGA:
        return None
    return nome


_trava_comp = threading.Lock()


def compartilhado(ctx):
    """O leitor de nomes da Battlelist único do helper (Auto-ataque, Kite e task usam o mesmo: cada
    nome é lido uma vez só pelo OCR, não uma vez por função)."""
    with _trava_comp:
        nb = getattr(ctx, "nomes_battle", None)
        if nb is None:
            nb = ctx.nomes_battle = NomesBattle()
    return nb


def melhor_leitura(leituras):
    """A leitura do OCR que mais parece com as outras (cada versão da imagem erra letras
    diferentes); '' se não tem."""
    if not leituras:
        return ""
    return max(leituras, key=lambda l: sum(parecido(l, o) for o in leituras))


class NomesBattle:
    """Guarda as leituras de cada nome já visto e lê os novos numa linha à parte."""

    def __init__(self, ocr=ocr_nome):
        self.ocr = ocr
        self.vistos = []          # [(máscara, leituras)]
        self.fila = queue.Queue()
        self.pendentes = []       # máscaras na fila
        self.falhas = []          # [(máscara, vezes)] de nomes que o OCR não conseguiu ler
        self.trava = threading.Lock()
        self.parar = threading.Event()
        self.linha = None

    def leituras(self, img, x, y, ler=True):
        """(máscara, leituras) do nome na linha (x, y) da Battlelist. leituras = None enquanto o OCR
        não terminou (já pedido); máscara None se não deu para recortar o nome. ler=False: só a
        máscara (não pede OCR)."""
        g = nome_cinza(img, x, y)
        if g is None:
            return None, None
        m = g > 127
        if not ler:
            return m, None
        with self.trava:
            for mm, lei in self.vistos:
                if mesmo_desenho(m, mm):
                    return m, lei
            if not any(mesmo_desenho(m, p) for p in self.pendentes):
                self.pendentes.append(m)
                self.fila.put((m, g))
                self._ligar_linha()
        return m, None

    def _ligar_linha(self):
        if self.linha is None or not self.linha.is_alive():
            self.parar.clear()
            self.linha = threading.Thread(target=self._laco, name="nomes_battle", daemon=True)
            self.linha.start()

    def _laco(self):
        while not self.parar.is_set():
            try:
                m, g = self.fila.get(timeout=5)
            except queue.Empty:
                return
            try:
                lei = self.ocr(g)
            except Exception:
                lei = []
            with self.trava:
                self.pendentes = [p for p in self.pendentes if p is not m]
                if not lei:
                    # sem leitura (OCR falhou): tenta de novo na próxima vez que o nome aparecer;
                    # só depois de FALHAS_OCR vezes guarda "sem leitura" (o Auto-ataque trata como
                    # desconhecido e, com lista de nunca atacar, não ataca)
                    k = next((i for i, (mm, _) in enumerate(self.falhas) if mesmo_desenho(m, mm)), None)
                    vezes = (self.falhas[k][1] if k is not None else 0) + 1
                    if k is not None:
                        del self.falhas[k]
                    if vezes < FALHAS_OCR:
                        self.falhas.append((m, vezes))
                        self.falhas = self.falhas[-50:]
                        continue
                self.vistos.append((m, lei))
                if len(self.vistos) > 200:
                    del self.vistos[:50]

    def fechar(self):
        self.parar.set()


def escolher(linhas, prioridade, ignorar, so_lista=False):
    """Ordena as linhas da Battlelist para atacar.

    linhas: lista de dicts com 'nome' (da lista ou None), 'lido' (False = OCR ainda não terminou) e
    'player' (True = tem skull: nunca atacar). so_lista=True (alvo específico): só os nomes da
    prioridade são atacados (players sem skull e qualquer outro nome ficam de fora); nome que o OCR
    ainda não leu também fica de fora até ser lido (falha fechado: nunca ataca o tipo errado).
    Devolve (validas, ignoradas): validas na ordem de preferência (prioridade da lista, depois a ordem
    da Battlelist). Bicho fora da prioridade fica depois dos que estão nela."""
    so_lista = so_lista and bool(prioridade)
    validas, ignoradas = [], []
    for i, ln in enumerate(linhas):
        # com lista de nunca atacar, nome que não deu para ler (incerto) também não é atacado
        if (ln.get("player") or (ln["nome"] is not None and ln["nome"] in ignorar)
                or ((ignorar or so_lista) and ln.get("incerto"))
                or (so_lista and ln["nome"] not in prioridade)):
            ignoradas.append(ln)
            continue
        validas.append((rank(ln, prioridade), i, ln))
    validas.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in validas], ignoradas


def rank(ln, prioridade):
    """Posição do bicho na lista de prioridade (0 = o primeiro); fora dela = depois de todos."""
    return prioridade.index(ln["nome"]) if ln["nome"] in prioridade else len(prioridade)
