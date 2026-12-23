"""Alarmes: toca a sirene (e, se você quiser, para o Cavebot ou pausa tudo) quando algo dá errado.
Só lê a tela, nunca aperta tecla nem clica.

Tipos (cada um liga por `aviso_*_ligado`):
- queda: já tinha visto o Inventory e ele sumiu (ou o client fechou) por QUEDA_SEG s. Não vale com o
  Ciclo offline ligado (ele sai de propósito). Jogo minimizado = não sei.
- cavebot: parou por erro, ou ligado há TRAVADO_SEG s sem passar de ponto e sem luta, ou a thread
  dele parada há THREAD_SEG s.
- vida: vida abaixo de `aviso_vida_pct` em 2 olhadas. 0% ou não achei a barra = não sei (não toca).
- player: linha da Battlelist com skull ou com nome que não é de criatura (2 olhadas). A Battlelist
  precisa estar mostrando players. `aviso_ignorar` = amigos.
- msg: aba de conversa privada com texto laranja (não lida). Se você já está com a aba aberta, ela
  não fica laranja e não toca.
- atacou: linha "You lose N hitpoints due to an attack by X" (X player) no console aberto ou no pé
  do game window.
- item: Flecha, Spear ou Comida pararam por erro (falta de item/mana).

queda, cavebot, vida e player repetem a sirene a cada `alarme_repetir` s enquanto durar (Cavebot já
desligado por erro: só mais REPETIR_PARADO vezes); msg,
atacou e item tocam uma vez por evento. A ação (`aviso_*_acao`: tocar, pausar_cavebot, pausar_tudo;
queda, cavebot e vida só tocam) roda uma vez, no começo.

Pausado: os alarmes CONTINUAM olhando e tocando (é o mais seguro: a pausa pode ter sido do próprio
alarme e você ainda pode morrer ou cair). Só o "Cavebot travado" não conta pausado. Nomes e
mensagens lidos nunca vão para o registro.
"""
import time

from .. import leitor_avisos as L
from .. import tela
from ..config import LOGS, RECURSOS
from ..som import tocar
from .alarme import eh_gm, gerar_sirene, prefixos_gm
from .alvos import compartilhado, lista_nomes
from .ataque import Battlelist
from .base import Funcao
from .cura import vida
from .magia import LeitorMana

INTERVALO = 0.5          # s entre olhadas
QUEDA_SEG = 5.0          # s sem o Inventory até contar como queda
TRAVADO_SEG = 90.0       # s de Cavebot ligado sem passar de ponto (e sem lutar)
THREAD_SEG = 30.0        # s sem a thread do Cavebot dar sinal
CONFIRMAR = 2            # olhadas seguidas antes de começar (leitura de imagem)
TERMINAR = 3             # olhadas seguidas sem o problema antes de acabar (não repetir a ação à toa)
REPETIR_PARADO = 2       # vezes que a sirene repete depois que o Cavebot parou por erro (ele não volta sozinho)
ATAQUE_ESQUECE = 120.0   # s sem a linha na tela para o mesmo ataque poder tocar de novo
ITENS = ("flecha", "spear", "comida", "equipar")
ACOES = ("tocar", "pausar_cavebot", "pausar_tudo")

TEXTOS = {"queda": "caiu do jogo", "cavebot": "o Cavebot travou ou parou sozinho", "vida": "vida baixa",
          "player": "player na tela", "msg": "mensagem privada", "atacou": "um player te atacou",
          "item": "acabou item"}


def acao_de(cfg, tipo):
    chave = f"aviso_{tipo}_acao"
    try:
        a = str(cfg[chave]).strip().lower()
    except KeyError:
        return "tocar"
    return a if a in ACOES else "tocar"


class Estado:
    """Começo/fim de um alarme contínuo. `ver(cond)` com cond True/False/None (não sei: não muda)."""

    def __init__(self, confirmar=CONFIRMAR, terminar=TERMINAR):
        self.confirmar, self.terminar = confirmar, terminar
        self.ativo = False
        self.sim = self.nao = 0
        self.tocou_em = 0.0

    def ver(self, cond, agora, repetir):
        """"comecou", "repete", "acabou" ou None."""
        if cond is None:
            self.sim = 0
            return None
        if cond:
            self.sim, self.nao = self.sim + 1, 0
            if not self.ativo:
                if self.sim < self.confirmar:
                    return None
                self.ativo, self.tocou_em = True, agora
                return "comecou"
            if repetir > 0 and agora - self.tocou_em >= repetir:
                self.tocou_em = agora
                return "repete"
            return None
        self.sim = 0
        if self.ativo:
            self.nao += 1
            if self.nao >= self.terminar:
                self.ativo, self.nao = False, 0
                return "acabou"
        return None


class Avisos(Funcao):
    chave = "avisos"
    nome = "Alarmes"
    aba = "ferramentas"
    descricao = ("Toca a sirene quando cai do jogo, o Cavebot trava, a vida fica baixa, aparece player, "
                 "chega mensagem privada, um player te ataca ou acaba item. Só olha a tela.")
    ajustes = [
        ["Caiu do jogo", "aviso_queda_ligado"],
        ["Cavebot travou ou parou", "aviso_cavebot_ligado"],
        ["Vida baixa", "aviso_vida_ligado", "abaixo de", "aviso_vida_pct", "%"],
        ["Player na tela", "aviso_player_ligado", "ação", "aviso_player_acao"],
        ["Mensagem privada", "aviso_msg_ligado", "ação", "aviso_msg_acao"],
        ["Player te atacou", "aviso_atacou_ligado", "ação", "aviso_atacou_acao"],
        ["Acabou item", "aviso_item_ligado", "ação", "aviso_item_acao"],
        ["Não avisar destes players", "aviso_ignorar"],
        ["~Ações: tocar, pausar_cavebot (desliga Cavebot e Kite) ou pausar_tudo (desliga tudo, menos a cura e os alarmes). Player: deixe a "
         "Battlelist mostrando players. Atacou: deixe a aba com as mensagens de dano aberta."],
        ["Volume da sirene", "alarme_volume", "%  ·  tocar de novo a cada", "alarme_repetir", "s"],
    ]

    # ----- preparação -----
    def preparar(self):
        self.estados = {t: Estado() for t in ("player",)}
        self.estados.update({"queda": Estado(1, 1), "cavebot": Estado(1, 1), "vida": Estado()})
        self.health = LeitorMana()
        self.bl = Battlelist()
        self.nomes = compartilhado(self.ctx)
        self.inventory = tela.Localizador(tela.carregar_imagem(RECURSOS / "inventory_ref.png"), 0.8,
                                          area_frac=(0.6, 0, 1, 1), tela_toda=True)
        self.criaturas = L.carregar_criaturas()
        if not self.criaturas and self.cfg["aviso_player_ligado"]:
            self.log("sem o bestiário (docs/wiki/data): o alarme de player só pega player com skull", "aviso")
        self.ocr = L.LinhaOCR(avisar=lambda e: self.log(f"OCR falhou ({e})", "aviso"))
        self.visto_dentro = False
        self.fora_desde = None
        self.cave_marca = None
        self.cave_t = 0.0
        self.cave_toques = 0         # repetições da sirene com o Cavebot já desligado
        self.cave_velho = self._erro("cavebot")       # erro de antes de ligar os Alarmes não toca
        self.itens_erro = {c: self._erro(c) for c in ITENS}
        self.abas_ant = None
        self.abas_lidas = None
        self.privadas = []
        self.texto_ant = [None, None]
        self.ataques = None          # {(hora, atacante): visto em}; None = ainda sem a 1ª leitura
        self.ultimo_status = None
        self.som = None
        self.preparar_som()

    def preparar_som(self, tocar_agora=False):
        vol = int(self.cfg["alarme_volume"])
        LOGS.mkdir(exist_ok=True)
        caminho = LOGS / f"sirene_{vol}.wav"
        if not caminho.exists():
            gerar_sirene(caminho, vol / 100)
        self.som = caminho
        if tocar_agora and vol > 0:
            tocar(caminho)

    def ao_mudar_config(self, chave):
        if self.ligada and chave == "alarme_volume":
            self.preparar_som(tocar_agora=True)

    def encerrar(self):
        ocr = getattr(self, "ocr", None)
        if ocr is not None:
            ocr.fechar()

    # ----- sirene e ação -----
    def sirene(self):
        if int(self.cfg["alarme_volume"]) > 0 and self.som is not None:
            tocar(self.som)

    def disparar(self, tipo):
        """Começo de um alarme: registro, som e a ação escolhida (uma vez)."""
        texto = TEXTOS[tipo]
        self.somar("alarmes")
        self.log(f"ALARME: {texto}", "erro")
        self.sirene()
        acao = acao_de(self.cfg, tipo)
        if acao == "pausar_cavebot":
            for chave in ("cavebot", "kite"):
                f = self.outra(chave)
                if f is not None and f.ligada:
                    self.log(f"desliguei {f.nome} ({texto})", "aviso")
                    f.desligar()
        elif acao == "pausar_tudo":
            self.ctx.fila.put(("pausar", f"Alarme: {texto}"))

    def continuo(self, tipo, cond, agora):
        estado = self.estados[tipo]
        if not self.cfg[f"aviso_{tipo}_ligado"]:
            estado.__init__(estado.confirmar, estado.terminar)
            return
        r = estado.ver(cond, agora, float(self.cfg["alarme_repetir"]))
        if r == "comecou":
            self.cave_toques = 0 if tipo == "cavebot" else self.cave_toques
            self.disparar(tipo)
        elif r == "repete":
            if tipo == "cavebot" and not self.outra("cavebot").ligada:
                self.cave_toques += 1
                if self.cave_toques > REPETIR_PARADO:
                    return      # já avisou: o cartão continua mostrando, sem tocar para sempre
            self.sirene()
        elif r == "acabou":
            self.log(f"passou: {TEXTOS[tipo]}")

    # ----- condições -----
    def ver_queda(self, estado_jogo, img, agora):
        off = self.outra("offline")
        if off is not None and off.ligada:
            self.visto_dentro, self.fora_desde = False, None
            return False
        if img is not None and self.inventory.buscar(img)[0] is not None:
            self.visto_dentro, self.fora_desde = True, None
            return False
        if not self.visto_dentro:
            return False
        if img is None and estado_jogo != "fechado":
            self.fora_desde = None       # minimizado / não capturou: não sei
            return None
        if self.fora_desde is None:
            self.fora_desde = agora
        return True if agora - self.fora_desde >= QUEDA_SEG else None

    def _erro(self, chave):
        f = self.outra(chave)
        return f is not None and f.parou_por == "erro"

    def ver_cavebot(self, agora):
        f = self.outra("cavebot")
        if f is None:
            return False
        if not f.ligada:
            self.cave_marca = None
            erro = f.parou_por == "erro"
            if not erro:
                self.cave_velho = False
            return erro and not self.cave_velho
        self.cave_velho = False
        if self.ctx.pausado.is_set():
            self.cave_marca = None
            return False
        if f.ultimo_passo and agora - f.ultimo_passo > THREAD_SEG:
            return True
        marca = (getattr(f, "i", None), getattr(f, "voltas", None))
        try:
            lutando = bool(f.ataque_ocupado())
        except (AttributeError, KeyError):
            lutando = False
        fazendo = getattr(f, "fazendo", None)
        esperando = bool(fazendo) and fazendo["acao"]["tipo"] == "esperar"   # parado de propósito
        if marca != self.cave_marca or lutando or esperando:
            self.cave_marca, self.cave_t = marca, agora
            return False
        return agora - self.cave_t >= TRAVADO_SEG

    def ver_vida(self, img):
        v = vida(self.health, img)
        if v is None or v <= 0.0:
            return None
        return v * 100 < self.cfg["aviso_vida_pct"]

    def ver_player(self, img):
        bichos = self.bl.bichos(img)
        if bichos is None:
            return None
        if not bichos:
            return False
        skulls = self.bl.com_skull(img, bichos)
        amigos = lista_nomes(str(self.cfg["aviso_ignorar"]))
        gms = prefixos_gm(self.cfg["alarme_gm_nomes"])
        duvida = False
        for i, (x, y, _) in enumerate(bichos):
            _, lidas = self.nomes.leituras(img, x, y)
            if lidas and any(eh_gm(l, gms) for l in lidas):
                return True
            r = L.linha_e_player(lidas, i in skulls, self.criaturas, amigos)
            if r:
                return True
            duvida = duvida or r is None
        return None if duvida else False

    # ----- eventos pontuais -----
    def ver_item(self):
        for chave in ITENS:
            f = self.outra(chave)
            if f is None:
                continue
            erro = f.parou_por == "erro" and not f.ligada
            motivo = f.ultimo_motivo
            novo = erro and not self.itens_erro.get(chave)
            self.itens_erro[chave] = erro
            # erro de programa ou imagem faltando não é falta de item
            if novo and self.cfg["aviso_item_ligado"] and not motivo.startswith(("ERRO", "não consegui abrir")):
                self.log(f"{f.nome} parou: {motivo}", "aviso")
                self.disparar("item")

    def ver_console(self, img, agora):
        msg = self.cfg["aviso_msg_ligado"]
        atacou = self.cfg["aviso_atacou_ligado"]
        for chave, textos in self.ocr.pegar():
            if chave == "abas" and msg:
                self.chegaram_abas(textos)
            elif chave == "texto" and atacou:
                self.chegou_texto(textos, agora)
        if not (msg or atacou):
            return
        barra = L.barra_abas(img)
        if barra is None:
            return
        if msg:
            m = L.mascara_abas(img, barra)
            # 2 olhadas iguais antes de ler; só lê de novo quando o laranja muda
            if not L.mudou(m, self.abas_ant) and L.mudou(m, self.abas_lidas):
                self.abas_lidas = m
                grupos = L.grupos(m)
                if grupos:
                    self.ocr.pedir("abas", grupos)
                else:
                    self.privadas = []
            self.abas_ant = m
        if atacou:
            mascaras = [L.mascara_texto(r) for r in L.recortes_texto(img, barra)]
            if any(L.mudou(a, b, 25) for a, b in zip(mascaras, self.texto_ant)):
                self.texto_ant = mascaras
                self.ocr.pedir("texto", [L.preparar_texto(m) for m in mascaras if m.size])

    def chegaram_abas(self, textos):
        agora_privadas = [t for t in textos if L.aba_privada(t)]
        novas = [t for t in agora_privadas
                 if not any(L.parecido(t, v) >= 0.75 for v in self.privadas)]
        self.privadas = agora_privadas
        if novas:
            self.disparar("msg")

    def chegou_texto(self, textos, agora):
        achados = [a for t in textos for a in L.ataques_no_texto(t, self.criaturas)]
        primeira = self.ataques is None
        vistos = {k: t for k, t in (self.ataques or {}).items() if agora - t < ATAQUE_ESQUECE}
        novo = False
        for hora, quem in achados:
            if L.eh_amigo([quem], lista_nomes(str(self.cfg["aviso_ignorar"]))):
                continue
            chave = next((k for k in vistos if k[0] == hora and L.parecido(k[1], quem) >= 0.75), None)
            if chave is None:
                chave, novo = (hora, quem), True
            vistos[chave] = agora
        self.ataques = vistos
        if novo and not primeira:       # o que já estava na tela ao ligar é velho
            self.disparar("atacou")

    # ----- laço -----
    def _laco(self):
        """Como o da base, mas sem parar na pausa (veja o topo do arquivo) e sem distração."""
        while not self.parar.is_set():
            self.ultimo_passo = time.monotonic()
            self.passo()
            self.esperar(INTERVALO * self.h.entre(0.9, 1.1))

    def passo(self):
        estado_jogo = self.jogo.estado()
        img = self.jogo.capturar() if estado_jogo == "ok" else None
        self.olhar(estado_jogo, img, time.monotonic())
        return 0

    def olhar(self, estado_jogo, img, agora):
        cfg = self.cfg
        queda = self.ver_queda(estado_jogo, img, agora)
        self.continuo("queda", queda, agora)
        self.continuo("cavebot", self.ver_cavebot(agora), agora)
        self.ver_item()
        dentro = img is not None and self.fora_desde is None
        self.continuo("vida", self.ver_vida(img) if img is not None and cfg["aviso_vida_ligado"] else None, agora)
        self.continuo("player", self.ver_player(img) if dentro and cfg["aviso_player_ligado"] else None, agora)
        if dentro:
            self.ver_console(img, agora)

        ativos = [TEXTOS[t] for t, e in self.estados.items() if e.ativo]
        if ativos:
            st, nivel = "ATENÇÃO: " + ", ".join(ativos), "erro"
        elif img is None:
            st, nivel = f"jogo {estado_jogo}  ·  esperando", "aviso"
        else:
            st, nivel = "olhando a tela", "ok"
        if st != self.ultimo_status:
            self.ultimo_status = st
            self.status(st, nivel)


def testar(janela="Medivia"):
    """Uma olhada, só leitura. Não imprime nomes nem mensagens."""
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print(f"jogo: {jogo.estado()}")
        return
    v = vida(LeitorMana(), img)
    print(f"vida: {'?' if v is None else f'{v * 100:.0f}%'}")
    bichos = Battlelist().bichos(img)
    print(f"Battlelist: {'não achei' if bichos is None else f'{len(bichos)} linha(s)'}")
    print(f"bestiário: {len(L.carregar_criaturas())} nomes")
    barra = L.barra_abas(img)
    if barra is None:
        print("console: não achei a barra de abas")
        return
    grupos = L.grupos(L.mascara_abas(img, barra))
    ocr = L.LinhaOCR()
    ocr.ultimos["abas"] = grupos
    ocr.processar("abas")
    textos = [t for _, ts in ocr.pegar() for t in ts]
    print(f"console: barra de abas em {barra}; {len(grupos)} aba(s) laranja, "
          f"{sum(L.aba_privada(t) for t in textos)} de conversa privada")
