r"""Testes offline do Cavebot com ações no ponto e vários andares (mundo simulado: minimapas sintéticos,
rota em pasta temporária, entrada falsa). Não precisa do jogo, não aperta nada, não toca em recursos/rota/.

Uso:  python ferramentas\teste_cavebot_acoes.py
"""
import json
import os
import queue
import sys
import tempfile
import time
import types
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
pasta = Path(tempfile.mkdtemp())
(pasta / "cfg.json").write_text("{}", encoding="utf-8")
os.environ["AUXILIADOR_CONFIG"] = str(pasta / "cfg.json")

from app import config as C, entrada as E
from app.funcoes import cavebot as CB, pele as PE
from app.funcoes.base import Contexto, Parada

ok = True


def check(cond, msg):
    global ok
    ok = ok and bool(cond)
    print(("OK   " if cond else "FALHA ") + msg)


def parada(fn, trecho, msg):
    try:
        fn()
        check(False, f"{msg} (não parou)")
    except (Parada, ValueError) as e:
        check(trecho in str(e), f"{msg}: {e}")


CB.PASTA_ROTA = pasta / "rota"
CB.tela.bip = lambda: None
RELOGIO = [1000.0]
CB.time = types.SimpleNamespace(monotonic=lambda: RELOGIO[0], strftime=time.strftime)
TILE = 16


# ---------------------------------------------------------------- mundo simulado
class Mundo:
    def __init__(self, andares=3):
        self.chao = {}
        for a in range(1, andares + 1):
            r = np.random.default_rng(a)
            blocos = r.integers(0, 255, (80, 80, 3), np.uint8)
            self.chao[a] = blocos.repeat(TILE, 0).repeat(TILE, 1)
        self.andar, self.x, self.y = 1, 30, 30
        self.paredes, self.portas, self.abertas = set(), set(), set()
        self.pisar, self.clicar = {}, {}   # (andar, x, y) -> (andar, x, y)
        self.feito = []
        self.ruido = 0

    def por(self, andar, x, y):
        self.andar, self.x, self.y = andar, x, y

    def foto(self):
        if self.ruido:
            self.ruido -= 1
            return np.random.default_rng(99 + self.ruido).integers(0, 255, (165, 379, 3), np.uint8)
        x, y = self.x * TILE + 8, self.y * TILE + 8
        return self.chao[self.andar][y - 82:y + 83, x - 189:x + 190].copy()

    def passo(self, direcao):
        dx, dy = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}[direcao]
        t = (self.andar, self.x + dx, self.y + dy)
        if t in self.paredes or (t in self.portas and t not in self.abertas):
            return
        self.por(*self.pisar.get(t, t))

    # entrada falsa
    def tecla(self, jogo, nome):
        self.feito.append(("tecla", nome))
        if nome in ("w", "a", "s", "d"):
            self.passo(nome)
        return True

    def digitar(self, jogo, texto):
        self.feito.append(("digitar", texto))
        return True

    def clique_direito(self, jogo, x, y, raio=None):
        dx, dy = int(x // 32) - 7, int(y // 32) - 5
        self.feito.append(("clique", dx, dy))
        t = (self.andar, self.x + dx, self.y + dy)
        if t in self.portas:
            self.abertas ^= {t}
        elif t in self.clicar:
            self.por(*self.clicar[t])
        return True


class Mini:
    def recorte(self, img):
        return img.copy(), (0, 0, 379, 165)


CB.Minimapa = Mini
CB.LeitorMana = lambda: None

cfg = C.Config(pasta / "cfg.json")
cfg.definir("distracao_chance", 0.0)
h = E.Humano(cfg)
ctx = Contexto(cfg, queue.Queue(), types.SimpleNamespace(h=h))
registro = []


def preparar_funcao(f, mundo):
    f.jogo = types.SimpleNamespace(nome=cfg["janela"], capturar=mundo.foto)
    f.capturar = mundo.foto
    f.esperar = lambda s: not f.parar.is_set()
    f.log = lambda msg, nivel="info": registro.append(msg)
    f.status = lambda *a, **k: None
    return f


def cavebot(mundo, rota=""):
    ctx.entrada = types.SimpleNamespace(h=h, tecla=mundo.tecla, digitar=mundo.digitar,
                                        clique_direito=mundo.clique_direito,
                                        abrir_chat=lambda: None, fechar_chat=lambda: None)
    cfg.definir("rota_nome", rota)
    cb = preparar_funcao(CB.Cavebot(ctx), mundo)
    ctx.funcoes = {"cavebot": cb}
    cb.cuidar_vida = lambda img: True
    cb.preparar()
    cb.achar_mapa = lambda img: PE.Mapa(0, 0, 480, 352)
    return cb


def rodar(cb, ate, passos=80):
    for _ in range(passos):
        if ate():
            return True
        RELOGIO[0] += 0.3
        cb.passo()
    return ate()


def fazer_rota(mundo, nome, pontos, acoes=None, rumos=None):
    """pontos = [(andar, x, y)]; acoes/rumos = {n: valor}."""
    antes = (mundo.andar, mundo.x, mundo.y)
    fotos = []
    for p in pontos:
        mundo.por(*p)
        fotos.append(mundo.foto())
    mundo.por(*antes)
    CB.salvar_rota(fotos, nome, [p[0] for p in pontos],
                   [(acoes or {}).get(i + 1) for i in range(len(pontos))],
                   [(rumos or {}).get(i + 1) for i in range(len(pontos))])


# ---------------------------------------------------------------- formato antigo e nomes
m = Mundo()
fazer_rota(m, "", [(1, 30, 30), (1, 33, 30), (1, 33, 32)])
(CB.PASTA_ROTA / "rota.json").write_text(json.dumps({"pontos": [f"ponto_{i:03d}.png" for i in range(3)]}),
                                         encoding="utf-8")
check(CB.pontos_da_rota() == [{"n": n, "andar": 1, "acao": {"tipo": "passar"}} for n in (1, 2, 3)],
      "rota antiga (sem andar/ação): tudo andar 1 e passar")
check(len(CB.carregar_rota()) == 3, "rota antiga: carrega as imagens")
cb = cavebot(m)
check(rodar(cb, lambda: cb.voltas >= 1), "rota antiga: dá a volta")

for ruim in ("a/b", "..", "a\\b", "anterior", "Anterior", "CON", "x" * 41, "c:d", ".oculto", "fim."):
    parada(lambda: CB.pasta_da_rota(ruim), "nome", f"nome de rota recusado: {ruim!r}")
check(CB.validar_nome("  Larva Cave 2 ") == "Larva Cave 2" and CB.validar_nome("") == "", "nomes bons passam")
cfg.definir("rota_nome", "../x")
g = CB.GravarRota(ctx)
g.nome_rota = "../x"
parada(g.preparar, "inválido", "Gravar rota com nome inválido para antes de gravar")

# ---------------------------------------------------------------- salvar, anterior, listar
fazer_rota(m, "larva", [(1, 30, 30), (2, 30, 30)])
fazer_rota(m, "larva", [(1, 31, 30), (1, 34, 30), (1, 34, 33)])
check(len(list((CB.PASTA_ROTA / "larva" / "anterior").glob("ponto_*.png"))) == 2
      and len(CB.pontos_da_rota("larva")) == 3, "regravar: a antiga da rota vai para anterior/ dela")
check(len(CB.pontos_da_rota()) == 3 and not (CB.PASTA_ROTA / "anterior").exists(), "a principal não foi tocada")
nomes = [n for n, _ in CB.listar_rotas()]
check(nomes == ["", "larva"], f"listar_rotas: principal primeiro, sem 'anterior' ({CB.listar_rotas()})")

# ---------------------------------------------------------------- definir_acao / texto
fazer_rota(m, "d", [(1, 30, 30), (1, 33, 30), (2, 40, 40)])
arq = CB.PASTA_ROTA / "d" / "ponto_000.png"
mt = arq.stat().st_mtime_ns
CB.definir_acao("d", 1, {"tipo": "esperar", "segundos": 2, "lixo": 1})
check(CB.pontos_da_rota("d")[0]["acao"] == {"tipo": "esperar", "segundos": 2.0} and arq.stat().st_mtime_ns == mt
      and not (CB.PASTA_ROTA / "d" / "rota.json.tmp").exists(), "definir_acao grava só o rota.json")
for n, acao, trecho in [(9, {"tipo": "porta"}, "fora da faixa"), (1, {"tipo": "voar"}, "tipo"),
                        (1, {"tipo": "esperar"}, "segundos"), (1, {"tipo": "falar", "texto": "a\nb"}, "quebra"),
                        (1, {"tipo": "falar", "texto": "x" * 101}, "100"),
                        (1, {"tipo": "tecla", "tecla": "-"}, "tecla"),
                        (1, {"tipo": "ir", "ponto": 1}, "ele mesmo"), (1, {"tipo": "ir", "ponto": 3}, "mesmo andar"),
                        (1, {"tipo": "escada", "andar": 1}, "já está"),
                        (1, {"tipo": "escada", "andar": 5}, "não há ponto"),
                        (1, {"tipo": "escada", "andar": 2, "direcao": "voar"}, "direção")]:
    parada(lambda: CB.definir_acao("d", n, acao), trecho, f"definir_acao recusa {acao['tipo']}")
check([CB.texto_acao(a) for a in ({"tipo": "escada", "direcao": "descer", "andar": 2},
                                  {"tipo": "esperar", "segundos": 2}, None, {"tipo": "??"})]
      == ["descer escada", "esperar 2 s", "passar", "ação inválida"], "texto_acao")

# ---------------------------------------------------------------- gravar com troca de andar
m = Mundo()
m.pisar[(1, 36, 30)] = (2, 50, 50)
m.pisar[(2, 49, 50)] = (1, 35, 30)
cfg.definir("rota_nome", "nova")
g = preparar_funcao(CB.GravarRota(ctx), m)
g.pontos, g.andares, g.acoes, g.rumos, g.nome_rota = [], [], [], [], "nova"
g.preparar()


def gravar(teclas):
    for t in teclas:
        if t:
            m.passo(t)
        g.passo()


gravar(["", "d", "d"])
n = len(g.pontos)
m.ruido = 1
gravar([""] * 3)
check(len(g.pontos) == n and set(g.andares) == {1}, "uma olhada ruim não vira troca de andar")
x = m.x
m.por(1, x + 9, 30)  # andada rápida: ainda bate com a última imagem
gravar(["", ""])
check(set(g.andares) == {1}, "andada rápida não vira troca de andar")
m.por(1, x, 30)
gravar(["", "", ""])
del g.pontos[n:], g.andares[n:], g.acoes[n:], g.rumos[n:]
g.ultimo_bom, g.olhada = None, m.foto()
gravar(["d"] * (36 - m.x))           # o último passo cai no andar 2
check(m.andar == 2, "(simulação) desceu a escada")
gravar([""] * 4)
check(g.andares[-1] == 2, f"troca de andar confirmada: ponto novo no andar 2 ({g.andares})")
esc = [i for i, a in enumerate(g.acoes) if a]
check(len(esc) == 1 and g.acoes[esc[0]] == {"tipo": "escada", "direcao": "descer", "andar": 2}
      and g.andares[esc[0]] == 1 and g.rumos[esc[0]] == "dir", f"ponto anterior ganhou a escada ({g.acoes})")
check(any("CONFIRA" in r for r in registro), "avisa para conferir descer/subir")
gravar(["s", "s", "s", "a", "a", "a", "a", "w", "w", "w"])
gravar(["d"] * (49 - m.x))           # pisa na escada de volta
gravar([""] * 4)
check(m.andar == 1 and g.andares[-1] == 1, f"volta ao andar 1 já gravado, sem criar andar 3 ({g.andares})")
voltas = [a for a in g.acoes if a]
check(len(voltas) == 2 and voltas[1] == {"tipo": "escada", "direcao": "subir", "andar": 1}, f"escada de subir ({voltas})")
g.salvar()
check([p["andar"] for p in CB.pontos_da_rota("nova")] == g.andares, "rota gravada com os andares")

# a rota que ele mesmo gravou dá a volta nos dois andares
m.por(1, 30, 30)
cb = cavebot(m, "nova")
pisos = []
check(rodar(cb, lambda: pisos.append(m.andar) or cb.voltas >= 1, 200) and 2 in pisos,
      f"anda a rota gravada: desce, sobe e fecha a volta (voltas {cb.voltas})")

# ---------------------------------------------------------------- escada
m = Mundo()
m.pisar[(1, 36, 30)] = (2, 50, 50)
esc = {"tipo": "escada", "direcao": "descer", "andar": 2}
fazer_rota(m, "e", [(1, 30, 30), (1, 35, 30), (2, 50, 50), (2, 50, 53)], {2: esc}, {2: "dir"})
m.por(1, 30, 30)
cb = cavebot(m, "e")
check(rodar(cb, lambda: m.andar == 2 and cb.piso == 2 and cb.fazendo is None) and cb.i in (2, 3),
      f"escada: fica em cima do ponto, dá o passo e confirma o andar 2 (ponto {cb.i + 1})")

m.por(1, 30, 30)
del m.pisar[(1, 36, 30)]
cb = cavebot(m, "e")
parada(lambda: rodar(cb, lambda: False), "andar não trocou", "escada que não troca: teto de tentativas e para")
check(cb.fazendo["tentativas"] == CB.ESCADA_TENTATIVAS, "4 tentativas")

m.por(1, 30, 30)
m.feito.clear()
m.clicar[(1, 35, 30)] = (2, 50, 50)
fazer_rota(m, "s", [(1, 30, 30), (1, 35, 30), (2, 50, 50), (2, 50, 53)],
           {2: dict(esc, direcao="subir")})
cb = cavebot(m, "s")
check(rodar(cb, lambda: cb.piso == 2 and cb.fazendo is None) and ("clique", 0, 0) in m.feito,
      "subir: clique direito no tile do personagem")

# pisou na escada antes de chegar no ponto: acha no outro andar
m = Mundo()
m.pisar[(1, 33, 30)] = (2, 50, 50)
m.por(1, 30, 30)
cb = cavebot(m, "e")
check(rodar(cb, lambda: cb.piso == 2) and cb.i == 2, f"perdeu o ponto: acha no andar 2 e continua (ponto {cb.i + 1})")

# próximo ponto em outro andar sem ação: não fica voltando para sempre
m = Mundo()
fazer_rota(m, "f", [(1, 30, 30), (1, 33, 30), (2, 50, 50)])
m.por(1, 30, 30)
cb = cavebot(m, "f")


def anda_perdido():
    for _ in range(100):
        RELOGIO[0] += 1.0
        cb.passo()


parada(anda_perdido, "perdi a rota", "andar não trocou e não há escada marcada: desliga")

# ---------------------------------------------------------------- porta
m = Mundo()
m.portas.add((1, 33, 30))
fazer_rota(m, "p", [(1, 30, 30), (1, 32, 30), (1, 37, 30)], {2: {"tipo": "porta"}})
m.por(1, 30, 30)
cb = cavebot(m, "p")
check(rodar(cb, lambda: m.x >= 37), f"porta: clica na frente, passa e segue (x={m.x})")

m.portas.clear()
m.abertas.clear()
m.paredes.add((1, 33, 30))
m.por(1, 30, 30)
m.feito.clear()
cb = cavebot(m, "p")
parada(lambda: rodar(cb, lambda: False), "porta não abriu", "porta que não abre: para")
check(sum(f[0] == "clique" for f in m.feito) == CB.PORTA_TENTATIVAS, "3 cliques e só")

# ---------------------------------------------------------------- esperar, falar, tecla, ir
m = Mundo()
base = [(1, 30, 30), (1, 33, 30), (1, 33, 33)]
fazer_rota(m, "a", base, {2: {"tipo": "esperar", "segundos": 2}})
m.por(1, 30, 30)
cb = cavebot(m, "a")
rodar(cb, lambda: cb.fazendo is not None)
t0 = RELOGIO[0]
cb.ataque_ocupado = lambda: True
RELOGIO[0] += 60
rodar(cb, lambda: False, 5)
check(cb.fazendo is not None, "lutando: a ação não anda nem conta o tempo")
cb.ataque_ocupado = lambda: False
cb.cuidar_vida = lambda img: False
rodar(cb, lambda: False, 10)
check(cb.fazendo is not None, "vida baixa: a ação espera")
cb.cuidar_vida = lambda img: True
t0 = RELOGIO[0]
check(rodar(cb, lambda: cb.fazendo is None) and 1.2 < RELOGIO[0] - t0 < 3.6 and cb.i == 2,
      f"esperar ~2 s e vai ao próximo ({RELOGIO[0] - t0:.1f} s)")

CB.definir_acao("a", 2, {"tipo": "falar", "texto": "hi"})
m.por(1, 30, 30)
m.feito.clear()
cb = cavebot(m, "a")
rodar(cb, lambda: cb.i == 2)
i = m.feito.index(("digitar", "hi"))
check(m.feito[i - 1] == ("tecla", "enter") and m.feito[i + 1] == ("tecla", "enter"), "falar: enter, texto, enter")

m.por(1, 30, 30)
m.feito.clear()
cb = cavebot(m, "a")
ctx.entrada.digitar = lambda jogo, t: bool(m.feito.append(("falhou", t)))
parada(lambda: rodar(cb, lambda: False), "não consegui", "digitar falha: para depois de 3")
check(sum(f[0] == "falhou" for f in m.feito) == CB.ACAO_FALHAS
      and m.feito.count(("tecla", "enter")) == 2 * CB.ACAO_FALHAS, "3 tentativas, chat sempre fechado")

CB.definir_acao("a", 2, {"tipo": "tecla", "tecla": "F5"})
m.por(1, 30, 30)
m.feito.clear()
cb = cavebot(m, "a")
rodar(cb, lambda: cb.voltas >= 1)
check(m.feito.count(("tecla", "f5")) == 1, "tecla: uma vez só por passagem")

CB.definir_acao("a", 2, {"tipo": "passar"})
CB.definir_acao("a", 3, {"tipo": "ir", "ponto": 1})
m.por(1, 30, 30)
cb = cavebot(m, "a")
check(rodar(cb, lambda: cb.fazendo is None and cb.i == 0 and m.y == 33), "ir: pula para o ponto")

fazer_rota(m, "laco", [(1, 30, 30), (1, 30, 30)], {1: {"tipo": "ir", "ponto": 2}, 2: {"tipo": "ir", "ponto": 1}})
m.por(1, 30, 30)
cb = cavebot(m, "laco")
parada(lambda: rodar(cb, lambda: False), "laço", "ir em laço sem andar: para")

# ---------------------------------------------------------------- buraco na rota: não repete a ação
for acao, conta in (({"tipo": "falar", "texto": "hi"}, ("digitar", "hi")), ({"tipo": "tecla", "tecla": "f5"}, ("tecla", "f5"))):
    for rota in ([(1, 30, 30), (1, 33, 30), (1, 65, 65)], [(1, 30, 30), (1, 33, 30), (1, 65, 65), (1, 68, 65)],
                 [(1, 33, 30), (1, 65, 65)], [(1, 32, 30), (1, 33, 30), (1, 65, 65), (1, 68, 65)]):
        m = Mundo()
        k = rota.index((1, 33, 30)) + 1
        fazer_rota(m, "b", rota, {k: acao})
        m.por(*rota[0])
        cb = cavebot(m, "b")
        parada(lambda: rodar(cb, lambda: False, 400), "buraco", f"buraco na rota ({len(rota)} pontos): para")
        check(m.feito.count(conta) == 1, f"{acao['tipo']}: 1 vez só ({m.feito.count(conta)})")

f5 = {"tipo": "tecla", "tecla": "f5"}
for texto, rota, acoes in (
        ("passa 2 vezes no mesmo lugar, dois buracos", [(1, 23, 30), (1, 60, 60), (1, 23, 30), (1, 60, 63)], {1: f5, 3: f5}),
        ("dois pontos colados com ação e buraco no 3", [(1, 30, 30), (1, 31, 30), (1, 65, 65)], {1: f5, 2: f5})):
    m = Mundo()
    fazer_rota(m, "b", rota, acoes)
    m.por(*rota[0])
    cb = cavebot(m, "b")
    parada(lambda: rodar(cb, lambda: False, 600), "buraco", f"{texto}: para")
    check(m.feito.count(("tecla", "f5")) <= 2 * (CB.SUMIU_MAX + 1), f"teto de repetições ({m.feito.count(('tecla', 'f5'))})")

m = Mundo()
m.paredes.update({(1, 32, y) for y in range(20, 45)})
fazer_rota(m, "b", [(1, 30, 30), (1, 34, 30), (1, 65, 65)], {1: f5})
m.por(1, 30, 30)
cb = cavebot(m, "b")
parada(lambda: rodar(cb, lambda: False, 600), "", "ponto bloqueado e buraco: para")

m = Mundo()
rota = [(1, 30, 30), (1, 34, 30), (1, 34, 31), (1, 34, 34), (1, 30, 34)]
fazer_rota(m, "b", rota[:2] + [(1, 65, 65)] + rota[2:], {2: f5})   # ponto 3 estragado, o 4 é vizinho do 2
m.por(1, 30, 30)
cb = cavebot(m, "b")
check(rodar(cb, lambda: cb.voltas >= 10, 1500) and m.feito.count(("tecla", "f5")) == 10,
      f"um ponto ruim no meio não desliga a rota ({cb.voltas} voltas, {m.feito.count(('tecla', 'f5'))} ações)")

m = Mundo()
fazer_rota(m, "b", base, {2: {"tipo": "tecla", "tecla": "f5"}})
m.por(1, 30, 30)
cb = cavebot(m, "b")
m.feito.clear()
rodar(cb, lambda: cb.voltas >= 4, 400)
check(cb.voltas >= 4 and m.feito.count(("tecla", "f5")) == 4, "rota boa: a ação sai em toda volta")

# ---------------------------------------------------------------- luta no meio da ação tira do lugar
m = Mundo()
m.pisar[(1, 36, 30)] = (2, 50, 50)
m.por(1, 30, 30)
cb = cavebot(m, "e")
rodar(cb, lambda: cb.fazendo is not None)
cb.ataque_ocupado = lambda: True
rodar(cb, lambda: False, 2)
m.por(1, 35, 34)
cb.ataque_ocupado = lambda: False
cb.passo()
check(cb.fazendo is None and m.y == 34, "luta puxou 4 tiles: cancela a ação sem agir no lugar errado")
check(rodar(cb, lambda: cb.piso == 2 and cb.fazendo is None), "volta ao ponto e desce a escada")

m.por(1, 30, 30)
cb = cavebot(m, "e")


def puxado():
    for _ in range(300):
        rodar(cb, lambda: cb.fazendo is not None)
        cb.ataque_ocupado = lambda: True
        cb.passo()
        m.por(1, 35, 34)
        cb.ataque_ocupado = lambda: False
        cb.passo()


parada(puxado, "me tirou do lugar", "puxado toda vez: tem teto")

CB.definir_acao("a", 2, {"tipo": "esperar", "segundos": 20})
CB.definir_acao("a", 3, {"tipo": "passar"})
m = Mundo()
m.por(1, 30, 30)
cb = cavebot(m, "a")
puxoes, tempo = 0, RELOGIO[0]
while cb.i != 2 and puxoes < 40:
    rodar(cb, lambda: cb.fazendo is not None or cb.i == 2)
    rodar(cb, lambda: cb.i == 2, 8)      # ~2,4 s de espera e outra luta puxa 2 tiles
    if cb.i != 2:
        puxoes += 1
        cb.ataque_ocupado = lambda: True
        cb.passo()
        m.por(1, 31, 30)
        cb.ataque_ocupado = lambda: False
check(cb.i == 2 and puxoes > CB.REFAZER_MAX, f"esperar com {puxoes} lutas: continua de onde parou e segue a rota")

# ---------------------------------------------------------------- fala interrompida
CB.definir_acao("a", 2, {"tipo": "falar", "texto": "hi"})
CB.definir_acao("a", 3, {"tipo": "passar"})
m = Mundo()
m.por(1, 30, 30)
cb = cavebot(m, "a")
cortes = []
ctx.entrada.digitar = lambda jogo, t: cortes.append(t)     # None = outra função pediu a vez
check(rodar(cb, lambda: cb.i == 2) and len(cortes) == CB.ACAO_FALHAS
      and m.feito.count(("tecla", "enter")) == 2 * CB.ACAO_FALHAS, "fala interrompida 3 vezes: fecha o chat e segue")

# ---------------------------------------------------------------- entrada.digitar
enviado = []
E._user32 = types.SimpleNamespace(PostMessageW=lambda *a: enviado.append(a) or 1, MapVirtualKeyW=lambda *a: 0)
E.time = types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic)
en = E.Entrada(cfg)
jogo = types.SimpleNamespace(achar=lambda: 7)
check(en.digitar(jogo, "olá") and [a[2] for a in enviado] == [ord(c) for c in "olá"]
      and all(a[:2] == (7, 0x0102) for a in enviado), "digitar: WM_CHAR letra a letra")
enviado.clear()
check(not any(en.digitar(jogo, t) for t in ("", "a\nb", "x" * 101, None)) and not enviado
      and not en.digitar(types.SimpleNamespace(achar=lambda: 0), "oi"), "digitar recusa o que não dá")

# hotkeys das outras funções com o chat aberto
import threading  # noqa: E402

E.time = time
E.keyboard = types.SimpleNamespace(press=lambda n: None, release=lambda n: None)


class Foco:
    def __init__(self, *a): pass
    def __enter__(self): return True
    def __exit__(self, *a): return False


E._FocoRapido = Foco


def durante_a_fala(tecla):
    """Outra thread aperta `tecla` no meio de uma fala longa: (segundos que esperou, saiu?, digitar(), ordem)."""
    enviado.clear()
    r = {}
    aberto = threading.Event()

    def falar():
        en.abrir_chat()
        aberto.set()
        r["digitar"] = en.digitar(jogo, "." * 60)
        enviado.append("fechou")
        en.fechar_chat()

    t = threading.Thread(target=falar)
    t.start()
    aberto.wait()
    time.sleep(0.2)
    t0 = time.monotonic()
    saiu = en.tecla(jogo, tecla)
    espera = time.monotonic() - t0
    fim = len(enviado)
    if tecla != "r":
        en._chat_pedido.set()
    t.join()
    depois = "fechou" in enviado[:fim]
    return espera, saiu, r["digitar"], depois


esp, saiu, dig, depois = durante_a_fala("shift+f2")
check(saiu and esp < 0.6 and not depois, f"shift+f2 não espera a fala acabar ({esp:.2f} s)")
esp, saiu, dig, depois = durante_a_fala("f1")
check(saiu and esp < 0.6 and not depois, f"f1 sai na hora ({esp:.2f} s)")
esp, saiu, dig, depois = durante_a_fala("r")
check(saiu and esp < 0.8 and dig is None and depois, f"hotkey de letra: a fala para e ela sai com o chat fechado ({esp:.2f} s)")
check(all(E.digitavel(t) for t in ("r", "5", "=", ";", "+", "space", "num 5", "shift+r"))
      and not any(E.digitavel(t) for t in ("f1", "shift+f2", "ctrl+alt+f12", "home", "enter")), "quais teclas sairiam no texto")

# a faca (tecla de letra, com o jogo em foco ou no ponto) também espera o chat fechar
E._user32.GetForegroundWindow = lambda: 7
E._user32.SetCursorPos = lambda *a: 1
E._user32.GetCursorPos = lambda p: 1
E._user32.GetAsyncKeyState = lambda b: 0
jogo.para_tela = lambda x, y: (x, y)
E.keyboard.press = lambda n: enviado.append(("press", n))
for nome, usar in (("em foco", lambda: en.tecla_em_foco(jogo, "x")), ("no ponto", lambda: en.tecla_no_ponto(jogo, 5, 5, "x"))):
    normal, en.tecla = en.tecla, lambda jogo, t: usar()
    esp, saiu, dig, depois = durante_a_fala("r")
    en.tecla = normal
    check(saiu and dig is None and enviado.index("fechou") < enviado.index(("press", "x")), f"faca {nome}: sai com o chat fechado")
E.CHAT_ESPERA = 0.1
en.abrir_chat()
r = []
t = threading.Thread(target=lambda: r.append(en.tecla(jogo, "r")))
enviado.clear()
t.start(); t.join()
en.fechar_chat()
check(r == [False] and not enviado, "chat que não fecha: a letra não é apertada (e quem pediu sabe)")
check(en.tecla(jogo, "r"), "chat fechado: letra normal")

print("\n" + ("tudo certo" if ok else "ALGO FALHOU"))
sys.exit(0 if ok else 1)
