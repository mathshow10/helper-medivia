"""Reconectar: se o personagem cair, volta sozinho para o jogo.

Pedido do usuário (16/12): "uma função de reconnect pra se auto-reconectar se o meu personagem cair".

Como funciona (aba Ferramentas):
- Fica de olho no Inventory (âncora de "estou dentro do jogo"). Só passa a vigiar depois de ter visto o
  Inventory pelo menos uma vez com a função ligada: ligar com o client na tela de login não faz nada.
- Sumiu o Inventory por `reconectar_espera_min..max` s seguidos (não é troca de andar nem loading), e
  aparece a tela de login (botões Login/Enter/aviso de desconexão) → clica na ordem: OK do aviso (se
  houver imagem), CLOSE do "Latest news", Login, Enter. A conta e a senha ficam guardadas no próprio
  client ("Remember Me"): a função NUNCA digita nem guarda senha.
- Se o client fechou/travou (jogo "fechado") só abre de novo com `reconectar_abrir_client` ligado.
- Limites anti-loop: falhou entrar, espera cada vez mais (ESPERAS_FALHA) e desiste na última; mais de
  `reconectar_max_hora` reconexões em 1 h = algo errado (kick, ban, conta em uso): desliga e dá bip.
- Depois de reconectar o personagem pode estar em outro lugar (morreu, server save): com
  `reconectar_parar_andar` ligado desliga o Cavebot e o Kite e dá bip, para você conferir.
- Sair de propósito pelo Logout também parece uma queda: desligue a função antes (ou use o Ciclo
  offline, que não pode ficar ligado junto: ele abre e fecha o jogo por conta própria).

Imagens em recursos/login/ (as mesmas do Ciclo offline) + opcional `desconectado_ok.png`: botão OK do
aviso de desconexão do client (tire um print dele e recorte o botão; sem o arquivo, a função segue sem).
"""
import subprocess
import time
from pathlib import Path

from .. import tela
from ..config import RECURSOS
from .base import Funcao, Parada

LOGIN = RECURSOS / "login"
MATCH_BOTAO = 0.85
REFS = ("news_close", "login_botao", "enter_botao")
REF_AVISO = "desconectado_ok"       # opcional
TEMPO_ABRIR = 60                    # s esperando a janela do client aparecer
TEMPO_ENTRAR = 120                  # s da tela de login até estar dentro do jogo
ESTAVEL = 60                        # s dentro do jogo sem cair para zerar as falhas seguidas
# espera (s) antes de tentar de novo depois de uma falha de login: cada vez mais, ~1 h no total
ESPERAS_FALHA = ((60, 120), (180, 300), (420, 600), (900, 1200), (1200, 1500))


def _carregar():
    refs = {n: tela.carregar_imagem(LOGIN / f"{n}.png") for n in REFS}
    try:
        refs[REF_AVISO] = tela.carregar_imagem(LOGIN / f"{REF_AVISO}.png")
    except FileNotFoundError:
        pass
    return refs


def passou_do_limite(horas, agora, maximo, janela=3600.0):
    """Horários (epoch) das reconexões: tira os de mais de `janela` s e diz se já passou de `maximo`."""
    horas[:] = [t for t in horas if agora - t < janela]
    return len(horas) > maximo


class Reconectar(Funcao):
    chave = "reconectar"
    nome = "Reconectar"
    aba = "ferramentas"
    conflitos = ("offline",)   # o Ciclo offline abre e fecha o jogo de propósito
    descricao = ("Se o personagem cair (desconectar), volta sozinho: fecha o aviso, clica Login e Enter "
                 "com a conta que o client já guarda. Nunca digita senha.")
    ajustes = [
        ["Só tenta depois de", "reconectar_espera_min", "a", "reconectar_espera_max", "s fora do jogo"],
        ["No máximo", "reconectar_max_hora", "reconexões por hora (mais que isso = desliga e dá bip)"],
        ["Abrir o client se ele fechar", "reconectar_abrir_client", "(abre o client se ele fechar ou travar)"],
        ["Ao voltar, desligar Cavebot e Kite", "reconectar_parar_andar", "(para você conferir onde o personagem está)"],
        ["~Conta e senha precisam estar salvas no client (Remember Me): a função só clica Login e Enter. "
         "Sair de propósito (Logout) também conta como queda: desligue antes. Não liga junto com o "
         "Ciclo offline."],
    ]

    def preparar(self):
        self.refs = _carregar()
        self.loc_inv = tela.Localizador(tela.carregar_imagem(RECURSOS / "inventory_ref.png"), 0.8,
                                        area_frac=(0.6, 0, 1, 1), tela_toda=True)
        self.visto_dentro = None     # monotonic da última vez que vi o Inventory
        self.fora_desde = None       # monotonic em que deixei de ver o Inventory
        self.espera = 0.0            # s fora do jogo antes de tentar (sorteado a cada queda)
        self.falhas = 0
        self.proxima = 0.0           # monotonic: não tenta antes disso (backoff)
        self.dentro_desde = None
        self.horas = []              # epoch das reconexões feitas (limite por hora)
        self.abri = False

    # ----- leitura -----
    def dentro(self, img):
        return self.loc_inv.buscar(img)[0] is not None

    def achar(self, img, nome):
        """Centro da imagem `nome` na tela, ou None (também None se a imagem opcional não existe)."""
        ref = self.refs.get(nome)
        if ref is None:
            return None
        pos, sc = tela.achar(img, ref)
        if sc < MATCH_BOTAO:
            return None
        h, w = ref.shape[:2]
        return pos[0] + w // 2, pos[1] + h // 2

    # ----- laço -----
    def passo(self):
        estado = self.jogo.estado()
        agora = time.monotonic()
        if estado == "minimizado":
            self.status("jogo minimizado  ·  esperando", "aviso")
            return 5.0
        img = self.jogo.capturar() if estado == "ok" else None
        if img is not None and self.dentro(img):
            self.fora_desde = None
            if self.dentro_desde is None:
                self.dentro_desde = agora
            if self.falhas and agora - self.dentro_desde >= ESTAVEL:
                self.falhas = 0
            self.visto_dentro = agora
            self.status(f"dentro do jogo  ·  vigiando  ·  {len(self.horas)} reconexão(ões) na última hora", "ok")
            return 3.0
        self.dentro_desde = None
        if self.visto_dentro is None:
            self.status("esperando você entrar no jogo para começar a vigiar", "aviso")
            return 3.0
        if self.fora_desde is None:
            self.fora_desde = agora
            a, b = self.cfg.faixa("reconectar_espera_min", "reconectar_espera_max")
            self.espera = self.h.entre(a, b)
            self.log(f"saí do jogo (queda?): confirmo em {int(self.espera)} s", "aviso")
        falta = self.fora_desde + self.espera - agora
        if falta > 0:
            self.status(f"fora do jogo  ·  confirmando a queda ({int(falta)} s)", "aviso")
            return 1.0
        if agora < self.proxima:
            self.status(f"fora do jogo  ·  nova tentativa em {int(self.proxima - agora)} s "
                        f"(falha {self.falhas})", "aviso")
            return 2.0
        if estado == "fechado":
            if not int(self.cfg["reconectar_abrir_client"]):
                self.status("o client fechou  ·  abrir sozinho está desligado", "aviso")
                return 5.0
            if not self.abrir():
                return self.falhou("o client não abriu")
        if passou_do_limite(self.horas, time.time(), int(self.cfg["reconectar_max_hora"])):
            raise Parada(f"mais de {self.cfg['reconectar_max_hora']} reconexões em 1 h: algo está errado "
                         "(kick, ban, conta em uso?). Desliguei.")
        if self.entrar():
            self.reconectou()
        else:
            self.falhou("não consegui voltar para o personagem")
        return 2.0

    def reconectou(self):
        self.horas.append(time.time())
        self.fora_desde = None
        self.visto_dentro = time.monotonic()
        self.dentro_desde = time.monotonic()
        self.somar("reconexões")
        self.log("reconectado: voltei para o personagem", "ok")
        tela.bip()
        if int(self.cfg["reconectar_parar_andar"]):
            for chave in ("cavebot", "kite"):
                f = self.outra(chave)
                if f is not None and f.ligada:
                    self.log(f"desliguei {f.nome}: confira onde o personagem está antes de religar", "aviso")
                    f.desligar()

    def falhou(self, motivo):
        self.falhas += 1
        if self.falhas > len(ESPERAS_FALHA):
            raise Parada(f"{motivo} ({self.falhas}x seguidas)")
        espera = self.h.entre(*ESPERAS_FALHA[self.falhas - 1])
        self.proxima = time.monotonic() + espera
        self.log(f"{motivo}; tento de novo em {int(espera // 60)} min {int(espera % 60)} s "
                 f"(falha {self.falhas} de {len(ESPERAS_FALHA) + 1})", "aviso")

    # ----- ações -----
    def abrir(self):
        exe = Path(self.cfg["offline_exe"])
        if not exe.exists():
            raise Parada(f"não achei o client em {exe}")
        self.status("abrindo o client", "aviso")
        subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        fim = time.monotonic() + TEMPO_ABRIR
        while time.monotonic() < fim:
            if not self.esperar(1.0):
                return False
            if self.jogo.estado() == "ok":
                return True
        return False

    def entrar(self):
        """Passa pelo aviso, news, Login e Enter até ver o Inventory. True se entrou."""
        fim = time.monotonic() + TEMPO_ENTRAR
        while time.monotonic() < fim:
            if not self.esperar(self.h.entre(1.2, 2.2)):
                return False
            img = self.jogo.capturar()
            if img is None:
                continue
            if self.dentro(img):
                return True
            for nome, texto in ((REF_AVISO, "fechando o aviso de desconexão"), ("news_close", "fechando o news"),
                                ("enter_botao", "clicando Enter"), ("login_botao", "clicando Login")):
                pos = self.achar(img, nome)
                if pos:
                    self.status(f"reconectando  ·  {texto}", "aviso")
                    self.clicar(*pos, raio=5)
                    self.esperar(self.h.entre(1.5, 3))
                    break
            else:
                self.status("reconectando  ·  esperando o client", "aviso")
        from .offline import guardar_print
        arq = guardar_print(self.jogo.capturar(), "reconectar_falhou")
        if arq:
            self.log(f"print de como o client estava: logs/{arq}", "aviso")
        return False


def testar(janela="Medivia"):
    """Mostra o que a função veria agora, sem clicar em nada."""
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print(f"jogo: {jogo.estado()}")
        return
    f = Reconectar.__new__(Reconectar)
    f.refs = _carregar()
    f.loc_inv = tela.Localizador(tela.carregar_imagem(RECURSOS / "inventory_ref.png"), 0.8,
                                 area_frac=(0.6, 0, 1, 1), tela_toda=True)
    print(f"dentro do jogo (Inventory): {f.dentro(img)}")
    for n in (*REFS, REF_AVISO):
        print(f"{n}: {f.achar(img, n)}")
