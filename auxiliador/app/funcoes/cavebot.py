"""Cavebot: grava uma rota pelo minimapa e fica dando a volta nela (só rota e andar).

Duas funções na aba Caçada:
- **Gravar rota**: ligada, guarda um "ponto" (o minimapa inteiro naquele lugar) a cada
  `rota_passo_px` pixels que você anda no minimapa. Desligou = rota salva em recursos/rota/.
- **Cavebot**: segue os pontos em volta (andando no teclado, WASD, na direção do ponto). Atacar,
  lootear e contar as mortes é do **Auto-ataque** (ataque.py): com os dois ligados, o Cavebot para de
  andar enquanto o Auto-ataque está lutando/looteando e segue quando a Battlelist esvazia. Com o
  Auto-ataque desligado, só anda a rota.

Leitura (medida em 08/12 na tela 1920x1080, client 1920x1009, escala 100%):
- Minimapa: acha o título "Minimap" (recursos/minimap_ref.png). O mapa fica logo abaixo:
  do título (x-19, y+20) até (x+360, y+185); 379 x 165 px, você no meio.
- Vida: barra vermelha do painel Health (leitura em cura.py). Curar é da função **Cura** (aba Cura);
  o Cavebot só para de andar e dá bip com a vida abaixo de `cavebot_alerta_pct`.

Perder a rota (08/12, melhorias): nenhum ponto no minimapa não desliga mais na hora. Ele dá bip,
procura o ponto gravado mais PERTO (de qualquer parte da rota, não só os da frente) e continua dali;
só desiste depois de `cavebot_perdido_seg` segundos. Enquanto o Auto-ataque está lutando, não conta
como perdido (a luta pode te puxar para fora da rota). Se o motivo é o zoom do minimapa ter mudado
depois de gravar, ele diz isso e quanto mudou (medido com a rota antiga, gravada em outro zoom).
"""
import json
import math
import time

import cv2
import numpy as np

from .. import tela
from ..config import RECURSOS
from .ataque import LacoRapido
from .base import Funcao, Parada
from .cura import vida
from .magia import LeitorMana

PASTA_ROTA = RECURSOS / "rota"
MATCH_TITULO = 0.85
MAPA_OFFSET = (-19, 20, 360, 185)   # retângulo do minimapa em relação ao canto do título
MATCH_PONTO = 0.5                   # nota mínima para o ponto estar no minimapa (outro andar/longe = 0)
# zoom: parte do minimapa sem os botões dos cantos (Center/H, W, setas e +/-), em px do recorte
ZOOM_MEIO = (70, 30, 310, 135)
ZOOM_FATORES = (2, 4, 0.5, 0.25)    # zoom de agora / zoom da gravação
ZOOM_NOTA = 0.68                    # medido 08/12: zoom certo 0,73–0,97; errado <= 0,60
ZOOM_FOLGA = 0.15                   # e pelo menos isso acima do 2º melhor fator


# ---------------------------------------------------------------- leitura
class Minimapa:
    def __init__(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "minimap_ref.png"), MATCH_TITULO,
                                    area_frac=(0, 0, 0.4, 0.6), margem=30, tela_toda=True)

    def area(self, img):
        """(x0, y0, x1, y1) do minimapa na imagem, ou None."""
        pos, _ = self.loc.buscar(img)
        if pos is None:
            return None
        x, y = pos
        a = (x + MAPA_OFFSET[0], y + MAPA_OFFSET[1], x + MAPA_OFFSET[2], y + MAPA_OFFSET[3])
        H, W = img.shape[:2]
        if a[0] < 0 or a[1] < 0 or a[2] > W or a[3] > H:
            return None
        return a

    def recorte(self, img):
        """(imagem do minimapa, área) ou (None, None)."""
        a = self.area(img)
        if a is None:
            return None, None
        x0, y0, x1, y1 = a
        return img[y0:y1, x0:x1].copy(), a


def molde_do_meio(mm):
    """O que um ponto guarda: o minimapa inteiro naquele lugar (você no meio dele).
    Medido em 08/12 na Larva Cave: o minimapa está em 16 px por tile e o chão de areia se repete
    a cada tile, então um recorte pequeno "bate" em qualquer lugar. Com a tela toda do minimapa,
    paredes e pedras decidem."""
    return mm.copy()


def _cinza(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)


def _residuo(a, b, sx, sy):
    """Diferença média (0-255) entre b e a deslocada de (sx, sy), e quanto das duas se sobrepõe."""
    H, W = a.shape[:2]
    ya, yb = max(0, sy), min(H, H + sy)
    xa, xb = max(0, sx), min(W, W + sx)
    if yb - ya < 8 or xb - xa < 8:
        return 999.0, 0.0
    d = np.abs(b[ya:yb, xa:xb] - a[ya - sy:yb - sy, xa - sx:xb - sx]).mean()
    return float(d), (yb - ya) * (xb - xa) / (H * W)


_JANELAS = {}


def onde_esta(mm, ponto):
    """((dx, dy) do ponto em relação a você, em px do minimapa, nota 0–1). dx>0 = à direita.

    Compara o minimapa de agora com o guardado no ponto: primeiro por correlação de fase (acha o
    deslocamento usando a imagem toda), depois, se não bater, procurando um pedaço grande do meio
    do ponto. Confere sempre quanto as duas imagens ficam parecidas no deslocamento achado
    (medido: mesmo lugar 3–4 de diferença; lugar errado 18–27)."""
    if mm.shape != ponto.shape:
        return (0, 0), 0.0
    a, b = _cinza(ponto), _cinza(mm)
    H, W = a.shape
    janela = _JANELAS.get((W, H))
    if janela is None:
        janela = _JANELAS[(W, H)] = cv2.createHanningWindow((W, H), cv2.CV_32F)
    candidatos = []
    (sx, sy), _ = cv2.phaseCorrelate(a, b, janela)
    candidatos.append((int(round(sx)), int(round(sy))))
    # pedaço do meio do ponto (~60% x 60%) procurado no minimapa de agora
    pw, ph = int(W * 0.3), int(H * 0.3)
    cx, cy = W // 2, H // 2
    pedaco = a[cy - ph:cy + ph, cx - pw:cx + pw]
    r = cv2.matchTemplate(b, pedaco, cv2.TM_SQDIFF)
    _, _, (x, y), _ = cv2.minMaxLoc(r)
    candidatos.append((x + pw - cx, y + ph - cy))
    melhor = ((0, 0), 0.0)
    for sx, sy in candidatos:
        res, sobra = _residuo(a, b, sx, sy)
        nota = max(0.0, 1.0 - res / 20.0) if sobra >= 0.3 else 0.0
        if nota > melhor[1]:
            melhor = ((sx, sy), nota)
    return melhor


def _nota_molde(img, molde):
    if molde.shape[0] >= img.shape[0] or molde.shape[1] >= img.shape[1] or float(molde.std()) < 4:
        return 0.0
    return float(cv2.matchTemplate(img, molde, cv2.TM_CCOEFF_NORMED).max())


def zoom_mudou(mm, pontos):
    """Fator (zoom de agora / zoom da gravação, ex.: 2 = mais perto, 0.25 = bem mais longe) se o
    minimapa de agora bate com algum ponto em OUTRO zoom; None se não dá para dizer.

    Medido em 08/12 com a rota de verdade: a rota antiga (recursos/rota/anterior, gravada com o
    minimapa 4x mais longe) bate com a atual no fator 0,25 com nota 0,73–0,85 e nos outros <= 0,47.
    Pontos vizinhos no mesmo zoom dão <= 0,6 nos fatores errados."""
    if mm is None or not pontos:
        return None
    b = _cinza(mm)
    x0, y0, x1, y1 = ZOOM_MEIO
    melhores = {f: 0.0 for f in ZOOM_FATORES}
    for ponto in pontos:
        if ponto.shape != mm.shape:
            continue
        a = _cinza(ponto)
        for f in ZOOM_FATORES:
            if f >= 1:   # agora mais perto: o de agora, encolhido, cabe dentro do ponto
                molde = cv2.resize(b[y0:y1, x0:x1], None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA)
                nota = _nota_molde(a, molde)
            else:        # agora mais longe: o ponto, encolhido, cabe dentro do de agora
                molde = cv2.resize(a[y0:y1, x0:x1], None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                nota = _nota_molde(b, molde)
            melhores[f] = max(melhores[f], nota)
    ordem = sorted(melhores.items(), key=lambda kv: kv[1], reverse=True)
    (f1, n1), (_, n2) = ordem[0], ordem[1]
    if n1 >= ZOOM_NOTA and n1 - n2 >= ZOOM_FOLGA:
        return f1
    return None


def texto_zoom(f):
    if f >= 1:
        return f"o minimapa está {f:g}x MAIS PERTO que na gravação: aperte o - do minimapa até voltar"
    return f"o minimapa está {1 / f:g}x MAIS LONGE que na gravação: aperte o + do minimapa até voltar"


# ---------------------------------------------------------------- rota em disco
def salvar_rota(pontos):
    PASTA_ROTA.mkdir(parents=True, exist_ok=True)
    velhos = list(PASTA_ROTA.glob("ponto_*.png"))
    if velhos:  # rota anterior vai para rota/anterior/ (só a última)
        ant = PASTA_ROTA / "anterior"
        ant.mkdir(exist_ok=True)
        for f in ant.glob("*"):
            f.unlink()
        for f in velhos + [PASTA_ROTA / "rota.json"]:
            if f.exists():
                f.replace(ant / f.name)
    nomes = []
    for i, m in enumerate(pontos):
        nome = f"ponto_{i:03d}.png"
        tela.salvar_imagem(PASTA_ROTA / nome, m)
        nomes.append(nome)
    (PASTA_ROTA / "rota.json").write_text(json.dumps({"pontos": nomes, "gravada": time.strftime("%Y-%m-%d %H:%M")},
                                                     indent=2), encoding="utf-8")


def carregar_rota():
    arq = PASTA_ROTA / "rota.json"
    if not arq.exists():
        return []
    dados = json.loads(arq.read_text(encoding="utf-8"))
    return [tela.carregar_imagem(PASTA_ROTA / n) for n in dados.get("pontos", [])]


# ---------------------------------------------------------------- Gravar rota
class GravarRota(Funcao):
    chave = "rota_gravar"
    religar_ao_abrir = False  # grava a rota a partir de onde você está: só na mão
    nome = "Cavebot: gravar rota"
    aba = "cacada"
    conflitos = ("cavebot",)
    descricao = ("Ligue no começo da volta, ande a volta inteira da cave (num andar só) e desligue perto "
                 "de onde começou. A cada trecho ele guarda um ponto do minimapa. Não mexa no zoom do "
                 "minimapa depois de gravar.")
    ajustes = [
        ["Guardar um ponto a cada", "rota_passo_px", "pixels andados no minimapa"],
        ["~Rota fica em recursos/rota/ (a anterior vai para recursos/rota/anterior/)."],
    ]

    def ligar(self):
        self.pontos = []  # aqui e não em preparar(): um erro no meio não apaga o que já gravou
        super().ligar()

    def preparar(self):
        self.mini = Minimapa()
        self.ultimo_bom = None

    def passo(self):
        img = self.capturar()
        if img is None:
            return 2.0
        mm, _ = self.mini.recorte(img)
        if mm is None:
            self.status("não achei o Minimap (painel aberto na esquerda?)  ·  esperando", "aviso")
            return 1.5
        if not self.pontos:
            self.guardar(mm, "começo")
            return 0.3
        d, sc = onde_esta(mm, self.pontos[-1])
        dist = math.hypot(*d)
        if sc < MATCH_PONTO and self.ultimo_bom is not None:
            # o ponto sumiu entre duas olhadas: guarda a última imagem que ainda batia com ele,
            # assim a rota não fica com buraco, e compara de novo a partir dela
            self.guardar(self.ultimo_bom, "antes de sumir")
            self.ultimo_bom = None
            d, sc = onde_esta(mm, self.pontos[-1])
            dist = math.hypot(*d)
        if sc < MATCH_PONTO:
            self.log("o último ponto sumiu do minimapa (mudou de andar ou andou rápido demais); "
                     "guardei um ponto novo aqui", "aviso")
            self.guardar(mm, "perdido")
        elif dist >= self.cfg["rota_passo_px"]:
            self.guardar(mm, f"{dist:.0f} px")
            self.ultimo_bom = None
        else:
            self.ultimo_bom = mm
            self.status(f"gravando: {len(self.pontos)} pontos  ·  ande a volta e desligue no fim", "ok")
        return self.h.entre(0.12, 0.2)

    def guardar(self, mm, motivo):
        self.pontos.append(molde_do_meio(mm))
        self.somar("pontos")
        self.status(f"gravando: {len(self.pontos)} pontos  ·  ande a volta e desligue no fim", "ok")
        self.log(f"ponto {len(self.pontos)} ({motivo})")

    def _rodar(self):
        super()._rodar()
        # desligou: salva o que gravou
        pontos = getattr(self, "pontos", [])
        if len(pontos) >= 2:
            try:
                salvar_rota(pontos)
                self.log(f"rota salva com {len(pontos)} pontos", "ok")
            except Exception as e:
                self.log(f"não consegui salvar a rota: {e}", "erro")
        elif pontos:
            self.log("rota com 1 ponto só não foi salva (ande mais antes de desligar)", "aviso")


# ---------------------------------------------------------------- Cavebot
class Cavebot(LacoRapido, Funcao):
    chave = "cavebot"
    religar_ao_abrir = False  # anda sozinho: só liga na mão
    nome = "Cavebot"
    aba = "cacada"
    conflitos = ("rota_gravar", "offline")
    descricao = ("Dá a volta na rota gravada andando no WASD. Com o Auto-ataque ligado, para de andar "
                 "enquanto ele luta e looteia, e segue depois. Sem ele, só anda a rota.")
    ajustes = [
        ["~Atacar, lootear e a meta de mortes ficam no Auto-ataque (ligue os dois para caçar)."],
        ["~Curar fica na função Cura (aba Cura): poção, magia e runa, cada uma com sua hotkey."],
        ["Bip e parar de andar com vida abaixo de", "cavebot_alerta_pct", "%"],
        ["Andar com as teclas", "cavebot_teclas", "(cima esq baixo dir; ou: setas)"],
        ["Chegou no ponto quando estiver a", "cavebot_chegou", "pixels dele no minimapa (16 px = 1 tile no zoom de perto)"],
        ["~Anda só no teclado, um passo por vez em direção ao próximo ponto. Passo que não anda 2 "
         "vezes: contorna pelo outro lado. Travou de vez: pula o ponto."],
    ]

    # ----- preparação -----
    def preparar(self):
        self.pontos = carregar_rota()
        if len(self.pontos) < 2:
            raise Parada("não tem rota gravada: ligue \"Cavebot: gravar rota\" e ande a volta antes")
        self.mini = Minimapa()
        self.health = LeitorMana()
        self.i = self.ponto_mais_perto()
        if self.i is None:
            img = self.capturar()
            mm, _ = self.mini.recorte(img) if img is not None else (None, None)
            f = zoom_mudou(mm, self.pontos)
            if f is not None:
                raise Parada(texto_zoom(f))
            self.log("nenhum ponto da rota aparece no minimapa agora: começo pelo 1º e procuro "
                     "enquanto ando (você está perto da cave? no mesmo andar?)", "aviso")
            self.i = 0
        self.log(f"rota com {len(self.pontos)} pontos; começando no ponto {self.i + 1}")
        ataque = self.outra("ataque")
        if ataque is None or not ataque.ligada:
            tecla = self.cfg["ataque_tecla_liga"]
            self.log(f"Auto-ataque desligado: só ando a rota (ligue ele, tecla {tecla}, para lutar)", "aviso")
        self.falhas_passo = 0
        self.perdido = 0
        self.pulados = 0
        self.desvios = 0
        self.px_tile = None       # px do minimapa por tile (medido nos passos de seta)
        self.amostras_tile = []
        self.t_alerta = 0.0
        self.voltas = 0
        self.perdido_desde = None

    def ponto_mais_perto(self, mm=None, nota_min=MATCH_PONTO):
        """Índice do ponto gravado mais perto de você no minimapa, ou None se nenhum aparece.
        Empate (até ~1 tile de diferença): fica com o que vem primeiro a partir do atual."""
        if mm is None:
            img = self.capturar()
            mm, _ = self.mini.recorte(img) if img is not None else (None, None)
            if mm is None:
                return 0
        n = len(self.pontos)
        atual = getattr(self, "i", 0) or 0
        melhor, i_melhor = None, None
        for k in range(n):
            i = (atual + k) % n
            d, sc = onde_esta(mm, self.pontos[i])
            if sc >= nota_min:
                dist = math.hypot(*d)
                if melhor is None or dist < melhor - 16:
                    melhor, i_melhor = dist, i
        return i_melhor

    # ----- passo -----
    def ataque_ocupado(self):
        """O Auto-ataque (se ligado) está lutando/looteando, o Kite está andando (mesmas teclas) ou a
        Pele achou um corpo para tirar a pele: não anda."""
        for chave in ("ataque", "kite", "pele", "loot_corpo"):
            f = self.outra(chave)
            if f is not None and f.ocupado():
                return True
        return False

    def passo(self):
        img = self.capturar()
        if img is None:
            return 2.0
        if not self.cuidar_vida(img):
            return self.h.entre(0.4, 0.7)
        if self.ataque_ocupado():
            self.status(f"parado: Auto-ataque lutando  ·  ponto {self.i + 1}/{len(self.pontos)}", "ok")
            # a luta pode te puxar para fora da rota: o relógio de "perdido" recomeça depois
            self.perdido, self.perdido_desde = 0, None
            return self.h.entre(0.1, 0.18)
        return self.andar(img)

    # ----- vida -----
    def cuidar_vida(self, img):
        """Abaixo do alerta dá bip e não anda (devolve False). Curar é da função Cura."""
        v = vida(self.health, img)
        if v is None:
            return True
        pct = v * 100
        agora = time.monotonic()
        if pct < self.cfg["cavebot_alerta_pct"]:
            if agora - self.t_alerta > 4:
                self.t_alerta = agora
                tela.bip()
                self.log(f"vida baixa ({pct:.0f}%): parei de andar", "aviso")
            self.status(f"VIDA BAIXA {pct:.0f}%  ·  não ando até subir", "erro")
            return False
        return True

    # ----- andar (só teclado) -----
    def andar(self, img):
        """Um passo no teclado (WASD por padrão) na direção do próximo ponto da rota. O mouse fica
        livre para o loot do Auto-ataque: nada de clique no minimapa."""
        mm, _ = self.mini.recorte(img)
        if mm is None:
            self.status("não achei o Minimap (painel aberto na esquerda?)  ·  esperando", "aviso")
            return 1.5
        d, sc = onde_esta(mm, self.pontos[self.i])
        if sc < MATCH_PONTO:
            novo = self.ponto_mais_perto(mm, MATCH_PONTO + 0.1)
            if novo is None:
                return self.perdido_sem_ponto(mm)
            self.log(f"ponto {self.i + 1} sumiu do minimapa; o mais perto é o {novo + 1}: sigo dele", "aviso")
            self.i, self.falhas_passo, self.desvios = novo, 0, 0
            self.perdido, self.perdido_desde = 0, None
            return 0.05
        if self.perdido_desde is not None:
            self.log("achei a rota de novo", "ok")
        self.perdido, self.perdido_desde = 0, None
        dist = math.hypot(*d)
        if dist <= self.cfg["cavebot_chegou"]:
            self.proximo()  # quase lá: já segue para o próximo, sem parar
            return 0.0
        self.status(f"andando para o ponto {self.i + 1}/{len(self.pontos)}", "ok")
        if self.falhas_passo >= 2:
            # a direção certa não anda (bicho, pedra, parede): contorna pelo outro eixo/lado
            self.desvios += 1
            if self.desvios > 3:
                self.log(f"não consigo chegar no ponto {self.i + 1}; pulando", "aviso")
                self.pulados += 1
                if self.pulados >= 3:
                    raise Parada("travado: pulei 3 pontos seguidos sem sair do lugar")
                self.proximo(pulou=True)
                return 0.1
            self.falhas_passo = 0
            if self.desviar(mm, d):
                return 0.0
            return self.h.entre(0.1, 0.2)
        # de vez em quando uma pausa curta andando, como uma pessoa
        if self.h.chance(float(self.cfg["distracao_chance"]) / 8):
            return self.h.entre(0.4, min(3.0, max(0.5, float(self.cfg["distracao_max"]) / 2)))
        if self.passo_tecla(mm, self.escolher(d)):
            self.falhas_passo = 0
            return 0.0
        self.falhas_passo += 1
        return self.h.entre(0.03, 0.08)

    # ----- teclas de andar -----
    def escolher(self, d):
        """Direção do próximo passo. Na diagonal sorteia o eixo pelo tamanho de cada lado (escadinha
        natural); lado com menos de meio tile não conta."""
        dx, dy = d
        meio = (self.px_tile or 8) / 2
        ax, ay = (abs(dx) if abs(dx) >= meio else 0), (abs(dy) if abs(dy) >= meio else 0)
        if ax == 0 and ay == 0:
            ax, ay = abs(dx), abs(dy)
        horizontal = self.h.chance(ax / max(1e-6, ax + ay))
        if horizontal:
            return "dir" if dx > 0 else "esq"
        return "baixo" if dy > 0 else "cima"

    @staticmethod
    def direcoes(d):
        """Direções em ordem de preferência: a do eixo maior, a do outro eixo, depois a de lado."""
        dx, dy = d
        hor = "dir" if dx > 0 else "esq"
        ver = "baixo" if dy > 0 else "cima"
        primeiro, segundo = (hor, ver) if abs(dx) >= abs(dy) else (ver, hor)
        oposto = {"dir": "esq", "esq": "dir", "cima": "baixo", "baixo": "cima"}
        return [primeiro, segundo, oposto[segundo]]

    def passo_tecla(self, mm, direcao):
        """Um passo. True se andou (o minimapa mexeu). Mede quantos px do minimapa = 1 tile."""
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            return False
        if not self.ctx.entrada.tecla(self.jogo, self.tecla_de(direcao)):
            return False
        self.somar("passos")
        # um tile leva ~0,25–0,35 s com speed ~350: olha no meio e, se ainda não mexeu, de novo
        for espera in (self.h.entre(0.16, 0.24), self.h.entre(0.1, 0.16)):
            if not self.esperar(espera):
                return False
            img = self.jogo.capturar()
            novo, _ = self.mini.recorte(img) if img is not None else (None, None)
            if novo is None:
                return False
            d, sc = onde_esta(novo, mm)
            andou = math.hypot(*d)
            if sc >= MATCH_PONTO and andou >= 1.5:
                self.amostras_tile.append(andou)
                self.amostras_tile = self.amostras_tile[-15:]
                self.px_tile = float(np.median(self.amostras_tile))
                return True
        return False

    def desviar(self, mm, d):
        """Tenta as outras direções; na que andar, dá mais 0–2 passos."""
        for direcao in self.direcoes(d)[1:]:
            if self.passo_tecla(mm, direcao):
                for _ in range(self.h.inteiro(0, 2)):
                    img = self.jogo.capturar()
                    mm2, _ = self.mini.recorte(img) if img is not None else (None, None)
                    if mm2 is None or not self.passo_tecla(mm2, direcao):
                        break
                return True
            img = self.jogo.capturar()
            mm2, _ = self.mini.recorte(img) if img is not None else (None, None)
            if mm2 is None:
                return False
            mm = mm2
        return False

    def perdido_sem_ponto(self, mm):
        """Nenhum ponto da rota no minimapa: bip, espera um pouco (sorteado) e procura de novo.
        Zoom mudou = desliga na hora dizendo o que fazer. Passou de `cavebot_perdido_seg` = desliga."""
        agora = time.monotonic()
        self.perdido += 1
        if self.perdido < 3:      # uma olhada ruim (efeito, painel piscando) não conta
            return self.h.entre(0.2, 0.4)
        if self.perdido_desde is None:
            self.perdido_desde = agora
            self.limite_perdido = self.cfg["cavebot_perdido_seg"] * self.h.entre(0.9, 1.15)
            tela.bip()
            self.log("perdi a rota: nenhum ponto aparece no minimapa; procurando...", "aviso")
            f = zoom_mudou(mm, self.pontos)
            if f is not None:
                raise Parada(texto_zoom(f))
        passou = agora - self.perdido_desde
        if passou > self.limite_perdido:
            f = zoom_mudou(mm, self.pontos)
            raise Parada(texto_zoom(f) if f is not None else
                         f"perdi a rota há {passou:.0f} s: nenhum ponto gravado aparece no minimapa "
                         "(outro andar? longe da cave?)")
        self.status(f"PERDIDO há {passou:.0f} s  ·  procurando a rota no minimapa", "erro")
        return self.h.entre(0.5, 0.9)

    def proximo(self, pulou=False):
        if not pulou:
            self.pulados = 0
        self.i = (self.i + 1) % len(self.pontos)
        self.falhas_passo = 0
        self.desvios = 0
        if self.i == 0:
            self.voltas += 1
            self.somar("voltas")


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    mm, area = Minimapa().recorte(img)
    print(f"minimapa: {area if area else 'NÃO ACHEI (título Minimap)'}")
    v = vida(LeitorMana(), img)
    print(f"vida: {'?' if v is None else f'{v * 100:.0f}%'}")
    pontos = carregar_rota()
    if not pontos:
        print("rota: nenhuma gravada")
    elif mm is not None:
        vis = [(i + 1, onde_esta(mm, p)) for i, p in enumerate(pontos)]
        vis = [(i, d) for i, (d, sc) in vis if sc >= MATCH_PONTO]
        print(f"rota: {len(pontos)} pontos; no minimapa agora: {vis[:6] or 'nenhum'}")
        if not vis:
            f = zoom_mudou(mm, pontos)
            print(f"zoom: {texto_zoom(f) if f is not None else 'não deu para dizer (longe da rota?)'}")
