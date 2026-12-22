"""Diagnóstico da leitura da Backpack (spear + comida). Só lê, não clica nem aperta nada.
Rodar a partir de auxiliador\\:  python ferramentas\\diag_backpack.py
As imagens e o resultado.txt vão para logs\\diagnostico\\.
"""
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent  # auxiliador\
DIAG = RAIZ / "logs" / "diagnostico"
DIAG.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(RAIZ))

import cv2
import numpy as np

from app import tela
from app.config import Config
from app.funcoes.spear import LeitorSpear
from app.funcoes.comida import LeitorComida, diferenca

linhas = []


def log(s=""):
    print(s)
    linhas.append(str(s))


def top_matches(img, ref, n=10):
    H, W = img.shape[:2]
    area, x0, y0 = tela.recorte(img, int(W * 0.55), 0, W, H)
    r = cv2.matchTemplate(area, ref, cv2.TM_CCOEFF_NORMED)
    out = []
    for _ in range(n):
        _, sc, _, (x, y) = cv2.minMaxLoc(r)
        out.append((round(float(sc), 4), (x + x0, y + y0)))
        r[max(0, y - 15):y + 16, max(0, x - 15):x + 16] = -1
    return out


def main():
    cfg = Config()
    jan = tela.JanelaJogo(cfg["janela"])
    log(f"diag_backpack  {time.strftime('%Y-%m-%d %H:%M:%S')}  janela='{cfg['janela']}'")
    for n in range(1, 6):
        log("")
        log(f"===== rodada {n} =====")
        img = jan.capturar()
        if img is None:
            log(f"captura falhou (estado: {jan.estado()})")
            time.sleep(2)
            continue
        tela.salvar_imagem(DIAG / f"tela_{n}.png", img)
        log(f"imagem {img.shape[1]}x{img.shape[0]} -> tela_{n}.png")

        # ---- spear ----
        ls = LeitorSpear()
        try:
            lido = ls.ler(img)
            log(f"spear.ler: presente={lido[0]} cargas={lido[1]} texto='{lido[2]}' pos={lido[3]}")
            log(f"  inventory={ls.inv}  mao={getattr(ls, 'mao', None)}")
            inv_pos, inv_sc = ls.loc_inv.buscar(img)
            log(f"  loc_inv buscar: {inv_pos} score={inv_sc:.4f}")
        except Exception as e:
            log(f"spear.ler ERRO: {e!r}")
            ls.inv = None
        try:
            res = ls.reservas(img)
            log(f"spear.reservas: {res}")
        except Exception as e:
            res = []
            log(f"spear.reservas ERRO: {e!r}")
        log("  top10 spear_ref (x>=55%):")
        for sc, p in top_matches(img, ls.ref):
            log(f"    {sc:.4f} @ {p}")
        for i, (cargas, (x, y)) in enumerate(res, 1):
            bgr, _, _ = tela.recorte(img, x - 2, y + 18, x + 31, y + 29)
            if bgr.size:
                big = cv2.resize(bgr, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
                tela.salvar_imagem(DIAG / f"cargas_{n}_{i}.png", big)
            c, t = ls.ler_cargas(img, (x, y), slot=True)
            log(f"  mochila spear {i} @ ({x},{y}): cargas={c} texto='{t}' -> cargas_{n}_{i}.png")

        # ---- comida ----
        lc = LeitorComida()
        bp_pos, bp_sc = lc.loc_bp.buscar(img)
        log(f"comida.loc_bp: pos={bp_pos} score={bp_sc:.4f} (limiar {lc.loc_bp.limiar})")
        # melhor posição mesmo abaixo do limiar (tela toda)
        best_pos, best_sc = tela.achar(img, lc.loc_bp.ref)
        log(f"  melhor backpack_ref na tela toda: {best_pos} score={best_sc:.4f}")
        lc.loc_bp.ultima = None
        pos, patch = lc.slot1(img)
        log(f"comida.slot1: centro={pos} patch={'None' if patch is None else patch.shape}")
        if bp_pos is not None:
            from app.funcoes.comida import SLOT1
            sx, sy = bp_pos[0] + SLOT1[0], bp_pos[1] + SLOT1[1]
            h, w = lc.spear_ref.shape[:2]
            (spx, spy), sp_sc = tela.achar(img, lc.spear_ref, (sx - 8, sy - 8, sx + w + 8, sy + h + 8))
            log(f"  spear no slot1: score={sp_sc:.4f} @ ({spx},{spy}) slot=({sx},{sy})"
                f"  slot1_eh_spear={lc.slot1_eh_spear(img)}")
        if patch is not None:
            tela.salvar_imagem(DIAG / f"slot1_{n}.png", patch.astype(np.uint8))
            log(f"  qual_comida: {lc.qual_comida(patch)}  -> slot1_{n}.png")
            difs = sorted((round(diferenca(ref, patch), 2), nome) for nome, ref in lc.comidas.items())
            for d, nome in difs:
                log(f"    dif {d:7.2f}  {nome}")
        else:
            log(f"  comidas conhecidas: {list(lc.comidas)}")
        if n < 5:
            time.sleep(2)

    (DIAG / "resultado.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
