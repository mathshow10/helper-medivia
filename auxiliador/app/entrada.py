"""Teclado e mouse com tempos variados (nada de intervalos exatos e cliques no mesmo pixel).

Todos os números vêm do config (ritmo escolhido no painel) e são sorteados a cada uso.
"""
import ctypes
import ctypes.wintypes as wintypes
import random
import threading
import time

import keyboard

_user32 = ctypes.windll.user32
_MOUSE_RDOWN, _MOUSE_RUP = 0x0008, 0x0010
_MOUSE_LDOWN, _MOUSE_LUP = 0x0002, 0x0004

_rng = random.SystemRandom()


class Humano:
    """Sorteios de tempo e posição, todos lidos do config na hora (mudou no painel, já vale)."""

    def __init__(self, cfg):
        self.cfg = cfg

    @staticmethod
    def entre(a, b):
        a, b = (a, b) if a <= b else (b, a)
        return _rng.uniform(a, b)

    @staticmethod
    def inteiro(a, b):
        a, b = (int(a), int(b)) if a <= b else (int(b), int(a))
        return _rng.randint(a, b)

    @staticmethod
    def chance(p):
        return _rng.random() < p

    def tempo(self, base):
        """`base` segundos ± variação. Distribuição triangular: perto do base é mais comum."""
        v = float(self.cfg["variacao"])
        if base <= 0 or v <= 0:
            return max(0.0, base)
        return max(0.05, base * _rng.triangular(1 - v, 1 + v, 1))

    def reacao(self):
        return self.entre(*self.cfg.faixa("reacao_min", "reacao_max"))

    def segurar(self):
        return self.entre(*self.cfg.faixa("segurar_min", "segurar_max"))

    def distracao(self):
        """0 na maioria das vezes; de vez em quando, uma pausa extra."""
        if self.chance(float(self.cfg["distracao_chance"])):
            return self.entre(0.5, float(self.cfg["distracao_max"]))
        return 0.0

    def desvio(self, limite=None):
        """Deslocamento (dx, dy) com mais chance perto do centro."""
        d = int(self.cfg["clique_desvio"] if limite is None else limite)
        if d <= 0:
            return 0, 0
        f = lambda: max(-d, min(d, round(_rng.gauss(0, d / 2))))
        return f(), f()


# teclas simples que vão direto para a janela do jogo, sem precisar de foco
_VK = {f"f{n}": 0x6F + n for n in range(1, 25)}
_VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
_VK.update({"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "backspace": 0x08,
            "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "page up": 0x21,
            "page down": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
            **{f"num {n}": 0x60 + n for n in range(10)}})
_WM_KEYDOWN, _WM_KEYUP = 0x0100, 0x0101
_WM_CHAR = 0x0102
TEXTO_MAX = 100
CHAT_ESPERA = 2.0     # s que uma hotkey de letra espera o chat fechar (o normal é menos de 0,5 s)
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.IsWindow.argtypes = [wintypes.HWND]
_user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
_user32.MapVirtualKeyW.restype = wintypes.UINT
_user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short
_VK_ALT = 0x12


def em_segundo_plano(nome):
    """True se a tecla vai para o jogo sem trazer ele para a frente (F1-F12, letras, números...).
    Combinação com shift/ctrl/alt precisa do jogo em foco por um instante."""
    return (nome or "").strip().lower() in _VK


def digitavel(nome):
    """True se a tecla, com o chat aberto, sairia escrita no texto (letra, número, sinal, espaço)."""
    ultima = nome if len(nome) == 1 else nome.split("+")[-1].strip()
    return len(ultima) <= 1 or ultima == "space" or ultima.startswith("num ")


class Entrada:
    """Manda teclas e cliques para o jogo, de preferência sem tirar o foco de onde você está.

    - Tecla simples (F1–F12, letras, números...): vai direto para a janela do jogo, em segundo plano.
    - Combinação (ctrl+f7...) e clique: o jogo só aceita com ele em foco. Então ele vem para a frente
      por uma fração de segundo e o foco volta para a janela onde você estava.
    """

    def __init__(self, cfg):
        self.h = Humano(cfg)
        self._trava = threading.Lock()  # duas funções não mexem no foco/mouse ao mesmo tempo
        self._chat_livre = threading.Event()   # limpo = alguém está digitando no chat
        self._chat_livre.set()
        self._chat_pedido = threading.Event()
        self._chat_dono = None

    # ----- chat aberto -----
    def abrir_chat(self):
        """Quem vai digitar no chat avisa antes: até fechar_chat(), hotkey de letra/número das OUTRAS
        funções não é apertada (sairia no texto). Ela pede a vez, digitar() para e ela espera fechar."""
        with self._trava:   # espera acabar a tecla/clique que já estava saindo
            self._chat_dono = threading.get_ident()
            self._chat_pedido.clear()
            self._chat_livre.clear()

    def fechar_chat(self):
        self._chat_dono = None
        self._chat_livre.set()

    def chat_pedido(self):
        """True se outra função quer apertar uma hotkey de letra e está esperando o chat fechar."""
        return self._chat_pedido.is_set()

    def _chat_deixa(self, nome):
        return self._chat_livre.is_set() or self._chat_dono == threading.get_ident() or not digitavel(nome)

    def _vez_no_chat(self, nome):
        """False = o chat não fechou a tempo: não aperte (a letra sairia no texto)."""
        if self._chat_deixa(nome):
            return True
        self._chat_pedido.set()
        return self._chat_livre.wait(CHAT_ESPERA)

    def tecla(self, jogo, nome):
        if (nome or "").strip() in ("", "-"):
            return False  # "-" = hotkey desligada: nunca digitar no jogo
        hwnd = jogo.achar()
        if not hwnd:
            return False
        nome = nome.strip().lower()
        if not self._vez_no_chat(nome):
            return False
        vk = _VK.get(nome)
        if vk is not None:
            sc = _user32.MapVirtualKeyW(vk, 0)
            desce = 1 | (sc << 16)
            _user32.PostMessageW(hwnd, _WM_KEYDOWN, vk, desce)
            time.sleep(self.h.segurar())
            _user32.PostMessageW(hwnd, _WM_KEYUP, vk, desce | (3 << 30))
            return True
        with self._trava, _FocoRapido(hwnd, self.h) as ok:
            if ok:
                keyboard.press(nome)
                try:
                    time.sleep(self.h.segurar())
                finally:
                    keyboard.release(nome)
            return ok

    def segurar_tecla(self, jogo, nome, segundos):
        """Segura a tecla por `segundos` (como o dedo no teclado: repete o KEYDOWN a cada ~30 ms), para
        andar vários tiles sem parar entre eles. Só teclas do _VK (WASD, setas, F...). True se segurou."""
        hwnd = jogo.achar()
        vk = _VK.get((nome or "").strip().lower())
        if not hwnd or vk is None or not self._vez_no_chat(nome.strip().lower()):
            return False
        sc = _user32.MapVirtualKeyW(vk, 0)
        desce = 1 | (sc << 16)
        fim = time.monotonic() + segundos
        _user32.PostMessageW(hwnd, _WM_KEYDOWN, vk, desce)
        try:
            while time.monotonic() < fim:
                time.sleep(self.h.entre(0.025, 0.04))
                _user32.PostMessageW(hwnd, _WM_KEYDOWN, vk, desce | (1 << 30))
        finally:
            _user32.PostMessageW(hwnd, _WM_KEYUP, vk, desce | (3 << 30))
        return True

    def digitar(self, jogo, texto):
        """Escreve `texto` no jogo em segundo plano (WM_CHAR), letra a letra, com intervalos variados.
        O chat já tem de estar aberto; não manda Enter. False se não deu (jogo fechado, texto vazio,
        maior que TEXTO_MAX, com quebra de linha/controle ou emoji); None se parou no meio porque
        outra função precisa de uma hotkey de letra (ver abrir_chat). A trava é por letra: clique e
        tecla com shift/ctrl/alt das outras funções entram entre uma letra e outra."""
        texto = str(texto or "")
        if not texto.strip() or len(texto) > TEXTO_MAX:
            return False
        if any(ord(c) < 32 or ord(c) == 127 or ord(c) > 0xFFFF for c in texto):
            return False
        hwnd = jogo.achar()
        if not hwnd:
            return False
        for c in texto:
            if self.chat_pedido():
                return None
            with self._trava:
                if not _user32.PostMessageW(hwnd, _WM_CHAR, ord(c), 1):
                    return False
            time.sleep(self.h.entre(0.05, 0.14))
        return True

    def clique_direito(self, jogo, x, y, raio=None):
        """Clique direito em (x, y) da imagem do jogo (perto, nunca no mesmo pixel). True se clicou."""
        return self._clicar(jogo, x, y, raio, _MOUSE_RDOWN, _MOUSE_RUP)

    def clique(self, jogo, x, y, raio=None):
        """Clique esquerdo em (x, y) da imagem do jogo (perto, nunca no mesmo pixel). True se clicou."""
        return self._clicar(jogo, x, y, raio, _MOUSE_LDOWN, _MOUSE_LUP)

    def _esperar_mouse(self, limite=2.5):
        """Se você está segurando um botão do mouse (arrastando um item, por exemplo), espera
        soltar (até `limite` s) antes de o helper pegar o mouse. False se não soltou a tempo."""
        fim = time.monotonic() + limite
        while self.mouse_ocupado():
            if time.monotonic() > fim:
                return False
            time.sleep(self.h.entre(0.05, 0.1))
        return True

    def _clicar(self, jogo, x, y, raio, desce, sobe):
        hwnd = jogo.achar()
        if not hwnd or not self._esperar_mouse():
            return False
        dx, dy = self.h.desvio(raio)
        sx, sy = jogo.para_tela(x + dx, y + dy)
        with self._trava, _FocoRapido(hwnd, self.h) as ok:
            if not ok:
                return False
            pt = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            _user32.SetCursorPos(sx, sy)
            time.sleep(self.h.entre(0.03, 0.08))
            _user32.mouse_event(desce, 0, 0, 0, 0)
            try:
                time.sleep(self.h.segurar())
            finally:
                _user32.mouse_event(sobe, 0, 0, 0, 0)
            time.sleep(self.h.entre(0.04, 0.09))
            _user32.SetCursorPos(pt.x, pt.y)
            return True

    def ocupada(self):
        """True enquanto o próprio helper está mexendo no mouse/foco (clique, arrasto, tecla no
        ponto). Quem vigia o seu mouse usa isso para não confundir o clique do helper com o seu."""
        return self._trava.locked()

    @staticmethod
    def cursor():
        """Posição do cursor na tela (x, y)."""
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    @staticmethod
    def apertado(vk):
        """True se a tecla/botão (código virtual do Windows) está apertado agora. Só lê o estado:
        não instala gancho nenhum no mouse/teclado."""
        return bool(_user32.GetAsyncKeyState(vk) & 0x8000)

    def tecla_em_foco(self, jogo, nome):
        if (nome or "").strip() in ("", "-"):
            return False
        """Aperta a tecla só se o jogo já está em foco (você está jogando): não traz o jogo para a
        frente nem mexe no mouse. Para hotkey que usa o item no que está debaixo do seu mouse."""
        hwnd = jogo.achar()
        if not hwnd:
            return False
        nome = nome.strip().lower()
        if not self._vez_no_chat(nome):
            return False
        with self._trava:
            if _user32.GetForegroundWindow() != hwnd or not self._chat_deixa(nome):
                return False
            keyboard.press(nome)
            try:
                time.sleep(self.h.segurar())
            finally:
                keyboard.release(nome)
            return True

    @staticmethod
    def mouse_ocupado():
        """True se você está segurando algum botão do mouse (arrastando algo, por exemplo)."""
        return any(_user32.GetAsyncKeyState(b) & 0x8000 for b in (0x01, 0x02, 0x04))

    def tecla_no_ponto(self, jogo, x, y, nome, raio=None):
        """Leva o mouse até (x, y) da imagem do jogo e aperta a tecla com ele ali (hotkey que usa
        o item no que está debaixo do mouse, como a de tirar pele). O mouse e o foco voltam."""
        if (nome or "").strip() in ("", "-"):
            return False
        hwnd = jogo.achar()
        if not hwnd or not self._esperar_mouse():
            return False
        dx, dy = self.h.desvio(raio)
        tx, ty = jogo.para_tela(x + dx, y + dy)
        nome = nome.strip().lower()
        if not self._vez_no_chat(nome):
            return False
        with self._trava, _FocoRapido(hwnd, self.h) as ok:
            if not ok or not self._chat_deixa(nome):
                return False
            pt = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            sx, sy = pt.x, pt.y
            passos = self.h.inteiro(5, 10)
            for i in range(1, passos):
                t = i / passos
                t = t * t * (3 - 2 * t)  # acelera e freia
                _user32.SetCursorPos(round(sx + (tx - sx) * t + self.h.entre(-1.5, 1.5)),
                                     round(sy + (ty - sy) * t + self.h.entre(-1.5, 1.5)))
                time.sleep(self.h.entre(0.006, 0.018))
            _user32.SetCursorPos(tx, ty)
            time.sleep(self.h.entre(0.05, 0.12))
            keyboard.press(nome)
            try:
                time.sleep(self.h.segurar())
            finally:
                keyboard.release(nome)
            time.sleep(self.h.entre(0.06, 0.12))
            _user32.SetCursorPos(pt.x, pt.y)
            return True

    def arrastar(self, jogo, x1, y1, x2, y2, raio=None):
        """Arrasta com o botão esquerdo de (x1, y1) até (x2, y2) da imagem do jogo. True se arrastou.

        O caminho tem passos de tamanho e tempo variados, como uma mão de verdade; no fim o mouse
        e o foco voltam para onde estavam.
        """
        hwnd = jogo.achar()
        if not hwnd or not self._esperar_mouse():
            return False
        dx, dy = self.h.desvio(raio)
        ex, ey = self.h.desvio(raio)
        sx, sy = jogo.para_tela(x1 + dx, y1 + dy)
        tx, ty = jogo.para_tela(x2 + ex, y2 + ey)
        with self._trava, _FocoRapido(hwnd, self.h) as ok:
            if not ok:
                return False
            pt = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            _user32.SetCursorPos(sx, sy)
            time.sleep(self.h.entre(0.04, 0.09))
            _user32.mouse_event(_MOUSE_LDOWN, 0, 0, 0, 0)
            try:
                time.sleep(self.h.segurar())
                passos = self.h.inteiro(7, 13)
                for i in range(1, passos):
                    t = i / passos
                    t = t * t * (3 - 2 * t)  # acelera e freia
                    _user32.SetCursorPos(round(sx + (tx - sx) * t + self.h.entre(-1.5, 1.5)),
                                         round(sy + (ty - sy) * t + self.h.entre(-1.5, 1.5)))
                    time.sleep(self.h.entre(0.008, 0.022))
                _user32.SetCursorPos(tx, ty)
                time.sleep(self.h.entre(0.04, 0.09))
            finally:
                _user32.mouse_event(_MOUSE_LUP, 0, 0, 0, 0)
            time.sleep(self.h.entre(0.05, 0.1))
            _user32.SetCursorPos(pt.x, pt.y)
            return True


class _FocoRapido:
    """Traz o jogo para a frente e, ao sair, devolve o foco para quem estava antes."""

    def __init__(self, hwnd, h):
        self.hwnd, self.h = hwnd, h
        self.antes = None

    @staticmethod
    def _focar(hwnd):
        if _user32.GetForegroundWindow() == hwnd:
            return True
        # o Windows só deixa trocar o foco logo depois de uma tecla: um ALT "vazio" libera
        _user32.keybd_event(_VK_ALT, 0, 0, 0)
        _user32.keybd_event(_VK_ALT, 0, 2, 0)
        _user32.SetForegroundWindow(hwnd)
        for _ in range(30):
            if _user32.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.01)
        return False

    def __enter__(self):
        self.antes = _user32.GetForegroundWindow()
        if self.antes == self.hwnd:
            self.antes = None
            return True
        ok = self._focar(self.hwnd)
        if ok:
            time.sleep(self.h.entre(0.05, 0.1))
        return ok

    def __exit__(self, *exc):
        if self.antes and _user32.IsWindow(self.antes):
            time.sleep(self.h.entre(0.03, 0.07))
            self._focar(self.antes)
        return False
