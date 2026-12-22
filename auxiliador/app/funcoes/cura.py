"""Cura: aperta a hotkey de cura quando a vida cai abaixo do limite escolhido.

Função própria na aba Cura (saiu de dentro do Cavebot em 08/12). Funciona sozinha, com o Cavebot,
com o Auto-ataque ou com qualquer outra função ligada. Tecla global para ligar/desligar
(`cura_tecla_liga`, padrão `home`).

Três tipos, cada um com a sua hotkey e o seu limite de vida (%). Hotkey `-` = tipo desligado:
- **Magia** (`cura_magia_*`): tempo de espera próprio (magia não divide exhaust com item).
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
    ("magia", "magia", "cura_magia_tecla", "cura_magia_pct", "magia"),
    ("pocao", "poção", "cura_pocao_tecla", "cura_pocao_pct", "item"),
    ("runa", "runa", "cura_runa_tecla", "cura_runa_pct", "item"),
)
MANA = ("mana", "poção de mana", "cura_mana_tecla", "cura_mana_pct", "item")
INTERVALO = (1.05, 1.4)   # segundos sorteados entre curas do mesmo relógio (exhaust ~1 s)
CONFERIR_MAGIA = (0.45, 0.8)  # s depois de soltar a magia para ver se a mana caiu
QUEDA_MIN = 0.015             # queda mínima da barra de mana (fração) que conta como "a magia saiu"
SUBIR_SEM_CUSTO = 0.10        # sem custo conhecido: depois de falhar, espera a mana subir isso (fração)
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


def runa_no_lugar(cfg, pct, pouca_mana):
    """True se a runa cura no lugar da magia agora: pouca mana, vida abaixo do limite da magia e
    as duas configuradas."""
    return (pouca_mana and cfg.get("cura_runa_troca_ligada", True) and usa(cfg, "cura_magia_tecla") and usa(cfg, "cura_runa_tecla")
            and pct < cfg["cura_magia_pct"])


def escolher(cfg, pct, livres, mana=None, pouca_mana=False):
    """Quais tipos apertar agora: no máximo um por relógio livre. `livres` = relógios ("magia",
    "item") que já passaram do intervalo. Entre poção e runa vale a de limite menor.
    `mana` = % de mana (ou None para não olhar): a poção de mana só usa o relógio de item se a
    vida não precisou dele. `pouca_mana` = True: com a vida abaixo do limite da magia, a runa
    entra no lugar da magia e a poção de mana espera (ver `runa_no_lugar`)."""
    trocar = runa_no_lugar(cfg, pct, pouca_mana)
    por_relogio = {}
    for tipo, _, k_tecla, k_pct, relogio in TIPOS:
        if trocar and tipo == "magia":
            continue
        limite = max(cfg[k_pct], cfg["cura_magia_pct"]) if trocar and tipo == "runa" else cfg[k_pct]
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
        ["Magia", "cura_magia_ligada", "hotkey", "cura_magia_tecla", "com a vida abaixo de", "cura_magia_pct", "%"],
        ["Mana que a magia de cura gasta", "cura_magia_mana", "(0 = descobre sozinho; sem mana, espera em vez de ficar tentando)"],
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
        if usa(c, "cura_magia_tecla") and c["cura_magia_mana"] > c["mana_total"]:
            avisos.append(f"a magia de cura gasta {c['cura_magia_mana']}, mais que a mana total "
                          f"({c['mana_total']}): nunca vai sair")
        if usa(c, "cura_mana_tecla") and usa(c, "cura_magia_tecla") and c["cura_mana_pct"] <= 0:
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
        self.magia_conferir = None   # (hora de conferir, mana antes) depois de soltar a magia
        self.magia_custo = None      # custo aprendido (fração da barra)
        self.magia_esperar = None    # sem mana: só volta a soltar com a mana >= isso (fração)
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
    def custo_magia(self):
        """Custo da magia de cura em fração da barra de mana (config ou aprendido), ou None."""
        c = self.cfg["cura_magia_mana"]
        if c > 0:
            return min(1.0, c / max(1, self.cfg["mana_total"]))
        return self.magia_custo

    def magia_sem_mana(self, mana_f):
        """True se não vale soltar a magia agora (não tem mana). Também confere a última magia.
        `self.falta_mana` fica True só quando o motivo é falta de mana (não quando ainda está
        conferindo a última magia)."""
        self.falta_mana = False
        if mana_f is None:
            return False
        agora = time.monotonic()
        if self.magia_conferir is not None and agora >= self.magia_conferir[0]:
            _, antes, t_tecla = self.magia_conferir
            self.magia_conferir = None
            queda = antes - mana_f
            if queda < QUEDA_MIN and self.relogio.atrapalhou(self.chave, t_tecla):
                # outra função soltou magia junto: a de cura caiu no exhaust, não é falta de mana
                self.magia_esperar = None
            elif queda >= QUEDA_MIN:
                if self.cfg["cura_magia_mana"] <= 0 and self.magia_custo is None:
                    self.magia_custo = queda
                    self.log(f"magia de cura gasta ~{queda * self.cfg['mana_total']:.0f} de mana (medido)", "ok")
                self.magia_esperar = None
            else:
                custo = self.custo_magia()
                self.magia_esperar = min(1.0, custo if custo else mana_f + SUBIR_SEM_CUSTO)
                self.log(f"magia de cura não saiu (mana não caiu): sem mana, espero chegar em "
                         f"{self.magia_esperar * self.cfg['mana_total']:.0f}", "aviso")
        if self.magia_conferir is not None:
            return True   # ainda conferindo a última: não solta outra
        custo = self.custo_magia()
        if custo is not None and mana_f < custo:
            self.falta_mana = True
            return True
        if self.magia_esperar is not None:
            if mana_f < self.magia_esperar:
                self.falta_mana = True
                return True
            self.magia_esperar = None
        return False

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
        precisa_mana = usa(self.cfg, "cura_magia_tecla") or usa(self.cfg, MANA[2])
        mana_f = self.health.fracao(img) if precisa_mana else None
        mana = self.ler_mana(mana_f)
        livres = {r for r in self.t if agora - self.t[r] >= self.espera[r]}
        sem_mana = self.magia_sem_mana(mana_f) if usa(self.cfg, "cura_magia_tecla") else False
        if sem_mana:
            livres.discard("magia")
        pouca = self.pouca_mana(mana_f)
        if mana is not None and usa(self.cfg, "cura_magia_tecla") and not self.falta_mana:
            mana = None   # último caso: com mana para a magia, não toma poção de mana
        tipos = escolher(self.cfg, pct, livres, mana, pouca)
        texto = f"vida {pct:.0f}%" + (f"  ·  mana {mana_f * 100:.0f}%" if mana_f is not None else "")
        if runa_no_lugar(self.cfg, pct, pouca):
            texto += "  ·  pouca mana: runa no lugar da magia"
        elif sem_mana and self.magia_conferir is None and pct < self.cfg["cura_magia_pct"]:
            texto += "  ·  sem mana p/ magia, esperando"
        if not tipos:
            self.status(("EMERGÊNCIA  ·  " if emergencia else "") + texto, "aviso" if emergencia else "ok")
            return self.h.entre(0.08, 0.14) if emergencia else self.h.entre(0.12, 0.22)
        # vida antes da mana; com a magia e o item na mesma olhada, ordem sorteada
        tipos.sort(key=lambda t: (t == "mana", self.h.entre(0, 1)))
        for tipo in tipos:
            _, nome, k_tecla, _, relogio = info(tipo)
            magia = tipo == "magia"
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
                    self.magia_conferir = (agora + self.h.entre(*CONFERIR_MAGIA), mana_f, agora)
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
