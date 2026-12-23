"""Funções do painel. Para adicionar uma: criar o módulo (veja base.py) e pôr a classe em FUNCOES."""
from .alarme import Alarme
from .antiidle import AntiIdle
from .area import AreaMagia
from .ataque import AutoAtaque
from .avisos import Avisos
from .cavebot import Cavebot, GravarRota
from .comida import Comida
from .conjurar import Conjurar
from .corpo import LootCorpo
from .cura import Cura
from .equipar import Equipar
from .flecha import Flecha
from .kite import Kite
from .loot import AvisoLoot
from .magia import Magia
from .offline import CicloOffline
from .paralisia import AntiParalyze
from .placar import Placar
from .reconectar import Reconectar
from .pele import Pele
from .pele_loot import PeleLoot
from .reforco import Haste, ManaShield
from .spear import Spear
from .vigia import Vigia

FUNCOES = [Spear, Flecha, Pele, PeleLoot, LootCorpo, AvisoLoot, Alarme, AutoAtaque, AreaMagia, Haste, Placar, Kite, GravarRota, Cavebot, Cura, AntiParalyze, ManaShield, Comida, Magia, Conjurar, CicloOffline, Reconectar, AntiIdle,
           Equipar, Avisos, Vigia]
