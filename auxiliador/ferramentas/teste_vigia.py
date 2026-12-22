r"""Testes offline do Vigia: lógica pura, parou_por, perfis e vigia_externo. Sem jogo, sem tecla, sem mouse.

Uso (de dentro de auxiliador\):  python ferramentas\teste_vigia.py
"""
import json
import queue
import sys
import tempfile
import threading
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
import vigia_externo as X

tmp = Path(tempfile.mkdtemp())
(tmp / "config.json").write_text("{}", encoding="utf-8")
cfg = C.Config(tmp / "config.json")

# ---------------------------------------------------------------- JanelaTempo
j = V.JanelaTempo(10)
check(not j.atualizar(True, 0) and not j.atualizar(True, 9), "JanelaTempo: antes do limite não dispara")
check(j.atualizar(True, 10), "JanelaTempo: dispara ao completar o limite")
check(not j.atualizar(False, 11) and not j.atualizar(True, 12), "JanelaTempo: parou de estar ativo recomeça a contagem")
j.atualizar(True, 20); j.zerar()
check(not j.atualizar(True, 29), "JanelaTempo.zerar recomeça")

# ---------------------------------------------------------------- LimiteCorrecoes / Controle
lim = V.LimiteCorrecoes(4, 2)
for t in (0, 1):
    check(lim.pode("comida", t), f"Limite: correção {t + 1} da comida cabe")
    lim.registrar("comida", t)
check(not lim.pode("comida", 2), "Limite: 3ª correção da mesma função na hora não cabe")
check(lim.pode("spear", 2), "Limite: outra função ainda cabe")
lim.registrar("spear", 3); lim.registrar("spear", 4)
check(not lim.pode("magia", 5), "Limite: passou do total por hora")
check(lim.pode("magia", 3601) and lim.pode("comida", 3601), "Limite: depois de 1 h libera")

ctrl = V.Controle(4)
ctrl.corrigir = False
check("desligada" in ctrl.motivo_nao("x", 10, 0), "Controle: vigia_corrigir desligado impede")
ctrl.corrigir = True
check(ctrl.motivo_nao("x", 10, 0) == "", "Controle: livre no começo")
ctrl.feito("x", 0)
check("há pouco" in ctrl.motivo_nao("x", 10, 5) and ctrl.motivo_nao("x", 10, 11) == "", "Controle: intervalo mínimo entre correções")

# ---------------------------------------------------------------- peças pequenas
check(V.cargas_paradas(100, 100) and not V.cargas_paradas(100, 99) and not V.cargas_paradas(None, 5), "cargas_paradas")
check(V.mana_cheia(0.98) and not V.mana_cheia(0.5) and not V.mana_cheia(None), "mana_cheia")
e = V.AmostraExp()
check(e.receber(1000) == (False, False), "AmostraExp: 1ª leitura não é parada")
check(e.receber(1000) == (True, False), "AmostraExp: mesma exp = parada")
check(e.receber(None) == (True, False) and e.receber(False) == (True, False), "AmostraExp: None/False são ignorados")
check(e.receber(1200) == (False, True), "AmostraExp: exp subiu = não parada, mudou")
check(V.painel_travado([], 100, 120) is False and V.painel_travado([0], 100, 120) is False
      and V.painel_travado([0], 121, 120) is True, "painel_travado: ping velho na fila")
check(V.eh_erro_repetido("ERRO repetido, x") and not V.eh_erro_repetido("limite de segurança"), "eh_erro_repetido")


def sf(chave, **kw):
    return V.SinaisFuncao(chave=chave, nome=chave.title(), **kw)


def tipos(acoes):
    return [(a.tipo, a.chave) for a in acoes]


# ---------------------------------------------------------------- decidir_comida
c1 = V.Controle(4)
check(V.decidir_comida(False, sf("comida"), c1, 0) == [], "comida: sem fome sustentada não faz nada")
check(V.decidir_comida(True, None, c1, 0) == [], "comida: sem a função não faz nada")
a = V.decidir_comida(True, sf("comida", ligada=False, parou_por="erro", motivo="ERRO repetido, desligando: x", esperada=True), c1, 0)
check(("ligar", "comida") in tipos(a), "comida: caiu por erro repetido -> religa")
a = V.decidir_comida(True, sf("comida", parou_por="erro", motivo="já conjurei comida 15x: limite de segurança"), c1, 0)
check(("ligar", "comida") not in tipos(a) and any(x.tipo == "bip" for x in a) and any(x.tipo == "registrar" for x in a),
      "comida: limite de segurança não é furado: registra e dá bip")
a = V.decidir_comida(True, sf("comida", parou_por=None, nunca=True), c1, 0)
check(("ligar", "comida") in tipos(a), "comida: nunca ligada e com fome -> liga")
check(("ligar", "comida") not in tipos(V.decidir_comida(True, sf("comida", nunca=True), c1, 0, religar_funcoes=False)),
      "comida: vigia_religar_funcoes desligado não liga")
a = V.decidir_comida(True, sf("comida", parou_por="usuario"), c1, 0)
check(("ligar", "comida") not in tipos(a) and a, "comida: desligada de propósito não é religada, só avisa")
a = V.decidir_comida(True, sf("comida", ligada=True, pausa=True, ciclos_falhos=2), c1, 0)
check(a and a[0].tipo == "registrar" and all(x.tipo != "ligar" for x in a), "comida: ligada em pausa -> só registra")
c1.feito("comida", 0)
a = V.decidir_comida(True, sf("comida", parou_por="erro", motivo="ERRO repetido, x"), c1, 100)
check(("ligar", "comida") not in tipos(a), "comida: religou há pouco (<15 min): não religa de novo")

# ---------------------------------------------------------------- decidir_treino
c2 = V.Controle(4)
a = V.decidir_treino([sf("spear", ligada=True, parado=True, esperada=True)], c2, 0)
check(tipos(a) == [("reiniciar", "spear")], "treino: spear ligada e parada -> reinicia")
a = V.decidir_treino([sf("spear", ligada=True, parado=True)], V.Controle(4), 0)
check(("reiniciar", "spear") not in tipos(a), "treino: função que o Vigia nunca viu ligada não é reiniciada")
c2.feito("spear", 0)
a = V.decidir_treino([sf("spear", ligada=True, parado=True, esperada=True)], c2, 100)
check(("reiniciar", "spear") not in tipos(a) and a[0].tipo == "registrar", "treino: reiniciou há pouco: só registra")
a = V.decidir_treino([sf("cavebot", ligada=True, parado=True)], c2, 0)
check(all(x.tipo in ("registrar", "bip") for x in a) and a, "treino: Cavebot parado nunca é reiniciado")
a = V.decidir_treino([sf("magia", parou_por="erro", motivo="ERRO repetido, x", esperada=True)], c2, 0)
check(("ligar", "magia") in tipos(a), "treino: Magic Level caiu por erro -> religa")
a = V.decidir_treino([sf("magia", parou_por="erro", motivo="3x apertei e a mana não caiu. Confira a hotkey")], c2, 0)
check(("ligar", "magia") not in tipos(a) and any(x.tipo == "bip" for x in a), "treino: parada com mensagem não é religada, dá bip")
check(V.decidir_treino([sf("ataque", ligada=True, parado=False)], c2, 0) == [], "treino: treinando não faz nada")

# ---------------------------------------------------------------- decidir_queda
c3 = V.Controle(4)
rc = sf("reconectar", nunca=True)
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=rc), c3, 0)
check(("ligar", "reconectar") in tipos(a), "queda: dentro do jogo e Reconectar nunca ligado -> liga")
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=sf("reconectar", parou_por="usuario"), manter=True), c3, 0)
check(("ligar", "reconectar") not in tipos(a), "queda: Reconectar desligado de propósito não é religado")
a = V.decidir_queda(V.SinaisQueda(dentro=True, reconectar=rc, offline_ligado=True), V.Controle(4), 0)
check(("ligar", "reconectar") not in tipos(a), "queda: com Ciclo offline ligado não faz nada")
a = V.decidir_queda(V.SinaisQueda(caiu=True, como="o client fechou", reconectar=sf("reconectar", ligada=True)), c3, 0)
check(a and a[0].tipo == "registrar" and all(x.tipo != "bip" for x in a), "queda: Reconectar ligado cuidando: só registra")
a = V.decidir_queda(V.SinaisQueda(caiu=True, como="x", reconectar=sf("reconectar", parou_por="erro", motivo="falhou")), c3, 0)
check(any(x.tipo == "bip" for x in a) and all(x.tipo != "ligar" for x in a), "queda: Reconectar desistiu -> bip e não religa")
a = V.decidir_queda(V.SinaisQueda(reconexoes_novas=1, reconectar=sf("reconectar", ligada=True)), c3, 0)
check(a and "voltei" in a[0].texto, "queda: reconectou -> registra 'voltei'")
a = V.decidir_queda(V.SinaisQueda(client_travado=True, reconectar=sf("reconectar", ligada=True)), c3, 0)
check(a and a[0].tipo == "registrar" and all(x.tipo not in ("ligar", "reiniciar") for x in a), "queda: client travado só registra")

# ---------------------------------------------------------------- decidir_travado
c4 = V.Controle(4)
a = V.decidir_travado([sf("cura", ligada=True, idade=130)], False, 120, c4, 0)
check(tipos(a) == [("reiniciar", "cura")], "travado: ligada sem sinal de vida > limite -> reinicia")
check(V.decidir_travado([sf("cura", ligada=True, idade=130)], True, 120, c4, 0) == [], "travado: em pausa não faz nada")
check(V.decidir_travado([sf("cura", ligada=True, idade=100)], False, 120, c4, 0) == [], "travado: dentro do limite não faz nada")
a = V.decidir_travado([sf("cavebot", ligada=True, idade=500)], False, 120, c4, 0)
check(all(x.tipo in ("registrar", "bip") for x in a) and a, "travado: Cavebot travado nunca é reiniciado")
a = V.decidir_travado([sf("cura", parou_por="erro", motivo="ERRO repetido, x", esperada=True)], False, 120, c4, 0)
check(tipos(a) == [("ligar", "cura")], "travado: caiu por erro e era esperada -> religa")
a = V.decidir_travado([sf("cura", parou_por="erro", motivo="ERRO repetido, x", esperada=False)], False, 120, c4, 0)
check(a == [], "travado: caída mas não esperada -> nada")
c4.feito("cura", 0); c4.feito("cura", 700)
a = V.decidir_travado([sf("cura", ligada=True, idade=500)], False, 120, c4, 1500)
check(("reiniciar", "cura") not in tipos(a), "travado: 2 por hora por função (3ª não reinicia)")
check(V.decidir_painel(False, False) == [] and V.decidir_painel(True, False)[0].tipo == "registrar", "painel travado: registra e bip")

# ---------------------------------------------------------------- bip limitado e avisos sem repetir (executor)
fila = queue.Queue()
ctx = Contexto(cfg, fila, types.SimpleNamespace(h=types.SimpleNamespace()))
ctx.humano = types.SimpleNamespace()
bips = []
V.tela.bip = lambda: bips.append(1)
vig = V.Vigia(ctx)
msgs = []
vig.log = lambda m, n="info": msgs.append(m)
vig.esperar = lambda s: True
acoes = [V._registrar("x:a", "aviso a"), V._bip("comida", "ep1")]
vig._executar(acoes, 0)
vig._executar(acoes, 100)
check(len(msgs) == 1 and len(bips) == 1, "executor: aviso e bip iguais não se repetem")
vig._executar(acoes, 700)
check(len(msgs) == 1 and len(bips) == 1, "executor: mesma parada: 1 bip só, depois só registro espaçado")
vig._executar([V._bip("comida", "ep2")], 800)
check(len(bips) == 2, "executor: nova parada (outro episódio) volta a dar bip")
vig._executar([], 1000)
vig._executar([V._bip("comida", "ep2")], 1700)
check(len(bips) == 3, "executor: depois que o problema acabou, a mesma parada de novo dá bip")
vig._executar(acoes, 2000)
check(len(msgs) == 2, "executor: aviso volta depois de 30 min")

# ---------------------------------------------------------------- parou_por / ultimo_passo (base.py)
class Boba(Funcao):
    chave = "boba"; nome = "Boba"
    def __init__(s, ctx, como):
        super().__init__(ctx); s.como = como
    def passo(s):
        if s.como == "parada": raise Parada("sem comida")
        if s.como == "ok": raise Parada("meta", "ok")
        if s.como == "erro": raise ValueError("x")
        return 0.05
ctx.humano = types.SimpleNamespace(tempo=lambda s: s, distracao=lambda: 0.0, entre=lambda a, b: 0.0)
fs = {}
for como in ("parada", "ok", "erro"):
    f = Boba(ctx, como); f.h = ctx.humano; f.ligar(); f.thread.join(15); fs[como] = f
check(fs["parada"].parou_por == "erro" and fs["parada"].ultimo_motivo == "sem comida", "base: Parada com erro -> parou_por erro")
check(fs["ok"].parou_por == "ok", "base: Parada ok -> parou_por ok")
check(fs["erro"].parou_por == "erro" and fs["erro"].ultimo_motivo.startswith("ERRO repetido"), "base: erro repetido -> 'ERRO repetido'")
v = Boba(ctx, "vive"); v.h = ctx.humano; v.ligar(); time.sleep(0.3)
check(v.parou_por is None and v.ultimo_passo > 0, "base: função viva mantém ultimo_passo")
a1 = v.ultimo_passo; time.sleep(0.3)
check(v.ultimo_passo > a1, "base: ultimo_passo anda a cada volta")
v.desligar(); v.thread.join(5)
check(v.parou_por == "usuario", "base: desligar() marca 'usuario'")
v.ligar(); check(v.parou_por is None and v.ultimo_motivo == "", "base: ligar() zera parou_por")
v.desligar(); v.thread.join(5)
d = Boba(ctx, "vive"); d.ultimo_passo = 0.0
t0 = time.monotonic(); d.parar.clear(); d.esperar(0.01)
check(d.ultimo_passo >= t0, "base: esperar() atualiza ultimo_passo")

# ---------------------------------------------------------------- reiniciar: não religa com a thread velha viva
class Pendurada(Funcao):
    chave = "pendurada"; nome = "Pendurada"
    def passo(s):
        time.sleep(30)
import app.funcoes.vigia as VV
VV.MORRER_S = 0.5
p = Pendurada(ctx); p.h = ctx.humano; p.ligar(); time.sleep(0.2)
ctx.funcoes["pendurada"] = p
while not fila.empty(): fila.get()
msgs.clear()
vig._reiniciar(V.Acao("reiniciar", "pendurada", "pendurada", "teste", "t"), 0.0)
eventos = []
while not fila.empty(): eventos.append(fila.get())
check(not any(ev[0] == "ligar" for ev in eventos) and any("não parou" in m for m in msgs),
      "reiniciar: thread que não morre não é religada (evita duas cópias)")
# função que morre: religa pela fila
class Boazinha(Funcao):
    chave = "boazinha"; nome = "Boazinha"
    def passo(s): return 0.05
bz = Boazinha(ctx); bz.h = ctx.humano; bz.ligar(); ctx.funcoes["boazinha"] = bz; time.sleep(0.2)
vig._reiniciar(V.Acao("reiniciar", "boazinha", "boazinha", "teste", "t"), 0.0)
eventos = []
while not fila.empty(): eventos.append(fila.get())
check(any(ev[0] == "ligar" and ev[1] == "boazinha" for ev in eventos), "reiniciar: thread morreu -> pede ligar pela fila")

# ---------------------------------------------------------------- ping do painel
ctx2 = Contexto(cfg, queue.Queue(), types.SimpleNamespace(h=types.SimpleNamespace()))
v2 = V.Vigia(ctx2); v2.t_ping = 0.0
check(v2._ping(100.0) is False and ctx2.fila.qsize() == 1, "ping: manda o primeiro")
check(v2._ping(120.0) is False and ctx2.fila.qsize() == 1, "ping: não empilha enquanto o anterior está na fila")
check(v2._ping(100.0 + cfg["vigia_travado_s"] + 1) is True, "ping: parado na fila além de vigia_travado_s = painel travado")
ctx2.fila.get(); check(v2._ping(400.0) is False, "ping: painel respondeu (saiu da fila) = ok")

# ---------------------------------------------------------------- batimento
arq = tmp / "bat.json"
check(V.escrever_batimento(ctx, ["cura", "comida"], True, arquivo=arq), "batimento: grava")
dados = json.loads(arq.read_text(encoding="utf-8"))
check(dados["pid"] > 0 and dados["ui_ok"] is True and dados["saida_limpa"] is False and dados["ligadas"] == ["comida", "cura"],
      "batimento: conteúdo")
check(b"\r\n" not in arq.read_bytes(), "batimento: LF")

# ---------------------------------------------------------------- perfis
class F:
    def __init__(s, chave, ligada=False, conflitos=()):
        s.chave, s.nome, s.ligada, s.conflitos = chave, chave, ligada, conflitos
fns = [F("spear", True), F("comida", True), F("vigia", True)]
check(P.valendo([{"nome": "Treino", "funcoes": ["spear", "comida"]}], ["spear", "comida", "vigia"]) == "Treino",
      "perfis: o Vigia ligado não atrapalha reconhecer o perfil")
ligar, desligar, puladas = P.plano({"nome": "Hunt", "funcoes": ["cura"]}, fns + [F("cura")])
check("vigia" not in [f.chave for f in desligar] and "spear" in [f.chave for f in desligar], "perfis: plano não desliga o Vigia")
_, desligar, _ = P.plano({"nome": "T", "funcoes": ["spear", "comida"]}, fns)
check("vigia" not in [f.chave for f in desligar] and len(desligar) == 2, "perfis: escolher o perfil de novo desliga as dele, não o Vigia")
check(all("vigia" not in p["funcoes"] for p in P.padroes(
    [types.SimpleNamespace(chave="vigia"), types.SimpleNamespace(chave="comida")], lambda f: "treino")),
    "perfis: padrões não incluem o Vigia")

# ---------------------------------------------------------------- vigia_externo
hoje = 1_000_000.0
check(X.decidir(None, hoje, False)[0] == "nada", "externo: sem batimento não faz nada")
b = {"t": hoje, "pid": 1, "ui_ok": True, "vigia_ativo": True, "saida_limpa": True}
check(X.decidir(b, hoje, False)[0] == "nada", "externo: saída limpa não reabre")
b["saida_limpa"] = False
check(X.decidir(b, hoje, False)[0] == "abrir", "externo: pid sumido sem saída limpa -> abre")
check(X.decidir(b, hoje, True)[0] == "nada", "externo: painel vivo e batimento fresco -> nada")
check(X.decidir(b, hoje + 100, True)[0] == "matar_e_abrir", "externo: batimento velho > 90 s -> mata e abre")
b["ui_ok"] = False
check(X.decidir(b, hoje + 10, True, 120, hoje - 200)[0] == "matar_e_abrir", "externo: ui_ok falso por travado_s -> mata e abre")
check(X.decidir(b, hoje + 10, True, 120, hoje)[0] == "nada", "externo: ui_ok falso há pouco -> espera")
b["vigia_ativo"] = False
check(X.decidir(b, hoje + 500, False)[0] == "nada", "externo: Vigia desligado no painel -> nada")
h = [hoje, hoje + 1, hoje + 2]
check(not X.pode_reabrir(h, hoje + 10) and X.pode_reabrir(h, hoje + 4000), "externo: 3 reaberturas por hora")
check(X.eh_painel(r'"C:\x\pythonw.exe" C:\a\auxiliador\painel.py') and not X.eh_painel("python outro.py") and not X.eh_painel(None),
      "externo: só reconhece a linha de comando do painel")

falas, feitos = [], []
bat = tmp / "bat2.json"; conf = tmp / "conf2.json"
bat.write_text(json.dumps({"t": time.time(), "pid": 999999, "ui_ok": True, "vigia_ativo": True, "saida_limpa": False}), encoding="utf-8")
conf.write_text(json.dumps({"vigia_reabrir_painel": False}), encoding="utf-8")
ext = X.Externo(bat, conf, tmp / "painel.py", simular=False, falar=falas.append, consultar=lambda pid: None,
                fazer_matar=lambda pid: feitos.append(("matar", pid)) or True,
                fazer_abrir=lambda p: feitos.append(("abrir", str(p))), vivo_mutex=lambda: False,
                esperar=lambda s: None)
T0 = time.time()
check(ext.olhar() == "desligado" and not feitos, "externo: vigia_reabrir_painel desligado -> nunca age")
conf.write_text(json.dumps({"vigia_reabrir_painel": True}), encoding="utf-8")
bat.write_text(json.dumps({"t": T0, "pid": 999999, "ui_ok": True, "vigia_ativo": True, "saida_limpa": False}), encoding="utf-8")
ext.ultima_olhada = None
check(ext.olhar(T0 + 100) == "nada" and not feitos, "externo: 1ª olhada só anota (confirma em duas)")
check(ext.olhar(T0 + 110) == "nada" and not feitos, "externo: 2ª olhada com menos de 30 s ainda não age")
check(ext.olhar(T0 + 135) == "abrir" and feitos == [("abrir", str(tmp / "painel.py"))], "externo: confirmado em 2 olhadas >= 30 s: abre")
check(ext.olhar(T0 + 140) == "nada" and len(feitos) == 1, "externo: espera depois de abrir (não abre de novo em seguida)")
ext.proxima = 0.0
check(ext.olhar(T0 + 150) == "nada" and len(feitos) == 1, "externo: batimento anterior à reabertura é ignorado")
ext3 = X.Externo(bat, conf, tmp / "painel.py", falar=falas.append, consultar=lambda pid: None,
                 fazer_abrir=lambda p: feitos.append(("abrir3", 0)), vivo_mutex=lambda: True)
ext3.olhar(T0 + 100); ext3.olhar(T0 + 135)
check(not any(f[0] == "abrir3" for f in feitos), "externo: mutex do painel vivo = não abre outro")
ext4 = X.Externo(bat, conf, tmp / "painel.py", falar=falas.append, consultar=lambda pid: X.CONSULTA_FALHOU,
                 fazer_abrir=lambda p: feitos.append(("abrir4", 0)), vivo_mutex=lambda: False)
ext4.olhar(T0 + 100); ext4.olhar(T0 + 135)
check(not any(f[0] == "abrir4" for f in feitos), "externo: consulta que falhou não vira 'processo sumiu'")
ext5 = X.Externo(bat, conf, tmp / "painel.py", falar=falas.append, consultar=lambda pid: None,
                 fazer_abrir=lambda p: feitos.append(("abrir5", 0)), vivo_mutex=lambda: False)
ext5.olhar(T0 + 100); ext5.olhar(T0 + 500)
check(not any(f[0] == "abrir5" for f in feitos), "externo: olhada depois de um buraco enorme (PC dormiu) não age")
ext2 = X.Externo(bat, conf, tmp / "painel.py", simular=False, falar=falas.append, consultar=lambda pid: "python outro.py", vivo_mutex=lambda: False, confirmar_s=0,
                 fazer_matar=lambda pid: feitos.append(("matar", pid)) or False, fazer_abrir=lambda p: feitos.append(("abrir", 2)))
bat.write_text(json.dumps({"t": time.time() - 500, "pid": 4, "ui_ok": True, "vigia_ativo": True, "saida_limpa": False}), encoding="utf-8")
ext2.consultar = lambda pid: f'pythonw {tmp / "painel.py"}'
ext2.fazer_matar = lambda pid: False
n0 = len(feitos)
check(ext2.olhar() == "nada" and len(feitos) == n0, "externo: se o pid não confere com painel.py, não mata nem abre")
check(ext2.proxima > time.time(), "externo: matar que não deu certo também espera antes de tentar de novo")
check(X.eh_painel(r"pythonw C:\a\auxiliador\painel.py", r"C:\a\auxiliador\painel.py")
      and not X.eh_painel(r"pythonw C:\b\painel.py", r"C:\a\auxiliador\painel.py")
      and X.eh_painel("pythonw painel.py", r"C:\a\auxiliador\painel.py"), "externo: eh_painel confere o caminho completo")
# linha de comando de verdade, com o script no modo --uma-vez --simular (nunca mata nem abre)
import subprocess
bat.write_text(json.dumps({"t": time.time(), "pid": 999999, "ui_ok": True, "vigia_ativo": True, "saida_limpa": False}), encoding="utf-8")
r = subprocess.run([sys.executable, str(RAIZ / "vigia_externo.py"), "--uma-vez", "--simular", "--batimento", str(bat),
                    "--config", str(conf), "--painel", str(tmp / "painel.py")], capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=60)
check(r.returncode == 0 and "resultado:" in r.stdout, "externo: --uma-vez --simular com batimento falso (nunca mata nem abre)")

# ---------------------------------------------------------------- fome só com leitura válida
L = types.SimpleNamespace
check(V.precisa_comer(L(dentro=True, fome=True, fed_tem=False, fed_min=None)) is False, "fome: leitor sem fed_lido/fome_lida = 'não li', não conta")
check(V.precisa_comer(L(dentro=True, fome=True, fome_lida=True, fed_tem=True, fed_min=20)) is True, "fome: ícone lido e presente conta")
check(V.precisa_comer(L(dentro=True, fome=False, fed_lido=True, fed_tem=False, fed_min=None)) is True, "fome: Fed lido e ausente conta")
check(V.precisa_comer(L(dentro=False, fome=True, fome_lida=True, fed_tem=False, fed_min=None)) is False, "fome: fora do jogo não conta")

# ---------------------------------------------------------------- exp: uma amostra por função
vt = V.Vigia(ctx2)
vt.ctrl = V.Controle(4)
vt.t_gravar = 0
lx = lambda e: types.SimpleNamespace(dentro=True, exp=e, mana_frac=None, spear_presente=None, spear_cargas=None)
r = []
for t, e in ((0, 5000), (60, 5000), (700, 5000)):
    r.append((vt._parado_treino("ataque", lx(e), t), vt._parado_treino("cavebot", lx(e), t)))
check(r[0] == (False, False), "exp: 1ª leitura não é parada para nenhuma das duas")
check(r[1] == (False, False) or r[1][0] == r[1][1], "exp: ataque e cavebot veem a mesma amostra do mesmo jeito")
check(r[2] == (True, True), "exp: parada há mais de 10 min nas duas")
vt._zerar_janelas()
check(vt.exp["ataque"].ultimo is None and vt.exp["cavebot"].ultimo is None, "exp: _zerar_janelas recria as duas amostras")

# ---------------------------------------------------------------- batimento nunca no logs\ real sob teste
import os
check(os.environ.get("AUXILIADOR_TESTE") != "1" or "logs" not in str(V.arquivo_padrao()).replace(str(RAIZ), ""),
      "batimento: sob AUXILIADOR_TESTE o caminho padrão não é o logs\\ real")

# ---------------------------------------------------------------- config e registro
for k in ("vigia_comida", "vigia_treino", "vigia_queda", "vigia_travado", "vigia_corrigir", "vigia_manter_reconectar",
          "vigia_religar_funcoes"):
    check(cfg[k] is True, f"config: {k} começa ligado")
check(cfg["vigia_reabrir_painel"] is False, "config: vigia_reabrir_painel começa desligado")
check(not any(k.startswith("notif") for k in C.ESQUEMA), "config: nenhuma chave de notificação")
cfg.definir("vigia_travado_s", 5); check(cfg["vigia_travado_s"] == 30, "config: vigia_travado_s respeita o mínimo")
from app.funcoes import FUNCOES
check(FUNCOES[-1].chave == "vigia" and V.Vigia.aba == "ferramentas", "registro: Vigia no fim de FUNCOES, aba ferramentas")
chaves = {i for linha in V.Vigia.ajustes for i in linha if i in C.ESQUEMA}
check(chaves == {k for k in C.ESQUEMA if k.startswith("vigia_")},
      "registro: o cartão mostra todas as chaves vigia_*")
sys.exit(0 if ok else 1)
