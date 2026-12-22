"""Vigia: fica de olho no helper e no personagem e resolve sozinho o que der para ele voltar a treinar.

Sem notificação (decisão do usuário): o Vigia só escreve no registro do painel e dá bip local
(`tela.bip()`) quando precisa de você. Nada de rede, celular, URL ou senha.

O que ele olha (só o que o código já lê da tela, mais o estado das próprias funções):
- Comida: com fome / Fed zerado por `vigia_fome_s` e a Comida desligada, em pausa ou falhando.
- Treino: função de treino ligada e parada por `vigia_treino_min` (spear com as mesmas cargas, mana cheia
  parada no Magic Level/Conjurar, exp parada no Auto-ataque/Cavebot).
- Queda: client fechado ou Inventory sumido por `vigia_queda_s`. Mantém o Reconectar ligado.
- Travamento: função ligada sem sinal de vida (`Funcao.ultimo_passo`) por `vigia_travado_s`, função que
  caiu por erro, e o próprio painel (ping na fila de eventos que ninguém tira).

O que ele faz: religar/reiniciar função (pela fila do painel: evento ("ligar", chave, motivo)).
NUNCA aperta tecla, nunca clica, nunca fecha o jogo, nunca religa Cavebot/Kite/Gravar rota/Ciclo offline.

Limites anti-loop (valem para toda correção):
- no máximo `vigia_max_correcoes_hora` correções por hora no total e 2 por função (LimiteCorrecoes);
- tempo mínimo entre duas correções da mesma função (Silencio) e entre dois avisos iguais (30 min);
- bip no máximo 1 por tipo de caso a cada 10 min;
- só religa por erro "de verdade" (ERRO repetido). Parada com mensagem (sem comida, limite de segurança,
  sem spear...) é decisão da função: o Vigia só registra e dá bip, não fura a trava;
- função travada: desliga, espera até 10 s a thread morrer e só então religa (nunca duas cópias);
- nada durante a pausa; ao voltar dela (ou do PC dormindo) as contagens recomeçam do zero.

As decisões ficam em funções puras (JanelaTempo, LimiteCorrecoes, decidir_*), testadas sem jogo em
ferramentas\\teste_vigia.py. O painel só trava de verdade o que roda na thread da janela: o ping do Vigia
volta como evento ("vigia_ping", t) que o painel ignora; se ele ficar parado na fila, o painel travou.
O arquivo logs\\vigia_batimento.json é lido pelo vigia_externo.py (Fase 2, desligado por padrão).
"""
import atexit
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .. import config as _config
from .. import tela
from .base import Funcao

log_arquivo = logging.getLogger("helper")

HORA = 3600.0
AVISO_REPETE = 1800.0        # s: o mesmo aviso não se repete antes disso
BIP_REPETE = 600.0           # s: no máximo 1 bip por tipo de caso nesse tempo
ESPERA_RELIGAR_COMIDA = 900.0
ESPERA_REINICIO_TREINO = 1800.0
ESPERA_CORRECAO = 600.0      # s mínimos entre duas correções da mesma função (travada/erro)
PING_S = 15.0                # a cada quanto manda o ping ao painel
EXP_LER_S = 30.0             # a cada quanto lê a exp (OCR é o mais caro)
CLIENT_TRAVADO_S = 90.0      # client com janela mas sem imagem por esse tempo
MORRER_S = 10.0              # espera a thread de uma função travada morrer antes de religar
MANA_CHEIA = 0.97
GRAVAR_LIGADAS_S = 60.0
BATIMENTO = "vigia_batimento.json"

TREINO = ("spear", "magia", "conjurar", "ataque", "cavebot")
TREINO_REINICIA = ("spear", "magia", "conjurar", "ataque")   # cavebot só avisa (anda sozinho)
# Reconectar entra aqui: reiniciá-lo zeraria o limite de reconexões por hora dele
NAO_RELIGAR = frozenset({"cavebot", "kite", "rota_gravar", "offline", "vigia", "reconectar"})
CASOS_BIP = ("comida", "treino", "queda", "travado", "painel")
VOLTOU_MIN_S = 45.0          # passo com mais que isso (PC dormiu) = recomeça as contagens


# ---------------------------------------------------------------- peças puras
@dataclass
class Acao:
    """Uma decisão do Vigia. tipo: "registrar" | "ligar" | "reiniciar" | "bip"."""
    tipo: str
    chave: str = ""          # função alvo ("ligar"/"reiniciar")
    titulo: str = ""         # assunto curto
    texto: str = ""          # frase para o registro
    chave_aviso: str = ""    # identifica o aviso/caso (para não repetir e limitar o bip)
    nivel: str = "aviso"     # nível do registro: info | ok | aviso | erro
    espera: float = AVISO_REPETE   # só para "registrar": s mínimos até repetir o mesmo aviso


class JanelaTempo:
    """True quando `ativo` ficou verdadeiro sem parar por `limite` segundos."""

    def __init__(self, limite):
        self.limite = limite
        self.desde = None

    def atualizar(self, ativo, agora):
        if not ativo:
            self.desde = None
            return False
        if self.desde is None:
            self.desde = agora
        return agora - self.desde >= self.limite

    def zerar(self):
        self.desde = None


class LimiteCorrecoes:
    """Quantas correções automáticas por hora: no total e por função (janela móvel)."""

    def __init__(self, max_total=4, max_por_funcao=2, janela=HORA):
        self.max_total = max_total
        self.max_por_funcao = max_por_funcao
        self.janela = janela
        self.horas = []          # [(hora, chave)]

    def _podar(self, agora):
        self.horas = [(t, c) for t, c in self.horas if agora - t < self.janela]

    def pode(self, chave, agora):
        self._podar(agora)
        return (len(self.horas) < self.max_total
                and sum(1 for _, c in self.horas if c == chave) < self.max_por_funcao)

    def registrar(self, chave, agora):
        self._podar(agora)
        self.horas.append((agora, chave))

    def na_ultima_hora(self, agora):
        self._podar(agora)
        return len(self.horas)


class Silencio:
    """Tempo mínimo entre duas coisas iguais (aviso, bip, correção)."""

    def __init__(self):
        self.t = {}

    def livre(self, chave, espera, agora):
        t = self.t.get(chave)
        return t is None or agora - t >= espera

    def marcar(self, chave, agora):
        self.t[chave] = agora


class Controle:
    """Tudo que limita as correções: liga/desliga, limite por hora e intervalo entre correções."""

    def __init__(self, max_total=4, max_por_funcao=2):
        self.limite = LimiteCorrecoes(max_total, max_por_funcao)
        self.silencio = Silencio()
        self.corrigir = True

    def motivo_nao(self, chave, espera, agora):
        """Por que NÃO dá para corrigir `chave` agora ("" = dá)."""
        if not self.corrigir:
            return "a correção automática está desligada"
        if not self.limite.pode(chave, agora):
            return "já corrigi o máximo desta hora"
        if not self.silencio.livre(("corrigir", chave), espera, agora):
            return "já corrigi há pouco"
        return ""

    def feito(self, chave, agora):
        self.limite.registrar(chave, agora)
        self.silencio.marcar(("corrigir", chave), agora)


@dataclass
class SinaisFuncao:
    """O que o Vigia sabe de uma função, num instante."""
    chave: str
    nome: str = ""
    ligada: bool = False
    parou_por: object = None     # None | "usuario" | "erro" | "ok"
    motivo: str = ""
    nunca: bool = False          # nunca foi ligada nesta abertura do painel
    idade: float = 0.0           # s sem sinal de vida (Funcao.ultimo_passo)
    esperada: bool = False       # estava ligada e ninguém desligou de propósito
    pausa: bool = False          # Comida: em pausa (backoff)
    ciclos_falhos: int = 0       # Comida: pausas seguidas sem comer
    parado: bool = False         # treino parado há tempo suficiente
    episodio: object = None      # identifica esta parada (Funcao.inicio): o bip é 1 por episódio


@dataclass
class SinaisQueda:
    dentro: object = None            # True/False/None (sem imagem)
    caiu: bool = False               # fora do jogo há `vigia_queda_s`
    como: str = ""                   # "o client fechou" / "o Inventory sumiu"
    tela_login: bool = False
    client_travado: bool = False
    reconexoes_novas: int = 0        # Reconectar reconectou desde a última olhada
    manter: bool = True              # vigia_manter_reconectar
    offline_ligado: bool = False
    reconectar: object = None        # SinaisFuncao ou None


def _registrar(caso, texto, nivel="aviso", espera=AVISO_REPETE, chave_aviso=None):
    return Acao("registrar", "", caso, texto, chave_aviso or caso, nivel, espera)


def _bip(caso, episodio=""):
    """Bip: no máximo 1 por episódio de parada (`episodio`) e 1 por caso a cada 10 min."""
    return Acao("bip", str(episodio or ""), caso, "", caso)


def eh_erro_repetido(motivo):
    """Só "ERRO repetido" (exceção inesperada) vale religar. Parada com mensagem (limite de segurança,
    sem comida, sem spear, tentativas seguidas...) é a função se protegendo: não se fura."""
    return str(motivo or "").startswith("ERRO repetido")


def cargas_paradas(anterior, atual):
    """True se as cargas da spear na mão são as mesmas da olhada anterior (spear gasta = muda)."""
    return anterior is not None and atual is not None and anterior == atual


def mana_cheia(frac, limiar=MANA_CHEIA):
    return frac is not None and frac >= limiar


class AmostraExp:
    """Exp lida de tempos em tempos. None/False (não achei/não li) são ignorados, mantêm o estado."""

    def __init__(self):
        self.ultimo = None
        self.ativo = False

    def receber(self, exp):
        """-> (parada, mudou)."""
        if isinstance(exp, bool) or not isinstance(exp, int):
            return self.ativo, False
        mudou = self.ultimo is not None and exp != self.ultimo
        self.ativo = self.ultimo is not None and exp == self.ultimo
        self.ultimo = exp
        return self.ativo, mudou


def precisa_comer(l):
    """Fome só conta se a leitura foi válida: o leitor marca `fome_lida`/`fed_lido`; sem esses campos
    (ou False) é "não li" e não conta."""
    if l is None or l.dentro is not True:
        return False
    fome = getattr(l, "fome_lida", False) and l.fome
    fed = getattr(l, "fed_lido", False) and (not l.fed_tem or (l.fed_min is not None and l.fed_min <= 0))
    return bool(fome or fed)


def painel_travado(pings, agora, limite):
    """`pings`: horas (monotonic) dos pings que continuam na fila sem o painel tirar. Travado se o mais
    velho está esperando há mais que `limite` s."""
    return bool(pings) and agora - min(pings) > limite


def decidir_comida(precisa, f, ctrl, agora, religar_funcoes=True):
    """`precisa`: já ficou `vigia_fome_s` com fome/Fed zerado. `f`: SinaisFuncao da Comida (ou None)."""
    if not precisa or f is None:
        return []
    if f.ligada:
        if f.pausa or f.ciclos_falhos > 0:
            return [_registrar("comida:pausa", "estou com fome e a Comida não está conseguindo comer: "
                               "confira a Backpack, a comida e a mana", "aviso"),
                    _bip("comida", f.episodio)]
        return []
    if f.parou_por == "erro":
        if eh_erro_repetido(f.motivo) and religar_funcoes and f.esperada:
            razao = ctrl.motivo_nao("comida", ESPERA_RELIGAR_COMIDA, agora)
            if not razao:
                return [Acao("ligar", "comida", "comida", "a Comida caiu por erro: religando", "comida:religar")]
            return [_registrar("comida:limite", f"a Comida caiu por erro e não a religuei ({razao})", "erro"),
                    _bip("comida", f.episodio)]
        return [_registrar("comida:parou", f"estou com fome e a Comida parou ({f.motivo or 'sem motivo'}): "
                           "confira a Backpack e a mana. Não furo a trava dela.", "erro"),
                _bip("comida", f.episodio)]
    if f.parou_por is None and f.nunca and religar_funcoes:
        razao = ctrl.motivo_nao("comida", ESPERA_RELIGAR_COMIDA, agora)
        if not razao:
            return [Acao("ligar", "comida", "comida", "estou com fome e a Comida nunca foi ligada: ligando",
                         "comida:ligar")]
        return [_registrar("comida:limite", f"estou com fome e a Comida está desligada ({razao})", "aviso"),
                _bip("comida", f.episodio)]
    return [_registrar("comida:desligada", "estou com fome e a Comida está desligada: ligue a Comida", "aviso"),
            _bip("comida", f.episodio)]


def decidir_treino(lista, ctrl, agora, religar_funcoes=True):
    """`lista`: SinaisFuncao das funções de treino (com .parado). Devolve as ações."""
    acoes = []
    for f in lista:
        if f.chave in NAO_RELIGAR and f.chave != "cavebot":
            continue
        if not f.ligada:
            if f.parou_por == "erro" and f.chave in TREINO_REINICIA:
                if eh_erro_repetido(f.motivo) and religar_funcoes and f.esperada:
                    razao = ctrl.motivo_nao(f.chave, ESPERA_CORRECAO, agora)
                    if not razao:
                        acoes.append(Acao("ligar", f.chave, f.chave, f"{f.nome} caiu por erro: religando",
                                          f"{f.chave}:religar"))
                        continue
                    acoes.append(_registrar(f"{f.chave}:limite", f"{f.nome} caiu por erro e não a religuei ({razao})",
                                            "erro"))
                else:
                    acoes.append(_registrar(f"{f.chave}:parou", f"{f.nome} parou ({f.motivo or 'sem motivo'}): "
                                            "preciso de você. Não furo a trava dela.", "erro"))
                acoes.append(_bip("treino", f"{f.chave}:{f.episodio}"))
            continue
        if not f.parado:
            continue
        if f.chave in TREINO_REINICIA and religar_funcoes and f.esperada:
            razao = ctrl.motivo_nao(f.chave, ESPERA_REINICIO_TREINO, agora)
            if not razao:
                acoes.append(Acao("reiniciar", f.chave, f.chave,
                                  f"{f.nome} ligada mas sem treinar: reiniciando", f"{f.chave}:reiniciar"))
                continue
            acoes.append(_registrar(f"{f.chave}:parado", f"{f.nome} ligada mas sem treinar e não a reiniciei ({razao}): "
                                    "confira o personagem", "aviso"))
        else:
            acoes.append(_registrar(f"{f.chave}:parado", f"{f.nome} ligada mas sem treinar: confira o personagem",
                                    "aviso"))
        if f.chave == "cavebot":
            acoes.append(_bip("treino", f"{f.chave}:{f.episodio}"))
    return acoes


def decidir_queda(s, ctrl, agora):
    """`s`: SinaisQueda."""
    acoes = []
    r = s.reconectar
    if s.reconexoes_novas > 0:
        acoes.append(_registrar(f"queda:voltei:{agora:.0f}", "voltei: o Reconectar reconectou o personagem",
                                "ok", espera=0.0))
    if s.offline_ligado:
        return acoes
    if r is not None and r.parou_por == "erro" and not r.ligada:
        acoes.append(_registrar("queda:reconectar_parou",
                                f"o Reconectar parou ({r.motivo or 'sem motivo'}): preciso de você", "erro"))
        acoes.append(_bip("queda", f"reconectar:{r.episodio}"))
    if (s.manter and s.dentro is True and r is not None and not r.ligada
            and r.parou_por is None and r.nunca):
        razao = ctrl.motivo_nao("reconectar", ESPERA_RELIGAR_COMIDA, agora)
        if not razao:
            acoes.append(Acao("ligar", "reconectar", "queda",
                              "ligando o Reconectar para cuidar das quedas", "queda:manter"))
        elif "há pouco" not in razao:   # "há pouco" = o pedido de ligar ainda está na fila do painel
            acoes.append(_registrar("queda:manter_limite", f"não liguei o Reconectar ({razao})", "aviso"))
    if s.caiu:
        extra = " (vi a tela de login)" if s.tela_login else ""
        if r is None:
            acoes.append(_registrar("queda:sem_reconectar", f"o personagem caiu ({s.como}){extra} e não há "
                                    "Reconectar: preciso de você", "erro"))
            acoes.append(_bip("queda", "caida"))
        elif r.ligada:
            acoes.append(_registrar("queda:cuidando", f"o personagem caiu ({s.como}){extra}: o Reconectar está "
                                    "tentando voltar", "aviso"))
        elif r.parou_por != "erro":
            acoes.append(_registrar("queda:reconectar_off", f"o personagem caiu ({s.como}){extra} e o Reconectar "
                                    "está desligado: preciso de você", "erro"))
            acoes.append(_bip("queda", "caida"))
    if s.client_travado:
        acoes.append(_registrar("queda:client_travado", "o client do jogo parece travado (janela sem imagem). "
                                "Só registro: não fecho o jogo.", "erro"))
    return acoes


def decidir_travado(funcs, pausado, travado_s, ctrl, agora, religar_funcoes=True):
    """Função ligada sem sinal de vida há mais de `travado_s` (fora da pausa) = reiniciar; função que
    caiu por erro e estava na lista esperada = religar. Cavebot/Kite/Gravar rota/Ciclo offline nunca
    são religados: só registra e dá bip."""
    if pausado:
        return []
    acoes = []
    for f in funcs:
        if f.chave == "vigia":
            continue
        if f.ligada:
            if f.idade <= travado_s:
                continue
            if f.chave in NAO_RELIGAR or not religar_funcoes:
                acoes.append(_registrar(f"{f.chave}:travada", f"{f.nome} parece travada (sem sinal de vida há "
                                        f"{int(f.idade)} s): confira", "erro"))
                acoes.append(_bip("travado", f"{f.chave}:{f.episodio}"))
                continue
            razao = ctrl.motivo_nao(f.chave, ESPERA_CORRECAO, agora)
            if not razao:
                acoes.append(Acao("reiniciar", f.chave, f.chave, f"{f.nome} travada há {int(f.idade)} s: "
                                  "reiniciando", f"{f.chave}:travada"))
            else:
                acoes.append(_registrar(f"{f.chave}:travada", f"{f.nome} parece travada e não a reiniciei "
                                        f"({razao}): confira", "erro"))
                acoes.append(_bip("travado", f"{f.chave}:{f.episodio}"))
        elif f.parou_por == "erro" and f.esperada and f.chave not in NAO_RELIGAR:
            if eh_erro_repetido(f.motivo) and religar_funcoes:
                razao = ctrl.motivo_nao(f.chave, ESPERA_CORRECAO, agora)
                if not razao:
                    acoes.append(Acao("ligar", f.chave, f.chave, f"{f.nome} caiu por erro: religando",
                                      f"{f.chave}:religar"))
                    continue
                acoes.append(_registrar(f"{f.chave}:limite", f"{f.nome} caiu por erro e não a religuei ({razao})",
                                        "erro"))
            else:
                acoes.append(_registrar(f"{f.chave}:parou", f"{f.nome} parou ({f.motivo or 'sem motivo'}): "
                                        "preciso de você", "erro"))
            acoes.append(_bip("travado", f"{f.chave}:{f.episodio}"))
    return acoes


def decidir_painel(travado, reabrir):
    """Painel (janela) travado: sem o vigia_externo ativo só dá para registrar e dar bip."""
    if not travado:
        return []
    if reabrir:
        return [_registrar("painel:travado", "o painel parece travado: o vigia_externo (se estiver rodando) "
                           "vai reabri-lo", "erro"), _bip("painel", "p")]
    return [_registrar("painel:travado", "o painel parece travado (a janela não responde): feche e abra de novo "
                       "o Auxiliador", "erro"), _bip("painel", "p")]


def arquivo_padrao():
    """logs\\vigia_batimento.json. Sob o runner de testes (AUXILIADOR_TESTE) vai para a pasta temporária,
    para nenhum teste sujar o logs\\ de verdade."""
    if os.environ.get("AUXILIADOR_TESTE"):
        return Path(tempfile.gettempdir()) / "auxiliador_teste_vigia" / BATIMENTO
    return _config.LOGS / BATIMENTO


def escrever_batimento(ctx, ligadas, ui_ok, ativo=True, limpa=False, arquivo=None):
    """Grava logs\\vigia_batimento.json (lido pelo vigia_externo.py): hora, pid, se a janela responde, se a
    saída foi limpa e as funções ligadas. Escrita atômica; devolve False (e registra) se falhar."""
    arquivo = Path(arquivo) if arquivo else arquivo_padrao()
    try:
        janela = ctx.cfg["janela"]
    except Exception:
        janela = ""
    dados = {"t": time.time(), "pid": os.getpid(), "ui_ok": bool(ui_ok), "vigia_ativo": bool(ativo),
             "saida_limpa": bool(limpa), "ligadas": sorted(ligadas), "janela": janela}
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".json.tmp")
        tmp.write_bytes(json.dumps(dados, ensure_ascii=False, indent=1).encode("utf-8"))
        os.replace(tmp, arquivo)
        return True
    except OSError as e:
        log_arquivo.warning("[Vigia] não consegui gravar %s: %s", arquivo.name, e)
        return False


_saida = {"registrado": False}


def _marcar_saida_limpa(ctx, arquivo=None):
    """Chamado ao sair do Python normalmente (painel fechado): o vigia_externo não reabre."""
    try:
        escrever_batimento(ctx, [], True, ativo=False, limpa=True, arquivo=arquivo)
    except Exception as e:  # saindo: só deixa no arquivo de registro
        log_arquivo.warning("[Vigia] saída limpa: %s", e)


# ---------------------------------------------------------------- função do painel
class Vigia(Funcao):
    chave = "vigia"
    nome = "Vigia"
    aba = "ferramentas"
    religar_ao_abrir = True
    conflitos = ()
    descricao = ("Fica de olho no helper e no personagem: fome sem comer, treino parado, queda, função "
                 "travada ou caída. Resolve sozinho o que der (religa funções) e avisa no registro, com bip, "
                 "quando precisa de você.")
    ajustes = [
        ["Vigiar:", "vigia_queda", "queda  ·", "vigia_comida", "comida  ·", "vigia_treino", "treino  ·",
         "vigia_travado", "travamento"],
        ["Sem comer", "vigia_fome_s", "s  ·  sem treinar", "vigia_treino_min", "min  ·  caiu após",
         "vigia_queda_s", "s"],
        ["Tentar corrigir", "vigia_corrigir", "(no máximo", "vigia_max_correcoes_hora", "por hora)"],
        ["Manter o Reconectar ligado", "vigia_manter_reconectar", "·  religar funções que caírem",
         "vigia_religar_funcoes"],
        ["Painel/função travada há", "vigia_travado_s", "s  ·  reabrir o painel se cair",
         "vigia_reabrir_painel"],
        ["Olhar a cada", "vigia_intervalo", "s"],
        ["~Não aperta tecla nem clica: só religa funções e mantém o Reconectar ligado."],
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        # estado que sobrevive a desligar/ligar o Vigia (os limites valem por hora, não por ligada)
        c = self.cfg
        self.ctrl = Controle(int(c["vigia_max_correcoes_hora"]))
        self.esperadas = set()
        self.reiniciando = {}
        self.ultimo_aviso = ""
        self.painel_ok = True
        self.n_hora = 0
        self.arquivo_bat = None      # None = logs\\vigia_batimento.json (testes passam outro)
        self.bipados = set()         # (caso, episódio) que já tiveram bip: 1 bip por parada
        self.estava_pausado = False
        self.t_bat = 0.0
        self.ligadas_bat = []
        self._iniciar_estado()

    def _iniciar_estado(self):
        self.j_fome = JanelaTempo(int(self.cfg["vigia_fome_s"]))
        self.j_treino = {k: JanelaTempo(int(self.cfg["vigia_treino_min"]) * 60) for k in TREINO}
        self.j_queda = JanelaTempo(int(self.cfg["vigia_queda_s"]))
        self.j_sumiu = JanelaTempo(int(self.cfg["vigia_queda_s"]))
        self.j_cliente = JanelaTempo(CLIENT_TRAVADO_S)
        self.exp = {"ataque": AmostraExp(), "cavebot": AmostraExp()}   # uma por função
        self.ult_cargas = None
        self.t_exp = 0.0
        self.ja_dentro = False
        self.t_passo = 0.0
        self.t_fim_pausa = 0.0
        self.t_ping = 0.0
        self.t_gravar = 0.0
        self.ultimo_gravado = None
        self.reconexoes_vistas = None
        self.erro_leitura = None

    def preparar(self):
        from ..leitor_vigia import LeitorVigia
        self.leitor = LeitorVigia()
        self._iniciar_estado()
        if not _saida["registrado"]:
            _saida["registrado"] = True
            atexit.register(_marcar_saida_limpa, self.ctx, self.arquivo_bat)
        self.log("vigiando", "ok")

    def encerrar(self):
        try:
            escrever_batimento(self.ctx, [], True, ativo=False, arquivo=self.arquivo_bat)
        except Exception as e:
            log_arquivo.warning("[Vigia] encerrar: %s", e)

    def detalhes(self):
        linhas = [f"correções na última hora: {self.n_hora} de {self.ctrl.limite.max_total}",
                  "painel: " + ("responde" if self.painel_ok else "TRAVADO")]
        if self.ultimo_aviso:
            linhas.append("último aviso: " + self.ultimo_aviso)
        return linhas

    # ----- ajudas -----
    def _zerar_janelas(self):
        for j in (self.j_fome, self.j_queda, self.j_sumiu, self.j_cliente, *self.j_treino.values()):
            j.zerar()
        self.ult_cargas = None
        self.exp = {"ataque": AmostraExp(), "cavebot": AmostraExp()}

    def _sinais(self, f, agora):
        pausa_ate = getattr(f, "pausa_ate", 0.0)
        return SinaisFuncao(
            chave=f.chave, nome=f.nome, ligada=f.ligada, parou_por=f.parou_por, motivo=f.ultimo_motivo or "",
            nunca=f.inicio is None, idade=max(0.0, agora - max(f.ultimo_passo, self.t_fim_pausa)),
            esperada=f.chave in self.esperadas, pausa=bool(pausa_ate and pausa_ate > agora),
            ciclos_falhos=int(getattr(f, "ciclos_falhos", 0) or 0), episodio=f.inicio)

    def _atualizar_esperadas(self, agora):
        for f in list(self.ctx.funcoes.values()):
            if f.chave in NAO_RELIGAR:
                continue
            if f.ligada:
                self.esperadas.add(f.chave)
                self.reiniciando.pop(f.chave, None)
            elif f.chave in self.reiniciando:
                if agora > self.reiniciando[f.chave]:
                    del self.reiniciando[f.chave]
            elif f.parou_por in ("usuario", "ok"):
                self.esperadas.discard(f.chave)

    def _ping(self, agora):
        """Manda o ping ao painel e diz se ele travou (um ping nosso parado na fila há muito tempo)."""
        fila = self.ctx.fila
        try:
            pendentes = [ev[1] for ev in list(fila.queue) if ev and ev[0] == "vigia_ping"]
        except (AttributeError, RuntimeError):
            return False  # fila sem .queue (teste) ou mudou durante a cópia: não conclui nada
        limite = float(self.cfg["vigia_travado_s"])
        if not pendentes and agora - self.t_ping >= PING_S:
            self.t_ping = agora
            fila.put(("vigia_ping", agora))
        return painel_travado(pendentes, agora, limite)

    def _parado_treino(self, chave, l, agora):
        """Atualiza a janela de `chave` e diz se o treino dela está parado há tempo suficiente."""
        j = self.j_treino[chave]
        j.limite = int(self.cfg["vigia_treino_min"]) * 60
        if l is None or l.dentro is not True:
            j.zerar()
            return False
        if chave == "spear":
            if l.spear_presente and l.spear_cargas is not None:
                ativo = cargas_paradas(self.ult_cargas, l.spear_cargas)
                self.ult_cargas = l.spear_cargas
            else:
                ativo, self.ult_cargas = False, None
            return j.atualizar(ativo, agora)
        if chave in ("magia", "conjurar"):
            return j.atualizar(mana_cheia(l.mana_frac), agora)
        # ataque / cavebot: exp parada (a leitura vem a cada EXP_LER_S; entre elas vale a última)
        ativo, mudou = self.exp[chave].receber(l.exp)
        if mudou:
            j.zerar()
        return j.atualizar(ativo, agora)

    # ----- laço -----
    def _laco(self):
        """Como o de Funcao, mas durante a pausa continua dando sinal de vida: batimento e ping do painel
        (senão o vigia_externo acharia que o painel parou)."""
        while not self.parar.is_set():
            agora = time.monotonic()
            self.ultimo_passo = agora
            if self.ctx.pausado.is_set():
                self.status("pausado", "aviso")
                self.estava_pausado = True
                self.t_fim_pausa = agora
                if agora - self.t_bat >= 5.0:
                    if self.cfg["vigia_travado"]:
                        self.painel_ok = not self._ping(agora)
                    self._bater(agora)
                self.parar.wait(0.4)
                continue
            espera = self.passo()
            if espera is None:
                espera = 1.0
            if espera > 0:
                self.esperar(self.h.tempo(espera) + self.h.distracao())

    def _bater(self, agora):
        self.t_bat = agora
        escrever_batimento(self.ctx, self.ligadas_bat, self.painel_ok, arquivo=self.arquivo_bat)

    def passo(self):
        c = self.cfg
        agora = time.monotonic()
        espera = float(c["vigia_intervalo"])
        # voltou da pausa (o laço marca) ou o PC dormiu (passo muito atrasado): recomeça as contagens
        atraso = max(VOLTOU_MIN_S, 3 * espera + float(c["distracao_max"]))
        if self.estava_pausado or (self.t_passo and agora - self.t_passo > atraso):
            self.estava_pausado = False
            self.t_fim_pausa = agora
            self._zerar_janelas()
        self.t_passo = agora
        funcs = self.ctx.funcoes
        self.ctrl.corrigir = bool(c["vigia_corrigir"])
        self.ctrl.limite.max_total = int(c["vigia_max_correcoes_hora"])
        religar = bool(c["vigia_religar_funcoes"])
        travado_s = float(c["vigia_travado_s"])
        self._atualizar_esperadas(agora)
        offline = funcs.get("offline")
        offline_on = offline is not None and offline.ligada

        # leitura da tela (uma vez por passo)
        estado = self.jogo.estado()
        quer_tela = (c["vigia_comida"] or c["vigia_treino"] or c["vigia_queda"]) and not offline_on
        l, img = None, None
        if quer_tela and estado == "ok":
            img = self.jogo.capturar()
            if img is not None:
                com_exp = (bool(c["vigia_treino"]) and agora - self.t_exp >= EXP_LER_S
                           and any((funcs.get(k) is not None and funcs[k].ligada) for k in ("ataque", "cavebot")))
                if com_exp:
                    self.t_exp = agora
                try:
                    l = self.leitor.ler(img, com_exp=com_exp)
                except Exception as e:
                    if str(e) != self.erro_leitura:
                        self.erro_leitura = str(e)
                        self.log(f"não consegui ler a tela ({e})", "aviso")
                        log_arquivo.warning("[Vigia] leitura: %s", e)
        if l is not None and l.dentro is True:
            self.ja_dentro = True

        acoes = []
        # --- comida
        if c["vigia_comida"] and not offline_on:
            self.j_fome.limite = int(c["vigia_fome_s"])
            hambre = precisa_comer(l)
            precisa = self.j_fome.atualizar(bool(hambre), agora)
            cm = funcs.get("comida")
            acoes += decidir_comida(precisa, self._sinais(cm, agora) if cm is not None else None,
                                    self.ctrl, agora, religar)
        else:
            self.j_fome.zerar()
        # --- treino
        if c["vigia_treino"] and not offline_on:
            lista = []
            for k in TREINO:
                f = funcs.get(k)
                if f is None:
                    continue
                s = self._sinais(f, agora)
                if f.ligada:
                    s.parado = bool(self._parado_treino(k, l, agora))
                else:
                    self.j_treino[k].zerar()
                lista.append(s)
            acoes += decidir_treino(lista, self.ctrl, agora, religar)
        else:
            for j in self.j_treino.values():
                j.zerar()
        # --- queda
        if c["vigia_queda"] and not offline_on:
            self.j_queda.limite = self.j_sumiu.limite = int(c["vigia_queda_s"])
            fechado = self.j_queda.atualizar(estado == "fechado" and self.ja_dentro, agora)
            sumiu = self.j_sumiu.atualizar(
                estado == "ok" and self.ja_dentro and l is not None and l.dentro is False, agora)
            sem_imagem = self.j_cliente.atualizar(estado == "ok" and img is None and quer_tela, agora)
            hung = False
            if estado == "ok":
                try:
                    hung = bool(self.leitor.travado(self.jogo))
                except Exception as e:
                    log_arquivo.warning("[Vigia] IsHungAppWindow: %s", e)
            rc = funcs.get("reconectar")
            novas = 0
            if rc is not None:
                n = int(rc.stats.get("reconexões", 0))
                if self.reconexoes_vistas is not None and n > self.reconexoes_vistas:
                    novas = n - self.reconexoes_vistas
                self.reconexoes_vistas = n
            sq = SinaisQueda(
                dentro=None if l is None else l.dentro, caiu=fechado or sumiu,
                como="o client fechou" if fechado else "o Inventory sumiu",
                tela_login=bool(l is not None and l.tela_login), client_travado=sem_imagem or hung,
                reconexoes_novas=novas, manter=bool(c["vigia_manter_reconectar"]),
                offline_ligado=offline_on, reconectar=self._sinais(rc, agora) if rc is not None else None)
            acoes += decidir_queda(sq, self.ctrl, agora)
        else:
            self.j_queda.zerar()
            self.j_sumiu.zerar()
            self.j_cliente.zerar()
        # --- travamento (funções) e painel
        if c["vigia_travado"]:
            sinais = [self._sinais(f, agora) for f in list(funcs.values()) if f.chave != "vigia"]
            acoes += decidir_travado(sinais, self.ctx.pausado.is_set(), travado_s, self.ctrl, agora, religar)
            self.painel_ok = not self._ping(agora)
            acoes += decidir_painel(not self.painel_ok, bool(c["vigia_reabrir_painel"]))
        else:
            self.painel_ok = True

        self._executar(acoes, agora)
        self.n_hora = self.ctrl.limite.na_ultima_hora(agora)
        ligadas = [f.chave for f in list(funcs.values()) if f.ligada]
        self.ligadas_bat = ligadas
        self._bater(agora)
        self._guardar_ligadas(ligadas, agora)
        self.status(f"vigiando  ·  {self.n_hora} correção(ões) na última hora"
                    + ("" if self.painel_ok else "  ·  painel travado?"), "ok" if self.painel_ok else "aviso")
        return espera

    def _guardar_ligadas(self, ligadas, agora):
        """Com `vigia_reabrir_painel` ligado, guarda em `painel_ligadas` o que está ligado: se o painel
        cair, o vigia_externo o reabre e ele religa isso. Não mexe se o painel deixou uma lista lá (ele a
        usa e zera ao abrir) nem em lista que não foi o Vigia que gravou."""
        if not self.cfg["vigia_reabrir_painel"] or agora - self.t_gravar < GRAVAR_LIGADAS_S:
            return
        self.t_gravar = agora
        if "painel_ligadas" not in _config.ESQUEMA:
            return
        funcs = self.ctx.funcoes
        lista = sorted(k for k in ligadas if getattr(funcs.get(k), "religar_ao_abrir", True))
        atual = self.cfg["painel_ligadas"]
        if lista == atual or not (not atual or atual == self.ultimo_gravado):
            return
        try:
            self.cfg.definir("painel_ligadas", lista)
            self.ultimo_gravado = lista
        except ValueError as e:
            log_arquivo.warning("[Vigia] painel_ligadas: %s", e)

    # ----- executar as decisões -----
    def _bipar(self, caso, episodio, agora):
        """1 bip por parada (episódio) e 1 por caso a cada 10 min; depois disso só o registro espaçado."""
        chave = (caso, episodio)
        if chave in self.bipados or not self.ctrl.silencio.livre(("bip", caso), BIP_REPETE, agora):
            return
        self.ctrl.silencio.marcar(("bip", caso), agora)
        self.bipados.add(chave)
        tela.bip()

    def _executar(self, acoes, agora):
        vistos = set()
        com_bip = {a.chave_aviso for a in acoes if a.tipo == "bip"}
        for caso in CASOS_BIP:      # o problema acabou: o próximo (nova parada) volta a dar bip
            if caso not in com_bip:
                self.bipados = {b for b in self.bipados if b[0] != caso}
        for a in acoes:
            ident = (a.tipo, a.chave or a.chave_aviso)
            if ident in vistos:
                continue
            vistos.add(ident)
            if a.tipo == "registrar":
                if self.ctrl.silencio.livre(("aviso", a.chave_aviso), a.espera, agora):
                    self.ctrl.silencio.marcar(("aviso", a.chave_aviso), agora)
                    self.ultimo_aviso = a.texto
                    self.log(a.texto, a.nivel)
                    log_arquivo.info("[Vigia] %s", a.texto)
            elif a.tipo == "bip":
                self._bipar(a.chave_aviso, a.chave, agora)
            elif a.tipo == "ligar":
                self._ligar(a, agora)
            elif a.tipo == "reiniciar":
                self._reiniciar(a, agora)

    def _conflito(self, f):
        return next((g for g in list(self.ctx.funcoes.values())
                     if g.ligada and g is not f and (g.chave in f.conflitos or f.chave in g.conflitos)), None)

    def _ligar(self, a, agora):
        f = self.ctx.funcoes.get(a.chave)
        if f is None or f.ligada:
            return
        if f.thread is not None and f.thread.is_alive():
            return      # ainda terminando de parar: tenta no próximo passo (nunca duas cópias)
        if agora < self.reiniciando.get(a.chave, 0.0):
            return      # o pedido de ligar já está na fila do painel
        g = self._conflito(f)
        if g is not None:
            if self.ctrl.silencio.livre(("conflito", a.chave), AVISO_REPETE, agora):
                self.ctrl.silencio.marcar(("conflito", a.chave), agora)
                self.log(f"não liguei {f.nome}: {g.nome} está ligado e as duas não funcionam juntas", "aviso")
            return
        f.manter_estado = True    # religada pelo Vigia: não zera contadores de segurança
        self.ctrl.feito(a.chave, agora)
        self.ultimo_aviso = a.texto
        self.log(a.texto, "aviso")
        log_arquivo.info("[Vigia] %s", a.texto)
        self.reiniciando[a.chave] = agora + 60.0
        # o painel liga pelo mesmo caminho do clique (checa conflitos e atualiza o cartão)
        self.ctx.fila.put(("ligar", a.chave, f"Vigia ({a.titulo})"))

    def _reiniciar(self, a, agora):
        f = self.ctx.funcoes.get(a.chave)
        if f is None or not f.ligada:
            return
        self.ctrl.feito(a.chave, agora)
        self.ultimo_aviso = a.texto
        self.log(a.texto, "aviso")
        log_arquivo.info("[Vigia] %s", a.texto)
        self.reiniciando[a.chave] = agora + 60.0 + MORRER_S
        f.manter_estado = True
        f.desligar()
        fim = time.monotonic() + MORRER_S
        while f.thread is not None and f.thread.is_alive() and time.monotonic() < fim:
            if not self.esperar(0.25):
                return
        if f.thread is not None and f.thread.is_alive():
            # religar com a thread velha viva deixaria duas cópias da função rodando
            self.log(f"{f.nome} não parou em {int(MORRER_S)} s: não a religuei (evita duas cópias). "
                     "Feche e abra o painel.", "erro")
            self._bipar("travado", f"{a.chave}:morrer", agora)
            self.reiniciando.pop(a.chave, None)
            return
        self.ctx.fila.put(("ligar", a.chave, f"Vigia ({a.titulo})"))


def testar(janela="Medivia"):
    """Lê o jogo uma vez e mostra o que o Vigia veria e decidiria, sem agir (sem tecla, sem clique)."""
    jogo = tela.JanelaJogo(janela)
    estado = jogo.estado()
    print(f"jogo: {estado}")
    try:
        from ..leitor_vigia import LeitorVigia
    except ImportError as e:
        print(f"leitor do Vigia indisponível: {e}")
        return
    img = jogo.capturar()
    if img is None:
        return
    leitor = LeitorVigia()
    l = leitor.ler(img, com_exp=True)
    print(l)
    print(f"cliente travado (IsHungAppWindow): {leitor.travado(jogo)}")
    fome = precisa_comer(l)
    print(f"precisa comer agora: {bool(fome)} (age só depois de vigia_fome_s seguidos)")
    print(f"mana cheia: {mana_cheia(l.mana_frac)}  ·  spear: presente={l.spear_presente} cargas={l.spear_cargas}")
    print(f"dentro do jogo: {l.dentro}  ·  tela de login: {l.tela_login}")
