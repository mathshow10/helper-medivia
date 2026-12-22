"""Alarme de GM e PK: toca uma sirene quando aparece um player com skull (PK) ou um GM na tela.
Só olha a tela, não aperta nada.

Leitura:
- Skull: as imagens das skulls (11x11) vêm do próprio client (data.wad, images/game/skulls/) e
  estão em recursos/skulls/. O client desenha a skull sem escala, do lado do nome, tanto no game
  window (acima da cabeça) quanto na linha do player na Battlelist. Procura as skulls escolhidas
  em `alarme_skulls` (verde = party, fica de fora por padrão) nesses dois lugares.
  A linha de filtros da Battlelist tem um botão com uma skull vermelha igual: ela fica de fora
  (a lista começa ~40 px abaixo do título, veja ataque.Battlelist). A sua própria skull (acima do seu personagem) também.
- GM: o nome na Battlelist é lido com o OCR do Windows (numa linha separada),
  só quando a lista muda. Nome começando com um dos prefixos de `alarme_gm_nomes` (padrão
  GM, CM, God) ou igual a um nome da lista = GM. GM invisível não aparece em lugar nenhum.
- Para não tocar por um quadro errado, a skull precisa aparecer em 2 olhadas seguidas.
  Enquanto continuar na tela, toca de novo a cada `alarme_repetir` s (0 = só uma vez).
"""
import math
import re
import threading
import time

import cv2
import numpy as np

from .. import ocr_windows, tela
from ..config import LOGS, RECURSOS
from ..som import gravar_wav, tocar
from .base import Funcao
from .pele import ComMapa, achar_mapa

PASTA_SKULLS = RECURSOS / "skulls"
CORES = ["branca", "amarela", "verde", "laranja", "vermelha", "preta"]
ARQUIVOS = {"branca": "skull_white", "amarela": "skull_yellow", "verde": "skull_green",
            "laranja": "skull_orange", "vermelha": "skull_red", "preta": "skull_black"}
SINONIMOS = {"white": "branca", "branco": "branca", "yellow": "amarela", "amarelo": "amarela",
             "green": "verde", "orange": "laranja", "red": "vermelha", "vermelho": "vermelha",
             "black": "preta", "preto": "preta"}

ERRO_MAX = 250.0      # erro quadrático médio por canal (medido: igual = 0; o melhor lugar errado ~740)
SEGUIDAS = 2          # olhadas seguidas com skull antes de tocar
GM_INTERVALO = 3.0    # s entre leituras do OCR (só lê se a lista mudou)


def cores_da_lista(texto):
    """'branca, vermelha, black' -> ['branca', 'vermelha', 'preta'] (ignora o que não conhece)."""
    saida = []
    for parte in re.split(r"[,;/ ]+", (texto or "").lower()):
        cor = SINONIMOS.get(parte.strip(), parte.strip())
        if cor in CORES and cor not in saida:
            saida.append(cor)
    return saida


def carregar_skull(cor):
    """(bgr, máscara) da skull da cor. A máscara é a parte opaca do PNG."""
    caminho = PASTA_SKULLS / f"{ARQUIVOS[cor]}.png"
    dados = np.fromfile(str(caminho), dtype=np.uint8) if caminho.exists() else None
    img = cv2.imdecode(dados, cv2.IMREAD_UNCHANGED) if dados is not None and dados.size else None
    if img is None or img.ndim != 3 or img.shape[2] != 4:
        raise FileNotFoundError(f"não consegui abrir a imagem skulls/{caminho.name}")
    return img[..., :3].copy(), (img[..., 3] > 200).astype(np.uint8)


class AchaSkull:
    """Procura as skulls em duas etapas, para não pesar: (1) uma passada só no desenho comum a todas
    (contorno escuro + miolo claro), que acha poucos candidatos; (2) em cada candidato, compara com
    a imagem de cada cor."""

    ESCURO = 25          # contorno: canal mais claro até isso
    CANDIDATOS_MAX = 400  # mais que isso (tela estranha): compara a área toda, mais devagar

    def __init__(self, cores):
        self.modelos = {c: carregar_skull(c) for c in cores}
        todas = [carregar_skull(c) for c in CORES]
        escuros = [(b.max(axis=2) <= self.ESCURO) & m.astype(bool) for b, m in todas]
        opacos = [m.astype(bool) for _, m in todas]
        contorno = np.logical_and.reduce(escuros)
        miolo = np.logical_and.reduce([o & ~e for o, e in zip(opacos, escuros)])
        self.k_contorno = contorno.astype(np.float32)
        self.k_miolo = miolo.astype(np.float32)
        self.pontos_min = float(contorno.sum() + miolo.sum()) - 2

    def candidatos(self, pedaco):
        """(x, y) dos cantos onde o desenho comum das skulls aparece (ou None = muitos)."""
        escuro = (pedaco.max(axis=2) <= self.ESCURO).astype(np.float32)
        r = (cv2.matchTemplate(escuro, self.k_contorno, cv2.TM_CCORR)
             + cv2.matchTemplate(1 - escuro, self.k_miolo, cv2.TM_CCORR))
        ys, xs = np.nonzero(r >= self.pontos_min - 0.01)
        if len(ys) > self.CANDIDATOS_MAX:
            return None
        return list(zip(xs.tolist(), ys.tolist()))

    def procurar(self, img, area, fora=()):
        """Lista de (cor, x, y) das skulls dentro de `area` (x0, y0, x1, y1), menos as que caem
        em algum retângulo de `fora`."""
        x0, y0, x1, y1 = (int(round(v)) for v in area)
        H, W = img.shape[:2]
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        pedaco = img[y0:y1, x0:x1]
        if pedaco.shape[0] < 11 or pedaco.shape[1] < 11 or not self.modelos:
            return []
        cand = self.candidatos(pedaco)
        achados = []
        for cor, (bgr, masc) in self.modelos.items():
            h, w = bgr.shape[:2]
            n = int(masc.sum()) * 3
            if cand is None:  # muitos candidatos: compara a área inteira
                r = np.nan_to_num(cv2.matchTemplate(pedaco, bgr, cv2.TM_SQDIFF, mask=masc) / n, nan=1e9, posinf=1e9)
                pontos = list(zip(*np.nonzero(r <= ERRO_MAX)[::-1]))
            else:
                pontos = []
                m = masc.astype(bool)
                for x, y in cand:
                    d = pedaco[y:y + h, x:x + w].astype(np.float32) - bgr
                    if float((d[m] ** 2).sum()) / n <= ERRO_MAX:
                        pontos.append((x, y))
            for x, y in pontos:
                x, y = int(x), int(y)
                ax, ay = x + x0, y + y0
                if any(fx0 <= ax + w / 2 <= fx1 and fy0 <= ay + h / 2 <= fy1 for fx0, fy0, fx1, fy1 in fora):
                    continue
                if not tem_desenho(pedaco[y:y + h, x:x + w], bgr, masc):
                    continue
                if all(abs(ax - a) > 6 or abs(ay - b) > 6 for _, a, b in achados):
                    achados.append((cor, ax, ay))
        return achados


def tem_desenho(recorte, bgr, masc):
    """O recorte tem o contraste da skull (borda preta + miolo claro), não é só uma mancha da
    mesma cor média (isso pegaria a skull preta em qualquer canto escuro)."""
    m = masc.astype(bool)
    a = recorte.astype(np.float32).max(axis=2)[m]
    b = bgr.astype(np.float32).max(axis=2)[m]
    if b.std() < 1 or a.std() < 0.5 * b.std():
        return False
    return float(np.corrcoef(a, b)[0, 1]) >= 0.8


def area_propria(mapa):
    """Onde ficam o seu nome e a sua skull (acima do seu personagem): não conta."""
    x0, y0, x1, _ = mapa.tile(0, 0)
    tw, th = mapa.tw, mapa.th
    return (x0 - 1.3 * tw, y0 - 1.3 * th, x1 + 0.8 * tw, y0 - 0.1 * th)


# ----- GM pelo nome -----
def eh_gm(nome, prefixos):
    """True se o nome lido começa com um prefixo de GM ('GM Fulano', '[CM] Fulano') ou é igual a um
    nome da lista."""
    n = re.sub(r"\s+", " ", (nome or "").strip().lower())
    n = re.sub(r"^[^a-z0-9\[(]+", "", n).rstrip(" .,:;'\"`|")  # sujeira do OCR antes do nome
    if not n:
        return False
    for p in prefixos:
        p = p.strip().lower()
        if not p:
            continue
        if n == p or n.startswith(p + " ") or n.startswith(f"[{p}]") or n.startswith(f"({p})"):
            return True
    return False


def prefixos_gm(texto):
    return [p.strip() for p in (texto or "").split(",") if p.strip()]


def nomes_da_battlelist(img, area):
    """Recorte só com os nomes (texto claro) da lista, para o OCR; None se não tem texto.
    Pula o desenho do bicho/player à esquerda (~23 px) e a barra de rolagem à direita."""
    x0, y0, x1, y1 = (int(round(v)) for v in area)
    x0, x1 = x0 + 23, min(x1, x0 + 173)
    pedaco = img[max(0, y0):y1, max(0, x0):x1]
    if pedaco.size == 0:
        return None
    claro = pedaco.max(axis=2) > 120
    if claro.sum() < 30:
        return None
    return pedaco


def mudou(a, b):
    """True se o recorte de nomes mudou (outra quantidade de linhas, outro nome...)."""
    if a is None or b is None or a.shape != b.shape:
        return a is not b
    return float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()) > 1.5


# ----- som -----
def gerar_sirene(caminho, volume=0.7, taxa=22050):
    """Grava um .wav de ~1,6 s: dois tons que se alternam (bem diferente da moeda do loot)."""
    total = int(taxa * 1.6)
    amostras = []
    for i in range(total):
        t = i / taxa
        f = 880.0 if int(t / 0.2) % 2 == 0 else 1320.0
        fase = t % 0.2
        env = min(1.0, fase * 200, (0.2 - fase) * 200)  # sem estalo entre os tons
        amostras.append((math.sin(2 * math.pi * f * t) + 0.3 * math.sin(2 * math.pi * 2 * f * t)) * env)
    return gravar_wav(caminho, amostras, taxa, volume)


class Alarme(ComMapa, Funcao):
    chave = "alarme"
    VALIDADE_MAPA = 10.0
    nome = "Alarme de GM e PK"
    aba = "cacada"
    descricao = ("Toca uma sirene quando aparece player com skull (PK) ou GM na tela ou na Battlelist. "
                 "Só olha a tela, não aperta nada.")
    ajustes = [
        ["Avisar das skulls", "alarme_skulls"],
        ["~branca, amarela, laranja, vermelha, preta (verde = party). A sua própria skull não conta."],
        ["Avisar de GM", "alarme_gm", "(1 = sim, 0 = não)  ·  nomes começando com", "alarme_gm_nomes"],
        ["~GM: lê os nomes da Battlelist (deixe ela aberta, mostrando players). GM invisível não dá para ver."],
        ["Volume da sirene", "alarme_volume", "%  ·  tocar de novo a cada", "alarme_repetir", "s enquanto estiver na tela"],
        ["Olhar a tela a cada", "alarme_intervalo", "segundos"],
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._geracao = 0
        self.gm_visto = None       # nome do GM que o OCR leu por último (None = nenhum)
        self.t_gm = 0.0

    def preparar(self):
        from .ataque import Battlelist
        self.bl = Battlelist()
        self.ler_cores()
        self.mapa = None
        self.t_mapa = 0.0
        self.seguidas = 0
        self.tocou_em = 0.0
        self.alerta = False
        self.ultimo_status = None
        self.bl_area = None
        self.ultima_img = None
        self.gm_visto = None
        self.t_gm = 0.0
        self.preparar_som(tocar_agora=False)
        self._geracao += 1
        threading.Thread(target=self._laco_gm, args=(self._geracao,), name="alarme_gm", daemon=True).start()

    def ler_cores(self):
        cores = cores_da_lista(self.cfg["alarme_skulls"])
        if not cores and self.cfg["alarme_skulls"].strip() not in ("-", "0", "nenhuma"):
            self.log(f"skulls '{self.cfg['alarme_skulls']}' desconhecidas; use branca, amarela, "
                     "laranja, vermelha, preta ou verde (- = nenhuma)", "aviso")
        self.cores = cores
        self.acha = AchaSkull(cores)

    def preparar_som(self, tocar_agora=False):
        vol = int(self.cfg["alarme_volume"])
        LOGS.mkdir(exist_ok=True)
        caminho = LOGS / f"sirene_{vol}.wav"
        if not caminho.exists():
            gerar_sirene(caminho, vol / 100)
        self.som = caminho
        if tocar_agora and vol > 0:
            tocar(caminho)

    def ao_mudar_config(self, chave):
        if not self.ligada:
            return
        if chave == "alarme_skulls":
            self.ler_cores()
            self.log("skulls: " + (", ".join(self.cores) or "nenhuma"))
        elif chave == "alarme_volume":
            self.preparar_som(tocar_agora=True)

    def desligar(self):
        super().desligar()
        self._geracao += 1   # a leitura do GM também para

    # ----- leitura do GM (linha separada: o OCR demora) -----
    def _laco_gm(self, geracao):
        anterior = None
        while not self.parar.is_set() and geracao == self._geracao:
            if self.parar.wait(GM_INTERVALO * self.h.entre(0.8, 1.2)):
                break
            if not int(self.cfg["alarme_gm"]) or self.ctx.pausado.is_set():
                continue
            img, area = self.ultima_img, self.bl_area
            recorte = nomes_da_battlelist(img, area) if img is not None and area else None
            if recorte is None:
                anterior, self.gm_visto = None, None
                continue
            if not mudou(recorte, anterior):
                continue
            anterior = recorte
            try:
                texto = ocr_windows.ler(recorte, linhas=True)
            except Exception as e:
                self.log(f"OCR dos nomes falhou ({e})", "aviso")
                continue
            prefixos = prefixos_gm(self.cfg["alarme_gm_nomes"])
            gm = next((l.strip() for l in texto.splitlines() if eh_gm(l, prefixos)), None)
            self.gm_visto = gm
            self.t_gm = time.monotonic()

    # ----- laço principal -----
    def passo(self):
        img = self.capturar()
        if img is None:
            self.esperar(2.0)
            return 0
        agora = time.monotonic()
        self.achar_mapa(img)
        skulls = []
        if self.cores and self.mapa is not None:
            m = self.mapa
            skulls += self.acha.procurar(img, (m.x0, m.y0, m.x1, m.y1), fora=[area_propria(m)])
        self.bl_area = self.bl.area(img)  # a lista (sem os filtros, que têm uma skull vermelha)
        if self.bl_area is not None and self.cores:
            skulls += self.acha.procurar(img, self.bl_area)
        self.ultima_img = img

        self.seguidas = self.seguidas + 1 if skulls else 0
        gm = self.gm_visto if int(self.cfg["alarme_gm"]) else None
        perigo = []
        if self.seguidas >= SEGUIDAS:
            perigo.append("PK (skull " + ", ".join(sorted({c for c, _, _ in skulls})) + ")")
        if gm:
            perigo.append(f"GM ({gm})")

        if perigo:
            repetir = float(self.cfg["alarme_repetir"])
            if not self.alerta or (repetir > 0 and agora - self.tocou_em >= repetir):
                if int(self.cfg["alarme_volume"]) > 0:
                    tocar(self.som)
                self.tocou_em = agora
                if not self.alerta:
                    self.somar("alarmes")
                    self.log("ATENÇÃO: " + " e ".join(perigo) + " na tela!", "erro")
            self.alerta = True
            st, nivel_st = "ATENÇÃO: " + " e ".join(perigo), "erro"
        else:
            if self.alerta:
                self.log("sumiu da tela")
            self.alerta = False
            partes = []
            if self.cores and self.mapa is None:
                partes.append("não achei o game window")
            if self.bl_area is None:
                partes.append("Battlelist fechada (GM só é lido nela)")
            st = "olhando a tela" + ("  ·  " + "; ".join(partes) if partes else "")
            nivel_st = "aviso" if partes else "ok"
        if st != self.ultimo_status:
            self.ultimo_status = st
            self.status(st, nivel_st)
        # só lê a tela: sem tempo de reação nem "distração"
        self.esperar(float(self.cfg["alarme_intervalo"]) * self.h.entre(0.85, 1.15))
        return 0


def testar(janela="Medivia"):
    from .ataque import Battlelist
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    acha = AchaSkull([c for c in CORES])
    mapa = achar_mapa(img)
    if mapa is None:
        print("game window: não achei")
    else:
        sk = acha.procurar(img, (mapa.x0, mapa.y0, mapa.x1, mapa.y1), fora=[area_propria(mapa)])
        print(f"game window: {len(sk)} skull(s) {[(c, x, y) for c, x, y in sk]}")
    area = Battlelist().area(img)
    if area is None:
        print("Battlelist: não achei")
        return
    sk = acha.procurar(img, area)
    print(f"Battlelist: {len(sk)} skull(s) {[(c, x, y) for c, x, y in sk]}")
    rec = nomes_da_battlelist(img, area)
    if rec is not None:
        try:
            print("nomes (OCR):", ocr_windows.ler(rec, linhas=True).replace("\n", " | "))
        except Exception as e:
            print(f"OCR falhou: {e}")
