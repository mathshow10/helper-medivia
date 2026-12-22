"""Loot do corpo: depois que o Auto-ataque mata o bicho, anda até o corpo, clica com o botão direito
nele (loot) e a faca da "Pele ao lootear" (tecla X) sai logo em seguida.

Função própria, de propósito: o Auto-ataque continua só atacando e contando mortes. Ligada, ela
assume o corpo no lugar do loot embutido do Auto-ataque (que fica como estava para quem não a usa).

- O Auto-ataque avisa onde estava o alvo quando ele morre (`corpo_morreu`).
- Padrão (corpo_andar = 0): clica com o direito já de longe e o jogo leva o personagem até o corpo,
  fluido. O helper espera parar, mede onde o corpo ficou e só então manda a faca.
- corpo_andar = 1: anda nas teclas. Anda fluido: segura a tecla por vários tiles de uma vez e só confere a tela no fim de cada trecho.
- Corpo mais longe que `corpo_dist` tiles: deixa pra lá. Até lá: anda no teclado (as mesmas teclas do
  Cavebot, `cavebot_teclas`) até ficar colado nele; passo que não anda tenta o outro eixo, 4 falhas
  seguidas = desiste e conta "corpos inalcançáveis".
- Mouse seu ocupado ou Cura em emergência: espera até LOOT_TENTAR s em vez de perder o corpo. O clique
  que falha é repetido uma vez.
- Com a Pele ao lootear ligada, o corpo leva a faca depois do clique (ela já espera o servidor).
- O Cavebot não anda enquanto isso (ocupado()).
"""
import queue
import time

from .ataque import LacoRapido, SEGURAR_CAVEBOT
from .base import Funcao
from .pele import ComMapa, mapa_mexeu, quanto_andou

PASSO = {"cima": (0, -1), "baixo": (0, 1), "esq": (-1, 0), "dir": (1, 0)}
LOOT_TENTAR = 2.5     # s esperando o mouse ficar livre antes de desistir do corpo
VALE_ALVO = 1.2       # s: o tile do alvo só vale se foi visto há menos que isso


def distancia(t):
    return max(abs(t[0]), abs(t[1]))


class LootCorpo(ComMapa, LacoRapido, Funcao):
    chave = "loot_corpo"
    nome = "Loot do corpo"
    aba = "cacada"
    conflitos = ("offline",)
    descricao = ("Depois que o Auto-ataque mata o bicho: anda até o corpo, clique direito (loot) e a "
                 "faca da Pele ao lootear. Ligue junto com o Auto-ataque.")
    ajustes = [
        ["Ir até corpos a no máximo", "corpo_dist", "tiles de você"],
        ["Tempo por tile ao andar", "corpo_passo", "s (começa assim e se ajusta sozinho)"],
        ["Como chegar no corpo", "corpo_andar", "(0 = clica de longe e o jogo anda sozinho, 1 = anda nas teclas)"],
        ["~Precisa do Auto-ataque ligado (é ele que vê o bicho morrer). Para tirar a pele, ligue a "
         "Pele ao lootear. Anda nas teclas do Cavebot (cavebot_teclas)."],
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.ocupado_ate = 0.0
        self.fila_corpos = queue.Queue()

    def ocupado(self):
        return self.ligada and not self.ctx.pausado.is_set() and time.monotonic() < self.ocupado_ate

    def preparar(self):
        self.mapa = None
        self.t_mapa = 0.0
        self.ultimo_status = None
        self.seg = float(self.cfg["corpo_passo"])   # s por tile (se ajusta andando)
        while not self.fila_corpos.empty():
            self.fila_corpos.get_nowait()

    def detalhes(self):
        return []

    def conferir_valores(self):
        at = self.outra("ataque")
        if at is not None and not at.ligada:
            return ["o Auto-ataque está desligado: ninguém avisa quando o bicho morre"]
        return []

    # ----- chamado pelo Auto-ataque (thread dele) -----
    def corpo_morreu(self, tile, visto_em):
        if tile is None or time.monotonic() - visto_em > VALE_ALVO:
            return
        self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
        self.fila_corpos.put(tile)

    # ----- ação -----
    def mouse_livre(self):
        cura = self.outra("cura")
        return not ((cura is not None and cura.ligada and cura.emergencia()) or self.ctx.entrada.mouse_ocupado())

    def ir_ao_corpo(self, t):
        """Anda até ficar colado no corpo em t = (dx, dy). Devolve o tile dele agora ou None.

        Fluido: em cada "perna" segura a tecla do eixo maior pelo tempo de vários tiles (sem parar a
        cada tile) e só olha a tela no fim da perna (quanto_andou mede quantos tiles andou e calibra
        o tempo por tile). Falta 1 tile ou a perna não andou: um toque só, como antes."""
        falhas = 0
        for _ in range(10):
            if distancia(t) <= 1:
                return t
            if self.parar.is_set() or self.ctx.pausado.is_set():
                return None
            self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT + 1.0
            dx, dy = t
            hor = ("dir" if dx > 0 else "esq") if dx else None
            ver = ("baixo" if dy > 0 else "cima") if dy else None
            opcoes = [d for d in ((hor, ver) if abs(dx) >= abs(dy) else (ver, hor)) if d]
            direcao = opcoes[falhas % len(opcoes)]
            mx, my = PASSO[direcao]
            falta = max(1, (abs(dx) if mx else abs(dy)) - 1)   # anda só até ficar colado
            antes = self.jogo.capturar()
            if antes is None or self.mapa is None:
                return None
            self.status(f"indo até o corpo no tile {dx:+d},{dy:+d}", "aviso")
            if not self.esperar(self.h.entre(0.02, 0.07)):
                return None
            tecla = self.tecla_de(direcao)
            t0 = time.monotonic()
            # segura um pouco MENOS que o trecho todo (melhor ficar curto e dar mais um toque do que passar do corpo)
            if falta >= 2 and self.ctx.entrada.segurar_tecla(self.jogo, tecla, (falta - 0.5) * self.seg):
                pass
            elif not self.ctx.entrada.tecla(self.jogo, tecla):
                falhas += 1
                continue
            duracao = time.monotonic() - t0
            depois = self.esperar_parar(antes)   # só mede com o personagem parado (andando o mapa está no meio do tile)
            if depois is None:
                return None
            andou = quanto_andou(antes, depois, self.mapa, alcance=min(6, falta + 2))
            if andou is None:
                if not mapa_mexeu(antes, depois, self.mapa):
                    andou = (0, 0)          # nada mudou: não andou
                else:                       # mudou mas não sei quanto: não adivinho, paro em vez de ficar perdido
                    self.somar("corpos perdidos (não medi)")
                    self.log("não consegui medir quanto andei até o corpo: parei para não me perder", "aviso")
                    return None
            n = andou[0] * mx + andou[1] * my          # tiles andados na direção da perna
            self.log(f"corpo {dx:+d},{dy:+d}: {direcao} x{falta} -> andei {andou[0]:+d},{andou[1]:+d}", "info")
            if n <= 0:
                falhas += 1
                self.somar("passos que não andaram")
                if andou != (0, 0):          # andou para o lado errado: atualiza onde o corpo está
                    t = (t[0] - andou[0], t[1] - andou[1])
                if falhas >= 4:
                    self.somar("corpos inalcançáveis")
                    self.log(f"não consegui chegar no corpo do tile {t[0]:+d},{t[1]:+d}", "aviso")
                    return None
                continue
            falhas = 0
            self.somar("passos até o corpo", n)
            if falta >= 2:   # calibra: segundos por tile medidos nesta perna (média com o que já tinha)
                self.seg = min(0.6, max(0.1, 0.5 * self.seg + 0.5 * duracao / max(0.5, n - 0.5)))
            t = (t[0] - andou[0], t[1] - andou[1])
        return t if distancia(t) <= 1 else None

    def esperar_parar(self, ref):
        """Espera o mapa parar de mexer (2 olhadas seguidas iguais) e devolve a captura parada, ou None."""
        t0 = time.monotonic()
        ult, parado = ref, 0
        while time.monotonic() - t0 < 2.5:
            if not self.esperar(0.12):
                return None
            agora = self.jogo.capturar()
            if agora is None:
                return None
            parado = 0 if mapa_mexeu(ult, agora, self.mapa) else parado + 1
            ult = agora
            if parado >= 2 or (parado >= 1 and time.monotonic() - t0 > 0.5):
                break
        return ult

    def lootear(self, t):
        if distancia(t) > self.cfg["corpo_dist"]:
            self.somar("corpos longe")
            return
        fim = time.monotonic() + LOOT_TENTAR
        while not self.mouse_livre():
            if time.monotonic() > fim or not self.esperar(0.15):
                self.somar("corpos perdidos (mouse ocupado)")
                return
            self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
        img = self.jogo.capturar()
        if img is None or self.achar_mapa(img) is None:
            self.somar("corpos perdidos (sem mapa)")
            return
        longe = distancia(t) > 1
        if longe and self.cfg["corpo_andar"] == 1:     # andar nas teclas até ficar colado
            t = self.ir_ao_corpo(t)
            if t is None:
                return
            longe = False
        x0, y0, x1, y1 = self.mapa.tile(*t)
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            return
        self.status(f"looteando corpo no tile {t[0]:+d},{t[1]:+d}", "aviso")
        cx, cy, raio = (x0 + x1) / 2, (y0 + y1) / 2, max(2, int(self.mapa.tw * 0.15))
        antes = self.jogo.capturar()
        ok = self.ctx.entrada.clique_direito(self.jogo, cx, cy, raio)
        if not ok and self.esperar(self.h.entre(0.25, 0.45)) and self.mouse_livre():
            ok = self.ctx.entrada.clique_direito(self.jogo, cx, cy, raio)
        if not ok:
            self.somar("corpos perdidos (clique falhou)")
            return
        self.somar("loot")
        self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
        if longe:   # o jogo anda sozinho até o corpo ao clicar de longe: espera chegar e acha o corpo de novo
            t = self.esperar_chegar(antes, t)
            if t is None:
                return
            x0, y0, x1, y1 = self.mapa.tile(*t)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        pl = self.outra("pele_loot")
        if pl is not None and pl.ligada:
            pl.depois_do_loot_do_helper(cx, cy, raio, t)

    def esperar_chegar(self, antes, t):
        """Depois do clique de longe o personagem anda sozinho. Espera o mapa parar e devolve onde o
        corpo está agora em relação a você (None se não deu para medir)."""
        t0 = time.monotonic()
        limite = t0 + 0.6 * distancia(t) + 1.5
        ult, viu, parado = (antes if antes is not None else self.jogo.capturar()), False, 0
        while time.monotonic() < limite:
            self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
            if not self.esperar(0.12):
                return None
            agora = self.jogo.capturar()
            if agora is None:
                return None
            if mapa_mexeu(ult, agora, self.mapa):
                viu, parado = True, 0
            else:
                parado += 1
            ult = agora
            if (viu and parado >= 2) or (not viu and time.monotonic() - t0 > 0.6):
                break
        andou = quanto_andou(antes, ult, self.mapa, alcance=min(7, distancia(t) + 1))
        if andou is None:
            self.somar("faca: não medi a chegada")
            self.log("não consegui medir onde o corpo ficou depois de andar: sem faca neste", "aviso")
            return None
        return (t[0] - andou[0], t[1] - andou[1])

    # ----- laço -----
    def passo(self):
        if not self.jogo.achar():
            self.status("não achei o jogo aberto  ·  esperando", "aviso")
            return 2.0
        try:
            t = self.fila_corpos.get(timeout=0.25)
        except queue.Empty:
            if self.ultimo_status != "esperando":
                self.ultimo_status = "esperando"
                self.status("esperando um corpo", "ok")
            return 0
        self.ultimo_status = None
        self.lootear(t)
        return 0.05


def testar(janela="Medivia"):
    print("Loot do corpo: sem leitura própria (usa o aviso de morte do Auto-ataque)")
