"""Ciclo offline: treina no Training Zone com o jogo fechado, trocando a spear quando ela acaba.

Com o jogo fechado no Training Zone o personagem continua treinando e gastando as cargas da spear
(1 carga por segundo). Esta função calcula quando a spear da mão acaba e, nessa hora (mais um
atraso sorteado), abre o client, entra no personagem, troca a spear (puxa da mochila ou faz com
a magia), ataca o Dummy Target e fecha o jogo de novo.

Imagens em recursos/login/ (tiradas a 1920x1009, escala 132%):
  news_close.png       botão CLOSE do "Latest news" que aparece ao abrir o client
  login_botao.png      botão Login (conta e senha já ficam salvas no client: "Remember Me")
  enter_botao.png      botão Enter da lista de personagens
  force_exit.png       botão FORCE EXIT do aviso que aparece ao fechar a janela do jogo
  logout_botao.png     botão LOGOUT do mesmo aviso (sai do jogo direito; em combate não sai)
  training_zone.png    título "Training Zone" que aparece no alto do mapa dentro da zona
  dummy_nome.png       "Dummy Target" na Battlelist (sem ataque)
  dummy_nome_alvo.png  "Dummy Target" na Battlelist em vermelho (atacando)
"""
import ctypes
import re
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

from .. import ocr_windows, tela
from ..config import LOGS, RECURSOS
from .base import Funcao, Parada
from .spear import LeitorSpear

LOGIN = RECURSOS / "login"
MATCH_BOTAO = 0.85
MATCH_DUMMY = 0.9
MATCH_ZONA = 0.85         # título "Training Zone": ~1.0 dentro da zona, ~0.4 fora
VERMELHO_MIN = 40          # pixels vermelhos no nome do Dummy = está atacando (0 sem ataque, ~250 com)
TEMPO_ABRIR = 60           # s esperando a janela do client aparecer
TEMPO_ENTRAR = 120         # s do client aberto até estar dentro do jogo
WM_CLOSE = 0x0010
CARGAS_NOVA = 1500
CARGAS_JA_NOVA = 1450      # spear da mão com isso ou mais já conta como nova (não troca)
REFS_LOGIN = ("news_close", "login_botao", "enter_botao", "force_exit", "logout_botao",
              "training_zone", "dummy_nome", "dummy_nome_alvo")
# login que falhou (server save, internet...): espera cada vez mais antes de tentar de novo (s).
# Somam ~1 h: um server save (08/12 06:18 parou o ciclo com as esperas antigas, de ~15 min) dá tempo.
ESPERAS_FALHA = ((90, 180), (240, 360), (540, 720), (1200, 1500), (1200, 1500))
MAX_PRINTS = 30            # prints de falha guardados em logs/ (os mais velhos são apagados)


def tempo_em_minutos(texto):
    """'You can train here for 7h 14m.' -> 434. Aceita só horas ou só minutos. None se não achou."""
    t = texto.lower().replace(" ", "")
    m = re.search(r"for(?:(\d+)h)?(?:(\d+)m)?", t)
    if not m or (m.group(1) is None and m.group(2) is None):
        return None
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def _ler_ref(nome):
    return tela.carregar_imagem(LOGIN / nome)


def _ler_refs():
    return {n: _ler_ref(f"{n}.png") for n in REFS_LOGIN}


def guardar_print(img, nome):
    """Salva `img` em logs/<nome>_<data_hora>.png e apaga os mais velhos. Nunca levanta erro."""
    if img is None:
        return None
    try:
        LOGS.mkdir(exist_ok=True)
        arq = LOGS / f"{nome}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        tela.salvar_imagem(arq, img)
        velhos = sorted(LOGS.glob("*_????????_??????.png"), key=lambda p: p.stat().st_mtime)
        for p in velhos[:-MAX_PRINTS]:
            p.unlink(missing_ok=True)
        return arq.name
    except Exception:
        return None


def _quando(t):
    falta = max(0, int(t - time.time()))
    m, s = divmod(falta, 60)
    em = f"{m}m{s:02d}s" if m else f"{s}s"
    return f"{time.strftime('%H:%M:%S', time.localtime(t))} (em {em})"


class CicloOffline(Funcao):
    chave = "offline"
    religar_ao_abrir = False  # fecha e abre o jogo: só liga na mão
    conflitos = ("spear",)  # as duas mexem na spear da mão
    nome = "Ciclo offline"
    descricao = ("Treino com o jogo fechado no Training Zone: quando a spear da mão acaba, abre o "
                 "client, entra, troca a spear, ataca o Dummy Target e fecha o jogo de novo.")
    ajustes = [
        ["~Jogo aberto por você: só acompanha as cargas da mão. Quando você fechar, ele marca a hora "
         "de voltar."],
        ["Entrar entre", "offline_margem_min", "e", "offline_margem_max", "s depois da spear acabar"],
        ["~Em todo login troca a spear da mão (puxa a da mochila com mais cargas, ou faz com a magia),"
         " para durar ~25 min até o próximo."],
        ["Cada carga dura", "offline_seg_carga", "s com o jogo fechado"],
        ["Só puxar da mochila spear com pelo menos", "offline_puxar_min", "cargas (senão faz uma nova)"],
        ["Parar os logins quando o Training Zone tiver menos de", "offline_zona_min", "min"],
        ["Client:", "offline_exe"],
        ["~Conta e senha precisam estar salvas no client (Remember Me). Deixe a função Ethereal "
         "Spear desligada enquanto usa esta."],
    ]

    def preparar(self):
        self.spear = LeitorSpear()
        self.refs = _ler_refs()
        self.abri = False
        self.zona_min = None
        self.falhas = 0
        self.ultima = None  # (hora, cargas) da última leitura com o jogo aberto por você
        self.prox = float(self.cfg["offline_proximo"] or 0)
        if self.prox:
            self.log(f"próximo login marcado: {_quando(self.prox)}")

    # ----- agenda -----
    def agendar(self, t0, cargas, motivo=""):
        a, b = self.cfg.faixa("offline_margem_min", "offline_margem_max")
        margem = self.h.inteiro(a, b)
        dura = (cargas or 0) * float(self.cfg["offline_seg_carga"])
        self.prox = t0 + dura + margem
        self.cfg.definir("offline_proximo", self.prox)
        self.log(f"{motivo}spear com {cargas} cargas (~{int(dura // 60)} min) + {margem}s: "
                 f"próximo login {_quando(self.prox)}", "ok")

    def adiar(self, segundos, motivo):
        self.prox = time.time() + segundos
        self.cfg.definir("offline_proximo", self.prox)
        self.log(f"{motivo}; tento de novo {_quando(self.prox)}", "aviso")

    # ----- laço -----
    def passo(self):
        estado = self.jogo.estado()
        if estado == "fechado":
            if self.ultima:  # você acabou de fechar o jogo: conta a partir da última leitura
                t0, cargas = self.ultima
                self.ultima = None
                self.agendar(t0, cargas, "jogo fechado. ")
            if not self.prox:
                self.prox = time.time() + self.h.entre(5, 15)
            if time.time() < self.prox:
                self.status(f"jogo fechado  ·  próximo login {_quando(self.prox)}", "ok")
                return 2.0
            self.ciclo()
            return 2.0
        if estado == "minimizado":
            self.status("jogo minimizado  ·  esperando", "aviso")
            return 5.0
        # jogo aberto por você: só acompanha
        lido = self.ler_mao()
        if lido is None:
            return 5.0
        presente, cargas, _ = lido
        if presente and cargas is None:
            self.status("jogo aberto  ·  não consegui ler as cargas", "aviso")
            return 3.0
        cargas = cargas if presente else 0
        self.ultima = (time.time(), cargas)
        fim = time.time() + cargas * float(self.cfg["offline_seg_carga"])
        self.status(f"jogo aberto  ·  spear {cargas} cargas (acaba ~{time.strftime('%H:%M', time.localtime(fim))})"
                    "  ·  feche o jogo quando quiser", "ok")
        return 5.0

    # ----- um ciclo completo -----
    def ciclo(self):
        self.log("hora de trocar a spear: abrindo o client")
        try:
            if not self.abrir():
                return self.falhou("o client não abriu")
            if not self.entrar():
                return self.falhou("não consegui entrar no personagem")
            if not self.esperar(self.h.entre(2.5, 5)):
                return
            if not self.conferir_zona():
                arq = guardar_print(self.jogo.capturar(), "zona_falhou")
                self.log("o personagem NÃO está no Training Zone: saindo pelo Logout"
                         + (f" (print em logs/{arq})" if arq else ""), "erro")
                self.sair_logout()
                raise Parada("o personagem não está no Training Zone (acabou o tempo?). "
                             "Fiz logout e desliguei.")
            self.zona_min = self.ler_tempo_zona()
            self.atacar_dummy()
            cargas = self.arrumar_spear()
            if self.parar.is_set():
                return
            if not self.esperar(self.h.entre(1, 2.5)):
                return
            atacando = self.atacar_dummy()
            if not atacando:
                self.log("não confirmei o ataque no Dummy Target (Battlelist aberta?)", "aviso")
            if self.zona_min is not None and self.zona_min < self.cfg["offline_zona_min"]:
                self.prox = 0
                self.cfg.definir("offline_proximo", 0.0)
                self.esperar(self.h.entre(3, 8))
                self.fechar()
                raise Parada(f"Training Zone com só {self.zona_min} min de treino (limite "
                             f"{self.cfg['offline_zona_min']}). Troquei a spear, fechei o jogo e parei "
                             "os logins.")
            self.agendar(time.time(), cargas)
            self.falhas = 0
            self.somar("logins")
            self.esperar(self.h.entre(3, 8))
        except Parada:
            self.fechar()
            raise
        except Exception:
            self.fechar()
            raise
        if not self.parar.is_set():
            self.fechar()

    def encerrar(self):
        """Desligado no meio de um login: fecha o client que esta função abriu (antes ele ficava
        aberto, com o personagem online). Jogo aberto por você não é fechado."""
        if getattr(self, "abri", False):
            self.log("desligado no meio do login: fechando o jogo que eu abri", "aviso")
            self.fechar()

    def falhou(self, motivo):
        """Fecha o jogo e marca nova tentativa, esperando mais a cada falha seguida
        (~2, ~5, ~10, ~22 e ~22 min, ~1 h no total: dá tempo de um server save terminar). Depois disso, desliga."""
        self.fechar()
        self.falhas += 1
        if self.falhas > len(ESPERAS_FALHA):
            raise Parada(f"{motivo} ({self.falhas}x seguidas)")
        self.adiar(self.h.entre(*ESPERAS_FALHA[self.falhas - 1]),
                   f"{motivo} (falha {self.falhas} de {len(ESPERAS_FALHA) + 1})")

    def abrir(self):
        exe = Path(self.cfg["offline_exe"])
        if not exe.exists():
            raise Parada(f"não achei o client em {exe}")
        self.status("abrindo o client", "aviso")
        subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        self.abri = True
        fim = time.monotonic() + TEMPO_ABRIR
        while time.monotonic() < fim:
            if not self.esperar(1.0):
                return False
            if self.jogo.estado() == "ok":
                return True
        return False

    def entrar(self):
        """Passa pelo news, Login e Enter até ver o Inventory. True se entrou."""
        fim = time.monotonic() + TEMPO_ENTRAR
        while time.monotonic() < fim:
            if not self.esperar(self.h.entre(1.2, 2.2)):
                return False
            img = self.jogo.capturar()
            if img is None:
                continue
            inv, _ = self.spear.loc_inv.buscar(img)
            if inv is not None:
                self.log("entrei no personagem", "ok")
                return True
            for nome, texto in (("news_close", "fechando o news"), ("enter_botao", "clicando Enter"),
                                ("login_botao", "clicando Login")):
                pos = self.achar(img, nome)
                if pos:
                    self.status(f"entrando  ·  {texto}", "aviso")
                    self.clicar(*pos, raio=5)
                    self.esperar(self.h.entre(1.5, 3))
                    break
            else:
                self.status("entrando  ·  esperando o client", "aviso")
        arq = guardar_print(self.jogo.capturar(), "entrar_falhou")
        if arq:
            self.log(f"print de como o client estava: logs/{arq}", "aviso")
        return False

    def conferir_zona(self, quadros=5):
        """True se o título "Training Zone" aparece no alto do mapa (olha alguns quadros)."""
        ref = cv2.cvtColor(self.refs["training_zone"], cv2.COLOR_BGR2GRAY)
        melhor = -1.0
        for _ in range(quadros):
            img = self.jogo.capturar()
            if img is not None:
                H, W = img.shape[:2]
                cinza = cv2.cvtColor(img[:H // 3, W // 5:4 * W // 5], cv2.COLOR_BGR2GRAY)
                _, sc, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(cinza, ref, cv2.TM_CCOEFF_NORMED))
                melhor = max(melhor, float(sc))
                if sc >= MATCH_ZONA:
                    self.zona_pos = (x + W // 5, y)
                    return True
            if not self.esperar(self.h.entre(0.6, 1.2)):
                break
        self.log(f"título Training Zone não encontrado (parecido: {melhor:.2f})", "aviso")
        return False

    def ler_tempo_zona(self, tentativas=3):
        """Minutos de treino que ainda restam no Training Zone ("You can train here for 7h 14m."),
        ou None se não deu pra ler (aí o ciclo segue normalmente)."""
        tx, ty = getattr(self, "zona_pos", (None, None))
        if tx is None:
            return None
        for _ in range(tentativas):
            img = self.jogo.capturar()
            if img is None:
                return None
            # a frase fica logo abaixo do título, mais larga que ele
            recorte, _, _ = tela.recorte(img, tx - 55, ty + 40, tx + 175, ty + 66)
            try:
                texto = ocr_windows.ler(recorte)
            except Exception as e:
                self.log(f"OCR do Windows falhou: {e}", "aviso")
                texto = ""
            else:
                minutos = tempo_em_minutos(texto)
                if minutos is not None:
                    h, m = divmod(minutos, 60)
                    self.log(f"Training Zone: {h}h {m:02d}m de treino restante")
                    return minutos
            try:  # guarda o recorte que não deu pra ler, para entender depois (sempre o último)
                LOGS.mkdir(exist_ok=True)
                tela.salvar_imagem(LOGS / "zona_nao_lida.png", recorte)
            except Exception:
                pass
            if not self.esperar(self.h.entre(0.5, 1.0)):
                return None
        self.log(f"não consegui ler o tempo do Training Zone (lido: '{texto}')", "aviso")
        return None

    def sair_logout(self):
        """Sai do personagem pelo LOGOUT do aviso de fechar. Se não sair (combate), usa fechar()."""
        for _ in range(2):
            h = self.jogo.achar()
            if not h:
                break
            ctypes.windll.user32.PostMessageW(h, WM_CLOSE, 0, 0)
            time.sleep(self.h.entre(1.0, 1.6))
            img = self.jogo.capturar()
            pos = self.achar(img, "logout_botao") if img is not None else None
            if not pos:
                continue
            time.sleep(self.h.reacao())
            self.ctx.entrada.clique(self.jogo, *pos, raio=4)
            fim = time.monotonic() + 15
            while time.monotonic() < fim:
                time.sleep(1.0)
                img = self.jogo.capturar()
                if img is None or self.spear.loc_inv.buscar(img)[0] is None:
                    self.log("logout feito", "ok")
                    self.fechar()
                    return True
        self.log("o Logout não saiu do jogo (em combate?); fechando com FORCE EXIT", "aviso")
        self.fechar()
        return False

    def fechar(self):
        """Fecha o client que esta função abriu: X da janela e FORCE EXIT. True se fechou."""
        if not self.abri:
            return True
        self.status("fechando o jogo", "aviso")
        for _ in range(3):
            h = self.jogo.achar()
            if not h:
                break
            ctypes.windll.user32.PostMessageW(h, WM_CLOSE, 0, 0)
            fim = time.monotonic() + 8
            while time.monotonic() < fim and self.jogo.estado() != "fechado":
                time.sleep(self.h.entre(0.6, 1.1))
                img = self.jogo.capturar()
                pos = self.achar(img, "force_exit") if img is not None else None
                if pos:
                    time.sleep(self.h.reacao())
                    self.ctx.entrada.clique(self.jogo, *pos, raio=5)
                    time.sleep(self.h.entre(1.5, 2.5))
            if self.jogo.estado() == "fechado":
                break
        if self.jogo.estado() != "fechado":
            pid = self.jogo.pid()
            if pid:
                self.log("o jogo não fechou pelo FORCE EXIT; encerrando o processo", "aviso")
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
                time.sleep(2)
        fechou = self.jogo.estado() == "fechado"
        if fechou:
            self.abri = False
            self.log("jogo fechado")
        else:
            self.log("não consegui fechar o jogo", "erro")
        return fechou

    # ----- dentro do jogo -----
    def achar(self, img, nome, area=None, limiar=MATCH_BOTAO):
        """Centro da imagem `nome` na tela, ou None."""
        ref = self.refs[nome]
        pos, sc = tela.achar(img, ref, area)
        if sc < limiar:
            return None
        h, w = ref.shape[:2]
        return pos[0] + w // 2, pos[1] + h // 2

    def dummy(self, img):
        """(centro, atacando) do "Dummy Target" na Battlelist, ou (None, False)."""
        # busca em tons de cinza: o vermelho do nome atacado varia e atrapalha a busca colorida
        H, W = img.shape[:2]
        x0 = int(W * 0.7)
        cinza = cv2.cvtColor(img[:, x0:], cv2.COLOR_BGR2GRAY)
        ref = cv2.cvtColor(self.refs["dummy_nome"], cv2.COLOR_BGR2GRAY)
        r = cv2.matchTemplate(cinza, ref, cv2.TM_CCOEFF_NORMED)
        _, sc, _, (x, y) = cv2.minMaxLoc(r)
        if sc < MATCH_DUMMY:
            return None, False
        x += x0
        h, w = ref.shape[:2]
        b = img[y:y + h, x:x + w].astype(np.int16)
        vermelho = int(((b[:, :, 2] > 170) & (b[:, :, 1] < 130) & (b[:, :, 0] < 130)).sum())
        return (x + w // 2, y + h // 2), vermelho >= VERMELHO_MIN

    def atacar_dummy(self):
        """Clica no Dummy Target da Battlelist até o nome ficar vermelho. True se está atacando."""
        for _ in range(3):
            img = self.jogo.capturar()
            if img is None:
                return False
            pos, atacando = self.dummy(img)
            if pos is None:
                self.log("não achei o Dummy Target na Battlelist", "aviso")
                return False
            if atacando:
                return True
            self.status("atacando o Dummy Target", "aviso")
            self.clicar(*pos, raio=3)
            if not self.esperar(self.h.entre(0.8, 1.4)):
                return False
        img = self.jogo.capturar()
        return img is not None and self.dummy(img)[1]

    def ler_mao(self, tentativas=8):
        """(presente, cargas, reservas) com duas leituras iguais seguidas, ou None sem jogo/Inventory.
        Sem spear na mochila, olha mais quadros antes de acreditar."""
        r = self.ler_ate_bater(lambda img: self.spear.ler(img)[:3], self.spear.reservas, tentativas,
                               pronto=lambda vezes, res: bool(res) or vezes >= tentativas // 2)
        if r is None:
            return None
        presente, cargas, _, reservas, _ = r
        if cargas == 0:
            presente = False
        return presente, cargas, reservas

    def arrumar_spear(self):
        """Troca a spear da mão em todo login, tenha ela quantas cargas tiver, para o próximo login
        ser daqui a ~25 min. Só não troca se a da mão já é praticamente nova (>= CARGAS_JA_NOVA).
        Puxa da mochila a com mais cargas; sem nenhuma melhor que a da mão, aperta a magia da spear (`tecla`).
        Devolve as cargas da spear que ficou na mão."""
        lido = self.ler_mao()
        if lido is None:
            raise Parada("dentro do jogo mas não achei o Inventory")
        presente, cargas, _ = lido
        antes = (cargas if presente else 0)  # None = tem spear mas não li o número
        if antes is not None and antes >= CARGAS_JA_NOVA:
            self.log(f"spear da mão já está nova ({antes} cargas); não troco", "ok")
            return antes
        self.log(f"spear da mão com {antes if antes is not None else '?'} cargas: trocando")
        tentativas = self.cfg["max_tentativas"]
        for tentativa in range(tentativas + 1):
            if tentativa:
                lido = self.ler_mao()
                if lido is None:
                    raise Parada("dentro do jogo mas não achei o Inventory")
                presente, cargas, _ = lido
                if presente and cargas is not None and (
                        cargas >= CARGAS_JA_NOVA or (antes is not None and cargas > antes + 50)):
                    self.log(f"spear trocada: agora {cargas} cargas na mão", "ok")
                    return cargas
                if tentativa == tentativas:
                    break
            _, _, reservas = lido
            atual = (cargas if presente else 0) or 0
            # spear usada da mochila dura pouco e faz o próximo login vir cedo: só puxa as quase novas
            minimo = int(self.cfg["offline_puxar_min"])
            melhores = [r for r in reservas
                        if (r[0] or CARGAS_NOVA) > atual + 50 and (r[0] or CARGAS_NOVA) >= minimo]
            if melhores:
                c, (x, y) = max(melhores, key=lambda r: r[0] or CARGAS_NOVA)
                mx, my = self.spear.mao
                self.status(f"mão com {atual} cargas  ·  puxando spear da mochila ({c})", "aviso")
                self.arrastar(x + 15, y + 7, mx + 15, my + 7, raio=4)
                self.somar("da mochila")
                self.esperar(self.h.entre(0.8, 1.4))
            else:
                tecla = self.cfg["tecla"].upper()
                self.status(f"mão com {atual} cargas e nenhuma com {minimo}+ na mochila  ·  apertando {tecla}",
                            "aviso")
                while self.apertar_magia("tecla") is None and self.esperar(0.3):
                    pass  # outra magia acabou de sair: espera o exhaust
                self.somar(tecla)
                self.esperar(self.cfg["espera_apos_tecla"])
            if self.parar.is_set():
                return 0
        raise Parada("não consegui trocar a spear da mão (mochila visível? mana pra conjurar spear?)")

def testar(janela="Medivia"):
    """Mostra o que a função veria agora, sem clicar em nada."""
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print(f"jogo: {jogo.estado()}")
        return
    f = CicloOffline.__new__(CicloOffline)
    f.refs = _ler_refs()
    for n in ("news_close", "login_botao", "enter_botao", "force_exit"):
        print(f"{n}: {f.achar(img, n)}")
    pos, atacando = f.dummy(img)
    print(f"Dummy Target na Battlelist: {pos}  atacando: {atacando}")
