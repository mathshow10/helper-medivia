"""Base das funções do painel: thread própria, pausa, erros com nova tentativa e comunicação com a janela.

Função nova = classe filha de `Funcao` com:
  chave, nome, descricao, ajustes (frases com as chaves do config editáveis no cartão),
  preparar() (cria leitores; roda na thread da função) e passo() (uma rodada; devolve
  quantos segundos esperar). Depois é só pôr a classe em funcoes/__init__.py.
Opcional: `tecla_liga = "chave_do_config"` dá à função uma tecla global de ligar/desligar.
"""
import logging
import threading
import time
import traceback
from collections import deque

from .. import tela

log_arquivo = logging.getLogger("helper")

EXHAUST = 1.05        # s: o jogo só aceita uma magia por ~1 s, venha de que função vier
# quem passa na frente quando duas funções querem soltar magia ao mesmo tempo (menor = primeiro)
PRIORIDADE_MAGIA = {"cura": 0, "paralisia": 0.5, "shield": 0.6, "area": 0.8, "haste": 0.9, "spear": 1, "comida": 1, "offline": 1, "conjurar": 2, "magia": 3}


class RelogioMagias:
    """Exhaust das magias, um só para o helper inteiro. Antes cada função tinha o seu: a Cura, o
    Magic Level, o Conjurar, a spear e a comida apertavam magias no mesmo segundo, o jogo perdia
    uma delas e a função achava que era falta de mana (a Cura esperava mana à toa)."""

    PEDIDO_VALE = 1.5     # s que um pedido de vez fica valendo

    def __init__(self):
        self.trava = threading.Lock()
        self.soltas = deque(maxlen=20)   # (hora, chave) das magias apertadas
        self.ocupado = (0.0, None)       # reserva: alguém vai apertar agora
        self.pedidos = {}                # chave -> hora em que quis soltar e não era a vez

    def _ultima(self):
        t = self.soltas[-1][0] if self.soltas else 0.0
        return max(t, self.ocupado[0])

    def reservar(self, chave, agora=None):
        """True se `chave` pode soltar uma magia agora (e reserva a vez até soltou/cancelar):
        passou o exhaust da última magia e nenhuma função mais importante está esperando."""
        agora = time.monotonic() if agora is None else agora
        with self.trava:
            self.pedidos = {k: t for k, t in self.pedidos.items() if agora - t < self.PEDIDO_VALE}
            p = PRIORIDADE_MAGIA.get(chave, 5)
            if (agora - self._ultima() < EXHAUST
                    or any(PRIORIDADE_MAGIA.get(k, 5) < p for k in self.pedidos if k != chave)):
                self.pedidos[chave] = agora
                return False
            self.pedidos.pop(chave, None)
            self.ocupado = (agora, chave)
            return True

    def soltou(self, chave, agora=None):
        agora = time.monotonic() if agora is None else agora
        with self.trava:
            self.soltas.append((agora, chave))
            if self.ocupado[1] == chave:
                self.ocupado = (0.0, None)

    def cancelar(self, chave):
        with self.trava:
            if self.ocupado[1] == chave:
                self.ocupado = (0.0, None)

    def atrapalhou(self, chave, t, agora=None):
        """True se outra função apertou magia perto da nossa (apertada em `t`): a nossa pode ter
        caído no exhaust, então a mana não ter caído não quer dizer falta de mana."""
        with self.trava:
            return any(k != chave and t - EXHAUST < h < t + EXHAUST for h, k in self.soltas)


class Contexto:
    """O que as funções compartilham: config, fila de eventos da janela, pausa e entrada."""

    def __init__(self, cfg, fila, entrada):
        self.cfg = cfg
        self.fila = fila
        self.entrada = entrada
        self.humano = entrada.h
        self.pausado = threading.Event()
        self.funcoes = {}  # chave -> Funcao (o painel preenche; uma função pode olhar a outra)
        self.nomes_battle = None  # leitor de nomes da Battlelist único (alvos.compartilhado)
        self.magias = RelogioMagias()


class Parada(Exception):
    """Levantada dentro de passo() para desligar a função com uma mensagem. nivel="ok" para um fim
    normal (meta cumprida), que não aparece como erro."""

    def __init__(self, msg, nivel="erro"):
        super().__init__(msg)
        self.nivel = nivel


class Funcao:
    chave = "funcao"
    nome = "função"
    descricao = ""
    ajustes = []          # linhas do cartão: textos e chaves do config (viram caixinhas)
    erros_seguidos = 3    # quantos erros em 2 min antes de desistir
    conflitos = ()        # chaves de funções que não podem ficar ligadas junto com esta
    avisos_junto = ()     # (chave, texto ou função(cfg) -> texto/None): pode ligar junto, mas avisa no registro
    tecla_liga = None     # chave do config com a tecla global que liga/desliga esta função
    religar_ao_abrir = True  # False: não religa sozinha ao abrir o painel (anda sozinha, fecha o jogo...)
    # Para o Vigia (funcoes/vigia.py), só leitura:
    parou_por = None      # por que parou da última vez: "usuario" | "erro" | "ok" (None = ligada ou nunca ligou)
    ultimo_motivo = ""    # texto do erro/parada de `parou_por`
    ultimo_passo = 0.0    # time.monotonic() até quando a thread promete estar viva (mais antigo = travada)
    manter_estado = False  # o Vigia está religando: preparar() não zera contadores de segurança (Comida)

    def __init__(self, ctx):
        self.ctx = ctx
        self.cfg = ctx.cfg
        self.h = ctx.humano
        self.parar = threading.Event()
        self.thread = None
        self.inicio = None
        self.stats = {}

    # ----- ciclo de vida -----
    @property
    def ligada(self):
        return self.thread is not None and self.thread.is_alive() and not self.parar.is_set()

    def ligar(self):
        if self.ligada:
            return
        if self.thread is not None and self.thread.is_alive():
            return  # a anterior ainda está terminando de parar: ligar agora criaria duas cópias
        self.parar.clear()
        self.parou_por = None
        self.ultimo_motivo = ""
        self.ultimo_passo = time.monotonic()
        self.stats = {}
        self.inicio = time.time()
        self.thread = threading.Thread(target=self._rodar, name=self.chave, daemon=True)
        self.thread.start()

    CRITICA = False  # True: se esta função parar por erro, o Cavebot e o Kite param também (e o bip repete)

    def desligar(self):
        if self.parou_por is None:
            self.parou_por = "usuario"
        self.parar.set()

    def _parar_quem_anda(self):
        """Função crítica (cura, comida, munição) caiu por erro: não deixa o personagem seguir caçando
        sem ela. Só desliga quem anda; o Auto-ataque segue (não gasta recurso nenhum)."""
        if not self.CRITICA:
            return
        for chave in ("cavebot", "kite"):
            f = self.ctx.funcoes.get(chave)
            if f is not None and f.ligada:
                self.log(f"{self.nome} parou por erro: desliguei também {f.nome}", "erro")
                f.desligar()
        for _ in range(2):
            time.sleep(0.4)
            tela.bip()

    def _rodar(self):
        self.log("ligada", "ok")
        try:
            self.avisos_ao_ligar()
        except Exception:
            log_arquivo.error("[%s] avisos: %s", self.nome, traceback.format_exc())
        erros = deque()
        try:
            while not self.parar.is_set():
                try:
                    self.jogo = tela.JanelaJogo(self.cfg["janela"])
                    self.preparar()
                    self._laco()
                    break
                except Parada as p:
                    self.parou_por = "ok" if p.nivel == "ok" else "erro"
                    self.ultimo_motivo = str(p)
                    self.log(str(p), p.nivel)
                    self.status(str(p) if p.nivel == "ok" else f"parou: {p}", p.nivel)
                    tela.bip()
                    if p.nivel != "ok":
                        self._parar_quem_anda()
                    break
                except FileNotFoundError as e:
                    # imagem de referência faltando: tentar de novo não resolve
                    log_arquivo.error("[%s] %s", self.nome, traceback.format_exc())
                    self.parou_por, self.ultimo_motivo = "erro", str(e)
                    self.log(f"{e}. Confira a pasta recursos/ (veja o --verificar).", "erro")
                    self.status(f"parou: {e}", "erro")
                    tela.bip()
                    self._parar_quem_anda()
                    break
                except Exception as e:
                    log_arquivo.error("[%s] %s", self.nome, traceback.format_exc())
                    agora = time.monotonic()
                    erros.append(agora)
                    while erros and agora - erros[0] > 120:
                        erros.popleft()
                    if len(erros) >= self.erros_seguidos:
                        self.parou_por, self.ultimo_motivo = "erro", f"ERRO repetido: {e}"
                        self.log(f"ERRO repetido, desligando: {e}", "erro")
                        self.status(f"erro: {e}", "erro")
                        tela.bip()
                        self._parar_quem_anda()
                        break
                    self.log(f"erro ({e}); tentando de novo em instantes", "aviso")
                    self.status(f"erro, tentando de novo: {e}", "aviso")
                    self.esperar(self.h.entre(2, 4))
        finally:
            self.parar.set()
            try:
                self.encerrar()
            except Exception:
                log_arquivo.error("[%s] encerrar: %s", self.nome, traceback.format_exc())
            self.ctx.fila.put(("desligou", self))
            self.log("desligada")

    def _laco(self):
        while not self.parar.is_set():
            self.ultimo_passo = time.monotonic()
            if self.ctx.pausado.is_set():
                self.status("pausado", "aviso")
                self.parar.wait(0.4)
                continue
            espera = self.passo()
            if espera is None:
                espera = 1.0
            if espera > 0:
                self.esperar(self.h.tempo(espera) + self.h.distracao())

    def esperar(self, segundos):
        """Dorme, mas acorda na hora se mandarem desligar. Devolve False se foi desligada.
        Marca `ultimo_passo` (o Vigia vê a função travada quando ele fica velho): durante o sono vale
        até a hora de acordar, então uma espera longa não conta como travamento.
        Limite conhecido: o Alarme (thread do GM) e o Auto-ataque (thread da task) têm threads laterais
        que também chamam esperar() desta mesma função; isso renova `ultimo_passo` mesmo se o laço
        principal travar, e o Vigia pode deixar de ver esse travamento (só deixa de ver, não age errado)."""
        segundos = max(0.0, segundos)
        self.ultimo_passo = time.monotonic() + segundos
        feito = not self.parar.wait(segundos)
        self.ultimo_passo = time.monotonic()
        return feito

    # ----- para as filhas -----
    def preparar(self):
        pass

    def passo(self):
        return 1.0

    def ao_mudar_config(self, chave):
        """Chamado (da thread da janela) quando um campo do config muda."""

    # ----- ajudas -----
    def encerrar(self):
        """Chamado uma vez quando a função para (desligada, parada ou erro). Para arrumar o que ela
        deixou pela metade."""

    def chaves_de_tecla(self):
        """Chaves do config, no cartão desta função, que são hotkeys do client (não as globais)."""
        from ..config import ESQUEMA
        vistas = []
        for linha in self.ajustes:
            for item in linha:
                if (item in ESQUEMA and ("tecla" in item) and not item.endswith("tecla_liga")
                        and item != "tecla_pausa" and item not in vistas):
                    vistas.append(item)
        return vistas

    def avisos_ao_ligar(self):
        """No registro, ao ligar: funções ligadas que atrapalham esta, hotkeys com modificador e
        valores do cartão que se contradizem."""
        from ..entrada import em_segundo_plano
        self.avisar_junto()
        for k in self.chaves_de_tecla():
            t = str(self.cfg[k]).strip()
            if t and t != "-" and "+" in t and not em_segundo_plano(t):
                self.log(f"a hotkey {t.upper()} tem shift/ctrl/alt: a cada uso o jogo vem para a frente "
                         "por um instante (rouba o foco). Se puder, use uma tecla sem modificador (F1-F12).",
                         "aviso")
        for texto in self.conferir_valores():
            self.log(texto, "aviso")

    def conferir_valores(self):
        """Textos de aviso para valores do cartão que se contradizem (a função continua ligada)."""
        return []

    def avisar_junto(self):
        """Avisa (uma vez, ao ligar) das funções ligadas que atrapalham esta. Vale para os dois lados:
        olha o `avisos_junto` desta e o das outras."""
        for f in list(self.ctx.funcoes.values()):
            if f is self or not f.ligada:
                continue
            textos = [t for c, t in self.avisos_junto if c == f.chave]
            textos += [t for c, t in f.avisos_junto if c == self.chave]
            # o texto pode ser uma função do config: devolve None quando os valores já resolvem
            textos = [x for x in (t(self.cfg) if callable(t) else t for t in textos) if x]
            if textos:
                self.log(f"{f.nome} também está ligado: {textos[0]}", "aviso")

    @property
    def relogio(self):
        """O relógio de magias do helper (exhaust compartilhado)."""
        r = getattr(self.ctx, "magias", None)
        if r is None:
            r = self.ctx.magias = RelogioMagias()
        return r

    def apertar_magia(self, chave_tecla):
        """Como apertar(), para a hotkey de uma magia: respeita o exhaust de todas as funções.
        True = apertou; False = não conseguiu apertar; None = não é a vez (outra magia acabou de
        sair ou uma mais importante está esperando): tente de novo daqui a pouco."""
        if not self.relogio.reservar(self.chave):
            return None
        ok = self.apertar(chave_tecla)
        if ok:
            self.relogio.soltou(self.chave)
        else:
            self.relogio.cancelar(self.chave)
        return ok

    def tecla_magia(self, tecla):
        """Aperta a tecla de uma magia já reservada (reservar() deu True) e marca no relógio."""
        ok = self.ctx.entrada.tecla(self.jogo, tecla)
        if ok:
            self.relogio.soltou(self.chave)
        else:
            self.relogio.cancelar(self.chave)
        return ok

    def ler_ate_bater(self, ler, extras, tentativas=6, pausa=(0.2, 0.45), pronto=None):
        """Lê um slot do Inventory (spear na mão, flecha) até duas leituras seguidas concordarem: o
        efeito/animação às vezes cobre o número. Usado pela Spear, pela Flecha e pelo Offline.

        ler(img) -> (presente, quantidade, resto); presente None = não achei o Inventory.
        extras(img) -> lista (itens na mochila): fica a maior das olhadas (o efeito que pisca pode
        esconder itens num quadro). pronto(vezes, extras) -> True se já pode parar quando bater.
        Devolve (presente, quantidade, resto, extras, bateu) ou None sem jogo/Inventory."""
        anterior = None
        lido = (None, None, None)
        maior = []
        for vezes in range(1, tentativas + 1):
            img = self.capturar()
            if img is None:
                return None
            lido = ler(img)
            if lido[0] is None:
                self.status("não achei o Inventory aberto no jogo  ·  esperando", "aviso")
                return None
            achados = extras(img)
            if len(achados) >= len(maior):
                maior = achados
            atual = lido[:2]
            if lido[0] and lido[1] is None:
                anterior = None
            elif atual == anterior and (pronto is None or pronto(vezes, maior)):
                return (*lido, maior, True)
            else:
                anterior = atual
            if not self.esperar(self.h.entre(*pausa)):
                break
        return (*lido, maior, False)

    def outra(self, chave):
        """Outra função do painel pela chave (ex.: o Cavebot olha o Auto-ataque), ou None."""
        return self.ctx.funcoes.get(chave)

    def capturar(self):
        """Imagem do jogo, ou None (e status explicando) se ele está fechado/minimizado."""
        if self.jogo.nome != self.cfg["janela"]:
            self.jogo = tela.JanelaJogo(self.cfg["janela"])
        img = self.jogo.capturar()
        if img is None:
            estado = self.jogo.estado()
            motivo = {"fechado": "não achei o jogo aberto", "minimizado": "o jogo está minimizado"}
            self.status(f"{motivo.get(estado, 'não consegui ver o jogo')}  ·  esperando", "aviso")
        return img

    def apertar(self, chave_tecla):
        """Espera um tempo de reação e aperta a tecla no jogo (não precisa estar em foco)."""
        if not self.esperar(self.h.reacao()) or self.ctx.pausado.is_set():
            return False
        return self.ctx.entrada.tecla(self.jogo, self.cfg[chave_tecla])

    def clicar_direito(self, x, y, raio=None):
        """Clique direito em (x, y) da imagem do jogo, depois de um tempo de reação."""
        if not self.esperar(self.h.reacao()) or self.ctx.pausado.is_set():
            return False
        return self.ctx.entrada.clique_direito(self.jogo, x, y, raio)

    def clicar(self, x, y, raio=None):
        """Clique esquerdo em (x, y) da imagem do jogo, depois de um tempo de reação."""
        if not self.esperar(self.h.reacao()) or self.ctx.pausado.is_set():
            return False
        return self.ctx.entrada.clique(self.jogo, x, y, raio)

    def arrastar(self, x1, y1, x2, y2, raio=None):
        """Arrasta no jogo de (x1, y1) até (x2, y2), depois de um tempo de reação."""
        if not self.esperar(self.h.reacao()) or self.ctx.pausado.is_set():
            return False
        return self.ctx.entrada.arrastar(self.jogo, x1, y1, x2, y2, raio)

    def somar(self, chave, n=1):
        self.stats[chave] = self.stats.get(chave, 0) + n
        self.ctx.fila.put(("stats", self, dict(self.stats)))

    # ----- comunicação com a janela (qualquer thread) -----
    def log(self, msg, nivel="info"):
        self.ctx.fila.put(("log", nivel, f"[{self.nome}] {msg}"))

    def status(self, texto, nivel="ok"):
        self.ctx.fila.put(("status", self, texto, nivel))

    def detalhes(self):
        """Linhas extras para a dica do cartão (mouse em cima). Lida pela janela, em outra thread:
        só ler atributos, sem capturar tela nem mexer em nada."""
        return []
