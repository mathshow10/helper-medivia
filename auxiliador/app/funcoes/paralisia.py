"""Anti-paralyze: paralisado com a vida alta, solta a magia `incuro` para tirar o paralyze.

Pedido do usuário (13/12): em caçada de bicho que paralisa, usar o Incuro (Light Healing) para
tirar o paralyze, mas só com a vida ACIMA de `paralisia_vida_pct` (padrão 80%). Abaixo disso quem
manda é a Cura (a magia de cura dela também tira o paralyze).

Leitura: ícone de paralyze na linha de ícones de estado à direita do Inventory (a mesma da fome).
recursos/paralisia_ref.png foi montada do `images/game/states/paralyzed.png` do data.wad do client
(13x13) com a mesma borda de 1 px da fome_ref.png, que bate 1:1 com o ícone da tela.

- Hotkey `paralisia_tecla` (no meu client: Shift+F2 = incuro). `-` = só mostra.
- Usa o relógio de magias do helper: a Cura passa na frente; o resto espera o anti-paralyze.
- Não aperta com a Cura em emergência nem sem ler a vida.
- Apertou e o ícone não saiu: tenta de novo depois do exhaust. Depois de `FALHAS_AVISO` seguidas,
  avisa no registro (sem mana? hotkey errada?) e espera um pouco mais entre as tentativas.
"""
import time

from .. import tela
from ..config import RECURSOS
from .ataque import LacoRapido
from .base import Funcao
from .cura import vida
from .magia import LeitorMana

MATCH_ICONE = 0.85
INTERVALO = (1.1, 1.5)        # s entre um incuro e o próximo enquanto o ícone não sai
FALHAS_AVISO = 3              # apertadas seguidas sem o paralyze sair até avisar
ESPERA_FALHANDO = (3.0, 5.0)  # s entre tentativas depois disso (sem mana: não fica metralhando)


def decidir(paralisado, pct, limite, emergencia=False):
    """O que fazer agora: "nada" (sem paralyze), "cego" (paralisado e não li a vida),
    "cura" (paralisado com vida <= limite: a Cura cuida) ou "incuro"."""
    if not paralisado:
        return "nada"
    if pct is None:
        return "cego"
    if emergencia or pct <= limite:
        return "cura"
    return "incuro"


class AntiParalyze(LacoRapido, Funcao):
    chave = "paralisia"
    CRITICA = True
    nome = "Anti-paralyze"
    aba = "cura"
    conflitos = ("offline",)
    descricao = ("Paralisado com a vida acima do limite: solta o incuro (hotkey) para tirar o paralyze. "
                 "Com a vida no limite ou abaixo, deixa para a Cura.")
    ajustes = [
        ["Magia que tira o paralyze (incuro): hotkey", "paralisia_tecla", "(- = só mostra)"],
        ["Só usa com a vida acima de", "paralisia_vida_pct", "%  (abaixo disso, a Cura tem prioridade)"],
        ["~Olha o ícone de paralyze ao lado do Inventory (o mesmo lugar do ícone de fome). "
         "A Cura passa na frente no exhaust das magias."],
    ]

    def preparar(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "paralisia_ref.png"), MATCH_ICONE,
                                    area_frac=(0.78, 0, 1, 0.65), margem=30)
        self.health = LeitorMana()
        self.t_ultima = 0.0       # hora do último incuro
        self.espera = 0.0
        self.falhas = 0           # incuros seguidos com o ícone ainda lá
        self.paralisado_antes = False

    def paralisado(self, img):
        pos, _ = self.loc.buscar(img)
        return pos is not None

    def emergencia_cura(self):
        cura = self.outra("cura")
        return bool(cura is not None and cura.ligada and cura.emergencia())

    def passo(self):
        img = self.capturar()
        if img is None:
            return 2.0
        par = self.paralisado(img)
        if not par:
            if self.paralisado_antes and self.falhas:
                self.somar("paralyzes tirados")
            self.paralisado_antes = False
            self.falhas = 0
            self.status("sem paralyze", "ok")
            return self.h.entre(0.15, 0.25)
        if not self.paralisado_antes:
            self.paralisado_antes = True
            self.somar("paralyzes")
        v = vida(self.health, img)
        pct = None if v is None else v * 100
        limite = self.cfg["paralisia_vida_pct"]
        acao = decidir(True, pct, limite, self.emergencia_cura())
        if acao == "cego":
            self.status("PARALISADO  ·  não achei o painel Health (vida), não aperto", "aviso")
            return self.h.entre(0.3, 0.5)
        if acao == "cura":
            self.status(f"PARALISADO  ·  vida {pct:.0f}% (até {limite}%): a Cura tem prioridade", "aviso")
            return self.h.entre(0.1, 0.18)
        tecla = str(self.cfg["paralisia_tecla"]).strip()
        if not tecla or tecla == "-":
            self.status(f"PARALISADO  ·  vida {pct:.0f}%  ·  sem hotkey do incuro (-)", "aviso")
            return self.h.entre(0.3, 0.5)
        agora = time.monotonic()
        if agora - self.t_ultima < self.espera:
            self.status(f"PARALISADO  ·  vida {pct:.0f}%  ·  esperando o incuro fazer efeito", "aviso")
            return self.h.entre(0.1, 0.18)
        if not self.relogio.reservar(self.chave):
            return 0.1   # outra magia acabou de sair (ou a Cura quer soltar): próxima olhada
        self.status(f"PARALISADO  ·  vida {pct:.0f}%  ·  usando o incuro", "aviso")
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            self.relogio.cancelar(self.chave)
            return 0.1
        if self.tecla_magia(tecla):
            self.falhas += 1
            self.t_ultima = time.monotonic()
            self.espera = self.h.entre(*(ESPERA_FALHANDO if self.falhas > FALHAS_AVISO else INTERVALO))
            self.somar("incuros")
            if self.falhas == FALHAS_AVISO + 1:
                self.log(f"apertei o incuro {FALHAS_AVISO}x e o paralyze não saiu (sem mana? hotkey "
                         f"{tecla.upper()} certa no client?): tento de novo mais devagar", "aviso")
        return self.h.entre(0.1, 0.18)


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "paralisia_ref.png"), MATCH_ICONE,
                           area_frac=(0.78, 0, 1, 0.65))
    pos, sc = loc.buscar(img)
    print(f"paralyze: {'SIM em ' + str(pos) if pos else 'não'} (parecido {sc:.2f}, precisa {MATCH_ICONE})")
