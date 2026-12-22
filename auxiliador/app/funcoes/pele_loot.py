"""Pele ao lootear: você dá clique direito num corpo para lootear e o helper aperta a hotkey de
tirar pele (hotkey da faca, `pele_tecla`) logo em seguida, com o mouse ainda em cima do corpo.

Como vigia o mouse:
- Só LÊ o estado do botão direito (GetAsyncKeyState) umas 60-80 vezes por segundo. Não instala
  gancho de mouse nenhum, então não tem como travar ou atrasar o mouse no resto do PC.
- Só conta o clique com o jogo em foco (antes e depois do clique) e sem shift/ctrl/alt nem o botão
  esquerdo junto. Clique segurado (mais de ~0,45 s) não conta.
- Só conta clique no mapa (game window), num tile até `pele_loot_dist` de você. Clique na mochila,
  na Battlelist, no chat etc. fica de fora.
- Tile com bicho vivo (a barra de vida aparece em cima dele) não conta: aí o clique direito era para
  atacar, não para lootear. O seu próprio tile também cai aqui (você tem barra de vida).
- Clique do próprio helper (Auto-ataque, Comida...) não conta.
- Depois do clique espera ESPERA_SERVIDOR (o servidor ignora a faca logo depois de abrir o corpo)
  mais um atraso sorteado (`pele_loot_atraso_min`..`max`) e só aperta se o mouse
  ainda está no mesmo tile. Uma faca por vez (intervalo mínimo sorteado entre eles).
- Com o Auto-ataque lootando sozinho (ataque_lootear = 1), o corpo que ele abriu também leva a faca.
"""
import time
from dataclasses import dataclass

from .base import Funcao
from .pele import ComMapa, tem_criatura

VK_LBUTTON, VK_RBUTTON = 0x01, 0x02
VK_SHIFT, VK_CONTROL, VK_ALT = 0x10, 0x11, 0x12
SEGURADO_MAX = 0.45            # s com o botão apertado: mais que isso é arrasto/segurar, não clique
OLHAR = (0.010, 0.017)         # s entre olhadas no botão (sorteado)
INTERVALO_F10 = (0.6, 1.0)     # s mínimo entre duas facas (sorteado a cada vez)
# O servidor ignora (sem mensagem nenhuma) um "usar com" que chega logo depois de abrir o corpo:
# a faca a 0,08-0,22 s do clique direito nunca tirava a pele, e o X apertado na mão (bem depois)
# tirava. Por isso a faca espera este tanto ALÉM do atraso sorteado (pele_loot_atraso_min..max).
ESPERA_SERVIDOR = 0.30


@dataclass
class Clique:
    """Um clique direito seu, do jeito que o helper viu."""
    t_desce: float
    t_sobe: float = None
    tile: tuple = None          # tile do mapa (dx, dy) em relação a você, ou None (fora do mapa)
    foco: bool = True           # jogo em foco ao apertar e ao soltar
    helper: bool = False        # o helper estava mexendo no mouse na hora
    junto: bool = False         # shift/ctrl/alt ou botão esquerdo apertado junto
    vivo: bool = False          # bicho vivo (barra de vida) no tile


def motivo_ignorar(c, dist_max, t_ultimo_f10, intervalo):
    """None se o clique é de lootear e merece a faca; senão um texto curto dizendo por que não."""
    if c.helper:
        return "clique do helper"
    if not c.foco:
        return "jogo fora de foco"
    if c.junto:
        return "com shift/ctrl/alt ou botão esquerdo"
    if c.t_sobe is None or c.t_sobe - c.t_desce > SEGURADO_MAX:
        return "botão segurado"
    if c.tile is None:
        return "fora do mapa"
    if max(abs(c.tile[0]), abs(c.tile[1])) > dist_max:
        return "longe"
    if c.vivo:
        return "bicho vivo no tile (ataque)"
    if c.t_sobe - t_ultimo_f10 < intervalo:
        return "faca de agora há pouco"
    return None


class PeleLoot(ComMapa, Funcao):
    chave = "pele_loot"
    nome = "Pele ao lootear"
    aba = "cacada"
    descricao = ("Você dá clique direito num corpo para lootear e o helper aperta a hotkey de tirar pele "
                 "logo depois, com o mouse ainda no corpo. Só com o jogo em foco.")
    ajustes = [
        ["Hotkey de tirar pele (mira no corpo)", "pele_tecla"],
        ["Esperar entre", "pele_loot_atraso_min", "e", "pele_loot_atraso_max", "s a mais depois do clique (sorteado; já espera 0,3 s fixo)"],
        ["Só corpo até", "pele_loot_dist", "tiles de você (1 = do seu lado)"],
        ["~Não dispara em clique fora do mapa, em bicho vivo (atacar), com shift/ctrl/alt, segurado "
         "ou com o jogo fora de foco. Só lê o botão do mouse, sem gancho: não pesa no PC."],
    ]
    avisos_junto = (("pele", "as duas apertam a faca; deixe só uma ligada para não repetir no mesmo corpo."),)

    def preparar(self):
        self.mapa = None
        self.t_mapa = 0.0
        self.aberto = None        # Clique com o botão ainda apertado
        self.antes = False        # botão direito apertado na olhada anterior
        self.t_f10 = 0.0
        self.intervalo = self.h.entre(*INTERVALO_F10)
        self.ultimo_status = None

    def conferir_valores(self):
        if self.cfg["pele_loot_atraso_min"] > self.cfg["pele_loot_atraso_max"]:
            return ["o atraso mínimo está maior que o máximo (vale o sorteio entre os dois mesmo assim)"]
        return []

    # ----- leitura do seu clique -----
    def tile_do_cursor(self):
        """(tile, vivo) do ponto onde o cursor está, ou (None, False) fora do mapa/sem jogo."""
        p = self.jogo.da_tela(*self.ctx.entrada.cursor())
        if p is None:
            return None, False
        img = self.jogo.capturar()
        if img is None or self.achar_mapa(img) is None:
            return None, False
        t = self.mapa.tile_do_ponto(*p)
        if t is None:
            return None, False
        return t, tem_criatura(img, self.mapa, *t)

    def apertou(self):
        e = self.ctx.entrada
        c = Clique(t_desce=time.monotonic())
        c.helper = e.ocupada()
        c.foco = self.jogo.em_foco()
        c.junto = any(e.apertado(v) for v in (VK_LBUTTON, VK_SHIFT, VK_CONTROL, VK_ALT))
        if c.foco and not c.helper and not c.junto:
            c.tile, c.vivo = self.tile_do_cursor()
        return c

    def soltou(self, c):
        e = self.ctx.entrada
        c.t_sobe = time.monotonic()
        c.foco = c.foco and self.jogo.em_foco()
        c.junto = c.junto or any(e.apertado(v) for v in (VK_LBUTTON, VK_SHIFT, VK_CONTROL, VK_ALT))
        motivo = motivo_ignorar(c, self.cfg["pele_loot_dist"], self.t_f10, self.intervalo)
        if motivo is None:
            self.esfolar(c)
        elif c.tile is not None and motivo not in ("fora do mapa",):
            self.somar(f"ignorado: {motivo}")

    def ainda_no_tile(self, tile):
        p = self.jogo.da_tela(*self.ctx.entrada.cursor())
        return p is not None and self.mapa is not None and self.mapa.tile_do_ponto(*p) == tile

    # ----- ação -----
    def esfolar(self, c):
        a, b = self.cfg.faixa("pele_loot_atraso_min", "pele_loot_atraso_max")
        if not self.esperar(ESPERA_SERVIDOR + self.h.entre(a, b)) or self.ctx.pausado.is_set():
            return
        if self.ctx.entrada.apertado(VK_RBUTTON) or not self.ainda_no_tile(c.tile):
            self.somar("ignorado: mouse saiu do corpo")
            return
        if self.ctx.entrada.tecla_em_foco(self.jogo, self.cfg["pele_tecla"]):
            self.t_f10 = time.monotonic()
            self.intervalo = self.h.entre(*INTERVALO_F10)
            self.somar("faca depois do loot")
            self.log(f"faca no corpo do tile {c.tile[0]:+d},{c.tile[1]:+d}", "ok")

    def depois_do_loot_do_helper(self, x, y, raio, tile):
        """O Auto-ataque acabou de abrir o corpo em (x, y): leva a faca também (roda na thread dele)."""
        if not self.ligada or self.ctx.pausado.is_set():
            return
        if max(abs(tile[0]), abs(tile[1])) > self.cfg["pele_loot_dist"]:
            self.somar("faca: corpo longe")
            self.log(f"corpo a {max(abs(tile[0]), abs(tile[1]))} tiles: sem faca (aumente 'Só corpo até', hoje "
                     f"{self.cfg['pele_loot_dist']})", "aviso")
            return  # longe: o personagem ainda vai andar até o corpo
        a, b = self.cfg.faixa("pele_loot_atraso_min", "pele_loot_atraso_max")
        time.sleep(ESPERA_SERVIDOR + self.h.entre(a, b) + self.h.entre(0.05, 0.15))
        if self.ctx.entrada.mouse_ocupado():
            return
        if self.ctx.entrada.tecla_no_ponto(self.jogo, x, y, self.cfg["pele_tecla"], raio=raio):
            self.t_f10 = time.monotonic()
            self.somar("faca depois do loot")

    # ----- laço -----
    def passo(self):
        """Olha o botão direito por ~1 s seguidos (sem a pausa de distração do laço normal, que
        perderia cliques) e devolve 0 para voltar logo."""
        fim = time.monotonic() + self.h.entre(0.8, 1.2)
        e = self.ctx.entrada
        if not self.jogo.achar():
            self.status("não achei o jogo aberto  ·  esperando", "aviso")
            self.aberto, self.antes = None, False
            return 2.0
        if self.mapa is None or time.monotonic() - self.t_mapa > self.VALIDADE_MAPA:
            # acha a borda do mapa antes do clique: na hora do clique pode ter algo cobrindo ela
            img = self.jogo.capturar()
            if img is not None:
                self.achar_mapa(img)
        if self.mapa is None:
            self.status("não achei o mapa do jogo (borda preta do game window)  ·  esperando", "aviso")
            return 1.0
        texto = "esperando seu clique direito num corpo" if self.jogo.em_foco() else "jogo fora de foco  ·  parado"
        if texto != self.ultimo_status:
            self.ultimo_status = texto
            self.status(texto, "ok")
        while time.monotonic() < fim and not self.parar.is_set() and not self.ctx.pausado.is_set():
            agora = e.apertado(VK_RBUTTON)
            if agora and not self.antes:
                self.aberto = self.apertou()
            elif not agora and self.antes and self.aberto is not None:
                c, self.aberto = self.aberto, None
                self.soltou(c)
            self.antes = agora
            self.parar.wait(self.h.entre(*OLHAR))
        return 0
