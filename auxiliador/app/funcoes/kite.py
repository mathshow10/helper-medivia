"""Kite: anda para trás quando o bicho que você ataca chega perto, para lutar à distância (Archer).

Função própria na aba Ataque, com tecla global para ligar/desligar (`kite_tecla_liga`, padrão
`end`). Funciona junto com o Auto-ataque e o Cavebot:
- O alvo é o bicho com o contorno vermelho no game window. Medido na gravação de 08/12 17:24
  (Dwarf Guard/Soldier): o client NÃO desenha um quadrado vermelho puro, e sim uma linha fina
  vermelho-escura (R 50–110, G e B = 0) em volta do desenho do bicho. O sangue tem G/B > 0 e a barra
  de vida do HUD é estreita/cheia, então não confundem (veja contorno_do_alvo). A distância é contada em tiles (SQM), como no jogo: a maior entre a horizontal e
  a vertical.
- Quando o alvo chega mais perto que o limite (sorteado entre `kite_dist_min` e `kite_dist_max`
  a cada passo), dá um passo no WASD (`cavebot_teclas`) para o lado que mais aumenta a distância.
  Tile com outro bicho em cima é evitado. Passo que não andou (parede, pedra, bicho) = tenta o
  próximo lado na hora; nenhum anda = "encurralado" e só continua atacando.
- Só faz kite nos bichos de `kite_bichos` (nome lido na Battlelist pelo OCR do Windows, uma vez
  por nome, pelo mesmo leitor do Auto-ataque: depois ele reconhece o desenho do nome na hora). "todos" = qualquer alvo.
- Enquanto está fazendo kite, `ocupado()` = True e o Cavebot não anda a rota (os dois usam as
  mesmas teclas). Cada passo também avisa o Auto-ataque, para o loot clicar no tile certo.

Andar só no teclado: o mouse fica livre para o loot do Auto-ataque.
"""
import time

from .ataque import Battlelist, LacoRapido, contorno_do_alvo
from .alvos import NomesBattle, compartilhado, melhor_leitura, mesmo_desenho, nome_cinza, ocr_nome
from .base import Funcao
from .pele import ComMapa, achar_mapa, mapa_mexeu, tem_criatura
from .task import bate_nome, normalizar, parecido

DIRECOES = {"cima": (0, -1), "baixo": (0, 1), "esq": (-1, 0), "dir": (1, 0)}
SEGURAR = 0.7          # s que o Cavebot fica parado depois de cada olhada com alvo de kite perto
NOME_PARECIDO = 0.6    # semelhança mínima entre o nome lido e o da lista (o OCR troca letras)


def distancia(t):
    """Distância em tiles (SQM), como no jogo: a maior entre dx e dy."""
    return max(abs(t[0]), abs(t[1]))


def ordem_fuga(alvo, bloqueadas=()):
    """Direções que NÃO aproximam do alvo, da melhor para a pior. alvo = (dx, dy) do bicho em
    relação a você. A melhor é a que mais aumenta a distância (e, empatando, a que mais afasta
    em linha reta)."""
    d0 = distancia(alvo)
    notas = []
    for nome, (mx, my) in DIRECOES.items():
        if nome in bloqueadas:
            continue
        novo = (alvo[0] - mx, alvo[1] - my)   # você anda (mx, my): o bicho fica (dx - mx, dy - my)
        d = distancia(novo)
        if d < d0:
            continue
        notas.append((d, novo[0] ** 2 + novo[1] ** 2, nome))
    notas.sort(reverse=True)
    return [n for _, _, n in notas]


# ---------------------------------------------------------------- nome do alvo
def nome_bate(lista, nome):
    """O nome lido pelo OCR é um da lista? Aceita erro de letra ("dvvaff guarc" = dwarf guard)."""
    if not nome:
        return False
    return any(bate_nome(b, nome) or parecido(b, nome) >= NOME_PARECIDO for b in lista)


def lista_bichos(texto):
    """'dwarf guard, rotworm' -> ['dwarf guard', 'rotworm']; 'todos' -> None (qualquer um)."""
    t = normalizar(texto.replace(";", ","))
    partes = [normalizar(p) for p in texto.replace(";", ",").split(",")]
    partes = [p for p in partes if p]
    if not partes or t in ("todos", "tudo", "qualquer", "all", "*"):
        return None
    return partes


class Nomes:
    """Sabe se o alvo é um bicho da lista. Usa o leitor de nomes da Battlelist do helper (o mesmo do
    Auto-ataque, alvos.NomesBattle): o OCR roda numa linha à parte uma vez por nome e o desenho do
    nome fica guardado, da próxima vez a resposta é na hora."""

    def __init__(self, log, leitor=None):
        self.log = log
        self.leitor = leitor if leitor is not None else NomesBattle()
        self.lista = None
        self.avisados = []        # desenhos de nome já anunciados no registro

    def definir_lista(self, texto):
        nova = lista_bichos(texto)
        if nova != self.lista:
            self.lista = nova
            self.avisados = []

    def faz_kite(self, img, x, y):
        """True/False para o nome na linha (x, y) da Battlelist, ou None se ainda não sei."""
        if self.lista is None:
            return True
        m, lei = self.leitor.leituras(img, x, y)
        if m is None or lei is None:
            return None
        sim = any(nome_bate(self.lista, l) for l in lei)
        if not any(mesmo_desenho(m, a) for a in self.avisados):
            self.avisados = (self.avisados + [m])[-50:]
            nome = melhor_leitura(lei)
            if nome:
                self.log(f"alvo \"{nome}\": " + ("faço kite" if sim else "não está na lista, luto parado"),
                         "ok" if sim else "info")
        return sim


# ---------------------------------------------------------------- Kite
class Kite(ComMapa, LacoRapido, Funcao):
    chave = "kite"
    religar_ao_abrir = False  # anda sozinho: só liga na mão
    nome = "Kite"
    aba = "ataque"
    tecla_liga = "kite_tecla_liga"
    conflitos = ("offline",)
    descricao = ("Bicho que você ataca chegou perto: dá um passo para trás (WASD) e segue atacando, "
                 "mantendo a distância. Funciona junto com o Auto-ataque e o Cavebot (o Cavebot "
                 "espera enquanto ele anda).")
    ajustes = [
        ["Ligar/desligar de qualquer lugar com a tecla", "kite_tecla_liga"],
        ["Fazer kite em", "kite_bichos", "(nomes separados por vírgula; todos = qualquer alvo)"],
        ["Manter o bicho a pelo menos", "kite_dist_min", "a", "kite_dist_max", "SQM (sorteado a cada passo)"],
        ["~Anda com as mesmas teclas do Cavebot (cavebot_teclas). Passo que não anda (parede, bicho): "
         "tenta outro lado na hora. O nome do alvo é lido na Battlelist (deixe ela aberta)."],
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.ocupado_ate = 0.0

    def ocupado(self):
        """True enquanto está fazendo kite (o Cavebot não anda)."""
        return self.ligada and not self.ctx.pausado.is_set() and time.monotonic() < self.ocupado_ate

    def desligar(self):
        self.ocupado_ate = 0.0
        super().desligar()

    def preparar(self):
        self.bl = Battlelist()
        self.nomes = Nomes(self.log, compartilhado(self.ctx))
        self.nomes.definir_lista(self.cfg["kite_bichos"])
        self.mapa = None
        self.t_mapa = 0.0
        self.ocupado_ate = 0.0
        self.limite = self.sortear_limite()
        self.encurralado = False

    def ao_mudar_config(self, chave):
        if chave == "kite_bichos" and getattr(self, "nomes", None) is not None:
            self.nomes.definir_lista(self.cfg["kite_bichos"])

    def sortear_limite(self):
        a, b = self.cfg.faixa("kite_dist_min", "kite_dist_max")
        return self.h.inteiro(a, b)

    # ----- passo -----
    def passo(self):
        img = self.capturar()
        if img is None:
            self.ocupado_ate = 0.0
            return 2.0
        mapa = self.achar_mapa(img)
        if mapa is None:
            self.ocupado_ate = 0.0
            self.status("não achei o game window  ·  esperando", "aviso")
            return 1.5
        alvo = contorno_do_alvo(img, mapa)
        if alvo is None:
            self.ocupado_ate = 0.0
            self.encurralado = False
            self.status("esperando alvo (contorno vermelho)", "ok")
            return self.h.entre(0.1, 0.18)
        sim = self.alvo_da_lista(img)
        if sim is None:
            self.status("lendo o nome do alvo na Battlelist...", "aviso")
            return self.h.entre(0.08, 0.14)
        if not sim:
            self.ocupado_ate = 0.0
            self.status("alvo fora da lista: luto parado", "ok")
            return self.h.entre(0.15, 0.25)
        d = distancia(alvo)
        self.ocupado_ate = time.monotonic() + SEGURAR
        if d >= self.limite:
            self.encurralado = False
            self.status(f"alvo a {d} SQM  ·  mantendo {self.limite}+", "ok")
            return self.h.entre(0.06, 0.12)
        return self.fugir(img, mapa, alvo)

    def alvo_da_lista(self, img):
        """True se o alvo é um bicho para fazer kite; None se ainda não sei."""
        if self.nomes.lista is None:
            return True
        bichos = self.bl.bichos(img)
        if not bichos:
            return None
        marcado = next((b for b in bichos if b[2]), None)
        if marcado is None:
            return None
        return self.nomes.faz_kite(img, marcado[0], marcado[1])

    def fugir(self, img, mapa, alvo):
        """Um passo para longe do alvo; se não andar, tenta as outras direções."""
        bloqueadas = {n for n, (mx, my) in DIRECOES.items() if tem_criatura(img, mapa, mx, my)}
        ordem = ordem_fuga(alvo, bloqueadas)
        # empate entre as duas melhores (bicho na diagonal): sorteia, como uma pessoa
        if len(ordem) >= 2 and self.empate(alvo, ordem[0], ordem[1]) and self.h.chance(0.5):
            ordem[0], ordem[1] = ordem[1], ordem[0]
        for direcao in ordem:
            self.ocupado_ate = time.monotonic() + SEGURAR
            andou = self.passo_tecla(img, mapa, direcao)
            if self.parar.is_set():
                return 0.0
            if andou:
                self.encurralado = False
                self.limite = self.sortear_limite()
                mx, my = DIRECOES[direcao]
                ataque = self.outra("ataque")
                if ataque is not None and hasattr(ataque, "andou"):
                    ataque.andou(mx, my)
                self.status(f"kite: alvo a {distancia(alvo)} SQM, um passo para {direcao}", "aviso")
                return 0.0
            self.somar("passos que não andaram")
            img = self.jogo.capturar()
            if img is None:
                return 0.5
        if not self.encurralado:
            self.encurralado = True
            self.log("encurralado: nenhum passo para longe do alvo anda; só ataco", "aviso")
        self.status(f"ENCURRALADO  ·  alvo a {distancia(alvo)} SQM", "erro")
        return self.h.entre(0.2, 0.35)

    @staticmethod
    def empate(alvo, a, b):
        def nota(n):
            mx, my = DIRECOES[n]
            novo = (alvo[0] - mx, alvo[1] - my)
            return distancia(novo), novo[0] ** 2 + novo[1] ** 2
        return nota(a) == nota(b)

    def passo_tecla(self, antes, mapa, direcao):
        """Aperta a tecla e confere se o mapa inteiro mexeu (= andou). True se andou."""
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            return False
        if not self.ctx.entrada.tecla(self.jogo, self.tecla_de(direcao)):
            return False
        self.somar("passos")
        for espera in (self.h.entre(0.16, 0.24), self.h.entre(0.1, 0.16)):
            if not self.esperar(espera):
                return False
            depois = self.jogo.capturar()
            if depois is None:
                return False
            if mapa_mexeu(antes, depois, mapa):
                return True
        return False


def testar(janela="Medivia"):
    from .. import tela
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    mapa = achar_mapa(img)
    if mapa is None:
        print("kite: game window NÃO ACHEI")
        return
    t = contorno_do_alvo(img, mapa)
    if t is None:
        print("kite: nenhum alvo marcado agora")
        return
    print(f"kite: alvo a {distancia(t)} SQM (tile {t[0]:+d},{t[1]:+d}); fugiria para {ordem_fuga(t)[:2]}")
    bichos = Battlelist().bichos(img) or []
    marcado = next((b for b in bichos if b[2]), None)
    g = nome_cinza(img, marcado[0], marcado[1]) if marcado else None
    if g is None:
        print("kite: nome do alvo na Battlelist: não achei")
    else:
        try:
            print(f"kite: nome do alvo lido: \"{melhor_leitura(ocr_nome(g))}\"")
        except Exception as e:
            print(f"kite: OCR do nome falhou ({e})")
