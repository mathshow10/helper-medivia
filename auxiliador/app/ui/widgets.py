"""Ajudas de tela comuns: escala para telas com mais dpi e mistura de cores."""


def misturar(c1, c2, t):
    """Cor entre c1 e c2 (t de 0 a 1)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


class Escala:
    """Converte medidas pensadas a 96 dpi para a tela atual."""
    fator = 1.0

    @classmethod
    def iniciar(cls, raiz):
        cls.fator = max(1.0, raiz.winfo_fpixels("1i") / 96)

    @classmethod
    def px(cls, n):
        return int(round(n * cls.fator))


px = Escala.px
