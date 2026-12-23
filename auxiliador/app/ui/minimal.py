"""Visual do Auxiliador (23/12, estilo RifBot): uma janela só, com tudo à vista em caixas por área.

- Duas colunas de caixas (Cura, Ataque, Treino, Placar | Ferramentas, Alarmes, Cavebot, Atalhos). Cada
  função tem a sua marca de liga/desliga e os números mais usados ali mesmo; a engrenagem (ou o botão
  direito na marca) abre os ajustes avançados dela (editores.py).
- Barra no topo: arraste para mover. Perfil, opacidade (40% a 100%), compacto, ajustes gerais.
  Com "opaca com o mouse" ligado, a janela só fica translúcida quando o mouse sai de cima dela.
- Modo compacto: janela pequena só com os liga/desliga por grupo; "completo" volta.
- Faixa de baixo: quantas estão ligadas e o que a função debaixo do mouse está fazendo.

Toda a lógica (ligar/desligar, salvar campos, teclas globais, fila de eventos) vem do Painel de
janela.py; as peças (marca, campo, lista...) estão em componentes.py.
"""
import os
import sys
import time
import tkinter as tk

from .. import config as _config
from .. import sessao as S
from ..config import LOGS, Config
from . import editores as E
from . import janela as J
from .componentes import (C, MONO, NIVEL_COR, Botao, BotaoTexto, Campo, Deslizante, Dica, Escolha, Lista, Marca,
                          Rolavel, cortar, f, fluir)
from .widgets import Escala, px

# Chaves do config que só o visual minimalista usa. Registradas aqui (e não em config.py) para
# este visual ficar todo dentro de app/ui/: o config.json guarda e valida como as outras.
CHAVES = {
    "painel_alpha": (0.82, float, 0.4, 1.0, "Opacidade do painel (0.4 a 1)."),
    "painel_opaco_mouse": (True, bool, None, None, "Painel fica opaco com o mouse em cima."),
    "painel_compacto": (False, bool, None, None, "Painel no modo compacto."),
    "painel_geometria_mini": ("", str, None, None, "Posição do painel no modo compacto."),
    "painel_mini_altura": (210, int, 90, 1400, "Altura máxima da lista do modo compacto (px). "
                           "Passou disso, aparece a barra de rolagem."),
    "painel_religar": (True, bool, None, None, "Ao abrir o painel, religar as funções que estavam ligadas "
                       "quando ele foi fechado (menos Cavebot, Gravar rota, Kite e Ciclo offline)."),
    "painel_ligadas": ([], list, None, None, "Funções ligadas quando o painel foi fechado. Gerenciado pelo painel."),
}
for _k, _v in CHAVES.items():
    _config.ESQUEMA.setdefault(_k, _v)


LARGURA = 800          # px (a 96 dpi) da janela completa
LARGURA_MINI = 320
AJUDA = "Passe o mouse numa função para ver o que ela está fazendo. Botão direito nela abre os ajustes."

# Modo compacto: (grupo, [função ou chave liga/desliga do config, nome curto])
COMPACTO = [
    ("Cura", [("cura", "Cura"), ("paralisia", "Anti-paralyze"), ("shield", "Mana shield"),
              ("cura_mana_ligada", "Poção de mana")]),
    ("Ataque", [("ataque", "Auto-ataque"), ("area", "Magia de área"), ("kite", "Kite"), ("haste", "Utani hur")]),
    ("Caçada", [("cavebot", "Cavebot"), ("ataque_lootear", "Lootear"), ("pele_loot", "Pele ao lootear"),
                ("flecha", "Repor flecha"), ("loot_corpo", "Ir até o corpo"), ("pele", "Tirar pele"),
                ("loot", "Loot raro"), ("placar", "Placar")]),
    ("Treino", [("spear", "Ethereal Spear"), ("magia", "Magic Level"), ("conjurar", "Conjurar"),
                ("offline", "Ciclo offline")]),
    ("Ferramentas", [("comida", "Comida"), ("reconectar", "Reconectar"), ("vigia", "Vigia"),
                     ("antiidle", "Anti-idle"), ("equipar", "Anel e amuleto")]),
    ("Alarmes", [("alarme", "GM e PK"), ("avisos", "Alarmes"), ("aviso_player_ligado", "Player na tela"),
                 ("aviso_msg_ligado", "Msg privada"), ("aviso_atacou_ligado", "Player atacou"),
                 ("aviso_vida_ligado", "Vida baixa")]),
]


# ---------------------------------------------------------------- uma função na tela
class Espelho:
    """O mesmo ajuste pode aparecer em mais de um lugar (caixa, janela de ajustes, compacto): muda
    todos juntos. Guarda só os que ainda existem."""

    def __init__(self):
        self.pecas = []

    def definir(self, valor):
        self.pecas = [w for w in self.pecas if w.winfo_exists()]
        for w in self.pecas:
            w.definir(bool(valor) if isinstance(w, Marca) else valor)


class Cartao:
    """Uma função do helper na tela: as marcas de liga/desliga dela (caixa e compacto), os campos, o
    status e a contagem. O Painel (janela.py) fala com ela por definir_estado, definir_status,
    atualizar_stats e entradas."""

    def __init__(self, painel, funcao):
        self.painel, self.funcao = painel, funcao
        self.nivel, self.texto_status, self.texto_stats = "off", "desligada", ""
        self.entradas = {}
        self.marcas = []
        self.linhas_status = []   # rótulos que repetem o status (última linha da caixa)

    # ----- montagem -----
    def marca(self, pai, texto=None, bg=C.CARTAO, tam=9, forte=False):
        m = Marca(pai, texto or self.funcao.nome, lambda v: self.painel.alternar(self.funcao, v), bg=bg, tam=tam,
                  forte=forte)
        m.ao_passar(lambda: self.painel.mostrar_ajuda(self))
        m.direito(self.ajustar)
        self.marcas.append(m)
        return m

    def engrenagem(self, pai, bg=C.CARTAO):
        b = BotaoTexto(pai, "⚙", self.ajustar, bg=bg, fg=C.APAGADO, tam=8, padx=px(1), pady=0)
        Dica(b, f"Ajustes avançados: {self.funcao.nome}")
        return b

    def ajustar(self):
        if self.funcao.ajustes:
            self.painel.abrir_janela("ajustes:" + self.funcao.chave, lambda: E.Ajustes(self.painel, self))

    def registrar(self, chave, peca):
        self.entradas.setdefault(chave, Espelho()).pecas.append(peca)
        return peca

    def campo(self, pai, chave, largura=4, bg=C.CARTAO):
        return self.registrar(chave, Campo(pai, self.painel.cfg.get(chave),
                              lambda t: self.painel.salvar_campo(chave, t, self.funcao), bg=bg,
                              dica=self.painel.cfg.descricao(chave), largura=largura))

    def chave(self, pai, chave, texto, bg=C.CARTAO, tam=9):
        """Marca de um ajuste liga/desliga do config (ex.: poção de vida dentro da Cura)."""
        def mudar(v):
            tipo = _config.ESQUEMA[chave][1]
            _, final = self.painel.salvar_campo(chave, v if tipo is bool else int(v), self.funcao)
            self.entradas[chave].definir(final)
            self.painel.mudou_chave(self, chave, bool(final))
        m = Marca(pai, texto, mudar, bg=bg, tam=tam)
        m.definir(bool(self.painel.cfg.get(chave)), fraca=not self.funcao.ligada)
        m.ao_passar(lambda: self.painel.mostrar_info(self.painel.cfg.descricao(chave)))
        m.direito(self.ajustar)
        return self.registrar(chave, m)

    # ----- estado -----
    def cor(self):
        if self.nivel == "erro":
            return C.VERMELHO
        if self.funcao.ligada and self.painel.ctx.pausado.is_set():
            return C.AMARELO
        return C.ACENTO

    def pintar(self):
        ligada = self.funcao.ligada
        for m in self.marcas:
            m.definir(ligada, self.cor())
        for e in self.entradas.values():   # as marcas de dentro ficam fracas com a função desligada
            for w in e.pecas:
                if isinstance(w, Marca) and w.winfo_exists():
                    w.definir(w.valor, fraca=not ligada)
        mostrar = ligada or self.nivel == "erro"
        cor = NIVEL_COR.get(self.nivel, C.SUAVE) if self.nivel in ("aviso", "erro") else C.SUAVE
        for lbl, vazio in self.linhas_status:
            lbl.config(text=self.texto_status if mostrar else vazio, fg=cor if mostrar else C.APAGADO)

    def definir_estado(self, ligada, nivel=None):
        self.nivel = "erro" if nivel == "erro" else ("ok" if self.nivel == "erro" or self.nivel == "off" else self.nivel)
        self.pintar()

    def definir_status(self, texto, nivel):
        self.nivel, self.texto_status = nivel, " ".join(str(texto).split())
        self.pintar()
        self.painel.refazer_ajuda(self)

    def atualizar_stats(self):
        fn = self.funcao
        if not fn.inicio:
            return
        partes = [f"{k} ×{v}" if k.isupper() else f"{k} {v}" for k, v in fn.stats.items()]
        if fn.ligada:
            partes.append(f"há {J.duracao(time.time() - fn.inicio)}")
        self.texto_stats = "  ·  ".join(partes)

    def texto_dica(self):
        """Status inteiro, contagem e os detalhes que a função dá (ex.: em que mana o Conjurar conjura)."""
        fn = self.funcao
        if not (fn.ligada or self.nivel == "erro"):
            return ""
        linhas = [f"{fn.nome}: {self.texto_status}"]
        try:
            linhas += fn.detalhes()
        except Exception:
            J.log_arquivo.exception("[%s] detalhes", fn.nome)
        if self.texto_stats:
            linhas.append(self.texto_stats)
        return "\n".join(linhas)


class Geral:
    """Os ajustes que não são de nenhuma função (jeito de agir, janela do jogo). A janela deles é
    editores.Geral; aqui só ficam os campos abertos, para o Painel atualizar."""

    def __init__(self):
        self.entradas = {}


# ---------------------------------------------------------------- perfis
class BarraPerfis(tk.Frame):
    """Linha com um botão por perfil (Treino, Hunt...), 💾 salvar (o que está ligado agora vira um
    perfil) e ✎ (editar).
    Clique: liga as funções do perfil e desliga as outras. Botão direito no perfil: editar.
    O perfil cujas funções são exatamente as ligadas agora fica verde."""

    def __init__(self, painel, pai, bg=C.FUNDO, tam=8):
        super().__init__(pai, bg=bg, height=px(22))
        self.painel, self.bg, self.tam = painel, bg, tam
        self.botoes = {}
        self.extras = []
        self._nomes = None
        self.bind("<Configure>", lambda e: self._fluir(e.width))
        self.refazer()

    def refazer(self):
        nomes = [p["nome"] for p in self.painel.perfis]
        if nomes == self._nomes:
            return self.pintar()
        self._nomes = nomes
        for w in list(self.botoes.values()) + self.extras:
            w.destroy()
        self.botoes, self.extras = {}, []
        for nome in nomes:
            b = tk.Label(self, text=nome, bg=C.CAMPO, fg=C.SUAVE, font=f(self.tam), cursor="hand2",
                         padx=px(8), pady=px(1), highlightthickness=1, highlightbackground=C.LINHA)
            b.bind("<ButtonRelease-1>", lambda e, n=nome: self.painel.aplicar_perfil(n))
            b.bind("<Button-3>", lambda e, n=nome: self.painel.editar_perfil(n))
            Dica(b, f"Perfil {nome}: liga as funções dele e desliga as outras.\nClique de novo com ele "
                    "valendo: desliga as dele.\nBotão direito: editar.", espera=900)
            self.botoes[nome] = b
        mais = BotaoTexto(self, "💾 salvar", self.painel.salvar_ligadas_perguntar, bg=self.bg, tam=self.tam,
                          padx=px(3), pady=0)
        Dica(mais, "Salvar o que está ligado agora num perfil (um que já existe ou um novo)")
        lapis = BotaoTexto(self, "✎", lambda: self.painel.editar_perfil(self.painel.perfil_para_editar()),
                           bg=self.bg, tam=self.tam, padx=px(3), pady=0)
        Dica(lapis, "Editar perfil (o que está valendo, ou o último usado)")
        self.extras = [mais, lapis]
        self._fluir(self.winfo_width())
        self.pintar()

    def _fluir(self, largura):
        if largura > 20:
            fluir(self, list(self.botoes.values()) + self.extras, largura)

    def pintar(self):
        valendo = self.painel.perfil_valendo()
        for nome, b in self.botoes.items():
            v = nome == valendo
            b.config(fg=C.ACENTO if v else C.SUAVE, font=f(self.tam, v),
                     highlightbackground=C.ACENTO if v else C.LINHA)


class EditorPerfil:
    """Janelinha para criar/editar um perfil: nome e as funções que ele liga, por aba."""

    def __init__(self, painel, nome):
        self.painel, self.antigo = painel, nome
        p = J.P.achar(painel.perfis, nome) if nome else None
        marcadas = set(p["funcoes"]) if p else {fn.chave for fn in painel.funcoes if fn.ligada}
        self.top = t = tk.Toplevel(painel.raiz)
        t.title("Perfil" if p else "Novo perfil")
        t.configure(bg=C.FUNDO)
        t.attributes("-topmost", True)
        t.resizable(False, False)
        t.protocol("WM_DELETE_WINDOW", self.fechar)
        corpo = tk.Frame(t, bg=C.FUNDO)
        corpo.pack(fill="both", expand=True, padx=px(12), pady=px(10))

        lin = tk.Frame(corpo, bg=C.FUNDO)
        lin.pack(fill="x", pady=(0, px(8)))
        tk.Label(lin, text="Nome", bg=C.FUNDO, fg=C.SUAVE, font=f(8)).pack(side="left", padx=(0, px(6)))
        self.nome = tk.Entry(lin, width=18, bg=C.CAMPO, fg=C.TEXTO, insertbackground=C.TEXTO, relief="flat",
                             font=f(9), highlightthickness=1, highlightbackground=C.LINHA,
                             highlightcolor=C.ACENTO)
        self.nome.pack(side="left", fill="x", expand=True, ipady=px(2))
        self.nome.insert(0, p["nome"] if p else "")

        tk.Label(corpo, text="Funções que este perfil liga (as outras desligam):", bg=C.FUNDO, fg=C.SUAVE,
                 font=f(8), anchor="w").pack(fill="x")
        self.vars = {}
        grade = tk.Frame(corpo, bg=C.FUNDO)
        grade.pack(fill="x", pady=(px(2), px(6)))
        col = 0
        for chave_aba, nome_aba in J.ABAS:
            fns = [fn for fn in painel.funcoes if J.aba_de(fn) == chave_aba]
            if not fns:
                continue
            caixa = tk.Frame(grade, bg=C.FUNDO)
            caixa.grid(row=0, column=col, sticky="nw", padx=(0, px(14)))
            col += 1
            tk.Label(caixa, text=nome_aba.upper(), bg=C.FUNDO, fg=C.APAGADO, font=f(7, True),
                     anchor="w").pack(fill="x", pady=(px(4), px(1)))
            for fn in fns:
                v = tk.BooleanVar(value=fn.chave in marcadas)
                v.trace_add("write", lambda *_: self.conferir())
                tk.Checkbutton(caixa, text=fn.nome, variable=v, bg=C.FUNDO, fg=C.TEXTO, font=f(8),
                               selectcolor=C.CAMPO, activebackground=C.FUNDO, activeforeground=C.TEXTO,
                               anchor="w", highlightthickness=0, bd=0, cursor="hand2").pack(fill="x")
                self.vars[fn.chave] = v

        self.lbl_aviso = tk.Label(corpo, text="", bg=C.FUNDO, fg=C.AMARELO, font=f(8), anchor="w",
                                  justify="left", wraplength=px(420))
        self.lbl_aviso.pack(fill="x")
        acoes = tk.Frame(corpo, bg=C.FUNDO)
        acoes.pack(fill="x", pady=(px(8), 0))
        BotaoTexto(acoes, "salvar", self.salvar, bg=C.FUNDO, fg=C.ACENTO, tam=9, forte=True).pack(side="right")
        BotaoTexto(acoes, "cancelar", self.fechar, bg=C.FUNDO, tam=9).pack(side="right")
        BotaoTexto(acoes, "marcar as ligadas agora", self.marcar_ligadas, bg=C.FUNDO, tam=8).pack(side="left")
        if p:
            BotaoTexto(acoes, "excluir", self.excluir, bg=C.FUNDO, tam=8,
                       fg_hover=C.VERMELHO).pack(side="left")
        self.nome.bind("<Return>", lambda e: self.salvar())
        t.bind("<Escape>", lambda e: self.fechar())
        self.conferir()
        t.update_idletasks()
        x = painel.raiz.winfo_rootx() - t.winfo_reqwidth() - px(8)
        if x < 0:
            x = painel.raiz.winfo_rootx() + px(20)
        t.geometry(f"+{x}+{max(0, painel.raiz.winfo_rooty())}")
        self.nome.focus_set()

    def escolhidas(self):
        return [fn.chave for fn in self.painel.funcoes if self.vars[fn.chave].get()]

    def conferir(self):
        """Avisa (sem impedir) quando duas marcadas brigam: só a primeira liga."""
        _, _, puladas = J.P.plano({"funcoes": self.escolhidas()},
                                  [_Desligada(fn) for fn in self.painel.funcoes])
        self.lbl_aviso.config(text="\n".join(f"{a.nome} briga com {b.nome}: só {b.nome} vai ligar."
                                             for a, b in puladas), fg=C.AMARELO)

    def marcar_ligadas(self):
        for fn in self.painel.funcoes:
            self.vars[fn.chave].set(fn.ligada)

    def salvar(self):
        erro = self.painel.salvar_perfil(self.antigo, self.nome.get(), self.escolhidas())
        if erro:
            self.lbl_aviso.config(text=erro, fg=C.VERMELHO)
            return
        self.fechar()
        self.painel.atualizar_perfis()

    def excluir(self):
        erro = self.painel.excluir_perfil(self.antigo)
        if erro:
            self.lbl_aviso.config(text=erro, fg=C.VERMELHO)
            return
        self.fechar()
        self.painel.atualizar_perfis()

    def fechar(self):
        self.painel.editor_perfil = None
        self.top.destroy()


class SalvarPerfil:
    """Janelinha do 💾: salva as funções ligadas agora num perfil que já existe ou num novo."""

    def __init__(self, painel):
        self.painel = painel
        ligadas = [fn for fn in painel.funcoes if fn.ligada]
        self.top = t = tk.Toplevel(painel.raiz)
        t.title("Salvar perfil")
        t.configure(bg=C.FUNDO)
        t.attributes("-topmost", True)
        t.resizable(False, False)
        t.protocol("WM_DELETE_WINDOW", self.fechar)
        t.bind("<Escape>", lambda e: self.fechar())
        corpo = tk.Frame(t, bg=C.FUNDO)
        corpo.pack(fill="both", expand=True, padx=px(12), pady=px(10))
        if ligadas:
            texto = "Ligadas agora: " + ", ".join(fn.nome for fn in ligadas)
        else:
            texto = "Nada ligado agora. Ligue as funções que quer no perfil e clique em 💾 de novo."
        tk.Label(corpo, text=texto, bg=C.FUNDO, fg=C.TEXTO, font=f(8), anchor="w", justify="left",
                 wraplength=px(300)).pack(fill="x", pady=(0, px(8)))
        self.lbl_aviso = tk.Label(corpo, text="", bg=C.FUNDO, fg=C.VERMELHO, font=f(8), anchor="w",
                                  justify="left", wraplength=px(300))
        if ligadas:
            tk.Label(corpo, text="Salvar em:", bg=C.FUNDO, fg=C.SUAVE, font=f(8), anchor="w").pack(fill="x")
            for p in painel.perfis:
                b = BotaoTexto(corpo, f"{p['nome']}  (troca o que ele tinha)", lambda n=p["nome"]: self.salvar(n),
                               bg=C.CAMPO, fg=C.TEXTO, tam=9, anchor="w", padx=px(8), pady=px(3))
                b.pack(fill="x", pady=(0, px(3)))
            lin = tk.Frame(corpo, bg=C.FUNDO)
            lin.pack(fill="x", pady=(px(6), 0))
            tk.Label(lin, text="ou novo:", bg=C.FUNDO, fg=C.SUAVE, font=f(8)).pack(side="left", padx=(0, px(6)))
            self.nome = tk.Entry(lin, width=16, bg=C.CAMPO, fg=C.TEXTO, insertbackground=C.TEXTO, relief="flat",
                                 font=f(9), highlightthickness=1, highlightbackground=C.LINHA,
                                 highlightcolor=C.ACENTO)
            self.nome.pack(side="left", fill="x", expand=True, ipady=px(2))
            self.nome.bind("<Return>", lambda e: self.salvar(self.nome.get(), novo=True))
            BotaoTexto(lin, "criar", lambda: self.salvar(self.nome.get(), novo=True), bg=C.FUNDO, fg=C.ACENTO,
                       tam=9, forte=True).pack(side="left", padx=(px(6), 0))
        self.lbl_aviso.pack(fill="x", pady=(px(4), 0))
        BotaoTexto(corpo, "cancelar", self.fechar, bg=C.FUNDO, tam=8).pack(side="right", pady=(px(6), 0))
        t.update_idletasks()
        x = painel.raiz.winfo_rootx() - t.winfo_reqwidth() - px(8)
        if x < 0:
            x = painel.raiz.winfo_rootx() + px(20)
        t.geometry(f"+{x}+{max(0, painel.raiz.winfo_rooty())}")

    def salvar(self, nome, novo=False):
        erro = self.painel.salvar_ligadas(nome, novo)
        if erro:
            self.lbl_aviso.config(text=erro)
            return
        self.fechar()
        self.painel.atualizar_perfis()

    def fechar(self):
        self.painel.janela_salvar = None
        self.top.destroy()


class _Desligada:
    """Cópia de uma função que finge estar desligada (para o editor prever os conflitos)."""

    def __init__(self, fn):
        self.chave, self.nome, self.conflitos, self.ligada = fn.chave, fn.nome, fn.conflitos, False


# ---------------------------------------------------------------- janela
class PainelMinimalista(J.Painel):
    def __init__(self):  # noqa: C901  (montagem da tela; a lógica vem do Painel de janela.py)
        J.configurar_log_arquivo()
        self.cfg = Config()
        import queue
        from ..entrada import Entrada
        from ..funcoes.base import Contexto
        self.fila = queue.Queue()
        self.cfg.ao_falhar_salvar = lambda msg: self.fila.put(("log", "aviso", msg))
        self.ctx = Contexto(self.cfg, self.fila, Entrada(self.cfg))
        self.funcoes = [classe(self.ctx) for classe in J.FUNCOES]
        self.ctx.funcoes = {fn.chave: fn for fn in self.funcoes}
        self.hotkeys_funcao = {}
        self.cartoes = {}
        self.inicio = time.time()
        self.hotkey = None
        self.jogo = J.tela.JanelaJogo(self.cfg["janela"])
        self._mouse_dentro = None
        self._arraste = None
        self.janelas = {}          # janelas de ajustes abertas: nome -> objeto com .top e .fechar()
        self.ajuda_de = None       # Cartao mostrado na faixa de baixo
        self.compacto_ligado = None

        self.raiz = tk.Tk()
        Escala.iniciar(self.raiz)
        self.raiz.title("Auxiliador")
        self.raiz.configure(bg=C.LINHA)  # 1 px de contorno em volta de tudo
        self.raiz.overrideredirect(True)
        self.raiz.attributes("-topmost", bool(self.cfg["painel_por_cima"]))
        self.raiz.protocol("WM_DELETE_WINDOW", self.fechar)
        self.raiz.report_callback_exception = self._erro_tk

        self.casca = tk.Frame(self.raiz, bg=C.FUNDO)
        self.casca.pack(fill="both", expand=True, padx=1, pady=1)
        self.carregar_perfis()
        self.ultimo_perfil = None
        self.editor_perfil = None
        self.cartao_geral = Geral()
        self.cartoes = {fn: Cartao(self, fn) for fn in self.funcoes}
        self.por_chave = {fn.chave: c for fn, c in self.cartoes.items()}
        self.lbl_sessao = tk.Label(self.raiz)   # guarda o resumo das teclas globais (não aparece)
        self.montar_barra_titulo()
        self.completo = tk.Frame(self.casca, bg=C.FUNDO)
        self.compacto = tk.Frame(self.casca, bg=C.FUNDO)

        self.montar_rodape()
        self.montar_log()
        self.montar_faixa()
        self.barras_perfis = [BarraPerfis(self, self.completo)]
        self.barras_perfis[0].pack(fill="x", padx=px(8), pady=(px(5), 0))
        self.montar_caixas()
        self.montar_compacto()

        self.definir_modo(bool(self.cfg["painel_compacto"]), salvar=False)
        self.aplicar_alpha()
        self.contar_ligadas()
        self.registrar_hotkey()
        self.atualizar_listas()
        for aviso in self.cfg.avisos:
            self.escrever_log(aviso, "aviso")
        self.raiz.after(100, self.processar_fila)
        self.raiz.after(700, self.atualizar_cabecalho)
        self.raiz.after(1000, self.atualizar_stats)
        self.raiz.after(150, self._vigiar_mouse)
        self.raiz.after(60, self._aparecer_na_barra)
        self.raiz.after(1500, self.religar_salvas)

    # ---------- janela sem borda ----------
    def arrastavel(self, w):
        w.bind("<ButtonPress-1>", self._arraste_ini, add="+")
        w.bind("<B1-Motion>", self._arraste_mov, add="+")
        w.bind("<ButtonRelease-1>", self._arraste_fim, add="+")

    def _arraste_ini(self, e):
        self._arraste = (e.x_root - self.raiz.winfo_x(), e.y_root - self.raiz.winfo_y())

    def _arraste_mov(self, e):
        if self._arraste:
            dx, dy = self._arraste
            self.raiz.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def _arraste_fim(self, _):
        if self._arraste:
            self._arraste = None
            self._guardar_geometria()

    def _aparecer_na_barra(self):
        """Janela sem borda some da barra de tarefas no Windows; isto a põe de volta lá."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.raiz.winfo_id()) or self.raiz.winfo_id()
            estilo = u.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
            estilo = (estilo & ~0x80) | 0x40000   # sem TOOLWINDOW, com APPWINDOW
            u.SetWindowLongW(hwnd, -20, estilo)
            self.raiz.withdraw()
            self.raiz.after(10, self.raiz.deiconify)
        except Exception:
            pass

    def minimizar(self):
        """Tk não minimiza janela sem borda: tira a borda, minimiza e devolve ao voltar."""
        try:
            self.raiz.overrideredirect(False)
            self.raiz.iconify()
            self.raiz.bind("<Map>", self._voltou)
        except tk.TclError:
            self.raiz.overrideredirect(True)

    def _voltou(self, _):
        if self.raiz.state() == "normal":
            self.raiz.unbind("<Map>")
            self.raiz.overrideredirect(True)
            self.raiz.after(10, self._aparecer_na_barra)

    def _vigiar_mouse(self):
        """Opaca com o mouse em cima; translúcida (painel_alpha) quando ele sai."""
        try:
            x, y = self.raiz.winfo_pointerxy()
            rx, ry = self.raiz.winfo_rootx(), self.raiz.winfo_rooty()
            dentro = rx <= x < rx + self.raiz.winfo_width() and ry <= y < ry + self.raiz.winfo_height()
        except tk.TclError:
            dentro = False
        if dentro != self._mouse_dentro:
            self._mouse_dentro = dentro
            self.aplicar_alpha()
        self.raiz.after(150, self._vigiar_mouse)

    def aplicar_alpha(self):
        a = float(self.cfg["painel_alpha"])
        if self._mouse_dentro and self.cfg["painel_opaco_mouse"]:
            a = max(a, 0.97)
        self._pintar_alpha(a)
        pct = round(self.cfg["painel_alpha"] * 100)
        if not self.barra_alpha.arrastando:
            self.barra_alpha.definir(pct)
        self.lbl_alpha.config(text=f"{pct}%")

    def _pintar_alpha(self, a):
        try:
            self.raiz.attributes("-alpha", a)
        except tk.TclError:
            pass

    def _alpha_arrastando(self, pct):
        self.lbl_alpha.config(text=f"{pct}%")
        self._pintar_alpha(pct / 100)   # mostra já como fica de longe, mesmo com o mouse em cima

    def mudar_alpha(self, passo=None, valor=None):
        if valor is None:
            valor = round(float(self.cfg["painel_alpha"]) + (passo or 0), 2)
        self.cfg.definir("painel_alpha", valor)
        self._mouse_dentro = False  # mostra já como fica de longe
        self.aplicar_alpha()

    # ---------- montagem: topo, rodapé, registro ----------
    def montar_barra_titulo(self):
        b = tk.Frame(self.casca, bg=C.BARRA)
        b.pack(fill="x")
        self.barra_titulo = b
        self.ponto_geral = tk.Label(b, text="●", bg=C.BARRA, fg=C.APAGADO, font=f(9))
        self.ponto_geral.pack(side="left", padx=(px(8), px(4)))
        self.lbl_titulo = tk.Label(b, text="Auxiliador", bg=C.BARRA, fg=C.TEXTO, font=f(9, True))
        self.lbl_titulo.pack(side="left", pady=px(4))
        self.pilula = tk.Label(b, text="", bg=C.BARRA, fg=C.APAGADO, font=f(8))
        self.pilula.pack(side="left", padx=(px(8), 0))
        for w in (b, self.ponto_geral, self.lbl_titulo, self.pilula):
            self.arrastavel(w)

        fechar = BotaoTexto(b, "✕", self.fechar, bg=C.BARRA, fg=C.APAGADO, fg_hover=C.VERMELHO, tam=9)
        fechar.pack(side="right", padx=(0, px(4)))
        Dica(fechar, "Fechar o painel (desliga tudo)")
        mini = BotaoTexto(b, "—", self.minimizar, bg=C.BARRA, fg=C.APAGADO, tam=8, padx=px(4))
        mini.pack(side="right")
        Dica(mini, "Minimizar")
        self.btn_modo = Botao(b, "compacto", lambda: self.definir_modo(not self.compacto_ligado))
        self.btn_modo.pack(side="right", padx=px(4))
        Dica(self.btn_modo, "Troca entre o painel completo e a janela pequena só com os liga/desliga")
        self.btn_geral = BotaoTexto(b, "⚙", self.abrir_geral, bg=C.BARRA, tam=10, padx=px(3))
        self.btn_geral.pack(side="right")
        Dica(self.btn_geral, "Ajustes gerais: jeito de agir, janela do jogo, visual")
        self.btn_topo = BotaoTexto(b, "📌", self.alternar_topo, bg=C.BARRA, tam=8, padx=px(3))
        self.btn_topo.pack(side="right")
        Dica(self.btn_topo, "Sempre por cima do jogo")
        self.lbl_alpha = tk.Label(b, text="", bg=C.BARRA, fg=C.SUAVE, font=f(8), width=5, anchor="w")
        self.lbl_alpha.pack(side="right")
        self.barra_alpha = Deslizante(b, 40, 100, round(self.cfg["painel_alpha"] * 100), self._alpha_arrastando,
                                      lambda v: self.mudar_alpha(valor=v / 100), bg=C.BARRA, largura=70)
        self.barra_alpha.pack(side="right", padx=px(3))
        self.barra_alpha.bind("<MouseWheel>", lambda e: self.mudar_alpha(0.05 if e.delta > 0 else -0.05))
        Dica(self.barra_alpha, "Opacidade quando o mouse sai do painel (40% a 100%)")
        self.lbl_opacidade = tk.Label(b, text="opacidade", bg=C.BARRA, fg=C.APAGADO, font=f(8))
        self._texto_topo()

    def montar_rodape(self):
        r = tk.Frame(self.completo, bg=C.BARRA)
        r.pack(side="bottom", fill="x")
        self.rodape = r
        self.arrastavel(r)
        grip = tk.Label(r, text="◢", bg=C.BARRA, fg=C.TRILHO, font=f(8),
                        cursor="size_nw_se" if sys.platform == "win32" else "bottom_right_corner")
        grip.pack(side="right", anchor="se")
        grip.bind("<ButtonPress-1>", self._redim_ini)
        grip.bind("<B1-Motion>", self._redim_mov)
        grip.bind("<ButtonRelease-1>", lambda e: self._guardar_geometria())
        self.btn_registro = Botao(r, "registro ▴", self.alternar_registro)
        self.btn_registro.pack(side="right", padx=(0, px(2)), pady=px(3))
        Botao(r, "desligar tudo", self.desligar_tudo).pack(side="right", padx=px(4))
        self.btn_pausa = Botao(r, "pausar", self.alternar_pausa)
        self.btn_pausa.pack(side="right")
        Dica(self.btn_pausa, "Pausa/retoma tudo que estiver ligado (também pela tecla de pausa).")
        self.lbl_ultimo = tk.Label(r, text="", bg=C.BARRA, fg=C.APAGADO, font=f(8), anchor="w", width=1,
                                   cursor="hand2")
        self.lbl_ultimo.pack(side="left", fill="x", expand=True, padx=px(8))
        self.lbl_ultimo.bind("<Button-1>", lambda e: self.alternar_registro())

    def _redim_ini(self, e):
        self._redim = (e.y_root, self.raiz.winfo_height())

    def _redim_mov(self, e):
        y0, h0 = self._redim
        self.raiz.geometry(f"{self.raiz.winfo_width()}x{max(px(260), h0 + e.y_root - y0)}")

    def montar_log(self):
        self.area_log = tk.Frame(self.completo, bg=C.FUNDO)
        self.txt = tk.Text(self.area_log, bg=C.CAMPO, fg=C.TEXTO, relief="flat", bd=0, font=(MONO, 8),
                           height=7, width=20, state="disabled", wrap="word", padx=px(6), pady=px(4),
                           highlightthickness=0, cursor="arrow")
        self.txt.pack(fill="x", padx=px(8), pady=(0, px(2)))
        acoes = tk.Frame(self.area_log, bg=C.FUNDO)
        acoes.pack(fill="x", padx=px(6))
        BotaoTexto(acoes, "limpar", self.limpar_log, bg=C.FUNDO, tam=7).pack(side="right")
        BotaoTexto(acoes, "pasta de logs", lambda: os.startfile(LOGS), bg=C.FUNDO, tam=7).pack(side="right")
        self.txt.tag_config("hora", foreground=C.APAGADO)
        for nivel, cor in NIVEL_COR.items():
            self.txt.tag_config(nivel, foreground=cor if nivel != "info" else C.TEXTO)
        self.registro_aberto = "registro" in self.cfg["painel_abertos"]
        self._mostrar_registro()

    def alternar_registro(self):
        self.registro_aberto = not self.registro_aberto
        self._mostrar_registro()
        self.lembrar_abertos()
        if self.raiz.winfo_viewable():
            self.raiz.after(30, self._ajustar_altura)

    def _mostrar_registro(self):
        if self.registro_aberto:
            self.area_log.pack(side="bottom", fill="x", pady=(px(4), 0), after=self.rodape)
            self.txt.see("end")
        else:
            self.area_log.pack_forget()
        self.btn_registro.config(text="registro ▾" if self.registro_aberto else "registro ▴")

    def lembrar_abertos(self):
        abertos = [k for k in self.cfg["painel_abertos"] if k != "registro"]
        self.cfg.definir("painel_abertos", abertos + (["registro"] if self.registro_aberto else []))

    def montar_faixa(self):
        """Faixa de baixo: quantas ligadas e a ajuda/status do que está debaixo do mouse."""
        fx = tk.Frame(self.completo, bg=C.CARTAO, highlightthickness=1, highlightbackground=C.LINHA)
        fx.pack(side="bottom", fill="x", padx=px(8), pady=(px(2), px(5)))
        self.lbl_helper = tk.Label(fx, text="", bg=C.CARTAO, fg=C.APAGADO, font=f(8), width=12)
        self.lbl_helper.pack(side="left", fill="y", padx=px(4))
        tk.Frame(fx, width=1, bg=C.LINHA).pack(side="left", fill="y")
        self.lbl_info = tk.Label(fx, text=AJUDA, bg=C.CARTAO, fg=C.SUAVE, font=f(8), anchor="nw", justify="left",
                                 width=1, height=2, wraplength=px(LARGURA - 130))
        self.lbl_info.pack(side="left", fill="x", expand=True, padx=px(8), pady=px(2))

    def mostrar_info(self, texto, cor=C.SUAVE):
        self.ajuda_de = None
        self.lbl_info.config(text=cortar(texto, 230), fg=cor)

    def mostrar_ajuda(self, cartao):
        texto = " · ".join(cartao.texto_dica().split("\n")) or f"{cartao.funcao.nome}: {cartao.funcao.descricao}"
        self.mostrar_info(texto, C.VERMELHO if cartao.nivel == "erro" else C.SUAVE)
        self.ajuda_de = cartao

    def refazer_ajuda(self, cartao):
        """O status mudou: atualiza a faixa se ela está mostrando esta função; erro sempre aparece."""
        if cartao is self.ajuda_de or cartao.nivel == "erro":
            self.mostrar_ajuda(cartao)

    # ---------- montagem: caixas ----------
    def caixa(self, pai, titulo, dona=None, cresce=False):
        """Caixa de uma área. `dona`: função que liga pela marca do título (ex.: Cura)."""
        cx = tk.Frame(pai, bg=C.CARTAO, highlightthickness=1, highlightbackground=C.LINHA)
        cx.pack(fill="both" if cresce else "x", expand=cresce, pady=(0, px(5)))
        dentro = tk.Frame(cx, bg=C.CARTAO)
        dentro.pack(fill="both", expand=True, padx=px(8), pady=(px(3), px(5)))
        lin = self.linha(dentro)
        if dona:
            c = self.por_chave[dona]
            c.marca(lin, titulo.upper(), forte=True).pack(side="left")
            c.engrenagem(lin).pack(side="left", padx=px(3))
        else:
            tk.Label(lin, text=titulo.upper(), bg=C.CARTAO, fg=C.TEXTO, font=f(9, True), pady=0).pack(side="left")
        dentro.titulo = lin
        return dentro

    @staticmethod
    def linha(pai):
        lin = tk.Frame(pai, bg=C.CARTAO, height=px(20))
        lin.pack(fill="x", pady=(0, px(2)))
        return lin

    @staticmethod
    def texto(pai, texto, cor=C.SUAVE, largura=0):
        lbl = tk.Label(pai, text=texto, bg=C.CARTAO, fg=cor, font=f(8), pady=0, anchor="w", width=largura)
        lbl.pack(side="left", padx=px(3))
        return lbl

    def status_de(self, pai, chave, vazio=""):
        """Rótulo que mostra o status da função (cortado no fim da linha, sem alargar a caixa)."""
        lbl = tk.Label(pai, text=vazio, bg=C.CARTAO, fg=C.APAGADO, font=f(8), anchor="w", width=1, pady=0)
        lbl.pack(side="left", fill="x", expand=True, padx=px(3))
        c = self.por_chave[chave]
        c.linhas_status.append((lbl, vazio))
        lbl.bind("<Enter>", lambda e: self.mostrar_ajuda(c))
        return lbl

    def funcao_em(self, lin, chave, texto=None):
        c = self.por_chave[chave]
        c.marca(lin, texto).pack(side="left")
        if c.funcao.ajustes:
            c.engrenagem(lin).pack(side="left", padx=(px(2), 0))
        return c

    def par(self, pai, *itens):
        """Linha com duas funções lado a lado, em colunas alinhadas."""
        lin = self.linha(pai)
        for i, item in enumerate(itens):
            cel = tk.Frame(lin, bg=C.CARTAO)
            cel.grid(row=0, column=i, sticky="w")
            lin.columnconfigure(i, weight=1, uniform="par")
            if callable(item):
                item(cel)
            else:
                self.funcao_em(cel, *item)
        return lin

    def montar_caixas(self):
        self.rol = Rolavel(self.completo)
        self.rol.canvas.config(height=px(100), width=px(200))  # o tamanho vem da janela
        self.rol.pack(fill="both", expand=True, padx=(px(8), px(4)), pady=(px(5), 0))
        grade = tk.Frame(self.rol.interno, bg=C.FUNDO)
        grade.pack(fill="both", expand=True, padx=(0, px(4)))
        esq, dir_ = tk.Frame(grade, bg=C.FUNDO), tk.Frame(grade, bg=C.FUNDO)
        esq.grid(row=0, column=0, sticky="nsew", padx=(0, px(3)))
        dir_.grid(row=0, column=1, sticky="nsew", padx=(px(3), 0))
        for i in (0, 1):
            grade.columnconfigure(i, weight=1, uniform="col")
        self.colunas = (esq, dir_)
        self.caixa_cura(esq)
        self.caixa_ataque(esq)
        self.caixa_treino(esq)
        self.caixa_placar(esq)
        self.caixa_ferramentas(dir_)
        self.caixa_alarmes(dir_)
        self.caixa_cavebot(dir_)
        self.caixa_atalhos(dir_)

    def caixa_cura(self, pai):
        cx = self.caixa(pai, "Cura", "cura")
        c = self.por_chave["cura"]
        self.status_de(cx.titulo, "cura")
        for liga, tecla, pct, nome, o_que in (
                ("cura_leve_ligada", "cura_leve_tecla", "cura_leve_pct", "Magia leve", "vida <"),
                ("cura_magia_ligada", "cura_magia_tecla", "cura_magia_pct", "Magia média", "vida <"),
                ("cura_forte_ligada", "cura_forte_tecla", "cura_forte_pct", "Magia forte", "vida <"),
                ("cura_pocao_ligada", "cura_pocao_tecla", "cura_pocao_pct", "Poção de vida", "vida <"),
                ("cura_runa_ligada", "cura_runa_tecla", "cura_runa_pct", "Runa UH", "vida <"),
                ("cura_mana_ligada", "cura_mana_tecla", "cura_mana_pct", "Poção de mana", "mana <")):
            lin = self.linha(cx)
            cel = tk.Frame(lin, bg=C.CARTAO, width=px(120), height=px(20))
            cel.pack(side="left")
            cel.pack_propagate(False)
            c.chave(cel, liga, nome).pack(side="left")
            self.texto(lin, "tecla")
            c.campo(lin, tecla, 8).pack(side="left")
            self.texto(lin, o_que)
            c.campo(lin, pct, 4).pack(side="left")
            self.texto(lin, "%")
        self.par(cx, ("paralisia",), ("shield",))

    def caixa_ataque(self, pai):
        cx = self.caixa(pai, "Ataque", cresce=True)
        lin = self.linha(cx)
        c = self.funcao_em(lin, "ataque")
        self.texto(lin, "tecla")
        c.campo(lin, "ataque_tecla_liga", 7).pack(side="left")
        self.status_de(lin, "ataque")
        for nome, chave in (("Prioridade", "ataque_prioridade"), ("Ignorar", "ataque_ignorar")):
            lin = self.linha(cx)
            self.texto(lin, nome, largura=9)
            c.campo(lin, chave, 10).pack(side="left", fill="x", expand=True)
        lin = self.linha(cx)
        self.funcao_em(lin, "area", "Magia de área, em ordem")
        Botao(lin, "editar lista", self.abrir_area).pack(side="right")
        self.lista_area = Lista(cx, altura=3)
        self.lista_area.pack(fill="both", expand=True, pady=(0, px(3)))
        self.lista_area.bind("<Double-Button-1>", lambda e: self.abrir_area())
        self.par(cx, ("kite",), ("haste",))

    def caixa_treino(self, pai):
        cx = self.caixa(pai, "Treino")
        self.par(cx, ("spear",), ("magia",))
        self.par(cx, ("conjurar",), ("offline",))

    def caixa_placar(self, pai):
        cx = self.caixa(pai, "Placar da caçada", "placar")
        self.status_de(self.linha(cx), "placar", "desligado")

    def caixa_ferramentas(self, pai):
        cx = self.caixa(pai, "Ferramentas")
        for chave in ("comida", "reconectar", "vigia"):
            lin = self.linha(cx)
            c = self.funcao_em(lin, chave)
            if chave == "reconectar":
                self.texto(lin, "até")
                c.campo(lin, "reconectar_max_hora", 3).pack(side="left")
                self.texto(lin, "por hora")
            self.status_de(lin, chave)
        self.par(cx, ("antiidle",), ("equipar",))

    def caixa_alarmes(self, pai):
        cx = self.caixa(pai, "Alarmes", "avisos")
        self.texto(cx.titulo, "som do PC")
        Botao(cx.titulo, "o que fazer", self.abrir_atalhos).pack(side="right")
        a = self.por_chave["avisos"]

        def vida(cel):
            a.chave(cel, "aviso_vida_ligado", "Vida <").pack(side="left")
            a.campo(cel, "aviso_vida_pct", 3).pack(side="left", padx=px(3))
            self.texto(cel, "%")

        def ch(chave, nome):
            return lambda cel: a.chave(cel, chave, nome).pack(side="left")
        self.par(cx, ("alarme", "GM e PK"), ch("aviso_queda_ligado", "Caiu do jogo"))
        self.par(cx, ch("aviso_cavebot_ligado", "Cavebot travou"), vida)
        self.par(cx, ch("aviso_player_ligado", "Player na tela"), ch("aviso_msg_ligado", "Msg privada"))
        self.par(cx, ch("aviso_atacou_ligado", "Player atacou"), ch("aviso_item_ligado", "Acabou item"))
        lin = self.linha(cx)
        self.texto(lin, "Volume")
        self.lbl_volume = tk.Label(lin, text=f"{self.cfg['alarme_volume']}%", bg=C.CARTAO, fg=C.SUAVE, font=f(8),
                                   width=5, pady=0)
        self.lbl_volume.pack(side="right")

        def soltar(v):
            self.salvar_campo("alarme_volume", v, a.funcao)
        self.barra_volume = Deslizante(lin, 0, 100, self.cfg["alarme_volume"],
                                       lambda v: self.lbl_volume.config(text=f"{v}%"), soltar)
        self.barra_volume.pack(side="left", fill="x", expand=True)

    def caixa_cavebot(self, pai):
        cx = self.caixa(pai, "Cavebot", "cavebot", cresce=True)
        self.status_de(cx.titulo, "cavebot")
        lin = self.linha(cx)
        self.texto(lin, "Rota")
        self.esc_rota = Escolha(lin, [("", "principal")], "", self.trocar_rota)
        self.esc_rota.pack(side="left", fill="x", expand=True)
        self.lista_pontos = Lista(cx, altura=4)
        self.lista_pontos.pack(fill="both", expand=True, pady=(px(1), px(3)))
        self.lista_pontos.bind("<Double-Button-1>", lambda e: self.abrir_cavebot())
        lin = self.linha(cx)
        self.funcao_em(lin, "rota_gravar", "Gravar rota")
        self.status_de(lin, "rota_gravar")
        Botao(lin, "ação no ponto", self.abrir_cavebot).pack(side="right")
        at = self.por_chave["ataque"]

        def lootear(cel):
            at.chave(cel, "ataque_lootear", "Lootear até").pack(side="left")
            at.campo(cel, "ataque_loot_dist", 3).pack(side="left", padx=px(3))
            self.texto(cel, "sqm")
        self.par(cx, lootear, ("pele_loot",))
        self.par(cx, ("loot_corpo",), ("pele",))
        self.par(cx, ("flecha",), ("loot",))

    def caixa_atalhos(self, pai):
        cx = self.caixa(pai, "Atalhos")
        Botao(cx.titulo, "editar", self.abrir_atalhos).pack(side="right")
        self.grade_atalhos = tk.Frame(cx, bg=C.CARTAO)
        self.grade_atalhos.pack(fill="x")

    # ---------- listas e caixas que mudam ----------
    def atualizar_listas(self):
        """Refaz o que depende de listas do config ou de arquivo: área, rotas, pontos e atalhos."""
        from ..funcoes import area, cavebot
        self.lista_area.definir([area.texto_linha(x) for x in area.linhas_valendo(self.cfg)]
                                or ["nenhuma magia: clique em editar lista"])
        try:
            rotas = cavebot.listar_rotas()
            nome = self.cfg["rota_nome"]
            if nome not in dict(rotas):
                rotas = rotas + [(nome, f"{nome or 'principal'} (sem rota gravada)")]
            pontos = cavebot.pontos_da_rota(nome)
        except (OSError, ValueError) as e:
            rotas, pontos = [("", "principal")], []
            self.escrever_log(f"não consegui ler a rota do Cavebot: {e}", "erro")
        self.esc_rota.trocar(rotas, self.cfg["rota_nome"])
        self.lista_pontos.definir([E.texto_ponto(p) for p in pontos] or ["nenhuma rota gravada"])
        self.montar_atalhos()

    def montar_atalhos(self):
        for w in self.grade_atalhos.winfo_children():
            w.destroy()
        itens = J.atalhos_fixos(self.funcoes) + [(None, a) for a in self.cfg["atalhos"] if J.atalho_valido(a)]
        for i, (chave, item) in enumerate(itens):
            cel = tk.Frame(self.grade_atalhos, bg=C.CARTAO)
            cel.grid(row=i // 2, column=i % 2, sticky="w", pady=(0, px(2)))
            self.grade_atalhos.columnconfigure(i % 2, weight=1, uniform="at")
            if chave:
                e = Campo(cel, self.cfg[chave], lambda t, k=chave: self.salvar_campo(k, t, None), largura=8,
                          dica=self.cfg.descricao(chave))
                self.cartao_geral.entradas.setdefault(chave, Espelho()).pecas.append(e)
                e.pack(side="left")
                self.texto(cel, item)
            else:
                Botao(cel, item["tecla"], self.abrir_atalhos, bg=C.CAMPO, width=7).pack(side="left")
                self.texto(cel, self.texto_acao_atalho(item["acao"]))

    def trocar_rota(self, nome):
        self.cfg.definir("rota_nome", nome)
        if self.ctx.funcoes["cavebot"].ligada:
            self.escrever_log("rota trocada: vale quando você desligar e ligar o Cavebot", "aviso")
        self.atualizar_listas()

    def mudou_chave(self, cartao, chave, ligado):
        """Marcar um alarme com a caixa Alarmes desligada liga ela junto (senão ele não tocaria)."""
        if ligado and chave.startswith("aviso_") and not cartao.funcao.ligada:
            self.alternar(cartao.funcao, True)

    # ---------- janelas de ajustes ----------
    def abrir_janela(self, nome, criar):
        velha = self.janelas.get(nome)
        if velha is not None and velha.top.winfo_exists():
            velha.top.lift()
            return velha
        self.janelas[nome] = criar()
        return self.janelas[nome]

    def abrir_geral(self):
        return self.abrir_janela("geral", lambda: E.Geral(self))

    def abrir_area(self):
        return self.abrir_janela("area", lambda: E.EditorArea(self))

    def abrir_cavebot(self):
        return self.abrir_janela("cavebot", lambda: E.EditorCavebot(self, self.lista_pontos.escolhida()))

    def abrir_atalhos(self):
        return self.abrir_janela("atalhos", lambda: E.EditorAtalhos(self))

    # ---------- compacto ----------
    def montar_compacto(self):
        r = tk.Frame(self.compacto, bg=C.BARRA)
        r.pack(fill="x", side="bottom")
        self.rodape_mini = r
        self.arrastavel(r)
        self.lbl_helper_mini = tk.Label(r, text="", bg=C.BARRA, fg=C.APAGADO, font=f(8))
        self.lbl_helper_mini.pack(side="left", padx=px(8))
        self.arrastavel(self.lbl_helper_mini)
        Botao(r, "desligar tudo", self.desligar_tudo).pack(side="right", padx=(px(4), px(8)), pady=px(3))
        self.btn_pausa_mini = Botao(r, "pausar", self.alternar_pausa)
        self.btn_pausa_mini.pack(side="right")
        self.lbl_ultimo_mini = tk.Label(self.compacto, text="", bg=C.FUNDO, fg=C.APAGADO, font=f(8), anchor="w",
                                        width=1)
        self.lbl_ultimo_mini.pack(fill="x", side="bottom", padx=px(8), pady=(0, px(2)))
        self.arrastavel(self.lbl_ultimo_mini)

        self.rol_mini = Rolavel(self.compacto)
        self.rol_mini.canvas.config(height=px(40), width=px(150))  # o tamanho vem da janela
        self.rol_mini.pack(fill="both", expand=True, padx=(px(8), px(3)), pady=(px(2), px(3)))
        corpo = self.rol_mini.interno
        self.arrastavel(corpo)
        self.arrastavel(self.rol_mini.canvas)
        barra = BarraPerfis(self, corpo)
        barra.pack(fill="x", pady=(px(3), 0))
        self.barras_perfis.append(barra)
        donas = {"cura": "cura", "ataque": "ataque", "aviso": "avisos"}
        for nome, itens in COMPACTO:
            t = tk.Label(corpo, text=nome.upper(), bg=C.FUNDO, fg=C.SUAVE, font=f(7, True), anchor="w", pady=0)
            t.pack(fill="x", pady=(px(4), 0))
            self.arrastavel(t)
            grade = tk.Frame(corpo, bg=C.FUNDO)
            grade.pack(fill="x")
            self.arrastavel(grade)
            for i, (chave, texto) in enumerate(itens):
                grade.columnconfigure(i % 2, weight=1, uniform="mini")
                if chave in self.por_chave:
                    m = self.por_chave[chave].marca(grade, texto, bg=C.FUNDO)
                else:
                    m = self.por_chave[donas[chave.split("_")[0]]].chave(grade, chave, texto, bg=C.FUNDO)
                m.grid(row=i // 2, column=i % 2, sticky="w", pady=px(1))

    # ---------- modos e geometria ----------
    def definir_modo(self, compacto, salvar=True):
        if compacto == self.compacto_ligado:
            return
        if self.compacto_ligado is not None:
            self._guardar_geometria()
        self.compacto_ligado = compacto
        if compacto:
            self.completo.pack_forget()
            self.pilula.pack_forget()
            self.lbl_opacidade.pack_forget()
            self.btn_geral.pack_forget()
            self.compacto.pack(fill="both", expand=True)
            self.btn_modo.config(text="completo")
        else:
            self.compacto.pack_forget()
            self.pilula.pack(side="left", padx=(px(8), 0), after=self.lbl_titulo)
            self.btn_geral.pack(side="right", after=self.btn_modo)
            self.lbl_opacidade.pack(side="right", after=self.barra_alpha)
            self.completo.pack(fill="both", expand=True)
            self.btn_modo.config(text="compacto")
        self.raiz.geometry(self._geometria_inicial())
        self.aplicar_alpha()
        self.raiz.after(80, self._ajustar_altura)  # a altura certa só se sabe depois que o Tk montar tudo
        if salvar:
            self.cfg.definir("painel_compacto", compacto)

    def _altura_certa(self):
        """Altura da janela sem sobra nem rolagem: o que as caixas (ou o compacto) pedem."""
        if self.compacto_ligado:
            partes = (self.barra_titulo, self.rol_mini.interno, self.lbl_ultimo_mini, self.rodape_mini)
            return sum(w.winfo_reqheight() for w in partes) + px(8) + 2
        partes = [self.barra_titulo, self.barras_perfis[0], self.rol.interno, self.lbl_info, self.rodape]
        if self.registro_aberto:
            partes.append(self.area_log)
        return sum(w.winfo_reqheight() for w in partes) + px(5 + 5 + 7 + 4 + 4) + 6

    def _largura(self):
        return px(LARGURA_MINI if self.compacto_ligado else LARGURA) + 2

    def _encaixar(self, x, y):
        sw, sh = self.raiz.winfo_screenwidth(), self.raiz.winfo_screenheight()
        w, h = self._largura(), self._altura_certa()
        return S.encaixar(x, y, w, h, S.monitores() or [(0, 0, sw, sh)], borda=px(80), h_min=h)

    def _geometria_inicial(self):
        """Posição guardada (o tamanho é sempre o certo para o conteúdo)."""
        x, y = self.raiz.winfo_screenwidth() - self._largura() - px(30), px(40)
        try:
            g = self.cfg["painel_geometria_mini" if self.compacto_ligado else "painel_geometria"]
            x, y = (int(v) for v in g.replace("+", " ").split()[-2:])
        except (ValueError, AttributeError):
            pass
        x, y, w, h = self._encaixar(x, y)
        return f"{w}x{h}+{x}+{y}"

    def _guardar_geometria(self):
        try:
            if self.compacto_ligado:
                self.cfg.definir("painel_geometria_mini", f"+{self.raiz.winfo_x()}+{self.raiz.winfo_y()}")
            else:
                self.cfg.definir("painel_geometria", self.raiz.geometry())
        except tk.TclError:
            pass

    def _ajustar_altura(self):
        if self._arraste:
            return
        x, y, w, h = self._encaixar(self.raiz.winfo_x(), self.raiz.winfo_y())
        if (w, h) != (self.raiz.winfo_width(), self.raiz.winfo_height()):
            self.raiz.geometry(f"{w}x{h}+{x}+{y}")

    # ---------- estado ----------
    def contar_ligadas(self):
        n = sum(1 for fn in self.funcoes if fn.ligada)
        pausado = self.ctx.pausado.is_set()
        if pausado:
            texto, cor = "pausado", C.AMARELO
        elif n:
            texto, cor = f"{n} {'ligada' if n == 1 else 'ligadas'}", C.ACENTO
        else:
            texto, cor = "tudo desligado", C.APAGADO
        for lbl in (self.lbl_helper, self.lbl_helper_mini):
            lbl.config(text=texto, fg=cor)
        self.ponto_geral.config(fg=cor)
        for c in self.cartoes.values():
            c.pintar()
        for b in getattr(self, "barras_perfis", ()):
            b.pintar()

    def atualizar_stats(self):
        super().atualizar_stats()
        if self.ajuda_de is not None:
            self.mostrar_ajuda(self.ajuda_de)
        area = self.ctx.funcoes["area"]
        self.lista_area.marcar(getattr(area, "linha_atual", None) if area.ligada else None)
        cave = self.ctx.funcoes["cavebot"]
        self.lista_pontos.marcar(getattr(cave, "i", None) if cave.ligada else None)
        if not self.barra_volume.arrastando and self.barra_volume.valor != self.cfg["alarme_volume"]:
            self.barra_volume.definir(self.cfg["alarme_volume"])
            self.lbl_volume.config(text=f"{self.cfg['alarme_volume']}%")

    def ao_desligar(self, funcao):
        """Gravar rota salva ao desligar: a lista de pontos muda."""
        if funcao.chave == "rota_gravar":
            self.raiz.after(400, self.atualizar_listas)

    # ---------- perfis ----------
    def atualizar_perfis(self):
        for b in self.barras_perfis:
            b.refazer()
        self.montar_atalhos()
        self.raiz.after(80, self._ajustar_altura)

    def perfil_para_editar(self):
        nomes = [p["nome"] for p in self.perfis]
        for n in (self.perfil_valendo(), self.ultimo_perfil):
            if n in nomes:
                return n
        return nomes[0] if nomes else None

    def salvar_ligadas_perguntar(self):
        if getattr(self, "janela_salvar", None) is not None:
            self.janela_salvar.fechar()
        self.janela_salvar = SalvarPerfil(self)

    def editar_perfil(self, nome):
        if self.editor_perfil is not None:
            self.editor_perfil.fechar()
        self.editor_perfil = EditorPerfil(self, nome)

    def alternar_pausa(self):
        if self.ctx.pausado.is_set():
            self.ctx.pausado.clear()
            self.escrever_log("retomado", "ok")
        else:
            self.ctx.pausado.set()
            self.escrever_log("PAUSADO", "aviso")
        pausado = self.ctx.pausado.is_set()
        for b in (self.btn_pausa, self.btn_pausa_mini):
            b.config(text="retomar" if pausado else "pausar")
            b.cor(C.AMARELO if pausado else C.TEXTO)
        self.contar_ligadas()

    def alternar_topo(self):
        v = self.cfg.definir("painel_por_cima", not self.cfg["painel_por_cima"])
        self.raiz.attributes("-topmost", v)
        self._texto_topo()

    def _texto_topo(self):
        self.btn_topo.cor(C.ACENTO if self.cfg["painel_por_cima"] else C.APAGADO)

    def atualizar_cabecalho(self):
        if self.jogo.nome != self.cfg["janela"]:
            self.jogo = J.tela.JanelaJogo(self.cfg["janela"])
        estado = self.jogo.estado()
        if self.ctx.pausado.is_set():
            self.pilula.config(text="pausado", fg=C.AMARELO)
        elif estado == "ok":
            self.pilula.config(text="jogo aberto", fg=C.APAGADO)
        elif estado == "minimizado":
            self.pilula.config(text="jogo minimizado", fg=C.AMARELO)
        else:
            self.pilula.config(text="jogo não encontrado", fg=C.VERMELHO)
        self.raiz.after(700, self.atualizar_cabecalho)

    def mudar_ritmo(self, ritmo):
        self.lbl_ritmo = self.janelas["geral"].lbl_ritmo
        super().mudar_ritmo(ritmo)

    def escrever_log(self, msg, nivel="info"):
        super().escrever_log(msg, nivel)
        cor = NIVEL_COR.get(nivel, C.APAGADO) if nivel != "info" else C.APAGADO
        linha = time.strftime("%H:%M ") + msg
        for lbl in (self.lbl_ultimo, self.lbl_ultimo_mini):
            lbl.config(text=cortar(linha, 140), fg=cor)

    def fechar(self):
        self._guardar_geometria()
        self.cfg.definir("painel_ligadas", [fn.chave for fn in self.funcoes if fn.ligada])
        for fn in self.funcoes:
            fn.desligar()
        for fn in self.funcoes:
            if fn.thread:
                fn.thread.join(timeout=1.5)
        try:
            J.keyboard.unhook_all()
        except Exception:
            pass
        J.log_arquivo.info("painel fechado")
        self.raiz.destroy()


def abrir():
    """Abre o painel."""
    PainelMinimalista().rodar()

