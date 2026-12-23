"""Reforços: utani hur (velocidade) e mana shield, soltos de novo quando o efeito acaba.

Pedido do usuário (23/12). Duas funções separadas: `Haste` (aba Ataque) e `ManaShield` (aba Cura).

Leitura: ícone de estado ao lado do Inventory, igual ao anti-paralyze. As imagens saem de
`images/game/states/` do data.wad do client, com a mesma borda da paralisia_ref.png:
- recursos/haste_ref.png: CONFERIDA em captura real (16/12, casa 1.00; nas capturas sem o ícone o
  mais parecido fica em 0.56; precisa 0.85).
- recursos/manashield_ref.png e manashield_new_ref.png: o client tem dois desenhos e nenhuma captura
  tem o mana shield ligado; vale qualquer um dos dois. SÓ O JOGO CONFIRMA.

Regras:
- Com o ícone = não aperta. Sem o painel Inventory na tela não dá para saber: não aperta.
- Só aperta depois de `CONFIRMAR` olhadas sem o ícone, com a mana (`haste_mana`/`shield_mana`) lida
  e suficiente, sem a Cura em emergência, na vez dela no relógio de magias.
- `haste_so_andando`: velocidade só com o Cavebot ou o Kite ligado.
- `shield_vida_pct` < 100: mana shield só com a vida até isso (sem ler a vida, não aperta).
- Apertou e o ícone não veio `FALHAS_AVISO` vezes: avisa e tenta bem mais devagar; em `FALHAS_PARAR`
  a função desliga (mana gasta à toa: hotkey errada ou ícone não reconhecido).
"""
import time

from .. import tela
from ..config import RECURSOS
from .ataque import LacoRapido
from .base import Funcao, Parada
from .cura import vida
from .magia import LeitorMana

MATCH_ICONE = 0.85
MATCH_INVENTORY = 0.85
CONFIRMAR = 2                    # olhadas seguidas sem o ícone antes de apertar
INTERVALO = (1.5, 2.2)           # s para o ícone aparecer depois de apertar
ESPERA_FALHANDO = (15.0, 25.0)   # s entre tentativas depois de FALHAS_AVISO
FALHAS_AVISO = 3
FALHAS_PARAR = 8


class LeitorEstado:
    """Ícone de estado ao lado do Inventory: True/False, ou None se não achei o Inventory."""

    def __init__(self, arquivos):
        self.icones = [tela.Localizador(tela.carregar_imagem(RECURSOS / a), MATCH_ICONE,
                                        area_frac=(0.78, 0, 1, 0.65), margem=30) for a in arquivos]
        self.inv = tela.Localizador(tela.carregar_imagem(RECURSOS / "inventory_ref.png"), MATCH_INVENTORY,
                                    area_frac=(0.55, 0, 1, 1), margem=40, tela_toda=True)

    def parecido(self, img):
        """(achou, semelhança)."""
        melhor = -1.0
        for loc in self.icones:
            pos, sc = loc.buscar(img)
            if pos is not None:
                return True, sc
            melhor = max(melhor, sc)
        return False, melhor

    def ler(self, img):
        if self.parecido(img)[0]:
            return True
        return None if self.inv.buscar(img)[0] is None else False


class Reforco(LacoRapido, Funcao):
    """Base: a subclasse diz o nome, as imagens do ícone e as chaves do config."""
    conflitos = ("offline",)
    arquivos = ()
    k_tecla = k_mana = ""
    efeito = ""          # nome do efeito nas mensagens

    def preparar(self):
        self.leitor = LeitorEstado(self.arquivos)
        self.mana = LeitorMana()
        self.sem_icone = 0
        self.falhas = 0          # apertadas seguidas sem o ícone aparecer
        self.proxima = 0.0

    def conferir_valores(self):
        if str(self.cfg[self.k_tecla]).strip() in ("", "-"):
            return [f"sem hotkey (-): só mostra se o {self.efeito} está ativo"]
        return []

    def emergencia_cura(self):
        cura = self.outra("cura")
        return bool(cura is not None and cura.ligada and cura.emergencia())

    def ler_mana(self, img):
        try:
            lido = self.mana.ler_texto(img)
        except Exception:
            lido = None   # OCR fora: vale a barra
        return lido[0] if lido else self.mana.mana(img, int(self.cfg["mana_total"]))

    def impedimento(self, img):
        """Texto do motivo para não soltar agora, ou None (regras próprias de cada reforço)."""
        return None

    def passo(self):
        img = self.capturar()
        if img is None:
            self.sem_icone = 0
            return 2.0
        ativo = self.leitor.ler(img)
        if ativo is None:
            self.sem_icone = 0
            self.status("não achei o Inventory aberto no jogo  ·  esperando", "aviso")
            return 1.5
        if ativo:
            if self.falhas:
                self.somar("lançadas")
            self.sem_icone = self.falhas = 0
            self.proxima = 0.0
            self.status(f"{self.efeito} ativo", "ok")
            return self.h.entre(0.4, 0.7)
        self.sem_icone += 1
        tecla = str(self.cfg[self.k_tecla]).strip()
        if not tecla or tecla == "-":
            self.status(f"sem {self.efeito}  ·  sem hotkey (-)", "aviso")
            return self.h.entre(0.6, 1.0)
        motivo = self.impedimento(img)
        if motivo:
            self.status(f"sem {self.efeito}  ·  {motivo}", "ok")
            return self.h.entre(0.4, 0.7)
        if self.sem_icone < CONFIRMAR:
            return self.h.entre(0.1, 0.18)
        if time.monotonic() < self.proxima:
            self.status(f"sem {self.efeito}  ·  esperando o ícone", "aviso")
            return self.h.entre(0.2, 0.35)
        if self.falhas >= FALHAS_PARAR:
            raise Parada(f"apertei a hotkey {self.falhas}x e o ícone do {self.efeito} não apareceu. "
                         "Confira a hotkey no client (ou o helper não está reconhecendo o ícone).")
        custo = int(self.cfg[self.k_mana])
        if custo > 0:
            mana = self.ler_mana(img)
            if mana is None or mana < custo:
                self.status(f"sem {self.efeito}  ·  " + ("não li a mana" if mana is None else
                            f"mana {mana:.0f} de {custo}"), "aviso")
                return self.h.entre(0.5, 0.9)
        if self.emergencia_cura():
            self.status(f"sem {self.efeito}  ·  Cura em emergência, não solto", "aviso")
            return self.h.entre(0.2, 0.35)
        if not self.relogio.reservar(self.chave):
            return 0.15
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            self.relogio.cancelar(self.chave)
            return 0.1
        if self.tecla_magia(tecla):
            self.falhas += 1
            self.proxima = time.monotonic() + self.h.entre(*(ESPERA_FALHANDO if self.falhas >= FALHAS_AVISO
                                                             else INTERVALO))
            self.status(f"soltando o {self.efeito} ({tecla.upper()})", "aviso")
            if self.falhas == FALHAS_AVISO:
                self.log(f"apertei {tecla.upper()} {FALHAS_AVISO}x e o ícone do {self.efeito} não veio "
                         "(sem mana? hotkey certa no client?): tento de novo mais devagar", "aviso")
        return self.h.entre(0.2, 0.35)


class Haste(Reforco):
    chave = "haste"
    nome = "Utani hur"
    aba = "ataque"
    arquivos = ("haste_ref.png",)
    k_tecla, k_mana = "haste_tecla", "haste_mana"
    efeito = "utani hur"
    descricao = "Sem o ícone de velocidade ao lado do Inventory, aperta a hotkey do utani hur."
    ajustes = [
        ["Magia de velocidade: hotkey", "haste_tecla", "(- = só mostra)"],
        ["Só soltar com pelo menos", "haste_mana", "de mana"],
        ["Só com o Cavebot ou o Kite ligado", "haste_so_andando"],
    ]

    def impedimento(self, img):
        if not self.cfg["haste_so_andando"]:
            return None
        if any(f is not None and f.ligada for f in (self.outra("cavebot"), self.outra("kite"))):
            return None
        return "parado (Cavebot e Kite desligados)"


class ManaShield(Reforco):
    chave = "shield"
    nome = "Mana shield"
    aba = "cura"
    arquivos = ("manashield_ref.png", "manashield_new_ref.png")
    k_tecla, k_mana = "shield_tecla", "shield_mana"
    efeito = "mana shield"
    descricao = "Sem o ícone do mana shield ao lado do Inventory, aperta a hotkey (utamo vita)."
    ajustes = [
        ["Mana shield: hotkey", "shield_tecla", "(- = só mostra)"],
        ["Só soltar com pelo menos", "shield_mana", "de mana"],
        ["Usar com a vida até", "shield_vida_pct", "%  (100 = sempre)"],
    ]

    def impedimento(self, img):
        lim = int(self.cfg["shield_vida_pct"])
        if lim >= 100:
            return None
        v = vida(self.mana, img)
        if v is None:
            return "não li a vida"
        return None if v * 100 <= lim else f"vida {v * 100:.0f}% (só até {lim}%)"


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    for classe in (Haste, ManaShield):
        leitor = LeitorEstado(classe.arquivos)
        achou, sc = leitor.parecido(img)
        inv = "" if leitor.inv.buscar(img)[0] is not None else "  (NÃO ACHEI o Inventory)"
        print(f"{classe.efeito}: {'ATIVO' if achou else 'não'} (parecido {sc:.2f}, precisa {MATCH_ICONE}){inv}")
