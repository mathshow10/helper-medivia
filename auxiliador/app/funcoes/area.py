"""Magia/runa de área: solta quando a Battlelist tem N bichos de um tipo específico.

Pedido do usuário (14/12): "jogar uma Great Fireball quando tiver três Minotaur Guard". Aba Ataque.

- Conta na Battlelist os bichos cujo nome é `area_nome` (os nomes são lidos pelo mesmo leitor com OCR
  do Auto-ataque/Kite, alvos.compartilhado: cada desenho de nome é lido uma vez só). Um nome conta
  se a MAIORIA das leituras do OCR se parece (>= NOTA_AREA) com o nome escrito: "minotaur mage" e
  "minotaur archer" (~0,75 de semelhança com "minotaur guard") não contam, "minotaur gaurd" (OCR
  errando letra) conta. Nome que o OCR ainda não leu não conta (nunca solta por um bicho errado).
- Só solta depois de `CONFIRMAR` olhadas seguidas com a quantidade batendo (uma leitura ruim de um
  quadro não gasta a runa) e espera `area_intervalo_min..max` s entre uma e outra.
- Hotkey `area_tecla` = a da magia de área ou a da runa no client (runa: configure o hotkey "usar no
  alvo"). `-` = só mostra a contagem. Com `area_exigir_alvo` = 1 só solta com um bicho marcado (nome
  vermelho na Battlelist; a runa em alvo falha sem alvo).
- `area_mana` > 0: só solta com essa mana (leitura do painel Health); 0 = não confere (runa).
- Respeita o exhaust das magias do helper (relogio): Cura e anti-paralyze passam na frente; não solta
  com a Cura em emergência.
- A Battlelist mostra todos os bichos da tela, não só os que a área alcança: o número é "na tela".
"""
import time

from .. import tela
from .alvos import compartilhado
from .ataque import Battlelist, LacoRapido
from .base import Funcao
from .magia import LeitorMana
from .task import normalizar, parecido

NOTA_AREA = 0.82      # semelhança mínima entre a leitura do OCR e o nome escrito
CONFIRMAR = 2         # olhadas seguidas com a quantidade batendo antes de soltar


def bate(leituras, nome):
    """True se a maioria das leituras do OCR do nome na Battlelist parece com `nome` (já normalizado).
    Sem leituras (OCR não terminou ou não leu): False."""
    if not leituras:
        return False
    certas = sum(1 for l in leituras if parecido(l, nome) >= NOTA_AREA)
    return certas * 2 >= len(leituras)


def contar(linhas, nome):
    """(quantos, pendentes) entre as linhas da Battlelist: cada linha é (leituras, player) com
    leituras = None enquanto o OCR do nome não terminou. Player com skull não conta."""
    n = pendentes = 0
    for leituras, player in linhas:
        if player:
            continue
        if leituras is None:
            pendentes += 1
        elif bate(leituras, nome):
            n += 1
    return n, pendentes


class AreaMagia(LacoRapido, Funcao):
    chave = "area"
    nome = "Magia de área"
    aba = "ataque"
    conflitos = ("offline",)
    descricao = ("Solta a magia ou runa de área (ex.: Great Fireball) quando a Battlelist tem a "
                 "quantidade escolhida de um bicho específico (ex.: 3 Minotaur Guard).")
    ajustes = [
        ["Soltar quando tiver", "area_qtd", "bichos chamados", "area_nome", "na Battlelist"],
        ["Hotkey da magia ou runa de área no client:", "area_tecla", "(- = só mostra a contagem)"],
        ["Esperar entre uma e outra:", "area_intervalo_min", "a", "area_intervalo_max", "segundos"],
        ["Só soltar com um bicho marcado", "area_exigir_alvo", "(1 = sim, para runa em alvo; 0 = solta sempre)"],
        ["Mana da magia (0 = não confere, para runa)", "area_mana"],
        ["~Escreva o nome como aparece na Battlelist (ex.: minotaur guard). Só conta esse nome: outros "
         "minotauros não entram. A Battlelist mostra todos os bichos da tela, não só os que a área "
         "alcança. Runa: crie no client o hotkey \"usar no alvo\" e ponha a tecla aqui."],
    ]

    def preparar(self):
        self.bl = Battlelist()
        self.nomes = compartilhado(self.ctx)
        self.mana = LeitorMana()
        self.seguidas = 0          # olhadas seguidas com a quantidade batendo
        self.proxima = 0.0         # hora em que pode soltar de novo
        self.n = 0                 # quantos há agora (para a dica do cartão)

    def detalhes(self):
        if not hasattr(self, "n"):
            return []
        return [f"{self.n} {self.cfg['area_nome']} na Battlelist (solta com {self.cfg['area_qtd']})"]

    def conferir_valores(self):
        avisos = []
        if normalizar(str(self.cfg["area_nome"])) in ("", "-"):
            avisos.append("falta o nome do bicho (\"chamados\"): não vai soltar")
        if str(self.cfg["area_tecla"]).strip() in ("", "-"):
            avisos.append("sem hotkey da magia/runa de área (-): só mostra a contagem")
        return avisos

    def emergencia_cura(self):
        cura = self.outra("cura")
        return bool(cura is not None and cura.ligada and cura.emergencia())

    def mana_ok(self, img):
        """False só se li a mana e ela não paga a magia (area_mana > 0). Sem leitura: deixa soltar."""
        custo = int(self.cfg["area_mana"])
        if custo <= 0:
            return True
        try:
            lido = self.mana.ler_texto(img)
        except Exception:
            lido = None
        m = lido[0] if lido else self.mana.mana(img, int(self.cfg["mana_total"]))
        return m is None or m >= custo

    def passo(self):
        nome = normalizar(str(self.cfg["area_nome"]))
        if nome in ("", "-"):
            self.status("falta o nome do bicho (campo \"chamados\")", "aviso")
            return 2.0
        img = self.capturar()
        if img is None:
            return 2.0
        bichos = self.bl.bichos(img)
        if bichos is None:
            self.seguidas = 0
            self.status("não achei a Battlelist (painel aberto na direita?)  ·  esperando", "aviso")
            return 1.5
        skulls = self.bl.com_skull(img, bichos)
        linhas = [(self.nomes.leituras(img, x, y)[1], i in skulls) for i, (x, y, _) in enumerate(bichos)]
        n, pendentes = contar(linhas, nome)
        self.n = n
        qtd = int(self.cfg["area_qtd"])
        if n < qtd:
            self.seguidas = 0
            lendo = f" (lendo {pendentes} nome(s)...)" if pendentes else ""
            self.status(f"{n}/{qtd} {self.cfg['area_nome']} na Battlelist{lendo}", "ok")
            return self.h.entre(0.15, 0.25) if bichos else self.h.entre(0.3, 0.5)
        self.seguidas += 1
        tecla = str(self.cfg["area_tecla"]).strip()
        if not tecla or tecla == "-":
            self.status(f"{n}/{qtd} {self.cfg['area_nome']}: bateu, mas sem hotkey (-)", "aviso")
            return self.h.entre(0.3, 0.5)
        if self.seguidas < CONFIRMAR:
            return self.h.entre(0.08, 0.14)
        agora = time.monotonic()
        if agora < self.proxima:
            self.status(f"{n}/{qtd} {self.cfg['area_nome']}: esperando para soltar de novo", "ok")
            return self.h.entre(0.1, 0.18)
        if self.cfg["area_exigir_alvo"] and not any(b[2] for b in bichos):
            self.status(f"{n}/{qtd} {self.cfg['area_nome']}: esperando um bicho marcado (alvo)", "aviso")
            return self.h.entre(0.1, 0.18)
        if self.emergencia_cura():
            self.status(f"{n}/{qtd} {self.cfg['area_nome']}: Cura em emergência, não solto", "aviso")
            return self.h.entre(0.1, 0.18)
        if not self.mana_ok(img):
            self.status(f"{n}/{qtd} {self.cfg['area_nome']}: sem mana para a magia ({self.cfg['area_mana']})", "aviso")
            return self.h.entre(0.3, 0.5)
        if not self.relogio.reservar(self.chave):
            return 0.1   # outra magia acabou de sair (ou a Cura quer a vez): próxima olhada
        self.status(f"{n} {self.cfg['area_nome']}: soltando a área ({tecla.upper()})", "aviso")
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            self.relogio.cancelar(self.chave)
            return 0.1
        if self.tecla_magia(tecla):
            self.somar("lançadas")
            self.log(f"{n} {self.cfg['area_nome']} na Battlelist: soltei a área ({tecla.upper()})", "ok")
            self.proxima = time.monotonic() + self.h.entre(*self.cfg.faixa("area_intervalo_min", "area_intervalo_max"))
            self.seguidas = 0
        return self.h.entre(0.1, 0.18)


def testar(janela="Medivia"):
    from ..config import Config
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    bichos = Battlelist().bichos(img)
    if bichos is None:
        print("battlelist: NÃO ACHEI (título Battlelist)")
        return
    nome = normalizar(str(Config()["area_nome"]))
    nomes = compartilhado(type("Ctx", (), {"nomes_battle": None})())
    print(f"battlelist: {len(bichos)} bicho(s); procurando \"{nome}\" (o OCR leva uns segundos; rode de novo)")
    linhas = [(nomes.leituras(img, x, y)[1], False) for x, y, _ in bichos]
    n, pendentes = contar(linhas, nome)
    print(f"  {n} \"{nome}\"; {pendentes} nome(s) ainda sendo lidos")
