"""Tirar pele (auto-skinning): todo corpo fresco do seu lado leva a faca (`pele_tecla`), uma vez só por corpo.

Leitura:
- Mapa = área dentro da borda preta do game window, 15 x 11 tiles; o personagem fica no tile do
  meio (coluna 7, linha 5). O tamanho do tile sai da largura do mapa: serve em qualquer resolução.
- Corpo fresco = corpo que ainda não teve o loot pego fica "brilhando": uma faixa clara passa por
  cima dele de tempos em tempos. Com o personagem parado, o helper guarda as últimas capturas
  (~1,5 s) e procura, nos 8 tiles em volta, um que mudou bastante de uma captura para a outra
  só clareando/escurecendo (sem trocar de cor): isso é o brilho. Bicho vivo mexendo, magia e
  número de dano trocam a cor dos pixels e não contam. Medido em 08/12 (bees): corpo fresco
  800–1400 px de brilho numa olhada.
- Bicho vivo no tile (a barra de vida dele aparece acima do tile) não conta: não dá pra tirar
  pele com ele em cima, então espera ele sair.
- Personagem andando (o mapa inteiro mexe) ou janela por cima do mapa: joga as capturas fora. Quando
  para, mede quanto andou (qual deslocamento de tiles faz a imagem de antes bater com a de agora) e
  assim lembra em que tile estão os corpos que já levaram a faca.
- Não depende do contorno do alvo, então serve para bicho que morre de 1 hit e para qualquer criatura.
"""
import time
from collections import deque

import cv2
import numpy as np

from .. import tela
from ..config import LOGS
from .base import Funcao, Parada

COLUNAS, LINHAS = 15, 11
SEGURAR_CAVEBOT = 1.0        # s que o Cavebot espera depois de a Pele achar um corpo fresco
MEIO = (7, 5)                 # tile do personagem no mapa
VIZINHOS = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx, dy) != (0, 0)]
DIF_PIXEL = 40                # soma de |diferença| BGR para um pixel contar como "mudou"
MAPA_MEXEU = 0.03             # fração do mapa que mudou entre duas capturas = personagem andando
JANELA_S = 1.5                # segundos de capturas guardadas para achar o brilho
NEUTRO_MIN = 0.7              # fração mínima da mudança que precisa ser "luz" (sem trocar de cor)


# ---------------------------------------------------------------- geometria do mapa
class Mapa:
    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.tw = (x1 - x0) / COLUNAS
        self.th = (y1 - y0) / LINHAS

    def __repr__(self):
        return f"mapa ({self.x0},{self.y0})-({self.x1},{self.y1}), tile {self.tw:.1f}x{self.th:.1f}"

    def tile(self, dx, dy):
        """Retângulo (x0, y0, x1, y1) do tile (dx, dy) em relação ao personagem."""
        c, l = MEIO[0] + dx, MEIO[1] + dy
        return (self.x0 + c * self.tw, self.y0 + l * self.th,
                self.x0 + (c + 1) * self.tw, self.y0 + (l + 1) * self.th)

    def centro(self, dx, dy):
        x0, y0, x1, y1 = self.tile(dx, dy)
        return (x0 + x1) / 2, (y0 + y1) / 2

    def tile_do_ponto(self, x, y):
        c = int((x - self.x0) // self.tw)
        l = int((y - self.y0) // self.th)
        if not (0 <= c < COLUNAS and 0 <= l < LINHAS):
            return None
        return c - MEIO[0], l - MEIO[1]

    def area_corpo(self, dx, dy):
        """Recorte da foto do corpo: o tile e um pouco acima/à esquerda (o desenho passa do tile)."""
        x0, y0, x1, y1 = self.tile(dx, dy)
        return (round(x0 - 0.25 * self.tw), round(y0 - 0.25 * self.th), round(x1), round(y1))

    def areas_personagem(self):
        """Onde o desenho do personagem e o nome com a barra de vida cobrem os tiles vizinhos
        (medido na print de 08/12: o corpo sobe ~meio tile e o nome fica centrado à esquerda)."""
        x0, y0, x1, y1 = self.tile(0, 0)
        tw, th = self.tw, self.th
        return [(x0 - 0.5 * tw, y0 - 0.5 * th, x1 - 0.2 * tw, y1 - 0.15 * th),   # desenho
                (x0 - 0.75 * tw, y0 - 0.95 * th, x0 + 0.5 * tw, y0 - 0.45 * th)]  # nome e barra


def achar_mapa(img):
    """Mapa dentro da borda preta de 1 px do game window, ou None."""
    H, W = img.shape[:2]
    preto = img.max(axis=2) <= 3
    lin, col = preto.sum(axis=1), preto.sum(axis=0)
    ys = [int(y) for y in np.nonzero(lin > W * 0.3)[0]]
    xs = [int(x) for x in np.nonzero(col > H * 0.3)[0]]
    if len(ys) < 2 or len(xs) < 2:
        return None
    # muitas linhas pretas (mapa escuro): fica com as das pontas, que é onde a borda está
    ys = ys[:12] + ys[-12:] if len(ys) > 24 else ys
    xs = xs[:12] + xs[-12:] if len(xs) > 24 else xs
    melhor, area_melhor = None, 0
    for i, top in enumerate(ys):
        for bot in ys[i + 1:]:
            h = bot - top - 1
            if h < H * 0.3:
                continue
            for j, esq in enumerate(xs):
                for dir_ in xs[j + 1:]:
                    w = dir_ - esq - 1
                    if w < W * 0.3 or abs(w / h - COLUNAS / LINHAS) > 0.04 or w * h <= area_melhor:
                        continue
                    # a borda de verdade é preta de ponta a ponta. Um lado pode estar meio coberto: o
                    # client escreve "You deal 1 damage..." em cima da borda de baixo (medido em 09/12,
                    # 19% dela coberta treinando no dummy)
                    lados = sorted((preto[top, esq + 1:dir_].mean(), preto[bot, esq + 1:dir_].mean(),
                                    preto[top + 1:bot, esq].mean(), preto[top + 1:bot, dir_].mean()))
                    # 09/12 caçando: ícones de buff cobrem ~6% da borda de cima e o texto ~23% da de
                    # baixo ao mesmo tempo; os lados continuam inteiros
                    if lados[0] > 0.6 and lados[1] > 0.85 and lados[2] > 0.95:
                        melhor, area_melhor = Mapa(esq + 1, top + 1, dir_, bot), w * h
    return melhor


# ---------------------------------------------------------------- leitura
def _mascara(mapa, area):
    """True onde o recorte `area` NÃO está coberto pelo personagem."""
    x0, y0, x1, y1 = area
    m = np.ones((y1 - y0, x1 - x0), bool)
    for px0, py0, px1, py1 in mapa.areas_personagem():
        a, b = int(max(0, round(px0 - x0))), int(max(0, round(py0 - y0)))
        c, d = int(min(x1 - x0, round(px1 - x0))), int(min(y1 - y0, round(py1 - y0)))
        if a < c and b < d:
            m[b:d, a:c] = False
    return m


def tem_criatura(img, mapa, dx, dy):
    """True se tem criatura viva (ou jogador) no tile: acha a barra de vida dela, um retângulo de
    borda preta pura que o client desenha ~2/3 de tile acima do tile (medido na print de 08/12)."""
    x0, y0, _, _ = mapa.tile(dx, dy)
    tw, th = mapa.tw, mapa.th
    pedaco, _, _ = tela.recorte(img, x0 - 0.8 * tw, y0 - 0.9 * th, x0 + 0.55 * tw, y0 - 0.4 * th)
    if pedaco.size == 0:
        return False
    preto = pedaco.max(axis=2) <= 2
    minimo = 0.55 * tw
    altura = preto.shape[0]
    for r in range(altura - 8):
        linha = np.concatenate(([0], preto[r].astype(np.int8), [0]))
        d = np.diff(linha)
        inicios, fins = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        for i, f in zip(inicios, fins):
            # borda de cima longa + lado esquerdo descendo = barra de vida
            if f - i >= minimo:
                lado = preto[r + 1:r + 9, max(0, i - 3):i + 3].all(axis=0)  # canto é arredondado
                if lado.any():
                    return True
    return False


def area_tile(mapa, dx, dy):
    x0, y0, x1, y1 = mapa.tile(dx, dy)
    return round(x0), round(y0), round(x1), round(y1)


def mudanca(a, b, mapa, dx, dy):
    """Pixels do tile (dx, dy) que mudaram de a para b do jeito do brilho, sem o desenho do personagem.

    O brilho do corpo fresco é uma luz branca passando: o pixel só clareia ou escurece, sem mudar de
    cor (a diferença é parecida nos 3 canais). Bicho mexendo, magia e número de dano trocam a cor.
    Medido em 08/12: brilho 72–100% dos pixels "neutros"; bicho/efeito 7–44%.
    Devolve os pixels neutros, ou 0 se a mudança não parece brilho."""
    area = area_tile(mapa, dx, dy)
    x0, y0, x1, y1 = area
    d = b[y0:y1, x0:x1].astype(np.int16) - a[y0:y1, x0:x1].astype(np.int16)
    mudou = (np.abs(d).sum(axis=2) > DIF_PIXEL) & _mascara(mapa, area)
    n = int(mudou.sum())
    if n == 0:
        return 0
    dm = d[mudou]
    espalho = dm.max(axis=1) - dm.min(axis=1)
    neutro = espalho <= 0.6 * (np.abs(dm.sum(axis=1)) / 3 + 1)
    n_neutro = int(neutro.sum())
    return n_neutro if n_neutro >= NEUTRO_MIN * n else 0


def mapa_mexeu(a, b, mapa):
    """True se o mapa inteiro mudou (personagem andando, janela/tooltip por cima)."""
    pa = a[mapa.y0:mapa.y1:4, mapa.x0:mapa.x1:4].astype(np.int16)
    pb = b[mapa.y0:mapa.y1:4, mapa.x0:mapa.x1:4].astype(np.int16)
    return float((np.abs(pa - pb).sum(axis=2) > DIF_PIXEL).mean()) > MAPA_MEXEU


def _cinza(img, mapa, passo=3):
    p = img[mapa.y0:mapa.y1:passo, mapa.x0:mapa.x1:passo]
    return cv2.cvtColor(np.ascontiguousarray(p), cv2.COLOR_BGR2GRAY).astype(np.float32)


def quanto_andou(antes, depois, mapa, alcance=3):
    """(dx, dy) em tiles que o personagem andou entre duas capturas paradas, ou None se não deu pra saber.

    Andar 1 tile pra direita = o mapa inteiro anda 1 tile pra esquerda na tela. Testa cada
    deslocamento possível e fica com o que faz as duas imagens baterem (sem o meio, onde está você)."""
    passo = 3
    a, b = _cinza(antes, mapa, passo), _cinza(depois, mapa, passo)
    tw, th = mapa.tw / passo, mapa.th / passo
    H, W = b.shape
    meio = np.ones((H, W), bool)
    meio[int((MEIO[1] - 1.5) * th):int((MEIO[1] + 2) * th), int((MEIO[0] - 1.5) * tw):int((MEIO[0] + 2) * tw)] = False
    erros = {}
    for sy in range(-alcance, alcance + 1):
        for sx in range(-alcance, alcance + 1):
            ox, oy = round(sx * tw), round(sy * th)
            # depois[y, x] deveria ser antes[y + oy, x + ox]
            ya, yb = max(0, -oy), min(H, H - oy)
            xa, xb = max(0, -ox), min(W, W - ox)
            if yb - ya < H * 0.4 or xb - xa < W * 0.4:
                continue
            d = np.abs(b[ya:yb, xa:xb] - a[ya + oy:yb + oy, xa + ox:xb + ox])
            m = meio[ya:yb, xa:xb]
            erros[(sx, sy)] = float(d[m].mean())
    if not erros:
        return None
    ordem = sorted(erros.items(), key=lambda e: e[1])
    (melhor, e1), (_, e2) = ordem[0], ordem[1]
    if e1 > 0.7 * e2:  # nenhum deslocamento bate claramente melhor que os outros
        return None
    return melhor


def brilhos(capturas, mapa):
    """{(dx, dy): maior mudança} nos tiles vizinhos, olhando capturas seguidas."""
    res = {}
    for t in VIZINHOS:
        res[t] = max((mudanca(a, b, mapa, *t) for a, b in zip(capturas, capturas[1:])), default=0)
    return res


# ---------------------------------------------------------------- função do painel
class ComMapa:
    """Para as funções que olham o game window: acha a borda dele de vez em quando (ela quase nunca
    muda) e guarda em self.mapa. Antes cada função (Auto-ataque, Kite, Pele, Alarme) tinha a sua cópia."""

    VALIDADE_MAPA = 20.0   # s até procurar a borda de novo
    mapa = None
    t_mapa = 0.0

    def achar_mapa(self, img):
        """O mapa (guardado ou achado agora), ou None se nunca achei."""
        agora = time.monotonic()
        if self.mapa is None or agora - self.t_mapa > self.VALIDADE_MAPA:
            m = achar_mapa(img)
            if m is not None:
                if self.mapa is None or (m.x0, m.y0, m.x1, m.y1) != (self.mapa.x0, self.mapa.y0,
                                                                     self.mapa.x1, self.mapa.y1):
                    self.mapa_mudou(m)
                self.mapa = m
            self.t_mapa = agora
        return self.mapa

    def mapa_mudou(self, mapa):
        """Chamado quando a borda do game window aparece pela 1ª vez ou muda de lugar."""


class Pele(ComMapa, Funcao):
    ocupado_ate = 0.0
    chave = "pele"
    nome = "Tirar pele"
    aba = "cacada"
    descricao = ("Corpo fresco (brilhando, sem loot pego) do seu lado: põe o mouse nele e aperta a hotkey "
                 "de skinning.")
    ajustes = [
        ["Hotkey de tirar pele (mira no corpo)", "pele_tecla"],
        ["~Serve para qualquer bicho. Pare do lado do corpo, não em cima. Com bicho vivo em cima "
         "do corpo, espera ele sair."],
        ["Brilho mínimo do corpo", "pele_brilho", "pixels que mudam (bee: 800–1400)"],
        ["~Cada corpo leva a faca uma vez só, mesmo depois de você andar."],
        ["Lembrar dos corpos que já levaram a faca por", "pele_lembrar", "segundos"],
        ["Olhar a tela a cada", "pele_intervalo", "segundos"],
    ]

    def ocupado(self):
        """True logo depois de achar um corpo fresco ou tirar a pele: o Cavebot espera (andando, o
        corpo sai do lugar antes da faca)."""
        return self.ligada and not self.ctx.pausado.is_set() and time.monotonic() < self.ocupado_ate

    def preparar(self):
        self.ocupado_ate = 0.0
        self.mapa = None
        self.t_mapa = 0.0
        self.capturas = deque()   # (hora, imagem)
        self.pos = (0, 0)         # quanto você andou desde que ligou (em tiles), para lembrar dos corpos
        self.parada = None        # última captura parada antes de começar a andar
        self.feitos = {}          # tile no "mundo" (pos + tile): hora da faca
        self.falhas = 0
        self.ultimo_status = None

    # ----- leitura -----
    def ver(self):
        img = self.capturar()
        if img is None:
            return None
        if self.achar_mapa(img) is None:
            self.status("não achei o mapa do jogo (borda preta do game window)  ·  esperando", "aviso")
            return None
        return img

    def mapa_mudou(self, mapa):
        self.log(f"{mapa}")
        self.capturas.clear()

    def guardar(self, img):
        agora = time.monotonic()
        if self.capturas and (img.shape != self.capturas[-1][1].shape or
                              mapa_mexeu(self.capturas[-1][1], img, self.mapa)):
            # andando (ou algo por cima do mapa): guarda a última imagem parada para medir o passo
            if self.parada is None:
                self.parada = self.capturas[-1][1]
            self.capturas.clear()
        elif self.capturas and self.parada is not None:
            # parou de novo: quanto andou? assim os corpos já feitos continuam marcados
            andou = quanto_andou(self.parada, img, self.mapa)
            self.parada = None
            if andou is None:
                self.log("não consegui medir quanto você andou; posso repetir a faca em algum corpo", "aviso")
                self.feitos.clear()
            elif andou != (0, 0):
                self.pos = (self.pos[0] + andou[0], self.pos[1] + andou[1])
        self.capturas.append((agora, img))
        while self.capturas and agora - self.capturas[0][0] > JANELA_S:
            self.capturas.popleft()

    def recorte(self, img, t):
        x0, y0, x1, y1 = area_tile(self.mapa, *t)
        return img[y0:y1, x0:x1].copy()

    def no_mundo(self, t):
        return self.pos[0] + t[0], self.pos[1] + t[1]

    def bloqueado(self, t):
        """Corpo que já levou a faca (ele continua brilhando depois da pele): nunca repete."""
        agora = time.monotonic()
        self.feitos = {k: v for k, v in self.feitos.items() if agora - v < self.cfg["pele_lembrar"]}
        return self.no_mundo(t) in self.feitos

    def achar_corpo(self):
        """Tile vizinho com corpo fresco (o que mais brilhou), ou None."""
        if len(self.capturas) < 3:
            return None
        imgs = [c[1] for c in self.capturas]
        ultima = imgs[-1]
        brilho = brilhos(imgs, self.mapa)
        minimo = self.cfg["pele_brilho"]
        for t, v in sorted(brilho.items(), key=lambda e: -e[1]):
            if v < minimo:
                break
            if tem_criatura(ultima, self.mapa, *t):
                continue  # bicho vivo em cima: não dá pra tirar pele agora
            if self.bloqueado(t):
                continue
            return t
        return None

    # ----- ação -----
    def tirar_pele(self, t):
        """Mouse no corpo + tecla de tirar pele."""
        x0, y0, x1, y1 = self.mapa.tile(*t)
        raio = max(2, int(self.mapa.tw * 0.15))
        if not self.esperar(self.h.entre(0.04, 0.12)):
            return False
        self.status(f"tirando pele do corpo no tile {t[0]:+d},{t[1]:+d}", "aviso")
        ok = self.ctx.entrada.tecla_no_ponto(self.jogo, (x0 + x1) / 2, (y0 + y1) / 2,
                                             self.cfg["pele_tecla"], raio=raio)
        if not ok:
            return False
        self.somar("faca em corpo")
        # o corpo continua brilhando até o loot ser pego: marca para nunca repetir nele
        self.feitos[self.no_mundo(t)] = time.monotonic()
        self.log(f"faca no corpo do tile {t[0]:+d},{t[1]:+d}", "ok")
        return True

    def passo(self):
        img = self.ver()
        if img is None:
            self.capturas.clear()
            return 2.0
        self.guardar(img)
        t = self.achar_corpo()
        if t is not None:
            self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
        if t is not None and not self.ctx.entrada.mouse_ocupado() and not self.ctx.pausado.is_set():
            if self.tirar_pele(t):
                self.falhas = 0
                return self.h.entre(0.15, 0.3)
            self.falhas += 1
            if self.falhas >= self.cfg["max_tentativas"] * 2:
                raise Parada("não consegui mexer no jogo para tirar a pele (foco/mouse). Tente de novo.")
        texto = "olhando os tiles em volta" if len(self.capturas) >= 3 else "parado? juntando capturas"
        if texto != self.ultimo_status:
            self.ultimo_status = texto
            self.status(texto, "ok")
        return self.cfg["pele_intervalo"]


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    mapa = achar_mapa(img)
    if mapa is None:
        print("não achei o mapa do jogo (borda preta do game window)")
        return
    print(mapa)
    capturas = [img]
    for _ in range(5):
        time.sleep(0.25)
        nova = jogo.capturar()
        if nova is not None:
            capturas.append(nova)
    brilho = brilhos(capturas, mapa)
    vivos = [t for t in VIZINHOS if tem_criatura(capturas[-1], mapa, *t)]
    print("brilho nos tiles em volta (px que mudaram):",
          {f"{t[0]:+d},{t[1]:+d}": v for t, v in brilho.items() if v})
    print(f"bicho vivo do lado (barra de vida): {vivos or 'nenhum'}")
    marcada = capturas[-1].copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            x0, y0, x1, y1 = area_tile(mapa, dx, dy)
            cv2.rectangle(marcada, (x0, y0), (x1, y1), (0, 255, 255) if (dx, dy) != (0, 0) else (255, 255, 0), 1)
    pasta = LOGS / "diagnostico"
    pasta.mkdir(parents=True, exist_ok=True)
    tela.salvar_imagem(pasta / "pele_teste.png", marcada)
    print(f"grade salva em {pasta / 'pele_teste.png'}")
