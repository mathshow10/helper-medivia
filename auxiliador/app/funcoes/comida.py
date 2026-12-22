"""Comida: lê a fome / o timer do Fed e come a comida conjurada (increo nutri).

Leitura da imagem da janela do jogo (feita a 1920x1080, escala 132%):
- ícone de fome (recursos/fome_ref.png): coxinha ao lado do cadeado, à direita do Inventory;
- ícone Fed (recursos/fed_ref.png): canto sup. esquerdo do jogo, tempo em verde embaixo ("12m");
- 1º slot da "Backpack" (recursos/backpack_ref.png = título do container): onde a comida cai.
  A comida conjurada que é igual a um monte que já está na mochila vai para o monte (não para o
  1º slot), então a comida é procurada em todos os slots visíveis de todas as "Backpack" abertas.
Dígitos verdes do timer: recursos/fed_digitos.json. Comidas conhecidas: recursos/comidas/*.png
(28x28). Comida nova que aparece depois da tecla é aprendida sozinha.
"""
import json
import time
from collections import deque

import numpy as np

from .. import tela
from ..config import RECURSOS
from ..ocr import glifos
from .base import Funcao, Parada
from .magia import LeitorMana

COMIDAS = RECURSOS / "comidas"
MATCH_ICONE = 0.85
MATCH_BACKPACK = 0.9
MATCH_SETA = 0.9              # botão de subir (seta) no título: recursos/container_subir_ref.png
SLOT1 = (1, 20, 28, 28)       # (dx, dy, w, h) do 1º slot a partir do canto do título "Backpack"
SLOT1_CENTRO = (15, 34)
SLOT_RAIO = 6                 # desvio máximo do clique dentro do slot (o slot tem 28 px)
DIF_COMIDA = 25               # diferença média máxima (só nos pixels do desenho) pra ser comida conhecida
# (10/12: medido 0 na mesma comida e 41+ entre comida e outro item; a média do slot inteiro, usada
# antes, deixava item pequeno parecer maçã porque o fundo escuro igual puxava a média para baixo)
FUNDO_SLOT = 20               # brilho do fundo do slot vazio
FRENTE = 14                   # canal que foge do fundo mais que isso = pixel do desenho
DIF_MUDOU = 8                 # diferença média mínima pra dizer que o slot mudou depois da tecla
MAX_RAJADA = 8                # cliques rápidos seguidos no resto de um monte (tomate vem 5)
PASSO_SLOT = 34               # distância entre os slots (10/12: bordas a cada 34 px, nas duas direções)
COLUNAS = 5
MAX_LINHAS = 8
AJUSTE = 2                    # px de folga ao comparar um slot com as comidas (o desenho anda 1-2 px)
VAZIO = 4.0                   # desvio do brilho abaixo disso = slot vazio (não compara)
BORDA_H = (33, 52)            # brilho das bordas de cima/baixo do slot (43 medido)
BORDA_V = (45, 65)            # brilho da borda da esquerda (55 medido)
PIXEL_MUDOU = 60              # um pixel "mudou" se algum canal mexeu mais que isso
PIXELS_MUDOU = 6              # quantos pixels mudados bastam (o número do monte muda ~20)
TENTATIVAS_PROVA = 2          # cliques num desenho recém-aprendido antes de dizer que não é comida
IGNORAR_SEG = 90              # desenho que não comeu com fome fica de lado por isso (s), não é apagado
PAUSA_BASE, PAUSA_MAX = 30, 900  # quando algo dá errado: espera 30, 60, 120... até 900 s (+0-10 s sorteados)
MAX_CICLOS_FALHOS = 5         # pausas seguidas sem conseguir comer nada: desliga com aviso (15/12)
MAX_F6_HORA = 15              # trava: conjurações por hora (janela móvel)
MAX_F6_SESSAO = 80            # trava: conjurações desde que a função foi ligada
COMIDAS_PARAR = 4             # já tem tantas comidas conhecidas na mochila: não conjura mais
MANA_COMIDA = 20              # custo do increo nutri (wiki)
# (15/12: o clique parou de comer por 1h35 e o F6 rodou ~260x sem limite: a comida encheu a mochila e caiu
# no chão, e a mana de todas as outras magias foi embora)
ESPERA_MAGIA = (1.8, 2.6)     # depois do F6: o jogo ignora usar item logo depois da magia
PRIORITARIA = "dragon_ham"    # comida prioritária: arquivo recursos/comidas/dragon_ham*.png (slot 28x28)
# (15/12: dá ~35 min de Fed; se tiver na mochila come ela antes de qualquer outra e nunca conjura)
MAX_APRENDIDAS = 80          # trava de segurança contra encher a pasta de imagens erradas
MATCH_SPEAR_SLOT = 0.5       # spear no 1º slot (mesmo piscando, fica acima disso): nunca é comida
APRENDER_ATE = 4.0           # s depois da tecla da magia em que um desenho novo pode ser aprendido
# (09/12: depois disso o que aparece no 1º slot é loot/item mexido, não a comida conjurada; antes
# o helper aprendeu um arco e um pedaço de mochila como "comida" e clicava neles)
# o canto de baixo à direita do slot tem a quantidade (ex. "5" no tomate): fica fora da comparação
MASCARA = np.ones((28, 28), bool)
MASCARA[17:, 10:] = False


def diferenca(a, b):
    return float(np.abs(a - b)[MASCARA].mean())


def diferenca_desenho(a, b):
    """Diferença média só nos pixels onde há desenho em a ou b (o fundo vazio não conta)."""
    frente = ((np.abs(a - FUNDO_SLOT).max(axis=2) > FRENTE) |
              (np.abs(b - FUNDO_SLOT).max(axis=2) > FRENTE)) & MASCARA
    if not frente.any():
        return 0.0
    return float(np.abs(a - b)[frente].mean())


def mudou_algo(a, b):
    """True se o slot mudou em qualquer lugar, contando a quantidade (54 -> 53 cogumelos só muda
    o número no canto, que diferenca() não olha)."""
    if a is None or b is None or a.shape != b.shape:
        return True
    return int((np.abs(a - b).max(axis=2) > PIXEL_MUDOU).sum()) >= PIXELS_MUDOU


def mudou(a, b):
    return a is None or b is None or a.shape != b.shape or diferenca(a, b) >= DIF_MUDOU


class LeitorComida:
    def __init__(self):
        self.loc_fed = tela.Localizador(tela.carregar_imagem(RECURSOS / "fed_ref.png"), MATCH_ICONE,
                                        area_frac=(0.12, 0, 0.6, 0.25), margem=30)
        self.loc_fome = tela.Localizador(tela.carregar_imagem(RECURSOS / "fome_ref.png"), MATCH_ICONE,
                                         area_frac=(0.78, 0, 1, 0.65), margem=30)
        self.loc_bp = tela.Localizador(tela.carregar_imagem(RECURSOS / "backpack_ref.png"),
                                       MATCH_BACKPACK, area_frac=(0.7, 0, 1, 1), margem=60,
                                       tela_toda=True)
        self.spear_ref = tela.carregar_imagem(RECURSOS / "spear_ref.png")
        self.seta_ref = tela.carregar_imagem(RECURSOS / "container_subir_ref.png")
        self._cache_titulos = (None, [])
        self.ignorar = set()  # desenhos postos de lado por um tempo (clicou com fome e não comeu)
        self.digitos = {}
        arq = RECURSOS / "fed_digitos.json"
        if arq.exists():
            for ch, linhas in json.loads(arq.read_text(encoding="utf-8")).items():
                self.digitos[ch] = np.array([[c == "#" for c in l] for l in linhas])
        COMIDAS.mkdir(exist_ok=True)
        self.comidas = {}
        for p in sorted(COMIDAS.glob("*.png")):
            try:
                img = tela.carregar_imagem(p).astype(np.int16)
            except FileNotFoundError:
                continue
            if img.shape[:2] == MASCARA.shape:
                self.comidas[p.stem] = img
        # desenhos que já se provaram não ser comida (mochila, spear...): nunca são aprendidos de novo
        self.nao_comidas = []
        for p in sorted((COMIDAS / "descartadas").glob("*.png")):
            try:
                img = tela.carregar_imagem(p).astype(np.int16)
            except FileNotFoundError:
                continue
            if img.shape[:2] == MASCARA.shape:
                self.nao_comidas.append(img)

    def com_fome(self, img):
        pos, _ = self.loc_fome.buscar(img)
        return pos is not None

    def ler_fed(self, img):
        """(tem_fed, minutos ou None, texto lido). Segundos ('45s') contam como 0 minuto."""
        pos, _ = self.loc_fed.buscar(img)
        if pos is None:
            return False, None, ""
        x, y = pos
        crop, _, _ = tela.recorte(img, x, y + 15, x + 40, y + 33)
        crop = crop.astype(np.int16)
        m = (crop[:, :, 1] > 130) & (crop[:, :, 1] - crop[:, :, 2] > 70)
        texto = "".join(self._reconhecer(g) for g in glifos(m))
        if len(texto) < 2 or "?" in texto or not texto[:-1].isdigit():
            return True, None, texto
        n, unidade = int(texto[:-1]), texto[-1]
        return True, {"m": n, "s": 0, "h": n * 60}.get(unidade), texto

    def _reconhecer(self, g):
        melhor, dist_melhor = "?", 10 ** 9
        for ch, t in self.digitos.items():
            if abs(t.shape[1] - g.shape[1]) > 1:
                continue
            w = max(t.shape[1], g.shape[1])
            a = np.zeros((10, w), bool)
            b = np.zeros((10, w), bool)
            a[:, :g.shape[1]] = g
            b[:, :t.shape[1]] = t
            d = int((a != b).sum())
            if d < dist_melhor:
                melhor, dist_melhor = ch, d
        return melhor if dist_melhor <= 5 else "?"

    def slot1(self, img):
        """(centro do 1º slot da Backpack, imagem do slot) ou (None, None)."""
        pos = self.principal(img)
        if pos is None:
            return None, None
        x, y = pos
        dx, dy, w, h = SLOT1
        patch, _, _ = tela.recorte(img, x + dx, y + dy, x + dx + w, y + dy + h)
        if patch.shape[:2] != (h, w):
            return None, None
        return (x + SLOT1_CENTRO[0], y + SLOT1_CENTRO[1]), patch.astype(np.int16)

    def slot1_eh_spear(self, img):
        """True se o 1º slot da Backpack tem uma Ethereal Spear (não pode ser comida nem aprendida)."""
        pos = self.principal(img)
        if pos is None:
            return False
        sx, sy = pos[0] + SLOT1[0], pos[1] + SLOT1[1]
        h, w = self.spear_ref.shape[:2]
        (x, y), sc = tela.achar(img, self.spear_ref, (sx - 8, sy - 8, sx + w + 8, sy + h + 8))
        return sc >= MATCH_SPEAR_SLOT and abs(x - sx) <= 6 and abs(y - sy) <= 6

    def titulos(self, img):
        """Cantos dos títulos "Backpack" na tela, a principal primeiro.

        A principal é a mochila das costas: a janela dela não tem o botão de subir (seta), as
        mochilas abertas dentro de outra têm. É nela que a comida conjurada cai. Antes o helper
        pegava a primeira "Backpack" que achasse, e com várias abertas olhava a errada."""
        if self._cache_titulos[0] is img:
            return self._cache_titulos[1]
        todos = [(x, y) for x, y, _ in tela.achar_todos(img, self.loc_bp.ref, MATCH_BACKPACK, maximo=8)]
        todos.sort(key=lambda c: (c[1], c[0]))
        principais = [c for c in todos if not self.tem_seta(img, *c)]
        if principais:
            cantos = principais[:1] + [c for c in todos if c != principais[0]]
            self.loc_bp.ultima = principais[0]
        else:
            ultimo, _ = self.loc_bp.buscar(img)  # só sub-mochilas abertas: fica com a de antes
            cantos = ([ultimo] if ultimo else []) + [c for c in todos if c != ultimo]
        self._cache_titulos = (img, cantos)
        return cantos

    def tem_seta(self, img, tx, ty):
        """True se a janela com título em (tx, ty) tem o botão de subir (é mochila dentro de outra)."""
        _, sc = tela.achar(img, self.seta_ref, (tx + 40, ty - 6, tx + 260, ty + 22))
        return sc >= MATCH_SETA

    def principal(self, img):
        t = self.titulos(img)
        return t[0] if t else None

    @staticmethod
    def _borda(cinza, sx, sy):
        """Quantas das 3 bordas (cima, baixo, esquerda) do slot com canto (sx, sy) parecem borda."""
        H, W = cinza.shape
        if sy < 2 or sx < 2 or sy + 30 > H or sx + 28 > W:
            return 0
        cima = cinza[sy - 2, sx:sx + 28].mean()
        baixo = cinza[sy + 29, sx:sx + 28].mean()
        esq = cinza[sy:sy + 28, sx - 2].mean()
        return int(BORDA_H[0] <= cima <= BORDA_H[1]) + int(BORDA_H[0] <= baixo <= BORDA_H[1]) + \
            int(BORDA_V[0] <= esq <= BORDA_V[1])

    def slots(self, img):
        """Cantos (x, y) de todos os slots inteiros e visíveis das "Backpack" abertas, em ordem
        (a principal primeiro, linha por linha). Uma linha só conta se a maioria dos slots dela tem
        borda: assim para no fim do container (ou no meio de uma linha cortada pela rolagem)."""
        cinza = img.astype(np.int16).sum(axis=2) / 3
        cantos = []
        for tx, ty in self.titulos(img):
            cantos += self.slots_de(cinza, tx, ty)
        return cantos

    def slots_de(self, cinza, tx, ty):
        """Cantos dos slots inteiros do container com título em (tx, ty)."""
        cantos = []
        if cinza.ndim == 3:
            cinza = cinza.astype(np.int16).sum(axis=2) / 3
        for r in range(MAX_LINHAS):
            linha = [(tx + SLOT1[0] + PASSO_SLOT * c, ty + SLOT1[1] + PASSO_SLOT * r)
                     for c in range(COLUNAS)]
            bordas = [self._borda(cinza, *c) for c in linha]
            if sum(b >= 2 for b in bordas) < 3:
                break
            cantos += [c for c, b in zip(linha, bordas) if b >= 1]
        return cantos

    def comida_em(self, img, canto, prefixo=None):
        """(nome, canto ajustado) da comida conhecida no slot de canto (x, y), ou (None, canto).
        Compara com AJUSTE px de folga, porque nem todo desenho guardado está no mesmo alinhamento.
        Com prefixo, só olha as comidas cujo nome começa com ele."""
        x, y = canto
        a = AJUSTE
        grande, _, _ = tela.recorte(img, x - a, y - a, x + 28 + a, y + 28 + a)
        if grande.shape[:2] != (28 + 2 * a, 28 + 2 * a):
            return None, canto
        grande = grande.astype(np.int16)
        if float(grande[a:a + 28, a:a + 28][MASCARA].std()) < VAZIO:
            return None, canto
        melhor, dif_melhor, canto_melhor = None, DIF_COMIDA, canto
        for dy in range(2 * a + 1):
            for dx in range(2 * a + 1):
                p = grande[dy:dy + 28, dx:dx + 28]
                for nome, ref in self.comidas.items():
                    if nome in self.ignorar or (prefixo and not nome.startswith(prefixo)):
                        continue
                    d = diferenca_desenho(ref, p)
                    if d < dif_melhor:
                        melhor, dif_melhor, canto_melhor = nome, d, (x - a + dx, y - a + dy)
        return melhor, canto_melhor

    def tem_prioritaria(self):
        return any(n.startswith(PRIORITARIA) for n in self.comidas)

    def achar_comida(self, img, prefixo=None):
        """(centro, canto, nome) da 1ª comida conhecida nas Backpacks abertas, ou None."""
        if prefixo and not any(n.startswith(prefixo) for n in self.comidas):
            return None
        for canto in self.slots(img):
            nome, aj = self.comida_em(img, canto, prefixo)
            if nome:
                return (aj[0] + 14, aj[1] + 14), aj, nome
        return None

    def contar_comidas(self, img):
        """Quantos slots visíveis têm comida conhecida, contando as postas de lado (ignorar)."""
        ig, self.ignorar = self.ignorar, set()
        try:
            return sum(1 for c in self.slots(img) if self.comida_em(img, c)[0])
        finally:
            self.ignorar = ig

    def slots_livres(self, img):
        """(livres, total) dos slots visíveis das Backpacks abertas."""
        cantos = self.slots(img)
        livres = 0
        for c in cantos:
            p = self.patch_em(img, c)
            if p is not None and float(p[MASCARA].std()) < VAZIO:
                livres += 1
        return livres, len(cantos)

    @staticmethod
    def patch_em(img, canto):
        x, y = canto
        p, _, _ = tela.recorte(img, x, y, x + 28, y + 28)
        return p.astype(np.int16) if p.shape[:2] == (28, 28) else None

    def qual_comida(self, patch):
        if patch is None:
            return None
        melhor, dif_melhor = None, DIF_COMIDA
        for nome, ref in self.comidas.items():
            if nome in self.ignorar:
                continue
            d = diferenca_desenho(ref, patch)
            if d < dif_melhor:
                melhor, dif_melhor = nome, d
        return melhor

    def aprender_comida(self, patch):
        aprendidas = [n for n in self.comidas if n.startswith("comida_")]
        if len(aprendidas) >= MAX_APRENDIDAS:
            return None
        if any(diferenca_desenho(r, patch) < DIF_COMIDA for r in self.nao_comidas):
            return None  # já foi descartado antes (não é comida)
        nome = f"comida_{time.strftime('%Y%m%d_%H%M%S')}"
        n = 2
        while nome in self.comidas or (COMIDAS / f"{nome}.png").exists():
            nome = f"comida_{time.strftime('%Y%m%d_%H%M%S')}_{n}"  # dois no mesmo segundo
            n += 1
        tela.salvar_imagem(COMIDAS / f"{nome}.png", patch.astype(np.uint8))
        self.comidas[nome] = patch
        return nome

    def esquecer_comida(self, nome):
        """Tira um desenho aprendido que não era comida. O arquivo vai para recursos/comidas/
        descartadas (dá para devolver se foi engano); desenho de fábrica nunca é tirado."""
        if not nome.startswith("comida_"):
            return
        self.comidas.pop(nome, None)
        try:
            pasta = COMIDAS / "descartadas"
            pasta.mkdir(exist_ok=True)
            arq = COMIDAS / f"{nome}.png"
            try:
                self.nao_comidas.append(tela.carregar_imagem(arq).astype(np.int16))
            except FileNotFoundError:
                pass
            arq.replace(pasta / f"{nome}.png")
        except OSError:
            pass


class Comida(Funcao):
    chave = "comida"
    CRITICA = True

    def conferir_valores(self):
        c = self.cfg
        if c["comida_min"] >= c["comida_alvo"]:
            return [f"\"Comer quando faltar até\" ({c['comida_min']} min) não é menor que \"Comer até "
                    f"chegar em\" ({c['comida_alvo']} min): vai ficar comendo sem parar"]
        return []
    nome = "Comida"
    descricao = ("Come sozinho quando o Fed está acabando. Se não tiver comida no 1º espaço da "
                 "Backpack, usa a magia de comida. A Backpack precisa estar aberta.")
    ajustes = [
        ["Comer quando faltar até", "comida_min", "min de Fed"],
        ["~O momento é sorteado a cada vez. Se sair 0, ele deixa o Fed acabar e fica com fome por:"],
        ["entre", "comida_fome_min", "e", "comida_fome_max", "segundos"],
        ["Comer até chegar em", "comida_alvo", "min de Fed"],
        ["Tecla da magia:", "tecla_comida"],
        ["Só conjura se sobrar", "comida_reserva", "de mana depois da magia (para flash e cura)"],
    ]

    def preparar(self):
        self.leitor = LeitorComida()
        self.comendo = False
        self.falhas_tecla = 0
        self.sem_efeito = 0
        self.base = None  # como o 1º slot estava antes da tecla: tudo diferente disso é comida nova
        self.t_tecla = 0.0       # quando apertou a magia de comida (só aprende logo depois dela)
        self.provisorias = set()  # desenhos recém-aprendidos: valem só se a comida sair no 1º clique
        self.tentativas = {}      # desenho em prova -> cliques sem efeito
        self.ignorados = {}       # desenho -> até quando fica de lado
        self.pausa_ate = 0.0      # algo deu errado: espera até aqui e tenta de novo
        self.foto = {}            # slots da Backpack principal antes da magia
        self.mana = LeitorMana()
        if self.manter_estado and hasattr(self, "f6_horas"):
            # religada pelo Vigia: os contadores de segurança continuam (senão religar furava as travas)
            self.manter_estado = False
        else:
            self.manter_estado = False
            self.f6_horas = deque()   # instantes dos F6 da última hora
            self.f6_total = 0
            self.ciclos_falhos = 0    # pausas seguidas sem comer nada (backoff / desliga)
        self.avisou_mana = 0.0
        self.sortear()
        if not self.leitor.tem_prioritaria():
            self.log(f"sem imagem do Dragon Ham (recursos/comidas/{PRIORITARIA}.png): ele não é priorizado. "
                     "Rode ferramentas\\salvar_dragon_ham.py com o jogo aberto.", "aviso")

    def sortear(self):
        """Sorteia quando vai ser a próxima refeição."""
        self.gatilho = self.h.inteiro(0, max(0, int(self.cfg["comida_min"])))
        self.espera_fome = self.h.inteiro(*self.cfg.faixa("comida_fome_min", "comida_fome_max"))
        self.fome_desde = None
        if self.gatilho:
            self.log(f"próxima refeição: quando o Fed ficar abaixo de {self.gatilho}m")
        else:
            self.log(f"próxima refeição: deixa o Fed acabar e espera {self.espera_fome}s com fome")

    def ao_mudar_config(self, chave):
        if chave in ("comida_min", "comida_fome_min", "comida_fome_max") and self.ligada and not self.comendo:
            self.sortear()

    def hora_de_comer(self, fome, valor):
        if self.gatilho:
            return fome or valor < self.gatilho
        if not (fome or valor < 0):
            self.fome_desde = None
            return False
        if self.fome_desde is None:
            self.fome_desde = time.time()
            self.log(f"Fed acabou. Esperando {self.espera_fome}s antes de comer.")
        return time.time() - self.fome_desde >= self.espera_fome

    def comida_no_slot(self, patch, img=None):
        """Nome da comida no 1º slot, ou None. Aprende desenhos novos do monte (tomate 5, 4, 3...).

        Spear no slot nunca conta como comida (o efeito que pisca nela parecia "desenho novo").
        """
        if img is not None and self.leitor.slot1_eh_spear(img):
            return None
        nome = self.leitor.qual_comida(patch)
        if nome or patch is None or self.base is None or not mudou(patch, self.base):
            return nome
        if self.ciclos_falhos or self.leitor.ignorar:
            return None  # o problema é o clique, não a falta de desenho: aprender só envenena a pasta
        if time.monotonic() - self.t_tecla > APRENDER_ATE:
            return None  # mudou bem depois da magia: é loot/item mexido, não a comida conjurada
        nome = self.leitor.aprender_comida(patch)
        if nome:
            self.provisorias.add(nome)
            self.log(f"desenho novo de comida no 1º slot, guardei como {nome} (confiro no 1º clique)", "aviso")
        else:
            self.log("muitas comidas aprendidas; apague as erradas em recursos/comidas", "aviso")
        return nome

    def mana_agora(self, img):
        """Mana atual (leitura rápida da barra), ou None se não achei o painel Health."""
        try:
            return self.mana.mana(img, int(self.cfg["mana_total"]))
        except Exception as e:
            self.log(f"não consegui ler a mana ({e}): conjuro sem conferir", "aviso")
            return None

    def guardar_print(self, img):
        try:
            pasta = RECURSOS.parent / "logs" / "diagnostico"
            pasta.mkdir(parents=True, exist_ok=True)
            arq = pasta / f"comida_sem_efeito_{time.strftime('%Y%m%d_%H%M%S')}.png"
            tela.salvar_imagem(arq, img)
            self.log(f"o clique não comeu: guardei a tela em {arq.name} (logs/diagnostico)", "aviso")
        except Exception as e:
            self.log(f"não consegui guardar o print do diagnóstico: {e}", "aviso")

    def fotografar_mochila(self, img):
        """Guarda como estão os slots da Backpack principal antes da magia de comida."""
        principal = self.leitor.titulos(img)[:1]
        cantos = self.leitor.slots_de(img, *principal[0]) if principal else []
        self.foto = {c: self.leitor.patch_em(img, c) for c in cantos}

    def aprender_monte(self, img):
        """Logo depois da magia, sem comida conhecida à vista: se um só slot da Backpack principal
        mudou (o monte de comida cresceu, ex. 54 -> 55 cogumelos), aquele é a comida conjurada.
        Devolve (centro, canto, nome) ou None."""
        if not self.foto or time.monotonic() - self.t_tecla > APRENDER_ATE:
            return None
        if self.ciclos_falhos or self.leitor.ignorar:
            return None
        mudados = [c for c, antes in self.foto.items()
                   if antes is not None and mudou_algo(self.leitor.patch_em(img, c), antes)]
        if len(mudados) != 1:
            return None  # nada mudou, ou mexeram em vários (item novo empurrou tudo): não arrisca
        canto = mudados[0]
        patch = self.leitor.patch_em(img, canto)
        if patch is None or float(patch[MASCARA].std()) < VAZIO:
            return None
        nome = self.leitor.aprender_comida(patch)
        if not nome:
            return None
        self.provisorias.add(nome)
        self.log(f"o monte do slot {canto} cresceu com a magia: guardei o desenho como {nome} "
                 "(confiro no 1º clique)", "aviso")
        return (canto[0] + 14, canto[1] + 14), canto, nome

    def ler(self):
        img = self.capturar()
        if img is None:
            return None
        fome = self.leitor.com_fome(img)
        tem, minutos, texto = self.leitor.ler_fed(img)
        return img, fome, tem, minutos, texto

    def comer_resto_do_monte(self, pos, canto, antes):
        """Depois do 1º clique: se ainda tem comida no slot (monte, ex. 5 tomates), clica rápido
        até acabar, sem a pausa normal. Para quando o slot não muda com o clique (cheio).
        Devolve False se mandaram desligar."""
        cliques, olhadas, parado = 0, 0, False
        while cliques < MAX_RAJADA and olhadas < MAX_RAJADA * 2:
            olhadas += 1
            if not self.esperar(self.h.entre(0.12, 0.28)):
                return False
            if self.ctx.pausado.is_set():
                return True
            img = self.capturar()
            if img is None:
                return True
            agora = self.leitor.patch_em(img, canto)
            if agora is None or not self.leitor.comida_em(img, canto)[0]:
                return True  # o monte acabou
            if not mudou_algo(agora, antes):
                if parado:
                    return True  # duas olhadas e o clique não comeu nada: cheio ("You are full")
                parado = True    # o jogo pode só não ter atualizado ainda: olha mais uma vez
                continue
            if not self.ctx.entrada.clique_direito(self.jogo, *pos, raio=SLOT_RAIO):
                return True
            self.somar("cliques")
            cliques += 1
            antes, parado = agora, False
        return True

    def conferir_provisoria(self, subiu, comeu, comida, com_fome=False):
        """Depois de clicar numa comida.

        Desenho recém-aprendido só vira comida se o Fed subiu E o slot mudou (a comida saiu ou o
        monte diminuiu): uma mochila clicada não muda, e o Fed subindo sozinho pode ser da comida
        anterior (foi assim que uma mochila roxa virou "comida" em 13/12). Ganha 2 cliques antes de
        ser descartado, porque o jogo às vezes ignora o 1º (logo depois da magia).
        Desenho já conhecido nunca é apagado (antes isso apagava a carne de verdade): se com fome o
        clique não fez nada, ele só fica de lado por IGNORAR_SEG e o helper tenta outra comida/F6."""
        if comida in self.provisorias:
            if subiu and comeu:
                self.provisorias.discard(comida)
                self.tentativas.pop(comida, None)
                self.log(f"{comida} é comida mesmo", "ok")
                return
            n = self.tentativas.get(comida, 0) + 1
            self.tentativas[comida] = n
            if n < TENTATIVAS_PROVA:
                return
            self.provisorias.discard(comida)
            self.tentativas.pop(comida, None)
            self.leitor.esquecer_comida(comida)
            self.log(f"cliquei {n}x em {comida} e não comeu: não era comida, tirei o desenho "
                     "(foi para recursos/comidas/descartadas)", "aviso")
            return
        if com_fome and not subiu and not comeu:
            self.ignorados[comida] = time.monotonic() + IGNORAR_SEG
            self.leitor.ignorar.add(comida)
            self.log(f"cliquei em {comida} com fome e nada mudou: deixo ele de lado por "
                     f"{IGNORAR_SEG}s e procuro outra comida", "aviso")

    def soltar_ignorados(self):
        agora = time.monotonic()
        for nome, ate in list(self.ignorados.items()):
            if agora >= ate:
                del self.ignorados[nome]
                self.leitor.ignorar.discard(nome)

    def pausar(self, motivo):
        """Em vez de desligar: avisa, espera um tempo sorteado e tenta tudo de novo."""
        self.ciclos_falhos += 1
        if self.ciclos_falhos >= MAX_CICLOS_FALHOS:
            raise Parada(f"{motivo}. {self.ciclos_falhos} tentativas seguidas sem conseguir comer: desliguei a "
                         "Comida para não gastar mana. Confira a Backpack, o clique no jogo e se há comida lá.")
        seg = min(PAUSA_MAX, PAUSA_BASE * 2 ** (self.ciclos_falhos - 1)) + self.h.inteiro(0, 10)
        self.pausa_ate = time.monotonic() + seg
        self.falhas_tecla = self.sem_efeito = 0
        self.base, self.foto = None, {}
        self.log(f"{motivo}. Tento de novo em {seg}s (não desliguei).", "erro")

    def terminar_refeicao(self, msg):
        self.comendo = False
        self.sem_efeito = 0
        self.ciclos_falhos = 0
        self.base = None
        self.foto = {}
        self.ultima_comida = None
        self.provisorias.clear()
        self.tentativas.clear()
        self.log(msg, "ok")
        self.sortear()

    def passo(self):
        alvo = int(self.cfg["comida_alvo"])
        tecla = self.cfg["tecla_comida"].upper()
        self.soltar_ignorados()
        resta = self.pausa_ate - time.monotonic()
        if resta > 0:
            self.status(f"deu problema para comer  ·  tento de novo em {int(resta) + 1}s", "erro")
            return min(1.0, resta)
        lido = self.ler()
        if lido is None:  # jogo fechado/minimizado: o status já explica
            return 3.0
        img, fome, tem, minutos, texto = lido
        desc = "com fome" if fome else (f"Fed {texto}" if tem else "sem Fed")

        if tem and minutos is None and not fome:
            self.status(f"não li o timer do Fed ('{texto}')", "aviso")
            return 1.0
        valor = minutos if (tem and minutos is not None) else -1

        if not self.comendo and self.hora_de_comer(fome, valor):
            self.comendo, self.falhas_tecla, self.sem_efeito = True, 0, 0
            self.log(f"{desc}: comendo até {alvo}m")
        if self.comendo and not fome and valor >= alvo:
            # chegou no alvo: só continua se ainda sobrou comida desta rodada no slot (resto do monte)
            _, patch = self.leitor.slot1(img)
            if self.base is None or patch is None or not mudou(patch, self.base):
                self.somar("refeições")
                self.terminar_refeicao(f"pronto: Fed {texto}")
        if not self.comendo:
            if self.gatilho:
                prox = f"come abaixo de {self.gatilho}m"
            elif self.fome_desde:
                prox = f"come em {max(0, int(self.espera_fome - (time.time() - self.fome_desde)))}s"
            else:
                prox = "deixa acabar"
            self.status(f"{desc}  ·  {prox}", "ok")
            return 1.0 if self.fome_desde else 3.0

        if self.sem_efeito >= 3:
            # cliquei e o timer não subiu: cheio ("You are full") ou o clique não pegou
            if fome or not tem:
                self.pausar("cliquei 3x na comida e nada mudou (Backpack fechada/coberta?)")
                return 1.0
            self.terminar_refeicao(f"o timer parou em {texto} (cheio?). Próxima refeição já sorteada.")
            return 3.0

        pos, patch = self.leitor.slot1(img)
        if pos is None:
            self.status("não achei a Backpack aberta no jogo", "erro")
            return 3.0

        canto = (pos[0] - SLOT1_CENTRO[0] + SLOT1[0], pos[1] - SLOT1_CENTRO[1] + SLOT1[1])
        prio = self.leitor.achar_comida(img, PRIORITARIA)
        if prio:
            pos, canto, comida = prio
            patch = self.leitor.patch_em(img, canto)
        else:
            comida = self.comida_no_slot(patch, img)
        if not comida:
            # a comida pode estar em outro slot: a conjurada que é igual a um monte já guardado vai
            # para o monte, e comida achada no loot fica onde caiu
            achado = self.leitor.achar_comida(img) or self.aprender_monte(img)
            if achado:
                pos, canto, comida = achado
                patch = self.leitor.patch_em(img, canto)
        if comida:
            self.status(f"{desc}  ·  comendo {comida}", "aviso")
            if comida != getattr(self, "ultima_comida", None):
                self.log(f"comendo {comida} (slot em {pos})")
                self.ultima_comida = comida
            if not self.clicar_direito(*pos, raio=SLOT_RAIO):
                return 0.5
            self.somar("cliques")
            if not comida.startswith(PRIORITARIA) and not self.comer_resto_do_monte(pos, canto, patch):
                return 0  # (a prioritária é um clique por vez: o Fed passa do alvo e o monte é poupado)
            if not self.esperar(self.h.entre(1.0, 1.6)):
                return 0
            lido2 = self.ler()
            if lido2 is None:
                return 3.0
            img2, fome2, tem2, min2, _ = lido2
            valor2 = min2 if (tem2 and min2 is not None) else -1
            subiu = (tem2 and not tem) or valor2 > valor or (fome and not fome2)
            # comida pequena dá só segundos de Fed e o timer (em minutos) não mexe: se o slot mudou, ela
            # foi comida (antes isso contava como "sem efeito" e a refeição parava com "cheio?" cedo)
            patch2 = self.leitor.patch_em(img2, canto)
            comeu = patch2 is not None and mudou_algo(patch2, patch)
            self.conferir_provisoria(subiu, comeu, comida, com_fome=fome and fome2)
            self.sem_efeito = 0 if (subiu or comeu or (tem2 and min2 is None)) else self.sem_efeito + 1
            if subiu or comeu:
                self.falhas_tecla = 0
                self.ciclos_falhos = 0
            elif not self.leitor.ignorar:
                self.guardar_print(img2)  # 1º clique sem efeito: guarda a tela para diagnosticar
            return 0.3

        # sem comida no 1º slot: só conjura se fizer sentido
        n_comidas = self.leitor.contar_comidas(img)
        livres, visiveis = self.leitor.slots_livres(img)
        limite = 1 if self.leitor.ignorar else COMIDAS_PARAR  # comida de lado = o problema é o clique
        if n_comidas >= limite or (visiveis and livres == 0):
            self.pausar(f"já há {n_comidas} comida(s) na mochila e {livres} slot(s) livre(s): não conjuro mais "
                        "(o problema é comer, não falta de comida)")
            return 1.0
        agora = time.monotonic()
        while self.f6_horas and agora - self.f6_horas[0] > 3600:
            self.f6_horas.popleft()
        if len(self.f6_horas) >= MAX_F6_HORA or self.f6_total >= MAX_F6_SESSAO:
            raise Parada(f"já conjurei comida {len(self.f6_horas)}x na última hora e {self.f6_total}x desde que "
                         "liguei: desliguei a Comida (limite de segurança contra encher a mochila e gastar mana)")
        mana = self.mana_agora(img)
        reserva = int(self.cfg["comida_reserva"])
        if mana is not None and mana < MANA_COMIDA + reserva:
            if agora - self.avisou_mana > 60:
                self.avisou_mana = agora
                self.log(f"mana {mana}: pouca para {tecla} (custa {MANA_COMIDA} + reserva {reserva} das outras "
                         "magias). Não conjuro; espero a mana subir.", "aviso")
            self.status(f"{desc}  ·  mana {mana}, esperando para {tecla}", "aviso")
            return 5.0
        if self.falhas_tecla >= self.cfg["max_tentativas"]:
            self.pausar(f"{self.falhas_tecla}x {tecla} e nenhuma comida apareceu nas Backpacks abertas "
                        "(falta de mana? hotkey certa?)")
            return 1.0
        self.status(f"{desc}  ·  apertando {tecla}", "aviso")
        self.base = patch  # o que estava no slot antes: quando voltar a isso, o monte acabou
        self.fotografar_mochila(img)
        ok = self.apertar_magia("tecla_comida")
        if ok is None:
            self.status(f"{desc}  ·  esperando a vez (outra magia)", "aviso")
            return self.h.entre(0.2, 0.4)
        if ok:
            if self.falhas_tecla == 0:
                self.log(f"nenhuma comida nas Backpacks: apertei {tecla} (magia de comida)")
            self.t_tecla = time.monotonic()
            self.f6_horas.append(self.t_tecla)
            self.f6_total += 1
            self.falhas_tecla += 1
            self.somar(tecla)
            self.esperar(self.h.entre(*ESPERA_MAGIA))
        return 0.3  # a próxima rodada vê a comida nova (e aprende o desenho, se for novo)


def testar(janela="Medivia"):
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    L = LeitorComida()
    tem, minutos, texto = L.ler_fed(img)
    pos, patch = L.slot1(img)
    print(f"fome: {L.com_fome(img)}  fed: {tem}  minutos: {minutos} (lido '{texto}')")
    if L.slot1_eh_spear(img):
        print(f"1º slot da Backpack: {pos}  tem uma spear (não é comida)")
    else:
        print(f"1º slot da Backpack: {pos}  comida: {L.qual_comida(patch)}")
    slots = L.slots(img)
    print(f"Backpacks abertas: {L.titulos(img)}  ·  {len(slots)} slots visíveis")
    for canto in slots:
        nome, aj = L.comida_em(img, canto)
        if nome:
            print(f"  comida {nome} no slot {canto} (clique em {(aj[0] + 14, aj[1] + 14)})")
