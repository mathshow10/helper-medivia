"""Leitura única da tela para o Vigia: junta os leitores que já existem, sem clicar nem apertar tecla.

Cada leitor roda no seu try/except: se um falha, o campo fica None (ou o valor neutro) e os outros
seguem. Nunca levanta. Nada aqui decide ação; quem decide é a função Vigia.
"""
import ctypes
import logging
from dataclasses import dataclass

from . import tela
from .config import RECURSOS

log = logging.getLogger("auxiliador.vigia")

LOGIN = RECURSOS / "login"
MATCH_LOGIN = 0.85          # mesmo limiar do Reconectar
REFS_LOGIN = ("login_botao", "enter_botao", "news_close")


@dataclass
class Leitura:
    dentro: bool | None = None          # Inventory achado (None = não consegui olhar)
    fome: bool = False                  # ícone de fome na tela
    fed_tem: bool = False               # ícone Fed visível
    fed_min: int | None = None          # minutos de Fed restantes (None = não li)
    fed_texto: str = ""
    mana_frac: float | None = None      # 0..1 da barra de mana
    exp: int | None | bool = None       # None = painel Skills fechado; False = OCR não leu; só com com_exp
    spear_presente: bool | None = None  # None = não achei o Inventory
    spear_cargas: int | None = None
    tela_login: bool = False            # botão Login/Enter/News na tela
    fome_lida: bool = False             # True só se com_fome rodou sem erro (False = "não li")
    fed_lido: bool = False              # True só se ler_fed rodou sem erro (False = "não li", não "sem Fed")


class LeitorVigia:
    def __init__(self):
        self._comida = self._spear = self._mana = self._exp = self._inv = None
        self._login = {}
        self._tentou = set()

    def _obter(self, nome, criar):
        """Cria o leitor na primeira vez; se falhar, devolve None (e tenta de novo na próxima)."""
        atual = getattr(self, nome)
        if atual is not None:
            return atual
        try:
            atual = criar()
        except Exception as e:
            if nome not in self._tentou:
                log.warning("[Vigia] leitor %s indisponível: %s", nome, e)
                self._tentou.add(nome)
            return None
        setattr(self, nome, atual)
        return atual

    def _carregar_login(self):
        if self._login:
            return self._login
        for n in REFS_LOGIN:
            try:
                self._login[n] = tela.carregar_imagem(LOGIN / f"{n}.png")
            except Exception as e:   # imagem opcional: sem ela esse sinal fica de fora
                if n not in self._tentou:
                    log.warning("[Vigia] imagem de login %s indisponível: %s", n, e)
                    self._tentou.add(n)
        return self._login

    def ler(self, img, com_exp=False):
        L = Leitura()
        if img is None:
            return L

        try:
            inv = self._obter("_inv", lambda: tela.Localizador(
                tela.carregar_imagem(RECURSOS / "inventory_ref.png"), 0.8,
                area_frac=(0.6, 0, 1, 1), tela_toda=True))
            if inv is not None:
                L.dentro = inv.buscar(img)[0] is not None
        except Exception as e:
            log.warning("[Vigia] leitura do Inventory falhou: %s", e)

        try:
            c = self._obter("_comida", _criar_comida)
            if c is not None:
                L.fome = bool(c.com_fome(img))
                L.fome_lida = True
                tem, minutos, texto = c.ler_fed(img)
                L.fed_tem, L.fed_min, L.fed_texto = bool(tem), minutos, texto
                L.fed_lido = True
        except Exception as e:
            log.warning("[Vigia] leitura de fome/Fed falhou: %s", e)

        try:
            m = self._obter("_mana", _criar_mana)
            if m is not None:
                L.mana_frac = m.fracao(img)
        except Exception as e:
            log.warning("[Vigia] leitura da mana falhou: %s", e)

        try:
            s = self._obter("_spear", _criar_spear)
            if s is not None:
                presente, cargas, _, _ = s.ler(img)
                L.spear_presente, L.spear_cargas = presente, cargas
        except Exception as e:
            log.warning("[Vigia] leitura da spear falhou: %s", e)

        if com_exp:
            try:
                x = self._obter("_exp", _criar_exp)
                if x is not None:
                    L.exp = x.ler(img)
            except Exception as e:
                log.warning("[Vigia] leitura da Experience falhou: %s", e)

        try:
            for nome, ref in self._carregar_login().items():
                _, sc = tela.achar(img, ref)
                if sc >= MATCH_LOGIN:
                    L.tela_login = True
                    break
        except Exception as e:
            log.warning("[Vigia] leitura da tela de login falhou: %s", e)
        return L

    def travado(self, jogo):
        """True se o Windows considera a janela do client travada (não responde há ~5 s)."""
        try:
            h = jogo.achar()
            if not h:
                return False
            return bool(ctypes.windll.user32.IsHungAppWindow(ctypes.c_void_p(h)))
        except Exception as e:
            log.warning("[Vigia] IsHungAppWindow falhou: %s", e)
            return False


def _criar_comida():
    from .funcoes.comida import LeitorComida
    return LeitorComida()


def _criar_mana():
    from .funcoes.magia import LeitorMana
    return LeitorMana()


def _criar_spear():
    from .funcoes.spear import LeitorSpear
    return LeitorSpear()


def _criar_exp():
    from .funcoes.placar import LeitorExp
    return LeitorExp()


def testar(janela="Medivia"):
    """Lê uma vez e imprime. Não clica em nada."""
    jogo = tela.JanelaJogo(janela)
    leitor = LeitorVigia()
    print(f"jogo: {jogo.estado()}  ·  travado: {leitor.travado(jogo)}")
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    L = leitor.ler(img, com_exp=True)
    print(L)
    print(f"fome_lida: {L.fome_lida}  fed_lido: {L.fed_lido}")
