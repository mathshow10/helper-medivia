"""Ethereal Spear: lê as cargas da spear no slot de arma e conjura outra quando precisa.

O limite de cargas é sorteado entre limite_min e limite_max a cada spear nova.
Arquivos: recursos/spear_ref.png (imagem da spear), recursos/inventory_ref.png (título do
Inventory, usado de âncora) e recursos/digits.json (dígitos 0–9 da fonte
do client, tirados a 1920x1080 com escala 132%; mudou resolução/escala, precisa refazer).
"""
import json
from collections import deque

import numpy as np

from .. import tela
from ..config import RECURSOS
from ..ocr import agrupar_colunas
from .base import Funcao, Parada

BRILHO = 150          # pixel de número: os 3 canais acima disso (o ciano da spear fica de fora)
MATCH_SPEAR = 0.75
# o efeito mágico que pisca por cima das spears derruba o score para ~0.56 (fundo fica em ~0.46):
# entre MATCH_SPEAR_FRACO e MATCH_SPEAR só conta como spear se o número de cargas for lido
MATCH_SPEAR_FRACO = 0.5
MATCH_INVENTORY = 0.85
MAO = (9, 80)         # posição da spear na mão em relação ao título "Inventory"
DIG_H, DIG_W = 10, 7
DIG_ALTURA_MIN = 6    # grupo mais baixo que isso não é dígito (pontinhos do desenho do item)
DIST_MAX = 6         # pixels diferentes aceitos ao comparar um dígito
VAZIA_SEGUIDAS = 2    # rodadas seguidas vendo a mão vazia antes de puxar da mochila (09/12: o efeito
                      # da magia/ataque cobriu a spear e o helper trocou uma spear de 1446 cargas)
INV_CAIXA = (-20, 0, 200, 160)  # (x0, y0, x1, y1) da caixa do Inventory em relação ao título


class LeitorSpear:
    """Acha o título "Inventory" e olha só o espaço da mão logo abaixo dele.

    Assim spears guardadas na Backpack nunca são confundidas com a que está na mão.
    """

    def __init__(self):
        self.inv = None
        self.mao = None
        self.ref = tela.carregar_imagem(RECURSOS / "spear_ref.png")
        dig = json.loads((RECURSOS / "digits.json").read_text(encoding="utf-8"))
        self.nomes = list(dig)
        # todos os modelos numa matriz (N, 10, 7) de booleanos: compara tudo de uma vez
        self.modelos = np.stack([np.array(dig[d], np.float32) > BRILHO for d in self.nomes])
        self.loc_inv = tela.Localizador(tela.carregar_imagem(RECURSOS / "inventory_ref.png"),
                                        MATCH_INVENTORY, area_frac=(0.55, 0, 1, 1), margem=40,
                                        tela_toda=True)

    def ler(self, img):
        """(presente, cargas ou None, texto lido, posição). presente = None: não achei o Inventory."""
        inv, _ = self.loc_inv.buscar(img)
        self.inv = inv
        if inv is None:
            return None, None, "", None
        ex, ey = inv[0] + MAO[0], inv[1] + MAO[1]
        self.mao = (ex, ey)  # canto da spear na mão (vale mesmo com a mão vazia)
        h, w = self.ref.shape[:2]
        pos, sc = tela.achar(img, self.ref, (ex - 12, ey - 12, ex + w + 12, ey + h + 12))
        if sc < MATCH_SPEAR_FRACO:
            return False, None, "", None
        cargas, texto = self.ler_cargas(img, pos)
        if sc < MATCH_SPEAR and cargas is None:
            return False, None, "", None  # score fraco e sem número: não é spear
        return True, cargas, texto, pos

    def reservas(self, img):
        """Spears guardadas nos containers abertos (fora do Inventory): lista de (cargas, (x, y)).

        Cargas pode ser None quando o número não deu pra ler (a spear recém-feita pisca).
        Chamar depois de ler(), que acha o Inventory.
        """
        H, W = img.shape[:2]
        achadas = []
        for x, y, sc in tela.achar_todos(img, self.ref, MATCH_SPEAR_FRACO, (int(W * 0.55), 0, W, H)):
            if self.no_inventory(x, y):
                continue  # é a da mão (ou outra coisa no Inventory)
            cargas, _ = self.ler_cargas(img, (x, y), slot=True)
            if sc < MATCH_SPEAR and cargas is None:
                continue  # score fraco (spear piscando?) e sem número
            achadas.append((cargas, (x, y)))
        return achadas

    def no_inventory(self, x, y):
        """True se (x, y) cai dentro da caixa do Inventory (achada na última leitura)."""
        if self.inv is None:
            return False
        ix, iy = self.inv
        a, b, c, d = INV_CAIXA
        return ix + a <= x <= ix + c and iy + b <= y <= iy + d

    def ler_cargas(self, img, pos, slot=False):
        """Número embaixo da spear. slot=True: só a largura do slot (na mochila os slots são colados)."""
        x, y = pos
        # faixa dos números: logo abaixo da haste da spear
        if slot:
            bgr, _, _ = tela.recorte(img, x - 2, y + 18, x + 31, y + 29)
        else:
            bgr, _, _ = tela.recorte(img, x - 12, y + 18, x + 36, y + 29)
        bgr = bgr.astype(np.int16)
        faixa = bgr.min(axis=2)
        faixa[(bgr.max(axis=2) - faixa) >= 50] = 0  # tira pixels coloridos (haste ciano)
        aceso = faixa > BRILHO
        # só grupos da altura de um dígito: as penas das flechas (15/12) deixam pontinhos claros de
        # 1-2 linhas na faixa do número, que eram lidos como "????" antes do número de verdade
        grupos = []
        for a, b in agrupar_colunas(aceso):
            linhas = np.flatnonzero(aceso[:, a:b + 1].any(axis=1))
            if linhas[-1] - linhas[0] + 1 >= DIG_ALTURA_MIN:
                grupos.append((a, b, int(linhas[0])))
        if not grupos:
            return None, ""
        topo = min(g[2] for g in grupos)
        grupos = [(a, b) for a, b, _ in grupos]
        texto = ""
        for a, b in grupos:
            if b - a > DIG_W:  # largo demais: não é número
                return None, texto + "?"
            texto += self._reconhecer(aceso, a, topo)
        if not texto or "?" in texto:
            return None, texto
        return int(texto), texto

    def _reconhecer(self, aceso, a, topo):
        melhor, dist_melhor = "?", 10 ** 9
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                xx, yy = a - 1 + dx, topo - 1 + dy
                if xx < 0 or yy < 0:
                    continue
                patch = aceso[yy:yy + DIG_H, xx:xx + DIG_W]
                if patch.shape != (DIG_H, DIG_W):
                    continue
                dist = (self.modelos != patch).sum(axis=(1, 2))
                i = int(dist.argmin())
                if dist[i] < dist_melhor:
                    melhor, dist_melhor = self.nomes[i], int(dist[i])
        return melhor if dist_melhor <= DIST_MAX else "?"


class Spear(Funcao):
    chave = "spear"
    CRITICA = True
    conflitos = ("offline",)  # as duas mexem na spear da mão
    nome = "Ethereal Spear"
    descricao = ("Troca a spear quando a da mão acaba: primeiro puxa uma da mochila; sem nenhuma "
                 "guardada, faz uma nova com a magia.")
    # cada linha vira uma frase no cartão; textos ficam como texto e chaves do config viram caixinhas
    ajustes = [
        ["~Com spear na mochila: usa a da mão até acabar e puxa a com mais cargas."],
        ["Sem spear na mochila: fazer nova com entre", "limite_min", "e", "limite_max", "cargas"],
        ["~O número certo é sorteado de novo a cada spear."],
        ["Tecla da magia:", "tecla"],
    ]

    def preparar(self):
        self.leitor = LeitorSpear()
        self.tentativas = 0
        self.falhas_puxar = 0
        self.vazia = 0            # rodadas seguidas com a mão vazia
        self.ultimo_n = None
        self.ultima_situacao = None
        self.ultima_reserva = None
        self.hist_reserva = deque(maxlen=3)
        self.novo_limite()

    def detalhes(self):
        if not hasattr(self, "alvo"):
            return []
        a, b = self.cfg.faixa("limite_min", "limite_max")
        return [f"Sem spear na mochila, refaz quando a da mão chegar em {self.alvo} cargas "
                f"(sorteado entre {a} e {b})"]

    def novo_limite(self, motivo=""):
        a, b = self.cfg.faixa("limite_min", "limite_max")
        self.alvo = self.h.inteiro(a, b)
        self.log(f"{motivo}limite desta spear (se não tiver na mochila): {self.alvo} (faixa {a}–{b})")

    def ao_mudar_config(self, chave):
        if chave in ("limite_min", "limite_max") and self.ligada:
            self.novo_limite("config mudou. ")

    def ler_confirmado(self, tentativas=6):
        """Lê até duas leituras seguidas concordarem (a animação de ataque às vezes cobre o número).

        Devolve (presente, cargas, texto, reservas) ou None se não deu pra ver o jogo/Inventory.
        """
        r = self.ler_ate_bater(lambda img: self.leitor.ler(img)[:3], self.leitor.reservas, tentativas)
        if r is None:
            return None
        presente, cargas, texto, reservas, bateu = r
        return presente, (cargas if bateu or not presente else None), texto, reservas

    def puxar(self, reservas, motivo):
        """Arrasta a spear da mochila com mais cargas para a mão e confere se deu certo."""
        if self.falhas_puxar >= self.cfg["max_tentativas"]:
            raise Parada(f"tentei puxar {self.falhas_puxar}x a spear da mochila e não foi pra mão. "
                         "Confira se a mochila está visível e a mão livre.")
        cargas, (x, y) = max(reservas, key=lambda r: r[0] or 0)
        mx, my = self.leitor.mao
        self.status(f"{motivo}  ·  puxando spear da mochila", "aviso")
        if not self.arrastar(x + 15, y + 7, mx + 15, my + 7, raio=4):
            return 1.0
        if not self.esperar(self.h.entre(0.6, 1.0)):
            return 0
        lido = self.ler_confirmado()
        if lido and lido[0] and lido[1]:
            self.falhas_puxar = 0
            self.log(f"{motivo}: puxei da mochila a spear com {lido[1]} cargas", "ok")
            self.somar("da mochila")
            return 0.5
        self.falhas_puxar += 1
        self.log(f"puxei da mochila mas a mão não mudou (tentativa {self.falhas_puxar})", "aviso")
        return 1.0

    def passo(self):
        tecla = self.cfg["tecla"].upper()
        lido = self.ler_confirmado()
        if lido is None:  # jogo fechado/minimizado ou Inventory fechado: o status já explica
            return 3.0
        presente, cargas, texto, reservas = lido
        if cargas == 0:
            presente = False  # zerou: conta como acabou

        # a spear recém-feita pisca e às vezes some de uma leitura: mostra o maior das últimas
        self.hist_reserva.append(len(reservas))
        n_res = max(self.hist_reserva)
        if n_res != self.ultima_reserva:
            self.log(f"spears na mochila: {n_res}")
            self.ultima_reserva = n_res

        if cargas:
            self.vazia = 0
            self.falhas_puxar = 0  # spear boa na mão: falha antiga de puxar não conta mais
            if self.ultimo_n is not None and cargas > self.ultimo_n + 50:
                self.somar("spears")
                self.novo_limite(f"spear nova ({cargas}). ")
            self.ultimo_n = cargas
            info = f"{cargas} cargas"
        elif presente:
            info = f"não consegui ler ('{texto}')"
        else:
            info = "sem spear na mão"

        situacao = "ok" if cargas else info  # no registro só entra mudança de situação
        if situacao != self.ultima_situacao:
            self.log(info, "info" if cargas else "aviso")
            self.ultima_situacao = situacao

        # com spear na mochila, a da mão vai até acabar; sem, vale o limite sorteado
        if reservas:
            if presente:
                self.tentativas = 0
                self.status(f"{info}  ·  {n_res} na mochila, troca quando acabar", "ok")
                return self.cfg["intervalo"]
            self.vazia = 0 if presente else self.vazia + 1
            if self.vazia < VAZIA_SEGUIDAS:
                self.status(f"{info}  ·  confirmando antes de trocar", "aviso")
                return 0.8
            self.vazia = 0
            self.ultimo_n = 0
            return self.puxar(reservas, "spear da mão acabou")

        precisa = (not presente) or (cargas is not None and cargas <= self.alvo)
        if not precisa:
            self.tentativas = 0
            self.status(f"{info}  ·  mochila vazia, refaz em {self.alvo}", "ok")
            return self.cfg["intervalo"]

        if self.tentativas >= self.cfg["max_tentativas"]:
            raise Parada(f"{self.tentativas}x {tecla} sem resolver. Confira mana / hotkey.")
        motivo = "sem spear" if not presente else f"{cargas} ≤ {self.alvo}"
        if tecla.strip() == "-":  # sem magia de conjurar (11/12: spear infinita): só mostra
            self.status(f"{motivo}  ·  sem hotkey de conjurar (-)", "aviso")
            return self.cfg["intervalo"]
        self.status(f"{motivo}  ·  apertando {tecla}", "aviso")
        ok = self.apertar_magia("tecla")
        if ok is None:
            self.status(f"{motivo}  ·  esperando a vez (outra magia)", "aviso")
            return self.h.entre(0.2, 0.4)
        if ok:
            self.log(f"{motivo}: apertei {tecla}")
            self.tentativas += 1
            self.somar(tecla)
            return self.cfg["espera_apos_tecla"]
        return 1.0


def testar(janela="Medivia"):
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    L = LeitorSpear()
    presente, cargas, texto, pos = L.ler(img)
    if presente is None:
        print("não achei o Inventory aberto no jogo")
        return
    print(f"spear: {'sim' if presente else 'NÃO'}  posição: {pos}  cargas: {cargas}  (lido: '{texto}')")
    print(f"na mochila: {[c for c, _ in L.reservas(img)]}")
