"""Cavebot: grava uma rota pelo minimapa e fica dando a volta nela (só rota e andar).

Duas funções na aba Caçada:
- **Gravar rota**: ligada, guarda um "ponto" (o minimapa inteiro naquele lugar) a cada
  `rota_passo_px` pixels que você anda no minimapa. Desligou = rota salva em recursos/rota/.
- **Cavebot**: segue os pontos em volta (andando no teclado, WASD, na direção do ponto). Atacar,
  lootear e contar as mortes é do **Auto-ataque** (ataque.py): com os dois ligados, o Cavebot para de
  andar enquanto o Auto-ataque está lutando/looteando e segue quando a Battlelist esvazia. Com o
  Auto-ataque desligado, só anda a rota.

Leitura (medida em 08/12 na tela 1920x1080, client 1920x1009, escala 100%):
- Minimapa: acha o título "Minimap" (recursos/minimap_ref.png). O mapa fica logo abaixo:
  do título (x-19, y+20) até (x+360, y+185); 379 x 165 px, você no meio.
- Vida: barra vermelha do painel Health (leitura em cura.py). Curar é da função **Cura** (aba Cura);
  o Cavebot só para de andar e dá bip com a vida abaixo de `cavebot_alerta_pct`.

Perder a rota (08/12, melhorias): nenhum ponto no minimapa não desliga mais na hora. Ele dá bip,
procura o ponto gravado mais PERTO (de qualquer parte da rota, não só os da frente) e continua dali;
só desiste depois de `cavebot_perdido_seg` segundos. Enquanto o Auto-ataque está lutando, não conta
como perdido (a luta pode te puxar para fora da rota). Se o motivo é o zoom do minimapa ter mudado
depois de gravar, ele diz isso e quanto mudou (medido com a rota antiga, gravada em outro zoom).

Vários andares e ações no ponto (23/12): cada ponto tem um andar (1, 2...) e, se quiser, uma ação
(escada, porta, esperar, falar, tecla, ir). Na gravação, o minimapa que muda de repente (e continua
mudado por 3 olhadas) vira troca de andar. Ao andar, ele compara só com os pontos do andar atual; só
procura nos outros andares quando se perde. Toda ação tem teto de tentativas. Rota antiga = andar 1.
"""
import json
import math
import os
import re
import time

import cv2
import numpy as np

from .. import tela
from ..config import RECURSOS
from ..entrada import _VK
from .ataque import LacoRapido
from .base import Funcao, Parada
from .cura import vida
from .magia import LeitorMana
from .pele import ComMapa

PASTA_ROTA = RECURSOS / "rota"
MATCH_TITULO = 0.85
MAPA_OFFSET = (-19, 20, 360, 185)   # retângulo do minimapa em relação ao canto do título
MATCH_PONTO = 0.5                   # nota mínima para o ponto estar no minimapa (outro andar/longe = 0)
# zoom: parte do minimapa sem os botões dos cantos (Center/H, W, setas e +/-), em px do recorte
ZOOM_MEIO = (70, 30, 310, 135)
ZOOM_FATORES = (2, 4, 0.5, 0.25)    # zoom de agora / zoom da gravação
ZOOM_NOTA = 0.68                    # medido 08/12: zoom certo 0,73–0,97; errado <= 0,60
ZOOM_FOLGA = 0.15                   # e pelo menos isso acima do 2º melhor fator

# andares e ações
ANDAR_MAX = 20
NOME_MAX, TEXTO_MAX = 40, 100
OLHADAS_TROCA = 3                   # olhadas seguidas sem bater para a gravação aceitar troca de andar
OLHADAS_TROCA_MAX = 8               # aceita mesmo com as imagens novas ainda mudando muito
ESCADA_TENTATIVAS = 4
ESCADA_PERTO_MAX = 8                # passos "quase em cima" da escada antes de aceitar que chegou
PORTA_TENTATIVAS = 3
PORTA_PASSOS = 2                    # passos dados depois da porta para considerar aberta
ACAO_FALHAS = 3                     # tecla/chat que não sai: tentativas
IR_MAX = 5                          # saltos "ir" seguidos sem dar um passo
SUMIU_MAX = 5                       # vezes que volta atrás do mesmo ponto sem ele aparecer (buraco na rota)
REFAZER_MAX = 5                     # ações do mesmo ponto recomeçadas porque a luta tirou você do lugar
UMA_VEZ = ("esperar", "falar", "tecla")  # ações que não se repetem se ele voltar ao ponto sem ter avançado
TROCAS_MAX = 6                      # trocas de andar seguidas sem chegar em ponto nenhum
TIPOS_ACAO = ("passar", "escada", "porta", "esperar", "falar", "tecla", "ir")


# ---------------------------------------------------------------- leitura
class Minimapa:
    def __init__(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "minimap_ref.png"), MATCH_TITULO,
                                    area_frac=(0, 0, 0.4, 0.6), margem=30, tela_toda=True)

    def area(self, img):
        """(x0, y0, x1, y1) do minimapa na imagem, ou None."""
        pos, _ = self.loc.buscar(img)
        if pos is None:
            return None
        x, y = pos
        a = (x + MAPA_OFFSET[0], y + MAPA_OFFSET[1], x + MAPA_OFFSET[2], y + MAPA_OFFSET[3])
        H, W = img.shape[:2]
        if a[0] < 0 or a[1] < 0 or a[2] > W or a[3] > H:
            return None
        return a

    def recorte(self, img):
        """(imagem do minimapa, área) ou (None, None)."""
        a = self.area(img)
        if a is None:
            return None, None
        x0, y0, x1, y1 = a
        return img[y0:y1, x0:x1].copy(), a


def molde_do_meio(mm):
    """O que um ponto guarda: o minimapa inteiro naquele lugar (você no meio dele).
    Medido em 08/12 na Larva Cave: o minimapa está em 16 px por tile e o chão de areia se repete
    a cada tile, então um recorte pequeno "bate" em qualquer lugar. Com a tela toda do minimapa,
    paredes e pedras decidem."""
    return mm.copy()


def _cinza(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)


def _residuo(a, b, sx, sy):
    """Diferença média (0-255) entre b e a deslocada de (sx, sy), e quanto das duas se sobrepõe."""
    H, W = a.shape[:2]
    ya, yb = max(0, sy), min(H, H + sy)
    xa, xb = max(0, sx), min(W, W + sx)
    if yb - ya < 8 or xb - xa < 8:
        return 999.0, 0.0
    d = np.abs(b[ya:yb, xa:xb] - a[ya - sy:yb - sy, xa - sx:xb - sx]).mean()
    return float(d), (yb - ya) * (xb - xa) / (H * W)


_JANELAS = {}


def onde_esta(mm, ponto):
    """((dx, dy) do ponto em relação a você, em px do minimapa, nota 0–1). dx>0 = à direita.

    Compara o minimapa de agora com o guardado no ponto: primeiro por correlação de fase (acha o
    deslocamento usando a imagem toda), depois, se não bater, procurando um pedaço grande do meio
    do ponto. Confere sempre quanto as duas imagens ficam parecidas no deslocamento achado
    (medido: mesmo lugar 3–4 de diferença; lugar errado 18–27)."""
    if mm.shape != ponto.shape:
        return (0, 0), 0.0
    a, b = _cinza(ponto), _cinza(mm)
    H, W = a.shape
    janela = _JANELAS.get((W, H))
    if janela is None:
        janela = _JANELAS[(W, H)] = cv2.createHanningWindow((W, H), cv2.CV_32F)
    candidatos = []
    (sx, sy), _ = cv2.phaseCorrelate(a, b, janela)
    candidatos.append((int(round(sx)), int(round(sy))))
    # pedaço do meio do ponto (~60% x 60%) procurado no minimapa de agora
    pw, ph = int(W * 0.3), int(H * 0.3)
    cx, cy = W // 2, H // 2
    pedaco = a[cy - ph:cy + ph, cx - pw:cx + pw]
    r = cv2.matchTemplate(b, pedaco, cv2.TM_SQDIFF)
    _, _, (x, y), _ = cv2.minMaxLoc(r)
    candidatos.append((x + pw - cx, y + ph - cy))
    melhor = ((0, 0), 0.0)
    for sx, sy in candidatos:
        res, sobra = _residuo(a, b, sx, sy)
        nota = max(0.0, 1.0 - res / 20.0) if sobra >= 0.3 else 0.0
        if nota > melhor[1]:
            melhor = ((sx, sy), nota)
    return melhor


def _nota_molde(img, molde):
    if molde.shape[0] >= img.shape[0] or molde.shape[1] >= img.shape[1] or float(molde.std()) < 4:
        return 0.0
    return float(cv2.matchTemplate(img, molde, cv2.TM_CCOEFF_NORMED).max())


def zoom_mudou(mm, pontos):
    """Fator (zoom de agora / zoom da gravação, ex.: 2 = mais perto, 0.25 = bem mais longe) se o
    minimapa de agora bate com algum ponto em OUTRO zoom; None se não dá para dizer.

    Medido em 08/12 com a rota de verdade: a rota antiga (recursos/rota/anterior, gravada com o
    minimapa 4x mais longe) bate com a atual no fator 0,25 com nota 0,73–0,85 e nos outros <= 0,47.
    Pontos vizinhos no mesmo zoom dão <= 0,6 nos fatores errados."""
    if mm is None or not pontos:
        return None
    b = _cinza(mm)
    x0, y0, x1, y1 = ZOOM_MEIO
    melhores = {f: 0.0 for f in ZOOM_FATORES}
    for ponto in pontos:
        if ponto.shape != mm.shape:
            continue
        a = _cinza(ponto)
        for f in ZOOM_FATORES:
            if f >= 1:   # agora mais perto: o de agora, encolhido, cabe dentro do ponto
                molde = cv2.resize(b[y0:y1, x0:x1], None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA)
                nota = _nota_molde(a, molde)
            else:        # agora mais longe: o ponto, encolhido, cabe dentro do de agora
                molde = cv2.resize(a[y0:y1, x0:x1], None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                nota = _nota_molde(b, molde)
            melhores[f] = max(melhores[f], nota)
    ordem = sorted(melhores.items(), key=lambda kv: kv[1], reverse=True)
    (f1, n1), (_, n2) = ordem[0], ordem[1]
    if n1 >= ZOOM_NOTA and n1 - n2 >= ZOOM_FOLGA:
        return f1
    return None


def texto_zoom(f):
    if f >= 1:
        return f"o minimapa está {f:g}x MAIS PERTO que na gravação: aperte o - do minimapa até voltar"
    return f"o minimapa está {1 / f:g}x MAIS LONGE que na gravação: aperte o + do minimapa até voltar"


# ---------------------------------------------------------------- rota em disco
_RESERVADOS = {"anterior", "con", "prn", "aux", "nul", *(f"com{n}" for n in range(10)),
               *(f"lpt{n}" for n in range(10))}


def validar_nome(nome):
    """Nome de rota limpo ("" = principal). ValueError se não servir de nome de pasta."""
    nome = str(nome or "").strip()
    if not nome:
        return ""
    if len(nome) > NOME_MAX:
        raise ValueError(f"nome de rota grande demais (máximo {NOME_MAX} letras)")
    if re.search(r'[\\/:*?"<>|\x00-\x1f]', nome) or ".." in nome or nome.startswith(".") or nome.endswith("."):
        raise ValueError(f"nome de rota inválido: {nome!r} (sem barras, dois pontos, .. ou ponto no começo/fim)")
    if nome.split(".")[0].strip().lower() in _RESERVADOS:
        raise ValueError(f"nome de rota reservado: {nome!r}")
    return nome


def pasta_da_rota(nome=""):
    nome = validar_nome(nome)
    return PASTA_ROTA / nome if nome else PASTA_ROTA


def _ler_json(pasta):
    """O rota.json como dict, {} se não existe. ValueError se estiver estragado."""
    arq = pasta / "rota.json"
    if not arq.exists():
        return {}
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if not isinstance(dados, dict) or not isinstance(dados.get("pontos", []), list):
            raise ValueError("formato inesperado")
    except (OSError, ValueError) as e:
        raise ValueError(f"não consegui ler {arq.name} da rota: {e}") from e
    return dados


def _gravar_json(pasta, dados):
    """Grava por um arquivo temporário e troca de uma vez: nunca fica um rota.json pela metade."""
    tmp = pasta / "rota.json.tmp"
    tmp.write_bytes(json.dumps(dados, indent=2, ensure_ascii=False).encode("utf-8"))
    os.replace(tmp, pasta / "rota.json")


def _inteiro(v, minimo, maximo, o_que):
    try:
        n = int(v)
        if isinstance(v, bool) or n != float(v):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{o_que}: precisa ser um número inteiro") from None
    if not minimo <= n <= maximo:
        raise ValueError(f"{o_que}: fora da faixa {minimo} a {maximo}")
    return n


def normalizar_acao(acao):
    """A ação só com as chaves do tipo dela. ValueError com texto claro se não servir."""
    if acao is None:
        return {"tipo": "passar"}
    if not isinstance(acao, dict) or acao.get("tipo") not in TIPOS_ACAO:
        raise ValueError(f"ação inválida: o tipo tem de ser um de {', '.join(TIPOS_ACAO)}")
    tipo = acao["tipo"]
    nova = {"tipo": tipo}
    if tipo == "escada":
        direcao = acao.get("direcao", "descer")
        if direcao not in ("descer", "subir"):
            raise ValueError('escada: direção tem de ser "descer" ou "subir"')
        nova["direcao"] = direcao
        nova["andar"] = _inteiro(acao.get("andar"), 1, ANDAR_MAX, "escada: andar de destino")
    elif tipo == "esperar":
        try:
            seg = float(acao.get("segundos"))
        except (TypeError, ValueError):
            raise ValueError("esperar: diga quantos segundos") from None
        if not 0.2 <= seg <= 600:
            raise ValueError("esperar: de 0,2 a 600 segundos")
        nova["segundos"] = seg
    elif tipo == "falar":
        texto = str(acao.get("texto") or "").strip()
        if not texto:
            raise ValueError("falar: escreva o texto")
        if len(texto) > TEXTO_MAX or any(ord(c) < 32 or ord(c) == 127 or ord(c) > 0xFFFF for c in texto):
            raise ValueError(f"falar: até {TEXTO_MAX} letras, sem quebra de linha nem emoji")
        nova["texto"] = texto
    elif tipo == "tecla":
        tecla = str(acao.get("tecla") or "").strip().lower()
        partes = tecla.split("+")
        if not tecla or partes[-1] not in _VK or any(m not in ("ctrl", "shift", "alt") for m in partes[:-1]):
            raise ValueError(f"tecla: não conheço a tecla {tecla!r} (ex.: f5, 3, ctrl+f7)")
        nova["tecla"] = tecla
    elif tipo == "ir":
        nova["ponto"] = _inteiro(acao.get("ponto"), 1, 100000, "ir: número do ponto")
    return nova


def texto_acao(acao):
    """Frase curta para a tela: "descer escada", "esperar 2 s"..."""
    try:
        a = normalizar_acao(acao)
    except ValueError:
        return "ação inválida"
    t = a["tipo"]
    if t == "escada":
        return f"{a['direcao']} escada"
    if t == "porta":
        return "abrir porta"
    if t == "esperar":
        return f"esperar {a['segundos']:g} s".replace(".", ",")
    if t == "falar":
        return f'falar "{a["texto"]}"'
    if t == "tecla":
        return f"apertar {a['tecla'].upper()}"
    if t == "ir":
        return f"ir para o ponto {a['ponto']}"
    return "passar"


def info_da_rota(nome=""):
    """(andares, ações, rumos), uma entrada por ponto, sem abrir as imagens. Rota antiga, sem esses
    campos = tudo andar 1 e sem ação. Ação estragada no arquivo vira "passar"."""
    dados = _ler_json(pasta_da_rota(nome))
    n = len(dados.get("pontos", []))

    def lista(chave):
        v = dados.get(chave)
        v = v if isinstance(v, list) else []
        return (v + [None] * n)[:n]

    andares = [a if isinstance(a, int) and 1 <= a <= ANDAR_MAX else 1 for a in lista("andares")]
    acoes = []
    for a in lista("acoes"):
        try:
            acoes.append(normalizar_acao(a))
        except ValueError:
            acoes.append({"tipo": "passar"})
    rumos = [r if r in ("cima", "baixo", "esq", "dir") else None for r in lista("rumos")]
    return andares, acoes, rumos


def pontos_da_rota(nome=""):
    """[{"n": 1, "andar": 1, "acao": {...}}] da rota, para a tela."""
    andares, acoes, _ = info_da_rota(nome)
    return [{"n": i + 1, "andar": a, "acao": acao} for i, (a, acao) in enumerate(zip(andares, acoes))]


def listar_rotas():
    """[(nome, texto)] das rotas; "" (a principal) vem primeiro. Não abre as imagens."""
    def texto(rotulo, nome):
        try:
            andares, _, _ = info_da_rota(nome)
        except ValueError:
            return f"{rotulo}  ·  arquivo estragado"
        if not andares:
            return f"{rotulo}  ·  sem rota gravada"
        k = len(set(andares))
        return f"{rotulo}  ·  {len(andares)} pontos" + (f"  ·  {k} andares" if k > 1 else "")

    rotas = [("", texto("principal", ""))]
    if PASTA_ROTA.is_dir():
        for p in sorted(PASTA_ROTA.iterdir(), key=lambda p: p.name.lower()):
            if not p.is_dir() or not (p / "rota.json").exists():
                continue
            try:
                validar_nome(p.name)
            except ValueError:
                continue  # "anterior" e pastas que não são rota
            rotas.append((p.name, texto(p.name, p.name)))
    return rotas


def definir_acao(nome, n, acao):
    """Põe `acao` no ponto `n` (1 = primeiro) e grava só o rota.json. ValueError se não der."""
    pasta = pasta_da_rota(nome)
    dados = _ler_json(pasta)
    total = len(dados.get("pontos", []))
    if not total:
        raise ValueError("essa rota não tem pontos gravados")
    n = _inteiro(n, 1, total, "número do ponto")
    nova = normalizar_acao(acao)
    andares, acoes, _ = info_da_rota(nome)
    if nova["tipo"] == "escada":
        if nova["andar"] == andares[n - 1]:
            raise ValueError(f"escada: o ponto {n} já está no andar {nova['andar']}")
        if nova["andar"] not in andares:
            raise ValueError(f"escada: não há ponto gravado no andar {nova['andar']}")
    elif nova["tipo"] == "ir":
        alvo = _inteiro(nova["ponto"], 1, total, "ir: número do ponto")
        if alvo == n:
            raise ValueError("ir: o ponto não pode ir para ele mesmo")
        if andares[alvo - 1] != andares[n - 1]:
            raise ValueError("ir: só para um ponto do mesmo andar")
    acoes[n - 1] = nova
    dados["andares"], dados["acoes"] = andares, acoes
    _gravar_json(pasta, dados)


def salvar_rota(pontos, nome="", andares=None, acoes=None, rumos=None):
    pasta = pasta_da_rota(nome)
    pasta.mkdir(parents=True, exist_ok=True)
    velhos = list(pasta.glob("ponto_*.png"))
    if velhos:  # rota anterior vai para <rota>/anterior/ (só a última); outras rotas não são tocadas
        ant = pasta / "anterior"
        ant.mkdir(exist_ok=True)
        for f in ant.glob("*"):
            f.unlink()
        for f in velhos + [pasta / "rota.json"]:
            if f.exists():
                f.replace(ant / f.name)
    nomes = []
    for i, m in enumerate(pontos):
        arq = f"ponto_{i:03d}.png"
        tela.salvar_imagem(pasta / arq, m)
        nomes.append(arq)
    n = len(nomes)
    _gravar_json(pasta, {"pontos": nomes, "gravada": time.strftime("%Y-%m-%d %H:%M"),
                         "andares": list(andares or [1] * n),
                         "acoes": [a or {"tipo": "passar"} for a in (acoes or [None] * n)],
                         "rumos": list(rumos or [None] * n)})


def carregar_rota(nome=""):
    pasta = pasta_da_rota(nome)
    return [tela.carregar_imagem(pasta / n) for n in _ler_json(pasta).get("pontos", [])]


# ---------------------------------------------------------------- Gravar rota
def _rumo(d):
    """Para que lado você andou, dado (dx, dy) de onde estava em relação a onde está."""
    dx, dy = -d[0], -d[1]
    if abs(dx) >= abs(dy):
        return "dir" if dx > 0 else "esq"
    return "baixo" if dy > 0 else "cima"


class GravarRota(Funcao):
    chave = "rota_gravar"
    religar_ao_abrir = False  # grava a rota a partir de onde você está: só na mão
    nome = "Cavebot: gravar rota"
    aba = "cacada"
    conflitos = ("cavebot",)
    descricao = ("Ligue no começo da volta, ande a volta inteira da cave (pode trocar de andar) e desligue "
                 "perto de onde começou. A cada trecho ele guarda um ponto do minimapa. Não mexa no zoom do "
                 "minimapa depois de gravar.")
    ajustes = [
        ["Guardar um ponto a cada", "rota_passo_px", "pixels andados no minimapa"],
        ["~Trocou de andar: o ponto de antes ganha a ação escada. Confira se ficou descer ou subir."],
        ["~Rota fica em recursos/rota/ (a anterior vai para a pasta anterior/ dela)."],
    ]

    def ligar(self):
        if self.thread is not None and self.thread.is_alive():
            return  # ligada, ou ainda salvando a anterior: não zera a lista debaixo dela
        # aqui e não em preparar(): um erro no meio não apaga o que já gravou
        self.pontos, self.andares, self.acoes, self.rumos = [], [], [], []
        self.nome_rota = self.cfg["rota_nome"]
        super().ligar()

    def preparar(self):
        try:
            validar_nome(self.nome_rota)
        except ValueError as e:
            raise Parada(str(e)) from None
        self.mini = Minimapa()
        self.ultimo_bom = None
        self.olhada = None      # a olhada anterior (para saber para que lado você anda)
        self.rumo = None
        self.suspeita = None    # possível troca de andar, ainda sendo conferida
        self.t_zoom = 0.0

    def passo(self):
        img = self.capturar()
        if img is None:
            return 2.0
        mm, _ = self.mini.recorte(img)
        if mm is None:
            self.status("não achei o Minimap (painel aberto na esquerda?)  ·  esperando", "aviso")
            return 1.5
        if not self.pontos:
            self.guardar(mm, "começo", 1)
            self.olhada = mm
            return 0.3
        d, sc = onde_esta(mm, self.pontos[-1])
        if sc < MATCH_PONTO and self.ultimo_bom is not None and onde_esta(mm, self.ultimo_bom)[1] >= MATCH_PONTO:
            # andou rápido: ainda bate com a última imagem boa. Guarda ela (sem buraco na rota)
            self.guardar(self.ultimo_bom, "antes de sumir", self.andares[-1])
            self.ultimo_bom = None
            d, sc = onde_esta(mm, self.pontos[-1])
        if sc < MATCH_PONTO:
            return self.conferir_troca(mm)
        self.suspeita = None
        if self.olhada is not None:
            mov, sm = onde_esta(mm, self.olhada)
            if sm >= MATCH_PONTO and math.hypot(*mov) >= 6:
                self.rumo = _rumo(mov)
        self.olhada = mm
        dist = math.hypot(*d)
        if dist >= self.cfg["rota_passo_px"]:
            self.guardar(mm, f"{dist:.0f} px", self.andares[-1])
            self.ultimo_bom = None
        else:
            self.ultimo_bom = mm
            self.status(self.texto_gravando(), "ok")
        return self.h.entre(0.12, 0.2)

    def conferir_troca(self, mm):
        """O minimapa não bate com o último ponto nem com a olhada boa. Só vira troca de andar se
        continuar assim por várias olhadas (um efeito na tela não conta)."""
        s = self.suspeita
        if s is None:
            s = self.suspeita = {"primeira": mm, "ultima": mm, "n": 0}
        estavel = onde_esta(mm, s["ultima"])[1] >= MATCH_PONTO
        s["ultima"] = mm
        s["n"] += 1
        if s["n"] < OLHADAS_TROCA or (not estavel and s["n"] < OLHADAS_TROCA_MAX):
            self.status("o minimapa mudou de repente  ·  conferindo", "aviso")
            return self.h.entre(0.12, 0.2)
        if zoom_mudou(mm, self.pontos[-3:]) is not None:
            if time.monotonic() - self.t_zoom > 5:
                self.t_zoom = time.monotonic()
                tela.bip()
                self.log("o zoom do minimapa mudou no meio da gravação: volte o zoom como estava", "erro")
            return 1.0
        chegada = s["primeira"] if onde_esta(mm, s["primeira"])[1] >= MATCH_PONTO else mm
        self.suspeita = None
        if self.ultimo_bom is not None and math.hypot(*onde_esta(self.ultimo_bom, self.pontos[-1])[0]) >= 4:
            self.guardar(self.ultimo_bom, "antes de sumir", self.andares[-1])
        self.ultimo_bom = None
        self.olhada = mm
        atual = self.andares[-1]
        destino = self.andar_que_bate(chegada)
        if destino is None:
            destino = max(self.andares) + 1
        if destino == atual or destino > ANDAR_MAX:
            self.log("o último ponto sumiu do minimapa (andou rápido demais?); guardei um ponto novo aqui", "aviso")
            self.guardar(chegada, "perdido", atual)
            return self.h.entre(0.12, 0.2)
        antes = len(self.pontos) - 1
        direcao = "descer" if destino > atual else "subir"
        self.acoes[antes] = {"tipo": "escada", "direcao": direcao, "andar": destino}
        tela.bip()
        self.rumos[antes] = self.rumo
        self.log(f"troca de andar: ponto {antes + 1} ficou com \"{direcao} escada\" para o andar {destino}. "
                 "CONFIRA na tela se é descer ou subir", "aviso")
        self.guardar(chegada, f"andar {destino}", destino)
        return self.h.entre(0.12, 0.2)

    def andar_que_bate(self, mm):
        """Andar do ponto gravado mais perto que aparece bem nesse minimapa, ou None."""
        melhor, andar = None, None
        for ponto, a in zip(self.pontos, self.andares):
            d, sc = onde_esta(mm, ponto)
            if sc >= MATCH_PONTO + 0.1 and (melhor is None or math.hypot(*d) < melhor):
                melhor, andar = math.hypot(*d), a
        return andar

    def texto_gravando(self):
        andar = f"  ·  andar {self.andares[-1]}" if self.andares and max(self.andares) > 1 else ""
        return f"gravando: {len(self.pontos)} pontos{andar}  ·  ande a volta e desligue no fim"

    def guardar(self, mm, motivo, andar=1):
        self.pontos.append(molde_do_meio(mm))
        self.andares.append(andar)
        self.acoes.append(None)
        self.rumos.append(None)
        self.somar("pontos")
        self.status(self.texto_gravando(), "ok")
        self.log(f"ponto {len(self.pontos)} ({motivo})")

    def _rodar(self):
        super()._rodar()
        self.salvar()  # desligou: salva o que gravou

    def salvar(self):
        pontos = getattr(self, "pontos", [])
        if len(pontos) >= 2:
            try:
                salvar_rota(pontos, self.nome_rota, self.andares, self.acoes, self.rumos)
                self.log(f"rota salva com {len(pontos)} pontos", "ok")
                if self.andares[0] != self.andares[-1]:
                    self.log(f"a volta começou no andar {self.andares[0]} e terminou no {self.andares[-1]}: "
                             "o Cavebot não consegue fechar a volta. Grave de novo terminando onde começou",
                             "aviso")
            except Exception as e:
                self.log(f"não consegui salvar a rota: {e}", "erro")
        elif pontos:
            self.log("rota com 1 ponto só não foi salva (ande mais antes de desligar)", "aviso")


# ---------------------------------------------------------------- Cavebot
class Cavebot(ComMapa, LacoRapido, Funcao):
    # rota sem andar/ação (antiga) = tudo andar 1, só passar
    andares = acoes = rumos = ()
    piso = None          # andar onde você está
    fazendo = None       # ação do ponto em andamento
    saltos = trocas = perto_escada = 0
    feita = None         # ponto cuja ação já foi feita e do qual ainda não avançou
    sumidos = {}         # ponto que não aparece no minimapa -> [vezes, pontos onde cheguei desde a última]
    resta = (None, 0.0)  # (ponto, segundos que faltam do "esperar" cortado por uma luta)
    refeitas = 0         # ações recomeçadas depois de luta sem ter passado do ponto
    brigou = False       # houve luta no meio da ação
    nome_rota = ""
    chave = "cavebot"
    religar_ao_abrir = False  # anda sozinho: só liga na mão
    nome = "Cavebot"
    aba = "cacada"
    conflitos = ("rota_gravar", "offline")
    descricao = ("Dá a volta na rota gravada andando no WASD. Com o Auto-ataque ligado, para de andar "
                 "enquanto ele luta e looteia, e segue depois. Sem ele, só anda a rota.")
    ajustes = [
        ["~Atacar, lootear e a meta de mortes ficam no Auto-ataque (ligue os dois para caçar)."],
        ["~Curar fica na função Cura (aba Cura): poção, magia e runa, cada uma com sua hotkey."],
        ["Bip e parar de andar com vida abaixo de", "cavebot_alerta_pct", "%"],
        ["Andar com as teclas", "cavebot_teclas", "(cima esq baixo dir; ou: setas)"],
        ["Tecla que abre o chat (ponto que fala)", "cavebot_chat_tecla", "(- = o chat já fica aberto)"],
        ["Chegou no ponto quando estiver a", "cavebot_chegou", "pixels dele no minimapa (16 px = 1 tile no zoom de perto)"],
        ["~Anda só no teclado, um passo por vez em direção ao próximo ponto. Passo que não anda 2 "
         "vezes: contorna pelo outro lado. Travou de vez: pula o ponto."],
    ]

    # ----- preparação -----
    def preparar(self):
        try:
            self.nome_rota = validar_nome(self.cfg["rota_nome"])
            self.pontos = carregar_rota(self.nome_rota)
            self.andares, self.acoes, self.rumos = info_da_rota(self.nome_rota)
        except ValueError as e:
            raise Parada(str(e)) from None
        if len(self.pontos) < 2:
            raise Parada("não tem rota gravada: ligue \"Cavebot: gravar rota\" e ande a volta antes")
        self.fazendo, self.piso, self.i = None, None, 0
        self.saltos = self.trocas = self.perto_escada = 0
        self.feita, self.sumidos, self.refeitas, self.brigou = None, {}, 0, False
        self.resta = (None, 0.0)
        self.mapa, self.t_mapa = None, 0.0
        self.mini = Minimapa()
        self.health = LeitorMana()
        self.i = self.ponto_mais_perto()
        if self.i is None:
            img = self.capturar()
            mm, _ = self.mini.recorte(img) if img is not None else (None, None)
            f = zoom_mudou(mm, self.pontos)
            if f is not None:
                raise Parada(texto_zoom(f))
            self.log("nenhum ponto da rota aparece no minimapa agora: começo pelo 1º e procuro "
                     "enquanto ando (você está perto da cave? no mesmo andar?)", "aviso")
            self.i = 0
        self.piso = self.andar_do(self.i)
        self.log(f"rota com {len(self.pontos)} pontos; começando no ponto {self.i + 1}"
                 + (f" (andar {self.piso})" if max(self.andares) > 1 else ""))
        ataque = self.outra("ataque")
        if ataque is None or not ataque.ligada:
            tecla = self.cfg["ataque_tecla_liga"]
            self.log(f"Auto-ataque desligado: só ando a rota (ligue ele, tecla {tecla}, para lutar)", "aviso")
        self.falhas_passo = 0
        self.perdido = 0
        self.pulados = 0
        self.desvios = 0
        self.px_tile = None       # px do minimapa por tile (medido nos passos de seta)
        self.amostras_tile = []
        self.t_alerta = 0.0
        self.voltas = 0
        self.perdido_desde = None

    def andar_do(self, i):
        return self.andares[i] if i < len(self.andares) else 1

    def acao_do(self, i):
        a = self.acoes[i] if i < len(self.acoes) else None
        return a if a and a["tipo"] != "passar" else None

    def rumo_do(self, i):
        return self.rumos[i] if i < len(self.rumos) else None

    def ponto_mais_perto(self, mm=None, nota_min=MATCH_PONTO, piso=None):
        """Índice do ponto gravado mais perto de você no minimapa, ou None se nenhum aparece.
        Empate (até ~1 tile de diferença): fica com o que vem primeiro a partir do atual."""
        if mm is None:
            img = self.capturar()
            mm, _ = self.mini.recorte(img) if img is not None else (None, None)
            if mm is None:
                return 0
        n = len(self.pontos)
        atual = getattr(self, "i", 0) or 0
        melhor, i_melhor = None, None
        for k in range(n):
            i = (atual + k) % n
            if piso is not None and self.andar_do(i) != piso:
                continue
            d, sc = onde_esta(mm, self.pontos[i])
            if sc >= nota_min:
                dist = math.hypot(*d)
                if melhor is None or dist < melhor - 16:
                    melhor, i_melhor = dist, i
        return i_melhor

    # ----- passo -----
    def ataque_ocupado(self):
        """O Auto-ataque (se ligado) está lutando/looteando, o Kite está andando (mesmas teclas) ou a
        Pele achou um corpo para tirar a pele: não anda."""
        for chave in ("ataque", "kite", "pele", "loot_corpo"):
            f = self.outra(chave)
            if f is not None and f.ocupado():
                return True
        return False

    def passo(self):
        img = self.capturar()
        if img is None:
            return 2.0
        if not self.cuidar_vida(img):
            return self.h.entre(0.4, 0.7)
        if self.ataque_ocupado():
            self.status(f"parado: Auto-ataque lutando  ·  ponto {self.i + 1}/{len(self.pontos)}", "ok")
            # a luta pode te puxar para fora da rota: o relógio de "perdido" recomeça depois
            self.perdido, self.perdido_desde = 0, None
            self.brigou = self.fazendo is not None
            return self.h.entre(0.1, 0.18)
        return self.andar(img)

    # ----- vida -----
    def cuidar_vida(self, img):
        """Abaixo do alerta dá bip e não anda (devolve False). Curar é da função Cura."""
        v = vida(self.health, img)
        if v is None:
            return True
        pct = v * 100
        agora = time.monotonic()
        if pct < self.cfg["cavebot_alerta_pct"]:
            if agora - self.t_alerta > 4:
                self.t_alerta = agora
                tela.bip()
                self.log(f"vida baixa ({pct:.0f}%): parei de andar", "aviso")
            self.status(f"VIDA BAIXA {pct:.0f}%  ·  não ando até subir", "erro")
            return False
        return True

    # ----- andar (só teclado) -----
    def andar(self, img):
        """Um passo no teclado (WASD por padrão) na direção do próximo ponto da rota. O mouse fica
        livre para o loot do Auto-ataque: nada de clique no minimapa."""
        mm, _ = self.mini.recorte(img)
        if mm is None:
            self.status("não achei o Minimap (painel aberto na esquerda?)  ·  esperando", "aviso")
            return 1.5
        if self.fazendo is not None:
            if self.brigou:
                self.brigou = False
                if self.saiu_do_ponto(mm):
                    return self.refazer_acao()
            return self.fazer_acao(img, mm)
        d, sc = onde_esta(mm, self.pontos[self.i])
        if sc < MATCH_PONTO:
            return self.procurar_ponto(mm)
        if self.perdido_desde is not None:
            self.log("achei a rota de novo", "ok")
        self.perdido, self.perdido_desde = 0, None
        self.sumidos.pop(self.i, None)
        self.piso = self.andar_do(self.i)
        dist = math.hypot(*d)
        acao = self.acao_do(self.i)
        chegou = self.cfg["cavebot_chegou"]
        if acao is not None and acao["tipo"] == "escada":
            # tem de ficar em cima do ponto; se só fica "quase" (meio tile), não gira para sempre
            tol = min(chegou, max(3, round((self.px_tile or 16) * 0.35)))
            if tol < dist <= chegou:
                self.perto_escada += 1
                if self.perto_escada > ESCADA_PERTO_MAX:
                    dist = 0
            chegou = tol
        if dist <= chegou:
            self.perto_escada = self.trocas = 0
            for s in self.sumidos.values():
                s[1].add(self.i)
            if acao is None:
                self.proximo()  # quase lá: já segue para o próximo, sem parar
                return 0.0
            return self.comecar_acao(acao)
        self.status(f"andando para o ponto {self.i + 1}/{len(self.pontos)}", "ok")
        if self.falhas_passo >= 2:
            # a direção certa não anda (bicho, pedra, parede): contorna pelo outro eixo/lado
            self.desvios += 1
            if self.desvios > 3:
                if acao is not None and acao["tipo"] == "escada":
                    # pular a escada deixaria o resto da rota em outro andar
                    if dist <= 2 * (self.px_tile or 16):
                        return self.comecar_acao(acao)
                    raise Parada(f"travado: não consigo chegar na escada do ponto {self.i + 1}")
                self.log(f"não consigo chegar no ponto {self.i + 1}; pulando", "aviso")
                self.pulados += 1
                if self.pulados >= 3:
                    raise Parada("travado: pulei 3 pontos seguidos sem sair do lugar")
                self.proximo(pulou=True)
                return 0.1
            self.falhas_passo = 0
            if self.desviar(mm, d):
                return 0.0
            return self.h.entre(0.1, 0.2)
        # de vez em quando uma pausa curta andando, como uma pessoa
        if self.h.chance(float(self.cfg["distracao_chance"]) / 8):
            return self.h.entre(0.4, min(3.0, max(0.5, float(self.cfg["distracao_max"]) / 2)))
        if self.passo_tecla(mm, self.escolher(d)):
            self.falhas_passo = 0
            return 0.0
        self.falhas_passo += 1
        return self.h.entre(0.03, 0.08)

    # ----- teclas de andar -----
    def escolher(self, d):
        """Direção do próximo passo. Na diagonal sorteia o eixo pelo tamanho de cada lado (escadinha
        natural); lado com menos de meio tile não conta."""
        dx, dy = d
        meio = (self.px_tile or 8) / 2
        ax, ay = (abs(dx) if abs(dx) >= meio else 0), (abs(dy) if abs(dy) >= meio else 0)
        if ax == 0 and ay == 0:
            ax, ay = abs(dx), abs(dy)
        horizontal = self.h.chance(ax / max(1e-6, ax + ay))
        if horizontal:
            return "dir" if dx > 0 else "esq"
        return "baixo" if dy > 0 else "cima"

    @staticmethod
    def direcoes(d):
        """Direções em ordem de preferência: a do eixo maior, a do outro eixo, depois a de lado."""
        dx, dy = d
        hor = "dir" if dx > 0 else "esq"
        ver = "baixo" if dy > 0 else "cima"
        primeiro, segundo = (hor, ver) if abs(dx) >= abs(dy) else (ver, hor)
        oposto = {"dir": "esq", "esq": "dir", "cima": "baixo", "baixo": "cima"}
        return [primeiro, segundo, oposto[segundo]]

    def passo_tecla(self, mm, direcao):
        """Um passo. True se andou (o minimapa mexeu). Mede quantos px do minimapa = 1 tile."""
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            return False
        if not self.ctx.entrada.tecla(self.jogo, self.tecla_de(direcao)):
            return False
        self.somar("passos")
        # um tile leva ~0,25–0,35 s com speed ~350: olha no meio e, se ainda não mexeu, de novo
        for espera in (self.h.entre(0.16, 0.24), self.h.entre(0.1, 0.16)):
            if not self.esperar(espera):
                return False
            img = self.jogo.capturar()
            novo, _ = self.mini.recorte(img) if img is not None else (None, None)
            if novo is None:
                return False
            d, sc = onde_esta(novo, mm)
            andou = math.hypot(*d)
            if sc >= MATCH_PONTO and andou >= 1.5:
                self.amostras_tile.append(andou)
                self.amostras_tile = self.amostras_tile[-15:]
                self.px_tile = float(np.median(self.amostras_tile))
                self.saltos = 0
                return True
        return False

    def desviar(self, mm, d):
        """Tenta as outras direções; na que andar, dá mais 0–2 passos."""
        for direcao in self.direcoes(d)[1:]:
            if self.passo_tecla(mm, direcao):
                for _ in range(self.h.inteiro(0, 2)):
                    img = self.jogo.capturar()
                    mm2, _ = self.mini.recorte(img) if img is not None else (None, None)
                    if mm2 is None or not self.passo_tecla(mm2, direcao):
                        break
                return True
            img = self.jogo.capturar()
            mm2, _ = self.mini.recorte(img) if img is not None else (None, None)
            if mm2 is None:
                return False
            mm = mm2
        return False

    # ----- andares -----
    def procurar_ponto(self, mm):
        """O ponto atual sumiu do minimapa: procura no andar atual e, se não achar, nos outros."""
        alvo = self.andar_do(self.i)
        piso = self.piso if self.piso is not None else alvo
        if alvo != piso:
            # o próximo ponto é de outro andar: só aceita ter chegado nele (voltar daria voltas sem fim)
            j = self.ponto_mais_perto(mm, MATCH_PONTO + 0.1, alvo)
            if j is None:
                return self.perdido_sem_ponto(mm)
            self.trocar_piso(alvo, j)
            return 0.05
        novo = self.ponto_mais_perto(mm, MATCH_PONTO + 0.1, piso)
        if novo is not None:
            s = self.sumidos.setdefault(self.i, [0, set()])
            if len(s[1]) >= max(3, len(self.pontos) / 2):
                s[0] = 0        # deu a volta mesmo assim: é só um ponto ruim no meio da rota
            s[0] += 1
            s[1].clear()
            if s[0] > SUMIU_MAX:
                raise Parada(f"o ponto {self.i + 1} não aparece no minimapa e eu volto sempre ao mesmo lugar: "
                             "buraco na rota (andou rápido demais ao gravar?). Grave a rota de novo")
            self.log(f"ponto {self.i + 1} sumiu do minimapa; o mais perto é o {novo + 1}: sigo dele", "aviso")
            self.i, self.falhas_passo, self.desvios = novo, 0, 0
            self.perdido, self.perdido_desde = 0, None
            return 0.05
        if self.perdido >= 1:  # na 2ª olhada: outro andar (pisou na escada antes da hora, caiu...)
            j = self.ponto_mais_perto(mm, MATCH_PONTO + 0.1)
            if j is not None:
                destino = self.andar_do(j)
                k = self.depois_da_escada(mm, piso, destino)
                self.trocar_piso(destino, j if k is None else k)
                return 0.05
        return self.perdido_sem_ponto(mm)

    def depois_da_escada(self, mm, de, para):
        """O ponto logo depois da próxima escada de `de` para `para`, se aparece no minimapa."""
        n = len(self.pontos)
        for k in range(n):
            i = (self.i + k) % n
            a = self.acao_do(i)
            if a and a["tipo"] == "escada" and self.andar_do(i) == de and a["andar"] == para:
                j = (i + 1) % n
                if self.andar_do(j) == para and onde_esta(mm, self.pontos[j])[1] >= MATCH_PONTO:
                    return j
                return None
        return None

    def trocar_piso(self, piso, i):
        self.trocas += 1
        if self.trocas > TROCAS_MAX:
            raise Parada("troquei de andar várias vezes sem chegar em ponto nenhum: confira as escadas da rota")
        self.log(f"estou no andar {piso}: sigo do ponto {i + 1}", "aviso")
        if i == 0 and self.i != 0:
            self.voltas += 1
            self.somar("voltas")
        self.feita, self.sumidos, self.refeitas = None, {}, 0
        self.piso, self.i, self.fazendo = piso, i, None
        self.falhas_passo, self.desvios, self.perto_escada = 0, 0, 0
        self.perdido, self.perdido_desde = 0, None

    # ----- ações do ponto -----
    def comecar_acao(self, acao):
        """Chegou num ponto com ação. "ir" é na hora; as outras andam um pedaço a cada passo() (assim
        vida baixa, luta, pausa e desligar valem no meio da ação)."""
        n = self.i + 1
        if acao["tipo"] == "ir":
            j = acao["ponto"] - 1
            if not 0 <= j < len(self.pontos) or j == self.i or self.andar_do(j) != self.andar_do(self.i):
                raise Parada(f"ponto {n}: \"ir\" para um ponto que não existe ou é de outro andar")
            self.saltos += 1
            if self.saltos > IR_MAX:
                raise Parada(f"ponto {n}: laço de \"ir\" sem sair do lugar")
            self.avancou()
            self.i, self.falhas_passo, self.desvios = j, 0, 0
            return 0.3
        if acao["tipo"] == "escada" and acao["andar"] not in self.andares:
            raise Parada(f"ponto {n}: não há ponto gravado no andar {acao['andar']} para conferir a escada")
        if self.feita == self.i:
            # já fez a ação e voltou para cá sem avançar (o ponto seguinte não apareceu): não repete
            self.proximo()
            return self.h.entre(0.2, 0.4)
        self.brigou = False
        self.fazendo = {"acao": acao, "tentativas": 0, "vistas": 0, "andou": 0, "t": time.monotonic(),
                        "resta": acao.get("segundos", 0) * self.h.entre(0.9, 1.15)}
        if acao["tipo"] == "esperar" and self.resta[0] == self.i:
            self.fazendo["resta"] = self.resta[1]
        self.resta = (None, 0.0)
        self.log(f"ponto {n}: {texto_acao(acao)}")
        return 0.05

    def fim_da_acao(self):
        i, tipo = self.i, self.fazendo["acao"]["tipo"]
        self.fazendo = None
        self.proximo()
        if tipo in UMA_VEZ:
            self.feita = i
        return 0.05

    def saiu_do_ponto(self, mm):
        """True se a luta no meio da ação tirou você do lugar dela."""
        f = self.fazendo
        d, sc = onde_esta(mm, self.pontos[self.i])
        if sc < MATCH_PONTO:
            # na escada, pode ser que já tenha trocado de andar: acao_escada confere
            return not (f["acao"]["tipo"] == "escada" and
                        self.ponto_mais_perto(mm, MATCH_PONTO + 0.1, f["acao"]["andar"]) is not None)
        return math.hypot(*d) > self.cfg["cavebot_chegou"] + f["andou"] * (self.px_tile or 16)

    def refazer_acao(self):
        if self.fazendo["acao"]["tipo"] == "esperar":
            self.resta = (self.i, self.fazendo["resta"])   # continua de onde parou: não repete nada
        else:
            self.refeitas += 1
        if self.refeitas > REFAZER_MAX:
            raise Parada(f"ponto {self.i + 1}: a luta me tirou do lugar {self.refeitas} vezes no meio da ação")
        self.log(f"a luta me tirou do ponto {self.i + 1}: volto para ele e continuo a ação", "aviso")
        self.fazendo = None
        self.falhas_passo = self.desvios = self.perto_escada = 0
        return 0.05

    def avancou(self):
        """Vai deixar o ponto atual. Se ele fica à frente do ponto da ação já feita (até meia volta), a rota
        andou de verdade; atrás dele, só voltou por ter perdido o ponto seguinte."""
        n = len(self.pontos)
        if self.feita is not None and 1 <= (self.i - self.feita) % n <= n / 2:
            self.feita = None
        self.refeitas, self.resta = 0, (None, 0.0)

    def fazer_acao(self, img, mm):
        f = self.fazendo
        tipo = f["acao"]["tipo"]
        self.status(f"ponto {self.i + 1}/{len(self.pontos)}: {texto_acao(f['acao'])}", "ok")
        if tipo == "esperar":
            agora = time.monotonic()
            f["resta"] -= min(0.35, agora - f["t"])  # pausa e luta no meio não contam como espera
            f["t"] = agora
            return self.fim_da_acao() if f["resta"] <= 0 else min(0.25, max(0.05, f["resta"]))
        if tipo == "escada":
            return self.acao_escada(img, mm)
        if tipo == "porta":
            return self.acao_porta(img, mm)
        if self.ctx.pausado.is_set() or not self.esperar(self.h.reacao()):
            return 0.2
        if tipo == "tecla":
            ok = self.ctx.entrada.tecla(self.jogo, f["acao"]["tecla"])
        else:
            ok = self.falar(f["acao"]["texto"])
            if ok is None:
                f["cortes"] = f.get("cortes", 0) + 1
                if f["cortes"] >= ACAO_FALHAS:
                    self.log(f"ponto {self.i + 1}: a fala foi interrompida {ACAO_FALHAS} vezes por outra "
                             "função; sigo sem falar", "aviso")
                    return self.fim_da_acao()
                return self.h.entre(1.5, 2.5)
        if ok:
            self.fim_da_acao()
            return self.h.entre(0.4, 0.8)
        f["tentativas"] += 1
        if f["tentativas"] >= ACAO_FALHAS:
            raise Parada(f"ponto {self.i + 1}: não consegui {texto_acao(f['acao'])} "
                         f"({ACAO_FALHAS} tentativas)")
        return self.h.entre(0.6, 1.0)

    def falar(self, texto):
        """Abre o chat, digita e Enter. Se abriu o chat, o Enter sai sempre (chat aberto engole o WASD).
        None = outra função (Cura...) precisou de uma hotkey de letra: fecha o chat na hora e o que já
        estava escrito sai cortado."""
        ent = self.ctx.entrada
        abre = str(self.cfg["cavebot_chat_tecla"]).strip()
        ent.abrir_chat()
        try:
            if abre not in ("", "-"):
                if not ent.tecla(self.jogo, abre):
                    return False
                self.esperar(self.h.entre(0.25, 0.45))
            ok, enviou = False, False
            try:
                ok = ent.digitar(self.jogo, texto)
                if ok is not None:
                    self.esperar(self.h.entre(0.15, 0.35))
            finally:
                enviou = ent.tecla(self.jogo, "enter")
        finally:
            ent.fechar_chat()
        return None if ok is None and enviou else bool(ok and enviou)

    def acao_escada(self, img, mm):
        f = self.fazendo
        destino, direcao = f["acao"]["andar"], f["acao"]["direcao"]
        no_destino = (onde_esta(mm, self.pontos[self.i])[1] < MATCH_PONTO
                      and self.ponto_mais_perto(mm, MATCH_PONTO + 0.1, destino) is not None)
        if no_destino:
            f["vistas"] += 1
            if f["vistas"] < 2:
                return self.h.entre(0.2, 0.35)
            n = len(self.pontos)
            j = (self.i + 1) % n
            if self.andar_do(j) != destino or onde_esta(mm, self.pontos[j])[1] < MATCH_PONTO:
                j = self.ponto_mais_perto(mm, MATCH_PONTO + 0.1, destino)
            self.trocar_piso(destino, j)
            return 0.05
        f["vistas"] = 0
        k = f["tentativas"]
        if k >= ESCADA_TENTATIVAS:
            raise Parada(f"cheguei na escada do ponto {self.i + 1} mas o andar não trocou "
                         f"({ESCADA_TENTATIVAS} tentativas). Confira o ponto, descer/subir e o andar de destino")
        f["tentativas"] = k + 1
        frente = self.rumo_do(self.i) or "cima"
        lado = ("esq", "dir") if frente in ("cima", "baixo") else ("cima", "baixo")
        plano = (("esperar", "clicar", frente, "clicar") if direcao == "subir"
                 else ("esperar", frente, *lado))[k]
        if plano == "clicar":
            self.clicar_tile(img, 0, 0)
        elif plano != "esperar":
            self.passo_tecla(mm, plano)
        return self.h.entre(0.6, 1.0)

    def clicar_tile(self, img, dx, dy):
        """Clique direito no tile (dx, dy) em relação a você. False se não achei o mapa/cliquei."""
        mapa = self.achar_mapa(img)
        if mapa is None:
            self.log("não achei o mapa do jogo (borda preta do game window) para clicar", "aviso")
            return False
        x, y = mapa.centro(dx, dy)
        return self.clicar_direito(round(x), round(y), int(mapa.tw // 6))

    def acao_porta(self, img, mm):
        """Clica no tile da frente e tenta passar. Andou PORTA_PASSOS passos = passou."""
        f = self.fazendo
        j = (self.i + 1) % len(self.pontos)
        d, sc = onde_esta(mm, self.pontos[j])
        if sc >= MATCH_PONTO:
            if f["andou"] and math.hypot(*d) <= self.cfg["cavebot_chegou"]:
                return self.fim_da_acao()
            direcoes = self.direcoes(d)[:2 if min(abs(d[0]), abs(d[1])) >= 8 else 1]  # 2 só na diagonal
            f["direcoes"] = direcoes
        else:
            direcoes = f.get("direcoes") or ([self.rumo_do(self.i)] if self.rumo_do(self.i) else None)
        if not direcoes:
            raise Parada(f"ponto {self.i + 1}: não sei de que lado fica a porta (o próximo ponto não aparece)")
        # na última tentativa experimenta o outro eixo (próximo ponto na diagonal)
        ultima = f["tentativas"] == PORTA_TENTATIVAS - 1 and len(direcoes) > 1 and not f["andou"]
        direcao = direcoes[1 if ultima else 0]
        dx, dy = {"cima": (0, -1), "baixo": (0, 1), "esq": (-1, 0), "dir": (1, 0)}[direcao]
        self.clicar_tile(img, dx, dy)
        if not self.esperar(self.h.entre(0.35, 0.6)):
            return 0.1
        img2 = self.capturar()
        mm2, _ = self.mini.recorte(img2) if img2 is not None else (None, None)
        if mm2 is not None and self.passo_tecla(mm2, direcao):
            f["andou"] += 1
            return self.fim_da_acao() if f["andou"] >= PORTA_PASSOS else 0.05
        f["tentativas"] += 1
        if f["tentativas"] >= PORTA_TENTATIVAS:
            if f["andou"]:
                return self.fim_da_acao()
            raise Parada(f"ponto {self.i + 1}: a porta não abriu ({PORTA_TENTATIVAS} tentativas)")
        return self.h.entre(0.4, 0.7)

    def perdido_sem_ponto(self, mm):
        """Nenhum ponto da rota no minimapa: bip, espera um pouco (sorteado) e procura de novo.
        Zoom mudou = desliga na hora dizendo o que fazer. Passou de `cavebot_perdido_seg` = desliga."""
        agora = time.monotonic()
        self.perdido += 1
        if self.perdido < 3:      # uma olhada ruim (efeito, painel piscando) não conta
            return self.h.entre(0.2, 0.4)
        if self.perdido_desde is None:
            self.perdido_desde = agora
            self.limite_perdido = self.cfg["cavebot_perdido_seg"] * self.h.entre(0.9, 1.15)
            tela.bip()
            self.log("perdi a rota: nenhum ponto aparece no minimapa; procurando...", "aviso")
            f = zoom_mudou(mm, self.pontos)
            if f is not None:
                raise Parada(texto_zoom(f))
        passou = agora - self.perdido_desde
        if passou > self.limite_perdido:
            f = zoom_mudou(mm, self.pontos)
            raise Parada(texto_zoom(f) if f is not None else
                         f"perdi a rota há {passou:.0f} s: nenhum ponto gravado aparece no minimapa "
                         "(outro andar? longe da cave? faltou marcar \"escada\" num ponto?)")
        self.status(f"PERDIDO há {passou:.0f} s  ·  procurando a rota no minimapa", "erro")
        return self.h.entre(0.5, 0.9)

    def proximo(self, pulou=False):
        if not pulou:
            self.pulados = 0
        self.avancou()
        self.i = (self.i + 1) % len(self.pontos)
        self.falhas_passo = 0
        self.desvios = 0
        if self.i == 0:
            self.voltas += 1
            self.somar("voltas")


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    mm, area = Minimapa().recorte(img)
    print(f"minimapa: {area if area else 'NÃO ACHEI (título Minimap)'}")
    v = vida(LeitorMana(), img)
    print(f"vida: {'?' if v is None else f'{v * 100:.0f}%'}")
    pontos = carregar_rota()
    if not pontos:
        print("rota: nenhuma gravada")
    elif mm is not None:
        vis = [(i + 1, onde_esta(mm, p)) for i, p in enumerate(pontos)]
        vis = [(i, d) for i, (d, sc) in vis if sc >= MATCH_PONTO]
        print(f"rota: {len(pontos)} pontos; no minimapa agora: {vis[:6] or 'nenhum'}")
        if not vis:
            f = zoom_mudou(mm, pontos)
            print(f"zoom: {texto_zoom(f) if f is not None else 'não deu para dizer (longe da rota?)'}")
