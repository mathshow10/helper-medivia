"""Visual minimalista do Auxiliador: janela sem borda, translúcida e sempre por cima, para ficar
na frente do client sem atrapalhar.

- Barra fina no topo: arraste por ela (ou pelo rodapé) para mover a janela.
- ◐ NN%: transparência. Clique para trocar, ou gire a roda do mouse em cima da barra.
  Com "opaca com o mouse" ligado, a janela só fica translúcida quando o mouse sai de cima dela.
- ▤ / ▭: modo compacto (só os liga/desliga e o status) ou completo (abas, ajustes, registro).
- É o único visual do painel desde 09/12 (o clássico, de pedra, foi removido).

Toda a lógica (ligar/desligar, salvar campos, teclas globais, fila de eventos) vem do Painel de
janela.py; aqui fica a montagem da tela.
"""
import os
import sys
import time
import tkinter as tk

from .. import config as _config
from .. import sessao as S
from ..config import LOGS, Config
from . import janela as J
from .widgets import Escala, misturar, px

# Chaves do config que só o visual minimalista usa. Registradas aqui (e não em config.py) para
# este visual ficar todo dentro de app/ui/: o config.json guarda e valida como as outras.
CHAVES = {
    "painel_alpha": (0.82, float, 0.25, 1.0, "Opacidade do painel minimalista (0.25 a 1)."),
    "painel_opaco_mouse": (True, bool, None, None, "Painel fica opaco com o mouse em cima."),
    "painel_compacto": (False, bool, None, None, "Painel minimalista no modo compacto."),
    "painel_geometria_mini": ("", str, None, None, "Posição do painel no modo compacto."),
    "painel_mini_altura": (210, int, 90, 1400, "Altura máxima da lista do modo compacto (px). "
                           "Passou disso, aparece a barra de rolagem."),
    "painel_religar": (True, bool, None, None, "Ao abrir o painel, religar as funções que estavam ligadas "
                       "quando ele foi fechado (menos Cavebot, Gravar rota, Kite e Ciclo offline)."),
    "painel_ligadas": ([], list, None, None, "Funções ligadas quando o painel foi fechado. Gerenciado pelo painel."),
}
for _k, _v in CHAVES.items():
    _config.ESQUEMA.setdefault(_k, _v)

ALPHAS = (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4)


# ---------------------------------------------------------------- tema
class C:
    FUNDO = "#131518"
    BARRA = "#0e1012"
    CARTAO = "#1a1d21"
    CARTAO_HOVER = "#1f2328"
    CAMPO = "#0f1113"
    LINHA = "#262a30"
    TEXTO = "#e4e6e9"
    SUAVE = "#9aa1aa"
    APAGADO = "#5f6670"
    ACENTO = "#4cc38a"      # verde: ligado
    AMARELO = "#e8b949"
    VERMELHO = "#e5534b"
    AZUL = "#6ea8fe"
    TRILHO = "#30353c"


FONTE = "Segoe UI"
MONO = "Consolas"


def f(tam, forte=False):
    return (FONTE, tam, "bold") if forte else (FONTE, tam)


NIVEL_COR = {"ok": C.ACENTO, "aviso": C.AMARELO, "erro": C.VERMELHO, "info": C.SUAVE}


def cortar(texto, n):
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[:n - 1] + "…"


# ---------------------------------------------------------------- componentes
class Chave(tk.Canvas):
    """Interruptor em pílula (liga/desliga)."""

    def __init__(self, pai, ao_mudar, bg, pequeno=False):
        self.w, self.h = {False: (px(34), px(18)), True: (px(28), px(15)), "mini": (px(22), px(12))}[pequeno]
        super().__init__(pai, width=self.w, height=self.h, bg=bg, highlightthickness=0, cursor="hand2")
        self.ao_mudar = ao_mudar
        self.valor = False
        self.cor_on = C.ACENTO
        self.hover = False
        self.bind("<Button-1>", lambda e: self.ao_mudar(not self.valor))
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.desenhar()

    def _hover(self, v):
        self.hover = v
        self.desenhar()

    def definir(self, valor, cor=None):
        cor = cor or C.ACENTO
        if valor != self.valor or cor != self.cor_on:
            self.valor, self.cor_on = valor, cor
            self.desenhar()

    def desenhar(self):
        self.delete("all")
        w, h = self.w, self.h
        r = h / 2
        trilho = self.cor_on if self.valor else (misturar(C.TRILHO, "#ffffff", 0.08) if self.hover else C.TRILHO)
        self.create_oval(0, 0, h, h, fill=trilho, outline="")
        self.create_oval(w - h, 0, w, h, fill=trilho, outline="")
        self.create_rectangle(r, 0, w - r, h, fill=trilho, outline="")
        m = px(2)
        x = w - h + m if self.valor else m
        self.create_oval(x, m, x + h - 2 * m, h - m, fill="#ffffff" if self.valor else "#c3c8ce", outline="")


class BotaoTexto(tk.Label):
    """Botão plano só de texto/ícone (realça com o mouse)."""

    def __init__(self, pai, texto, comando, bg, fg=None, fg_hover=None, tam=9, forte=False, **kw):
        super().__init__(pai, text=texto, bg=bg, fg=fg or C.SUAVE, font=f(tam, forte), cursor="hand2",
                         padx=kw.pop("padx", px(6)), pady=kw.pop("pady", px(2)), **kw)
        self.comando = comando
        self.fg_normal = fg or C.SUAVE
        self.fg_hover = fg_hover or C.TEXTO
        self.bind("<Enter>", lambda e: self.config(fg=self.fg_hover))
        self.bind("<Leave>", lambda e: self.config(fg=self.fg_normal))
        self.bind("<ButtonRelease-1>", self._soltar)

    def _soltar(self, e):
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.comando()

    def cor(self, fg):
        self.fg_normal = fg
        self.config(fg=fg)


class Dica:
    """Tooltip discreto. `texto` pode ser uma função: aí ele é refeito a cada segundo enquanto a
    dica está aberta (status que muda, como a mana)."""

    def __init__(self, widget, texto, espera=500):
        self.widget, self.texto, self.espera = widget, texto, espera
        self.janela = None
        self.lbl = None
        self._id = None
        self._vivo = None
        widget.bind("<Enter>", self._agendar, add="+")
        widget.bind("<Leave>", self._esconder, add="+")
        widget.bind("<ButtonPress>", self._esconder, add="+")

    def _agendar(self, _):
        self._id = self.widget.after(self.espera, self._mostrar)

    def _texto(self):
        if not callable(self.texto):
            return self.texto
        try:
            return self.texto()
        except Exception:
            return ""

    def _mostrar(self):
        self._id = None
        texto = self._texto()
        if self.janela or not texto:
            return
        x = self.widget.winfo_rootx() + px(6)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + px(4)
        self.janela = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.attributes("-topmost", True)
        tw.configure(bg=C.LINHA)
        self.lbl = tk.Label(tw, text=texto, bg=C.BARRA, fg=C.TEXTO, font=f(8), justify="left",
                            wraplength=px(260), padx=px(8), pady=px(5))
        self.lbl.pack(padx=1, pady=1)
        tw.wm_geometry(f"+{x}+{y}")
        if callable(self.texto):
            self._vivo = self.widget.after(1000, self._refazer)

    def _refazer(self):
        self._vivo = None
        if not self.janela:
            return
        texto = self._texto()
        if not texto:
            return self._esconder()
        if texto != self.lbl.cget("text"):
            self.lbl.config(text=texto)
        self._vivo = self.widget.after(1000, self._refazer)

    def _esconder(self, _=None):
        for nome in ("_id", "_vivo"):
            if getattr(self, nome):
                self.widget.after_cancel(getattr(self, nome))
                setattr(self, nome, None)
        if self.janela:
            self.janela.destroy()
            self.janela = None


class Campo(tk.Frame):
    """Caixa de texto plana. Salva com Enter ou ao sair do campo (mesmo contrato do clássico)."""

    def __init__(self, pai, valor, ao_salvar, dica="", bg=C.CARTAO, largura=6):
        super().__init__(pai, bg=bg)
        self.ao_salvar = ao_salvar
        self.e = tk.Entry(self, width=largura, bg=C.CAMPO, fg=C.TEXTO, insertbackground=C.TEXTO,
                          relief="flat", bd=0, font=f(9), justify="center", highlightthickness=1,
                          highlightbackground=C.LINHA, highlightcolor=C.ACENTO)
        self.e.pack(fill="x", ipady=px(2))
        self.definir(valor)
        self.e.bind("<Return>", lambda ev: self._salvar())
        self.e.bind("<FocusOut>", lambda ev: self._salvar())
        if dica:
            Dica(self.e, dica)

    def definir(self, valor):
        self.e.delete(0, "end")
        self.e.insert(0, "" if valor is None else str(valor))

    def _salvar(self):
        ok, final = self.ao_salvar(self.e.get())
        self.definir(final)
        if ok is None:
            return
        self.e.config(highlightbackground=C.ACENTO if ok else C.VERMELHO)
        self.after(700, lambda: self.e.config(highlightbackground=C.LINHA))


class Rolavel(tk.Frame):
    """Área com rolagem vertical e barra fina que só aparece quando precisa."""

    def __init__(self, pai, bg=C.FUNDO):
        super().__init__(pai, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.barra = tk.Canvas(self, width=px(4), bg=bg, highlightthickness=0, bd=0)
        self.interno = tk.Frame(self.canvas, bg=bg)
        self._janela = self.canvas.create_window(0, 0, window=self.interno, anchor="nw")
        self.canvas.configure(yscrollcommand=self._barra_set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.lo, self.hi = 0.0, 1.0
        self.interno.bind("<Configure>", self._ajustar)
        self.canvas.bind("<Configure>", self._ajustar)
        self.barra.bind("<Configure>", lambda e: self._desenhar_barra())
        self.barra.bind("<B1-Motion>", self._arrastar)
        self.barra.bind("<Button-1>", self._arrastar)
        self.bind_all("<MouseWheel>", self._roda, add="+")

    def _barra_set(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self._desenhar_barra()

    def _desenhar_barra(self):
        self.barra.delete("all")
        h, w = self.barra.winfo_height(), self.barra.winfo_width()
        y0, y1 = self.lo * h, max(self.lo * h + px(20), self.hi * h)
        self.barra.create_rectangle(0, y0, w, min(h, y1), fill=C.TRILHO, outline="")

    def _arrastar(self, ev):
        self.canvas.yview("moveto", max(0.0, ev.y / max(1, self.barra.winfo_height()) - (self.hi - self.lo) / 2))

    def _ajustar(self, _=None):
        self.canvas.itemconfigure(self._janela, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        precisa = self.interno.winfo_reqheight() > self.canvas.winfo_height()
        if precisa and not self.barra.winfo_manager():
            self.barra.pack(side="right", fill="y", padx=(px(3), 0))
        elif not precisa and self.barra.winfo_manager():
            self.barra.pack_forget()
            self.canvas.yview_moveto(0)

    def _roda(self, ev):
        w = self.winfo_containing(ev.x_root, ev.y_root)
        while w is not None and w is not self:
            w = w.master
        if w is self and self.barra.winfo_manager():
            self.canvas.yview_scroll(int(-ev.delta / 120), "units")


class Abas(tk.Frame):
    """Abas só de texto, com um traço embaixo da marcada e o número de funções ligadas."""

    def __init__(self, pai, abas, valor, ao_mudar, bg=C.FUNDO):
        super().__init__(pai, bg=bg)
        self.ao_mudar = ao_mudar
        self.itens = {}
        for i, (chave, texto) in enumerate(abas):
            caixa = tk.Frame(self, bg=bg, cursor="hand2")
            caixa.grid(row=0, column=i, sticky="nsew")
            self.columnconfigure(i, weight=1)
            lbl = tk.Label(caixa, text=texto, bg=bg, font=f(9), cursor="hand2", pady=px(4))
            lbl.pack(fill="x")
            traco = tk.Frame(caixa, height=px(2), bg=bg)
            traco.pack(fill="x", padx=px(6))
            for w in (caixa, lbl, traco):
                w.bind("<Button-1>", lambda e, k=chave: self.escolher(k))
                w.bind("<Enter>", lambda e, k=chave: self._pintar(k, True))
                w.bind("<Leave>", lambda e, k=chave: self._pintar(k, False))
            self.itens[chave] = {"lbl": lbl, "traco": traco, "texto": texto, "n": 0, "bg": bg}
        tk.Frame(self, height=1, bg=C.LINHA).grid(row=1, column=0, columnspan=len(abas), sticky="ew")
        self.valor = None
        self.definir(valor)

    def _pintar(self, chave, hover=False):
        it = self.itens[chave]
        marcada = chave == self.valor
        fg = C.TEXTO if marcada or hover else C.SUAVE
        it["lbl"].config(fg=fg, font=f(9, marcada),
                         text=it["texto"] + (f" {it['n']}" if it["n"] else ""))
        it["traco"].config(bg=C.ACENTO if marcada else it["bg"])

    def definir(self, valor):
        self.valor = valor
        for k in self.itens:
            self._pintar(k)

    def contar(self, chave, n):
        if chave in self.itens and self.itens[chave]["n"] != n:
            self.itens[chave]["n"] = n
            self._pintar(chave)

    def escolher(self, chave):
        if chave != self.valor:
            self.definir(chave)
            self.ao_mudar(chave)


class Seletor(tk.Frame):
    """Opções lado a lado (só uma marcada)."""

    def __init__(self, pai, opcoes, valor, ao_mudar, bg=C.CARTAO):
        super().__init__(pai, bg=C.LINHA)
        self.ao_mudar = ao_mudar
        self.botoes = {}
        for i, (chave, texto) in enumerate(opcoes):
            b = tk.Label(self, text=texto, font=f(8), cursor="hand2", pady=px(3))
            b.grid(row=0, column=i, sticky="nsew", padx=(1 if i == 0 else 0, 1), pady=1)
            self.columnconfigure(i, weight=1, uniform="op")
            b.bind("<Button-1>", lambda e, k=chave: self.escolher(k))
            self.botoes[chave] = b
        self.definir(valor)

    def definir(self, valor):
        self.valor = valor
        for k, b in self.botoes.items():
            b.config(bg=C.TRILHO if k == valor else C.CAMPO, fg=C.TEXTO if k == valor else C.SUAVE,
                     font=f(8, k == valor))

    def escolher(self, chave):
        if chave != self.valor:
            self.definir(chave)
            self.ao_mudar(chave)


def fluir(pai, filhos, largura):
    """Põe os filhos lado a lado e quebra a linha quando não cabem (o painel é estreito)."""
    if largura < 20:
        return
    gx, gy = px(5), px(4)
    linhas, atual, x = [], [], 0
    for w in filhos:
        if isinstance(w, tk.Label):
            w.config(wraplength=largura)
        rw = w.winfo_reqwidth()
        if atual and x + rw > largura:
            linhas.append(atual)
            atual, x = [], 0
        atual.append(w)
        x += rw + gx
    if atual:
        linhas.append(atual)
    y = 0
    for linha in linhas:
        alt = max(w.winfo_reqheight() for w in linha)
        x = 0
        for w in linha:
            w.place(x=x, y=y + (alt - w.winfo_reqheight()) // 2)
            x += w.winfo_reqwidth() + gx
        y += alt + gy
    altura = max(1, y - gy)
    if int(pai.cget("height")) != altura:
        pai.config(height=altura)


# ---------------------------------------------------------------- cartão
class Cartao:
    """Uma função (ou o cartão "Jeito de agir"). Tem duas caras: o cartão do modo completo e a
    linha do modo compacto. Mantém a mesma interface do Cartao clássico que o Painel usa:
    definir_estado, definir_status, atualizar_stats, entradas, aberto, nivel, lbl_status, ponto."""

    def __init__(self, painel, pai, titulo, descricao, linhas, funcao=None, montar_extra=None):
        self.painel, self.funcao, self.linhas = painel, funcao, linhas
        self.nivel = "off"
        self.entradas = {}
        self.aberto = False
        self.texto_status = "desligada"
        self.linha_mini = None

        self.frame = fr = tk.Frame(pai, bg=C.CARTAO, highlightthickness=1, highlightbackground=C.LINHA)
        cab = tk.Frame(fr, bg=C.CARTAO)
        cab.pack(fill="x", padx=px(10), pady=(px(7), px(5)))
        self.ponto = tk.Label(cab, text="●", bg=C.CARTAO, fg=C.APAGADO, font=f(8))
        self.lbl_nome = tk.Label(cab, text=titulo, bg=C.CARTAO, fg=C.TEXTO, font=f(9, True))
        if funcao:
            self.ponto.pack(side="left", padx=(0, px(5)))
        self.lbl_nome.pack(side="left")
        if descricao:
            Dica(self.lbl_nome, descricao)
        if funcao:
            self.chave = Chave(cab, lambda v: painel.alternar(funcao, v), bg=C.CARTAO)
            self.chave.pack(side="right")
        if linhas:
            self.btn_ajustes = BotaoTexto(cab, "⚙", self.alternar_ajustes, bg=C.CARTAO, tam=10,
                                          fg=C.APAGADO)
            self.btn_ajustes.pack(side="right", padx=(0, px(6)))
            Dica(self.btn_ajustes, "Ajustes desta função")

        self.corpo = corpo = tk.Frame(fr, bg=C.CARTAO)
        corpo.pack(fill="x", padx=px(10), pady=(0, px(3)))
        self._quebrar = []
        if funcao:
            self.lbl_status = tk.Label(corpo, text="desligada", bg=C.CARTAO, fg=C.APAGADO, font=f(8),
                                       anchor="w", justify="left")
            self._quebrar.append(self.lbl_status)
            self.lbl_stats = tk.Label(corpo, text="", bg=C.CARTAO, fg=C.APAGADO, font=f(7), anchor="w",
                                      justify="left")
            self._quebrar.append(self.lbl_stats)
            for w in (self.lbl_status, self.lbl_stats):
                Dica(w, self.texto_dica, espera=400)
        else:
            self.lbl_status = tk.Label(corpo)  # o geral não tem status
            d = tk.Label(corpo, text=descricao, bg=C.CARTAO, fg=C.SUAVE, font=f(8), anchor="w",
                         justify="left")
            d.pack(fill="x")
            self._quebrar.append(d)
        corpo.bind("<Configure>", self._ajustar_quebra)
        if montar_extra:
            montar_extra(corpo)

        if not linhas:
            return
        self.ajustes = tk.Frame(fr, bg=C.CARTAO)
        tk.Frame(self.ajustes, height=1, bg=C.LINHA).pack(fill="x", pady=(0, px(6)))
        if funcao and descricao:  # no modo completo a explicação fica junto dos ajustes
            d = tk.Label(self.ajustes, text=descricao, bg=C.CARTAO, fg=C.APAGADO, font=f(8), anchor="w",
                         justify="left")
            d.pack(fill="x", padx=px(10), pady=(0, px(6)))
            self._quebrar.append(d)
        for itens in linhas:
            self._frase(itens)
        aberto = (funcao.chave if funcao else "geral") in painel.cfg["painel_abertos"]
        self.aberto = not aberto
        self.alternar_ajustes(salvar=False)

    def pack(self, **kw):
        self.frame.pack(**kw)

    def _ajustar_quebra(self, ev):
        for lbl in self._quebrar:
            lbl.config(wraplength=max(px(150), ev.width - px(4)))

    def _frase(self, itens):
        if len(itens) == 1 and itens[0].startswith("~"):
            lbl = tk.Label(self.ajustes, text=itens[0][1:], bg=C.CARTAO, fg=C.APAGADO, font=f(7),
                           anchor="w", justify="left")
            lbl.pack(fill="x", padx=px(10), pady=(0, px(5)))
            self._quebrar.append(lbl)
            return
        cfg = self.painel.cfg
        bloco = tk.Frame(self.ajustes, bg=C.CARTAO, height=px(24))
        bloco.pack(fill="x", padx=px(10), pady=(0, px(5)))
        filhos = []
        for item in itens:
            if item in cfg._d and _config.ESQUEMA.get(item, (None, None))[1] is bool:
                c = Chave(bloco, None, bg=C.CARTAO, pequeno="mini")

                def mudar(v, k=item, c=c):
                    ok, final = self.painel.salvar_campo(k, "sim" if v else "não", self.funcao)
                    c.definir(bool(final))
                c.ao_mudar = mudar
                c.definir(bool(cfg.get(item)))
                if cfg.descricao(item):
                    Dica(c, cfg.descricao(item))
                self.entradas[item] = c
                filhos.append(c)
            elif item in cfg._d and not item.startswith("~") and " " not in item:
                c = Campo(bloco, cfg.get(item),
                          lambda texto, k=item: self.painel.salvar_campo(k, texto, self.funcao),
                          bg=C.CARTAO, dica=cfg.descricao(item), largura=J.LARGURA_CAMPO.get(item, 5))
                self.entradas[item] = c
                filhos.append(c)
            elif item:
                filhos.append(tk.Label(bloco, text=item, bg=C.CARTAO, fg=C.SUAVE, font=f(8), anchor="w",
                                       justify="left"))
        bloco.bind("<Configure>", lambda e: fluir(bloco, filhos, e.width))

    def alternar_ajustes(self, salvar=True):
        self.aberto = not self.aberto
        if self.aberto:
            self.ajustes.pack(fill="x", pady=(0, px(6)))
            self.btn_ajustes.cor(C.ACENTO)
        else:
            self.ajustes.pack_forget()
            self.btn_ajustes.cor(C.APAGADO)
        if salvar:
            self.painel.lembrar_abertos()

    # ----- linha do modo compacto -----
    def montar_linha(self, pai):
        f_ = self.funcao
        lin = tk.Frame(pai, bg=C.FUNDO)
        lin.pack(fill="x")
        self.mini_ponto = tk.Label(lin, text="●", bg=C.FUNDO, fg=C.APAGADO, font=f(6), pady=0)
        self.mini_ponto.pack(side="left", padx=(0, px(3)))
        self.mini_chave = Chave(lin, lambda v: self.painel.alternar(f_, v), bg=C.FUNDO, pequeno="mini")
        self.mini_chave.pack(side="right")
        txt = tk.Frame(lin, bg=C.FUNDO)
        txt.pack(side="left", fill="x", expand=True)
        self.mini_nome = tk.Label(txt, text=f_.nome, bg=C.FUNDO, fg=C.SUAVE, font=f(8), anchor="w", pady=0)
        self.mini_nome.pack(fill="x")
        self.mini_status = tk.Label(txt, text="", bg=C.FUNDO, fg=C.APAGADO, font=f(7), anchor="w", pady=0)
        self.linha_mini = lin
        for w in (lin, txt, self.mini_nome, self.mini_status, self.mini_ponto):
            self.painel.arrastavel(w)
        Dica(self.mini_nome, lambda: self.texto_dica() if f_.ligada or self.nivel == "erro"
             else f_.descricao, espera=700)
        Dica(self.mini_status, self.texto_dica, espera=400)
        self._pintar_mini()

    def _mostrar_status(self):
        """No cartão, status e contagem só aparecem com a função ligada (ou parada com erro)."""
        mostrar = self.funcao.ligada or self.nivel == "erro"
        for lbl, tem in ((self.lbl_status, mostrar), (self.lbl_stats, mostrar and self.lbl_stats.cget("text"))):
            if tem and not lbl.winfo_manager():
                if lbl is self.lbl_status and self.lbl_stats.winfo_manager():
                    lbl.pack(fill="x", before=self.lbl_stats)
                else:
                    lbl.pack(fill="x")
            elif not tem and lbl.winfo_manager():
                lbl.pack_forget()

    def _pintar_mini(self):
        if self.funcao:
            self._mostrar_status()
        if not self.linha_mini:
            return
        f_ = self.funcao
        ligada = f_.ligada
        cor = self.ponto.cget("fg")
        self.mini_ponto.config(fg=cor)
        self.mini_chave.definir(ligada, self.chave.cor_on)
        self.mini_nome.config(fg=C.TEXTO if ligada else C.SUAVE)
        mostrar = ligada or self.nivel == "erro"
        if mostrar:
            self.mini_status.config(text=cortar(self.texto_status, 34),
                                    fg=NIVEL_COR.get(self.nivel, C.SUAVE) if self.nivel != "ok" else C.SUAVE)
            if not self.mini_status.winfo_manager():
                self.mini_status.pack(fill="x")
        elif self.mini_status.winfo_manager():
            self.mini_status.pack_forget()

    def texto_dica(self):
        """Dica com o status inteiro (no compacto ele aparece cortado), a contagem e os detalhes
        que a função dá (ex.: em que mana o Conjurar vai conjurar)."""
        fn = self.funcao
        if not fn or not (fn.ligada or self.nivel == "erro"):
            return ""
        linhas = [fn.nome, self.texto_status]
        try:
            linhas += fn.detalhes()
        except Exception:
            pass
        stats = self.lbl_stats.cget("text")
        if stats:
            linhas.append(stats)
        return "\n".join(linhas)

    # ----- interface usada pelo Painel -----
    def definir_estado(self, ligada, nivel=None):
        if not self.funcao:
            return
        if ligada:
            cor = C.AMARELO if self.painel.ctx.pausado.is_set() else C.ACENTO
        elif nivel == "erro":
            cor = C.VERMELHO
        else:
            cor = C.APAGADO
        self.chave.definir(ligada, C.AMARELO if ligada and cor == C.AMARELO else C.ACENTO)
        self.ponto.config(fg=cor)
        self.lbl_nome.config(fg=C.TEXTO)
        self._pintar_mini()

    def definir_status(self, texto, nivel):
        cor = NIVEL_COR.get(nivel, C.SUAVE)
        self.nivel = nivel
        self.texto_status = texto
        self.lbl_status.config(text=texto, fg=C.SUAVE if nivel == "ok" else cor)
        if self.funcao and (self.funcao.ligada or nivel == "erro"):
            self.ponto.config(fg=C.ACENTO if nivel == "ok" else cor)
        self._pintar_mini()

    def atualizar_stats(self):
        fn = self.funcao
        if not fn or not fn.inicio:
            return
        partes = [f"{k} ×{v}" if k.isupper() else f"{k} {v}" for k, v in fn.stats.items()]
        if fn.ligada:
            partes.append(f"há {J.duracao(time.time() - fn.inicio)}")
        self.lbl_stats.config(text="  ·  ".join(partes))
        self._mostrar_status()
        if self.linha_mini and fn.ligada and self.nivel == "ok" and partes:
            self.mini_status.config(text=cortar(self.texto_status + "  ·  " + partes[-1], 36))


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
        self.montar_barra_titulo()
        self.completo = tk.Frame(self.casca, bg=C.FUNDO)
        self.compacto = tk.Frame(self.casca, bg=C.FUNDO)

        # ---- modo completo
        self.montar_rodape()
        self.montar_log()
        self.carregar_perfis()
        self.ultimo_perfil = None
        self.editor_perfil = None
        self.barras_perfis = [BarraPerfis(self, self.completo)]
        self.barras_perfis[0].pack(fill="x", padx=px(8), pady=(px(6), 0))
        self.abas = Abas(self.completo, J.ABAS, self.cfg["painel_aba"], self.mostrar_aba)
        self.abas.pack(fill="x", padx=px(8), pady=(px(2), px(8)))
        self.paginas = {chave: Rolavel(self.completo) for chave, _ in J.ABAS}
        self.aba_atual = None
        for fn in self.funcoes:
            c = Cartao(self, self.paginas[J.aba_de(fn)].interno, fn.nome, fn.descricao, fn.ajustes, fn)
            c.pack(fill="x", pady=(0, px(6)))
            self.cartoes[fn] = c
        ferr = self.paginas["ferramentas"].interno
        self.cartao_geral = Cartao(self, ferr, "Jeito de agir",
                                   "Quanto tempo ele espera antes de apertar ou clicar. Os tempos nunca "
                                   "se repetem iguais, pra não parecer robô.", J.LINHAS_GERAIS,
                                   montar_extra=self.montar_ritmo)
        self.cartao_geral.pack(fill="x", pady=(0, px(6)))
        self.montar_cartao_visual(ferr)
        for chave, _ in J.ABAS:
            if not any(J.aba_de(fn) == chave for fn in self.funcoes) and J.ABA_VAZIA.get(chave):
                self.cartao_vazio(self.paginas[chave].interno, J.ABA_VAZIA[chave])
        self.mostrar_aba(self.cfg["painel_aba"] if self.cfg["painel_aba"] in self.paginas else "treino",
                         salvar=False)

        # ---- modo compacto
        self.montar_compacto()

        self.compacto_ligado = None
        self.definir_modo(bool(self.cfg["painel_compacto"]), salvar=False)
        self.aplicar_alpha()
        self.contar_ligadas()
        self.registrar_hotkey()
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
        try:
            self.raiz.attributes("-alpha", a)
        except tk.TclError:
            pass
        if hasattr(self, "btn_alpha"):
            pct = "" if getattr(self, "compacto_ligado", False) else f" {round(self.cfg['painel_alpha'] * 100)}%"
            self.btn_alpha.config(text="◐" + pct)

    def mudar_alpha(self, passo=None, valor=None):
        atual = float(self.cfg["painel_alpha"])
        if valor is None:
            if passo is None:  # clique: vai para o próximo da lista (dá a volta)
                prox = [a for a in ALPHAS if a < atual - 0.001]
                valor = prox[0] if prox else ALPHAS[0]
            else:
                valor = round(atual + passo, 2)
        self.cfg.definir("painel_alpha", valor)
        self._mouse_dentro = False  # mostra já como fica de longe
        self.aplicar_alpha()

    # ---------- montagem ----------
    def montar_barra_titulo(self):
        b = tk.Frame(self.casca, bg=C.BARRA)
        b.pack(fill="x")
        self.barra_titulo = b
        self.ponto_geral = tk.Label(b, text="●", bg=C.BARRA, fg=C.APAGADO, font=f(9))
        self.ponto_geral.pack(side="left", padx=(px(8), px(4)))
        self.lbl_titulo = tk.Label(b, text="Auxiliador", bg=C.BARRA, fg=C.TEXTO, font=f(9, True))
        self.lbl_titulo.pack(side="left")
        self.pilula = tk.Label(b, text="", bg=C.BARRA, fg=C.APAGADO, font=f(8))
        self.pilula.pack(side="left", padx=(px(8), 0))
        for w in (b, self.ponto_geral, self.lbl_titulo, self.pilula):
            self.arrastavel(w)
            w.bind("<MouseWheel>", lambda e: self.mudar_alpha(0.05 if e.delta > 0 else -0.05))

        fechar = BotaoTexto(b, "✕", self.fechar, bg=C.BARRA, fg=C.APAGADO, fg_hover=C.VERMELHO, tam=9)
        fechar.pack(side="right", padx=(0, px(4)))
        Dica(fechar, "Fechar o painel (desliga tudo)")
        mini = BotaoTexto(b, "—", self.minimizar, bg=C.BARRA, fg=C.APAGADO, tam=8)
        mini.pack(side="right")
        Dica(mini, "Minimizar")
        self.btn_modo = BotaoTexto(b, "▭", lambda: self.definir_modo(not self.compacto_ligado), bg=C.BARRA,
                                   fg=C.APAGADO, tam=10)
        self.btn_modo.pack(side="right")
        Dica(self.btn_modo, "Modo compacto / completo")
        self.btn_topo = BotaoTexto(b, "📌", self.alternar_topo, bg=C.BARRA, tam=8)
        self.btn_topo.pack(side="right")
        Dica(self.btn_topo, "Sempre por cima do jogo")
        self.btn_alpha = BotaoTexto(b, "◐", lambda: self.mudar_alpha(), bg=C.BARRA, fg=C.APAGADO, tam=8)
        self.btn_alpha.pack(side="right")
        self.btn_alpha.bind("<MouseWheel>", lambda e: self.mudar_alpha(0.05 if e.delta > 0 else -0.05))
        self.btn_alpha.bind("<Button-3>", lambda e: self.mudar_alpha(valor=1.0))
        Dica(self.btn_alpha, "Transparência quando o mouse sai do painel.\nClique: troca · roda do mouse: "
                             "ajuste fino · botão direito: opaco")
        self._texto_topo()

    def montar_rodape(self):
        r = tk.Frame(self.completo, bg=C.BARRA)
        r.pack(side="bottom", fill="x")
        self.rodape = r
        self.lbl_helper = tk.Label(r, text="", bg=C.BARRA, fg=C.APAGADO, font=f(8))
        self.lbl_helper.pack(side="left", padx=(px(8), 0), pady=px(3))
        self.arrastavel(r)
        self.arrastavel(self.lbl_helper)
        grip = tk.Label(r, text="◢", bg=C.BARRA, fg=C.TRILHO, font=f(8), cursor="size_nw_se" if sys.platform == "win32" else "bottom_right_corner")
        grip.pack(side="right", anchor="se")
        grip.bind("<ButtonPress-1>", self._redim_ini)
        grip.bind("<B1-Motion>", self._redim_mov)
        grip.bind("<ButtonRelease-1>", lambda e: self._guardar_geometria())
        self.btn_registro = BotaoTexto(r, "registro ▴", self.alternar_registro, bg=C.BARRA, tam=8)
        self.btn_registro.pack(side="right")
        BotaoTexto(r, "desligar tudo", self.desligar_tudo, bg=C.BARRA, tam=8,
                   fg_hover=C.VERMELHO).pack(side="right")
        self.btn_pausa = BotaoTexto(r, "pausar", self.alternar_pausa, bg=C.BARRA, tam=8)
        self.btn_pausa.pack(side="right")
        Dica(self.btn_pausa, "Pausa/retoma tudo que estiver ligado (também pela tecla de pausa).")

    def _redim_ini(self, e):
        self._redim = (e.x_root, e.y_root, self.raiz.winfo_width(), self.raiz.winfo_height())

    def _redim_mov(self, e):
        x0, y0, w0, h0 = self._redim
        w = max(px(300), w0 + e.x_root - x0)
        h = max(px(260), h0 + e.y_root - y0)
        self.raiz.geometry(f"{w}x{h}")

    def montar_log(self):
        caixa = tk.Frame(self.completo, bg=C.FUNDO)
        caixa.pack(side="bottom", fill="x")
        self.caixa_log = caixa
        self.lbl_ultimo = tk.Label(caixa, text="", bg=C.FUNDO, fg=C.APAGADO, font=f(8), anchor="w")
        self.lbl_ultimo.pack(fill="x", padx=px(10), pady=(px(2), px(3)))
        self.lbl_ultimo.bind("<Button-1>", lambda e: self.alternar_registro())
        self.lbl_ultimo.config(cursor="hand2")
        self.area_log = tk.Frame(caixa, bg=C.FUNDO)
        self.txt = tk.Text(self.area_log, bg=C.CAMPO, fg=C.TEXTO, relief="flat", bd=0, font=(MONO, 8),
                           height=7, state="disabled", wrap="word", padx=px(6), pady=px(4),
                           highlightthickness=0, cursor="arrow")
        self.txt.pack(fill="x", padx=px(8), pady=(0, px(4)))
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

    def _mostrar_registro(self):
        if self.registro_aberto:
            self.lbl_ultimo.pack_forget()
            self.area_log.pack(fill="x", pady=(px(4), 0))
            self.btn_registro.config(text="registro ▾")
            self.txt.see("end")
        else:
            self.area_log.pack_forget()
            self.lbl_ultimo.pack(fill="x", padx=px(10), pady=(px(2), px(3)))
            self.btn_registro.config(text="registro ▴")

    def lembrar_abertos(self):
        abertos = [fn.chave for fn, c in self.cartoes.items() if c.aberto]
        if self.cartao_geral.aberto:
            abertos.append("geral")
        if getattr(self, "registro_aberto", False):
            abertos.append("registro")
        self.cfg.definir("painel_abertos", abertos)

    def mostrar_aba(self, chave, salvar=True):
        if self.aba_atual == chave:
            return
        if self.aba_atual:
            self.paginas[self.aba_atual].pack_forget()
        self.paginas[chave].pack(fill="both", expand=True, padx=(px(8), px(6)), pady=(0, px(4)))
        self.aba_atual = chave
        self.abas.definir(chave)
        if salvar:
            self.cfg.definir("painel_aba", chave)

    def cartao_vazio(self, pai, texto):
        lbl = tk.Label(pai, text=texto, bg=C.FUNDO, fg=C.APAGADO, font=f(8), anchor="w", justify="left",
                       padx=px(4), pady=px(10))
        lbl.pack(fill="x")
        pai.bind("<Configure>", lambda e: lbl.config(wraplength=max(px(150), e.width - px(10))), add="+")

    def montar_ritmo(self, pai):
        ritmo = self.cfg["ritmo"]
        Seletor(pai, J.RITMOS, ritmo, self.mudar_ritmo).pack(fill="x", pady=(px(8), px(4)))
        self.lbl_ritmo = tk.Label(pai, text=J.RITMO_TEXTO[ritmo], bg=C.CARTAO, fg=C.SUAVE, font=f(8),
                                  anchor="w", justify="left")
        self.lbl_ritmo.pack(fill="x")
        pai.bind("<Configure>", lambda e: self.lbl_ritmo.config(wraplength=max(px(150), e.width - px(4))),
                 add="+")
        self.lbl_sessao = tk.Label(pai, text="", bg=C.CARTAO, fg=C.APAGADO, font=f(7), anchor="w",
                                   justify="left")
        self.lbl_sessao.pack(fill="x", pady=(px(6), 0))
        pai.bind("<Configure>", lambda e: self.lbl_sessao.config(wraplength=max(px(150), e.width - px(4))),
                 add="+")

    def montar_cartao_visual(self, pai):
        fr = tk.Frame(pai, bg=C.CARTAO, highlightthickness=1, highlightbackground=C.LINHA)
        fr.pack(fill="x", pady=(0, px(6)))
        tk.Label(fr, text="Visual", bg=C.CARTAO, fg=C.TEXTO, font=f(10, True), anchor="w").pack(
            fill="x", padx=px(10), pady=(px(7), px(2)))
        corpo = tk.Frame(fr, bg=C.CARTAO)
        corpo.pack(fill="x", padx=px(10), pady=(0, px(8)))

        lin = tk.Frame(corpo, bg=C.CARTAO)
        lin.pack(fill="x", pady=(px(2), px(4)))
        tk.Label(lin, text="Opaco com o mouse em cima", bg=C.CARTAO, fg=C.SUAVE, font=f(8)).pack(side="left")
        ch = Chave(lin, None, bg=C.CARTAO, pequeno=True)

        def opaco(v):
            self.cfg.definir("painel_opaco_mouse", v)
            ch.definir(v)
            self.aplicar_alpha()
        ch.ao_mudar = opaco
        ch.definir(bool(self.cfg["painel_opaco_mouse"]))
        ch.pack(side="right")

        lin = tk.Frame(corpo, bg=C.CARTAO)
        lin.pack(fill="x", pady=(0, px(4)))
        tk.Label(lin, text="Transparência longe do mouse", bg=C.CARTAO, fg=C.SUAVE, font=f(8)).pack(side="left")
        opcoes = [(str(a), f"{round(a * 100)}%") for a in (1.0, 0.85, 0.7, 0.55, 0.4)]
        atual = min(opcoes, key=lambda o: abs(float(o[0]) - self.cfg["painel_alpha"]))[0]
        self.sel_alpha = Seletor(corpo, opcoes, atual, lambda v: self.mudar_alpha(valor=float(v)))
        self.sel_alpha.pack(fill="x", pady=(0, px(6)))

        lin = tk.Frame(corpo, bg=C.CARTAO)
        lin.pack(fill="x", pady=(0, px(4)))
        tk.Label(lin, text="Ao abrir, religar o que estava ligado", bg=C.CARTAO, fg=C.SUAVE,
                 font=f(8)).pack(side="left")
        ch_rel = Chave(lin, None, bg=C.CARTAO, pequeno=True)

        def religar(v):
            self.cfg.definir("painel_religar", v)
            ch_rel.definir(v)
        ch_rel.ao_mudar = religar
        ch_rel.definir(bool(self.cfg["painel_religar"]))
        ch_rel.pack(side="right")
        Dica(ch_rel, "Quando você fecha o painel com funções ligadas, ao abrir de novo ele religa as "
                     "mesmas assim que achar o jogo. Cavebot, Gravar rota, Kite e Ciclo offline nunca "
                     "religam sozinhos.")


    def montar_compacto(self):
        # rodapé primeiro (fica preso embaixo); a lista rola quando passa de painel_mini_altura
        r = tk.Frame(self.compacto, bg=C.BARRA)
        r.pack(fill="x", side="bottom")
        self.rodape_mini = r
        self.arrastavel(r)
        self.btn_pausa_mini = BotaoTexto(r, "pausar", self.alternar_pausa, bg=C.BARRA, tam=7)
        self.btn_pausa_mini.pack(side="left", padx=(px(4), 0))
        BotaoTexto(r, "desligar tudo", self.desligar_tudo, bg=C.BARRA, tam=7,
                   fg_hover=C.VERMELHO).pack(side="left")
        grip = tk.Label(r, text="⇕", bg=C.BARRA, fg=C.APAGADO, font=f(8),
                        cursor="sb_v_double_arrow")
        grip.pack(side="right", padx=(0, px(4)))
        grip.bind("<ButtonPress-1>", self._altura_ini)
        grip.bind("<B1-Motion>", self._altura_mov)
        grip.bind("<ButtonRelease-1>", lambda e: self.cfg.definir("painel_mini_altura", self._altura_lista))
        Dica(grip, "Arraste para cima/baixo: muda a altura da lista")
        self.lbl_ultimo_mini = tk.Label(self.compacto, text="", bg=C.FUNDO, fg=C.APAGADO, font=f(7),
                                        anchor="w")
        self.lbl_ultimo_mini.pack(fill="x", side="bottom", padx=px(8), pady=(0, px(1)))
        self.arrastavel(self.lbl_ultimo_mini)

        self.rol_mini = Rolavel(self.compacto)
        self.rol_mini.canvas.config(height=px(40), width=px(150))  # o tamanho vem da janela
        self.rol_mini.pack(fill="both", expand=True, padx=(px(8), px(3)), pady=(px(2), px(3)))
        corpo = self.rol_mini.interno
        self.arrastavel(corpo)
        self.arrastavel(self.rol_mini.canvas)
        barra = BarraPerfis(self, corpo, tam=7)
        barra.pack(fill="x", pady=(px(3), px(1)))
        self.barras_perfis.append(barra)
        for chave, nome in J.ABAS:
            fns = [fn for fn in self.funcoes if J.aba_de(fn) == chave]
            if not fns:
                continue
            t = tk.Label(corpo, text=nome.upper(), bg=C.FUNDO, fg=C.APAGADO, font=f(6, True), anchor="w",
                         pady=0)
            t.pack(fill="x", pady=(px(3), 0))
            self.arrastavel(t)
            for fn in fns:
                self.cartoes[fn].montar_linha(corpo)
        self._altura_lista = int(self.cfg["painel_mini_altura"])

    def _altura_ini(self, e):
        self._altura_arraste = (e.y_root, self._altura_lista)

    def _altura_mov(self, e):
        y0, a0 = self._altura_arraste
        self._altura_lista = max(px(90), min(px(1400), a0 + e.y_root - y0))
        self._ajustar_altura_mini()

    def _altura_compacto(self):
        """Altura da janela no compacto: a lista ocupa só o que precisa, até painel_mini_altura
        (o resto rola). Não mexe na altura do canvas: isso fazia o Tk ficar recalculando sem fim."""
        cheia = self.rol_mini.interno.winfo_reqheight()  # sem update_idletasks: travava o Tk aqui
        lista = max(px(40), min(cheia, getattr(self, "_altura_lista", px(210))))
        fixos = (self.barra_titulo.winfo_reqheight() + self.rodape_mini.winfo_reqheight()
                 + self.lbl_ultimo_mini.winfo_reqheight() + px(2) + px(3) + px(1))
        return lista + fixos + 2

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
            self.compacto.pack(fill="both", expand=True)
            self.btn_modo.config(text="▤")
        else:
            self.compacto.pack_forget()
            self.pilula.pack(side="left", padx=(px(8), 0), after=self.lbl_titulo)
            self.completo.pack(fill="both", expand=True)
            self.btn_modo.config(text="▭")
        self.raiz.geometry(self._geometria_inicial())
        if hasattr(self, "btn_alpha"):
            self.aplicar_alpha()
        if compacto:  # a altura certa só se sabe depois que o Tk montar a lista
            self.raiz.after(80, self._ajustar_altura_mini)
        if salvar:
            self.cfg.definir("painel_compacto", compacto)

    def _geometria_inicial(self):
        sw, sh = self.raiz.winfo_screenwidth(), self.raiz.winfo_screenheight()
        areas = S.monitores() or [(0, 0, sw, sh)]
        if self.compacto_ligado:
            w = px(215)
            h = self._altura_compacto()
            x, y = sw - w - px(30), px(80)
            try:
                _, x, y = self.cfg["painel_geometria_mini"].replace("+", " ").split()
                x, y = int(x), int(y)
            except (ValueError, AttributeError):
                pass
            x, y, w, h = S.encaixar(x, y, w, h, areas, borda=px(80), h_min=min(h, px(90)))
            return f"{w}x{h}+{x}+{y}"
        try:
            tam, x, y = self.cfg["painel_geometria"].replace("+", " ").split()
            w, h = map(int, tam.split("x"))
            x, y = int(x), int(y)
            if w >= px(300) and h >= px(260):
                x, y, w, h = S.encaixar(x, y, w, h, areas, borda=px(100), h_min=px(260))
                return f"{w}x{h}+{x}+{y}"
        except (ValueError, AttributeError):
            pass
        w, h = px(380), min(px(560), sh - px(120))
        return f"{w}x{h}+{max(0, sw - w - px(30))}+{px(60)}"

    def _guardar_geometria(self):
        try:
            if self.compacto_ligado:
                self.cfg.definir("painel_geometria_mini", f"+{self.raiz.winfo_x()}+{self.raiz.winfo_y()}")
            else:
                self.cfg.definir("painel_geometria", self.raiz.geometry())
        except Exception:
            pass

    def _ajustar_altura_mini(self):
        if self.compacto_ligado and not self._arraste:
            h = self._altura_compacto()
            if abs(h - self.raiz.winfo_height()) > 1:
                self.raiz.geometry(f"{px(215)}x{h}")

    # ---------- estado ----------
    def contar_ligadas(self):
        for chave, _ in J.ABAS:
            self.abas.contar(chave, sum(1 for fn in self.funcoes if fn.ligada and J.aba_de(fn) == chave))
        n = sum(1 for fn in self.funcoes if fn.ligada)
        pausado = self.ctx.pausado.is_set()
        if n and pausado:
            texto, cor = "pausado", C.AMARELO
        elif n:
            texto, cor = f"{n} {'ligada' if n == 1 else 'ligadas'}", C.ACENTO
        else:
            texto, cor = "tudo desligado", C.APAGADO
        self.lbl_helper.config(text=texto, fg=cor if n else C.APAGADO)
        self.ponto_geral.config(fg=cor)
        for c in self.cartoes.values():
            c._pintar_mini()
        for b in getattr(self, "barras_perfis", ()):
            b.pintar()
        self._ajustar_altura_mini()

    # ---------- perfis ----------
    def atualizar_perfis(self):
        for b in self.barras_perfis:
            b.refazer()
        self.raiz.after(80, self._ajustar_altura_mini)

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
            b.cor(C.AMARELO if pausado else C.SUAVE)
        for fn, c in self.cartoes.items():
            c.definir_estado(fn.ligada)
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

    def registrar_hotkey(self):
        super().registrar_hotkey()
        texto = self.lbl_sessao.cget("text").replace("helper do Medivia", "").strip(" ·")
        self.lbl_sessao.config(text=("Teclas globais: " + texto) if texto else "")

    def escrever_log(self, msg, nivel="info"):
        super().escrever_log(msg, nivel)
        cor = NIVEL_COR.get(nivel, C.APAGADO) if nivel != "info" else C.APAGADO
        linha = time.strftime("%H:%M ") + msg
        self.lbl_ultimo.config(text=cortar(linha, 70), fg=cor)
        self.lbl_ultimo_mini.config(text=cortar(linha, 44), fg=cor)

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

