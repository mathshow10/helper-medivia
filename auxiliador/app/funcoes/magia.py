"""Magic Level: espera a mana chegar num valor sorteado e gasta tudo com magias que vão variando.

Leitura (feita a 1920x1080, escala 132%): acha o título "Health" (recursos/health_ref.png) e
mede quanto da barra roxa de mana está cheia. Mana = fração da barra × mana máxima (config
`mana_total`). A mana máxima é conferida sozinha lendo o texto "228 / 710" da barra com o OCR do
Windows (ao ligar e a cada CONFERIR_TOTAL s): se o level subiu, `mana_total` é atualizada.
"""
import logging
import re
import time

import cv2
import numpy as np

from .. import ocr_windows, tela
from ..config import RECURSOS
from .base import Funcao, Parada

MATCH_HEALTH = 0.85
BORDA_DY = (30, 48)     # faixa (dy a partir do título) onde fica a borda de cima da barra de mana
BORDA_COR = 42          # cinza da borda das barras
BORDA_MIN = 100         # largura mínima (px) da borda para valer
TEXTO_DY = (3, 18)        # recorte do texto "495 / 545": de 3 px acima da borda até 18 abaixo (medido 09/12)
ENCHIMENTO_DY = (13, 16)  # linhas da barra abaixo do texto "495 / 545" (a partir da borda)
N_MAGIAS = 3
CONFERIR_TOTAL = 600    # de quanto em quanto tempo (s) relê a mana máxima no texto da barra

log_arquivo = logging.getLogger("helper")


def _trechos(cols, folga=1):
    """[(ini, fim)] das colunas seguidas (aceita buracos menores que `folga`)."""
    if cols.size == 0:
        return []
    quebras = np.flatnonzero(np.diff(cols) > folga)
    inicios = np.concatenate(([cols[0]], cols[quebras + 1]))
    fins = np.concatenate((cols[quebras], [cols[-1]]))
    return list(zip(inicios.tolist(), fins.tolist()))


def _mascara_mana(px):
    """Pixels roxos/azuis da barra de mana (o texto branco e o fundo escuro ficam de fora)."""
    b, g, r = px[..., 0], px[..., 1], px[..., 2]
    return (b > 100) & (b - r > 50) & (b - g > 80)


class LeitorMana:
    def __init__(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "health_ref.png"), MATCH_HEALTH,
                                    area_frac=(0.7, 0, 1, 0.7), margem=40, tela_toda=True)

    def barra(self, img):
        """(x0, x1, y) da parte de dentro da barra de mana (y = borda de cima), ou None."""
        pos, _ = self.loc.buscar(img)
        if pos is None:
            return None
        tx, ty = pos
        area, ax, ay = tela.recorte(img, tx - 60, ty + BORDA_DY[0], tx + 260, ty + BORDA_DY[1])
        area = area.astype(np.int16)
        cinza = (np.abs(area - BORDA_COR) <= 6).all(axis=2)
        melhor = None  # (largura, linha, x0, x1)
        for i, linha in enumerate(cinza):
            # maior trecho contínuo de cinza (buracos de até 2 px): um risco cinza de outro painel
            # na mesma linha não pode esticar a barra
            for c0, c1 in _trechos(np.flatnonzero(linha), folga=3):
                largura = c1 - c0
                if largura >= BORDA_MIN and (melhor is None or largura > melhor[0]):
                    melhor = (largura, i, c0, c1)
        if melhor is None:
            return None
        _, i, x0, x1 = melhor
        y = ay + i
        return ax + x0 + 1, ax + x1, y  # parte de dentro da barra

    def fracao(self, img):
        """Fração da barra de mana cheia (0 a 1), ou None se não achei o painel Health."""
        b = self.barra(img)
        if b is None:
            return None
        bx0, bx1, y = b
        faixa, _, _ = tela.recorte(img, bx0, y + ENCHIMENTO_DY[0], bx1, y + ENCHIMENTO_DY[1])
        if faixa.size == 0:
            return None
        cheio = _mascara_mana(faixa.astype(np.int16)).any(axis=0)
        if not cheio.any():
            return 0.0
        # o enchimento vai da esquerda até onde tem roxo
        return min(1.0, (int(np.flatnonzero(cheio)[-1]) + 1) / max(1, bx1 - bx0))

    def ler_total(self, img):
        """Mana máxima lida no texto "228 / 710" da barra (OCR do Windows), ou None.
        O texto fica em cima do roxo da barra: recorta da borda até embaixo do texto (o recorte antigo
        cortava o topo dos dígitos e o OCR lia "995" como "195") e deixa só os pixels claros e
        cinzas (o texto), sem o roxo. Só aceita a leitura "atual / máxima" que bate com a fração da
        barra: um número solto não vale mais (foi assim que o 195 entrou no config em 09/12)."""
        lido = self.ler_texto(img)
        return None if lido is None else lido[1]

    def ler_texto(self, img):
        """(atual, máxima) do texto "578 / 1670" da barra (OCR do Windows, ~0,05 s), ou None.
        Só vale a leitura que saiu igual 2 vezes e bate com a fração da barra (até 8%)."""
        area = self.area_texto(img)
        if area is None:
            return None
        fracao = self.fracao(img)
        return ocr_windows.ler_votando(area, lambda t: interpretar(t, fracao))

    def area_texto(self, img):
        b = self.barra(img)
        if b is None:
            return None
        bx0, bx1, y = b
        area, _, _ = tela.recorte(img, bx0, y - TEXTO_DY[0], bx1, y + TEXTO_DY[1])
        return None if area.size == 0 else area

    def mana(self, img, total):
        f = self.fracao(img)
        return None if f is None else int(round(f * total))


def preparar_texto(area):
    """Texto da barra sem o roxo (ver ocr_windows.preparar_claro)."""
    return ocr_windows.preparar_claro(area)


def interpretar(texto, fracao=None):
    """'228 / 710' -> (228, 710). O OCR às vezes lê a "/" como "1" ou "7" ('322 1 710', '3221710'):
    tenta essas leituras e fica com a que bate com a fração da barra."""
    nums = re.findall(r"\d+", texto or "")
    candidatos = []
    if len(nums) == 2:
        candidatos.append((nums[0], nums[1]))
    elif len(nums) == 3 and nums[1] in ("1", "7", "11", "17", "71"):
        candidatos.append((nums[0], nums[2]))
    elif len(nums) == 1:
        s = nums[0]
        for i in range(1, len(s) - 1):
            if s[i] in "17":
                candidatos.append((s[:i], s[i + 1:]))
    melhor = None
    for a, b in candidatos:
        atual, total = int(a), int(b)
        if not 50 <= total <= 10000 or atual > total:
            continue
        erro = abs(atual / total - fracao) if fracao is not None else 0.0
        if erro > 0.08:
            continue
        if melhor is None or erro < melhor[0]:
            melhor = (erro, atual, total)
    return None if melhor is None else (melhor[1], melhor[2])


def conferir_mana_total(f, leitor, img):
    """Lê a mana máxima (f = a função que está lendo: Magic Level ou Conjurar) no texto da barra e atualiza `mana_total` se mudou (level subiu).
    O OCR do Windows é instável: lê até 4 vezes e só aceita um valor que saiu 2 vezes."""
    f.conferido = time.monotonic()
    vistos = []
    total = None
    for n in range(4):
        if n:
            if not f.esperar(0.3):
                return
            img = f.capturar()
            if img is None:
                break
        try:
            v = leitor.ler_total(img)
        except Exception as e:
            log_arquivo.warning("[%s] OCR da mana falhou: %s", f.nome, e)
            v = None
        if v is not None and v in vistos:
            total = v
            break
        if v is not None:
            vistos.append(v)
    log_arquivo.info("[%s] OCR da mana máxima: %s -> %s", f.nome, vistos, total)
    if total is None:
        if not f.avisou_ocr:
            f.avisou_ocr = True
            f.log(f"não consegui ler a mana máxima na barra; usando {f.cfg['mana_total']} "
                  "(Mana máxima no cartão)", "aviso")
        return
    antes = int(f.cfg["mana_total"])
    if total == antes:
        return
    f.cfg.definir("mana_total", total)
    f.ctx.fila.put(("config", "mana_total", total))
    f.log(f"mana máxima mudou: {antes} → {total} (li na barra do jogo, atualizei sozinho)", "ok")


class Magia(Funcao):
    chave = "magia"

    def conferir_valores(self):
        c, total = self.cfg, self.cfg["mana_total"]
        avisos = []
        if c["magia_reserva"] >= total:
            avisos.append(f"a reserva ({c['magia_reserva']}) é maior que a mana total ({total}): nunca vai gastar")
        elif c["magia_gatilho_min"] > total:
            avisos.append(f"o gatilho ({c['magia_gatilho_min']}) é maior que a mana total ({total}): nunca começa")
        return avisos
    nome = "Magic Level"
    descricao = ("Espera a mana chegar num valor sorteado e gasta tudo com magias, trocando de magia "
                 "a cada vez. O painel Health precisa estar aberto.")
    ajustes = [
        ["Começar a gastar com entre", "magia_gatilho_min", "e", "magia_gatilho_max", "de mana"],
        ["~O número é sorteado de novo a cada rodada. Gasta até a mana não dar para nenhuma magia."],
        ["Mana máxima do personagem:", "mana_total"],
        ["~Ele confere sozinho no texto da barra ao ligar e a cada 10 min."],
        ["Magia 1: tecla", "magia1_tecla", "custa", "magia1_mana", "de mana"],
        ["Magia 2: tecla", "magia2_tecla", "custa", "magia2_mana", "de mana"],
        ["Magia 3: tecla", "magia3_tecla", "custa", "magia3_mana", "de mana"],
        ["~Tecla - desliga a magia. Cada vez ele sorteia uma das que a mana paga."],
        ["Sempre deixar", "magia_reserva", "de mana sobrando (para a spear e a comida)"],
        ["Entre uma magia e outra:", "magia_intervalo_min", "a", "magia_intervalo_max", "segundos"],
        ["~O jogo só aceita uma magia por segundo (exhaust). Abaixo de 1,0 ele perde magias."],
    ]

    def preparar(self):
        self.leitor = LeitorMana()
        self.gastando = False
        self.falhas = 0
        self.ultima = None
        self.conferido = None  # quando releu a mana máxima pela última vez
        self.avisou_ocr = False
        self.espera_ini = None  # (hora, mana) do começo da espera, para estimar quanto falta
        img = self.capturar()
        if img is not None:
            self.conferir_total(img)
        self.sortear()

    def detalhes(self):
        if not hasattr(self, "gatilho"):
            return []
        a, b = self.cfg.faixa("magia_gatilho_min", "magia_gatilho_max")
        acao = "Gastando agora" if self.gastando else f"Próxima rodada gasta com mana {self.gatilho}"
        return [acao, f"Alvo sorteado entre {a} e {b}  ·  reserva {self.cfg['magia_reserva']}"]

    def sortear(self, motivo=""):
        a, b = self.cfg.faixa("magia_gatilho_min", "magia_gatilho_max")
        total = int(self.cfg["mana_total"])
        self.gatilho = min(self.h.inteiro(a, b), total)
        self.espera_ini = None
        self.log(f"{motivo}próxima rodada: gasta quando a mana chegar em {self.gatilho} (faixa {a}–{b})")

    def ao_mudar_config(self, chave):
        if chave in ("magia_gatilho_min", "magia_gatilho_max", "mana_total") and self.ligada \
                and not self.gastando:
            self.sortear("config mudou. ")

    def conferir_total(self, img):
        conferir_mana_total(self, self.leitor, img)

    def magias(self):
        """Lista de (tecla, custo) das magias ligadas."""
        lista = []
        for n in range(1, N_MAGIAS + 1):
            tecla = str(self.cfg[f"magia{n}_tecla"]).strip().lower()
            custo = int(self.cfg[f"magia{n}_mana"])
            if tecla and tecla != "-" and custo > 0:
                lista.append((tecla, custo))
        return lista

    def ler_mana(self):
        img = self.capturar()
        if img is None:
            return None
        try:
            lido = self.leitor.ler_texto(img)  # o número da barra é exato; a fração erra ~1 px
        except Exception as e:
            log_arquivo.warning("[Magic Level] OCR da mana falhou: %s", e)
            lido = None
        m = lido[0] if lido else self.leitor.mana(img, int(self.cfg["mana_total"]))
        if m is None:
            self.status("não achei o painel Health aberto no jogo  ·  esperando", "aviso")
        return m

    def escolher(self, possiveis):
        """Sorteia uma magia; evita repetir a última quando tem outra opção."""
        if len(possiveis) > 1 and self.ultima is not None:
            outras = [m for m in possiveis if m[0] != self.ultima]
            # às vezes repete mesmo assim, pra não ficar alternando certinho
            if outras and not self.h.chance(0.25):
                possiveis = outras
        return possiveis[self.h.inteiro(0, len(possiveis) - 1)]

    def falta(self, mana):
        """'  (~4 min)': estimativa de quanto falta para o gatilho, pela velocidade da regeneração."""
        agora = time.monotonic()
        if self.espera_ini is None or mana < self.espera_ini[1]:
            self.espera_ini = (agora, mana)  # (re)começa a medir (a mana caiu por outro motivo)
            return ""
        t0, m0 = self.espera_ini
        if agora - t0 < 30 or mana <= m0:
            return ""
        seg = (self.gatilho - mana) / ((mana - m0) / (agora - t0))
        return f"  (~{max(1, round(seg / 60))} min)"

    def terminar(self, mana):
        self.gastando = False
        self.falhas = 0
        self.somar("rodadas")
        self.log(f"mana gasta (sobrou {mana}).", "ok")
        self.sortear()

    def passo(self):
        lista = self.magias()
        if not lista:
            self.status("nenhuma magia configurada  ·  ponha a tecla e o custo em Configurar", "aviso")
            return 3.0
        mana = self.ler_mana()
        if mana is None:
            return 3.0
        total = int(self.cfg["mana_total"])

        if not self.gastando:
            if mana >= self.gatilho:
                self.gastando, self.falhas = True, 0
                self.log(f"mana {mana}/{total}: começando a gastar")
            else:
                if self.conferido is None or time.monotonic() - self.conferido > CONFERIR_TOTAL:
                    img = self.capturar()
                    if img is not None:
                        antes = total
                        self.conferir_total(img)
                        if int(self.cfg["mana_total"]) != antes:
                            self.sortear()
                            return 1.0
                self.status(f"mana {mana}/{total}  ·  gasta em {self.gatilho}{self.falta(mana)}", "ok")
                return 2.0

        livre = mana - max(int(self.cfg["magia_reserva"]), int(self.cfg["reserva_combate"]))  # a reserva fica para a spear e a comida
        possiveis = [m for m in lista if m[1] <= livre]
        if not possiveis:
            self.terminar(mana)
            return 3.0

        if self.falhas >= self.cfg["max_tentativas"]:
            raise Parada(f"{self.falhas}x apertei e a mana não caiu. Confira a hotkey / se a magia "
                         "pode ser usada (level, exhaust, premium).")

        if not self.relogio.reservar(self.chave):
            # outra magia acabou de sair (exhaust) ou a Cura/spear/comida quer a vez: espera
            self.status(f"mana {mana}/{total}  ·  esperando a vez (outra magia)", "ok")
            return self.h.entre(0.15, 0.3)
        tecla, custo = self.escolher(possiveis)
        self.status(f"mana {mana}/{total}  ·  gastando ({tecla.upper()}, {custo})", "aviso")
        # reação curta, própria do treino de magia (não usa a do ritmo, que é mais lenta)
        if not self.esperar(self.h.entre(0.02, 0.10)) or self.ctx.pausado.is_set():
            self.relogio.cancelar(self.chave)
            return 0.5
        if not self.tecla_magia(tecla):
            return 1.0
        t_tecla = time.monotonic()
        self.ultima = tecla
        self.somar(tecla.upper())
        # espera só o exhaust das magias (~1 s); o intervalo é sorteado na faixa do cartão
        if not self.esperar(self.h.entre(*self.cfg.faixa("magia_intervalo_min", "magia_intervalo_max"))):
            return 0
        depois = self.ler_mana()
        if depois is None:
            return 3.0
        # caiu pelo menos metade do custo (a barra tem ~3 de mana por pixel e a mana regenera)
        if mana - depois >= max(5, custo // 2):
            self.falhas = 0
            self.somar("mana", mana - depois)
        elif self.relogio.atrapalhou(self.chave, t_tecla):
            self.log(f"{tecla.upper()} caiu no exhaust de outra magia (mana {mana} → {depois}); não conto", "info")
        else:
            self.falhas += 1
            self.log(f"apertei {tecla.upper()} e a mana não caiu ({mana} → {depois})", "aviso")
        return 0  # emenda direto na próxima magia (sem a pausa extra do ritmo)


def testar(janela="Medivia"):
    from ..config import Config
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    L = LeitorMana()
    f = L.fracao(img)
    if f is None:
        print("não achei o painel Health aberto no jogo")
        return
    total = Config()["mana_total"]
    print(f"barra de mana: {f:.1%}  ≈ {round(f * total)} / {total}")
