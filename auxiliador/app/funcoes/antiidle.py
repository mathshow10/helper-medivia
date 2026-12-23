"""Anti-idle: parado há muito tempo, vira o personagem para o client não desconectar por inatividade.

Pedido do usuário (23/12). Aba Ferramentas.

- Sorteia um prazo entre `idle_min` e `idle_max` minutos. Só conta tempo parado: o prazo recomeça
  quando o mapa inteiro muda (personagem andando: mais de `ANDOU` dos pixels do game window entre
  duas olhadas; bicho ou efeito mexendo não chega a isso). Magia e item usados pelo helper não
  zeram: virar à toa não custa nada, deixar de virar derruba do jogo.
- No prazo, vira duas vezes (Ctrl+seta, a hotkey de virar do client) para dois lados diferentes.
  O helper não sabe para que lado você olhava, então NÃO volta para o lado de antes.
- Ctrl+seta precisa do jogo em foco por um instante (o foco volta). Não aperta com o jogo fechado,
  pausado, com um botão do mouse seguro ou com a Cura em emergência.
- A tela não mostra se virar "contou": só o jogo confirma.
"""
import time

import numpy as np

from .. import tela
from .base import Funcao
from .pele import ComMapa, achar_mapa

TECLAS = ("ctrl+up", "ctrl+right", "ctrl+down", "ctrl+left")
ANDOU = 0.25             # fração do mapa mudada entre olhadas = o personagem andou
FALHAS_AVISO = 5         # vezes seguidas sem conseguir apertar até avisar


def andou(antes, depois, mapa):
    """True se boa parte do mapa mudou (andando), não só um bicho ou efeito."""
    a = antes[mapa.y0:mapa.y1:4, mapa.x0:mapa.x1:4].astype(np.int16)
    b = depois[mapa.y0:mapa.y1:4, mapa.x0:mapa.x1:4].astype(np.int16)
    if a.shape != b.shape or a.size == 0:
        return True
    return float((np.abs(a - b).sum(axis=2) > 40).mean()) > ANDOU


class AntiIdle(ComMapa, Funcao):
    chave = "antiidle"
    nome = "Anti-idle"
    aba = "ferramentas"
    conflitos = ("offline",)
    descricao = "Parado há vários minutos, vira o personagem (Ctrl+seta) para não ser desconectado."
    ajustes = [
        ["Virar depois de", "idle_min", "a", "idle_max", "minutos parado"],
        ["~Usa Ctrl+seta (virar, no client). O jogo vem para a frente por um instante. Não volta para o "
         "lado de antes."],
    ]

    def preparar(self):
        self.mapa = None
        self.t_mapa = 0.0
        self.antes = None
        self.falhas = 0
        self.novo_prazo()

    def novo_prazo(self):
        a, b = self.cfg.faixa("idle_min", "idle_max")
        self.prazo = time.monotonic() + self.h.entre(a, b) * 60

    def ao_mudar_config(self, chave):
        if chave in ("idle_min", "idle_max") and self.ligada:
            self.novo_prazo()

    def passo(self):
        img = self.capturar()
        if img is None:
            self.antes = None
            return 3.0
        mapa = self.achar_mapa(img)
        if mapa is not None:
            if self.antes is not None and andou(self.antes, img, mapa):
                self.novo_prazo()
            self.antes = img
        falta = self.prazo - time.monotonic()
        if falta > 0:
            self.status(f"viro em {falta / 60:.0f} min se continuar parado" if falta >= 60
                        else f"viro em {falta:.0f} s se continuar parado", "ok")
            return self.h.entre(2.0, 3.0)
        cura = self.outra("cura")
        if self.ctx.entrada.mouse_ocupado() or (cura is not None and cura.ligada and cura.emergencia()):
            self.status("hora de virar: esperando o mouse/a Cura", "aviso")
            return 2.0
        return self.virar()

    def virar(self):
        i = self.h.inteiro(0, 3)
        outro = (i + self.h.inteiro(1, 3)) % 4
        ok = False
        for n, tecla in enumerate((TECLAS[i], TECLAS[outro])):
            espera = self.h.reacao() if n == 0 else self.h.entre(0.5, 1.2)
            if not self.esperar(espera) or self.ctx.pausado.is_set():
                return 0.5
            ok = self.ctx.entrada.tecla(self.jogo, tecla) or ok
        if not ok:
            self.falhas += 1
            if self.falhas == FALHAS_AVISO:
                self.log(f"não consigo virar o personagem há {FALHAS_AVISO} tentativas (o jogo não vem "
                         "para a frente?): você pode cair por inatividade", "aviso")
            return 20.0
        self.falhas = 0
        self.somar("viradas")
        self.antes = None
        self.novo_prazo()
        return 2.0


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    print(f"anti-idle: game window {achar_mapa(img) or 'NÃO ACHEI (não vou saber se você está andando)'}")
