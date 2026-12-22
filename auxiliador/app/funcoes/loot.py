"""Aviso de loot raro: quando aparece uma linha nova "Loot of ..." no chat (aba Loot) com um item
escrito na cor de raridade mínima (padrão azul) ou melhor, toca um som curto de moeda. Uma vez por corpo.

Leitura (print de 08/12 + gravação do console, 1920x1009):
- No chat, cada corpo aberto vira uma linha "17:55 Loot of dwarf guard: a double axe, a battle
  hammer, leather boots, ...". O texto normal é cinza; o nome do item raro vem colorido:
  verde (2, 210, 2 BGR) e azul (200, 135, 2 BGR) medidos. Roxo e laranja/dourado ainda não foram
  vistos: a cor é decidida pelo tom, então qualquer roxo ou laranja forte serve.
- "Loot of" = recursos/loot_ref.png, procurado pelo brilho (canal mais claro), então acha a linha
  em qualquer cor. As linhas têm 17 px de altura; a hora fica ~40 px antes do "Loot of".
- A linha vai até a barra de rolagem do chat (coluna "cheia", diferente do fundo, de cima a baixo).
- A cor da própria linha (cinza na aba Loot; pode ser laranja em outra aba) não conta: é a cor do
  "Loot of". Só conta texto com cor diferente dela.
- Linha nova = desenho da linha (comparado com folga: a captura tem ruído) que não estava na tela nos últimos LEMBRAR s. Ao ligar, as linhas
  que já estão no chat não avisam. Muitas linhas "novas" de uma vez (trocou de aba) também não.
- Limitação: linha muito comprida que quebra em duas: a parte da 2ª linha não é olhada.
"""
import math
import time

import cv2
import numpy as np

from .. import tela
from ..config import LOGS, RECURSOS
from ..som import gravar_wav, tocar
from .base import Funcao

MATCH_LINHA = 0.92
ALTURA = 17              # altura de uma linha do chat
ANTES = 40               # a hora começa ~36 px antes do "Loot of"
LARGURA_MAX = 1400       # no máximo isso de linha depois do "Loot of"
CLARO = 90               # canal mais claro acima disso = pixel de texto
SAT_MIN = 120            # saturação mínima para texto "colorido"
VAL_MIN = 90
PIXELS_MIN = 20          # pixels coloridos para contar uma cor (um nome curto tem ~150)
LEMBRAR = 180.0          # s que uma linha já vista é lembrada
NOVAS_MAX = 2            # mais que isso de linhas novas de uma vez = trocou de aba (não avisa)

RARIDADES = ["comum", "verde", "azul", "roxo", "laranja"]  # do pior para o melhor
NOMES = {"verde": "verde", "azul": "azul", "roxo": "roxo", "laranja": "laranja/dourado"}
SINONIMOS = {"green": "verde", "blue": "azul", "purple": "roxo", "roxa": "roxo", "lilas": "roxo",
             "orange": "laranja", "dourado": "laranja", "dourada": "laranja", "gold": "laranja",
             "amarelo": "laranja", "vermelho": "laranja", "lendario": "laranja"}


def nivel(nome):
    """Nível da raridade pelo nome (aceita azul/blue/roxa...). None se não conhece."""
    n = (nome or "").strip().lower()
    n = SINONIMOS.get(n, n)
    return RARIDADES.index(n) if n in RARIDADES else None


def cor_do_tom(h):
    """Raridade pelo tom do OpenCV (0-180)."""
    h = np.asarray(h)
    return np.where((h >= 35) & (h < 86), 1, np.where((h >= 86) & (h < 126), 2,
                    np.where((h >= 126) & (h < 165), 3, 4)))


def contar_cores(bgr):
    """Quantos pixels de texto colorido de cada raridade (1..4) tem no recorte."""
    if bgr.size == 0:  # linha cortada logo depois do "Loot of" (algo por cima do chat, borda da tela)
        return {}
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    fortes = hsv[(hsv[:, 1] >= SAT_MIN) & (hsv[:, 2] >= VAL_MIN)]
    if not len(fortes):
        return {}
    niv = cor_do_tom(fortes[:, 0].astype(int))
    return {int(n): int((niv == n).sum()) for n in np.unique(niv)}


def raridade_da_linha(faixa, x_loot, w_ref):
    """Maior raridade escrita na faixa (0 = só texto comum). A cor do "Loot of" é a da linha e não conta."""
    base = contar_cores(faixa[:, x_loot:x_loot + w_ref])
    cor_base = max(base, key=base.get) if base and max(base.values()) >= 10 else None
    melhor = 0
    for n, c in contar_cores(faixa[:, x_loot + w_ref:]).items():
        if n != cor_base and c >= PIXELS_MIN:
            melhor = max(melhor, n)
    return melhor


def fim_da_linha(faixa, x0):
    """Coluna onde o chat acaba (barra de rolagem/borda: coluna inteira diferente do fundo)."""
    g = faixa.max(axis=2).astype(int)
    fundo = int(np.median(g))
    dif = np.abs(g - fundo) >= 3
    cheia = dif.all(axis=0)
    seguidas = 0
    for x in range(x0, g.shape[1]):
        seguidas = seguidas + 1 if cheia[x] else 0
        if seguidas >= 3:
            return x - 2
    return g.shape[1]


class LeitorChat:
    def __init__(self):
        ref = tela.carregar_imagem(RECURSOS / "loot_ref.png")
        self.ref = ref.max(axis=2)
        self.h_ref, self.w_ref = self.ref.shape
        self.area = None   # última área onde achou linhas (procura em volta primeiro)

    def linhas(self, img):
        """Lista de (assinatura, raridade, y) das linhas "Loot of" visíveis, de cima para baixo."""
        H, W = img.shape[:2]
        cinza = img.max(axis=2)
        achados = []
        for area in ([self.area] if self.area else []) + [(0, int(H * 0.45), W, H)]:
            x0, y0, x1, y1 = area
            pedaco = cinza[y0:y1, x0:x1]
            if pedaco.shape[0] < self.h_ref or pedaco.shape[1] < self.w_ref:
                continue
            r = cv2.matchTemplate(pedaco, self.ref, cv2.TM_CCOEFF_NORMED)
            ys, xs = np.nonzero(r >= MATCH_LINHA)
            if len(ys):
                achados = self._separar(r, xs, ys, x0, y0)
                break
        if not achados:
            return []
        xs = [x for x, _ in achados]
        ys = [y for _, y in achados]
        self.area = (max(0, min(xs) - 60), max(0, min(ys) - 3 * ALTURA),
                     min(W, max(xs) + LARGURA_MAX), min(H, max(ys) + 4 * ALTURA))
        saida = []
        for x, y in achados:
            xa = max(0, x - ANTES)
            faixa = img[y + 1:y + ALTURA + 1, xa:min(W, x + LARGURA_MAX)]  # só a própria linha
            if faixa.shape[0] < ALTURA // 2:
                continue  # linha cortada pela borda de baixo da tela
            fim = fim_da_linha(faixa, x - xa + self.w_ref)
            faixa = faixa[:, :fim]
            texto = faixa.max(axis=2) > CLARO
            cols = np.nonzero(texto.any(axis=0))[0]
            if len(cols):
                texto = texto[:, :cols[-1] + 1]
                faixa = faixa[:, :cols[-1] + 1]
            rar = raridade_da_linha(faixa, x - xa, self.w_ref)
            saida.append((Assinatura(faixa, rar), rar, y))
        return saida

    def _separar(self, r, xs, ys, x0, y0):
        """Um achado por linha (o melhor de cada grupo de pontos vizinhos)."""
        pontos = sorted(zip(ys, xs), key=lambda p: -r[p[0], p[1]])
        escolhidos = []
        for y, x in pontos:
            if all(abs(y - ey) >= ALTURA // 2 or abs(x - ex) > 20 for ey, ex in escolhidos):
                escolhidos.append((y, x))
        return sorted(((x + x0, y + y0) for y, x in escolhidos), key=lambda p: p[1])


class Assinatura:
    """Desenho de uma linha do chat. A captura tem um ruído de alguns tons de um quadro para o
    outro (medido: até 7), então duas linhas são a mesma se o desenho bate com folga, não exato."""

    def __init__(self, faixa, rar):
        self.g = faixa.max(axis=2).astype(np.int16)
        self.rar = rar

    def __eq__(self, outra):
        if not isinstance(outra, Assinatura) or self.rar != outra.rar:
            return False
        a, b = self.g, outra.g
        if a.shape[0] != b.shape[0] or abs(a.shape[1] - b.shape[1]) > 3:
            return False
        w = min(a.shape[1], b.shape[1])
        d = np.abs(a[:, :w] - b[:, :w])
        return int((d > 40).sum()) <= 3

    __hash__ = None


class MemoriaLoot:
    """Decide quando avisar: cada linha "Loot of" nova uma vez só."""

    def __init__(self, lembrar=LEMBRAR):
        self.lembrar = lembrar
        self.vistas = []       # [assinatura, última vez na tela]
        self.primeira = True

    def ver(self, linhas, minimo, agora=None):
        """Devolve (corpos_novos, raridade a avisar ou 0)."""
        agora = time.monotonic() if agora is None else agora
        novas = []
        for linha in linhas:
            vista = next((v for v in self.vistas if v[0] == linha[0]), None)
            if vista is None:
                novas.append(linha)
                self.vistas.append([linha[0], agora])
            else:
                vista[1] = agora
        self.vistas = [v for v in self.vistas if agora - v[1] < self.lembrar]
        if self.primeira:
            self.primeira = False
            return 0, 0   # o que já estava no chat ao ligar não avisa
        if not novas or len(novas) > NOVAS_MAX:
            return 0, 0   # nada novo, ou trocou de aba / o chat apareceu agora
        melhor = max(r for _, r, _ in novas)
        return len(novas), (melhor if melhor >= minimo else 0)


# ----- som -----
def gerar_moeda(caminho, volume=0.35, taxa=44100):
    """Grava um .wav curto de moeda (dois "plins" agudos que somem rápido)."""
    notas = [(0.000, 1975.5, 0.16), (0.075, 2637.0, 0.30)]  # (início s, Hz, duração s)
    total = int(taxa * 0.40)
    amostras = [0.0] * total
    for ini, f, dur in notas:
        i0 = int(ini * taxa)
        for i in range(int(dur * taxa)):
            t = i / taxa
            env = math.exp(-t * 18.0) * min(1.0, t * 400)  # ataque de 2,5 ms, some rápido
            v = (math.sin(2 * math.pi * f * t) + 0.35 * math.sin(2 * math.pi * f * 2.76 * t)) * env
            if i0 + i < total:
                amostras[i0 + i] += v
    return gravar_wav(caminho, amostras, taxa, volume)


class AvisoLoot(Funcao):
    chave = "loot"
    nome = "Aviso de loot raro"
    aba = "cacada"
    descricao = ("Quando o chat (aba Loot) mostra um corpo com item azul (ou a cor que você escolher) "
                 "ou melhor, toca um som de moeda. Só olha a tela, não aperta nada.")
    ajustes = [
        ["Avisar a partir da cor", "loot_raridade"],
        ["~verde, azul, roxo ou laranja (dourado). Deixe a aba Loot do chat aberta e visível."],
        ["Volume do som", "loot_volume", "% (toca uma vez ao ligar e ao mudar)"],
        ["Olhar o chat a cada", "loot_intervalo", "segundos"],
    ]

    def preparar(self):
        self.leitor = LeitorChat()
        self.memoria = MemoriaLoot()
        self.som = None
        self.ultimo_status = None
        self.minimo = self.ler_minimo()
        self.preparar_som(tocar_agora=True)

    def ler_minimo(self):
        n = nivel(self.cfg["loot_raridade"])
        if n is None or n == 0:
            self.log(f"cor '{self.cfg['loot_raridade']}' desconhecida; usando azul "
                     "(escreva verde, azul, roxo ou laranja)", "aviso")
            n = 2
        return n

    def preparar_som(self, tocar_agora=False):
        vol = int(self.cfg["loot_volume"])
        LOGS.mkdir(exist_ok=True)
        caminho = LOGS / f"moeda_{vol}.wav"
        if not caminho.exists():
            gerar_moeda(caminho, vol / 100)
        self.som = caminho
        if tocar_agora and vol > 0:
            tocar(caminho)

    def ao_mudar_config(self, chave):
        if not self.ligada:
            return
        if chave == "loot_raridade":
            self.minimo = self.ler_minimo()
            self.log(f"avisa a partir de {NOMES[RARIDADES[self.minimo]]}")
        elif chave == "loot_volume":
            self.preparar_som(tocar_agora=True)

    def passo(self):
        img = self.capturar()
        if img is None:
            self.esperar(2.0)
            return 0
        linhas = self.leitor.linhas(img)
        novos, rar = self.memoria.ver(linhas, self.minimo)
        if novos:
            self.somar("corpos", novos)
            if rar:
                self.somar("avisos")
                if int(self.cfg["loot_volume"]) > 0:
                    tocar(self.som)
                self.log(f"loot {NOMES[RARIDADES[rar]]}!", "ok")
        if linhas:
            st = f"olhando o chat  ·  avisa a partir de {NOMES[RARIDADES[self.minimo]]}"
            nivel_st = "ok"
        else:
            st = "nenhuma linha 'Loot of' no chat  ·  deixe a aba Loot aberta"
            nivel_st = "aviso"
        if st != self.ultimo_status:
            self.ultimo_status = st
            self.status(st, nivel_st)
        # só lê a tela: sem tempo de reação nem "distração"
        self.esperar(self.cfg["loot_intervalo"] * (0.85 + 0.3 * np.random.random()))
        return 0


def testar(janela="Medivia"):
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    linhas = LeitorChat().linhas(img)
    if not linhas:
        print("chat: nenhuma linha 'Loot of' (abra a aba Loot)")
    else:
        print(f"chat: {len(linhas)} linha(s) 'Loot of', cores: {[RARIDADES[r] for _, r, _ in linhas]}")
