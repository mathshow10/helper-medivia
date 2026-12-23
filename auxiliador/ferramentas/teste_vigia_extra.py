r"""Testes extras do Vigia (buracos de cobertura do teste_vigia.py). Sem jogo, sem tecla, sem mouse.

Cobre: limites por hora/por função na borda, não religar o que o usuário desligou, não furar limite de
segurança, pausa e carência depois dela (com relógio falso), travamento por ultimo_passo, parou_por em cada
caminho, treino parado (cargas/mana/exp), perfis, config.exemplo, leitor_vigia sem levantar e o
vigia_externo (teto de 3 reaberturas/h, pid sem painel.py, batimento velho) sem matar nem abrir nada de verdade.

Uso (de dentro de auxiliador\):  python ferramentas\teste_vigia_extra.py
"""
import json
import queue
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import ctypes
from unittest import mock
if not hasattr(ctypes, "windll"):
    ctypes.windll = mock.MagicMock(); ctypes.WinDLL = mock.MagicMock(); ctypes.WINFUNCTYPE = mock.MagicMock()

ok = True


def check(cond, txt):
    global ok
    print(("OK    " if cond else "FALHA ") + txt)
    ok = ok and bool(cond)


from app import config as C
from app import perfis as P
from app.funcoes import vigia as V
from app.funcoes.base import Contexto, Funcao, Parada
from app import leitor_vigia as LV
import vigia_externo as X

TMP = Path(tempfile.mkdtemp())
C.LOGS = TMP / "logs"            # o batimento do teste nunca vai para logs\ de verdade
V._saida["registrado"] = True    # nada de atexit gravando "saída limpa" no batimento de verdade
BIPS = []
V.tela.bip = lambda: BIPS.append(1)
HUMANO = types.SimpleNamespace(tempo=lambda s: s, distracao=lambda: 0.0, entre=lambda a, b: 0.0)


def mkcfg(**kw):
    d = Path(tempfile.mkdtemp())
    (d / "config.json").write_text("{}", encoding="utf-8")
    c = C.Config(d / "config.json")
    for k, v in kw.items():
        c.definir(k, v)
    return c


def mkctx(**kw):
    ctx = Contexto(mkcfg(**kw), queue.Queue(), types.SimpleNamespace(h=types.SimpleNamespace()))
    ctx.humano = HUMANO
    return ctx


def sf(chave, **kw):
    return V.SinaisFuncao(chave=chave, nome=chave.title(), **kw)


def tipos(acoes):
    return [(a.tipo, a.chave) for a in acoes]


def drena(fila):
    ev = []
    while not fila.empty():
        ev.append(fila.get())
    return ev


# ---------------------------------------------------------------- limites: bordas, por hora e por função
lim = V.LimiteCorrecoes(4, 2)
lim.registrar("a", 0); lim.registrar("a", 100)
check(not lim.pode("a", 3599), "limite: 1 s antes de completar 1 h a 3ª da função ainda não cabe")
check(lim.pode("a", 3600), "limite: 1 h exata libera a mais velha (janela móvel, cabe de novo)")
check(lim.na_ultima_hora(3600) == 1, "limite: na_ultima_hora poda o que passou de 1 h")
tot = V.LimiteCorrecoes(1, 2)
tot.registrar("a", 0)
check(not tot.pode("b", 1), "limite: max_total=1: outra função também fica sem correção")

c = V.Controle(4)
c.feito("cura", 0); c.feito("cura", 700)
check("máximo" in c.motivo_nao("cura", 600, 1400), "controle: 3ª correção da mesma função na hora é negada (2 por função)")
check(c.motivo_nao("magia", 600, 1400) == "", "controle: outra função continua livre")
c1 = V.Controle(1)
c1.feito("a", 0)
check("máximo" in c1.motivo_nao("b", 10, 1000), "controle: vigia_max_correcoes_hora=1 vale para o total")
c1.corrigir = False
check("desligada" in c1.motivo_nao("zzz", 10, 99999), "controle: corrigir desligado vence qualquer outro estado")

# ---------------------------------------------------------------- decidir_*: não religa o que o usuário desligou / não fura trava
c = V.Controle(4)
for chave in ("cura", "magia", "ataque", "spear", "conjurar"):
    a = V.decidir_travado([sf(chave, parou_por="usuario", esperada=False)], False, 120, c, 0)
    check(a == [], f"travado: {chave} desligada pelo usuário não é religada nem avisada")
a = V.decidir_travado([sf("cura", parou_por="usuario", esperada=True, motivo="ERRO repetido, x")], False, 120, c, 0)
check(("ligar", "cura") not in tipos(a), "travado: parou_por 'usuario' nunca religa, mesmo que o motivo antigo seja ERRO repetido")
a = V.decidir_travado([sf("cura", parou_por="ok", esperada=True)], False, 120, c, 0)
check(a == [], "travado: parou_por 'ok' (meta cumprida) não é religada")
a = V.decidir_travado([sf("cura", parou_por="erro", esperada=True, motivo="sem poção: limite de segurança")], False, 120, c, 0)
check(("ligar", "cura") not in tipos(a) and any(x.tipo == "bip" for x in a), "travado: parada com mensagem (limite) não é furada: registra e bip")
for chave in ("kite", "offline", "rota_gravar", "cavebot"):
    a = V.decidir_travado([sf(chave, parou_por="erro", esperada=True, motivo="ERRO repetido, x")], False, 120, c, 0)
    check(a == [], f"travado: {chave} caiu por erro e nunca é religada")
    a = V.decidir_travado([sf(chave, ligada=True, idade=900)], False, 120, c, 0)
    check(a and all(x.tipo in ("registrar", "bip") for x in a), f"travado: {chave} travada só registra e dá bip (não reinicia)")
check(V.decidir_travado([sf("vigia", ligada=True, idade=900)], False, 120, c, 0) == [], "travado: o Vigia não se reinicia")
a = V.decidir_travado([sf("cura", ligada=True, idade=500)], False, 120, c, 0, religar_funcoes=False)
check(a and all(x.tipo in ("registrar", "bip") for x in a),
      "travado: vigia_religar_funcoes desligado: travada só registra")
a = V.decidir_travado([sf("cura", parou_por="erro", motivo="ERRO repetido, x", esperada=True)], False, 120, c, 0, religar_funcoes=False)
check(("ligar", "cura") not in tipos(a) and a, "travado: religar_funcoes desligado não religa função caída")
c2 = V.Controle(4); c2.corrigir = False
a = V.decidir_travado([sf("cura", ligada=True, idade=500)], False, 120, c2, 0)
check(all(x.tipo != "reiniciar" for x in a) and a, "travado: vigia_corrigir desligado: só avisa")
a = V.decidir_travado([sf("cura", parou_por="erro", motivo="ERRO repetido, x", esperada=True)], False, 120, c2, 0)
check(all(x.tipo != "ligar" for x in a) and a, "travado: vigia_corrigir desligado: não religa função caída")
a = V.decidir_travado([sf("cura", ligada=True, idade=120.0)], False, 120, V.Controle(4), 0)
check(a == [], "travado: idade igual ao limite ainda não é travada (só acima)")
a = V.decidir_travado([sf("cura", ligada=True, idade=120.1)], False, 120, V.Controle(4), 0)
check(tipos(a) == [("reiniciar", "cura")], "travado: logo acima do limite reinicia")

# treino
c = V.Controle(4)
a = V.decidir_treino([sf("spear", ligada=True, parado=True)], V.Controle(4), 0, religar_funcoes=False)
check(("reiniciar", "spear") not in tipos(a) and a, "treino: religar_funcoes desligado: parada só avisa")
c2 = V.Controle(4); c2.corrigir = False
a = V.decidir_treino([sf("spear", ligada=True, parado=True)], c2, 0)
check(("reiniciar", "spear") not in tipos(a) and a, "treino: vigia_corrigir desligado: não reinicia")
for chave in ("kite", "offline", "rota_gravar"):
    a = V.decidir_treino([sf(chave, ligada=True, parado=True), sf(chave, parou_por="erro", motivo="ERRO repetido, x")], c, 0)
    check(a == [], f"treino: {chave} nem entra na decisão")
a = V.decidir_treino([sf("cavebot", parou_por="erro", motivo="ERRO repetido, x")], c, 0)
check(a == [], "treino: Cavebot caído por erro não é religado nem entra na decisão de treino")
a = V.decidir_treino([sf("magia", parou_por="usuario")], c, 0)
check(a == [], "treino: Magic Level desligado pelo usuário: silêncio")
a = V.decidir_treino([sf("magia", parou_por="ok")], c, 0)
check(a == [], "treino: Magic Level que terminou (ok): silêncio")
a = V.decidir_treino([sf("magia", parou_por="erro", motivo="ERRO repetido, x", esperada=True)], V.Controle(1), 0)
check(("ligar", "magia") in tipos(a), "treino: com folga religa")
cc = V.Controle(1); cc.feito("outra", 0)
a = V.decidir_treino([sf("magia", parou_por="erro", motivo="ERRO repetido, x", esperada=True)], cc, 10)
check(("ligar", "magia") not in tipos(a) and any(x.tipo == "bip" for x in a), "treino: estourou o total da hora: registra e bip, não religa")
cm = V.Controle(4)
cm.feito("spear", 0)
a = V.decidir_treino([sf("spear", ligada=True, parado=True, esperada=True)], cm, V.ESPERA_REINICIO_TREINO - 1)
check(("reiniciar", "spear") not in tipos(a), "treino: reinício da spear só depois de 30 min do anterior (1 s antes: não)")
a = V.decidir_treino([sf("spear", ligada=True, parado=True, esperada=True)], cm, V.ESPERA_REINICIO_TREINO)
check(("reiniciar", "spear") in tipos(a), "treino: ...e na borda de 30 min reinicia")

# comida
c = V.Controle(4)
a = V.decidir_comida(True, sf("comida", parou_por="erro", motivo="ERRO repetido, x"), c, 0, religar_funcoes=False)
check(("ligar", "comida") not in tipos(a) and any(x.tipo == "bip" for x in a), "comida: religar_funcoes desligado: caiu por erro só avisa")
c2 = V.Controle(4); c2.corrigir = False
a = V.decidir_comida(True, sf("comida", parou_por="erro", motivo="ERRO repetido, x"), c2, 0)
check(("ligar", "comida") not in tipos(a) and a, "comida: vigia_corrigir desligado: não religa")
a = V.decidir_comida(True, sf("comida", nunca=True), c2, 0)
check(("ligar", "comida") not in tipos(a) and a, "comida: vigia_corrigir desligado: não liga a nunca ligada")
cl = V.Controle(1); cl.feito("zzz", 0)
a = V.decidir_comida(True, sf("comida", nunca=True), cl, 10)
check(("ligar", "comida") not in tipos(a) and any(x.tipo == "bip" for x in a), "comida: limite de correções por hora: avisa, não liga")
a = V.decidir_comida(True, sf("comida", parou_por="ok"), V.Controle(4), 0)
check(("ligar", "comida") not in tipos(a), "comida: parou_por 'ok' não religa")
a = V.decidir_comida(True, sf("comida", ligada=True), V.Controle(4), 0)
check(a == [], "comida: ligada e sem pausa/ciclos falhos: nada (ela mesma resolve)")
a = V.decidir_comida(True, sf("comida", ligada=True, pausa=True), V.Controle(4), 0)
check(a and a[0].tipo == "registrar" and ("ligar", "comida") not in tipos(a), "comida: ligada em pausa de backoff: só registra")

# queda
c = V.Controle(4)
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=sf("reconectar", nunca=True), manter=False), c, 0)
check(("ligar", "reconectar") not in tipos(a), "queda: vigia_manter_reconectar desligado: não liga o Reconectar")
c2 = V.Controle(4); c2.corrigir = False
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=sf("reconectar", nunca=True)), c2, 0)
check(("ligar", "reconectar") not in tipos(a), "queda: vigia_corrigir desligado: não liga o Reconectar")
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=sf("reconectar", parou_por="ok"), manter=True), c, 0)
check(("ligar", "reconectar") not in tipos(a), "queda: Reconectar que terminou (ok) não é religado")
a = V.decidir_queda(V.SinaisQueda(caiu=True, como="x", reconectar=None), c, 0)
check(any(x.tipo == "bip" for x in a) and all(x.tipo not in ("ligar", "reiniciar") for x in a), "queda: sem Reconectar: bip, não inventa")
a = V.decidir_queda(V.SinaisQueda(caiu=True, como="x", reconectar=sf("reconectar", parou_por="usuario")), c, 0)
check(any(x.tipo == "bip" for x in a) and all(x.tipo != "ligar" for x in a), "queda: Reconectar desligado de propósito: bip, não religa")
a = V.decidir_queda(V.SinaisQueda(caiu=True, como="x", client_travado=True, offline_ligado=True,
                                  reconectar=sf("reconectar")), c, 0)
check(all(x.tipo == "registrar" and "voltei" in x.texto for x in a) or a == [], "queda: Ciclo offline ligado: não age na queda nem no client travado")
cl = V.Controle(1); cl.feito("zzz", 0)
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=sf("reconectar", nunca=True)), cl, 10)
check(("ligar", "reconectar") not in tipos(a) and any("máximo" in x.texto for x in a), "queda: limite da hora vale também para ligar o Reconectar")

# ---------------------------------------------------------------- painel / pausa
check(V.painel_travado([0], 120, 120) is False and V.painel_travado([0], 120.5, 120) is True,
      "painel_travado: só passa do limite (não igual)")
check(V.decidir_painel(True, True)[0].tipo == "registrar" and "reabri" in V.decidir_painel(True, True)[0].texto,
      "painel: com reabrir ligado a mensagem cita o vigia_externo")
check(all(x.tipo in ("registrar", "bip") for x in V.decidir_painel(True, False)), "painel: nunca religa nem reinicia nada")

# ---------------------------------------------------------------- _sinais: carência depois da pausa, ultimo_passo
ctx = mkctx()
v = V.Vigia(ctx)
v.t_fim_pausa = 0.0
f = types.SimpleNamespace(chave="cura", nome="Cura", ligada=True, parou_por=None, ultimo_motivo="", inicio=1.0,
                          ultimo_passo=100.0)
check(v._sinais(f, 250.0).idade == 150.0, "sinais: idade = agora - ultimo_passo")
v.t_fim_pausa = 240.0
check(v._sinais(f, 250.0).idade == 10.0, "sinais: depois da pausa a idade conta só desde a volta (carência)")
f.ultimo_passo = 400.0
check(v._sinais(f, 250.0).idade == 0.0, "sinais: função dormindo (ultimo_passo no futuro) tem idade 0, não negativa")
f2 = types.SimpleNamespace(chave="comida", nome="Comida", ligada=False, parou_por="erro", ultimo_motivo=None, inicio=None,
                           ultimo_passo=0.0, pausa_ate=300.0, ciclos_falhos=None)
s = v._sinais(f2, 250.0)
check(s.nunca is True and s.motivo == "" and s.pausa is True and s.ciclos_falhos == 0,
      "sinais: inicio None = nunca; motivo None vira ''; pausa_ate no futuro = pausa; ciclos_falhos None vira 0")

# ---------------------------------------------------------------- _atualizar_esperadas
class FF:
    """Função falsa: só os atributos que o Vigia lê."""
    def __init__(s, chave, ligada=False, parou_por=None, motivo="", inicio=1.0, conflitos=(), passo=0.0, **extra):
        s.chave = s.nome = chave
        s.ligada, s.parou_por, s.ultimo_motivo, s.inicio = ligada, parou_por, motivo, inicio
        s.conflitos, s.ultimo_passo, s.stats, s.thread = conflitos, passo, {}, None
        s.__dict__.update(extra)

    def desligar(s):
        s.ligada = False
        s.parou_por = s.parou_por or "usuario"


ctx = mkctx()
v = V.Vigia(ctx)
ctx.funcoes.update({"cura": FF("cura", ligada=True), "magia": FF("magia", parou_por="usuario"),
                    "spear": FF("spear", parou_por="erro"), "kite": FF("kite", ligada=True),
                    "ataque": FF("ataque", parou_por="usuario")})
v.esperadas = {"magia", "spear", "ataque"}
v.reiniciando = {"ataque": 500.0}
v._atualizar_esperadas(100.0)
check("cura" in v.esperadas, "esperadas: função ligada entra")
check("magia" not in v.esperadas, "esperadas: desligada pelo usuário sai")
check("spear" in v.esperadas, "esperadas: caída por erro continua esperada (é a que se religa)")
check("kite" not in v.esperadas, "esperadas: Kite nunca entra (nunca é religado)")
check("ataque" in v.esperadas, "esperadas: reiniciando pelo Vigia: o desligar dele não tira da lista")
v._atualizar_esperadas(600.0)
check("ataque" not in v.reiniciando, "esperadas: passou o prazo do reinício: sai de reiniciando")

# ---------------------------------------------------------------- _ligar / _reiniciar do executor
ctx = mkctx()
v = V.Vigia(ctx)
v.log = lambda m, n="info": None
a_magia = V.Acao("ligar", "magia", "treino", "religando", "magia:religar")
ctx.funcoes.update({"magia": FF("magia", conflitos=("conjurar",)), "conjurar": FF("conjurar", ligada=True)})
msgs = []
v.log = lambda m, n="info": msgs.append(m)
v._ligar(a_magia, 0.0)
check(drena(ctx.fila) == [] and any("não liguei" in m for m in msgs) and v.ctrl.limite.na_ultima_hora(0.0) == 0,
      "ligar: função em conflito com outra ligada não é ligada e não gasta a cota")
ctx.funcoes["conjurar"].ligada = False
v._ligar(a_magia, 0.0)
ev = drena(ctx.fila)
check([e[:2] for e in ev] == [("ligar", "magia")] and v.ctrl.limite.na_ultima_hora(0.0) == 1 and "magia" in v.reiniciando,
      "ligar: manda o pedido pela fila, gasta 1 da cota e marca 'reiniciando'")
ctx.funcoes["magia"].ligada = True
v._ligar(a_magia, 1.0)
check(drena(ctx.fila) == [], "ligar: já ligada não pede de novo")
v._ligar(V.Acao("ligar", "naoexiste", "x", "x", "x"), 1.0)
check(drena(ctx.fila) == [], "ligar: função que não existe é ignorada")
v._reiniciar(V.Acao("reiniciar", "conjurar", "x", "x", "x"), 1.0)
check(drena(ctx.fila) == [], "reiniciar: função que não está ligada é ignorada")
ctx.funcoes["spear"] = FF("spear", ligada=True)
v._reiniciar(V.Acao("reiniciar", "spear", "treino", "reiniciando", "spear:r"), 2.0)
ev = drena(ctx.fila)
check([e[:2] for e in ev] == [("ligar", "spear")] and not ctx.funcoes["spear"].ligada, "reiniciar: desliga e religa pela fila (thread inexistente)")
acoes = [V.Acao("ligar", "magia", "t", "x", "m"), V.Acao("ligar", "magia", "t", "x", "m")]
ctx.funcoes["magia"].ligada = False
v._executar(acoes, 100.0)
check(len([e for e in drena(ctx.fila) if e[0] == "ligar"]) == 1, "executor: duas ações iguais na mesma rodada viram uma")

# ---------------------------------------------------------------- _guardar_ligadas
ctx = mkctx(vigia_reabrir_painel=True)
v = V.Vigia(ctx); v.t_gravar = 0.0; v.ultimo_gravado = None
ctx.funcoes.update({"cura": FF("cura", ligada=True), "comida": FF("comida", ligada=True),
                    "cavebot": FF("cavebot", ligada=True, religar_ao_abrir=False)})
if "painel_ligadas" in C.ESQUEMA:
    v._guardar_ligadas(["cura", "comida", "cavebot"], 100.0)
    check(ctx.cfg["painel_ligadas"] == ["comida", "cura"], "painel_ligadas: grava ordenado e sem função com religar_ao_abrir=False")
    ctx.cfg.definir("painel_ligadas", ["magia"])
    v._guardar_ligadas(["cura"], 200.0)
    check(ctx.cfg["painel_ligadas"] == ["magia"], "painel_ligadas: não pisa em lista que não foi o Vigia que gravou")
    v._guardar_ligadas(["cura"], 205.0)
    check(v.t_gravar == 200.0, "painel_ligadas: no máximo 1 gravação por minuto")
    ctx2 = mkctx(vigia_reabrir_painel=False)
    v2 = V.Vigia(ctx2); v2.t_gravar = 0.0; ctx2.funcoes["cura"] = FF("cura", ligada=True)
    v2._guardar_ligadas(["cura"], 500.0)
    check(ctx2.cfg["painel_ligadas"] == [], "painel_ligadas: reabrir_painel desligado não grava nada no config")
else:
    # a chave painel_ligadas ainda não existe no ESQUEMA: o Vigia tem de ignorar sem levantar
    try:
        v._guardar_ligadas(["cura", "comida"], 100.0)
        check(True, "painel_ligadas: chave fora do ESQUEMA (ainda): _guardar_ligadas ignora sem levantar (religar o painel reaberto NÃO funciona ainda)")
    except Exception as e:
        check(False, f"painel_ligadas: chave fora do ESQUEMA levantou {e!r}")

# ---------------------------------------------------------------- passo() inteiro, com relógio e leitura falsos
class FJ:
    def estado(s): return "ok"
    def capturar(s): return object()


class FL:
    def __init__(s, l): s.l = l
    def ler(s, img, com_exp=False): return s.l
    def travado(s, jogo): return False


T = [1000.0]
V.time = types.SimpleNamespace(monotonic=lambda: T[0], time=time.time, sleep=time.sleep)


def novo(leitura, **cfg):
    ctx = mkctx(**cfg)
    v = V.Vigia(ctx)
    v.log = lambda m, n="info": msgs_passo.append(m)
    v.preparar()
    v.jogo, v.leitor = FJ(), FL(leitura)
    v.log = lambda m, n="info": msgs_passo.append(m)
    return v, ctx


def rodar(v, ctx, ate, passo=5.0, fresco=(), pings=True):
    """Roda passo() de T até `ate`. Devolve [(T, evento "ligar")]. `fresco`: funções que 'dão sinal de vida'."""
    achados = []
    while T[0] <= ate:
        for ch in fresco:
            ctx.funcoes[ch].ultimo_passo = T[0]
        v.passo()
        for e in drena(ctx.fila):
            if e[0] == "ligar":
                achados.append((T[0], e[1]))
            elif e[0] == "vigia_ping" and not pings:
                ctx.fila.put(e)
        T[0] += passo
    return achados


msgs_passo = []
try:
    L = LV.Leitura
    # fome sustentada: só age depois de vigia_fome_s
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    ach = rodar(v, ctx, 1200)
    check(ach and ach[0] == (1060.0, "comida"), f"passo: Comida nunca ligada, com fome há 60 s: liga na hora certa ({ach[:1]})")
    check(len(ach) == 1, f"passo: e só liga uma vez (anti-loop, {len(ach)} pedidos)")

    # fome curta que passa: não age
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    ach = rodar(v, ctx, 1050)
    v.leitor.l = L(dentro=True, fome=False, fed_tem=True, fed_min=30)
    ach += rodar(v, ctx, 1200)
    check(ach == [], "passo: fome que passou antes de vigia_fome_s não faz nada")

    # fora do jogo (sem Inventory): fome não conta
    T[0] = 1000.0
    v, ctx = novo(L(dentro=False, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    check(rodar(v, ctx, 1200) == [], "passo: fora do jogo (Inventory não achado) não conta como fome")

    # desligada de propósito
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", parou_por="usuario")
    msgs_passo.clear()
    ach = rodar(v, ctx, 1200)
    check(ach == [] and any("ligue a Comida" in m for m in msgs_passo), "passo: Comida desligada de propósito: não liga, só avisa")

    # limite de segurança da Comida
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", parou_por="erro", motivo="já conjurei comida 15x: limite de segurança")
    n0 = len(BIPS)
    ach = rodar(v, ctx, 1200)
    check(ach == [] and len(BIPS) > n0, "passo: limite de segurança da Comida não é furado, e dá bip")

    # vigia_corrigir desligado
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60, vigia_corrigir=False)
    ctx.funcoes["comida"] = FF("comida", parou_por="erro", motivo="ERRO repetido, x")
    check(rodar(v, ctx, 1200) == [], "passo: vigia_corrigir desligado: nada é religado")

    # vigia_religar_funcoes desligado
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60, vigia_religar_funcoes=False)
    ctx.funcoes["comida"] = FF("comida", parou_por="erro", motivo="ERRO repetido, x")
    check(rodar(v, ctx, 1200) == [], "passo: vigia_religar_funcoes desligado: Comida caída não é religada")

    # vigia_comida desligado: nem olha
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60, vigia_comida=False)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    check(rodar(v, ctx, 1200) == [], "passo: vigia_comida desligado: nada da Comida")

    # volta da pausa zera as contagens (relógio dá um salto)
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    ach = rodar(v, ctx, 1050)
    T[0] = 1300.0     # a pausa durou 250 s (ou o PC dormiu): as janelas recomeçam
    ach += rodar(v, ctx, 1330)
    check(ach == [], f"passo: depois da pausa a fome conta do zero (nada até 30 s depois: {ach})")
    ach += rodar(v, ctx, 1380)
    check(ach and ach[0][0] == 1360.0, f"passo: ...e age só quando completa vigia_fome_s desde a volta ({ach[:1]})")

    # travamento: reinicia no limite certo e só uma vez; sem sinal por pausa não conta
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True), vigia_travado_s=120)
    ctx.funcoes["cura"] = FF("cura", ligada=True, passo=900.0)
    ach = rodar(v, ctx, 1100)
    check(ach and ach[0] == (1025.0, "cura"), f"passo: Cura sem sinal de vida por mais de vigia_travado_s: reinicia ({ach[:1]})")
    check(len(ach) == 1, "passo: ...e só uma vez (função recém reiniciada não é reiniciada de novo)")

    T[0] = 1000.0
    v, ctx = novo(L(dentro=True), vigia_travado_s=120)
    ctx.funcoes["cura"] = FF("cura", ligada=True, passo=900.0)
    rodar(v, ctx, 1010)
    T[0] = 1200.0     # voltou da pausa: carência
    ach = rodar(v, ctx, 1340)
    check(ach and ach[0][0] == 1325.0, f"passo: carência depois da pausa: não reinicia na hora da volta ({ach[:1]})")

    T[0] = 1000.0
    v, ctx = novo(L(dentro=True), vigia_travado_s=120, vigia_travado=False)
    ctx.funcoes["cura"] = FF("cura", ligada=True, passo=0.0)
    check(rodar(v, ctx, 1100) == [], "passo: vigia_travado desligado: não reinicia")

    # ctx.pausado: durante a pausa nenhuma função "travada" é reiniciada
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True), vigia_travado_s=120)
    ctx.funcoes["cura"] = FF("cura", ligada=True, passo=0.0)
    ctx.pausado.set()
    check(rodar(v, ctx, 1100) == [], "passo: com ctx.pausado ligado ninguém é reiniciado")

    # painel travado: ping parado na fila
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True), vigia_travado_s=120)
    msgs_passo.clear()
    rodar(v, ctx, 1100, pings=False)
    ok_antes = v.painel_ok
    rodar(v, ctx, 1200, pings=False)
    check(ok_antes is True and v.painel_ok is False and any("painel parece travado" in m for m in msgs_passo),
          "passo: ping do painel parado na fila além de vigia_travado_s: painel_ok falso e registra")
    check("TRAVADO" in " ".join(v.detalhes()), "detalhes: mostra painel TRAVADO")
    rodar(v, ctx, 1210, pings=True)
    check(v.painel_ok is True, "passo: painel voltou a responder: painel_ok verdadeiro")

    # treino parado de verdade (cargas iguais) reinicia depois de vigia_treino_min; cargas mudando, não
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, spear_presente=True, spear_cargas=40), vigia_treino_min=2)
    ctx.funcoes["spear"] = FF("spear", ligada=True)
    ach = rodar(v, ctx, 1300, fresco=("spear",))
    check(ach and ach[0] == (1125.0, "spear"), f"passo: spear com as mesmas cargas por vigia_treino_min: reinicia ({ach[:1]})")
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, spear_presente=True, spear_cargas=40), vigia_treino_min=2)
    ctx.funcoes["spear"] = FF("spear", ligada=True)
    n = 0
    ach = []
    while T[0] <= 1300:
        v.leitor.l = L(dentro=True, spear_presente=True, spear_cargas=40 - n)
        n += 1
        ach += rodar(v, ctx, T[0], fresco=("spear",))
    check(ach == [], "passo: spear gastando cargas (treinando) nunca é reiniciada")

    # corrigir=0 no config durante o jogo: a mudança vale na rodada seguinte
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True, fome_lida=True, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    rodar(v, ctx, 1030)
    ctx.cfg.definir("vigia_corrigir", False)
    check(rodar(v, ctx, 1200) == [], "passo: desligar vigia_corrigir no meio vale na rodada seguinte")

    # Ciclo offline ligado: o Vigia não olha a tela nem corrige
    T[0] = 1000.0
    v, ctx = novo(L(dentro=False, fome=True), vigia_fome_s=60)
    ctx.funcoes["comida"] = FF("comida", inicio=None)
    ctx.funcoes["offline"] = FF("offline", ligada=True)
    check(rodar(v, ctx, 1200) == [], "passo: Ciclo offline ligado: Vigia não age (o jogo está fechado de propósito)")

    # queda: dentro -> Inventory some por vigia_queda_s -> só registra, não aperta nada
    T[0] = 1000.0
    v, ctx = novo(L(dentro=True), vigia_queda_s=30)
    ctx.funcoes["reconectar"] = FF("reconectar", ligada=True, passo=1.0)
    rodar(v, ctx, 1020, fresco=("reconectar",))
    v.leitor.l = L(dentro=False)
    msgs_passo.clear()
    ach = rodar(v, ctx, 1100, fresco=("reconectar",))
    check(any("o personagem caiu" in m for m in msgs_passo) and ach == [], "passo: Inventory sumiu por vigia_queda_s: registra a queda, não liga nada")
finally:
    V.time = time

# ---------------------------------------------------------------- _parado_treino (cargas, mana, exp)
ctx = mkctx(vigia_treino_min=2)
v = V.Vigia(ctx)
v.preparar()
L = LV.Leitura
v.j_treino["spear"].zerar()
r = [v._parado_treino("spear", L(dentro=True, spear_presente=True, spear_cargas=30), t) for t in (0, 10, 60, 129, 130, 200)]
check(r == [False, False, False, False, True, True],
      f"treino parado: spear com cargas iguais só dispara no limite ({r})")
check(v._parado_treino("spear", L(dentro=True, spear_presente=True, spear_cargas=29), 200) is False,
      "treino parado: cargas mudaram: recomeça")
check(v._parado_treino("spear", L(dentro=True, spear_presente=False), 300) is False and v.ult_cargas is None,
      "treino parado: spear fora da mão (não presente): não conta como parada")
check(v._parado_treino("spear", L(dentro=False), 400) is False, "treino parado: Inventory não achado: não conta")
check(v._parado_treino("spear", None, 500) is False, "treino parado: sem leitura (None): não conta")
v.j_treino["magia"].zerar()
r = [v._parado_treino("magia", L(dentro=True, mana_frac=0.99), t) for t in (0, 100, 130)]
check(r == [False, False, True], f"treino parado: mana cheia por vigia_treino_min dispara ({r})")
check(v._parado_treino("magia", L(dentro=True, mana_frac=0.5), 140) is False, "treino parado: mana gastando: recomeça")
check(v._parado_treino("magia", L(dentro=True, mana_frac=None), 300) is False, "treino parado: mana não lida: não conta")
v.j_treino["conjurar"].zerar()
r = [v._parado_treino("conjurar", L(dentro=True, mana_frac=0.98), t) for t in (0, 130)]
check(r == [False, True], "treino parado: Conjurar usa a mesma regra da mana cheia")
v.j_treino["ataque"].zerar(); v.exp["ataque"] = V.AmostraExp()
r = [v._parado_treino("ataque", L(dentro=True, exp=5000), t) for t in (0, 10, 60, 131)]
check(r == [False, False, False, True], f"treino parado: exp igual por vigia_treino_min dispara ({r})")
check(v._parado_treino("ataque", L(dentro=True, exp=5100), 140) is False, "treino parado: exp subiu: recomeça")
check(v._parado_treino("ataque", L(dentro=True, exp=False), 150) is False, "treino parado: OCR não leu (False): ignorado")
check(v._parado_treino("ataque", L(dentro=True, exp=None), 160) is False, "treino parado: painel Skills fechado (None): ignorado")
v.j_treino["cavebot"].zerar(); v.exp["cavebot"] = V.AmostraExp()
r = [v._parado_treino("cavebot", L(dentro=True, exp=9), t) for t in (0, 130, 260)]
check(r[-1] is True, "treino parado: Cavebot também usa a exp")
ctx.cfg.definir("vigia_treino_min", 2)
v.j_treino["spear"].zerar()
v._zerar_janelas()
check(all(j.desde is None for j in v.j_treino.values()) and v.ult_cargas is None, "zerar_janelas: zera tudo (volta da pausa)")

# ---------------------------------------------------------------- base.py: parou_por em cada caminho
class Gen(Funcao):
    chave = "gen"; nome = "Gen"
    def __init__(s, ctx, como):
        super().__init__(ctx); s.como = como; s.n = 0
    def passo(s):
        s.n += 1
        if s.como == "aviso": raise Parada("x", "aviso")
        if s.como == "arquivo": raise FileNotFoundError("falta.png")
        if s.como == "erro1" and s.n == 1: raise ValueError("uma vez só")
        return 0.05


ctx = mkctx()
res = {}
for como in ("aviso", "arquivo"):
    f = Gen(ctx, como); f.h = HUMANO; f.ligar(); f.thread.join(15); res[como] = f
check(res["aviso"].parou_por == "erro" and res["aviso"].ultimo_motivo == "x", "base: Parada de nível aviso conta como 'erro' (não é fim normal)")
check(res["arquivo"].parou_por == "erro" and "falta.png" in res["arquivo"].ultimo_motivo and not res["arquivo"].ligada,
      "base: imagem faltando: parou_por erro com o motivo")
res["aviso"].desligar()
check(res["aviso"].parou_por == "erro", "base: desligar() depois de parar por erro não apaga o 'erro'")
f = Gen(ctx, "erro1"); f.h = HUMANO; f.ligar(); time.sleep(0.6)
check(f.ligada and f.parou_por is None and f.n >= 2, "base: um erro isolado não desliga nem marca parou_por (tenta de novo)")
f.desligar(); f.thread.join(5)
check(f.parou_por == "usuario" and not f.ligada, "base: desligar() em função viva = 'usuario'")
f.ligar(); time.sleep(0.2); f.desligar(); f.thread.join(5)
check(f.parou_por == "usuario", "base: religar e desligar de novo = 'usuario' de novo (religar zerou o anterior)")
ev = drena(ctx.fila)
check(any(e[0] == "desligou" for e in ev), "base: avisa o painel com o evento 'desligou' ao parar")

# ---------------------------------------------------------------- base.py: pausa e ultimo_passo (função e Vigia de verdade)
class VigiaContado(V.Vigia):
    def __init__(s, ctx):
        super().__init__(ctx); s.n = 0
    def preparar(s): pass
    def passo(s):
        s.n += 1
        return 0.05


ctxp = mkctx()
ctxp.pausado.set()
vc = VigiaContado(ctxp); vc.h = HUMANO
gc = Gen(ctxp, "ok"); gc.h = HUMANO
t0 = time.monotonic()
vc.ligar(); gc.ligar(); time.sleep(0.9)
check(vc.n == 0 and gc.n == 0, f"pausa: com ctx.pausado nem o Vigia nem a função rodam passo() (vigia={vc.n}, função={gc.n})")
check(vc.ultimo_passo >= t0 + 0.3 and gc.ultimo_passo >= t0 + 0.3,
      "pausa: ultimo_passo continua andando durante a pausa (não parece travada)")
ctxp.pausado.clear(); time.sleep(0.6)
check(vc.n > 0 and gc.n > 0, "pausa: ao despausar voltam a rodar")
vc.desligar(); gc.desligar(); vc.thread.join(5); gc.thread.join(5)

# esperar() dormindo: ultimo_passo no futuro, nunca passa por travada
class Dorme(Funcao):
    chave = "dorme"; nome = "Dorme"
    def passo(s): return 5.0
ctxd = mkctx()
d = Dorme(ctxd); d.h = types.SimpleNamespace(tempo=lambda s: s, distracao=lambda: 0.0, entre=lambda a, b: 0.0)
d.ligar(); time.sleep(0.4)
vd = V.Vigia(ctxd); vd.t_fim_pausa = 0.0
check(vd._sinais(d, time.monotonic()).idade == 0.0 and d.ligada, "travamento: função numa espera longa (5 s) não conta como travada")
d.desligar(); d.thread.join(5)
d2 = Dorme(ctxd); d2.ligar_antes = True
d2.ultimo_passo = time.monotonic()  # adianta o "agora" em vez de atrasar isto: num PC recém-ligado daria negativo
check(vd._sinais(d2, time.monotonic() + 500).idade >= 499, "travamento: ultimo_passo velho dá idade grande")

# ---------------------------------------------------------------- perfis: o Vigia nunca é ligado nem desligado
class PF:
    def __init__(s, chave, ligada=False, conflitos=()):
        s.chave, s.nome, s.ligada, s.conflitos = chave, chave, ligada, conflitos


fns = [PF("spear"), PF("comida"), PF("cura"), PF("vigia")]
ligar, desligar, puladas = P.plano({"nome": "X", "funcoes": ["spear", "vigia"]}, fns)
check("vigia" not in [f.chave for f in ligar], "perfis: perfil que cita 'vigia' não liga o Vigia")
fns[3].ligada = True
fns[0].ligada = True
fns[2].ligada = True
ligar, desligar, puladas = P.plano({"nome": "X", "funcoes": ["comida"]}, fns)
check([f.chave for f in desligar] == ["spear", "cura"] and [f.chave for f in ligar] == ["comida"],
      "perfis: trocar de perfil desliga as outras funções, nunca o Vigia")
ligar, desligar, puladas = P.plano({"nome": "Vazio", "funcoes": []}, fns)
check("vigia" not in [f.chave for f in desligar], "perfis: perfil vazio desliga as funções, nunca o Vigia")
ligar, desligar, _ = P.plano({"nome": "Igual", "funcoes": ["spear", "cura"]}, fns)
check(ligar == [] and [f.chave for f in desligar] == ["spear", "cura"], "perfis: escolher de novo o perfil que vale desliga só as dele (Vigia fica)")
check(P.valendo([{"nome": "A", "funcoes": ["spear", "cura"]}], ["spear", "cura", "vigia"]) == "A", "perfis: valendo ignora o Vigia ligado")
check(P.valendo([{"nome": "A", "funcoes": ["spear"]}], ["vigia"]) is None, "perfis: só o Vigia ligado não é perfil nenhum")
n = P.normalizar([{"nome": "A", "funcoes": ["vigia", "spear"]}], ["spear", "vigia"])
check(n == [{"nome": "A", "funcoes": ["spear", "vigia"]}] and P.plano(n[0], [PF("spear"), PF("vigia")])[0][0].chave == "spear"
      and len(P.plano(n[0], [PF("spear"), PF("vigia")])[0]) == 1,
      "perfis: 'vigia' guardado dentro de um perfil antigo continua sem efeito no plano")
check("vigia" not in P.resumo("A", [], [PF("spear")], []), "perfis: resumo não menciona o Vigia")
check(P.SEMPRE == {"vigia", "avisos"}, "perfis: só o Vigia e os Alarmes ficam fora dos perfis")

# ---------------------------------------------------------------- config.exemplo.json em dia com as chaves vigia_*
ex = json.loads((RAIZ / "config.exemplo.json").read_text(encoding="utf-8"))
vk = [k for k in C.ESQUEMA if k.startswith("vigia_")]
check(vk and all(k in ex for k in vk), f"exemplo: tem todas as chaves vigia_* do ESQUEMA (faltam {[k for k in vk if k not in ex]})")
check(all(ex[k] == C.ESQUEMA[k][0] for k in vk if k in ex),
      f"exemplo: valores vigia_* iguais aos padrões ({[k for k in vk if k in ex and ex[k] != C.ESQUEMA[k][0]]})")
check(not any(k.startswith("vigia_") and k not in C.ESQUEMA for k in ex), "exemplo: nenhuma chave vigia_* velha")
check(ex.get("vigia_reabrir_painel") is False, "exemplo: vigia_reabrir_painel desligado")
check((RAIZ / "ferramentas" / "teste_exemplo.py").exists(), "exemplo: teste_exemplo.py existe (confere o resto do arquivo)")
cfg = mkcfg()
for k, lo, hi in (("vigia_fome_s", 60, 3600), ("vigia_treino_min", 2, 120), ("vigia_queda_s", 10, 600),
                  ("vigia_max_correcoes_hora", 1, 20), ("vigia_travado_s", 30, 900)):
    cfg.definir(k, lo - 1); a = cfg[k]
    cfg.definir(k, hi + 1000); b = cfg[k]
    check(a == lo and b == hi, f"config: {k} ajustada ao mínimo {lo} e ao máximo {hi}")
cfg.definir("vigia_intervalo", 0.1)
check(cfg["vigia_intervalo"] == 2.0, "config: vigia_intervalo ajustado ao mínimo (2 s)")

# ---------------------------------------------------------------- leitor_vigia nunca levanta
lei = LV.LeitorVigia()
check(lei.ler(None) == LV.Leitura() and lei.ler(None, com_exp=True) == LV.Leitura(),
      "leitor: ler(None) devolve leitura neutra sem levantar")
check(LV.Leitura().dentro is None and LV.Leitura().fome is False and LV.Leitura().exp is None, "leitor: Leitura neutra")
try:
    import numpy as np
    r = lei.ler(np.zeros((40, 40, 3), np.uint8), com_exp=True)
    check(isinstance(r, LV.Leitura), "leitor: imagem minúscula/preta não levanta")
    r = lei.ler(np.zeros((0, 0, 3), np.uint8))
    check(isinstance(r, LV.Leitura), "leitor: imagem vazia não levanta")
except Exception as e:
    check(False, f"leitor: imagem estranha levantou {e!r}")


class Quebra:
    def buscar(s, img): raise RuntimeError("boom")
    def com_fome(s, img): raise RuntimeError("boom")
    def ler_fed(s, img): raise RuntimeError("boom")
    def fracao(s, img): raise RuntimeError("boom")
    def ler(s, img): raise RuntimeError("boom")


lei2 = LV.LeitorVigia()
lei2._inv = lei2._comida = lei2._mana = lei2._spear = lei2._exp = Quebra()
try:
    r = lei2.ler(object(), com_exp=True)
    check(r.dentro is None and r.fome is False and r.mana_frac is None and r.spear_presente is None and r.exp is None,
          "leitor: todos os leitores quebrando: campos neutros, sem levantar")
except Exception as e:
    check(False, f"leitor: leitor quebrado fez levantar {e!r}")
lei3 = LV.LeitorVigia()
with mock.patch.object(LV, "_criar_comida", side_effect=RuntimeError("sem recurso")):
    try:
        r = lei3.ler(object())
        check(r.fome is False and lei3._comida is None, "leitor: criação do leitor falhou: segue sem ele e tenta de novo depois")
    except Exception as e:
        check(False, f"leitor: criar leitor falhando levantou {e!r}")
check(lei3.travado(types.SimpleNamespace(achar=lambda: 0)) is False, "leitor.travado: janela não achada = não travado")
check(lei3.travado(types.SimpleNamespace(achar=lambda: None)) is False, "leitor.travado: achar() None = não travado")


def estoura():
    raise OSError("sem janela")


check(lei3.travado(types.SimpleNamespace(achar=estoura)) is False, "leitor.travado: erro ao achar a janela = não travado, sem levantar")

# ---------------------------------------------------------------- batimento: saída limpa, encerrar, falha de gravação
ctx = mkctx()
v = V.Vigia(ctx)
alvo = TMP / V.BATIMENTO     # nunca o logs\\ de verdade
v.arquivo_bat = alvo
v.encerrar()
d = json.loads(alvo.read_text(encoding="utf-8"))
check(d["vigia_ativo"] is False and d["saida_limpa"] is False, "encerrar: Vigia desligado grava vigia_ativo=false (o externo para de agir)")
V._marcar_saida_limpa(ctx, alvo)
d = json.loads(alvo.read_text(encoding="utf-8"))
check(d["saida_limpa"] is True and d["ligadas"] == [], "saída limpa: grava saida_limpa=true (o externo não reabre)")
arq_ruim = TMP / "eu_sou_um_arquivo"
arq_ruim.write_text("x", encoding="utf-8")
check(V.escrever_batimento(ctx, [], True, arquivo=arq_ruim / "x.json") is False, "batimento: falha de gravação devolve False sem levantar")
check(not (TMP / (V.BATIMENTO + ".tmp")).exists() and not alvo.with_suffix(".json.tmp").exists(), "batimento: não deixa o .tmp para trás")

# ---------------------------------------------------------------- vigia_externo: decidir (bordas)
hoje = 1_000_000.0
b = {"t": hoje, "pid": 7, "ui_ok": True, "vigia_ativo": True, "saida_limpa": False}
check(X.decidir(b, hoje + 90, True)[0] == "nada", "externo: batimento com exatos 90 s ainda vale")
check(X.decidir(b, hoje + 91, True)[0] == "matar_e_abrir", "externo: batimento com 91 s é velho: mata e abre")
check(X.decidir(b, hoje + 91, False)[0] == "abrir", "externo: batimento velho mas o pid nem existe: só abre (nada para matar)")
check(X.decidir(b, hoje + 25 * 3600, False)[0] == "nada", "externo: batimento de mais de 1 dia é de outra época: não reabre")
check(X.decidir({"t": "ontem", "saida_limpa": False}, hoje, False)[0] == "nada", "externo: t que não é número: não age")
check(X.decidir({"saida_limpa": False}, hoje, False)[0] == "nada", "externo: sem t: não age")
check(X.decidir([1, 2], hoje, False)[0] == "nada" and X.decidir("x", hoje, False)[0] == "nada", "externo: batimento que não é dict: não age")
check(X.decidir({"t": hoje, "saida_limpa": False}, hoje, False)[0] == "abrir", "externo: sem vigia_ativo no arquivo vale como ativo")
bu = dict(b, ui_ok=False)
check(X.decidir(bu, hoje + 10, True, 120, hoje + 10 - 119)[0] == "nada", "externo: ui_ok falso há 119 s (<120): espera")
check(X.decidir(bu, hoje + 10, True, 120, hoje + 10 - 120)[0] == "matar_e_abrir", "externo: ui_ok falso há 120 s: mata e abre")
check(X.decidir(bu, hoje + 10, True, 120, None)[0] == "nada", "externo: ui_ok falso mas sem marca de início: espera")
check(X.decidir(dict(b, saida_limpa=True, t=hoje - 500), hoje, False)[0] == "nada", "externo: saída limpa vence batimento velho")
check(not X.eh_painel("") and X.eh_painel(r"C:\x\PAINEL.PY") and not X.eh_painel("python painel_outro.txt"), "externo: eh_painel só com painel.py na linha")
check(X.pode_reabrir([hoje - 3599, hoje - 1, hoje], hoje) is False and X.pode_reabrir([hoje - 3600, hoje - 1, hoje], hoje) is True,
      "externo: pode_reabrir poda reaberturas de 1 h exata")
h = [hoje - 5000, hoje]
X.pode_reabrir(h, hoje + 1)
check(h == [hoje], "externo: pode_reabrir poda a lista no lugar")

# ---------------------------------------------------------------- vigia_externo: Externo (sem matar nem abrir de verdade)
falas, feitos = [], []
bat = TMP / "ext_bat.json"
conf = TMP / "ext_conf.json"
painel = TMP / "painel.py"


def grava_bat(**kw):
    d = {"t": time.time(), "pid": 4242, "ui_ok": True, "vigia_ativo": True, "saida_limpa": False}
    d.update(kw)
    bat.write_text(json.dumps(d), encoding="utf-8")
    return d


def mk(consultar, simular=False, matar_ok=True):
    falas.clear(); feitos.clear()
    return X.Externo(bat, conf, painel, simular=simular, falar=falas.append, consultar=consultar,
                     fazer_matar=lambda pid: feitos.append(("matar", pid)) or matar_ok,
                     fazer_abrir=lambda p: feitos.append(("abrir", str(p))),
                     vivo_mutex=lambda: False, esperar=lambda s: None, confirmar_s=0, intervalo=1e9)   # sem a confirmação em 2 olhadas


def morre_apos_matar(linha):
    """consultar falso: o pid existe até o 1º taskkill (feitos 'matar'), depois não existe mais."""
    return lambda pid: None if any(f[0] == "matar" for f in feitos) else linha


def nunca_consulta(pid):
    raise AssertionError("não devia consultar o pid")


conf.write_text(json.dumps({"vigia_reabrir_painel": True, "vigia_travado_s": 120}), encoding="utf-8")
base = time.time()

# teto de 3 reaberturas por hora
grava_bat(t=base)
ext = mk(lambda pid: None)
res = []
for i in range(4):
    grava_bat(t=base + i * 130 - 5)     # o painel novo grava um batimento novo a cada vez
    res.append(ext.olhar(base + i * 130))
check(res == ["abrir", "abrir", "abrir", "nada"], f"externo: 3 reaberturas na hora e a 4ª é negada ({res})")
check([x[0] for x in feitos].count("abrir") == 3 and any("já reabri 3x" in f for f in falas),
      "externo: a 4ª não abre nada e avisa que bateu o teto")
grava_bat(t=base + 2800)
check(ext.olhar(base + 3000) == "nada" and [x[0] for x in feitos].count("abrir") == 3, "externo: continua negando enquanto as 3 estão na última hora")
grava_bat(t=base + 3400)
res5 = ext.olhar(base + 3601)
check(res5 == "abrir" and [x[0] for x in feitos].count("abrir") == 4, "externo: depois que a mais velha passa de 1 h, volta a poder reabrir")

# espera de 2 min depois de abrir
grava_bat(t=base)
ext = mk(lambda pid: None)
ext.olhar(base)
grava_bat(t=base + 100)
check(ext.olhar(base + 119) == "nada" and ext.olhar(base + 121) == "abrir", "externo: espera 120 s depois de reabrir, não antes")

# pid que não é o painel
grava_bat(t=base - 200)
ext = mk(lambda pid: "python outro.py", matar_ok=False)
check(ext.olhar(base) == "abrir" and feitos == [("abrir", str(painel))],
      "externo: pid que não é o painel (outro Python) conta como painel sumido: abre, e nunca mata esse processo")
grava_bat(t=base - 200)
ext = mk(lambda pid: f"pythonw {painel}", matar_ok=False)
check(ext.olhar(base) == "nada" and ("abrir", str(painel)) not in feitos and any("não mato" in f for f in falas),
      "externo: matar recusou (pid mudou de dono): não abre por cima, avisa")
grava_bat(t=base - 200)
ext = mk(morre_apos_matar(f"pythonw {painel}"), matar_ok=True)
check(ext.olhar(base) == "matar_e_abrir" and feitos == [("matar", 4242), ("abrir", str(painel))],
      "externo: painel parado de verdade (batimento velho): mata esse pid e abre, nessa ordem")
check(ext.olhar(base + 5) == "nada", "externo: depois disso espera")

# simular
grava_bat(t=base - 200)
ext = mk(lambda pid: f"pythonw {painel}", simular=True)
check(ext.olhar(base) == "matar_e_abrir" and feitos == [] and any("simulação" in f for f in falas),
      "externo: --simular diz o que faria e não mata nem abre")

# casos de nada
grava_bat(saida_limpa=True, t=base - 9999)
ext = mk(lambda pid: None)
check(ext.olhar(base) == "nada" and feitos == [], "externo: saída limpa (painel fechado pelo X): não reabre")
grava_bat(vigia_ativo=False, t=base - 9999)
check(mk(lambda pid: None).olhar(base) == "nada" and feitos == [], "externo: Vigia desligado no painel: não faz nada")
grava_bat(pid=None, t=base)
ext = mk(nunca_consulta)
check(ext.olhar(base) == "abrir" and feitos == [("abrir", str(painel))], "externo: batimento sem pid vale como painel sumido (e não consulta pid nenhum)")
bat.write_text("{isso não é json", encoding="utf-8")
check(mk(nunca_consulta).olhar(base) == "nada" and feitos == [], "externo: batimento corrompido: não faz nada")
bat.unlink()
check(mk(nunca_consulta).olhar(base) == "nada" and feitos == [], "externo: sem arquivo de batimento: não faz nada")
conf.write_text("lixo", encoding="utf-8")
grava_bat(t=base)
check(mk(nunca_consulta).olhar(base) == "desligado" and feitos == [], "externo: config corrompido vale como desligado")
conf.unlink()
check(mk(nunca_consulta).olhar(base) == "desligado" and feitos == [], "externo: sem config: desligado")
conf.write_text(json.dumps({"vigia_reabrir_painel": False}), encoding="utf-8")
grava_bat(t=base - 500)
check(mk(nunca_consulta).olhar(base) == "desligado" and feitos == [], "externo: vigia_reabrir_painel desligado: nunca consulta, mata nem abre")

# ui_ok falso: espera vigia_travado_s do config antes de matar
conf.write_text(json.dumps({"vigia_reabrir_painel": True, "vigia_travado_s": 120}), encoding="utf-8")
ext = mk(morre_apos_matar(f"pythonw {painel}"))
grava_bat(t=base, ui_ok=False)
r1 = ext.olhar(base)
grava_bat(t=base + 100, ui_ok=False)
r2 = ext.olhar(base + 100)
check(r1 == "nada" and r2 == "nada" and feitos == [], "externo: janela sem responder há 100 s (<120): ainda espera")
grava_bat(t=base + 125, ui_ok=False)
r3 = ext.olhar(base + 125)
check(r3 == "matar_e_abrir" and feitos == [("matar", 4242), ("abrir", str(painel))], "externo: janela sem responder há 125 s: mata e abre")
ext = mk(lambda pid: f"pythonw {painel}")
grava_bat(t=base, ui_ok=False); ext.olhar(base)
grava_bat(t=base + 60, ui_ok=True); ext.olhar(base + 60)
grava_bat(t=base + 130, ui_ok=False)
check(ext.olhar(base + 130) == "nada" and feitos == [], "externo: janela respondeu no meio: a contagem do travado recomeça")

# ---------------------------------------------------------------- vigia_externo: matar()/abrir() reais, mas com o sistema trocado por falso
chamadas = []
with mock.patch.object(X, "linha_de_comando", return_value="python outro.py"), \
        mock.patch.object(X.subprocess, "run", side_effect=lambda *a, **k: chamadas.append(a)):
    r1 = X.matar(123)
check(r1 is False and chamadas == [], "matar(): linha de comando sem painel.py: não chama taskkill")
with mock.patch.object(X, "linha_de_comando", return_value=None), \
        mock.patch.object(X.subprocess, "run", side_effect=lambda *a, **k: chamadas.append(a)):
    r1 = X.matar(123)
check(r1 is False and chamadas == [], "matar(): processo inexistente: não chama taskkill")
with mock.patch.object(X, "linha_de_comando", return_value=r"pythonw C:\a\painel.py"), \
        mock.patch.object(X.subprocess, "run", side_effect=lambda *a, **k: chamadas.append(a)):
    r1 = X.matar("123")
check(r1 is True and len(chamadas) == 1 and chamadas[0][0][:2] == ["taskkill", "/PID"] and chamadas[0][0][2] == "123"
      and "/F" in chamadas[0][0] and "/IM" not in chamadas[0][0], "matar(): só `taskkill /PID <pid>` do painel, nunca por nome")
chamadas.clear()
with mock.patch.object(X.subprocess, "run", side_effect=lambda *a, **k: chamadas.append(a)):
    check(X.matar("abc") is False and X.matar(None) is False and chamadas == [], "matar(): pid inválido não executa nada")
    check(X.linha_de_comando("abc") is None and X.linha_de_comando(None) is None, "linha_de_comando: pid inválido = None, sem consultar")
with mock.patch.object(X.subprocess, "Popen") as pop:
    X.abrir(TMP / "painel.py")
check(pop.call_count == 1 and pop.call_args[0][0][-1] == str(TMP / "painel.py") and "pythonw" in pop.call_args[0][0][0].lower(),
      "abrir(): abre `pythonw painel.py` (processo falso, nada aberto de verdade)")

# ---------------------------------------------------------------- vigia_externo: linha de comando, sem agir
for arqs, esperado in (({"c": {"vigia_reabrir_painel": False}, "b": {"t": time.time(), "pid": None, "saida_limpa": False}}, "desligado"),
                       ({"c": {"vigia_reabrir_painel": True}, "b": {"t": time.time(), "pid": None, "saida_limpa": True}}, "nada")):
    bb, cc = TMP / "cli_b.json", TMP / "cli_c.json"
    bb.write_text(json.dumps(arqs["b"]), encoding="utf-8")
    cc.write_text(json.dumps(arqs["c"]), encoding="utf-8")
    r = subprocess.run([sys.executable, str(RAIZ / "vigia_externo.py"), "--uma-vez", "--simular", "--batimento", str(bb),
                        "--config", str(cc), "--painel", str(TMP / "painel.py")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    check(r.returncode == 0 and f"resultado: {esperado}" in r.stdout, f"externo: --uma-vez --simular -> {esperado}")
bb.unlink()
r = subprocess.run([sys.executable, str(RAIZ / "vigia_externo.py"), "--uma-vez", "--simular", "--batimento", str(bb),
                    "--config", str(cc), "--painel", str(TMP / "painel.py")], capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=60)
check(r.returncode == 0 and "resultado: nada" in r.stdout, "externo: --uma-vez sem arquivo de batimento: nada, sem erro")

sys.exit(0 if ok else 1)
