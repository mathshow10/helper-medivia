"""Sons do helper (moeda do loot, sirene do alarme): grava o .wav e toca sem travar."""
import struct
import wave

from . import tela


def gravar_wav(caminho, amostras, taxa, volume):
    """Grava as amostras (floats, qualquer escala) num .wav mono 16 bits, normalizado ao volume (0-1)."""
    pico = max((abs(a) for a in amostras), default=0.0) or 1.0
    escala = 32767 * max(0.0, min(1.0, volume)) / pico
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes(b"".join(struct.pack("<h", int(a * escala)) for a in amostras))
    return caminho


def tocar(caminho):
    """Toca o .wav sem travar (assíncrono). Sem som disponível, dá o bip do Windows."""
    try:
        import winsound
        winsound.PlaySound(str(caminho), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        tela.bip()
