"""Placar da caçada: exp/h, kills/h e quanto tempo falta para acabar a task.

Só lê a tela, não aperta nada. Fica na aba Caçada.

- Exp/h: lê o número da linha "Experience" do painel Skills (aberto à esquerda) com o OCR do
  Windows a cada ~20 s e faz a média dos últimos `placar_janela` minutos. Medido em 08/12
  (1920x1080, client 1920x1009): o ícone verde "XP" + a palavra "Experience"
  (recursos/experiencia_ref.png) ficam no começo da linha, e o número ("3 463 516") fica entre
  ~88 e ~172 px à direita do canto do ícone.
- Kills/h: conta as mortes que o Auto-ataque registra (ele precisa estar ligado), na mesma janela.
- Task: o Auto-ataque já lê o "Slay N" do painel Tasks (N = quantos faltam). Tempo = N ÷ kills/h.
"""
import logging
import re
import time
from collections import deque

from .. import ocr_windows, tela
from ..config import RECURSOS
from .base import Funcao

MATCH_EXP = 0.85
VALOR_DX = (88, 172)          # onde fica o número em relação ao canto do ícone XP (x0, x1)
VALOR_DY = (-3, 16)           # (y0, y1)
MIN_SEGUNDOS = 90             # menos tempo que isso de leitura: ainda "calculando"
EXP_MAX_HORA = 50_000_000     # subida mais rápida que isso entre leituras é erro do OCR

log_arquivo = logging.getLogger("helper")


# ---------------------------------------------------------------- contas (sem tela, testáveis)
def interpretar_exp(texto):
    """'3 463 516' -> 3463516. None se não tem número que preste."""
    t = (texto or "").translate(str.maketrans({"O": "0", "o": "0", "D": "0", "l": "1", "I": "1",
                                               "|": "1", "S": "5", "B": "8"}))
    # a linha pode vir com a palavra "Experience" junto: pega o último bloco de dígitos e espaços
    m = re.findall(r"\d[\d .,']*", t)
    if not m:
        return None
    blocos = re.findall(r"\d+", m[-1])
    # separado em milhares: depois do 1º bloco, todos têm 3 dígitos ("3 90 66" é leitura ruim)
    if len(blocos) > 1 and (len(blocos[0]) > 3 or any(len(b) != 3 for b in blocos[1:])):
        return None
    digitos = "".join(blocos)
    if not digitos or len(digitos) > 12:
        return None
    return int(digitos)


class Ritmo:
    """Guarda (tempo, total) e diz quanto o total sobe por hora nos últimos `janela` segundos."""

    def __init__(self, janela=1800.0):
        self.janela = janela
        self.pontos = deque()

    def zerar(self):
        self.pontos.clear()

    def por(self, t, valor):
        self.pontos.append((t, valor))
        # mantém um ponto antes do começo da janela, para a média cobrir a janela inteira
        while len(self.pontos) > 2 and self.pontos[1][0] <= t - self.janela:
            self.pontos.popleft()

    def ultimo(self):
        return self.pontos[-1][1] if self.pontos else None

    def segundos(self):
        return self.pontos[-1][0] - self.pontos[0][0] if len(self.pontos) >= 2 else 0.0

    def por_hora(self):
        """Subida por hora, ou None se ainda tem pouco tempo de leitura."""
        dt = self.segundos()
        if dt < MIN_SEGUNDOS:
            return None
        return (self.pontos[-1][1] - self.pontos[0][1]) * 3600.0 / dt


class SincExp:
    """Aceita as leituras da Experience com cuidado (o OCR às vezes come ou troca um dígito)."""

    def __init__(self, ritmo):
        self.ritmo = ritmo
        self.pendente = None
        self.t_ultimo = None

    def receber(self, t, exp):
        """Devolve 'ok', 'conferir' (leitura estranha, esperando repetir) ou 'morreu' (exp caiu
        de verdade: a média recomeça)."""
        ult = self.ritmo.ultimo()
        if ult is None:
            self.ritmo.por(t, exp)
            self.t_ultimo = t
            return "ok"
        dt = max(1.0, t - self.t_ultimo)
        if ult <= exp <= ult + EXP_MAX_HORA * dt / 3600.0 + 50_000:
            self.pendente = None
            self.ritmo.por(t, exp)
            self.t_ultimo = t
            return "ok"
        if self.pendente is None or abs(self.pendente - exp) > max(1000, exp // 1000):
            self.pendente = exp  # só aceita se a próxima leitura der (quase) o mesmo
            return "conferir"
        self.pendente = None
        caiu = exp < ult
        self.ritmo.zerar()
        self.ritmo.por(t, exp)
        self.t_ultimo = t
        return "morreu" if caiu else "ok"


class ContaMortes:
    """Soma as mortes do Auto-ataque. O contador dele zera quando ele religa: aqui não zera."""

    def __init__(self):
        self.total = 0
        self.visto = None

    def atualizar(self, mortos):
        if mortos is None:
            self.visto = None
            return self.total
        if self.visto is not None:
            self.total += mortos - self.visto if mortos >= self.visto else mortos
        self.visto = mortos
        return self.total


def numero(v):
    """52300 -> '52,3k'; 1234567 -> '1,23kk' (jeito de falar de Tibia)."""
    v = float(v)
    if abs(v) < 1000:
        return f"{v:.0f}"
    if abs(v) < 1_000_000:
        return f"{v / 1000:.1f}k".replace(".", ",")
    return f"{v / 1_000_000:.2f}kk".replace(".", ",")


def duracao(horas):
    """2.83 -> '2h50'; 0.5 -> '30 min'."""
    minutos = int(round(horas * 60))
    if minutos < 60:
        return f"{max(1, minutos)} min"
    if minutos >= 100 * 60:
        return "mais de 100h"
    return f"{minutos // 60}h{minutos % 60:02d}"


def tempo_task(falta, kills_hora):
    """Horas para acabar a task, ou None se não dá para saber."""
    if falta is None or not kills_hora or kills_hora <= 0:
        return None
    return falta / kills_hora


def montar_texto(exp_h, kills_h, falta, sem_skills=False, sem_ataque=False):
    """Linha do status do cartão."""
    partes = []
    if exp_h is not None:
        partes.append(f"{numero(exp_h)} exp/h")
    elif sem_skills:
        partes.append("exp/h: abra o painel Skills")
    else:
        partes.append("exp/h: calculando")
    if kills_h is not None:
        partes.append(f"{kills_h:.0f} kills/h")
    elif sem_ataque:
        partes.append("kills/h: ligue o Auto-ataque")
    else:
        partes.append("kills/h: calculando")
    if falta is not None:
        h = tempo_task(falta, kills_h)
        partes.append(f"task: faltam {falta}" + (f" (~{duracao(h)})" if h is not None else ""))
    return "  ·  ".join(partes)


# ---------------------------------------------------------------- leitura da tela
class LeitorExp:
    def __init__(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "experiencia_ref.png"), MATCH_EXP,
                                    area_frac=(0, 0, 0.35, 1), margem=30, tela_toda=True)

    def recorte(self, img):
        """Pedaço com o número da Experience, ou None se o painel Skills não está aberto."""
        pos, _ = self.loc.buscar(img)
        if pos is None:
            return None
        x, y = pos
        pedaco, _, _ = tela.recorte(img, x + VALOR_DX[0], y + VALOR_DY[0], x + VALOR_DX[1], y + VALOR_DY[1])
        return pedaco if pedaco.size else None

    def ler(self, img):
        """Exp total (int); None se não achei o painel; False se achei mas o OCR não leu."""
        pedaco = self.recorte(img)
        if pedaco is None:
            return None
        try:
            return ocr_windows.ler_votando(pedaco, interpretar_exp) or False
        except Exception as e:
            log_arquivo.warning("[Placar] OCR da Experience falhou: %s", e)
            return False


# ---------------------------------------------------------------- função do painel
class Placar(Funcao):
    chave = "placar"
    nome = "Placar da caçada"
    aba = "cacada"
    descricao = ("Mostra exp/h, kills/h e quanto tempo falta para acabar a task. Só lê a tela, "
                 "não aperta nada. Exp: painel Skills aberto. Kills e task: Auto-ataque ligado.")
    ajustes = [
        ["Ler a Experience a cada", "placar_intervalo", "segundos"],
        ["Média dos últimos", "placar_janela", "minutos"],
        ["~Task: usa o \"Slay N\" que o Auto-ataque lê do painel Tasks. Tempo = faltam ÷ kills/h."],
    ]

    def preparar(self):
        self.leitor = LeitorExp()
        janela = float(self.cfg["placar_janela"]) * 60
        self.exp = Ritmo(janela)
        self.sinc = SincExp(self.exp)
        self.kills = Ritmo(janela)
        self.mortes = ContaMortes()
        self.t_exp = 0.0
        self.sem_skills = False
        self.exp_ini = None
        self.t_ini = time.monotonic()
        self.avisou = None

    def ao_mudar_config(self, chave):
        if chave == "placar_janela" and hasattr(self, "exp"):
            janela = float(self.cfg["placar_janela"]) * 60
            self.exp.janela = self.kills.janela = janela

    def aviso(self, texto, nivel="aviso"):
        if texto != self.avisou:
            self.avisou = texto
            self.log(texto, nivel)

    def ler_exp(self, agora):
        img = self.capturar()
        if img is None:
            return
        exp = self.leitor.ler(img)
        if exp is None:
            self.sem_skills = True
            self.aviso("não achei a linha Experience: abra o painel Skills no jogo")
            return
        self.sem_skills = False
        if exp is False:
            self.somar("leituras falhas")
            return
        r = self.sinc.receber(agora, exp)
        if r == "conferir":
            self.t_exp = agora - float(self.cfg["placar_intervalo"]) + 3  # confere logo
            return
        if r == "morreu":
            self.log(f"a exp caiu para {exp}: recomeço a média", "aviso")
        if self.exp_ini is None:
            self.exp_ini = exp
            self.log(f"Experience: {exp}", "ok")
        self.avisou = None

    def passo(self):
        agora = time.monotonic()
        if agora - self.t_exp >= float(self.cfg["placar_intervalo"]):
            self.t_exp = agora
            self.ler_exp(agora)
        ataque = self.outra("ataque")
        ligado = ataque is not None and ataque.ligada
        self.kills.por(agora, self.mortes.atualizar(ataque.stats.get("mortos", 0) if ligado else None))
        falta = getattr(ataque, "task_falta", None) if ligado else None
        texto = montar_texto(self.exp.por_hora(), self.kills.por_hora() if ligado else None, falta,
                             sem_skills=self.sem_skills, sem_ataque=not ligado)
        self.status(texto, "aviso" if self.sem_skills else "ok")
        return 3.0

    def desligar(self):
        if hasattr(self, "exp") and self.exp_ini is not None and self.exp.ultimo() is not None:
            ganho = self.exp.ultimo() - self.exp_ini
            minutos = (time.monotonic() - self.t_ini) / 60
            self.log(f"resumo: +{numero(ganho)} exp e {self.mortes.total} kills em "
                     f"{duracao(minutos / 60)}", "ok")
        super().desligar()


def testar(janela="Medivia"):
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    exp = LeitorExp().ler(img)
    print("Experience: " + ("NÃO ACHEI (abra o painel Skills)" if exp is None
                            else "achei, mas o OCR não leu" if exp is False else str(exp)))
