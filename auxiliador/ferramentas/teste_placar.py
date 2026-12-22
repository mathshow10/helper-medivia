r"""Testes offline do Placar da caçada (exp/h, kills/h, tempo da task). Não aperta nada.

Uso (de dentro de auxiliador\):  python ferramentas\teste_placar.py
No Windows também acha a linha Experience em ferramentas\experiencia_exemplo.png e lê com o OCR.
"""
import sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):  # só para rodar fora do Windows
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True
def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt); ok = ok and cond

from app import config as C, tela
from app.funcoes import FUNCOES, placar as P

# 1) texto da Experience
check(P.interpretar_exp("3 463 516") == 3463516, "3 463 516")
check(P.interpretar_exp("Experience 3 463 516") == 3463516, "com a palavra junto")
check(P.interpretar_exp("3 4O3 516") == 3403516, "O no lugar de zero")
check(P.interpretar_exp("3 90 66") is None, "milhares errados (OCR comeu um 9 e um 6): None")
ex = RAIZ / "ferramentas" / "experiencia_numero.png"  # só o número, 09/12
if sys.platform == "win32" and ex.exists():
    from app import ocr_windows, tela
    lido = ocr_windows.ler_votando(tela.carregar_imagem(ex), P.interpretar_exp)
    check(lido == 3990666, f"OCR lê 3 990 666 na captura ({lido}; antes lia 39066)")
check(P.interpretar_exp("") is None and P.interpretar_exp("Experience") is None, "sem número: None")

# 2) média por hora
r = P.Ritmo(janela=1800)
r.por(0, 1000)
check(r.por_hora() is None, "um ponto só: calculando")
r.por(60, 2000)
check(r.por_hora() is None, "menos de 90 s: calculando")
r.por(600, 11000)
check(abs(r.por_hora() - 60000) < 1, "10k em 10 min = 60k/h")
for t in range(660, 4000, 60):  # 1k por minuto daqui pra frente
    r.por(t, 11000 + (t - 600) // 60 * 1000)
check(abs(r.por_hora() - 60000) < 1500 and r.segundos() <= 1800 + 60, "janela anda (só os últimos 30 min)")

# 3) leituras da exp com erro do OCR e morte
r = P.Ritmo(); s = P.SincExp(r)
check(s.receber(0, 1_000_000) == "ok", "1ª leitura")
check(s.receber(20, 1_000_500) == "ok", "subiu pouco: aceita")
check(s.receber(40, 100_050) == "conferir" and r.ultimo() == 1_000_500, "dígito comido: espera confirmar")
check(s.receber(60, 1_001_000) == "ok", "volta ao normal")
check(s.receber(80, 950_000) == "conferir", "caiu: confere")
check(s.receber(100, 950_000) == "morreu" and r.ultimo() == 950_000 and len(r.pontos) == 1,
      "caiu de novo: morreu, média recomeça")
check(s.receber(120, 9_950_000) == "conferir", "pulo enorme: confere")

# 4) mortes do Auto-ataque (o contador dele zera ao religar)
m = P.ContaMortes()
for v in (0, 2, 5):
    m.atualizar(v)
check(m.total == 5, "soma as mortes")
m.atualizar(None); m.atualizar(0); m.atualizar(3)
check(m.total == 8, "Auto-ataque desligou e religou: continua somando")

# 5) textos
check(P.numero(52300) == "52,3k" and P.numero(1234567) == "1,23kk" and P.numero(800) == "800", "números")
check(P.duracao(2 + 50 / 60) == "2h50" and P.duracao(0.5) == "30 min", "durações")
check(P.tempo_task(398, 140) is not None and abs(P.tempo_task(398, 140) - 398 / 140) < 1e-9, "tempo da task")
check(P.tempo_task(398, 0) is None and P.tempo_task(None, 100) is None, "sem kills/h: sem tempo")
t = P.montar_texto(52300, 140, 398)
check("52,3k exp/h" in t and "140 kills/h" in t and "faltam 398 (~2h51)" in t, f"linha completa: {t}")
check("abra o painel Skills" in P.montar_texto(None, None, None, sem_skills=True), "sem painel Skills")
check("ligue o Auto-ataque" in P.montar_texto(1000, None, None, sem_ataque=True), "sem Auto-ataque")

# 6) estrutura
check(P.Placar in FUNCOES and P.Placar.aba == "cacada", "na lista, aba Caçada")
chaves = {c for linha in P.Placar.ajustes for c in linha if c in C.ESQUEMA}
check({"placar_intervalo", "placar_janela"} <= chaves, "cartão tem intervalo e janela")
check((RAIZ / "recursos" / "experiencia_ref.png").exists(), "imagem experiencia_ref.png existe")

# 7) acha a linha na captura de exemplo e lê com o OCR (só no Windows)
exemplo = RAIZ / "ferramentas" / "experiencia_exemplo.png"
img = tela.carregar_imagem(exemplo)
L = P.LeitorExp()
check(L.recorte(img) is not None, "acha a linha Experience na captura")
if sys.platform == "win32":
    lido = L.ler(img)
    check(lido == 3463516, f"OCR leu {lido} (esperado 3463516)")

print("\nTUDO OK" if ok else "\nALGUMA COISA FALHOU")
sys.exit(0 if ok else 1)
