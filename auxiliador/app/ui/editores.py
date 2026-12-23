"""Janelas de ajustes do painel: a da engrenagem de cada função, a dos ajustes gerais, a da magia de área em
ordem, a das ações nos pontos da rota e a dos atalhos (com o que cada alarme faz)."""
import tkinter as tk

from .. import config as _config
from . import janela as J
from .componentes import (C, Botao, Campo, Dica, Escolha, Lista, Marca, Seletor, f, fluir)
from .widgets import px

ACOES_PONTO = [("passar", "Só passar"), ("escada", "Escada ou buraco"), ("porta", "Abrir porta"),
               ("esperar", "Esperar"), ("falar", "Falar"), ("tecla", "Apertar tecla"), ("ir", "Ir para o ponto")]
ACOES_ALARME = [("tocar", "só tocar"), ("pausar_cavebot", "tocar e parar o Cavebot"),
                ("pausar_tudo", "tocar e parar tudo, menos a cura")]

ALARMES_COM_ACAO = ("aviso_player_acao", "aviso_msg_acao", "aviso_atacou_acao", "aviso_item_acao")


def texto_ponto(p):
    from ..funcoes import cavebot
    acao = p["acao"] if p["acao"].get("tipo", "passar") != "passar" else None
    return f"{p['n']} · andar {p['andar']}" + (f" · {cavebot.texto_acao(acao)}" if acao else "")


class Janela:
    """Janelinha de ajustes: por cima do painel, fecha com Esc."""

    def __init__(self, painel, titulo):
        self.painel, self.cfg = painel, painel.cfg
        self.top = t = tk.Toplevel(painel.raiz)
        t.withdraw()
        t.title(titulo)
        t.configure(bg=C.FUNDO)
        t.attributes("-topmost", True)
        t.resizable(False, False)
        t.protocol("WM_DELETE_WINDOW", self.fechar)
        t.bind("<Escape>", lambda e: self.fechar())
        self.corpo = tk.Frame(t, bg=C.FUNDO)
        self.corpo.pack(fill="both", expand=True, padx=px(12), pady=px(10))

    def mostrar(self):
        """Abre do lado do painel (ou por cima dele, se não couber na tela)."""
        t, r = self.top, self.painel.raiz
        t.update_idletasks()
        x = r.winfo_rootx() - t.winfo_reqwidth() - px(8)
        if x < r.winfo_vrootx():
            x = r.winfo_rootx() + px(20)
        alto = r.winfo_vrooty() + r.winfo_vrootheight() - t.winfo_reqheight() - px(60)
        t.geometry(f"+{x}+{max(r.winfo_vrooty(), min(r.winfo_rooty(), alto))}")
        if r.state() != "withdrawn":
            t.deiconify()

    def fechar(self):
        w = self.top.focus_get() if self.top.winfo_exists() else None
        if isinstance(w, tk.Entry) and isinstance(w.master, Campo) and w.winfo_toplevel() is self.top:
            w.master._salvar()      # o campo que estava sendo editado salva antes de sumir
        self.top.destroy()

    # ----- peças -----
    def caixa(self, titulo=None, pai=None):
        cx = tk.Frame(pai or self.corpo, bg=C.CARTAO, highlightthickness=1, highlightbackground=C.LINHA)
        cx.pack(fill="both", expand=True, pady=(0, px(8)))
        d = tk.Frame(cx, bg=C.CARTAO)
        d.pack(fill="both", expand=True, padx=px(10), pady=px(6))
        if titulo:
            tk.Label(d, text=titulo.upper(), bg=C.CARTAO, fg=C.TEXTO, font=f(9, True), anchor="w").pack(fill="x")
        return d

    @staticmethod
    def linha(pai, bg=C.CARTAO):
        lin = tk.Frame(pai, bg=bg)
        lin.pack(fill="x", pady=(px(3), 0))
        return lin

    @staticmethod
    def texto(pai, texto, largura=0, cor=C.SUAVE):
        lbl = tk.Label(pai, text=texto, bg=pai.cget("bg"), fg=cor, font=f(8), anchor="w", width=largura)
        lbl.pack(side="left", padx=(0, px(4)))
        return lbl

    @staticmethod
    def entrada(pai, valor, largura, expandir=False):
        e = tk.Entry(pai, width=largura, bg=C.CAMPO, fg=C.TEXTO, insertbackground=C.TEXTO, relief="flat", font=f(9),
                     highlightthickness=1, highlightbackground="#39404a", highlightcolor=C.ACENTO)
        e.insert(0, str(valor))
        e.pack(side="left", padx=(0, px(4)), ipady=px(1), fill="x", expand=expandir)
        return e

    def nota(self, pai, texto, cor=C.SUAVE, largura=460):
        lbl = tk.Label(pai, text=texto, bg=pai.cget("bg"), fg=cor, font=f(8), anchor="w", justify="left",
                       wraplength=px(largura))
        lbl.pack(fill="x", pady=(px(3), 0))
        return lbl


# ---------------------------------------------------------------- engrenagem
class Frases:
    """Desenha as linhas de `ajustes` de uma função: textos com os campos e liga/desliga no meio."""

    def frases(self, pai, linhas, dono, funcao):
        for itens in linhas:
            if len(itens) == 1 and itens[0].startswith("~"):
                self.nota(pai, itens[0][1:], C.APAGADO, 490)
                continue
            bloco = tk.Frame(pai, bg=C.CARTAO, height=px(24), width=px(490))
            bloco.pack(fill="x", pady=(px(4), 0))
            filhos = [self.peca(bloco, item, dono, funcao) for item in itens if item]
            bloco.update_idletasks()    # só depois disto o Tk sabe o tamanho das peças
            fluir(bloco, filhos, px(490))

    def peca(self, bloco, item, dono, funcao):
        esquema = _config.ESQUEMA.get(item)
        if esquema is None or " " in item:
            return tk.Label(bloco, text=item, bg=C.CARTAO, fg=C.SUAVE, font=f(8), anchor="w", justify="left")
        painel = self.painel
        if item in ALARMES_COM_ACAO:
            e = Escolha(bloco, ACOES_ALARME, painel.cfg.get(item), lambda v, k=item: painel.salvar_campo(k, v, funcao),
                        largura=24)
            return e
        if esquema[1] is bool:
            def mudar(v, k=item):
                _, final = painel.salvar_campo(k, v, funcao)
                w.definir(bool(final))
            w = Marca(bloco, "", mudar)
            w.definir(bool(painel.cfg.get(item)))
            Dica(w.q, painel.cfg.descricao(item))
        else:
            w = Campo(bloco, painel.cfg.get(item), lambda t, k=item: painel.salvar_campo(k, t, funcao),
                      dica=painel.cfg.descricao(item), largura=J.LARGURA_CAMPO.get(item, 5))
        from .minimal import Espelho
        dono.entradas.setdefault(item, Espelho()).pecas.append(w)
        return w


class Ajustes(Frases, Janela):
    def __init__(self, painel, cartao):
        fn = cartao.funcao
        super().__init__(painel, fn.nome)
        cx = self.caixa(fn.nome)
        self.nota(cx, fn.descricao, largura=490)
        self.frases(cx, fn.ajustes, cartao, fn)
        self.mostrar()


class Geral(Frases, Janela):
    def __init__(self, painel):
        super().__init__(painel, "Ajustes gerais")
        cx = self.caixa("Jeito de agir")
        self.nota(cx, "Quanto tempo ele espera antes de apertar ou clicar. Os tempos nunca se repetem iguais, pra "
                      "não parecer robô.", largura=490)
        ritmo = self.cfg["ritmo"]
        Seletor(cx, J.RITMOS, ritmo, painel.mudar_ritmo).pack(fill="x", pady=(px(6), px(2)))
        self.lbl_ritmo = self.nota(cx, J.RITMO_TEXTO[ritmo], largura=490)
        cx = self.caixa("Jogo e pausa")
        self.frases(cx, J.LINHAS_GERAIS, painel.cartao_geral, None)
        cx = self.caixa("Painel")
        for chave, texto in (("painel_opaco_mouse", "Opaco com o mouse em cima"),
                             ("painel_religar", "Ao abrir, religar o que estava ligado")):
            def mudar(v, k=chave):
                self.cfg.definir(k, v)
                self.marcas[k].definir(v)
                painel.aplicar_alpha()
            m = Marca(self.linha(cx), texto, mudar)
            m.definir(bool(self.cfg[chave]))
            m.pack(side="left")
            self.marcas = {**getattr(self, "marcas", {}), chave: m}
        self.nota(cx, "Cavebot, Gravar rota, Kite e Ciclo offline nunca religam sozinhos.", C.APAGADO, 490)
        self.mostrar()


# ---------------------------------------------------------------- magia de área em ordem
class EditorArea(Janela):
    def __init__(self, painel):
        from ..funcoes import area
        self.area = area
        super().__init__(painel, "Magia de área, em ordem")
        self.linhas = [dict(x) for x in area.linhas_valendo(self.cfg)]
        cx = self.caixa("Magia de área, em ordem")
        self.nota(cx, "De cima para baixo: usa a primeira magia que bate com tudo.")
        self.lista = Lista(cx, altura=6, largura=70)
        self.lista.pack(fill="x", pady=(px(4), 0))
        self.lista.bind("<<ListboxSelect>>", lambda e: self.carregar())
        lin = self.linha(cx)
        for nome, cmd in (("subir", lambda: self.mover(-1)), ("descer", lambda: self.mover(1)),
                          ("remover", self.remover)):
            Botao(lin, nome, cmd).pack(side="left", padx=(0, px(5)))
        cx = self.caixa("Editar linha")
        self.e = {}
        lin = self.linha(cx)
        self.texto(lin, "Magia", 10)
        self.e["nome"] = self.entrada(lin, "", 16)
        self.texto(lin, "tecla no jogo")
        self.e["tecla"] = self.entrada(lin, "", 9)
        lin = self.linha(cx)
        self.texto(lin, "Bichos", 10)
        self.e["qtd"] = self.entrada(lin, 1, 4)
        self.texto(lin, "ou mais, a até")
        self.e["dist"] = self.entrada(lin, 0, 4)
        self.texto(lin, "sqm de mim (0 = na tela toda)")
        lin = self.linha(cx)
        self.texto(lin, "Mana mín.", 10)
        self.e["mana"] = self.entrada(lin, 0, 6)
        self.texto(lin, "minha vida acima de")
        self.e["vida"] = self.entrada(lin, 0, 4)
        self.texto(lin, "%")
        lin = self.linha(cx)
        self.texto(lin, "Só nestes", 10)
        self.e["bichos"] = self.entrada(lin, "todos", 20, expandir=True)
        lin = self.linha(cx)
        Botao(lin, "salvar linha", self.salvar, fg=C.ACENTO).pack(side="left", padx=(0, px(5)))
        Botao(lin, "adicionar como nova", self.adicionar).pack(side="left")
        self.aviso = self.nota(cx, "")
        self.nota(self.corpo, "\"todos\" conta qualquer bicho e tenta deixar players de fora pelo nome, mas não é "
                              "garantido: perto de players, escreva os nomes dos bichos.", C.AMARELO)
        self.nota(self.corpo, "A Cura continua passando na frente: com vida baixa, a magia de área espera.")
        self.mostrar_linhas(0 if self.linhas else None)
        self.mostrar()

    def mostrar_linhas(self, escolhida):
        self.lista.definir([self.area.texto_linha(x) for x in self.linhas])
        self.lista.selection_clear(0, "end")
        if escolhida is not None:
            self.lista.selection_set(escolhida)
            self.carregar()

    def carregar(self):
        i = self.lista.escolhida()
        if i is None:
            return
        for k, e in self.e.items():
            e.delete(0, "end")
            e.insert(0, str(self.linhas[i].get(k, "")))

    def ler(self):
        """A linha digitada, já validada, ou None (e o motivo na tela)."""
        d = {k: e.get().strip() for k, e in self.e.items()}
        if d["tecla"] in ("", "-") or not _config.tecla_valida(d["tecla"]):
            return self.dizer("escreva a tecla da magia no jogo (ex.: f5)")
        nomes = {"qtd": "número de bichos", "dist": "distância", "mana": "mana", "vida": "vida"}
        for k, nome in nomes.items():
            if not d[k].isdigit():
                return self.dizer(f"{nome}: escreva só um número")
        return self.area.normalizar_lista([d])[0]

    def dizer(self, texto, cor=C.VERMELHO):
        self.aviso.config(text=texto, fg=cor)

    def gravar(self, escolhida):
        self.linhas = self.area.normalizar_lista(self.linhas)
        self.cfg.definir("area_lista", [dict(x) for x in self.linhas])
        self.mostrar_linhas(escolhida)
        self.painel.atualizar_listas()
        self.dizer("salvo", C.ACENTO)

    def salvar(self):
        i = self.lista.escolhida()
        if i is None:
            return self.adicionar()
        nova = self.ler()
        if nova:
            self.linhas[i] = nova
            self.gravar(i)

    def adicionar(self):
        nova = self.ler()
        if nova:
            self.linhas.append(nova)
            self.gravar(len(self.linhas) - 1)

    def remover(self):
        i = self.lista.escolhida()
        if i is None:
            return
        if len(self.linhas) == 1:
            return self.dizer("precisa sobrar uma linha (para não usar nenhuma, desligue a Magia de área)")
        self.linhas.pop(i)
        self.gravar(min(i, len(self.linhas) - 1))

    def mover(self, passo):
        i = self.lista.escolhida()
        if i is None or not 0 <= i + passo < len(self.linhas):
            return
        self.linhas[i], self.linhas[i + passo] = self.linhas[i + passo], self.linhas[i]
        self.gravar(i + passo)


# ---------------------------------------------------------------- ação no ponto da rota
class EditorCavebot(Janela):
    def __init__(self, painel, escolhido=None):
        from ..funcoes import cavebot
        self.cave = cavebot
        super().__init__(painel, "Cavebot: ação no ponto")
        self.rota = self.cfg["rota_nome"]
        lin = self.linha(self.corpo, C.FUNDO)
        self.texto(lin, "Rota")
        self.esc = Escolha(lin, cavebot.listar_rotas(), self.rota, self.trocar)
        self.esc.pack(side="left", fill="x", expand=True)
        lin = self.linha(self.corpo, C.FUNDO)
        self.texto(lin, "Gravar numa rota nova:")
        self.nova = self.entrada(lin, "", 20, expandir=True)
        Botao(lin, "usar este nome", self.criar).pack(side="left")
        meio = tk.Frame(self.corpo, bg=C.FUNDO)
        meio.pack(fill="both", expand=True, pady=(px(8), 0))
        a, b = tk.Frame(meio, bg=C.FUNDO), tk.Frame(meio, bg=C.FUNDO)
        a.pack(side="left", fill="both", expand=True, padx=(0, px(8)))
        b.pack(side="left", fill="both", expand=True)
        cx = self.caixa("Pontos", a)
        self.lista = Lista(cx, altura=12, largura=34)
        self.lista.pack(fill="both", expand=True, pady=px(4))
        self.lista.bind("<<ListboxSelect>>", lambda e: self.carregar())
        cx = self.caixa("Ação", b)
        self.titulo = self.texto(self.linha(cx), "escolha um ponto", cor=C.TEXTO)
        self.tipo, self.marcas, self.e = "passar", {}, {}
        for tipo, nome in ACOES_PONTO:
            lin = self.linha(cx)
            m = Marca(lin, nome, lambda v, t=tipo: self.escolher(t))
            m.pack(side="left", padx=(0, px(6)))
            self.marcas[tipo] = m
            if tipo == "escada":
                self.direcao = Escolha(lin, [("descer", "descer"), ("subir", "subir")], "descer",
                                       lambda v: self.escolher("escada"), largura=8)
                self.direcao.pack(side="left", padx=(0, px(4)))
                self.texto(lin, "para o andar")
                self.e["andar"] = self.entrada(lin, 2, 3)
            elif tipo in ("esperar", "falar", "tecla", "ir"):
                chave, largura, valor = {"esperar": ("segundos", 4, 2), "falar": ("texto", 16, "hi"),
                                         "tecla": ("tecla", 7, "f8"), "ir": ("ponto", 4, 1)}[tipo]
                self.e[chave] = self.entrada(lin, valor, largura)
                if tipo == "esperar":
                    self.texto(lin, "s")
        lin = self.linha(cx)
        Botao(lin, "salvar ação", self.salvar, fg=C.ACENTO).pack(side="left", pady=(px(4), 0))
        self.aviso = self.nota(cx, "", largura=280)
        self.nota(self.corpo, "Cada andar guarda o próprio minimapa. Na escada o helper confere se o minimapa trocou de "
                              "andar antes de seguir; se não trocou, tenta de novo e avisa.", largura=560)
        self.recarregar(escolhido)
        self.mostrar()

    def dizer(self, texto, cor=C.VERMELHO):
        self.aviso.config(text=texto, fg=cor)

    def recarregar(self, escolhido=None):
        try:
            self.pontos = self.cave.pontos_da_rota(self.rota)
        except (ValueError, OSError) as e:      # rota.json estragado
            self.pontos = []
            self.dizer(str(e))
        self.lista.definir([texto_ponto(p) for p in self.pontos] or ["nenhuma rota gravada"])
        if self.pontos and escolhido is not None and escolhido < len(self.pontos):
            self.lista.selection_clear(0, "end")
            self.lista.selection_set(escolhido)
            self.lista.see(escolhido)
            self.carregar()
        else:
            self.escolher("passar")

    def trocar(self, nome):
        self.rota = nome
        self.painel.trocar_rota(nome)
        self.recarregar()

    def criar(self):
        nome = self.nova.get().strip()
        if not nome:
            return self.dizer("escreva o nome da rota nova")
        try:
            nome = self.cave.validar_nome(nome)
        except ValueError as e:
            return self.dizer(str(e))
        self.painel.trocar_rota(nome)
        self.rota = nome
        self.esc.trocar(self.painel.esc_rota.opcoes, nome)
        self.recarregar()
        self.dizer("agora marque Gravar rota no painel e ande a volta", C.ACENTO)

    def escolher(self, tipo):
        self.tipo = tipo
        for t, m in self.marcas.items():
            m.definir(t == tipo)

    def carregar(self):
        i = self.lista.escolhida()
        if i is None or i >= len(self.pontos):
            return
        p = self.pontos[i]
        self.titulo.config(text=f"Ponto {p['n']} (andar {p['andar']})")
        self.escolher(p["acao"].get("tipo", "passar"))
        self.direcao.definir(p["acao"].get("direcao", "descer"))
        for k, e in self.e.items():
            if k in p["acao"]:
                e.delete(0, "end")
                e.insert(0, str(p["acao"][k]))

    def salvar(self):
        i = self.lista.escolhida()
        if i is None or i >= len(self.pontos):
            return self.dizer("escolha um ponto na lista")
        chaves = {"escada": ["andar"], "esperar": ["segundos"], "falar": ["texto"], "tecla": ["tecla"], "ir": ["ponto"]}
        acao = {"tipo": self.tipo}
        if self.tipo == "escada":
            acao["direcao"] = self.direcao.valor
        for k in chaves.get(self.tipo, []):
            acao[k] = self.e[k].get().strip()
        try:
            for k, tipo in (("andar", int), ("ponto", int), ("segundos", float)):
                if k in acao:
                    try:
                        acao[k] = tipo(acao[k].replace(",", "."))
                    except ValueError:
                        raise ValueError(f"{k}: escreva só um número") from None
            self.cave.definir_acao(self.rota, self.pontos[i]["n"], acao)
        except (ValueError, OSError) as e:
            return self.dizer(str(e))
        self.recarregar(i)
        self.painel.atualizar_listas()
        ligado = self.painel.ctx.funcoes["cavebot"].ligada
        self.dizer("salvo" + (": vale quando você desligar e ligar o Cavebot" if ligado else ""), C.ACENTO)


# ---------------------------------------------------------------- atalhos e alarmes
class EditorAtalhos(Janela):
    def __init__(self, painel):
        super().__init__(painel, "Atalhos e alarmes")
        self.cx = self.caixa("Atalhos")
        self.grade = tk.Frame(self.cx, bg=C.CARTAO)
        self.grade.pack(fill="x")
        lin = self.linha(self.cx)
        self.texto(lin, "Novo:")
        self.tecla = self.entrada(lin, "", 9)
        self.acao = Escolha(lin, painel.opcoes_atalho(), None, lambda v: None, largura=34)
        self.acao.pack(side="left", fill="x", expand=True, padx=(0, px(4)))
        Botao(lin, "adicionar", self.adicionar, fg=C.ACENTO).pack(side="left")
        self.aviso = self.nota(self.cx, "Avisa se a tecla já é usada no jogo ou em outro atalho.")
        cx = self.caixa("Alarme: o que fazer")
        c = painel.por_chave["avisos"]
        for chave, nome in (("aviso_player_acao", "Player na tela"), ("aviso_atacou_acao", "Player atacou"),
                            ("aviso_msg_acao", "Msg privada"), ("aviso_item_acao", "Acabou item")):
            lin = self.linha(cx)
            self.texto(lin, nome, 14)
            Escolha(lin, ACOES_ALARME, self.cfg[chave], lambda v, k=chave: painel.salvar_campo(k, v, c.funcao),
                    largura=30).pack(side="left", fill="x", expand=True)
        lin = self.linha(cx)
        self.texto(lin, "Amigos (não tocam)", 18)
        c.campo(lin, "aviso_ignorar", 24).pack(side="left", fill="x", expand=True)
        self.refazer()
        self.mostrar()

    def refazer(self):
        for w in self.grade.winfo_children():
            w.destroy()
        for chave, texto in J.atalhos_fixos(self.painel.funcoes):
            lin = self.linha(self.grade)
            Campo(lin, self.cfg[chave], lambda t, k=chave: self.painel.salvar_campo(k, t, None), largura=9).pack(
                side="left", padx=(0, px(6)))
            self.texto(lin, texto, cor=C.TEXTO)
        for i, a in enumerate(self.cfg["atalhos"]):
            if not J.atalho_valido(a):
                continue
            lin = self.linha(self.grade)
            self.texto(lin, a["tecla"], 10, C.ACENTO)
            self.texto(lin, self.painel.texto_acao_atalho(a["acao"]), cor=C.TEXTO)
            Botao(lin, "tirar", lambda i=i: self.tirar(i)).pack(side="right")

    def gravar(self, lista):
        self.cfg.definir("atalhos", lista)
        self.painel.registrar_hotkey()
        self.painel.montar_atalhos()
        self.painel.raiz.after(80, self.painel._ajustar_altura)
        self.refazer()

    def tirar(self, i):
        self.gravar([a for j, a in enumerate(self.cfg["atalhos"]) if j != i])

    def adicionar(self):
        tecla, acao = self.tecla.get().strip().lower(), self.acao.valor
        if tecla in ("", "-") or not _config.tecla_valida(tecla):
            return self.aviso.config(text="escreva uma tecla que existe (ex.: f9, page up)", fg=C.VERMELHO)
        if not acao:
            return self.aviso.config(text="escolha o que o atalho faz", fg=C.VERMELHO)
        dono = self.painel.dono_da_tecla(tecla)
        if dono and dono[0] == "painel":
            return self.aviso.config(text=f"a tecla {tecla} já é do atalho: {dono[1]}", fg=C.VERMELHO)
        self.gravar(self.cfg["atalhos"] + [{"tecla": tecla, "acao": acao}])
        if dono:
            self.aviso.config(text=f"salvo, mas {tecla} também é tecla do jogo ({dono[1]}): os dois vão acontecer "
                                   "quando você apertar", fg=C.AMARELO)
        else:
            self.aviso.config(text="salvo", fg=C.ACENTO)
