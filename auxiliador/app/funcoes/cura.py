"""Cura: aperta a hotkey de cura quando a vida cai abaixo do limite escolhido.

Função própria na aba Cura (saiu de dentro do Cavebot em 08/12). Funciona sozinha, com o Cavebot,
com o Auto-ataque ou com qualquer outra função ligada. Tecla global para ligar/desligar
(`cura_tecla_liga`, padrão `home`).

Cada tipo com a sua hotkey e o seu limite de vida (%). Hotkey `-` = tipo desligado:
- **Magia** em 3 níveis (23/12): leve (`cura_leve_*`), média (`cura_magia_*`, as chaves de antes) e
  forte (`cura_forte_*`). Tempo de espera próprio (magia não divide exhaust com item), um só para os
  três. Vida abaixo de vários limites = o de limite MENOR que esteja ligado e com mana; sem mana para
  ele, cai para o seguinte. Custo (`*_mana`), conferência e "sem mana, espero" são por nível.
  "Sem mana para a magia" (runa no lugar, poção de mana) = sem mana para nenhum dos níveis que a vida
  pede agora (com a vida acima de todos os limites: para nenhum nível ligado). Onde o texto abaixo
  fala no "limite da magia", vale o MAIOR limite dos níveis ligados.
- **Poção** e **Runa** (`cura_pocao_*`, `cura_runa_*`): dividem o mesmo tempo de espera (são itens).
  Se as duas valem na hora, usa a de limite MENOR (a de emergência). No client, a hotkey da runa
  precisa estar como "usar em você mesmo".
- **Poção de mana** (`cura_mana_*`, 08/12): também é item (mesma espera). Só entra quando a vida
  não precisa de poção/runa naquele momento: vida vem sempre primeiro. Não usa com o Magic Level
  ligado (ele gasta a mana de propósito; as duas brigariam).
Cada tipo tem o seu interruptor (10/12, pedido do usuário: ligar/desligar sem mexer na hotkey):
`cura_magia_ligada`, `cura_pocao_ligada`, `cura_runa_ligada`, `cura_mana_ligada`. Desligado vale
como hotkey `-`.
Tudo com atrasos sorteados: a reação antes de apertar e o intervalo entre uma cura e a próxima.

Sem mana para a magia (08/12, pedido do usuário: "não ficar tentando"): antes de soltar a magia,
compara a mana (barra de mana x `mana_total`) com o custo (`cura_magia_mana`; 0 = aprende sozinho
medindo quanto a mana caiu na 1ª vez que a magia saiu). Soltou e a mana não caiu = não tinha mana:
não tenta de novo até a mana chegar no custo (ou, sem custo conhecido, subir uns 10% da barra).
Enquanto isso poção e runa continuam funcionando normalmente.

Pouca mana = runa no lugar da magia (interruptor `cura_runa_troca_ligada`, 10/12: nesse modo a runa
usa o limite da MAGIA e não o da runa, o que parecia a UH batendo acima do % pedido) (09/12, pedido do usuário: o helper tomava mana fluid só para
soltar a magia de cura e gastava muita poção de mana). Com a mana abaixo de `cura_runa_mana_pct`
(ou sem mana nem para a magia) e a vida abaixo do limite da magia, usa a runa (UH) no lugar da
magia, e a poção de mana espera a vida sair do limite da magia. Sem runa configurada (`-`), fica
como antes. Com o Magic Level ligado, só vale o "sem mana para a magia" (ele gasta a mana de propósito).

Poção de mana só em último caso (09/12, pedido do usuário): tem uma chave para ligar
(`cura_mana_ligada`, começa desligada, para não tomar quando ele está gastando mana de propósito).
Ligada, com a magia de cura configurada, só toma quando a mana está abaixo de `cura_mana_pct` E não
dá nem para soltar a magia. Sem magia de cura, vale só o `cura_mana_pct`.

Emergência (`cura_emergencia_pct`): vida abaixo disso, a reação fica mais curta e as outras funções
perguntam `Cura.emergencia()` antes de usar o mouse (o Auto-ataque não looteia), para nada segurar
o foco/mouse enquanto você precisa de cura. Vida lida 0% não aperta nada (morto ou leitura ruim).

Leitura (medida em 08/12 na tela 1920x1080, client 1920x1009, escala 100%): barra vermelha do
painel Health, 15 px acima da borda da barra de mana (mesmo leitor do Magic Level).
"""
import time

import numpy as np

from .. import tela
from .ataque import LacoRapido
from .base import Funcao
from .magia import LeitorMana

# (tipo, nome no registro, chave da hotkey, chave do limite, relógio)
TIPOS = (
    ("leve", "magia leve", "cura_leve_tecla", "cura_leve_pct", "magia"),
    ("magia", "magia", "cura_magia_tecla", "cura_magia_pct", "magia"),
    ("forte", "magia forte", "cura_forte_tecla", "cura_forte_pct", "magia"),
    ("pocao", "poção", "cura_pocao_tecla", "cura_pocao_pct", "item"),
    ("runa", "runa", "cura_runa_tecla", "cura_runa_pct", "item"),
)
MANA = ("mana", "poção de mana", "cura_mana_tecla", "cura_mana_pct", "item")
MAGIAS = ("leve", "magia", "forte")   # níveis da magia de cura (chaves cura_<nível>_*; "magia" = média)
CUSTOS = {"leve": "cura_leve_mana", "magia": "cura_magia_mana", "forte": "cura_forte_mana"}
INTERVALO = (1.05, 1.4)   # segundos sorteados entre curas do mesmo relógio (exhaust ~1 s)
CONFERIR_MAGIA = (0.45, 0.8)  # s depois de soltar a magia para ver se a mana caiu
QUEDA_MIN = 0.015             # queda mínima da barra de mana (fração) que conta como "a magia saiu"
SUBIR_SEM_CUSTO = 0.10        # sem custo conhecido: depois de falhar, espera a mana subir isso (fração)
FALHAS_TROCA = 2              # vezes seguidas que o nível não sai, com mana, antes de dar a vez a outro
FALHOU_ESPERA = (8.0, 12.0)   # s sem usar o nível que não saiu mesmo com mana, se houver outro para usar
SEGURAR_EMERGENCIA = (0.8, 1.3)  # s que a emergência continua valendo depois da última olhada baixa


def vida(leitor, img):
    """Fração da barra de vida (0 a 1), ou None se não achei o painel Health."""
    b = leitor.barra(img)
    if b is None:
        return None
    x0, x1, y = b
    f, _, _ = tela.recorte(img, x0, y - 7, x1, y - 3)
    if f.size == 0:
        return None
    f = f.astype(np.int16)
    m = (f[..., 2] > 100) & (f[..., 2] - f[..., 1] > 60) & (f[..., 2] - f[..., 0] > 60)
    cols = np.flatnonzero(m.any(axis=0))
    if cols.size == 0:
        return 0.0
    return min(1.0, (int(cols[-1]) + 1) / max(1, x1 - x0))


def usa(cfg, k_tecla):
    """Tipo em uso: hotkey preenchida e interruptor (`cura_*_ligada`) ligado."""
    k_liga = k_tecla.replace("_tecla", "_ligada")
    return cfg[k_tecla].strip() != "-" and bool(cfg.get(k_liga, True))


def niveis(cfg):
    """Níveis de magia de cura em uso (hotkey e interruptor)."""
    return [t for t in MAGIAS if usa(cfg, info(t)[2])]


def limite_magia(cfg):
    """Maior limite de vida entre os níveis de magia em uso (0 = nenhum)."""
    return max((cfg[info(t)[3]] for t in niveis(cfg)), default=0)


def limite_troca(cfg):
    """Vida em que a runa entra no lugar da magia: o maior limite entre a média e a forte em uso (0 =
    nenhuma). A leve fica de fora: com o limite dela (90%) a runa seria gasta à toa."""
    return max((cfg[info(t)[3]] for t in niveis(cfg) if t != "leve"), default=0)


def runa_no_lugar(cfg, pct, pouca_mana):
    """True se a runa cura no lugar da magia agora: pouca mana, vida abaixo do limite da magia e
    as duas configuradas."""
    return (pouca_mana and cfg.get("cura_runa_troca_ligada", True) and bool(niveis(cfg)) and usa(cfg, "cura_runa_tecla")
            and pct < limite_troca(cfg))


def escolher(cfg, pct, livres, mana=None, pouca_mana=False, sem_mana=()):
    """Quais tipos apertar agora: no máximo um por relógio livre. `livres` = relógios ("magia",
    "item") que já passaram do intervalo. Entre os níveis de magia, e entre poção e runa, vale o de
    limite menor. `sem_mana` = níveis de magia sem mana agora (cai para o seguinte).
    `mana` = % de mana (ou None para não olhar): a poção de mana só usa o relógio de item se a
    vida não precisou dele. `pouca_mana` = True: com a vida abaixo do limite da magia, a runa
    entra no lugar da magia e a poção de mana espera (ver `runa_no_lugar`)."""
    trocar = runa_no_lugar(cfg, pct, pouca_mana)
    por_relogio = {}
    for tipo, _, k_tecla, k_pct, relogio in TIPOS:
        if tipo in MAGIAS and (trocar or tipo in sem_mana):
            continue
        limite = max(cfg[k_pct], limite_troca(cfg)) if trocar and tipo == "runa" else cfg[k_pct]
        if relogio not in livres or not usa(cfg, k_tecla) or pct >= limite:
            continue
        atual = por_relogio.get(relogio)
        if atual is None or cfg[k_pct] < cfg[atual[1]]:
            por_relogio[relogio] = (tipo, k_pct)
    if (mana is not None and not trocar and "item" in livres and "item" not in por_relogio
            and usa(cfg, MANA[2]) and mana < cfg[MANA[3]]):
        por_relogio["item"] = (MANA[0], MANA[3])
    return [v[0] for v in por_relogio.values()]


def info(tipo):
    return next(t for t in TIPOS + (MANA,) if t[0] == tipo)


class Cura(LacoRapido, Funcao):
    chave = "cura"
    CRITICA = True
    nome = "Cura"
    aba = "cura"
    tecla_liga = "cura_tecla_liga"
    conflitos = ("offline",)
    avisos_junto = (("magia", "ele gasta a mana até a reserva e a magia de cura pode ficar sem mana "
                              "na hora. Na caça, deixe o Magic Level desligado."),)
    descricao = ("Olha a barra de vida várias vezes por segundo e aperta a hotkey de cura (magia, poção "
                 "ou runa) quando ela cai abaixo do limite. Funciona com ou sem o Cavebot.")
    ajustes = [
        ["Ligar/desligar de qualquer lugar com a tecla", "cura_tecla_liga"],
        ["Magia leve", "cura_leve_ligada", "hotkey", "cura_leve_tecla", "com a vida abaixo de", "cura_leve_pct", "%", "mana", "cura_leve_mana"],
        ["Magia média", "cura_magia_ligada", "hotkey", "cura_magia_tecla", "com a vida abaixo de", "cura_magia_pct", "%", "mana", "cura_magia_mana"],
        ["Magia forte", "cura_forte_ligada", "hotkey", "cura_forte_tecla", "com a vida abaixo de", "cura_forte_pct", "%", "mana", "cura_forte_mana"],
        ["~Mana 0 = o helper descobre sozinho. Vida abaixo de vários limites: usa a do limite menor; sem mana para ela, a seguinte. Sem mana para nenhuma, espera em vez de ficar tentando."],
        ["Poção de vida", "cura_pocao_ligada", "hotkey", "cura_pocao_tecla", "com a vida abaixo de", "cura_pocao_pct", "%"],
        ["Runa (UH)", "cura_runa_ligada", "hotkey", "cura_runa_tecla", "com a vida abaixo de", "cura_runa_pct", "%"],
        ["Pouca mana: runa no lugar da magia", "cura_runa_troca_ligada", "com a mana abaixo de", "cura_runa_mana_pct", "%  (a runa passa a valer no limite da MAGIA, não no dela; desligado = só o limite da runa)"],
        ["Poção de mana", "cura_mana_ligada", "hotkey", "cura_mana_tecla", "com a mana abaixo de", "cura_mana_pct", "% e sem mana nem para a magia (último caso)"],
        ["~Cada tipo tem o seu interruptor (desligado = não usa; a hotkey fica guardada). Hotkey - também desliga. Magia tem espera própria; poção, runa e poção de mana dividem a "
         "espera de item (vida primeiro; entre poção e runa, a de limite menor). A hotkey da runa no "
         "client deve ser \"usar em você\". Poção de mana nunca com o Magic Level ligado."],
        ["Emergência com vida abaixo de", "cura_emergencia_pct", "%  (cura mais rápida; Auto-ataque não looteia)"],
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.emergencia_ate = 0.0

    def emergencia(self):
        """True enquanto a vida está abaixo de `cura_emergencia_pct` (as outras funções deixam o
        mouse/foco livres e não looteiam)."""
        return self.ligada and not self.ctx.pausado.is_set() and time.monotonic() < self.emergencia_ate

    def desligar(self):
        self.emergencia_ate = 0.0
        super().desligar()

    def conferir_valores(self):
        c = self.cfg
        avisos = []
        usados = niveis(c)
        for t in usados:
            if c[CUSTOS[t]] > c["mana_total"]:
                avisos.append(f"a {info(t)[1]} de cura gasta {c[CUSTOS[t]]}, mais que a mana total "
                              f"({c['mana_total']}): nunca vai sair")
        # do mais leve para o mais forte os limites têm de descer
        for i, fraco in enumerate(usados):
            for forte in usados[i + 1:]:
                if c[info(forte)[3]] >= c[info(fraco)[3]]:
                    avisos.append(f"o limite da {info(forte)[1]} ({c[info(forte)[3]]}%) devia ser menor que o "
                                  f"da {info(fraco)[1]} ({c[info(fraco)[3]]}%)")
        if usa(c, "cura_mana_tecla") and usados and c["cura_mana_pct"] <= 0:
            avisos.append("poção de mana com 0%: nunca vai ser usada")
        return avisos

    def preparar(self):
        self.health = LeitorMana()
        self.t = {"magia": 0.0, "item": 0.0}
        self.espera = {"magia": 0.0, "item": 0.0}
        self.sem_health = 0
        self.t_sem_health = None   # desde quando não acho o Health (bip uma vez depois de ~10 s)
        self.zero_desde = None     # desde quando a vida lida é 0%
        self.emergencia_ate = 0.0
        self.avisou_magia = False
        self.magia_conferir = None   # (hora de conferir, mana antes, hora da tecla, nível) depois de soltar
        self.custos = {}             # nível -> custo aprendido (fração da barra)
        self.esperas = {}            # nível -> sem mana: só volta a soltar com a mana >= isso (fração)
        self.falhas = {}             # nível -> vezes seguidas que não saiu com mana de sobra
        self.falhou = {}             # nível -> até quando evitar (não saiu com mana de sobra: hotkey errada?)
        self.falta_mana = False      # última olhada: mana abaixo do custo da magia (não só conferindo)
        if all(not usa(self.cfg, k) for _, _, k, _, _ in TIPOS + (MANA,)):
            self.log("nenhum tipo de cura ligado (interruptores desligados ou hotkey -): só vou mostrar a vida", "aviso")

    def ler_mana(self, mana_f):
        """% de mana, só se a poção de mana está configurada e o Magic Level não está gastando.
        `mana_f` = fração da barra já lida nesta olhada (uma leitura só por olhada)."""
        if not usa(self.cfg, MANA[2]):
            return None
        ml = self.outra("magia")
        if ml is not None and ml.ligada:
            if not self.avisou_magia:
                self.avisou_magia = True
                self.log("Magic Level ligado: não uso poção de mana enquanto ele estiver gastando", "aviso")
            return None
        self.avisou_magia = False
        return None if mana_f is None else mana_f * 100

    # ----- mana da magia -----
    @property
    def magia_custo(self):
        return self.custos.get("magia")

    @property
    def magia_esperar(self):
        return self.esperas.get("magia")

    def custo_magia(self, nivel="magia"):
        """Custo da magia de cura do nível em fração da barra de mana (config ou aprendido), ou None."""
        c = self.cfg[CUSTOS[nivel]]
        if c > 0:
            return min(1.0, c / max(1, self.cfg["mana_total"]))
        return self.custos.get(nivel)

    def magia_sem_mana(self, mana_f, pct=0.0):
        """Níveis de magia que não vale soltar agora (sem mana, ou ainda conferindo a última: todos).
        `self.falta_mana` fica True só quando nenhum nível que a vida (`pct`, em %) pede tem mana;
        com a vida acima de todos os limites, quando nenhum nível ligado tem mana."""
        self.falta_mana = False
        usados = niveis(self.cfg)
        if mana_f is None or not usados:
            return set()
        agora = time.monotonic()
        if self.magia_conferir is not None and agora >= self.magia_conferir[0]:
            _, antes, t_tecla, nivel = self.magia_conferir
            self.magia_conferir = None
            queda = antes - mana_f
            nome = info(nivel)[1]
            if queda < QUEDA_MIN and self.relogio.atrapalhou(self.chave, t_tecla):
                # outra função soltou magia junto: a de cura caiu no exhaust, não é falta de mana
                self.esperas.pop(nivel, None)
            elif queda >= QUEDA_MIN:
                if self.cfg[CUSTOS[nivel]] <= 0 and nivel not in self.custos:
                    self.custos[nivel] = queda
                    self.log(f"{nome} de cura gasta ~{queda * self.cfg['mana_total']:.0f} de mana (medido)", "ok")
                self.esperas.pop(nivel, None)
                self.falhou.pop(nivel, None)
                self.falhas.pop(nivel, None)
            elif (self.custo_magia(nivel) or 9) <= mana_f:
                # uma falha só pode ser atraso do jogo ou magia solta na mão: tenta o mesmo nível de novo
                self.falhas[nivel] = self.falhas.get(nivel, 0) + 1
                if self.falhas[nivel] >= FALHAS_TROCA:
                    self.falhou[nivel] = agora + self.h.entre(*FALHOU_ESPERA)
                    self.log(f"{nome} de cura não saiu {self.falhas[nivel]} vezes e mana não falta: confira a "
                             "hotkey no client. Uso outro nível por uns segundos, se tiver", "aviso")
            else:
                custo = self.custo_magia(nivel)
                self.esperas[nivel] = min(1.0, custo if custo else mana_f + SUBIR_SEM_CUSTO)
                self.log(f"{nome} de cura não saiu (mana não caiu): sem mana, espero chegar em "
                         f"{self.esperas[nivel] * self.cfg['mana_total']:.0f}", "aviso")
        if self.magia_conferir is not None:
            return set(usados)   # ainda conferindo a última: não solta outra
        sem = set()
        for nivel in usados:
            custo = self.custo_magia(nivel)
            if custo is not None and mana_f < custo:
                sem.add(nivel)
                continue
            if nivel in self.esperas:
                if mana_f < self.esperas[nivel]:
                    sem.add(nivel)
                else:
                    del self.esperas[nivel]
        aplicaveis = [t for t in usados if pct < self.cfg[info(t)[3]]] or usados
        self.falta_mana = all(t in sem for t in aplicaveis)
        return sem | self.evitar([t for t in aplicaveis if t not in sem], agora)

    def evitar(self, podem, agora):
        """Dos níveis que daria para soltar, os que falharam há pouco. Nunca todos: se só sobram eles,
        libera o que falhou há mais tempo (tentar é melhor que não curar)."""
        ruins = {t for t in podem if self.falhou.get(t, 0.0) > agora}
        if ruins and len(ruins) == len(podem):
            ruins.discard(min(ruins, key=self.falhou.get))
        return ruins

    def pouca_mana(self, mana_f):
        """True se a runa deve curar no lugar da magia: sem mana nem para a magia, ou mana abaixo
        de `cura_runa_mana_pct` (esse limite não vale com o Magic Level ligado)."""
        if self.falta_mana:
            return True
        lim = self.cfg["cura_runa_mana_pct"]
        if mana_f is None or lim <= 0:
            return False
        ml = self.outra("magia")
        if ml is not None and ml.ligada:
            return False
        return mana_f * 100 < lim

    def passo(self):
        img = self.capturar()
        if img is None:
            self.emergencia_ate = 0.0
            return 2.0
        v = vida(self.health, img)
        agora = time.monotonic()
        if v is None:
            self.sem_health += 1
            self.emergencia_ate = 0.0
            if self.t_sem_health is None:
                self.t_sem_health = agora
            elif agora - self.t_sem_health > 10:
                self.t_sem_health = agora + 50  # próximo bip só daqui a ~1 min
                tela.bip()
                self.log("não acho o painel Health há 10 s: a Cura está cega (painel fechado/coberto?)", "erro")
            self.status("não achei o painel Health (barra de vida)  ·  esperando", "aviso")
            return 1.0
        self.sem_health = 0
        self.t_sem_health = None
        pct = v * 100
        if v <= 0.0:
            # 0% vivo não existe: morreu, ou algo cobre a barra. Apertar não adianta.
            if self.zero_desde is None:
                self.zero_desde = agora
            elif agora - self.zero_desde > 3:
                self.zero_desde = agora + 60
                tela.bip()
                self.log("vida lida 0% há 3 s (morreu? barra coberta?): não aperto nada", "erro")
            self.emergencia_ate = 0.0
            self.status("vida 0%?  ·  morto ou barra coberta, não aperto", "erro")
            return self.h.entre(0.3, 0.5)
        self.zero_desde = None
        emergencia = pct < self.cfg["cura_emergencia_pct"]
        if emergencia:
            self.emergencia_ate = agora + self.h.entre(*SEGURAR_EMERGENCIA)
        magias = niveis(self.cfg)
        precisa_mana = bool(magias) or usa(self.cfg, MANA[2])
        mana_f = self.health.fracao(img) if precisa_mana else None
        mana = self.ler_mana(mana_f)
        livres = {r for r in self.t if agora - self.t[r] >= self.espera[r]}
        sem = self.magia_sem_mana(mana_f, pct)
        if not magias:
            self.falta_mana = False
        pouca = self.pouca_mana(mana_f)
        if mana is not None and magias and not self.falta_mana:
            mana = None   # último caso: com mana para a magia, não toma poção de mana
        tipos = escolher(self.cfg, pct, livres, mana, pouca, sem)
        texto = f"vida {pct:.0f}%" + (f"  ·  mana {mana_f * 100:.0f}%" if mana_f is not None else "")
        if runa_no_lugar(self.cfg, pct, pouca):
            texto += "  ·  pouca mana: runa no lugar da magia"
        elif self.falta_mana and self.magia_conferir is None and pct < limite_magia(self.cfg):
            texto += "  ·  sem mana p/ magia, esperando"
        if not tipos:
            self.status(("EMERGÊNCIA  ·  " if emergencia else "") + texto, "aviso" if emergencia else "ok")
            return self.h.entre(0.08, 0.14) if emergencia else self.h.entre(0.12, 0.22)
        # vida antes da mana; com a magia e o item na mesma olhada, ordem sorteada
        tipos.sort(key=lambda t: (t == "mana", self.h.entre(0, 1)))
        for tipo in tipos:
            _, nome, k_tecla, _, relogio = info(tipo)
            magia = tipo in MAGIAS
            if magia and not self.relogio.reservar(self.chave):
                continue  # exhaust de outra magia que acabou de sair: a próxima olhada solta
            self.status(f"{'EMERGÊNCIA: ' if emergencia else ''}usando {nome} ({texto})", "aviso")
            reacao = self.rapido() * (0.5 if emergencia else 1.0)
            if not self.esperar(reacao) or self.ctx.pausado.is_set():
                if magia:
                    self.relogio.cancelar(self.chave)
                return 0.1
            tecla = self.cfg[k_tecla]
            if self.tecla_magia(tecla) if magia else self.ctx.entrada.tecla(self.jogo, tecla):
                if magia and mana_f is not None:
                    agora = time.monotonic()
                    self.magia_conferir = (agora + self.h.entre(*CONFERIR_MAGIA), mana_f, agora, tipo)
                self.t[relogio] = time.monotonic()
                self.espera[relogio] = self.h.entre(*INTERVALO)
                self.somar(f"curas ({nome})" if tipo != "mana" else "poções de mana")
        return self.h.entre(0.1, 0.18)


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    leitor = LeitorMana()
    v = vida(leitor, img)
    print(f"vida: {'NÃO ACHEI o painel Health' if v is None else f'{v * 100:.0f}%'}")
    m = leitor.fracao(img)
    print(f"mana: {'?' if m is None else f'{m * 100:.0f}%'}")
