"""Conferência sem o jogo: instalações, imagens de referência, config e OCR do Windows.

Uso: python painel.py --verificar   (o testar_leitura.bat roda isto antes de ler a tela)
Devolve True se está tudo certo para abrir o painel.
"""
import importlib
import json
import sys

# módulo: nome do pacote no pip
DEPENDENCIAS = {"cv2": "opencv-python", "numpy": "numpy", "keyboard": "keyboard"}


def faltando():
    """Pacotes do pip que não estão instalados."""
    falta = []
    for modulo, pacote in DEPENDENCIAS.items():
        try:
            importlib.import_module(modulo)
        except ImportError:
            falta.append(pacote)
    return falta


ESCALAS = (1.0, 0.76, 0.85, 0.9, 1.1, 1.15, 1.25, 1.32)   # 1.32 = 100% -> 132% (e o contrário)
BATE = 0.85


def melhor_escala(cinza, ref):
    """(nota, escala) da imagem de referência na tela, tentando algumas escalas."""
    import cv2
    melhor = (-1.0, 1.0)
    for e in ESCALAS:
        r = ref if e == 1.0 else cv2.resize(ref, None, fx=e, fy=e, interpolation=cv2.INTER_AREA if e < 1 else cv2.INTER_CUBIC)
        if r.shape[0] > cinza.shape[0] or r.shape[1] > cinza.shape[1] or min(r.shape[:2]) < 4:
            continue
        nota = float(cv2.minMaxLoc(cv2.matchTemplate(cinza, r, cv2.TM_CCOEFF_NORMED))[1])
        if nota > melhor[0]:
            melhor = (nota, e)
        if e == 1.0 and nota >= BATE:
            break  # bate no tamanho certo: não precisa tentar as outras
    return melhor


def conferir_tela(cfg, caminhos):
    """Com o jogo aberto: diz quais imagens de referência bate na tela agora e avisa se alguma só
    bate em outro tamanho (mudou a escala do Windows ou o monitor). Não conta como FALHA: um painel
    fechado também não aparece. As imagens do login só aparecem na tela de login (ficam de fora)."""
    import cv2
    from . import tela
    img = tela.JanelaJogo(cfg["janela"]).capturar()
    print("--- imagens na tela do jogo agora")
    if img is None:
        print("  (jogo fechado ou minimizado: pulei)")
        return
    cinza = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    outra_escala = []
    for p in caminhos:
        try:
            ref = cv2.cvtColor(tela.carregar_imagem(p), cv2.COLOR_BGR2GRAY)
        except Exception:
            continue
        nota, e = melhor_escala(cinza, ref)
        if nota >= BATE and e == 1.0:
            print(f"  OK    {p.name} ({nota:.2f})")
        elif nota >= BATE:
            outra_escala.append(p.name)
            print(f"  AVISO {p.name} só bate em {e * 100:.0f}% do tamanho ({nota:.2f}): a escala da tela mudou?")
        else:
            print(f"  ---   {p.name} não está na tela agora ({nota:.2f}; painel fechado?)")
    if outra_escala:
        print(f"  AVISO {len(outra_escala)} imagem(ns) em outro tamanho: tire de novo nesta escala "
              "ou volte a escala/monitor de antes")


def comando_instalar(pacotes):
    return f'"{sys.executable}" -m pip install ' + " ".join(pacotes)


def verificar(com_ocr=True):
    ok = True

    def item(certo, texto):
        nonlocal ok
        print(("  OK    " if certo else "  FALHA ") + texto)
        ok = ok and certo

    print(f"Python {sys.version.split()[0]} em {sys.executable}")
    print("--- instalações")
    falta = faltando()
    for modulo, pacote in DEPENDENCIAS.items():
        item(pacote not in falta, pacote)
    if falta:
        print(f"  Para instalar: {comando_instalar(falta)}")
        return False  # o resto precisa do opencv/numpy

    from . import tela
    from .config import ARQUIVO, RECURSOS, Config
    from .funcoes.offline import LOGIN, REFS_LOGIN

    print("--- imagens de referência (recursos/)")
    nomes = ["spear_ref.png", "inventory_ref.png", "hunting_arrow_ref.png", "fed_ref.png",
             "fome_ref.png", "backpack_ref.png", "container_subir_ref.png", "health_ref.png",
             "minimap_ref.png", "battlelist_ref.png", "tasks_ref.png", "loot_ref.png",
             "experiencia_ref.png", "paralisia_ref.png", "haste_ref.png", "manashield_ref.png",
             "manashield_new_ref.png", "slot_anel_ref.png", "slot_amuleto_ref.png"]
    caminhos = [RECURSOS / n for n in nomes] + [LOGIN / f"{n}.png" for n in REFS_LOGIN]
    ruins = []
    for p in caminhos:
        try:
            tela.carregar_imagem(p)
        except FileNotFoundError:
            ruins.append(p.relative_to(RECURSOS).as_posix())
    item(not ruins, f"{len(caminhos) - len(ruins)} de {len(caminhos)} imagens abrem"
         + (f"; faltam: {', '.join(ruins)}" if ruins else ""))
    for arq in ("digits.json", "fed_digitos.json"):
        try:
            json.loads((RECURSOS / arq).read_text(encoding="utf-8"))
            item(True, arq)
        except Exception as e:
            item(False, f"{arq}: {e}")
    comidas = list((RECURSOS / "comidas").glob("*.png"))
    item(bool(comidas), f"{len(comidas)} desenhos de comida em recursos/comidas")

    print("--- config.json")
    cfg = Config()
    for aviso in cfg.avisos:
        item(False, aviso)
    if not cfg.avisos:
        item(True, f"{ARQUIVO.name} válido")
    from pathlib import Path
    exe = Path(cfg["offline_exe"])
    item(exe.exists(), f"client do Ciclo offline: {exe}")

    print("--- teclas globais do painel")
    from .funcoes import FUNCOES
    teclas = [("pausar tudo", cfg["tecla_pausa"])]
    teclas += [(f.nome, cfg[f.tecla_liga]) for f in FUNCOES if f.tecla_liga]
    vistas = {}
    import keyboard
    for nome, t in teclas:
        try:
            keyboard.parse_hotkey(t)
            valida = True
        except Exception as e:
            valida = False
            item(False, f"{nome}: tecla '{t}' não existe ({e})")
        if valida:
            repetida = vistas.get(t.strip().lower())
            item(repetida is None, f"{nome}: {t}" + (f" (já usada por {repetida})" if repetida else ""))
            vistas.setdefault(t.strip().lower(), nome)

    if com_ocr:
        print("--- OCR do Windows (tempo do Training Zone)")
        try:
            import numpy as np
            from . import ocr_windows
            img = np.full((20, 60, 3), 255, np.uint8)
            ocr_windows.ler(img, timeout=30)  # imagem em branco: só confere se o OCR roda
            item(True, "OCR do Windows responde")
        except Exception as e:
            item(False, f"OCR do Windows: {e}")

    conferir_tela(cfg, [RECURSOS / n for n in nomes])

    print("--- resultado: " + ("tudo certo" if ok else "tem coisa para arrumar (veja FALHA acima)"))
    return ok
