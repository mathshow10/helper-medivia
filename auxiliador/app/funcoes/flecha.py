"""Repor flecha: quando a munição do slot de ammo acaba ou fica baixa, puxa um monte da mochila.

Leitura:
- Slot de munição = título "Inventory" + MUNICAO (mesma âncora da Ethereal Spear).
- Tem flecha se aparecem pixels claros no slot (penas e número); vazio é só o desenho escuro.
- Quantidade com a mesma fonte das cargas da spear (recursos/digits.json). Com 1 flecha o client
  não mostra número.
- Estoque: recursos/hunting_arrow_ref.png (monte de 100) em qualquer container aberto do lado
  direito (Backpack, Purple Backpack...). Montes pequenos (<50) têm outro desenho e podem não ser achados.
"""
from .. import tela
from ..config import RECURSOS
from .base import Funcao, Parada
from .spear import BRILHO, LeitorSpear

MUNICAO = (85, 117)       # canto do item no slot de munição em relação ao título "Inventory"
MATCH_FLECHA = 0.80
CLAROS_MIN = 6            # pixels claros no slot para contar como "tem flecha"


class LeitorFlecha:
    def __init__(self):
        self.spear = LeitorSpear()  # acha o Inventory e lê números com a mesma fonte
        self.ref = tela.carregar_imagem(RECURSOS / "hunting_arrow_ref.png")
        self.inv = None
        self.slot = None

    def ler(self, img):
        """(tem, quantidade ou None, texto). tem = None: não achei o Inventory.

        quantidade None com tem=True: tinha algo escrito mas não deu pra ler (animação por cima).
        """
        inv, _ = self.spear.loc_inv.buscar(img)
        self.inv = inv
        self.spear.inv = inv
        if inv is None:
            return None, None, ""
        x, y = inv[0] + MUNICAO[0], inv[1] + MUNICAO[1]
        self.slot = (x, y)
        bgr, _, _ = tela.recorte(img, x - 2, y - 3, x + 30, y + 29)
        claros = int((bgr.min(axis=2) > BRILHO).sum())
        if claros < CLAROS_MIN:
            return False, 0, ""
        n, texto = self.spear.ler_cargas(img, (x, y), slot=True)
        if n is None and texto == "":
            return True, 1, ""  # com 1 flecha o client não mostra número
        return True, n, texto

    def estoque(self, img):
        """Montes de flecha nos containers abertos (fora do Inventory): lista de (qtd ou None, (x, y))."""
        H, W = img.shape[:2]
        achados = []
        for x, y, _ in tela.achar_todos(img, self.ref, MATCH_FLECHA, (int(W * 0.55), 0, W, H), maximo=60):
            if self.spear.no_inventory(x, y):
                continue  # é o slot de munição (ou outra coisa no Inventory)
            n, _ = self.spear.ler_cargas(img, (x, y), slot=True)
            achados.append((n, (x, y)))
        return achados


class Flecha(Funcao):
    chave = "flecha"
    CRITICA = True
    nome = "Repor flecha"
    descricao = ("Quando as flechas do slot de munição acabam ou ficam baixas, aperta a hotkey que "
                 "equipa flecha (`flecha_tecla`). Sem hotkey, arrasta o monte da mochila.")
    ajustes = [
        ["Repor quando tiver entre", "flecha_limite_min", "e", "flecha_limite_max", "flechas"],
        ["~O número certo é sorteado de novo a cada reposição."],
        ["Tecla que equipa a flecha:", "flecha_tecla"],
        ["~Com - no lugar da tecla, arrasta o monte da mochila (ela precisa estar aberta)."],
        ["Olhar o slot a cada", "flecha_intervalo", "segundos"],
    ]

    def preparar(self):
        self.leitor = LeitorFlecha()
        self.falhas = 0
        self.ultima_situacao = None
        self.avisou_sem_estoque = False
        self.novo_limite()

    def novo_limite(self, motivo=""):
        a, b = self.cfg.faixa("flecha_limite_min", "flecha_limite_max")
        self.alvo = self.h.inteiro(a, b)
        self.log(f"{motivo}repõe quando chegar em {self.alvo} flechas (faixa {a}–{b})")

    def ao_mudar_config(self, chave):
        if chave in ("flecha_limite_min", "flecha_limite_max") and self.ligada:
            self.novo_limite("config mudou. ")

    def ler_confirmado(self, tentativas=6):
        """Lê até duas leituras seguidas concordarem. (tem, qtd, estoque) ou None se não deu pra ver."""
        r = self.ler_ate_bater(lambda img: self.leitor.ler(img), self.leitor.estoque, tentativas, (0.15, 0.35))
        return None if r is None else (r[0], r[1], r[3])

    def passo(self):
        lido = self.ler_confirmado()
        if lido is None:
            return 3.0
        tem, qtd, estoque = lido
        if tem and qtd is None:
            self.status("tem flecha, mas não consegui ler a quantidade  ·  relendo", "aviso")
            return 1.0

        n_est = sum(n or 0 for n, _ in estoque)
        info = f"{qtd} flechas" if tem else "sem flecha no slot"
        situacao = "ok" if tem and qtd > self.alvo else info  # no registro só entra mudança
        if situacao != self.ultima_situacao:
            self.ultima_situacao = situacao
            self.log(f"{info}  ·  {len(estoque)} montes na mochila ({n_est})")

        if tem and qtd > self.alvo:
            self.falhas = 0
            self.avisou_sem_estoque = False
            self.status(f"{info}  ·  {len(estoque)} montes na mochila  ·  repõe em {self.alvo}", "ok")
            return self.cfg["flecha_intervalo"]

        if self.falhas >= self.cfg["max_tentativas"]:
            raise Parada(f"{self.falhas}x sem o slot de munição encher. Confira se tem flecha na "
                         f"mochila e a hotkey {self.cfg['flecha_tecla'].upper()} no client.")
        motivo = info if not tem else f"{qtd} ≤ {self.alvo}"
        tecla = self.cfg["flecha_tecla"].strip()
        if tecla != "-":
            # o client equipa as flechas sozinho com a hotkey: não precisa da mochila na tela
            self.status(f"{motivo}  ·  apertando {tecla.upper()}", "aviso")
            if not self.apertar("flecha_tecla"):
                return 1.0
            acao = f"apertei {tecla.upper()}"
        else:
            if not estoque:
                if not self.avisou_sem_estoque:
                    self.log(f"{info} e não achei monte de flecha na mochila (ela está aberta?)", "erro")
                    tela.bip()
                    self.avisou_sem_estoque = True
                self.status(f"{info}  ·  sem flecha na mochila!", "erro")
                return self.cfg["flecha_intervalo"]
            _, (x, y) = max(estoque, key=lambda e: e[0] or 0)
            sx, sy = self.leitor.slot
            self.status(f"{motivo}  ·  puxando flecha da mochila", "aviso")
            if not self.arrastar(x + 15, y + 8, sx + 15, sy + 12, raio=4):
                return 1.0
            acao = "puxei flecha da mochila"
        if not self.esperar(self.h.entre(0.5, 0.9)):
            return 0
        depois = self.ler_confirmado()
        if depois and depois[0] and (depois[1] or 0) > (qtd if tem else 0):
            self.falhas = 0
            self.log(f"{motivo}: {acao}, agora {depois[1]}", "ok")
            self.somar("reposições")
            self.novo_limite()
            return 0.5
        self.falhas += 1
        self.log(f"{acao} mas o slot não mudou (tentativa {self.falhas})", "aviso")
        return 1.0


def testar(janela="Medivia"):
    img = tela.JanelaJogo(janela).capturar()
    if img is None:
        print("não consegui ver o jogo (fechado ou minimizado)")
        return
    L = LeitorFlecha()
    tem, qtd, texto = L.ler(img)
    if tem is None:
        print("não achei o Inventory aberto no jogo")
        return
    print(f"slot de munição em {L.slot}: {'tem flecha' if tem else 'VAZIO'}  quantidade: {qtd}  (lido: '{texto}')")
    print(f"montes na mochila: {[(n, p) for n, p in L.estoque(img)]}")
