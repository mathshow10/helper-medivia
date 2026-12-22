"""Leitura do jogo: imagem da janela do jogo e busca de imagens (template matching).

As áreas de busca são frações da janela (não pixels fixos), e cada imagem achada tem a última
posição guardada: a próxima busca começa em volta dela, o que é bem mais rápido que varrer a tela.
"""
import ctypes
import ctypes.wintypes as w
from pathlib import Path

import cv2
import numpy as np

try:  # coordenadas em pixels físicos (tem que vir antes de criar janela ou capturar)
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

_user32 = ctypes.windll.user32
_gdi32 = ctypes.windll.gdi32


def carregar_imagem(caminho):
    """cv2.imread que aceita acentos no caminho e falha com mensagem clara."""
    caminho = Path(caminho)
    dados = np.fromfile(str(caminho), dtype=np.uint8) if caminho.exists() else None
    img = cv2.imdecode(dados, cv2.IMREAD_COLOR) if dados is not None and dados.size else None
    if img is None:
        raise FileNotFoundError(f"não consegui abrir a imagem {caminho.name}")
    return img


def salvar_imagem(caminho, img):
    ok, buf = cv2.imencode(Path(caminho).suffix or ".png", img)
    if not ok:
        raise OSError(f"não consegui gravar {caminho}")
    buf.tofile(str(caminho))


class _BIH(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD),
                ("biClrImportant", w.DWORD)]


def _assinar():
    H = w.HANDLE
    _user32.GetDC.restype = H
    _user32.GetDC.argtypes = [w.HWND]
    _user32.ReleaseDC.argtypes = [w.HWND, H]
    _user32.PrintWindow.argtypes = [w.HWND, H, w.UINT]
    _user32.GetForegroundWindow.restype = w.HWND
    _gdi32.CreateCompatibleDC.restype = H
    _gdi32.CreateCompatibleDC.argtypes = [H]
    _gdi32.CreateCompatibleBitmap.restype = H
    _gdi32.CreateCompatibleBitmap.argtypes = [H, ctypes.c_int, ctypes.c_int]
    _gdi32.SelectObject.restype = H
    _gdi32.SelectObject.argtypes = [H, H]
    _gdi32.GetDIBits.argtypes = [H, H, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]
    _gdi32.DeleteObject.argtypes = [H]
    _gdi32.DeleteDC.argtypes = [H]
    # o resto das chamadas usadas aqui (sem isso, um HWND grande pode dar erro no Windows 64 bits)
    _user32.IsWindow.argtypes = [w.HWND]
    _user32.IsWindowVisible.argtypes = [w.HWND]
    _user32.IsIconic.argtypes = [w.HWND]
    _user32.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    _user32.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
    _user32.ScreenToClient.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
    _user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    _user32.GetWindowThreadProcessId.restype = w.DWORD


_assinar()
_NAVEGADORES = {"Chrome_WidgetWin_1", "MozillaWindowClass", "ApplicationFrameWindow"}
_ENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)


def _classe(hwnd):
    buf = ctypes.create_unicode_buffer(64)
    _user32.GetClassNameW(hwnd, buf, 64)
    return buf.value


def titulo(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


class JanelaJogo:
    """A janela do jogo: acha pelo começo do título, lê a imagem dela e converte coordenadas.

    A imagem vem direto da janela (PrintWindow), então a leitura funciona mesmo com outra janela
    por cima. Só não dá com o jogo minimizado. As coordenadas das imagens são da área interna da
    janela; para clicar, converta com para_tela().
    """

    def __init__(self, nome):
        self.nome = nome
        self.hwnd = None

    def _procurar(self):
        achadas = []

        def cb(h, _):
            if _user32.IsWindowVisible(h) and self._confere(h):
                achadas.append(h)
            return True

        _user32.EnumWindows(_ENUM(cb), 0)
        # o client é uma janela SDL: se tiver outra janela com o mesmo título (pasta, etc.), ela perde
        for h in achadas:
            if _classe(h) == "SDL_app":
                return h
        return achadas[0] if achadas else None

    def pid(self):
        h = self.achar()
        if not h:
            return None
        p = w.DWORD()
        _user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        return p.value or None

    def _confere(self, h):
        """Título igual ao nome ou "nome - personagem" (evita pegar aba do navegador com o nome)."""
        t = titulo(h)
        if not (t == self.nome or t.startswith(self.nome + " - ")):
            return False
        return _classe(h) not in _NAVEGADORES

    def achar(self):
        h = self.hwnd
        if not h or not _user32.IsWindow(h) or not self._confere(h):
            h = self.hwnd = self._procurar()
        return h

    def estado(self):
        """'ok', 'minimizado' ou 'fechado'."""
        h = self.achar()
        if not h:
            return "fechado"
        return "minimizado" if _user32.IsIconic(h) else "ok"

    def em_foco(self):
        h = self.achar()
        return bool(h) and _user32.GetForegroundWindow() == h

    def para_tela(self, x, y):
        pt = w.POINT(int(x), int(y))
        _user32.ClientToScreen(self.achar(), ctypes.byref(pt))
        return pt.x, pt.y

    def da_tela(self, x, y):
        """Ponto da tela (cursor) em coordenadas da imagem do jogo. None sem o jogo."""
        h = self.achar()
        if not h:
            return None
        pt = w.POINT(int(x), int(y))
        _user32.ScreenToClient(h, ctypes.byref(pt))
        return pt.x, pt.y

    def capturar(self):
        """Imagem BGR da área interna da janela, ou None se o jogo está fechado/minimizado."""
        if self.estado() != "ok":
            return None
        h = self.hwnd
        r = w.RECT()
        _user32.GetClientRect(h, ctypes.byref(r))
        W, H = r.right, r.bottom
        if W < 50 or H < 50:
            return None
        hdc = _user32.GetDC(h)
        mdc = _gdi32.CreateCompatibleDC(hdc)
        bmp = _gdi32.CreateCompatibleBitmap(hdc, W, H)
        antigo = _gdi32.SelectObject(mdc, bmp)
        try:
            ok = _user32.PrintWindow(h, mdc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
            bi = _BIH(ctypes.sizeof(_BIH), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
            buf = np.empty((H, W, 4), np.uint8)
            linhas = _gdi32.GetDIBits(mdc, bmp, 0, H, buf.ctypes.data, ctypes.byref(bi), 0)
        finally:
            _gdi32.SelectObject(mdc, antigo)
            _gdi32.DeleteObject(bmp)
            _gdi32.DeleteDC(mdc)
            _user32.ReleaseDC(h, hdc)
        if not ok or linhas != H:
            return None
        img = np.ascontiguousarray(buf[:, :, :3])
        if not img[::16, ::16].any():  # tudo preto: a captura falhou
            return None
        return img


def bip():
    try:
        _user32.MessageBeep(0x30)
    except Exception:
        pass


def recorte(img, x0, y0, x1, y1):
    """Recorta limitado às bordas da imagem. Devolve (pedaço, x0, y0)."""
    h, w = img.shape[:2]
    x0, y0 = max(0, int(x0)), max(0, int(y0))
    x1, y1 = min(w, int(x1)), min(h, int(y1))
    return img[y0:y1, x0:x1], x0, y0


def achar(img, ref, area=None):
    """((x, y), score) do melhor lugar de `ref` dentro de `area` (x0, y0, x1, y1) em pixels."""
    x0 = y0 = 0
    if area:
        img, x0, y0 = recorte(img, *area)
    if img.shape[0] < ref.shape[0] or img.shape[1] < ref.shape[1]:
        return (x0, y0), -1.0
    r = cv2.matchTemplate(img, ref, cv2.TM_CCOEFF_NORMED)
    _, sc, _, (x, y) = cv2.minMaxLoc(r)
    return (x + x0, y + y0), float(sc)


def achar_todos(img, ref, limiar, area=None, maximo=40, raio=15):
    """Todas as posições (x, y, score) de `ref` acima do limiar dentro de `area`, da melhor pra pior.

    Depois de cada achado apaga a vizinhança (`raio` px), então cada item aparece uma vez só.
    """
    x0 = y0 = 0
    if area:
        img, x0, y0 = recorte(img, *area)
    h, w = ref.shape[:2]
    if img.shape[0] < h or img.shape[1] < w:
        return []
    r = cv2.matchTemplate(img, ref, cv2.TM_CCOEFF_NORMED)
    achados = []
    for _ in range(maximo):
        _, sc, _, (x, y) = cv2.minMaxLoc(r)
        if sc < limiar:
            break
        r[max(0, y - raio):y + raio + 1, max(0, x - raio):x + raio + 1] = -1
        achados.append((x + x0, y + y0, float(sc)))
    return achados


class Localizador:
    """Acha uma imagem na tela lembrando de onde ela estava da última vez.

    Ordem da busca: em volta da última posição -> área provável (frações da tela) -> tela toda
    (só se `tela_toda`). Quando a imagem some, guarda a última posição por um tempo.
    """

    def __init__(self, ref, limiar, area_frac=(0, 0, 1, 1), margem=40, tela_toda=False, inicio=None):
        self.ref = ref
        self.limiar = limiar
        self.area_frac = area_frac
        self.margem = margem
        self.tela_toda = tela_toda
        self.ultima = tuple(inicio) if inicio else None
        self.h, self.w = ref.shape[:2]

    def buscar(self, img):
        """((x, y), score) se achou acima do limiar; senão (None, melhor score)."""
        melhor = -1.0
        if self.ultima:
            x, y = self.ultima
            m = self.margem
            pos, sc = achar(img, self.ref, (x - m, y - m, x + self.w + m, y + self.h + m))
            if sc >= self.limiar:
                self.ultima = pos
                return pos, sc
            melhor = sc
        H, W = img.shape[:2]
        fx0, fy0, fx1, fy1 = self.area_frac
        areas = [(fx0 * W, fy0 * H, fx1 * W, fy1 * H)]
        if self.tela_toda and self.area_frac != (0, 0, 1, 1):
            areas.append(None)
        for area in areas:
            pos, sc = achar(img, self.ref, area)
            if sc >= self.limiar:
                self.ultima = pos
                return pos, sc
            melhor = max(melhor, sc)
        return None, melhor
