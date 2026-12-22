"""Lembrar o painel de uma abertura para a outra: onde a janela estava e quais funções estavam ligadas.

- Ao fechar, o painel grava em `painel_ligadas` as funções que estavam ligadas (a posição e a aba já
  eram gravadas: `painel_geometria`, `painel_geometria_mini`, `painel_aba`).
- Ao abrir (com `painel_religar` ligado), religa essas funções assim que o jogo aparece, respeitando
  as mesmas travas de ligar na mão:
  - funções com `religar_ao_abrir = False` (Cavebot, Gravar rota e Kite andam sozinhos; o Ciclo
    offline fecha o jogo) nunca religam sozinhas: o registro avisa para ligar na mão;
  - duas que brigam (`conflitos`) não ligam juntas: fica a primeira na ordem do painel.
- A posição salva só vale se a barra de cima do painel ainda cair dentro de algum monitor (monitor
  desligado, resolução trocada...); senão ele é puxado para dentro do monitor mais perto.

Este módulo não sabe nada de tkinter: o painel (app/ui) chama as funções e mostra o resultado.
"""

BORDA = 80  # px do painel (largura e altura) que precisam ficar dentro de um monitor


# ---------------------------------------------------------------- funções ligadas
def plano_religar(salvas, funcoes):
    """O que religar das funções `salvas` (chaves). Devolve (ligar, na_mao, puladas):
    - ligar: na ordem do painel, só as que estão desligadas agora;
    - na_mao: as que não religam sozinhas (`religar_ao_abrir = False`);
    - puladas: [(função, a outra com que briga)] (a outra já está ligada ou vai ligar antes)."""
    if not isinstance(salvas, (list, tuple, set)):
        return [], [], []
    salvas = {c for c in salvas if isinstance(c, str)}
    ligar, na_mao, puladas = [], [], []
    ficam = [f for f in funcoes if f.ligada]
    for f in funcoes:
        if f.chave not in salvas or f.ligada:
            continue
        if not getattr(f, "religar_ao_abrir", True):
            na_mao.append(f)
            continue
        briga = next((g for g in ficam if g.chave in f.conflitos or f.chave in g.conflitos), None)
        if briga is not None:
            puladas.append((f, briga))
            continue
        ficam.append(f)
        ligar.append(f)
    return ligar, na_mao, puladas


def resumo(ligar, na_mao, puladas):
    """Frase para o registro do painel (None se não há nada a dizer)."""
    partes = []
    if ligar:
        partes.append("religuei " + ", ".join(f.nome for f in ligar))
    if na_mao:
        partes.append("não religuei " + ", ".join(f.nome for f in na_mao) + " (essas só ligue na mão)")
    if puladas:
        partes.append("não religuei " + ", ".join(f"{f.nome} (briga com {g.nome})" for f, g in puladas))
    return ("como estava ao fechar: " + "; ".join(partes)) if partes else None


# ---------------------------------------------------------------- posição na tela
def monitores():
    """Área útil (sem a barra de tarefas) de cada monitor: [(esq, topo, dir, baixo)], em pixels de
    verdade (o helper é DPI-aware, igual ao tkinter). Lista vazia se não deu para perguntar."""
    try:
        import ctypes
        from ctypes import wintypes as w

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]

        u32 = ctypes.windll.user32
        areas = []
        Proc = ctypes.WINFUNCTYPE(ctypes.c_int, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)

        def cb(hmon, _hdc, _r, _l):
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if u32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcWork
                areas.append((r.left, r.top, r.right, r.bottom))
            return 1

        u32.EnumDisplayMonitors(None, None, Proc(cb), 0)
        return areas
    except Exception:
        return []


def _visivel(x, y, w, area, borda):
    esq, topo, dir_, baixo = area
    b = min(borda, w)
    return x + w - b >= esq and x + b <= dir_ and topo <= y <= baixo - borda


def encaixar(x, y, w, h, areas, borda=BORDA, h_min=1):
    """(x, y, w, h) para o painel ficar à vista. Se a barra de cima (onde se arrasta) já está dentro
    de algum monitor, só corta a altura que passa do fim dele; senão, puxa para dentro do monitor mais
    perto. A altura nunca fica abaixo de `h_min` (sobe o painel se precisar). Sem nenhum monitor
    conhecido, devolve igual."""
    if not areas:
        return x, y, w, h
    area = next((a for a in areas if _visivel(x, y, w, a, borda)), None)
    if area is None:
        cx, cy = x + w / 2, y + min(h, borda) / 2

        def dist(a):
            px_ = min(max(cx, a[0]), a[2])
            py_ = min(max(cy, a[1]), a[3])
            return (cx - px_) ** 2 + (cy - py_) ** 2
        area = min(areas, key=dist)
        esq, topo, dir_, baixo = area
        w = min(w, dir_ - esq)
        x = min(max(x, esq), dir_ - w)
        y = min(max(y, topo), max(topo, baixo - min(h, baixo - topo)))
    topo, baixo = area[1], area[3]
    h_min = min(h_min, h, baixo - topo)
    if baixo - y < h_min:
        y = max(topo, baixo - h_min)
    h = max(h_min, min(h, baixo - y))
    return x, y, w, h
