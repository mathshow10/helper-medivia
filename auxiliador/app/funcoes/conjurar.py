"""Conjurar munição até a capacidade (cap) acabar.

Em rodadas, como o Magic Level: sorteia uma % da mana (entre `conjurar_gatilho_min` e
`conjurar_gatilho_max`), espera a mana chegar nela e aperta a hotkey de conjurar (padrão F11)
até a mana não dar mais; aí sorteia de novo. Para sozinha quando a Capacity fica abaixo do mínimo.

Leitura (painel Health aberto):
- Mana: o número "578 / 1670" escrito na barra (OCR do Windows, conferido com a fração da barra).
  Antes era só a fração da barra × `mana_total`: errava uns 10 de mana por pixel e, quando o level
  subia com a função ligada, a mana máxima ficava velha e a mana lida ficava baixa (13/12). Se o
  OCR não lê, volta para a barra × `mana_total`. A mana máxima lida no texto atualiza `mana_total`
  (depois de 2 leituras iguais).
- Cap: a linha "Capacity: 1120" logo abaixo da barra de %, lida com o OCR do Windows (~0,4 s).
  Fica a CAP_DY px abaixo da borda de cima da barra de mana (medido a 1920x1080, escala 132%).
"""
import logging
import re
import time

from .. import ocr_windows, tela
from .base import Funcao, Parada
from .magia import LeitorMana, conferir_mana_total

CAP_DY = (41, 61)        # faixa (dy a partir da borda da barra de mana) da linha "Capacity: 1120"
CAP_DX = 3               # px antes do começo da barra: a borda do painel Health (mais que isso pega a
                         # coluna da Battlelist ao lado e o OCR se perde; medido 09/12)
SEM_CAP_SEGUIDAS = 2     # mana caiu mas a cap não, tantas vezes seguidas = acabou o espaço
MAXIMA_IGUAIS = 2        # leituras seguidas da mesma mana máxima nova para trocar `mana_total`

log_arquivo = logging.getLogger("helper")


def interpretar_cap(texto):
    """'Capacity: 1120' -> 1120. O OCR às vezes só devolve o número, ou troca letra por dígito."""
    t = (texto or "").replace("O", "0").replace("o", "0")
    m = re.search(r"cap\w*\W*(\d+)", t, re.IGNORECASE)
    nums = [m.group(1)] if m else re.findall(r"\d+", t)
    if not nums:
        return None
    v = int(nums[-1])
    return v if 0 <= v <= 50000 else None


MANA_SPEAR = 35  # Conjure Ethereal Spear (docs/wiki/data/pages__Archer_Spells.txt)

def ler_cap(texto):
    """interpretar_cap, mas leitura com "%" não vale ("396" lido como "3%")."""
    return None if "%" in (texto or "") else interpretar_cap(texto)


class LeitorCap:
    def __init__(self, mana=None):
        self.mana = mana or LeitorMana()

    def area(self, img):
        """Recorte da linha "Capacity: ..." (ou None se não achei o painel Health)."""
        b = self.mana.barra(img)
        if b is None:
            return None
        bx0, bx1, y = b
        area, _, _ = tela.recorte(img, bx0 - CAP_DX, y + CAP_DY[0], bx1, y + CAP_DY[1])
        return None if area.size == 0 else area

    def ler(self, img):
        area = self.area(img)
        if area is None:
            return None
        try:
            return ocr_windows.ler_votando(area, ler_cap)
        except Exception as e:
            log_arquivo.warning("[Conjurar] OCR da cap falhou: %s", e)
            return None


class Conjurar(Funcao):
    chave = "conjurar"

    def conferir_valores(self):
        c = self.cfg
        precisa = c["conjurar_mana"] + self.reserva()
        if precisa > c["mana_total"]:
            return [f"custo + reserva ({precisa}) passa da mana total ({c['mana_total']}): nunca vai conjurar"]
        return []
    nome = "Conjurar até o cap"
    aba = "treino"
    conflitos = ("magia",)  # as duas gastam a mana com magias
    # só avisa da spear se a reserva não cobre a magia dela (Conjure Ethereal Spear custa 35, wiki)
    avisos_junto = (("spear", lambda cfg: None if int(cfg["conjurar_reserva"]) >= MANA_SPEAR else
                     f"o Conjurar gasta a mana até a reserva dele ({cfg['conjurar_reserva']}), e a "
                     f"spear precisa de {MANA_SPEAR}: aumente a reserva, senão a spear fica sem mana."),
                    ("comida", "o Conjurar gasta a mana até a reserva dele: deixe a reserva maior que "
                               "a mana da magia de comida."),
                    ("cura", "o Conjurar gasta a mana até a reserva dele: deixe a reserva maior que "
                             "a mana da magia de cura."))
    descricao = ("Espera a mana chegar num valor sorteado, conjura flecha até ela acabar e repete; "
                 "para sozinha quando a capacidade (cap) acaba. O painel Health precisa estar aberto.")
    ajustes = [
        ["Tecla da magia:", "conjurar_tecla", "custa", "conjurar_mana", "de mana"],
        ["Começar a conjurar com entre", "conjurar_gatilho_min", "e", "conjurar_gatilho_max", "% da mana"],
        ["~Sorteia de novo a cada rodada; conjura até a mana não dar mais."],
        ["~Combinação (shift+f1) traz o jogo para a frente por um instante a cada magia."],
        ["Parar quando a cap ficar abaixo de", "conjurar_cap_min", "oz"],
        ["~Ponha o peso de uma conjurada (ou um pouco mais), para a última caber."],
        ["Sempre deixar", "conjurar_reserva", "de mana sobrando (para a spear e a comida)"],
        ["Entre uma magia e outra:", "conjurar_intervalo_min", "a", "conjurar_intervalo_max", "segundos"],
        ["Quando a cap acabar, ligar o Magic Level", "conjurar_depois_magia"],
        ["~O Magic Level usa as magias e a reserva do cartão dele (não conjura nada)."],
    ]

    def preparar(self):
        self.leitor = LeitorMana()
        self.cap = LeitorCap(self.leitor)
        self.falhas = 0          # apertei e nada mudou
        self.sem_cap = 0         # mana caiu mas a cap não (flecha indo pro chão?)
        self.falhas_leitura = 0  # não consegui ler a cap
        self.cap_ini = None
        self.avisou_ocr = False
        self.conferido = None
        self.gastando = False
        self.piso = 0            # mana mínima aprendida: com menos que isso a magia não saiu
        self.gastos = []         # mana que caiu nas conjuradas que deram certo (custo de verdade)
        self.avisou_custo = False
        self.mana_vista = None   # última leitura (para a dica do cartão)
        self.mana_do_texto = False  # a última mana veio do número da barra (senão da fração)
        self.maxima_nova = None  # (valor, vezes): mana máxima diferente do config lida no texto
        self.cap_vista = None
        img = self.capturar()
        if img is not None:
            conferir_mana_total(self, self.leitor, img)
        self.sortear()

    def sortear(self, motivo=""):
        """Sorteia a mana em que a próxima rodada começa (% da mana máxima, nunca abaixo do custo)."""
        a, b = self.cfg.faixa("conjurar_gatilho_min", "conjurar_gatilho_max")
        total = int(self.cfg["mana_total"])
        precisa = self.precisa()
        self.gatilho = min(total, max(precisa, round(self.h.entre(a, b) / 100 * total)))
        self.log(f"{motivo}próxima rodada: conjura quando a mana chegar em {self.gatilho} "
                 f"(faixa {a}–{b}% de {total})")

    def custo(self):
        """Custo da magia: o do cartão, ou o que a mana caiu de verdade se for bem mais."""
        custo = int(self.cfg["conjurar_mana"])
        if len(self.gastos) >= 3:
            visto = sorted(self.gastos)[len(self.gastos) // 2]
            if visto > custo * 1.15:
                return visto
        return custo

    def reserva(self):
        """Mana que nunca gasta: a maior entre a reserva do cartão e a reserva global de combate."""
        return max(int(self.cfg["conjurar_reserva"]), int(self.cfg["reserva_combate"]))

    def precisa(self):
        """Mana mínima para apertar: custo + reserva, ou o piso aprendido quando a magia não saiu."""
        return max(self.custo() + self.reserva(), self.piso)

    def ao_mudar_config(self, chave):
        if chave in ("conjurar_mana", "conjurar_reserva", "mana_total"):
            self.piso = 0  # o usuário mexeu no custo: aprende de novo
            self.gastos = []
        if chave in ("conjurar_gatilho_min", "conjurar_gatilho_max", "conjurar_mana",
                     "conjurar_reserva", "mana_total") and self.ligada and not self.gastando:
            self.sortear("config mudou. ")

    # ----- leituras -----
    def ler(self):
        """(mana, cap) ou None (status já explica). cap pode ser None se o OCR não leu."""
        img = self.capturar()
        if img is None:
            return None
        mana = self.ler_mana(img)
        if mana is None:
            self.status("não achei o painel Health aberto no jogo  ·  esperando", "aviso")
            return None
        cap = self.cap.ler(img)
        self.mana_vista = mana
        if cap is not None:
            self.cap_vista = cap
        return mana, cap

    def ler_mana(self, img):
        """Mana atual: o número escrito na barra; se o OCR não leu, a fração da barra × mana_total."""
        try:
            lido = self.leitor.ler_texto(img)
        except Exception as e:
            log_arquivo.warning("[Conjurar] OCR da mana falhou: %s", e)
            lido = None
        if lido is None:
            self.mana_do_texto = False
            return self.leitor.mana(img, int(self.cfg["mana_total"]))
        atual, maxima = lido
        self.mana_do_texto = True
        self.conferir_maxima(maxima)
        return atual

    def conferir_maxima(self, maxima):
        """Mana máxima lida no texto: se mudou (level subiu) e repetiu, atualiza `mana_total`."""
        antes = int(self.cfg["mana_total"])
        if maxima == antes:
            self.maxima_nova = None
            return
        vezes = self.maxima_nova[1] + 1 if self.maxima_nova and self.maxima_nova[0] == maxima else 1
        self.maxima_nova = (maxima, vezes)
        if vezes < MAXIMA_IGUAIS:
            return
        self.maxima_nova = None
        self.cfg.definir("mana_total", maxima)
        self.ctx.fila.put(("config", "mana_total", maxima))
        self.log(f"mana máxima mudou: {antes} → {maxima} (li na barra do jogo, atualizei sozinho)", "ok")
        if not self.gastando:
            self.sortear()

    def acabar(self, motivo):
        """A cap acabou: desliga e, se `conjurar_depois_magia`, pede à janela para ligar o Magic
        Level (a janela liga pelo mesmo caminho do botão, que confere os conflitos)."""
        n = self.stats.get("conjuradas", 0)
        depois = bool(self.cfg["conjurar_depois_magia"]) and self.outra("magia") is not None
        extra = "; ligando o Magic Level" if depois else ""
        self.log(f"{motivo}: parei. {n} conjuradas{extra}.", "ok")
        self.status(f"terminou: {motivo}  ·  {n} conjuradas{extra}", "ok")
        tela.bip()
        self.desligar()
        if depois:
            # desligar() já marcou a parada (ligada = False): o conflito com o Magic Level some na hora
            self.ctx.fila.put(("ligar", "magia", f"{self.nome}: a cap acabou"))
        return 0

    # ----- rodada -----
    def passo(self):
        lido = self.ler()
        if lido is None:
            return 3.0
        mana, cap = lido
        if cap is None:
            self.falhas_leitura += 1
            if self.falhas_leitura >= 5:
                raise Parada("não consegui ler a Capacity no painel Health (5x seguidas).")
            self.status(f"mana {mana}  ·  não li a cap, tentando de novo", "aviso")
            return 1.5
        self.falhas_leitura = 0
        if self.cap_ini is None:
            self.cap_ini = cap
            self.log(f"começando com cap {cap} e mana {mana}/{self.cfg['mana_total']}")

        minimo = int(self.cfg["conjurar_cap_min"])
        if cap < minimo:
            # confere de novo antes de parar (o OCR pode ter comido um dígito)
            if not self.esperar(self.h.entre(0.3, 0.6)):
                return 0
            de_novo = self.ler()
            if de_novo is not None and de_novo[1] is not None and de_novo[1] < minimo:
                return self.acabar(f"cap {de_novo[1]} (abaixo de {minimo})")
            return 0.5

        custo = self.custo()
        precisa = self.precisa()
        if mana < precisa:
            if self.gastando:  # fim da rodada: espera encher de novo até outro valor sorteado
                self.gastando = False
                self.somar("rodadas")
                self.log(f"rodada terminou (mana {mana}).", "ok")
                self.sortear()
            self.status(f"cap {cap}  ·  mana {mana}, conjura em {self.gatilho}", "ok")
            return 2.0
        if not self.gastando:
            if mana < self.gatilho:
                self.status(f"cap {cap}  ·  mana {mana}, conjura em {self.gatilho}", "ok")
                return 2.0
            self.gastando = True
            self.log(f"mana {mana}: começando a conjurar")

        if self.falhas >= self.cfg["max_tentativas"]:
            raise Parada(f"{self.falhas}x apertei e nem a mana nem a cap caíram. Confira a hotkey "
                         f"{self.cfg['conjurar_tecla'].upper()} no client e o custo da magia.")

        tecla = str(self.cfg["conjurar_tecla"]).strip()
        if not self.relogio.reservar(self.chave):
            self.status(f"cap {cap}  ·  mana {mana}  ·  esperando a vez (outra magia)", "ok")
            return self.h.entre(0.15, 0.3)
        self.status(f"cap {cap}  ·  mana {mana}  ·  conjurando ({tecla.upper()})", "aviso")
        if not self.esperar(self.h.entre(0.02, 0.10)) or self.ctx.pausado.is_set():
            self.relogio.cancelar(self.chave)
            return 0.5
        if not self.tecla_magia(tecla):
            return 1.0
        t_tecla = time.monotonic()
        if not self.esperar(self.h.entre(*self.cfg.faixa("conjurar_intervalo_min",
                                                         "conjurar_intervalo_max"))):
            return 0
        depois = self.ler()
        if depois is None:
            return 3.0
        mana2, cap2 = depois
        caiu_mana = mana - mana2 >= max(5, custo // 2)
        caiu_cap = cap2 is not None and cap2 < cap
        if caiu_mana or caiu_cap:
            self.falhas = 0
            self.somar("conjuradas")
            if caiu_cap:
                self.sem_cap = 0
                if caiu_mana:
                    self.aprender_custo(mana - mana2)
            elif cap2 is not None:
                # gastou a mana e a cap ficou igual: sem cap/espaço, a munição vai pro chão
                self.sem_cap += 1
                self.log(f"a mana caiu ({mana} → {mana2}) mas a cap não ({cap})", "aviso")
                if self.sem_cap >= SEM_CAP_SEGUIDAS:
                    return self.acabar(f"a cap parou em {cap2} (sem espaço/cap para mais)")
        elif self.relogio.atrapalhou(self.chave, t_tecla):
            self.log(f"{tecla.upper()} caiu no exhaust de outra magia; não conto", "info")
        elif mana < 2 * custo + self.reserva():
            # (a beirada não sobe com o piso: hotkey errada de verdade ainda desliga com mana cheia)
            # na beirada da mana: a magia custa mais que o cartão diz (ou a barra lê um pouco
            # alto). Não é hotkey errada: sobe o piso e espera a mana subir (09/12 desligava 3x
            # seguidas com mana ~182 e custo 110 + reserva 70).
            self.piso = min(int(self.cfg["mana_total"]), mana + max(10, custo // 5))
            self.log(f"{tecla.upper()} não saiu com mana {mana}: a magia deve custar mais que "
                     f"{custo}. Só conjuro com {self.piso} ou mais.", "aviso")
            if self.gastando:
                self.gastando = False
                self.somar("rodadas")
                self.sortear()
        else:
            self.falhas += 1
            self.log(f"apertei {tecla.upper()} e nada caiu (mana {mana} → {mana2}, cap {cap} → {cap2})",
                     "aviso")
        return 0

    def detalhes(self):
        if not hasattr(self, "gatilho"):
            return []
        c = self.cfg
        total = int(c["mana_total"])
        a, b = c.faixa("conjurar_gatilho_min", "conjurar_gatilho_max")
        linhas = []
        if self.mana_vista is not None:
            fonte = "" if self.mana_do_texto else " (pela barra; não li o número)"
            linhas.append(f"Mana agora: {self.mana_vista} de {total}{fonte}")
        if self.gastando:
            linhas.append(f"Conjurando agora: vai até a mana ficar abaixo de {self.precisa()}")
        else:
            falta = "" if self.mana_vista is None else f" (faltam {max(0, self.gatilho - self.mana_vista)})"
            linhas.append(f"Próxima rodada conjura com mana {self.gatilho}{falta}")
        linhas.append(f"Alvo sorteado entre {a}% e {b}% da mana ({round(a / 100 * total)}–"
                      f"{round(b / 100 * total)})")
        custo = self.custo()
        txt = f"Custo da magia: {custo}"
        if custo != int(c["conjurar_mana"]):
            txt += f" (visto no jogo; o cartão diz {c['conjurar_mana']})"
        linhas.append(f"{txt}  ·  reserva {self.reserva()}")
        if self.piso > custo + self.reserva():
            linhas.append(f"Só conjura com {self.piso} ou mais (a magia falhou com menos)")
        if self.cap_vista is not None:
            gasto = f", gastou {self.cap_ini - self.cap_vista}" if self.cap_ini else ""
            linhas.append(f"Cap: {self.cap_vista} (começou com {self.cap_ini}{gasto})  ·  para abaixo de "
                          f"{c['conjurar_cap_min']}")
        return linhas

    def aprender_custo(self, caiu):
        """Guarda quanto a mana caiu numa conjurada (as últimas 7) e avisa uma vez se o custo de
        verdade é bem maior que o do cartão."""
        if caiu <= 0:
            return
        self.gastos = (self.gastos + [int(caiu)])[-7:]
        custo = self.custo()
        if custo != int(self.cfg["conjurar_mana"]) and not self.avisou_custo:
            self.avisou_custo = True
            self.log(f"a magia está gastando ~{custo} de mana (o cartão diz "
                     f"{self.cfg['conjurar_mana']}); uso {custo} até você corrigir.", "aviso")


def testar(janela="Medivia"):
    from ..config import Config
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    L = LeitorCap()
    f = L.mana.fracao(img)
    if f is None:
        print("não achei o painel Health aberto no jogo")
        return
    print(f"mana: {f:.1%} de {Config()['mana_total']}  ·  cap: {L.ler(img)}")
