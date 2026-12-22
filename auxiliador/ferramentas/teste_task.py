r"""Testes offline da meta pela task ("Slay N bicho" do painel Tasks). Não aperta nada.

Uso (de dentro de auxiliador\):  python ferramentas\teste_task.py [gravação.png]
Com uma imagem do jogo com o painel Tasks aberto (ex.: logs\diagnostico\gravacao\000_00.00.png),
também testa o OCR do Windows de verdade (só no Windows).
"""
import json, queue, sys, tempfile, time, types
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

from app.funcoes import task as T

# 1) leitura do texto do OCR
t = T.interpretar("Deliver 12 rabbit...\nSlay 398 ghouls\nSlay 271 larvas or gia\nReach level 50 and...")
check(t == [(398, "ghouls"), (271, "larvas or gia")], f"duas tasks Slay ({t})")
t = T.interpretar("Slay 47B dwarf guard\nSIay 1O2 rotworms")
check(t == [(478, "dwarf guard"), (102, "rotworms")], f"OCR com letra no lugar de número ({t})")
check(T.interpretar("Reach level 50") == [], "linha sem Slay não conta")
check(T.bate_nome("Dwarf Guard", "dwarf guards") and not T.bate_nome("dwarf guard", "ghouls"), "nome da task")

# 2) N é quantos faltam
s = T.SincTask()
r = s.atualizar([(307, "dwarf guard")])
check(r["conferir"] and r["falta"] is None, "1ª leitura só confere")
r = s.atualizar([(307, "dwarf guard")])
check(r["falta"] == 307, "repetiu: faltam 307")
r = s.atualizar([(306, "dvvaff guarc")])
check(r["falta"] == 306 and not r["conferir"], "caiu 1 (nome lido errado): aceita na hora")
r = s.atualizar([(806, "dwarf guard")])
check(r["conferir"] and s.falta == 306, "subiu muito (OCR errou dígito): só confere")
r = s.atualizar([(305, "dwarf guard")])
check(r["falta"] == 305, "volta ao normal")
r = s.atualizar([])
check(r["conferir"] and not r["texto"] and r["falta"] == 305, "uma leitura sem a task: não avisa que sumiu")
s.atualizar(None)
r = s.atualizar([(304, "dwarf guard")])
check(r["falta"] == 304 and s.falhas == 0, "duas falhas e voltou: segue normal")
for _ in range(3):
    r = s.atualizar([])
check("sumiu" in r["texto"] and not r["cumprida"], "3 leituras seguidas sem a task: avisa (sem parar)")
s = T.SincTask(); s.atualizar([(1, "dwarf guard")]); s.atualizar([(1, "dwarf guard")])
r = s.atualizar([(0, "dwarf guard")])
check(r["cumprida"] and r["falta"] == 0, "faltam 0: task cumprida")
s = T.SincTask(); s.atualizar([(2, "dwarf guard")]); s.atualizar([(2, "dwarf guard")])
s.atualizar([]); r = s.atualizar([])
check(r["cumprida"], "saiu do painel com 2 faltando: terminou")

# 3) várias tasks
s = T.SincTask()
s.atualizar([(398, "ghouls"), (271, "larvas or gia")])
r = s.atualizar([(398, "ghouls"), (271, "larvas or gia")])
check(r["falta"] is None and "atacar" in r["texto"], "duas tasks sem alvo ainda: espera você atacar (não pede nada)")
check(s.precisa_alvo([(398, "ghouls"), (271, "larvas or gia")]), "duas tasks: quer o nome do alvo")
s2 = T.SincTask(); tt = [(398, "ghouls"), (307, "dvvaff guarc"), (271, "larvas or gia")]
s2.atualizar(tt, "dwarf guard"); r = s2.atualizar(tt, "dwarf guard")
check(r["falta"] == 307 and not s2.precisa_alvo(tt), f"3 tasks: escolhe a do bicho atacado (Dwarf Guard) ({r})")
s2 = T.SincTask(); s2.atualizar(tt, "larva"); r = s2.atualizar(tt, "larva")
check(r["falta"] == 271, "alvo Larva: task das larvas (nome cortado no painel)")
s2 = T.SincTask(); s2.atualizar(tt, "rat"); r = s2.atualizar(tt, "rat")
check(r["falta"] is None, "alvo que não tem task: não chuta nenhuma")
r = s2.atualizar(tt, "")
from app.funcoes import alvos as AV
check(AV.melhor_leitura(["dwarf guard", "dvvarf guard", "duarf guard", "guard"]) == "dwarf guard",
      "nome do alvo para a task: a leitura que mais parece com as outras")
check(AV.melhor_leitura(None) == "" and AV.melhor_leitura([]) == "", "sem leitura: nada")
s.atualizar([(398, "ghouls"), (269, "larvas or giz")])
r = s.atualizar([(398, "ghouls"), (269, "larvas or gia")])
check(r["falta"] == 269 and s.nome.startswith("larvas"), f"a que caiu é a nossa ({s.nome})")
s = T.SincTask("larva"); s.atualizar([(398, "ghouls"), (271, "larvas or gia")])
r = s.atualizar([(398, "ghouls"), (271, "larvas or gia")])
check(r["falta"] == 271, "nome escrito escolhe a task")
s = T.SincTask("dwarf guard"); s.atualizar([(300, "dvvaff guarc")])
r = s.atualizar([(300, "dvvaff guarc")])
check(r["falta"] == 300, "nome escrito acha mesmo com OCR errando letras")
r = T.SincTask().atualizar(None)
check(r["falta"] is None and "fechado" in r["texto"], "painel fechado: usa a meta do cartão")

# 4) Auto-ataque: mostra quantos faltam e não conta
from app import config as C
from app.funcoes import ataque as A
from app.funcoes.base import Contexto, Parada
tmp = Path(tempfile.mkdtemp()) / "config.json"; tmp.write_text("{}", encoding="utf-8")
cfg = C.Config(tmp); cfg.definir("ataque_mortos", 68)
class H:
    def entre(self, a, b): return a
ent = types.SimpleNamespace(h=H()); fila = queue.Queue()
ctx = Contexto(cfg, fila, ent)
at = A.AutoAtaque(ctx); ctx.funcoes = {"ataque": at}
at._aviso_task = None; at.n_bichos = 0; at.atacando_desde = None; at.tinha_alvo = False
s = T.SincTask(); s.atualizar([(307, "dwarf guard")]); r = s.atualizar([(307, "dwarf guard")])
at.aplicar_task(r, s)
check(at.placar() == "faltam 307 (task)", f"placar: {at.placar()}")
at.n_bichos, at.atacando_desde, at.tinha_alvo = 2, time.monotonic(), True
check(at.contar_mortes(1, False), "morte detectada")
check(at.task_falta == 307 and cfg["ataque_mortos"] == 68, "com task: não desconta sozinho (vale o painel) e não conta")
check(at.acordar_task.is_set(), "morte pede leitura do painel")
r = s.atualizar([(306, "dwarf guard")]); at.aplicar_task(r, s)
r = s.atualizar([(0, "dwarf guard")]); at.aplicar_task(r, s)
check(r["conferir"], "306 -> 0 de uma vez: confere antes de parar")
r = s.atualizar([(0, "dwarf guard")]); at.aplicar_task(r, s)
try:
    at.cumprir_meta(at.task_cumprida); check(False, "deveria parar")
except Parada as p:
    check("task cumprida" in str(p), f"faltam 0 confirmado: para ({p})")
r = T.SincTask().atualizar(None); at.aplicar_task(r, s)
check(at.task_falta is None and "não lida" in at.placar(), f"task não lida: não mostra contagem velha ({at.placar()})")
antes = cfg["ataque_mortos"]
at.n_bichos, at.atacando_desde, at.tinha_alvo = 2, time.monotonic(), True
at.contar_mortes(1, False)
check(cfg["ataque_mortos"] == antes, "task ligada mas não lida: morte não entra em contagem nenhuma")
cfg.definir("ataque_task", "-")
check(at.placar().endswith("/400") or "mortos" in at.placar(), f"ataque_task = -: volta a contagem do cartão ({at.placar()})")
cfg.definir("ataque_task", "auto")
s3 = T.SincTask("dwarf guarssssd"); tt = [(202, "dwarf guard")]
s3.atualizar(tt); r = s3.atualizar(tt)
check(r["falta"] == 202, "nome digitado errado (dwarf guarssssd): escolhe a task sozinho")
cfg.definir("ataque_task", "-"); at.ao_mudar_config("ataque_task")
check(at.refazer_task, "mudar a task no cartão refaz a leitura")

# 6) OCR de verdade numa imagem do jogo (só no Windows)
# várias minotaur: o nome cortado parece mais com outra, o número desempata (09/12)
s = T.SincTask(); s.nome, s.falta = "minotaur ar", 67
tt = [(120, "minotaur guards"), (66, "minotaur archers"), (200, "minotaurs")]
check(s.escolher(tt)[0] == (66, "minotaur archers"), "nome cortado + número: acha minotaur archers")
s.falta = 300
check(s.escolher(tt)[0] is not None, "número longe de todas: cai na semelhança do nome")

if len(sys.argv) > 1:
    from app import tela
    img = tela.carregar_imagem(Path(sys.argv[1]))
    leitor = T.LeitorTasks()
    pedaco = leitor.recorte(img)
    check(pedaco is not None, "achei o título Tasks na imagem")
    if pedaco is not None and sys.platform == "win32":
        ini = time.time(); lidas = leitor.ler(img)
        print(f"      OCR levou {time.time() - ini:.1f} s; leu: {lidas}")
        check(bool(lidas), "OCR leu alguma task Slay")
print("RESULTADO:", "tudo certo" if ok else "FALHOU")
sys.exit(0 if ok else 1)
