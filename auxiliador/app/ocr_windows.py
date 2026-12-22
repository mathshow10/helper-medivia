"""Lê texto de uma imagem com o OCR que já vem no Windows (Windows.Media.Ocr, via PowerShell).

Um PowerShell só fica aberto (ocr_servidor.ps1) e atende todas as leituras do helper, uma por vez:
abrir um PowerShell por leitura levava ~1-2 s cada (nomes da Battlelist, task, GM, Training Zone) e
com várias funções ligadas eram vários abertos ao mesmo tempo. A 1ª leitura ainda leva ~1-2 s (abre o
processo); as outras, uma fração disso. Se o processo der problema, ele é reaberto na próxima
leitura e, se nem assim, a leitura usa o jeito antigo (um PowerShell só para ela).
O texto do jogo é pequeno: a imagem é ampliada 4x e binarizada antes.
"""
import atexit
import base64
import itertools
import queue
import subprocess
import tempfile
import threading
from pathlib import Path

import cv2

from . import tela

SCRIPT = Path(__file__).with_name("ocr_windows.ps1")
SERVIDOR = Path(__file__).with_name("ocr_servidor.ps1")
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def preparar(img_bgr, limiar=120):
    """Cinza, 4x maior, texto preto em fundo branco, com margem."""
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    _, b = cv2.threshold(g, limiar, 255, cv2.THRESH_BINARY_INV)
    b = cv2.copyMakeBorder(b, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(b, cv2.COLOR_GRAY2BGR)


def preparar_claro(img_bgr):
    """Só os pixels claros e cinzas (o texto branco do client) viram preto; fundo e barras coloridas
    (roxo da mana, por exemplo) viram branco. 4x maior, com margem."""
    import numpy as np
    v = img_bgr.astype(np.int16)
    claro = (v.min(axis=2) > 150) & (v.max(axis=2) - v.min(axis=2) < 60)
    p = np.where(claro, 0, 255).astype(np.uint8)
    p = cv2.resize(p, None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST)
    p = cv2.copyMakeBorder(p, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(p, cv2.COLOR_GRAY2BGR)


# Jeitos de preparar a imagem, do que mais acerta no texto do client para o que menos (medido em
# 09/12 com Experience, Capacity e mana): o OCR do Windows erra dígitos de um jeito diferente em cada
# um ("3 990 666" virava "3 90 66" com o limiar 120; "396" virava "3%").
PREPAROS = (lambda i: preparar(i, 150), preparar_claro, lambda i: preparar(i, 120),
            lambda i: preparar(i, 180))


def ler_votando(img_bgr, interpretar, linhas=False):
    """Lê o mesmo recorte preparado de jeitos diferentes e só aceita um valor (já interpretado, não
    None) que saiu igual em duas leituras. None se nenhum repetiu. Cada leitura leva ~0,02-0,05 s."""
    vistos = []
    for prep in PREPAROS:
        v = interpretar(ler(prep(img_bgr), linhas=linhas, pronta=True))
        if v is None:
            continue
        if v in vistos:
            return v
        vistos.append(v)
    return None


class ErroOCR(RuntimeError):
    """O OCR respondeu com erro (a imagem/o OCR falhou, não o processo)."""


class Servidor:
    """O PowerShell que fica aberto lendo as imagens. Uma leitura por vez (trava)."""

    def __init__(self, script=SERVIDOR):
        self.script = script
        self.proc = None
        self.saida = None
        self.trava = threading.Lock()
        self.pasta = None
        self.n = itertools.count()

    def _abrir(self):
        self.fechar()
        self.proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.script)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=SEM_JANELA)
        self.saida = queue.Queue()
        threading.Thread(target=self._ler_saida, args=(self.proc, self.saida), name="ocr_saida",
                         daemon=True).start()

    @staticmethod
    def _ler_saida(proc, fila):
        try:
            for linha in proc.stdout:
                fila.put(linha)
        finally:
            fila.put(None)

    def ler(self, img, linhas, timeout):
        with self.trava:
            if self.proc is None or self.proc.poll() is not None:
                self._abrir()
            if self.pasta is None:
                self.pasta = Path(tempfile.mkdtemp(prefix="helper_ocr_"))
            arq = self.pasta / f"ocr{next(self.n)}.png"
            tela.salvar_imagem(arq, img)
            try:
                pedido = ("1 " if linhas else "0 ") + base64.b64encode(str(arq).encode("utf-8")).decode()
                self.proc.stdin.write((pedido + "\n").encode("ascii"))
                self.proc.stdin.flush()
                resp = self.saida.get(timeout=timeout)
            except (OSError, ValueError, queue.Empty) as e:
                self.fechar()
                raise RuntimeError(f"o processo do OCR não respondeu ({type(e).__name__})")
            finally:
                arq.unlink(missing_ok=True)
            if resp is None:
                self.fechar()
                raise RuntimeError("o processo do OCR fechou")
            tipo, _, dado = resp.decode("ascii", "replace").strip().partition(" ")
            texto = base64.b64decode(dado or "").decode("utf-8", "replace")
            if tipo != "OK":
                raise ErroOCR(texto.splitlines()[0][:200] if texto else "erro no OCR")
            return texto

    def fechar(self):
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            try:
                p.stdin.write(b"sair\n")
                p.stdin.flush()
                p.wait(timeout=1)
            except Exception:
                p.kill()


_servidor = Servidor()
atexit.register(_servidor.fechar)


def ler(img_bgr, timeout=20, linhas=False, pronta=False):
    """Texto reconhecido ('' se não deu). linhas=True: uma linha do OCR por linha do texto.
    pronta=True: a imagem já vem preparada (texto escuro em fundo claro, no tamanho certo)."""
    img = img_bgr if pronta else preparar(img_bgr)
    try:
        return _servidor.ler(img, linhas, timeout).strip()
    except ErroOCR:
        raise
    except Exception:
        pass  # o processo deu problema: esta leitura vai do jeito antigo (ele reabre na próxima)
    return ler_avulso(img, timeout, linhas)


def ler_avulso(img, timeout=20, linhas=False):
    """Uma leitura num PowerShell só para ela (o jeito antigo, ~1-2 s). `img` já preparada."""
    with tempfile.TemporaryDirectory() as d:
        arq = Path(d) / "ocr.png"
        tela.salvar_imagem(arq, img)
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
             "-Path", str(arq)] + (["-Linhas"] if linhas else []),
            capture_output=True, timeout=timeout,
            creationflags=SEM_JANELA)
    texto = _decodificar(r.stdout).strip()
    if not texto and r.stderr:
        raise RuntimeError(_decodificar(r.stderr).strip().splitlines()[0][:200])
    return texto


def _decodificar(b):
    """O PowerShell 5.1 escreve na página de código do console (cp850 no Windows em português)."""
    for cod in ("utf-8", "cp850", "cp1252"):
        try:
            return (b or b"").decode(cod)
        except UnicodeDecodeError:
            pass
    return (b or b"").decode("latin-1", "replace")
