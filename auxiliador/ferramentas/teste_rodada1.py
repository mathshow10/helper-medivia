"""Teste sem interface da rodada 1. Rodar a partir de auxiliador\\ (python ferramentas\\teste_rodada1.py).
Não abre janela nem aperta tecla. Config é carregada de um arquivo temporário vazio (só padrões),
porque Config() regrava o arquivo ao carregar e o config.json de verdade tem os valores do usuário."""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # auxiliador\\
ok = True


def checar(cond, msg):
    global ok
    print(("OK   " if cond else "FALHA") + "  " + msg)
    ok = ok and cond


# (a)
from app.config import Config
tmp = Path(tempfile.mkdtemp()) / "config.json"
tmp.write_text("{}", encoding="utf-8")
cfg = Config(tmp)
for chave, esperado in (("offline_puxar_min", 1400), ("magia_reserva", 70), ("offline_seg_carga", None)):
    valor = cfg.get(chave, "<ausente>")
    print(f"     {chave} = {valor!r}")
    checar(valor != "<ausente>" and (esperado is None or valor == esperado),
           f"{chave} existe" + (f" e == {esperado}" if esperado is not None else ""))
if cfg.avisos:
    print("     avisos do Config:", cfg.avisos)
shutil.rmtree(tmp.parent, ignore_errors=True)

# (b)
from app.funcoes.spear import Spear
from app.funcoes.offline import CicloOffline, CARGAS_NOVA
print(f"     Spear.conflitos = {Spear.conflitos!r}  CicloOffline.conflitos = {CicloOffline.conflitos!r}")
checar(Spear.conflitos == ("offline",), "Spear.conflitos == ('offline',)")
checar(CicloOffline.conflitos == ("spear",), "CicloOffline.conflitos == ('spear',)")

# (c) mesmo filtro de CicloOffline.arrumar_spear
p = (0, 0)
reservas = [(741, p), (1338, p), (1500, p), (None, p)]
atual, minimo = 230, 1400
melhores = [r for r in reservas
            if (r[0] or CARGAS_NOVA) > atual + 50 and (r[0] or CARGAS_NOVA) >= minimo]
puxadas = [r[0] for r in melhores]
print(f"     CARGAS_NOVA={CARGAS_NOVA}  atual={atual}  minimo={minimo}  puxadas={puxadas}")
checar(puxadas == [1500, None], "filtro puxa só 1500 e None")

print("RESULTADO:", "tudo OK" if ok else "HÁ FALHAS")
sys.exit(0 if ok else 1)
