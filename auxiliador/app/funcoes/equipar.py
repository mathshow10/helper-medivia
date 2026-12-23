"""Anel e amuleto: quando o lugar no Inventory fica vazio, aperta a hotkey do client que equipa outro.

Pedido do usuário (23/12). Aba Ferramentas.

Leitura: o lugar vazio mostra o desenho de fundo do client (`images/game/slots/finger.png` e
`neck.png` do data.wad, 34x34, copiados para recursos/slot_anel_ref.png e slot_amuleto_ref.png).
Só conta como VAZIO quando esse desenho é reconhecido; qualquer outra coisa (item, efeito por cima,
dica do mouse) = não aperta.
- Posição em relação ao título "Inventory" (inventory_ref.png): anel (6, 113), amuleto (6, 39),
  procurando até `FOLGA` px em volta.
- Medido nas capturas de logs/diagnostico (1920x1009): anel vazio casa 1.00; com anel no lugar o
  máximo é 0.28; precisa `MATCH_VAZIO` 0.90. Lugar do amuleto com item: 0.13. NENHUMA captura tem o
  amuleto vazio: a posição dele vem do espaçamento de 37 px entre os lugares (só o jogo confirma).

Anti-loop: 2 olhadas vazias antes de apertar, `INTERVALO` s para o item aparecer e, depois de
`FALHAS` apertadas sem o lugar encher, a função para avisando que acabou.
"""
import time

from .. import tela
from ..config import RECURSOS
from .ataque import LacoRapido
from .base import Funcao, Parada

# (parte, arquivo do lugar vazio, posição em relação ao título "Inventory")
PARTES = (
    ("anel", "slot_anel_ref.png", (6, 113)),
    ("amuleto", "slot_amuleto_ref.png", (6, 39)),
)
MATCH_INVENTORY = 0.85
MATCH_VAZIO = 0.90
FOLGA = 4
CONFIRMAR = 2
INTERVALO = (1.5, 2.2)
FALHAS = 3


class LeitorEquip:
    def __init__(self):
        self.inv = tela.Localizador(tela.carregar_imagem(RECURSOS / "inventory_ref.png"), MATCH_INVENTORY,
                                    area_frac=(0.55, 0, 1, 1), margem=40, tela_toda=True)
        self.vazios = {p: tela.carregar_imagem(RECURSOS / arq) for p, arq, _ in PARTES}

    def ler(self, img):
        """{parte: (vazio, semelhança com o lugar vazio)} ou None se não achei o Inventory."""
        inv, _ = self.inv.buscar(img)
        if inv is None:
            return None
        lido = {}
        for parte, _, (dx, dy) in PARTES:
            ref = self.vazios[parte]
            h, w = ref.shape[:2]
            x, y = inv[0] + dx, inv[1] + dy
            _, sc = tela.achar(img, ref, (x - FOLGA, y - FOLGA, x + w + FOLGA, y + h + FOLGA))
            lido[parte] = (sc >= MATCH_VAZIO, sc)
        return lido


class Equipar(LacoRapido, Funcao):
    chave = "equipar"
    nome = "Anel e amuleto"
    aba = "ferramentas"
    conflitos = ("offline",)
    descricao = "Lugar do anel ou do amuleto vazio no Inventory: aperta a hotkey que equipa outro."
    ajustes = [
        ["Anel", "equipar_anel_ligado", "hotkey", "equipar_anel_tecla"],
        ["Amuleto", "equipar_amuleto_ligado", "hotkey", "equipar_amuleto_tecla"],
        ["~No client, a hotkey tem de equipar o item. Hotkey - = não usa. Sem efeito depois de 3 "
         "tentativas = acabou: avisa e cuida só do outro; acabaram os dois, para."],
    ]

    def preparar(self):
        self.leitor = LeitorEquip()
        self.vazias = {p[0]: 0 for p in PARTES}     # olhadas seguidas vazio
        self.falhas = {p[0]: 0 for p in PARTES}     # apertadas seguidas sem encher
        self.proxima = {p[0]: 0.0 for p in PARTES}
        self.acabou = set()                         # partes sem item: não tenta mais até ver o lugar cheio

    def usa(self, parte):
        return (bool(self.cfg[f"equipar_{parte}_ligado"])
                and str(self.cfg[f"equipar_{parte}_tecla"]).strip() not in ("", "-"))

    def conferir_valores(self):
        if not any(self.usa(p[0]) for p in PARTES):
            return ["nem anel nem amuleto com hotkey ligada: não vai fazer nada"]
        return []

    def passo(self):
        img = self.capturar()
        lido = None if img is None else self.leitor.ler(img)
        if lido is None:
            self.vazias = dict.fromkeys(self.vazias, 0)
            if img is not None:
                self.status("não achei o Inventory aberto no jogo  ·  esperando", "aviso")
            return 2.0
        cura = self.outra("cura")
        emergencia = bool(cura is not None and cura.ligada and cura.emergencia())
        textos = []
        for parte, _, _ in PARTES:
            if not self.usa(parte):
                continue
            if not lido[parte][0]:
                self.vazias[parte] = self.falhas[parte] = 0
                self.acabou.discard(parte)
                textos.append(f"{parte} ok")
                continue
            if parte in self.acabou:
                textos.append(f"{parte} acabou")
                continue
            self.vazias[parte] += 1
            textos.append(f"{parte} vazio")
            if self.vazias[parte] < CONFIRMAR or time.monotonic() < self.proxima[parte] or emergencia:
                continue
            if self.falhas[parte] >= FALHAS:
                self.acabou.add(parte)
                motivo = (f"acabou o {parte}: apertei a hotkey {FALHAS}x e o lugar continua vazio "
                          "(ou a hotkey não equipa)")
                if all(p[0] in self.acabou for p in PARTES if self.usa(p[0])):
                    raise Parada(motivo)
                tela.bip()
                self.log(motivo + "; sigo cuidando do outro", "erro")
                continue
            if self.apertar(f"equipar_{parte}_tecla"):
                self.falhas[parte] += 1
                self.proxima[parte] = time.monotonic() + self.h.entre(*INTERVALO)
                self.somar(f"tentativas de equipar ({parte})")
        self.status("  ·  ".join(textos) or "nenhuma hotkey ligada", "ok")
        return self.h.entre(0.4, 0.7)


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    lido = LeitorEquip().ler(img)
    if lido is None:
        print("anel/amuleto: NÃO ACHEI o Inventory")
        return
    for parte, (vazio, sc) in lido.items():
        print(f"{parte}: {'VAZIO' if vazio else 'ocupado'} (parecido com vazio {sc:.2f}, precisa {MATCH_VAZIO})")
