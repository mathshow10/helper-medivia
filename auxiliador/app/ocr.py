"""Leitura de números pequenos da tela por comparação com modelos de glifos (sem OCR externo)."""
import numpy as np


def agrupar_colunas(mascara):
    """Lista de (ini, fim) de colunas seguidas que têm algum pixel aceso."""
    cols = np.flatnonzero(mascara.any(axis=0))
    if cols.size == 0:
        return []
    quebras = np.flatnonzero(np.diff(cols) > 1)
    inicios = np.concatenate(([cols[0]], cols[quebras + 1]))
    fins = np.concatenate((cols[quebras], [cols[-1]]))
    return list(zip(inicios.tolist(), fins.tolist()))


def glifos(mascara, altura=10):
    """Separa a máscara do texto em glifos de `altura` linhas a partir do topo do texto."""
    linhas = np.flatnonzero(mascara.any(axis=1))
    if linhas.size == 0:
        return []
    m = mascara[linhas[0]:linhas[0] + altura]
    if m.shape[0] < altura:
        m = np.vstack([m, np.zeros((altura - m.shape[0], m.shape[1]), bool)])
    return [m[:, a:b + 1] for a, b in agrupar_colunas(m)]
