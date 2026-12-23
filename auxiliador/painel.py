"""Auxiliador: painel com as funções do helper (liga/desliga, ajustes e registro).

Uso:
    python painel.py              abre o painel (ou duplo clique em abrir_painel.bat)
    python painel.py --teste      só lê a tela uma vez e mostra o que viu (não aperta nada)
    python painel.py --verificar  confere instalações, imagens e config, sem precisar do jogo
"""
import argparse
import sys
import traceback

NOME_TRAVA = "Local\\HelperMedivia_Auxiliador"


def mostrar_erro(texto):
    try:
        from tkinter import messagebox
        messagebox.showerror("Auxiliador", texto)
    except Exception:
        print(texto)


def unica_copia():
    """Segura um mutex do Windows enquanto o painel está aberto. False se já tem outro aberto."""
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    unica_copia.trava = k32.CreateMutexW(None, False, NOME_TRAVA)  # guardado: vive até o fim
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def testar():
    from app.config import Config
    from app.funcoes import alarme, antiidle, area, ataque, avisos, cavebot, comida, conjurar, cura, equipar, flecha, kite, loot, magia, offline, paralisia, reconectar, pele, placar, reforco, spear, vigia
    janela = Config()["janela"]
    for nome, f in (("Spear", spear.testar), ("Repor flecha", flecha.testar), ("Tirar pele", pele.testar), ("Aviso de loot", loot.testar), ("Alarme GM/PK", alarme.testar),
                    ("Auto-ataque", ataque.testar), ("Kite", kite.testar), ("Cavebot", cavebot.testar), ("Cura", cura.testar), ("Anti-paralyze", paralisia.testar), ("Magia de área", area.testar),
                    ("Comida", comida.testar),
                    ("Magic Level", magia.testar), ("Conjurar até o cap", conjurar.testar), ("Ciclo offline", offline.testar), ("Reconectar", reconectar.testar), ("Vigia", vigia.testar),
                    ("Placar da caçada", placar.testar), ("Utani hur e Mana shield", reforco.testar), ("Anti-idle", antiidle.testar),
                    ("Anel e amuleto", equipar.testar), ("Alarmes", avisos.testar)):
        print(f"--- {nome}")
        try:
            f(janela)
        except Exception as e:
            print(f"erro: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--teste", action="store_true", help="lê a tela uma vez e sai, sem apertar nada")
    ap.add_argument("--verificar", action="store_true", help="confere instalações, imagens e config")
    args = ap.parse_args()
    from app.verificar import comando_instalar, faltando, verificar
    if args.verificar:
        sys.exit(0 if verificar() else 1)
    falta = faltando()
    if falta:
        mostrar_erro("Faltam pacotes do Python: " + ", ".join(falta) +
                     "\n\nPara instalar, rode no Prompt de Comando:\n" + comando_instalar(falta))
        sys.exit(1)
    if args.teste:
        testar()
        return
    if not unica_copia():
        mostrar_erro("O Auxiliador já está aberto (veja a barra de tarefas).\n\n"
                     "Duas cópias abertas brigariam pelo jogo e pelo config.json.")
        sys.exit(1)
    from app.ui.minimal import abrir
    abrir()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        mostrar_erro(traceback.format_exc())
        sys.exit(1)
