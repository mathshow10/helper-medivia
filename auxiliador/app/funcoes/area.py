"""Magia/runa de área: uma lista de magias em ordem, escolhida pelo número de bichos, mana e vida.

Pedido do usuário (14/12): "jogar uma Great Fireball quando tiver três Minotaur Guard". 23/12: várias
magias em ordem. Aba Ataque.

- `area_lista`: linhas {nome, tecla, qtd, dist, mana, vida, bichos}. De cima para baixo, vale a
  PRIMEIRA que bate: `qtd` bichos ou mais, mana >= `mana` (0 = não confere) e vida ACIMA de `vida` %
  (0 = não confere). Linha sem hotkey (-) só mostra. Lista vazia = uma linha feita dos campos antigos
  (`area_nome`, `area_qtd`, `area_tecla`, `area_mana`). Mana ou vida que a linha exige e não dá para
  ler = a linha não sai.
- `bichos`: "todos" = todo bicho da Battlelist sem skull (não depende do OCR; player SEM skull também
  aparece lá e conta). Ou nomes separados por vírgula: os nomes são lidos pelo mesmo leitor com OCR
  do Auto-ataque/Kite (alvos.compartilhado) e um nome conta se a MAIORIA das leituras se parece
  (>= NOTA_AREA) com o escrito: "minotaur mage" não conta como "minotaur guard", "minotaur gaurd"
  conta. Nome que o OCR ainda não leu não conta. Vazio = a linha não conta nada.
- `dist` (SQM, 0 = tela toda): conta as barras de vida no game window (pele.tem_criatura) até essa
  distância. ATENÇÃO: não há como saber o NOME de quem está em cada tile. Por segurança a linha exige
  as DUAS contagens: `qtd` pelo nome na Battlelist E `qtd` criaturas (de qualquer nome, player também)
  dentro da distância. Ou seja, pode soltar com bichos errados perto e os certos longe. Sem achar o
  game window, linha com dist > 0 não sai. Em tela muito cheia o leitor acha menos barras do que há
  (erra para o lado de não soltar).
- Só solta depois de `CONFIRMAR` olhadas seguidas com a MESMA linha batendo e espera
  `area_intervalo_min..max` s entre uma e outra.
- Com `area_exigir_alvo` = 1 só solta com um bicho marcado (a runa em alvo falha sem alvo).
- Respeita o exhaust das magias do helper (relogio): Cura e anti-paralyze passam na frente; não solta
  com a Cura em emergência.
- A magia não é conferida pela tela (runa não gasta mana): o limite é o intervalo entre uma e outra.
"""
import time

from .. import tela
from .. import leitor_avisos as LA
from .alvos import compartilhado
from .ataque import Battlelist, LacoRapido
from .base import Funcao
from .cura import vida
from .magia import LeitorMana
from .pele import ComMapa, achar_mapa, tem_criatura
from .task import normalizar, parecido

NOTA_AREA = 0.82      # semelhança mínima entre a leitura do OCR e o nome escrito
CONFIRMAR = 2         # olhadas seguidas com a quantidade batendo antes de soltar


def bate(leituras, nome):
    """True se a maioria das leituras do OCR do nome na Battlelist parece com `nome` (já normalizado).
    Sem leituras (OCR não terminou ou não leu): False."""
    if not leituras:
        return False
    certas = sum(1 for l in leituras if parecido(l, nome) >= NOTA_AREA)
    return certas * 2 >= len(leituras)


def nomes_de(texto):
    """"todos" ou a lista de nomes normalizados de um texto separado por vírgulas."""
    nomes = [normalizar(n) for n in str(texto).split(",")]
    nomes = [n for n in nomes if n not in ("", "-")]
    return "todos" if "todos" in nomes else nomes


def contar(linhas, nome, exige_nome=False):
    """(quantos, pendentes) entre as linhas da Battlelist: cada linha é (leituras, player) com
    leituras = None enquanto o OCR do nome não terminou. Player com skull não conta.
    `nome`: um nome normalizado, uma lista deles ou "todos" (conta todos, sem olhar o nome).
    `exige_nome`: em "todos", nome que ainda não foi lido não conta (pode ser um player)."""
    n = pendentes = 0
    for leituras, player in linhas:
        if player:
            continue
        if nome == "todos" and exige_nome and not leituras:
            pendentes += 1
        elif nome == "todos":
            n += 1
        elif leituras is None:
            pendentes += 1
        elif any(bate(leituras, x) for x in ([nome] if isinstance(nome, str) else nome)):
            n += 1
    return n, pendentes


def _inteiro(v, padrao, minimo, maximo):
    try:
        return max(minimo, min(maximo, int(float(v))))
    except (TypeError, ValueError, OverflowError):
        return padrao


def normalizar_lista(lista):
    """`area_lista` limpa: só dicts, com todas as chaves e dentro das faixas. Lixo é descartado."""
    saida = []
    for d in lista if isinstance(lista, (list, tuple)) else []:
        if not isinstance(d, dict):
            continue
        saida.append({
            "nome": str(d.get("nome") or "").strip(),
            "tecla": str(d.get("tecla") or "-").strip() or "-",
            "qtd": _inteiro(d.get("qtd"), 3, 1, 20),
            "dist": _inteiro(d.get("dist"), 0, 0, 7),
            "mana": _inteiro(d.get("mana"), 0, 0, 5000),
            "vida": _inteiro(d.get("vida"), 0, 0, 99),
            "bichos": str(d.get("bichos") or "").strip(),
        })
    return saida


def linhas_valendo(cfg):
    """A lista em uso: `area_lista`, ou (vazia) uma linha feita dos campos antigos, se tiver nome."""
    lista = normalizar_lista(cfg.get("area_lista", []))
    if lista:
        return lista
    nome = str(cfg["area_nome"]).strip()
    if normalizar(nome) in ("", "-"):
        return []
    return normalizar_lista([{"nome": nome, "tecla": cfg["area_tecla"], "qtd": cfg["area_qtd"],
                              "mana": cfg["area_mana"], "bichos": nome}])


def texto_linha(linha):
    """Ex.: "exori gran · 3+ bichos · mana 300 · vida > 50%"."""
    d = (normalizar_lista([linha]) or normalizar_lista([{}]))[0]
    partes = [d["nome"] or d["tecla"], f"{d['qtd']}+ bichos"]
    if d["dist"]:
        partes.append(f"até {d['dist']} SQM")
    if d["mana"]:
        partes.append(f"mana {d['mana']}")
    if d["vida"]:
        partes.append(f"vida > {d['vida']}%")
    return " · ".join(partes)


def criaturas_perto(img, mapa, dist):
    """Barras de vida de criaturas até `dist` SQM (sem o tile do personagem)."""
    return sum(1 for dy in range(-min(dist, 5), min(dist, 5) + 1) for dx in range(-dist, dist + 1)
               if (dx, dy) != (0, 0) and tem_criatura(img, mapa, dx, dy))


class AreaMagia(ComMapa, LacoRapido, Funcao):
    chave = "area"
    nome = "Magia de área"
    aba = "ataque"
    conflitos = ("offline",)
    descricao = ("Solta magias ou runas de área em ordem: a primeira da lista que bater com o número "
                 "de bichos, a mana e a vida.")
    ajustes = [
        ["~Sem lista de magias, vale esta: soltar quando tiver", "area_qtd", "bichos chamados", "area_nome"],
        ["Hotkey da magia ou runa de área no client:", "area_tecla", "(- = só mostra a contagem)"],
        ["Mana da magia (0 = não confere, para runa)", "area_mana"],
        ["Esperar entre uma e outra:", "area_intervalo_min", "a", "area_intervalo_max", "segundos"],
        ["Só soltar com um bicho marcado", "area_exigir_alvo", "(1 = sim, para runa em alvo; 0 = solta sempre)"],
        ["~Escreva o nome como aparece na Battlelist (ex.: minotaur guard). Runa: crie no client o "
         "hotkey \"usar no alvo\" e ponha a tecla aqui. Distância em SQM não confere o nome por tile."],
    ]
    linha_atual = None             # índice da última linha que bateu (a tela destaca)

    def preparar(self):
        self.bl = Battlelist()
        self.nomes = compartilhado(self.ctx)
        self.criaturas = LA.carregar_criaturas()    # vazio no clone do GitHub: aí "todos" só exclui skull
        self.mana = LeitorMana()
        self.mapa = None
        self.t_mapa = 0.0
        self.seguidas = 0          # olhadas seguidas com a quantidade batendo nas mesmas linhas
        self.anterior = None       # linhas cuja quantidade batia na olhada anterior
        self.linha_atual = None    # índice da última linha que bateu (para a tela)
        self.proxima = 0.0         # hora em que pode soltar de novo
        self.contagem = []         # quantos cada linha contou na última olhada

    def detalhes(self):
        if not hasattr(self, "contagem"):
            return []
        linhas = linhas_valendo(self.cfg)
        return [f"{texto_linha(l)}  (agora {n})" for l, n in zip(linhas, self.contagem)]

    def conferir_valores(self):
        linhas = linhas_valendo(self.cfg)
        if not linhas:
            return ["falta o nome do bicho (\"chamados\") ou a lista de magias: não vai soltar"]
        avisos = []
        for i, l in enumerate(linhas, 1):
            if l["tecla"] == "-":
                avisos.append(f"linha {i}: sem hotkey (-), só mostra a contagem")
            if not nomes_de(l["bichos"]):
                avisos.append(f"linha {i}: sem os bichos (nomes ou \"todos\"), nunca vai sair")
        return avisos

    def emergencia_cura(self):
        cura = self.outra("cura")
        return bool(cura is not None and cura.ligada and cura.emergencia())

    def ler_mana(self, img):
        """Mana atual (número), ou None."""
        try:
            lido = self.mana.ler_texto(img)
        except Exception:
            lido = None
        return lido[0] if lido else self.mana.mana(img, int(self.cfg["mana_total"]))

    def ler_vida(self, img):
        """Vida em %, ou None."""
        v = vida(self.mana, img)
        return None if v is None else v * 100

    def passo(self):
        regras = linhas_valendo(self.cfg)
        if not regras:
            self.status("falta o nome do bicho (campo \"chamados\") ou a lista de magias", "aviso")
            return 2.0
        img = self.capturar()
        if img is None:
            self.seguidas = 0
            return 2.0
        bichos = self.bl.bichos(img)
        if bichos is None:
            self.seguidas = 0
            self.status("não achei a Battlelist (painel aberto na direita?)  ·  esperando", "aviso")
            return 1.5
        skulls = self.bl.com_skull(img, bichos)
        todos = any(nomes_de(l["bichos"]) == "todos" for l in regras) and bool(self.criaturas)
        precisa_nome = todos or any(isinstance(nomes_de(l["bichos"]), list) and nomes_de(l["bichos"]) for l in regras)
        linhas = [(self.nomes.leituras(img, x, y)[1] if precisa_nome else None, i in skulls)
                  for i, (x, y, _) in enumerate(bichos)]
        if todos:       # nome que não é de bicho = player: a área pega nele e dá skull
            linhas = [(l, p or bool(LA.linha_e_player(l, False, self.criaturas, []))) for l, p in linhas]
        mapa = self.achar_mapa(img) if any(l["dist"] for l in regras) else None
        escolhida, motivo = None, ""
        sem_tecla = None    # 1ª linha que bateu mas não tem hotkey: só mostra, não segura as de baixo
        self.contagem = []
        perto = {}
        batem = []          # linhas cuja quantidade de bichos bate (mana/vida à parte)
        mana = vida_pct = False   # False = ainda não li
        for i, regra in enumerate(regras):
            nomes = nomes_de(regra["bichos"])
            n, pendentes = contar(linhas, nomes, todos) if nomes else (0, 0)
            if regra["dist"] and n:
                if mapa is None:
                    n, motivo = 0, "não achei o game window"
                else:
                    d = regra["dist"]
                    if d not in perto:
                        perto[d] = criaturas_perto(img, mapa, d)
                    n = min(n, perto[d])
            self.contagem.append(n)
            if n >= regra["qtd"]:
                batem.append(i)
            if escolhida is not None:
                continue
            if n < regra["qtd"]:
                if pendentes:
                    motivo = motivo or f"lendo {pendentes} nome(s)..."
                continue
            if regra["mana"]:
                if mana is False:
                    mana = self.ler_mana(img)
                if mana is None or mana < regra["mana"]:
                    motivo = f"sem mana para a magia ({regra['mana']})" if mana is not None else "não li a mana"
                    continue
            if regra["vida"]:
                if vida_pct is False:
                    vida_pct = self.ler_vida(img)
                if vida_pct is None or vida_pct <= regra["vida"]:
                    motivo = f"vida não passa de {regra['vida']}%" if vida_pct is not None else "não li a vida"
                    continue
            if regra["tecla"] == "-":
                sem_tecla = i if sem_tecla is None else sem_tecla
                continue
            escolhida = i
        if escolhida is None:
            escolhida = sem_tecla
        # a confirmação é da CONTAGEM de bichos: faltar mana/vida por um instante não a zera
        if not batem:
            self.seguidas, self.anterior = 0, None
        else:
            self.seguidas = self.seguidas + 1 if self.anterior in (None, batem) else 1
            self.anterior = batem
        if escolhida is None:
            placar = "  ·  ".join(f"{n}/{l['qtd']} {l['nome'] or l['tecla']}" for l, n in zip(regras, self.contagem))
            self.status(placar + (f"  ({motivo})" if motivo else ""), "aviso" if motivo else "ok")
            return self.h.entre(0.15, 0.25) if bichos else self.h.entre(0.3, 0.5)
        self.linha_atual = escolhida
        regra, n = regras[escolhida], self.contagem[escolhida]
        rotulo = f"{n}/{regra['qtd']} {regra['nome'] or regra['tecla']}"
        tecla = regra["tecla"]
        if tecla == "-":
            self.status(f"{rotulo}: bateu, mas sem hotkey (-)", "aviso")
            return self.h.entre(0.3, 0.5)
        if self.seguidas < CONFIRMAR:
            return self.h.entre(0.08, 0.14)
        if time.monotonic() < self.proxima:
            self.status(f"{rotulo}: esperando para soltar de novo", "ok")
            return self.h.entre(0.1, 0.18)
        if self.cfg["area_exigir_alvo"] and not any(b[2] for b in bichos):
            self.status(f"{rotulo}: esperando um bicho marcado (alvo)", "aviso")
            return self.h.entre(0.1, 0.18)
        if self.emergencia_cura():
            self.status(f"{rotulo}: Cura em emergência, não solto", "aviso")
            return self.h.entre(0.1, 0.18)
        if not self.relogio.reservar(self.chave):
            return 0.1   # outra magia acabou de sair (ou a Cura quer a vez): próxima olhada
        self.status(f"{rotulo}: soltando a área ({tecla.upper()})", "aviso")
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            self.relogio.cancelar(self.chave)
            return 0.1
        if self.tecla_magia(tecla):
            self.somar("lançadas")
            self.log(f"{rotulo}: soltei a área ({tecla.upper()})", "ok")
            self.proxima = time.monotonic() + self.h.entre(*self.cfg.faixa("area_intervalo_min", "area_intervalo_max"))
            self.seguidas = 0
        return self.h.entre(0.1, 0.18)


def testar(janela="Medivia"):
    from ..config import Config
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    bichos = Battlelist().bichos(img)
    if bichos is None:
        print("battlelist: NÃO ACHEI (título Battlelist)")
        return
    nomes = compartilhado(type("Ctx", (), {"nomes_battle": None})())
    print(f"battlelist: {len(bichos)} bicho(s) (o OCR dos nomes leva uns segundos; rode de novo)")
    linhas = [(nomes.leituras(img, x, y)[1], False) for x, y, _ in bichos]
    mapa = achar_mapa(img)
    for regra in linhas_valendo(Config()):
        quem = nomes_de(regra["bichos"])
        n, pendentes = contar(linhas, quem) if quem else (0, 0)
        perto = ""
        if regra["dist"]:
            perto = "; game window NÃO ACHEI" if mapa is None else \
                f"; {criaturas_perto(img, mapa, regra['dist'])} criatura(s) até {regra['dist']} SQM"
        print(f"  {texto_linha(regra)}: {n} na Battlelist, {pendentes} nome(s) ainda sendo lidos{perto}")
