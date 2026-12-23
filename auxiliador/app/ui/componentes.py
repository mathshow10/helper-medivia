"""Peças da tela do painel: cores, fontes, interruptor, campo, dica, marca (liga/desliga pequeno), barra
deslizante, escolha e lista. Nada aqui sabe das funções do helper; a montagem fica em minimal.py e as
janelas de ajustes em editores.py."""
import tkinter as tk

from .widgets import misturar, px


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
        # pela janela principal: o campo pode ser destruído (janela de ajustes fechada) antes disso
        self.nametowidget(".").after(700, lambda: self.e.winfo_exists() and self.e.config(highlightbackground=C.LINHA))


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


class Marca(tk.Frame):
    """Quadradinho de ligar/desligar com o nome do lado (o liga/desliga das caixas e do compacto)."""

    def __init__(self, pai, texto, ao_mudar, bg=C.CARTAO, tam=9, forte=False):
        super().__init__(pai, bg=bg, cursor="hand2")
        self.ao_mudar, self.valor, self.cor, self.fraca = ao_mudar, False, C.ACENTO, False
        self.lado = px(13)
        self.q = tk.Canvas(self, width=self.lado, height=self.lado, bg=bg, highlightthickness=0)
        self.q.pack(side="left", padx=(0, px(4)))
        self.lbl = tk.Label(self, text=texto, bg=bg, fg=C.TEXTO, font=f(tam, forte), pady=0, padx=0)
        self.lbl.pack(side="left")
        for w in (self, self.q, self.lbl):
            w.bind("<Button-1>", lambda e: self.ao_mudar(not self.valor))
        self.desenhar()

    def ao_passar(self, comando):
        for w in (self, self.q, self.lbl):
            w.bind("<Enter>", lambda e: comando(), add="+")

    def direito(self, comando):
        for w in (self, self.q, self.lbl):
            w.bind("<Button-3>", lambda e: comando(), add="+")

    def definir(self, valor, cor=None, fraca=None):
        novo = (bool(valor), cor or C.ACENTO, self.fraca if fraca is None else fraca)
        if novo != (self.valor, self.cor, self.fraca):
            self.valor, self.cor, self.fraca = novo
            self.desenhar()

    def desenhar(self):
        q, n = self.q, self.lado
        q.delete("all")
        cor = misturar(self.cor, C.CARTAO, 0.55) if self.fraca else self.cor
        if self.valor:
            q.create_rectangle(0, 0, n - 1, n - 1, fill=cor, outline=cor)
            q.create_line(n * .22, n * .52, n * .42, n * .72, n * .78, n * .28, fill="#ffffff", width=max(1, px(2)))
        else:
            borda = C.VERMELHO if self.cor == C.VERMELHO else "#4a525c"
            q.create_rectangle(0, 0, n - 1, n - 1, fill=C.CAMPO, outline=borda)
        self.lbl.config(fg=C.VERMELHO if self.cor == C.VERMELHO else (C.SUAVE if self.fraca else C.TEXTO))


class Deslizante(tk.Canvas):
    """Barra deslizante (opacidade, volume). `ao_mover(v)` enquanto arrasta, `ao_soltar(v)` no fim."""

    def __init__(self, pai, de, ate, valor, ao_mover, ao_soltar, bg=C.CARTAO, largura=80):
        super().__init__(pai, width=px(largura), height=px(14), bg=bg, highlightthickness=0, cursor="hand2")
        self.de, self.ate, self.valor = de, ate, valor
        self.ao_mover, self.ao_soltar = ao_mover, ao_soltar
        self.arrastando = False
        self.bind("<Button-1>", self._mover)
        self.bind("<B1-Motion>", self._mover)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Configure>", lambda e: self.desenhar())

    def _mover(self, e):
        self.arrastando = True
        r = px(6)
        t = (e.x - r) / max(1, self.winfo_width() - 2 * r)
        self.definir(round(self.de + max(0.0, min(1.0, t)) * (self.ate - self.de)))
        self.ao_mover(self.valor)

    def _soltar(self, _):
        self.arrastando = False
        self.ao_soltar(self.valor)

    def definir(self, valor):
        self.valor = max(self.de, min(self.ate, valor))
        self.desenhar()

    def desenhar(self):
        self.delete("all")
        w, h, r = max(self.winfo_width(), px(20)), px(14), px(6)
        x = r + (self.valor - self.de) / max(1, self.ate - self.de) * (w - 2 * r)
        m = h // 2
        self.create_line(r, m, w - r, m, fill=C.TRILHO, width=px(4), capstyle="round")
        self.create_line(r, m, x, m, fill=C.ACENTO, width=px(4), capstyle="round")
        self.create_oval(x - px(5), m - px(5), x + px(5), m + px(5), fill="#ffffff", outline="")


class Botao(BotaoTexto):
    """Botão com fundo e contorno (os da caixa e das janelas de ajustes)."""

    def __init__(self, pai, texto, comando, bg="#262b32", fg=C.TEXTO, **kw):
        kw.setdefault("padx", px(7))
        super().__init__(pai, texto, comando, bg=bg, fg=fg, fg_hover="#ffffff", highlightthickness=1,
                         highlightbackground="#3b424c", **{"tam": 8, "pady": px(1), **kw})


class Escolha(tk.Label):
    """Lista de escolha: mostra a opção atual e abre um menu. `opcoes`: [(valor, texto)]."""

    def __init__(self, pai, opcoes, valor, ao_mudar, largura=18):
        super().__init__(pai, bg=C.CAMPO, fg=C.TEXTO, font=f(8), anchor="w", width=largura, cursor="hand2",
                         padx=px(5), pady=px(1), highlightthickness=1, highlightbackground="#39404a")
        self.ao_mudar = ao_mudar
        self.opcoes, self.valor = [], None
        self.trocar(opcoes, valor)
        self.bind("<Button-1>", self._abrir)
        self.bind("<Configure>", lambda e: self.definir(self.valor))

    def trocar(self, opcoes, valor):
        self.opcoes = list(opcoes)
        self.definir(valor)

    def definir(self, valor):
        self.valor = valor
        texto = next((t for v, t in self.opcoes if v == valor), "escolher…")
        letras = max(int(self.cget("width")), self.winfo_width() // px(6))   # esticada na linha, cabe mais
        self.config(text=cortar(texto, max(6, letras - 2)) + " ▾")

    def _abrir(self, _):
        m = tk.Menu(self, tearoff=0, bg=C.CARTAO, fg=C.TEXTO, activebackground="#24402f",
                    activeforeground="#ffffff", bd=0, font=f(9))
        for v, t in self.opcoes:
            m.add_command(label=t, command=lambda v=v: self.escolher(v))
        m.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())

    def escolher(self, valor):
        self.definir(valor)
        self.ao_mudar(valor)


class Lista(tk.Listbox):
    """Lista de linhas de texto; `marcar(i)` pinta de verde a linha que está valendo."""

    def __init__(self, pai, altura=4, largura=20):
        super().__init__(pai, height=altura, width=largura, bg=C.CAMPO, fg=C.TEXTO, font=f(8), relief="flat", bd=0,
                         highlightthickness=1, highlightbackground="#39404a", highlightcolor="#39404a",
                         selectbackground="#24402f", selectforeground="#ffffff", activestyle="none",
                         exportselection=False)
        self.linhas, self.marcada = None, None

    def definir(self, linhas):
        linhas = list(linhas)
        if linhas == self.linhas:
            return
        y, sel = self.yview()[0], self.curselection()
        self.delete(0, "end")
        for t in linhas:
            self.insert("end", " " + t)
        self.linhas, self.marcada = linhas, None
        if sel and sel[0] < len(linhas):
            self.selection_set(sel[0])
        self.yview_moveto(y)

    def marcar(self, i):
        if i == self.marcada:
            return
        for j, cor in ((self.marcada, C.CAMPO), (i, "#24402f")):
            if j is not None and 0 <= j < self.size():
                self.itemconfig(j, background=cor)
        self.marcada = i
        if i is not None and 0 <= i < self.size():
            self.see(i)

    def escolhida(self):
        s = self.curselection()
        return s[0] if s else None
