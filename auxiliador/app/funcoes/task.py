"""Leitura do painel Tasks do client ("Slay 478 dwarf guard") para o Auto-ataque saber a meta certa.

Medido em 08/12 (1920x1080, client 1920x1009, 100%): o título "Tasks" (ícone de espadas + texto,
recursos/tasks_ref.png) fica em cima da lista; cada task é uma linha de ~36 px com o desenho do
bicho à esquerda e o texto ("Slay 398 ghouls", "Slay 271 larvas or gia...") começando ~36 px à
direita do canto do título. O texto é lido pelo OCR do Windows (lento, ~1-2 s), numa linha de
leitura separada para não atrasar a luta.

O número do "Slay N" é exatamente quantos FALTAM (confirmado em 08/12: cai 1 a cada morte). O
Auto-ataque só mostra esse número e para quando ele chega a 0 (ou a task sai do painel no fim).
O OCR erra letras do nome ("dvvaff guarc" para "dwarf guard"), então a task é reconhecida por
semelhança do nome, e uma leitura que falha de vez em quando não é tratada como "sumiu".
"""
import re
import unicodedata
from difflib import SequenceMatcher

from .. import ocr_windows, tela
from ..config import RECURSOS

MATCH_TITULO = 0.85
AREA = (30, 40, 180, 300)          # texto das tasks em relação ao canto do título (x0, y0, x1, y1)
FALHAS_PARA_AVISAR = 3             # leituras seguidas sem a task antes de avisar que ela sumiu
QUEDA_PLAUSIVEL = 15               # cair até isso entre leituras é normal; mais que isso, confere

_TROCAS = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "l": "1", "I": "1", "|": "1",
                         "i": "1", "!": "1", "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2",
                         "g": "9", "G": "6", ",": "", ".": ""})
_SLAY = re.compile(r"s\s*[l1i|]\s*a\s*y\s+([0-9OoDQlIi|!SsBZzgG.,]{1,6})\s+(.+)", re.IGNORECASE)


def normalizar(texto):
    """minúsculo, sem acento, só letras/números/espaço."""
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", " ", t.lower()).strip()


def interpretar(texto):
    """Lista de (N, nome) de cada linha "Slay N nome" do texto do OCR (uma task por linha)."""
    tasks = []
    for linha in texto.splitlines():
        m = _SLAY.search(linha.strip())
        if not m:
            continue
        num = m.group(1).translate(_TROCAS)
        if not num.isdigit():
            continue
        nome = normalizar(m.group(2).replace("...", " ").replace("…", " "))
        if nome:
            tasks.append((int(num), nome))
    return tasks


def parecido(a, b):
    """0 a 1: quanto dois nomes lidos pelo OCR se parecem."""
    return SequenceMatcher(None, normalizar(a), normalizar(b)).ratio()


def bate_nome(procurado, nome):
    """O nome da task combina com o que o usuário escreveu? ("dwarf guard" x "dwarf guards")."""
    p = normalizar(procurado)
    if not p:
        return False
    palavras = [w[:5] for w in p.split() if len(w) >= 3] or [p]
    return all(w in nome for w in palavras)


class LeitorTasks:
    def __init__(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "tasks_ref.png"), MATCH_TITULO,
                                    area_frac=(0, 0, 0.35, 0.8), margem=30, tela_toda=True)

    def recorte(self, img):
        """Pedaço da tela com as linhas das tasks, ou None se o painel Tasks não está aberto."""
        pos, _ = self.loc.buscar(img)
        if pos is None:
            return None
        x, y = pos
        pedaco, _, _ = tela.recorte(img, x + AREA[0], y + AREA[1], x + AREA[2], y + AREA[3])
        return pedaco if pedaco.size else None

    def ler(self, img):
        """Lista de (N, nome) das tasks "Slay", ou None se não achei o painel Tasks."""
        pedaco = self.recorte(img)
        if pedaco is None:
            return None
        return interpretar(ocr_windows.ler(pedaco, linhas=True))


class SincTask:
    """Acompanha quantos faltam na task a partir das leituras do painel. Sem tela nem OCR (testável)."""

    def __init__(self, procurado="auto"):
        self.procurado = procurado.strip()
        self.nome = None          # nome (como o OCR leu da 1ª vez) da task que é a nossa
        self.falta = None         # último número aceito
        self.falhas = 0           # leituras seguidas sem achar a task
        self.vistos = {}          # nome -> 1º número lido (para achar a nossa entre várias)
        self.pendente = None      # leitura estranha esperando repetir

    def escolher(self, tasks, alvo=""):
        """A nossa task (N, nome) ou None (e um motivo). alvo = nome do bicho atacado (Battlelist)."""
        if self.procurado.lower() not in ("", "auto"):
            achadas = [t for t in tasks if bate_nome(self.procurado, t[1])]
            if not achadas:
                achadas = [t for t in tasks if parecido(self.procurado, t[1]) >= 0.6]
            if achadas:
                return achadas[0], ""
            # nome escrito não bate com nenhuma task (ex.: erro de digitação): escolhe sozinho
        if self.nome is not None:
            # 09/12: "minotaur ar" (nome cortado) parece mais com "minotaur guards" (0,85) que com
            # "minotaur archers" (0,81). Com o número de quantos faltam dá para separar: a nossa é a
            # que caiu um pouco (ou ficou igual) desde a última leitura.
            if self.falta is not None:
                perto = [t for t in tasks if 0 <= self.falta - t[0] <= QUEDA_PLAUSIVEL
                         and parecido(self.nome, t[1]) >= 0.5]
                if perto:
                    return max(perto, key=lambda t: (parecido(self.nome, t[1]), -abs(self.falta - t[0]))), ""
            melhor = max(tasks, key=lambda t: parecido(self.nome, t[1]), default=None)
            if melhor is not None and (parecido(self.nome, melhor[1]) >= 0.5 or len(tasks) == 1):
                return melhor, ""
            return None, "a task sumiu do painel"
        if len(tasks) == 1:
            return tasks[0], ""
        if not tasks:
            return None, "nenhuma task \"Slay\" no painel Tasks"
        # várias: a do bicho que você está atacando (nome na Battlelist; "Dwarf Guard" x "dwarf guards")
        if alvo:
            notas = sorted(((max(parecido(alvo, t[1]), parecido(alvo, t[1][:len(alvo) + 2])), t)
                            for t in tasks), reverse=True)
            nota, melhor = notas[0]
            if nota >= 0.6 and (len(notas) == 1 or nota - notas[1][0] >= 0.15):
                return melhor, ""
        # várias: a que caiu de número depois das mortes é a nossa
        for n, nome in tasks:
            if not any(parecido(nome, v) >= 0.7 for v in self.vistos):
                self.vistos[nome] = n
        caiu = [t for t in tasks for v, n0 in self.vistos.items() if parecido(t[1], v) >= 0.7 and t[0] < n0]
        if len(caiu) == 1:
            return caiu[0], ""
        return None, "várias tasks no painel: escolho a do bicho que você atacar"

    def precisa_alvo(self, tasks):
        """True se há várias tasks e ainda não sei qual é a nossa (aí vale ler o nome do alvo)."""
        return (self.nome is None and self.procurado.lower() in ("", "auto")
                and tasks is not None and len(tasks) > 1)

    def atualizar(self, tasks, alvo=""):
        """Recebe a leitura (lista de (N, nome), ou None se o painel não está aberto). Devolve dict:
        falta (número aceito, ou None), cumprida, texto (aviso para o registro, '' se nada novo),
        conferir (True = leia de novo logo)."""
        r = {"falta": self.falta, "cumprida": False, "texto": "", "conferir": False}
        t, motivo = (None, "painel Tasks fechado") if tasks is None else self.escolher(tasks, alvo)
        if t is None:
            self.falhas += 1
            if self.falta is not None and self.falta <= 3 and self.falhas >= 2:
                r["cumprida"] = True
                r["texto"] = "a task saiu do painel (terminou)"
            elif self.falhas >= FALHAS_PARA_AVISAR or self.falta is None:
                r["texto"] = motivo
            else:
                r["conferir"] = True  # uma leitura ruim: tenta de novo logo, sem avisar
            return r
        self.falhas = 0
        n, nome = t
        if self.nome is None:
            self.nome = nome
        # aceita na hora o que é normal (igual ou caindo um pouco); o resto só se repetir
        normal = self.falta is not None and 0 <= self.falta - n <= QUEDA_PLAUSIVEL
        if not normal and self.pendente != n:
            self.pendente = n
            r["conferir"] = True
            return r
        self.pendente = None
        self.falta = n
        r["falta"] = n
        r["cumprida"] = n == 0
        return r
