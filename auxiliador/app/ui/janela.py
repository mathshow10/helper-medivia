"""Lógica do painel (Auxiliador): funções, ligar/desligar, campos, teclas globais, fila de eventos e
registro. A tela é montada em minimal.py (PainelMinimalista, o único visual desde 09/12; o visual
clássico de pedra foi removido)."""
import logging
import queue
import time
import traceback
from logging.handlers import RotatingFileHandler

import keyboard

from .. import perfis as P
from .. import sessao as S
from .. import tela
from ..config import LOGS
from ..funcoes import FUNCOES  # noqa: F401  (minimal.py usa J.FUNCOES)

# rótulos curtos dos campos do config (o texto longo vem do ESQUEMA e aparece como dica)
ROTULOS = {
    "reconectar_abrir_client": "abrir o client se fechar",
    "reconectar_parar_andar": "desligar Cavebot e Kite",
    "vigia_comida": "vigiar comida",
    "vigia_treino": "vigiar treino",
    "vigia_queda": "vigiar queda",
    "vigia_travado": "vigiar travamento",
    "vigia_fome_s": "sem comer (s)",
    "vigia_treino_min": "sem treinar (min)",
    "vigia_queda_s": "caiu após (s)",
    "vigia_corrigir": "tentar corrigir",
    "vigia_max_correcoes_hora": "correções por hora",
    "vigia_manter_reconectar": "manter Reconectar",
    "vigia_religar_funcoes": "religar funções",
    "vigia_intervalo": "olhar a cada (s)",
    "vigia_travado_s": "travado (s)",
    "vigia_reabrir_painel": "reabrir o painel",
    "janela": "janela do jogo",
    "tecla_pausa": "tecla de pausa",
    "variacao": "variação ±",
    "reacao_min": "reação mín (s)",
    "reacao_max": "reação máx (s)",
    "segurar_min": "segurar mín (s)",
    "segurar_max": "segurar máx (s)",
    "clique_desvio": "desvio clique (px)",
    "distracao_chance": "chance de pausa",
    "distracao_max": "pausa máx (s)",
    "tecla": "tecla",
    "limite_min": "limite mín",
    "limite_max": "limite máx",
    "intervalo": "intervalo (s)",
    "espera_apos_tecla": "espera após tecla (s)",
    "max_tentativas": "tentativas",
    "tecla_comida": "tecla",
    "comida_min": "sorteio até (min)",
    "comida_alvo": "alvo (min)",
    "comida_fome_min": "fome mín (s)",
    "comida_fome_max": "fome máx (s)",
    "comida_reserva": "mana que sobra (reserva)",
    "reserva_combate": "reserva de mana p/ combate",
    "magia_gatilho_min": "gasta a partir de (mín)",
    "magia_gatilho_max": "gasta a partir de (máx)",
    "mana_total": "mana máxima",
    "cura_mana_ligada": "usar poção de mana",
    "cura_magia_ligada": "usar magia de cura",
    "cura_pocao_ligada": "usar poção de vida",
    "cura_runa_ligada": "usar runa de cura",
    "cura_runa_troca_ligada": "runa no lugar da magia",
    "magia1_tecla": "magia 1: tecla",
    "magia1_mana": "magia 1: mana",
    "magia2_tecla": "magia 2: tecla",
    "magia2_mana": "magia 2: mana",
    "magia3_tecla": "magia 3: tecla",
    "magia3_mana": "magia 3: mana",
    "magia_intervalo_min": "entre magias mín (s)",
    "magia_intervalo_max": "entre magias máx (s)",
    "conjurar_tecla": "conjurar: tecla",
    "conjurar_mana": "conjurar: mana",
    "conjurar_cap_min": "parar abaixo de (cap)",
    "conjurar_reserva": "mana de reserva",
    "conjurar_intervalo_min": "entre conjuradas mín (s)",
    "conjurar_intervalo_max": "entre conjuradas máx (s)",
    "conjurar_depois_magia": "depois ligar Magic Level",
    "ataque_tecla_liga": "tecla do Auto-ataque",
    "ataque_modo": "atacar com",
    "ataque_meta": "meta de mortes",
    "ataque_mortos": "já contados",
    "ataque_lootear": "lootear",
    "ataque_loot_dist": "loot até (tiles)",
    "corpo_dist": "corpo até (tiles)",
    "corpo_andar": "andar até o corpo",
    "corpo_passo": "tempo por tile",
    "ataque_luta_max": "desistir após (s)",
    "ataque_task": "task",
}

LINHAS_GERAIS = [
    ["Nome da janela do jogo:", "janela"],
    ["~Só precisa mudar se o título da janela do jogo mudar."],
    ["Tecla pra pausar tudo:", "tecla_pausa"],
]
RITMOS = [("rapido", "Rápido"), ("normal", "Normal"), ("calmo", "Calmo")]
RITMO_TEXTO = {
    "rapido": "Reage quase na hora, com pouca variação.",
    "normal": "Reage como alguém prestando atenção, com tempos variados. Recomendado.",
    "calmo": "Demora mais, varia bastante e às vezes dá uma pausa no meio.",
}
LARGURA_CAMPO = {"janela": 14, "tecla_pausa": 8, "offline_exe": 24, "ataque_alvos": 26, "ataque_prioridade": 26,
                 "ataque_ignorar": 26, "area_nome": 20}
MAX_LINHAS_LOG = 400

# Abas do painel, na ordem em que aparecem.
ABAS = [
    ("treino", "Treino"),
    ("cacada", "Caçada"),
    ("cura", "Cura"),
    ("ataque", "Ataque"),
    ("ferramentas", "Ferramentas"),
]
# Em que aba fica cada função. Uma função nova pode dizer a sua com o atributo `aba`
# (ex.: aba = "cura"); sem isso, vale este mapa; sem nada, vai para Ferramentas.
ABA_DA_FUNCAO = {
    "spear": "treino",
    "magia": "treino",
    "offline": "treino",
    "flecha": "cacada",
    "pele": "cacada",
    "comida": "ferramentas",
}
# Texto mostrado numa aba que ainda não tem função.
ABA_VAZIA = {
    "cacada": "Funções de caçada (repor munição, loot, alvo) aparecem aqui.",
    "cura": "Funções de cura aparecem aqui.",
    "ataque": "Soltar magias de ataque e runas no alvo, com mana mínima e ordem de "
              "prioridade.",
    "treino": "Funções de treino aparecem aqui.",
    "ferramentas": "",
}


def aba_de(funcao):
    aba = getattr(funcao, "aba", None) or ABA_DA_FUNCAO.get(funcao.chave, "ferramentas")
    return aba if aba in dict(ABAS) else "ferramentas"

log_arquivo = logging.getLogger("helper")
NIVEL_LOG = {"erro": logging.ERROR, "aviso": logging.WARNING}


def arquivo_log():
    """painel.log de verdade, ou testes.log quando quem roda é um teste (09/12: os testes enchiam o
    painel.log com 'PAUSADO', 'perfil Boss 2 excluído', 'o jogo não abriu' e confundiam a leitura)."""
    import os
    import sys
    from pathlib import Path
    if os.environ.get("AUXILIADOR_TESTE") or Path(sys.argv[0] if sys.argv else "").name.startswith("teste_"):
        return "testes.log"
    return "painel.log"


def configurar_log_arquivo():
    LOGS.mkdir(exist_ok=True)
    if log_arquivo.handlers:
        return
    h = RotatingFileHandler(LOGS / arquivo_log(), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log_arquivo.addHandler(h)
    log_arquivo.setLevel(logging.INFO)


def versao_codigo():
    """Hora da última mudança em algum .py do app (para saber se o painel aberto ficou velho)."""
    from pathlib import Path
    pasta = Path(__file__).resolve().parent.parent
    try:
        return max(p.stat().st_mtime for p in pasta.rglob("*.py"))
    except (OSError, ValueError):
        return 0.0


def duracao(seg):
    seg = int(seg)
    h, m = divmod(seg // 60, 60)
    return f"{h}h{m:02d}" if h else (f"{m}m" if m else f"{seg}s")


class Painel:
    """Base do PainelMinimalista: tudo que não é montagem de tela. A subclasse cria self.raiz,
    self.cfg, self.ctx, self.funcoes, self.cartoes, self.cartao_geral, self.txt (registro),
    self.lbl_sessao e implementa contar_ligadas, alternar_pausa, mostrar_aba etc."""

    # ---------- montagem ----------
    # ---------- ações ----------
    def alternar(self, f, ligar):
        c = self.cartoes[f]
        if ligar:
            outra = next((g for g in self.funcoes if g.ligada and
                          (g.chave in f.conflitos or f.chave in g.conflitos)), None)
            if outra is not None:
                self.escrever_log(f"não liguei {f.nome}: desligue {outra.nome} antes "
                                  "(as duas não funcionam juntas)", "erro")
                c.definir_estado(False)
                c.definir_status(f"desligue {outra.nome} antes", "erro")
                return
            self.raiz.focus_set()  # salva campo que estiver sendo editado antes de ligar
            f.ligar()
            c.definir_status("iniciando…", "info")
        else:
            f.desligar()
        c.definir_estado(ligar)
        self.raiz.after(150, self.contar_ligadas)

    # ---------- perfis (Treino, Hunt...; lógica em app/perfis.py) ----------
    def carregar_perfis(self):
        self.perfis = P.carregar(self.cfg, self.funcoes, aba_de)

    def perfil_valendo(self):
        return P.valendo(self.perfis, [f.chave for f in self.funcoes if f.ligada])

    def aplicar_perfil(self, nome):
        """Liga as funções do perfil e desliga as outras (de novo no perfil valendo = desliga)."""
        p = P.achar(self.perfis, nome)
        if p is None:
            return
        if not p["funcoes"]:
            self.escrever_log(f"perfil {p['nome']} não tem nenhuma função marcada (botão direito "
                              "nele para editar)", "aviso")
            return
        ligar, desligar, puladas = P.plano(p, self.funcoes)
        for f in desligar:
            self.alternar(f, False)
        for f in ligar:
            self.alternar(f, True)
        self.ultimo_perfil = p["nome"]
        self.escrever_log(P.resumo(p["nome"], ligar, desligar, puladas), "aviso" if puladas else "ok")
        self.raiz.after(200, self.contar_ligadas)

    def salvar_perfil(self, antigo, nome, chaves):
        """Cria (antigo None) ou muda um perfil. Devolve None se deu certo, ou o texto do problema."""
        nome = P.limpar_nome(nome)
        if not nome:
            return "dê um nome ao perfil"
        outro = P.achar(self.perfis, nome)
        if outro is not None and (antigo is None or outro["nome"].lower() != antigo.lower()):
            return f"já existe um perfil {outro['nome']}"
        if antigo is None and len(self.perfis) >= P.PERFIS_MAX:
            return f"no máximo {P.PERFIS_MAX} perfis"
        novos = [dict(p) for p in self.perfis]
        item = {"nome": nome, "funcoes": list(chaves)}
        i = next((i for i, p in enumerate(novos) if antigo and p["nome"].lower() == antigo.lower()), None)
        if i is None:
            novos.append(item)
        else:
            novos[i] = item
        self.perfis = P.normalizar(novos, [f.chave for f in self.funcoes]) or []
        self.cfg.definir("perfis", self.perfis)
        self.escrever_log(f"perfil {nome} salvo ({len(chaves)} funções)", "ok")
        self.ultimo_perfil = nome
        return None

    def salvar_ligadas(self, nome, novo=False):
        """💾: o que está ligado agora vira o perfil `nome` (troca as funções dele, ou cria um novo)."""
        chaves = [f.chave for f in self.funcoes if f.ligada]
        if not chaves:
            return "nada ligado agora"
        existe = P.achar(self.perfis, nome)
        if novo and existe is not None:
            return f"já existe um perfil {existe['nome']}: clique nele na lista para trocar"
        if existe is not None:
            return self.salvar_perfil(existe["nome"], existe["nome"], chaves)
        return self.salvar_perfil(None, nome, chaves)

    def excluir_perfil(self, nome):
        if len(self.perfis) <= 1:
            return "precisa sobrar pelo menos um perfil"
        self.perfis = [p for p in self.perfis if p["nome"].lower() != nome.lower()]
        self.cfg.definir("perfis", self.perfis)
        self.escrever_log(f"perfil {nome} excluído", "aviso")
        return None

    # ---------- lembrar o que estava ligado (lógica em app/sessao.py) ----------
    RELIGAR_TENTATIVAS = 24   # x 5 s = espera o jogo abrir por até 2 min

    def religar_salvas(self, tentativa=0):
        """Ao abrir: religa as funções que estavam ligadas quando o painel foi fechado."""
        salvas = self.cfg["painel_ligadas"]
        if not salvas:
            return
        if not self.cfg["painel_religar"]:
            self.cfg.definir("painel_ligadas", [])
            return
        if self.jogo.estado() == "fechado":
            if tentativa == 0:
                self.escrever_log("esperando o jogo abrir para religar o que estava ligado", "info")
            if tentativa < self.RELIGAR_TENTATIVAS:
                self.raiz.after(5000, lambda: self.religar_salvas(tentativa + 1))
                return
            self.cfg.definir("painel_ligadas", [])
            self.escrever_log("o jogo não abriu em 2 min: não religuei nada (use um perfil ou ligue "
                              "na mão)", "aviso")
            return
        self.cfg.definir("painel_ligadas", [])  # religa uma vez só, mesmo se o painel cair depois
        ligar, na_mao, puladas = S.plano_religar(salvas, self.funcoes)
        for f in ligar:
            self.alternar(f, True)
        frase = S.resumo(ligar, na_mao, puladas)
        if frase:
            self.escrever_log(frase, "aviso" if (na_mao or puladas) else "ok")
        self.raiz.after(200, self.contar_ligadas)

    def desligar_tudo(self):
        algum = False
        for f in self.funcoes:
            if f.ligada:
                f.desligar()
                algum = True
        if algum:
            self.escrever_log("desligando tudo", "aviso")

    def salvar_campo(self, chave, texto, funcao):
        """Callback dos campos: devolve (ok, valor final). ok None = nada mudou."""
        antes = self.cfg.get(chave)
        try:
            final = self.cfg.definir(chave, texto)
        except (ValueError, TypeError):
            self.escrever_log(f"valor inválido para '{ROTULOS.get(chave, chave)}': {texto!r}", "erro")
            return False, antes
        if final == antes:
            return None, final
        self.escrever_log(f"{ROTULOS.get(chave, chave)} = {final}", "ok")
        for c in list(self.cartoes.values()) + [self.cartao_geral]:  # mesmo campo em outro cartão
            if chave in c.entradas:
                c.entradas[chave].definir(final)
        if chave == "tecla_pausa" or any(f.tecla_liga == chave for f in self.funcoes):
            self.registrar_hotkey()
        for f in self.funcoes:
            try:
                f.ao_mudar_config(chave)
            except Exception:
                log_arquivo.error(traceback.format_exc())
        return True, final

    def mudar_ritmo(self, ritmo):
        self.cfg.definir_ritmo(ritmo)
        self.lbl_ritmo.config(text=RITMO_TEXTO[ritmo])
        self.escrever_log(f"jeito de agir: {dict(RITMOS)[ritmo]}", "ok")

    def registrar_hotkey(self):
        """Teclas globais: a de pausa e a de ligar/desligar de cada função que tem `tecla_liga`."""
        for h in [self.hotkey] + list(self.hotkeys_funcao.values()):
            if h is None:
                continue
            try:
                keyboard.remove_hotkey(h)
            except (KeyError, ValueError):
                pass
        self.hotkey = None
        self.hotkeys_funcao = {}
        textos = []
        tecla = self.cfg["tecla_pausa"]
        try:
            self.hotkey = keyboard.add_hotkey(tecla, lambda: self.fila.put(("pausa",)))
            textos.append(f"{tecla} = pausar")
        except Exception as e:
            self.escrever_log(f"não consegui usar a tecla de pausa '{tecla}': {e}", "erro")
        usadas = {tecla.strip().lower()}
        for f in self.funcoes:
            if not f.tecla_liga:
                continue
            t = self.cfg[f.tecla_liga]
            if t.strip().lower() in usadas:
                self.escrever_log(f"a tecla '{t}' de {f.nome} já é usada por outra tecla do painel; "
                                  "escolha outra", "erro")
                continue
            try:
                self.hotkeys_funcao[f] = keyboard.add_hotkey(t, lambda f=f: self.fila.put(("alternar", f)))
                usadas.add(t.strip().lower())
                textos.append(f"{t} = {f.nome}")
            except Exception as e:
                self.escrever_log(f"não consegui usar a tecla '{t}' de {f.nome}: {e}", "erro")
        self.lbl_sessao.config(text="helper do Medivia" + "".join(f"  ·  {x}" for x in textos))

    # ---------- registro ----------
    def escrever_log(self, msg, nivel="info"):
        log_arquivo.log(NIVEL_LOG.get(nivel, logging.INFO), "%s", msg)
        self.txt.config(state="normal")
        self.txt.insert("end", time.strftime("%H:%M:%S "), "hora")
        self.txt.insert("end", msg + "\n", nivel)
        linhas = int(self.txt.index("end-1c").split(".")[0])
        if linhas > MAX_LINHAS_LOG:
            self.txt.delete("1.0", f"{linhas - MAX_LINHAS_LOG}.0")
        self.txt.see("end")
        self.txt.config(state="disabled")

    def limpar_log(self):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.config(state="disabled")

    # ---------- laços da janela ----------
    def processar_fila(self):
        for _ in range(200):  # limite por rodada: a janela nunca trava mesmo com rajada de eventos
            try:
                ev = self.fila.get_nowait()
            except queue.Empty:
                break
            tipo = ev[0]
            if tipo == "log":
                self.escrever_log(ev[2], ev[1])
            elif tipo == "status":
                _, f, texto, nivel = ev
                if f.ligada or nivel == "erro":
                    self.cartoes[f].definir_status(texto, nivel)
            elif tipo == "stats":
                self.cartoes[ev[1]].atualizar_stats()
            elif tipo == "desligou":
                c = self.cartoes[ev[1]]
                erro = c.nivel == "erro"
                c.definir_estado(False, "erro" if erro else None)
                if not erro:
                    c.definir_status("desligada", "info")
                c.atualizar_stats()
            elif tipo == "config":  # uma função mudou um valor sozinha: atualiza as caixinhas
                _, chave, valor = ev
                for c in list(self.cartoes.values()) + [self.cartao_geral]:
                    if chave in c.entradas:
                        c.entradas[chave].definir(valor)
            elif tipo == "pausa":
                self.alternar_pausa()
            elif tipo == "ligar":  # uma função pediu para ligar outra (Conjurar -> Magic Level)
                _, chave, motivo = ev
                g = next((g for g in self.funcoes if g.chave == chave), None)
                if g is not None and not g.ligada:
                    self.escrever_log(f"{motivo}: ligando {g.nome} sozinho", "ok")
                    self.alternar(g, True)
            elif tipo == "alternar":  # tecla global de ligar/desligar uma função
                f = ev[1]
                ligar = not f.ligada
                self.escrever_log(f"{f.nome}: {'ligando' if ligar else 'desligando'} pela tecla "
                                  f"{self.cfg[f.tecla_liga]}", "info")
                self.alternar(f, ligar)
        self.raiz.after(100, self.processar_fila)

    def atualizar_stats(self):
        for c in self.cartoes.values():
            c.atualizar_stats()
        self.contar_ligadas()
        self.conferir_codigo()
        self.raiz.after(1000, self.atualizar_stats)

    def conferir_codigo(self):
        """Avisa uma vez quando o código do helper mudou depois de abrir o painel: o que está
        rodando é a versão antiga até fechar e abrir de novo."""
        agora = time.monotonic()
        if getattr(self, "_codigo_avisado", False) or agora - getattr(self, "_t_codigo", 0.0) < 30:
            return
        self._t_codigo = agora
        versao = versao_codigo()
        if not hasattr(self, "_versao_codigo"):
            self._versao_codigo = versao
        elif versao > self._versao_codigo:
            self._codigo_avisado = True
            self.escrever_log("o código do helper foi atualizado: feche e abra o painel para usar a "
                              "versão nova", "aviso")

    def _erro_tk(self, *args):
        texto = "".join(traceback.format_exception(*args))
        log_arquivo.error(texto)
        self.escrever_log(f"erro na janela: {args[1]}", "erro")

    def rodar(self):
        if self.cfg["painel_religar"] and self.cfg["painel_ligadas"]:
            self.escrever_log("painel aberto. Vou religar o que estava ligado quando você fechou.", "info")
        else:
            self.escrever_log("painel aberto. Tudo começa desligado.", "info")
        self.raiz.mainloop()
