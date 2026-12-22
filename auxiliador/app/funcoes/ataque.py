"""Auto-ataque: ataca o que aparecer na Battlelist, looteia o corpo logo depois da morte e conta as mortes.

Função própria na aba Ataque, com tecla global para ligar/desligar (`ataque_tecla_liga`, padrão
`insert`). Funciona sozinha (você anda e ela luta) ou junto com o Cavebot: quando as duas estão
ligadas, o Cavebot para de andar enquanto o Auto-ataque diz que está lutando/looteando
(`ocupado()`), e volta a andar quando a Battlelist esvazia.

Leitura (medida em 08/12 na tela 1920x1080, client 1920x1009, escala 100%):
- Battlelist: acha o título (recursos/battlelist_ref.png). Cada bicho é uma linha com a barra de
  vida (borda preta, 3 linhas coloridas, borda preta) ~12 px abaixo do nome. Nome vermelho = é o
  alvo que você está atacando.
- Alvo: o client contorna o bicho atacado com uma linha vermelho-escura no game window (a mesma que o
  Kite usa); o tile dele é guardado a cada olhada e, quando ele morre, o corpo leva clique direito
  na hora (loot).

Contagem (08/12, melhorias): só conta morte quando o bicho que VOCÊ atacava (nome vermelho) some da
Battlelist. Bicho que só passou e saiu da tela não conta mais (antes contava e a task ficava
adiantada), nem o alvo visto por último na beirada da tela (ele saiu, não morreu). Com a task, o
número que vale é só o do painel Tasks (o helper não desconta sozinho). Loot e clique na Battlelist esperam: com a Cura em emergência, ou com você segurando
o botão do mouse (arrastando algo), o helper não pega o mouse.

Escolha do alvo (08/12): lista de prioridade e lista de ignorar por nome (lidos com OCR na
Battlelist, veja alvos.py) e "segurar alvo" (não troca o alvo marcado por um da prioridade até ele
morrer ou sumir; quando some, volta no mesmo bicho se ele ainda está na lista). No modo space o
helper aperta Space de novo até marcar o bicho certo; se não conseguir, clica na Battlelist.

Alvo específico (14/12, pedido do usuário: atacar só o bicho que ele quer no meio de vários tipos):
campo `ataque_alvos` ("Alvo específico: só atacar"). Preenchido, só esses nomes são atacados, na
ordem escrita, e todo o resto da Battlelist (outros tipos, players sem skull, nome ainda não lido
pelo OCR) fica de fora; com só eles na tela o Cavebot continua andando. Se o Space (ou a troca)
marcar outro tipo e o escolhido sumir, o helper solta esse alvo com Esc (só quando foi ele que
marcou: alvo que você marcou na mão não é solto). É o mesmo que "Atacar primeiro" + "Só atacar os
de Atacar primeiro" (ataque_so_lista), que continua valendo quando o campo está em "-".
"""
import threading
import time

import cv2
import numpy as np

from .. import tela
from ..config import RECURSOS
from .alvos import compartilhado, escolher, lista_nomes, melhor_leitura, mesmo_desenho, qual_nome, quase, rank
from .base import Funcao, Parada
from .pele import ComMapa, achar_mapa
from .task import LeitorTasks, SincTask

MATCH_TITULO = 0.85
BL_LARGURA = 175                    # quanto da Battlelist (a partir do título) é olhado
BL_TOPO = 40                        # a lista começa ~40 px abaixo do título (acima: título e filtros)
BL_ALTURA_MAX = 900                 # sem outro painel embaixo: olha até aqui (ou o fim da tela)
BARRA_MIN = 60                      # largura mínima (px) da barra de vida de um bicho na Battlelist
BEIRADA = (7, 5)                    # tile do alvo nessa distância (x, y) = beirada da tela
SALVAR_MORTOS = 60.0                # s entre gravações do contador de mortes no config.json
SOLTAR_OUTRO = 5.0                  # s depois do Space/clique do helper em que um alvo de fora é solto (Esc)
SEGURAR_CAVEBOT = 0.6               # s que o Cavebot fica parado depois de cada olhada com bicho


# ---------------------------------------------------------------- leitura
class Battlelist:
    """Painel Battlelist do client. Uma classe só para o Auto-ataque, o Kite e o Alarme (antes o
    Auto-ataque olhava de ty+15 a ty+275 e o Alarme de ty+40 a ty+340)."""

    def __init__(self):
        self.loc = tela.Localizador(tela.carregar_imagem(RECURSOS / "battlelist_ref.png"), MATCH_TITULO,
                                    area_frac=(0.6, 0, 1, 0.7), margem=30, tela_toda=True)
        self.skulls = None   # AchaSkull, carregado na 1ª vez que precisa

    def area(self, img, pos=None):
        """(x0, y0, x1, y1) da lista de bichos (sem o título e os filtros), até o próximo painel
        embaixo; None se não achei a Battlelist."""
        if pos is None:
            pos, _ = self.loc.buscar(img)
            if pos is None:
                return None
        tx, ty = pos
        return (tx - 25, ty + BL_TOPO, tx - 25 + BL_LARGURA, fim_da_lista(img, tx, ty))

    def bichos(self, img):
        """Lista de (x_nome, y_nome, alvo) de cada bicho na Battlelist, de cima pra baixo,
        ou None se não achei a Battlelist. alvo=True se o nome está vermelho (você ataca ele)."""
        area = self.area(img)
        if area is None:
            return None
        pedaco, ax, ay = tela.recorte(img, *area)
        if pedaco.size == 0:
            return []
        return bichos_no_recorte(pedaco, ax, ay)

    def com_skull(self, img, bichos):
        """Índices das linhas de `bichos` que têm skull do lado do nome (são players: nunca atacar).
        Sem as imagens das skulls: nenhuma."""
        if not bichos:
            return set()
        if self.skulls is None:
            from .alarme import CORES, AchaSkull
            try:
                self.skulls = AchaSkull(list(CORES))
            except FileNotFoundError:
                self.skulls = False
        if not self.skulls:
            return set()
        x = bichos[0][0]
        achadas = self.skulls.procurar(img, (x - 30, bichos[0][1] - 14, x + BL_LARGURA, bichos[-1][1] + 8))
        return {i for i, (_, yb, _) in enumerate(bichos)
                if any(yb - 14 <= ys <= yb + 4 for _, _, ys in achadas)}


def fim_da_lista(img, tx, ty):
    """y onde a Battlelist acaba: o cabeçalho do próximo painel da coluna (o mesmo botão de fechar
    "×" do cabeçalho da Battlelist, na mesma coluna). Medido em 08/12: × a (+150..+160, +4..+14) do
    título; o próximo painel (Bag) começava em ty+281."""
    H = img.shape[0]
    claro = (img.max(axis=2) > 150).astype(np.float32)
    x = slice(max(0, tx + 144), tx + 166)
    k = claro[ty + 4:ty + 14, tx + 149:tx + 160]
    faixa = claro[ty + 30:min(H, ty + BL_ALTURA_MAX), x]
    if k.shape != (10, 11) or k.sum() < 15 or faixa.shape[0] < 10 or faixa.shape[1] < 11:
        return min(H, ty + BL_ALTURA_MAX)
    r = cv2.matchTemplate(faixa, k, cv2.TM_SQDIFF)
    ys = np.flatnonzero((r <= 3).any(axis=1))
    if ys.size == 0:
        return min(H, ty + BL_ALTURA_MAX)
    return ty + 30 + int(ys[0]) - 8


def bichos_no_recorte(pedaco, ax, ay):
    """Acha as barras de vida no pedaço da Battlelist (ax, ay = canto dele na imagem)."""
    p = pedaco.astype(np.int16)
    preto = p.max(axis=2) <= 3
    achados = []
    y = 0
    while y < p.shape[0] - 4:
        linha = preto[y]
        if linha.sum() >= BARRA_MIN:
            xa, xb = maior_trecho(linha)  # o desenho do bicho ao lado também tem preto
            # a barra é um retângulo de borda preta (5 px de altura). Só a borda decide: com o bicho
            # quase morto o miolo fica quase todo preto e a parte colorida some (antes isso fazia o
            # bicho "sumir" da lista, contar como morto e o helper trocar de alvo antes de matar)
            if (xb - xa >= BARRA_MIN and preto[y + 4, xa:xb + 1].mean() > 0.8
                    and preto[y:y + 5, xa].all() and preto[y:y + 5, xb].all()):
                # nome logo acima da barra
                nome = p[max(0, y - 13):y - 2, xa:xa + 90]
                vermelho = int(((nome[..., 2] > 170) & (nome[..., 1] < 130) & (nome[..., 0] < 130)).sum())
                achados.append((ax + xa + 25, ay + y - 7, vermelho >= 12))
                y += 12
                continue
        y += 1
    return achados


def maior_trecho(linha):
    """(início, fim) do maior trecho contínuo de True."""
    d = np.diff(np.concatenate(([0], linha.astype(np.int8), [0])))
    ini, fim = np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1
    if ini.size == 0:
        return 0, 0
    k = int(np.argmax(fim - ini))
    return int(ini[k]), int(fim[k])


def contorno_do_alvo(img, mapa):
    """(dx, dy) do tile do bicho que você ataca, ou None.

    O alvo ganha uma linha fina vermelho-escura (R >= 50, G e B <= 3) em volta do desenho. Junta os
    pedaços dessa linha e fica com o maior grupo que tem cara de contorno: entre 0,4 e 2,2 tiles de
    largura e de altura, e "vazado" (os pixels ocupam no máximo 35% da caixa). A barra de vida do HUD
    (estreita), números de dano e manchas de sangue (pequenos) ficam de fora. O desenho do bicho fica
    ~1/4 de tile acima/à esquerda do tile dele."""
    p = img[mapa.y0:mapa.y1, mapa.x0:mapa.x1]
    m = ((p[..., 2] >= 50) & (p[..., 1] <= 3) & (p[..., 0] <= 3)).astype(np.uint8)
    if int(m.sum()) < 40:
        return None
    junto = cv2.dilate(m, np.ones((3, 3), np.uint8))
    n, rot, st, _ = cv2.connectedComponentsWithStats(junto, connectivity=8)
    melhor, px_melhor = None, 0
    for k in range(1, n):
        x, y, w, h, _ = (int(v) for v in st[k])
        if not (0.4 * mapa.tw <= w <= 2.2 * mapa.tw and 0.4 * mapa.th <= h <= 2.2 * mapa.th):
            continue
        px = int(m[y:y + h, x:x + w][rot[y:y + h, x:x + w] == k].sum())
        if px < 60 or px > 0.35 * w * h:
            continue
        if px > px_melhor:
            melhor, px_melhor = (x, y, w, h), px
    if melhor is None:
        return None
    x, y, w, h = melhor
    return mapa.tile_do_ponto(mapa.x0 + x + w / 2 + 0.25 * mapa.tw, mapa.y0 + y + h / 2 + 0.25 * mapa.th)


# o Auto-ataque usava vermelho puro (R>=245), que o client não desenha: o loot nunca achava o corpo
tile_do_alvo = contorno_do_alvo


# ---------------------------------------------------------------- ritmo rápido
class LacoRapido:
    """Laço sem a pausa de "distração" a cada olhada: aqui são várias olhadas por segundo e ela
    deixava tudo lento. Usado pelo Auto-ataque, pelo Kite e pelo Cavebot (que só se distrai andando)."""

    def _laco(self):
        while not self.parar.is_set():
            if self.ctx.pausado.is_set():
                self.status("pausado", "aviso")
                self.parar.wait(0.4)
                continue
            espera = self.passo()
            if espera is None:
                espera = 0.2
            if espera > 0:
                self.esperar(espera * self.h.entre(0.85, 1.15))

    def tecla_de(self, direcao):
        """Tecla do client para 'cima', 'esq', 'baixo' ou 'dir' (cavebot_teclas = "w a s d" ou
        "setas"). A mesma para o Cavebot e o Kite."""
        partes = self.cfg["cavebot_teclas"].replace(",", " ").split()
        if partes and partes[0].lower() == "setas":
            partes = ["up", "left", "down", "right"]
        if len(partes) != 4:
            partes = ["w", "a", "s", "d"]
        return dict(zip(("cima", "esq", "baixo", "dir"), partes))[direcao]

    def rapido(self):
        """Atraso curto antes de agir na luta/loot/passo (sorteado, ~1/3 da reação normal)."""
        a, b = self.cfg.faixa("reacao_min", "reacao_max")
        return self.h.entre(a * 0.35, b * 0.35)


# ---------------------------------------------------------------- Auto-ataque
class AutoAtaque(ComMapa, LacoRapido, Funcao):
    chave = "ataque"
    nome = "Auto-ataque"
    aba = "ataque"
    tecla_liga = "ataque_tecla_liga"   # tecla global que liga/desliga (o painel registra)
    conflitos = ("offline",)
    descricao = ("Bicho na Battlelist: ataca na hora (Space). Morreu: clique direito no corpo e conta. "
                 "Funciona sozinho ou junto com o Cavebot (aí o Cavebot para de andar enquanto luta).")
    ajustes = [
        ["Ligar/desligar de qualquer lugar com a tecla", "ataque_tecla_liga"],
        ["Atacar com", "ataque_modo", "(space = próximo alvo; battle = clica na Battlelist)"],
        ["~Task: deixe o painel Tasks aberto. Ele lê o card \"Slay N bicho\" do bicho que você está "
         "matando (N = quantos faltam), mostra \"faltam N\" e para (com o Cavebot) quando chega a 0."],
        ["Lootear corpos", "ataque_lootear", "(1 = sim, 0 = não)  ·  só até", "ataque_loot_dist", "tiles de você"],
        ["~Bicho morreu: clique direito na hora no corpo (onde estava o contorno vermelho). Mais longe "
         "que isso: não looteia."],
        ["Desistir de um bicho depois de", "ataque_luta_max", "segundos sem ele morrer"],
        ["Alvo específico: só atacar", "ataque_alvos"],
        ["~Ex.: dwarf guard (ou vários: dwarf guard, dwarf soldier). Só esses são atacados, na ordem "
         "escrita; os outros tipos da Battlelist e os players ficam de fora (se o helper marcar um "
         "deles sem querer, solta com Esc). - = desligado (usa as listas abaixo)."],
        ["Atacar primeiro", "ataque_prioridade"],
        ["Nunca atacar", "ataque_ignorar"],
        ["~Nomes como aparecem na Battlelist, separados por vírgula, o mais importante primeiro "
         "(ex.: dwarf guard, dwarf soldier). - = nenhum (ataca qualquer um). Bicho só da lista de nunca "
         "atacar: o Cavebot continua andando. Cada nome novo leva ~2 s para ser lido na 1ª vez."],
        ["Só atacar os de \"Atacar primeiro\"", "ataque_so_lista", "(1 = sim: players e outros bichos "
         "ficam de fora; 0 = ataca qualquer um)"],
        ["~Players com skull na Battlelist nunca são atacados. Player sem skull parece bicho: ligue a "
         "opção acima ou esconda os players no filtro da Battlelist."],
        ["Segurar o alvo", "ataque_segurar", "(1 = só troca quando ele morre ou some; 0 = troca na hora "
         "por um que está antes na prioridade)"],
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self.ocupado_ate = 0.0
        self.acordar_task = threading.Event()
        self._geracao = 0          # cada preparar() começa uma leitura de task nova (a velha para)
        self.task_cumprida = None
        self.task_falta = None     # quantos faltam na task (lido do painel; None = sem task)
        self.task_nome = ""
        self.refazer_task = False
        self.nomes = compartilhado(ctx)   # o mesmo leitor do Kite; nomes lidos ficam guardados
        self.alvo_tile = None
        self.t_alvo = 0.0
        self.t_salvou = 0.0

    def ocupado(self):
        """True enquanto está lutando ou looteando (o Cavebot não anda)."""
        return self.ligada and not self.ctx.pausado.is_set() and time.monotonic() < self.ocupado_ate

    def listas(self):
        """(prioridade, ignorar, só_lista). Com o alvo específico preenchido, ele é a prioridade e
        só ele é atacado; senão, "Atacar primeiro" e a opção "Só atacar os de Atacar primeiro"."""
        alvos, ign = lista_nomes(self.cfg["ataque_alvos"]), lista_nomes(self.cfg["ataque_ignorar"])
        if alvos:
            return alvos, ign, True
        prio = lista_nomes(self.cfg["ataque_prioridade"])
        return prio, ign, bool(self.cfg["ataque_so_lista"]) and bool(prio)

    def conferir_valores(self):
        prio, ign, _ = self.listas()
        lista = "Alvo específico" if lista_nomes(self.cfg["ataque_alvos"]) else "Atacar primeiro"
        avisos = [f"\"{n}\" está em \"{lista}\" e em \"Nunca atacar\": não vai ser atacado"
                  for n in prio if n in ign]
        if self.cfg["ataque_so_lista"] and not lista_nomes(self.cfg["ataque_prioridade"]) and not lista_nomes(self.cfg["ataque_alvos"]):
            avisos.append("\"Só atacar os de Atacar primeiro\" ligado com a lista vazia: ataca qualquer um")
        return avisos

    def preparar(self):
        self.bl = Battlelist()
        self.mapa = None
        self.t_mapa = 0.0
        self.n_bichos = 0
        self.atacando_desde = None
        self.t_ataque = 0.0
        self.ignorar_ate = 0.0
        self.alvo_tile = None     # tile do bicho atacado (visto por último)
        self.t_alvo = 0.0
        self.ocupado_ate = 0.0
        self.tinha_alvo = False   # na olhada anterior algum nome estava vermelho
        self.sem_alvo_desde = None  # 1ª olhada com bicho na lista e nenhum marcado
        self.task_cumprida = None
        self.task_falta = None
        self.task_nome = ""
        self._aviso_task = None
        self.alvo_leituras = None   # leituras do OCR do nome do alvo (para achar a task)
        self.alvo_desenho = None    # desenho do nome do último alvo (para segurar o mesmo bicho)
        self.trocas = 0             # Space seguidos sem marcar o bicho escolhido
        self.escolhido = None       # quando apertei para marcar um bicho escolhido
        self.lendo_desde = None     # 1ª olhada esperando o OCR de um nome novo
        self.t_soltar = 0.0         # último Esc para soltar um player (ou um de fora do alvo específico)
        self.so_lista = False       # alvo específico (ou "só atacar os de Atacar primeiro") valendo
        self._geracao += 1
        threading.Thread(target=self._laco_task, args=(self._geracao,), name="ataque_task",
                         daemon=True).start()

    def mouse_livre(self):
        """False se a Cura está em emergência ou se você está segurando um botão do mouse: aí o
        helper não clica (não rouba o mouse/foco)."""
        cura = self.outra("cura")
        if cura is not None and cura.emergencia():
            self.somar("cliques adiados (cura)")
            return False
        if self.ctx.entrada.mouse_ocupado():
            self.somar("cliques adiados (seu mouse)")
            return False
        return True

    def encerrar(self):
        self.cfg.salvar()  # o contador de mortes que ainda não foi gravado

    def desligar(self):
        self.ocupado_ate = 0.0
        super().desligar()
        self.acordar_task.set()  # a leitura da task também para

    def passo(self):
        if self.task_cumprida:
            self.cumprir_meta(self.task_cumprida)
        img = self.capturar()
        if img is None:
            self.ocupado_ate = 0.0
            return 2.0
        bichos = self.bl.bichos(img)
        if bichos is None:
            self.ocupado_ate = 0.0
            self.status("não achei a Battlelist (painel aberto na direita?)  ·  esperando", "aviso")
            return 1.5
        self.olhar_alvo(img)
        marcado = next((b for b in bichos if b[2]), None)
        if marcado is not None and self.task_falta is None:  # só enquanto não sei a task
            _, lei = self.nomes.leituras(img, marcado[0], marcado[1])
            if lei is not None:
                self.alvo_leituras = lei
        morreu = self.contar_mortes(len(bichos), marcado is not None)
        if morreu:
            lc = self.outra("loot_corpo")   # função "Loot do corpo" ligada: ela cuida do corpo
            if lc is not None and lc.ligada:
                lc.corpo_morreu(self.alvo_tile, self.t_alvo)
                self.alvo_tile = None
                morreu_lootado = True
            else:
                morreu_lootado = False
        else:
            morreu_lootado = False
        if morreu and not morreu_lootado and self.cfg["ataque_lootear"]:
            self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
            self.lootear_agora()
        prio, ign, self.so_lista = self.listas()
        linhas = self.ler_linhas(img, bichos, prio + ign)
        for i in self.bl.com_skull(img, bichos):
            linhas[i]["player"] = True
        validas, ignoradas = escolher(linhas, prio, ign, self.so_lista)
        if validas and time.monotonic() >= self.ignorar_ate:
            self.ocupado_ate = time.monotonic() + SEGURAR_CAVEBOT
            return self.lutar(linhas, validas, ignoradas, prio)
        if not morreu:
            self.ocupado_ate = 0.0
        if marcado is not None and any(ln["alvo"] and ln.get("player") for ln in linhas):
            return self.soltar_player()
        if (marcado is not None and self.so_lista and self.escolhido is not None
                and time.monotonic() - self.escolhido < SOLTAR_OUTRO):
            # alvo específico: o Space/clique do helper marcou outro tipo e o escolhido sumiu
            return self.soltar("o marcado não é o alvo escolhido: solto o alvo (Esc)", "outros soltos")
        if bichos and time.monotonic() < self.ignorar_ate:
            self.status(f"ignorando a Battlelist por uns segundos (bicho preso)  ·  {self.placar()}", "aviso")
        elif bichos and self.so_lista:
            if not all(ln["lido"] for ln in linhas):
                self.status("lendo os nomes da Battlelist...", "info")
            else:
                self.status(f"alvo específico: nenhum {', '.join(prio)} na Battlelist "
                            f"({len(bichos)} de fora)  ·  {self.placar()}", "ok")
        elif bichos:
            self.status(f"só bicho da lista de nunca atacar  ·  {self.placar()}", "ok")
        else:
            self.status(f"esperando bicho na Battlelist  ·  {self.placar()}", "ok")
        return self.h.entre(0.12, 0.2)

    def usa_task(self):
        """True se a meta vem da task do jogo (ataque_task diferente de "-")."""
        return self.cfg["ataque_task"].strip() != "-"

    def placar(self):
        if self.task_falta is not None:
            return f"faltam {self.task_falta} (task)"
        if self.usa_task():
            return "task ainda não lida (painel Tasks aberto?)"
        meta = self.cfg["ataque_meta"]
        return f"{self.cfg['ataque_mortos']}/{meta}" if meta else f"{self.cfg['ataque_mortos']} mortos"

    # ----- luta -----
    def contar_mortes(self, n, atacando):
        """O bicho que você atacava (nome vermelho) sumiu e a Battlelist diminuiu = morreu. Bicho
        que só saiu da Battlelist sem ser o seu alvo não conta, nem o alvo visto por último na
        beirada da tela (saiu andando). True se morreu."""
        tinha_alvo, self.tinha_alvo = self.tinha_alvo, atacando
        if not (n < self.n_bichos and self.atacando_desde is not None and tinha_alvo and not atacando):
            if n == 0:
                self.atacando_desde = None
            self.n_bichos = n
            return False
        self.n_bichos = n
        self.atacando_desde = None
        if self.saiu_da_tela():
            self.somar("saíram da tela")
            self.log("o alvo saiu da tela (não conto como morto)", "info")
            self.alvo_tile = None
            return False
        self.somar("mortos")
        self.acordar_task.set()  # confere o painel Tasks logo depois da morte
        if self.usa_task():
            # com a task o número certo é sempre o do painel do jogo: não desconto nada aqui (antes
            # descontava e o painel voltava o número, o log repetia "faltam 79")
            self.log("morreu (confiro no painel Tasks)" if self.task_falta is not None
                     else "morreu (task ainda não lida: abra o painel Tasks)", "ok")
            return True
        total = self.cfg["ataque_mortos"] + 1
        # grava no arquivo no máximo 1x por minuto (e ao desligar), não a cada morte
        agora = time.monotonic()
        salvar = agora - self.t_salvou >= SALVAR_MORTOS
        self.cfg.definir("ataque_mortos", total, salvar=salvar)
        if salvar:
            self.t_salvou = agora
        self.ctx.fila.put(("config", "ataque_mortos", total))
        meta = self.cfg["ataque_meta"]
        self.log(f"morreu: {total} de {meta}" if meta else f"morreu: {total}", "ok")
        if meta and total >= meta:
            self.cumprir_meta(f"meta de {total} bichos cumprida!")
        return True

    def saiu_da_tela(self):
        """True se o alvo foi visto por último (há pouco) na beirada do game window: sumiu da
        Battlelist porque saiu da tela, não porque morreu."""
        t = self.alvo_tile
        if t is None or time.monotonic() - self.t_alvo > 1.5:
            return False
        return abs(t[0]) >= BEIRADA[0] or abs(t[1]) >= BEIRADA[1]

    def cumprir_meta(self, motivo):
        """Meta (ou task) cumprida: zera o contador, desliga o Cavebot e o Kite e desliga (com
        aviso verde, não de erro)."""
        self.cfg.definir("ataque_mortos", 0)
        self.ctx.fila.put(("config", "ataque_mortos", 0))
        for chave in ("cavebot", "kite"):
            f = self.outra(chave)
            if f is not None and f.ligada:
                f.log("meta do Auto-ataque cumprida: parando", "ok")
                f.desligar()
        raise Parada(f"{motivo} (contador zerado)", "ok")

    # ----- task (painel Tasks do client) -----
    def ao_mudar_config(self, chave):
        if chave == "ataque_task":
            self.refazer_task = True
            self.acordar_task.set()

    def _laco_task(self, geracao):
        """Linha de leitura própria: o OCR do painel Tasks não pode atrasar a luta."""
        leitor = sinc = jogo = None
        espera = self.h.entre(0.5, 1.5)
        while not self.parar.is_set() and geracao == self._geracao:
            acordou = self.acordar_task.wait(espera)
            self.acordar_task.clear()
            if self.parar.is_set() or geracao != self._geracao:
                return
            if self.ctx.pausado.is_set():
                espera = 1.0
                continue
            if sinc is None or self.refazer_task:
                self.refazer_task = False
                if self.cfg["ataque_task"].strip() == "-":
                    sinc = None
                    self.task_falta = None
                    espera = 3600
                    continue
                sinc = SincTask("auto")  # sempre o card do bicho que você mata, nunca um nome digitado
            if acordou:  # depois de uma morte: dá um tempo para o painel atualizar
                if self.parar.wait(self.h.entre(0.8, 1.6)):
                    return
            try:
                if leitor is None:
                    leitor, jogo = LeitorTasks(), tela.JanelaJogo(self.cfg["janela"])
                img = jogo.capturar()
                if img is None:
                    espera = 5.0
                    continue
                tasks = leitor.ler(img)
                alvo = ""
                if sinc.precisa_alvo(tasks):  # várias tasks: qual é a do bicho que você ataca?
                    alvo = melhor_leitura(self.alvo_leituras)
                r = sinc.atualizar(tasks, alvo)
            except FileNotFoundError as e:
                self.avisar_task(f"sem a imagem do título Tasks ({e}); uso a meta do cartão", "erro")
                return
            except Exception as e:
                self.avisar_task(f"não consegui ler o painel Tasks ({e}); tento de novo em 30 s", "aviso")
                espera = 30.0
                continue
            self.aplicar_task(r, sinc)
            espera = self.h.entre(2, 4) if r["conferir"] else self.h.entre(15, 25)

    def aplicar_task(self, r, sinc):
        if r["falta"] is not None:
            if self.task_falta is None:
                self.log(f"task: {sinc.nome}, faltam {r['falta']} (leio do painel Tasks)", "ok")
            self.task_falta, self.task_nome = r["falta"], sinc.nome
            if not r["texto"]:  # leitura boa: o próximo aviso vale de novo (09/12 o "sumiu" se
                self._aviso_task = None  # repetia a cada leitura porque falta vinha da anterior)
        if r["texto"]:
            if r["falta"] is None:
                self.task_falta = None  # sem task confirmada: vale a meta do cartão
            espera = r["texto"].startswith("várias tasks")  # normal: só até você atacar um bicho
            self.avisar_task(r["texto"] + ("" if r["cumprida"] or r["falta"] is not None or espera
                                           else "; uso a meta do cartão"), "info" if espera else "aviso")
        if r["cumprida"]:
            self.task_cumprida = f"task cumprida ({sinc.nome})!"

    def avisar_task(self, texto, nivel):
        """Log só quando o aviso muda (a leitura repete a cada ~20 s)."""
        if texto and texto != self._aviso_task:
            self._aviso_task = texto
            self.log(texto, nivel)

    def ler_linhas(self, img, bichos, nomes):
        """Cada bicho da Battlelist como dict: x, y, alvo, desenho (do nome), nome (da sua lista ou
        None) e lido (False = o OCR desse nome ainda não terminou). Sem listas não pede OCR."""
        ign = lista_nomes(self.cfg["ataque_ignorar"])
        linhas = []
        for x, y, alvo in bichos:
            desenho, leituras = self.nomes.leituras(img, x, y, ler=bool(nomes))
            nome = qual_nome(leituras, nomes) if leituras else None
            if nome not in ign and ign:
                nome = quase(leituras, ign) or nome  # na dúvida, é da lista de nunca atacar
            linhas.append({"x": x, "y": y, "alvo": alvo, "desenho": desenho,
                           "lido": not nomes or leituras is not None or desenho is None,
                           # sem desenho, OCR sem leitura ou ainda lendo: não sei quem é
                           "incerto": bool(nomes) and (desenho is None or not leituras),
                           "nome": nome})
        return linhas

    def lutar(self, linhas, validas, ignoradas, prio):
        agora = time.monotonic()
        marcado = next((ln for ln in linhas if ln["alvo"]), None)
        if marcado is not None and not any(ln is marcado for ln in ignoradas):
            self.sem_alvo_desde = None
            if marcado["desenho"] is not None:
                self.alvo_desenho = marcado["desenho"]
            if self.atacando_desde is None:
                self.atacando_desde = agora
            if agora - self.atacando_desde > self.cfg["ataque_luta_max"]:
                self.log("bicho não morre (preso/longe): ignoro a Battlelist por uns segundos", "aviso")
                self.ignorar_ate = agora + self.h.entre(12, 20)
                self.atacando_desde = None
                self.ocupado_ate = 0.0
                return 0.1
            melhor = validas[0]
            trocar = melhor is not marcado and melhor["lido"] and rank(melhor, prio) < rank(marcado, prio)
            # acabei de apertar para marcar `melhor` e o Space marcou outro: aperta de novo
            pedido = self.escolhido is not None and agora - self.escolhido < 3.0
            if trocar and (pedido or not self.cfg["ataque_segurar"]):
                return self.atacar(melhor, linhas, "" if pedido else f"troco para {melhor['nome']} (prioridade)")
            self.escolhido = None
            self.trocas = 0
            self.status(f"atacando{self.nome_txt(marcado)}  ·  {len(linhas)} na Battlelist  ·  "
                        f"{self.placar()}", "ok")
            return self.h.entre(0.1, 0.18)
        if marcado is None:
            # ninguém marcado: só troca de alvo se a Battlelist confirmar por 2 olhadas seguidas (um
            # bicho quase morto ainda marcado não pode perder o alvo por uma leitura ruim)
            if self.sem_alvo_desde is None:
                self.sem_alvo_desde = agora
                return self.h.entre(0.12, 0.2)
        # nome novo ainda no OCR: espera um pouco (pode ser um da prioridade ou um para ignorar)
        if not all(ln["lido"] for ln in linhas):
            if self.lendo_desde is None:
                self.lendo_desde = agora
            if agora - self.lendo_desde < 3.0:
                self.status("lendo os nomes da Battlelist...", "info")
                return self.h.entre(0.12, 0.2)
        else:
            self.lendo_desde = None
        alvo = validas[0]
        if self.cfg["ataque_segurar"] and self.alvo_desenho is not None:
            # o alvo sumiu de marcado (saiu da tela, leitura ruim): volta no mesmo bicho se ele está ali
            alvo = next((ln for ln in validas if rank(ln, prio) == rank(alvo, prio)
                         and mesmo_desenho(ln["desenho"], self.alvo_desenho)), alvo)
        motivo = ("" if marcado is None else "o marcado não é o alvo escolhido" if self.so_lista
                  else "o marcado está na lista de nunca atacar")
        return self.atacar(alvo, linhas, motivo)

    def soltar_player(self):
        """O alvo marcado tem skull (é player) e não há bicho para trocar: Esc solta o alvo (atacar
        player dá skull)."""
        return self.soltar("o alvo marcado é um player (skull): solto o alvo (Esc)", "players soltos",
                           "alvo marcado é player: soltando")

    def soltar(self, texto, contador, status="soltando o alvo marcado"):
        """Esc solta o alvo marcado (no máximo 1x a cada ~2 s)."""
        agora = time.monotonic()
        if agora - self.t_soltar >= self.h.entre(1.5, 2.5):
            self.t_soltar = agora
            self.log(texto, "aviso")
            self.ctx.entrada.tecla(self.jogo, "esc")
            self.somar(contador)
            self.escolhido = None
        self.status(f"{status}  ·  {self.placar()}", "aviso")
        return self.h.entre(0.15, 0.25)

    def nome_txt(self, ln):
        return f" {ln['nome']}" if ln.get("nome") else ""

    def atacar(self, alvo, linhas, motivo=""):
        """Marca o bicho `alvo`: clique nele na Battlelist (modo battle) ou Space (próximo alvo). No
        modo Space, quando há escolha (prioridade/ignorar) e o Space já rodou a lista inteira sem
        marcar o certo, clica na Battlelist."""
        agora = time.monotonic()
        if agora - self.t_ataque < self.h.entre(0.45, 0.7):
            return 0.1
        self.t_ataque = agora
        self.status(f"atacando{self.nome_txt(alvo)}  ·  {len(linhas)} na Battlelist", "aviso")
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            return 0.1
        modo = self.cfg["ataque_modo"].strip().lower()
        escolha = bool(motivo) or any(ln["nome"] for ln in linhas)
        if modo != "battle" and escolha and self.trocas > len(linhas):
            modo = "battle"
            if self.trocas == len(linhas) + 1:
                self.log("o Space não marca o bicho certo: clico nele na Battlelist", "aviso")
        if motivo and self.trocas == 0:
            self.log(motivo, "info")
        if modo == "battle":
            if not self.mouse_livre():
                return self.h.entre(0.15, 0.3)
            ok = self.ctx.entrada.clique(self.jogo, alvo["x"], alvo["y"], 3)
        else:
            ok = self.ctx.entrada.tecla(self.jogo, self.cfg["ataque_modo"])
        self.trocas += 1
        self.escolhido = agora
        if ok:
            self.somar("ataques")
            if self.atacando_desde is None:
                self.atacando_desde = agora
        return self.h.entre(0.12, 0.22)

    # ----- loot -----
    def olhar_alvo(self, img):
        """Guarda em que tile está o bicho que você ataca (contorno vermelho-escuro no game window).
        Quando ele morrer, o corpo está ali."""
        mapa = self.achar_mapa(img)
        if mapa is None:
            return
        t = tile_do_alvo(img, mapa)
        if t is not None:
            self.alvo_tile, self.t_alvo = t, time.monotonic()

    def andou(self, mx, my):
        """O Kite deu um passo (mx, my): o tile guardado do alvo mudou junto (para o loot)."""
        t = self.alvo_tile
        if t is not None:
            self.alvo_tile = (t[0] - mx, t[1] - my)

    def lootear_agora(self):
        """Clique direito no corpo do bicho que acabou de morrer (onde o alvo foi visto por último).
        Longe demais: deixa pra lá."""
        t = self.alvo_tile
        if t is None or time.monotonic() - self.t_alvo > 1.2 or self.mapa is None:
            return
        self.alvo_tile = None
        longe = max(abs(t[0]), abs(t[1]))
        if longe > self.cfg["ataque_loot_dist"]:
            self.somar("corpos longe")
            return
        if not self.mouse_livre():
            return
        x0, y0, x1, y1 = self.mapa.tile(*t)
        if not self.esperar(self.rapido()) or self.ctx.pausado.is_set():
            return
        self.status(f"looteando corpo no tile {t[0]:+d},{t[1]:+d}", "aviso")
        cx, cy, raio = (x0 + x1) / 2, (y0 + y1) / 2, max(2, int(self.mapa.tw * 0.15))
        if self.ctx.entrada.clique_direito(self.jogo, cx, cy, raio):
            self.somar("loot")
            pl = self.outra("pele_loot")  # Pele ao lootear ligada: o corpo leva a faca também
            if pl is not None and pl.ligada:
                pl.depois_do_loot_do_helper(cx, cy, raio, t)


def testar_task(img):
    try:
        tasks = LeitorTasks().ler(img)
    except Exception as e:
        print(f"painel Tasks: erro no OCR ({e})")
        return
    print("painel Tasks: NÃO ACHEI (título Tasks)" if tasks is None
          else f"painel Tasks: {tasks or 'nenhuma task Slay lida'}")


def testar(janela="Medivia"):
    jogo = tela.JanelaJogo(janela)
    img = jogo.capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    bichos = Battlelist().bichos(img)
    if bichos is None:
        print("battlelist: NÃO ACHEI (título Battlelist)")
    else:
        print(f"battlelist: {len(bichos)} bicho(s), alvo marcado: {any(b[2] for b in bichos)}")
    mapa = achar_mapa(img)
    if mapa is None:
        print("game window: NÃO ACHEI")
    else:
        t = tile_do_alvo(img, mapa)
        print(f"contorno do alvo: {'nenhum' if t is None else f'tile {t[0]:+d},{t[1]:+d}'}")
    testar_task(img)
