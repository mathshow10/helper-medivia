r"""Roda de uma vez o --verificar e todos os ferramentas\teste_*.py. Não aperta nada no jogo.

Uso (de dentro de auxiliador\):  python ferramentas\rodar_testes.py [-v] [--ao-vivo] [nome ...]
    -v          mostra a saída inteira de cada teste (sem -v, só a dos que falharam)
    --ao-vivo   inclui os testes que leem a tela do jogo (ex.: teste_magia.py)
    nome        roda só os testes com esse pedaço no nome (ex.: task ataque)
Ou duplo clique em testar_tudo.bat.
Devolve 0 se tudo passou. Os testes rodam com AUXILIADOR_CONFIG apontando para um config temporário
(começa vazio = padrões), então nunca leem nem gravam o config.json de verdade (o painel aberto
regrava esse arquivo o tempo todo, e ele nem fica no git).
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FERRAMENTAS = RAIZ / "ferramentas"
AO_VIVO = {"teste_magia.py"}  # precisam do jogo aberto (só leem a tela)
LIMITE_SEG = 120


def rodar(nome, cmd, detalhado):
    config = Path(tempfile.mkdtemp(prefix="auxiliador_testes_")) / "config.json"
    config.write_text("{}", encoding="utf-8")  # só padrões, igual a quem acabou de clonar o projeto
    ini = time.monotonic()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               AUXILIADOR_TESTE="1",  # registro vai para logs/testes.log, não para o painel.log
               AUXILIADOR_CONFIG=str(config))
    try:
        r = subprocess.run(cmd, cwd=RAIZ, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=LIMITE_SEG)
        saida, certo = r.stdout + r.stderr, r.returncode == 0 and "FALHA" not in r.stdout
    except subprocess.TimeoutExpired:
        saida, certo = f"passou de {LIMITE_SEG} s", False
    seg = time.monotonic() - ini
    print(f"{'OK   ' if certo else 'FALHA'}  {nome:<24} {seg:5.1f} s")
    if detalhado or not certo:
        for linha in saida.rstrip().splitlines():
            print("        " + linha)
    return certo


def main():
    args = sys.argv[1:]
    detalhado = "-v" in args
    ao_vivo = "--ao-vivo" in args
    filtros = [a.lower() for a in args if not a.startswith("-")]
    testes = sorted(p for p in FERRAMENTAS.glob("teste_*.py") if ao_vivo or p.name not in AO_VIVO)
    if filtros:
        testes = [p for p in testes if any(f in p.name.lower() for f in filtros)]
    resultados = []
    if not filtros:
        resultados.append(("--verificar", rodar("painel --verificar", [sys.executable, "painel.py", "--verificar"], detalhado)))
    for p in testes:
        resultados.append((p.name, rodar(p.name, [sys.executable, str(p)], detalhado)))
    falhas = [n for n, c in resultados if not c]
    pulados = sorted(AO_VIVO - {p.name for p in testes}) if not ao_vivo else []
    print("-" * 44)
    print(f"{len(resultados) - len(falhas)} de {len(resultados)} passaram"
          + (f"; pulei {', '.join(pulados)} (use --ao-vivo com o jogo aberto)" if pulados and not filtros else ""))
    print("RESULTADO:", "tudo certo" if not falhas else "FALHOU: " + ", ".join(falhas))
    return 0 if not falhas else 1


if __name__ == "__main__":
    sys.exit(main())
