"""Configuração: valores padrão, validação e gravação segura do config.json.

Toda chave conhecida está em ESQUEMA com (padrão, tipo, mínimo, máximo, descrição).
Valores fora da faixa são ajustados para dentro dela; valores inválidos voltam ao padrão.
A gravação é atômica (arquivo temporário + replace), então o config.json nunca fica pela metade,
e tolera o OneDrive segurando o arquivo por um instante.
"""
import json
import os
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# AUXILIADOR_CONFIG troca o arquivo (os testes usam isto para nunca tocar no config.json de verdade).
ARQUIVO = Path(os.environ.get("AUXILIADOR_CONFIG") or RAIZ / "config.json")
RECURSOS = RAIZ / "recursos"
LOGS = RAIZ / "logs"

# chave: (padrão, tipo, mín, máx, descrição)
ESQUEMA = {
    # ----- geral -----
    "janela": ("Medivia", str, None, None, "Título da janela do jogo (não precisa estar em foco)."),
    "tecla_pausa": ("pause", str, None, None, "Tecla global que pausa/retoma tudo."),
    "ritmo": ("normal", str, None, None, "Rápido, normal ou calmo: escolhe os valores abaixo."),
    # ----- humanização (vale pra todas as funções; o "ritmo" preenche tudo isso) -----
    "variacao": (0.25, float, 0.0, 0.8, "Quanto os tempos variam pra mais ou pra menos (0.25 = ±25%)."),
    "reacao_min": (0.15, float, 0.0, 5.0, "Atraso mínimo (s) entre decidir e apertar/clicar."),
    "reacao_max": (0.65, float, 0.0, 5.0, "Atraso máximo (s) entre decidir e apertar/clicar."),
    "segurar_min": (0.04, float, 0.01, 1.0, "Tempo mínimo (s) segurando a tecla/botão."),
    "segurar_max": (0.13, float, 0.01, 1.0, "Tempo máximo (s) segurando a tecla/botão."),
    "clique_desvio": (4, int, 0, 10, "Desvio máximo (px) do centro do slot ao clicar."),
    "distracao_chance": (0.04, float, 0.0, 0.5, "Chance, a cada leitura, de dar uma pausa extra."),
    "distracao_max": (6.0, float, 0.0, 60.0, "Duração máxima (s) dessa pausa extra."),
    # ----- Ethereal Spear -----
    "tecla": ("f7", str, None, None, "Hotkey de conjurar a spear no client."),
    "limite_min": (0, int, 0, 1500, "Menor limite sorteado (cargas)."),
    "limite_max": (400, int, 0, 1500, "Maior limite sorteado (cargas)."),
    "intervalo": (3.0, float, 0.5, 60.0, "Segundos entre leituras (varia com a humanização)."),
    "espera_apos_tecla": (4.0, float, 1.0, 30.0, "Espera (s) pra spear nova aparecer antes de reler."),
    "max_tentativas": (3, int, 1, 20, "Tentativas seguidas sem resolver antes de desligar."),
    # ----- Repor flecha -----
    "flecha_limite_min": (0, int, 0, 100, "Menor quantidade sorteada para repor a flecha."),
    "flecha_limite_max": (15, int, 0, 100, "Maior quantidade sorteada para repor a flecha."),
    "flecha_tecla": ("f10", str, None, None, "Hotkey do client que equipa flecha. - = arrasta da mochila."),
    "flecha_intervalo": (2.0, float, 0.5, 60.0, "Segundos entre olhadas no slot de munição."),
    # ----- Tirar pele -----
    "pele_tecla": ("x", str, None, None, "Hotkey do client que usa a faca de skinning no que está debaixo do mouse."),
    "pele_brilho": (600, int, 100, 5000, "Pixels que precisam mudar no tile para contar como corpo fresco (brilhando)."),
    "pele_lembrar": (300.0, float, 10.0, 1800.0, "Segundos que o helper lembra dos corpos que já levaram a faca (nunca repete neles)."),
    "pele_intervalo": (0.25, float, 0.1, 5.0, "Segundos entre olhadas na tela (o brilho é medido entre olhadas)."),
    # ----- Pele ao lootear (clique direito seu no corpo -> faca) -----
    "pele_loot_atraso_min": (0.08, float, 0.0, 2.0, "Menor espera (s) entre o seu clique direito no corpo e a hotkey de tirar pele."),
    "pele_loot_atraso_max": (0.22, float, 0.0, 2.0, "Maior espera (s) entre o seu clique direito no corpo e a hotkey de tirar pele."),
    "pele_loot_dist": (1, int, 0, 7, "Só aperta a hotkey em corpo até essa distância (tiles) de você."),
    # ----- Aviso de loot raro -----
    "loot_raridade": ("azul", str, None, None, "Cor mínima do item para tocar o som: verde, azul, roxo ou laranja (dourado)."),
    "loot_volume": (35, int, 0, 100, "Volume do som de moeda (%). 0 = sem som (só registra)."),
    "loot_intervalo": (0.3, float, 0.1, 3.0, "Segundos entre olhadas na janelinha de loot (ela fica ~4 s na tela)."),
    # ----- Alarme de GM e PK -----
    "alarme_skulls": ("branca, amarela, laranja, vermelha, preta", str, None, None, "Skulls que tocam o alarme (branca, amarela, laranja, vermelha, preta, verde; - = nenhuma)."),
    "alarme_gm": (1, int, 0, 1, "1 = lê os nomes da Battlelist e toca quando aparece um GM; 0 = não."),
    "alarme_gm_nomes": ("GM, CM, God", str, None, None, "Prefixos (ou nomes inteiros) de GM, separados por vírgula."),
    "alarme_volume": (70, int, 0, 100, "Volume da sirene (%). 0 = sem som (só registra)."),
    "alarme_repetir": (15.0, float, 0.0, 600.0, "Toca de novo a cada isso (s) enquanto o PK/GM continua na tela. 0 = só uma vez."),
    "alarme_intervalo": (0.6, float, 0.2, 5.0, "Segundos entre olhadas na tela."),
    # ----- Auto-ataque (aba Ataque; o Cavebot usa quando os dois estão ligados) -----
    "ataque_tecla_liga": ("insert", str, None, None, "Tecla global que liga/desliga o Auto-ataque (de qualquer janela)."),
    "ataque_modo": ("space", str, None, None, "space = hotkey de próximo alvo; battle = clica no 1º bicho da Battlelist (ou outra tecla)."),
    "ataque_meta": (400, int, 0, 100000, "Desliga (e desliga o Cavebot) ao contar essa quantidade de bichos mortos. 0 = sem meta. Só vale sem a task (painel Tasks fechado ou ataque_task = -)."),
    "ataque_task": ("auto", str, None, None, "Task do painel Tasks (o N do 'Slay N' é quantos faltam): auto = o card do bicho que você está matando (qualquer outro texto vale como auto); - = não lê, usa a meta."),
    "ataque_mortos": (0, int, 0, 100000, "Bichos já contados (continua de onde parou; zera na meta)."),
    "ataque_lootear": (1, int, 0, 1, "1 = clique direito no corpo logo depois da morte; 0 = não."),
    "ataque_loot_dist": (3, int, 1, 7, "Só looteia corpo até essa distância (tiles)."),
    "corpo_dist": (4, int, 1, 7, "Loot do corpo: só vai até corpos a essa distância (tiles) de você."),
    "corpo_passo": (0.25, float, 0.1, 0.6, "Loot do corpo: segundos que o personagem leva por tile (começa nisto e se ajusta sozinho medindo a tela)."),
    "corpo_andar": (0, int, 0, 1, "Loot do corpo: 0 = clica de longe e o jogo anda sozinho até o corpo (depois manda a faca); 1 = o helper anda nas teclas até ficar colado."),
    "ataque_luta_max": (40.0, float, 5.0, 600.0, "Segundos atacando sem o bicho morrer antes de ignorar a Battlelist por uns segundos (bicho preso)."),
    "ataque_alvos": ("-", str, None, None, "Alvo específico: só ataca estes bichos (nomes da Battlelist, separados por vírgula, o mais importante primeiro); os outros tipos e os players ficam de fora. - = desligado (usa Atacar primeiro / Nunca atacar)."),
    "ataque_prioridade": ("-", str, None, None, "Bichos para atacar primeiro, separados por vírgula, o mais importante primeiro (nome da Battlelist). - = nenhum (ataca qualquer um)."),
    "ataque_ignorar": ("-", str, None, None, "Bichos que nunca são atacados, separados por vírgula (nome da Battlelist). - = nenhum."),
    "ataque_so_lista": (0, int, 0, 1, "1 = só ataca os nomes de 'Atacar primeiro' (players e outros bichos ficam de fora); 0 = ataca qualquer um."),
    "ataque_segurar": (1, int, 0, 1, "1 = não troca o alvo marcado até ele morrer ou sumir; 0 = troca na hora por um que está antes na prioridade."),
    # ----- Kite (aba Ataque; anda para trás quando o alvo chega perto) -----
    "kite_tecla_liga": ("end", str, None, None, "Tecla global que liga/desliga o Kite (de qualquer janela)."),
    "kite_bichos": ("dwarf guard", str, None, None, "Bichos para fazer kite, separados por vírgula (todos = qualquer alvo)."),
    "kite_dist_min": (3, int, 1, 7, "Menor distância (SQM) que o Kite mantém do alvo."),
    "kite_dist_max": (4, int, 1, 7, "Maior distância (SQM) que o Kite mantém do alvo (o limite é sorteado entre as duas)."),
    # ----- Cavebot (rota e andar) -----
    "rota_passo_px": (30, int, 10, 70, "Pixels andados no minimapa entre um ponto gravado e o próximo."),
    "cavebot_alerta_pct": (30, int, 0, 100, "Abaixo disso (%) dá bip e não anda até a vida subir."),
    "cavebot_teclas": ("w a s d", str, None, None, "Teclas de andar no client: cima esq baixo dir (ou 'setas')."),
    "cavebot_perdido_seg": (10.0, float, 2.0, 120.0, "Segundos procurando a rota (com bip) antes de desligar quando nenhum ponto aparece no minimapa."),
    "cavebot_chegou": (12, int, 1, 40, "Distância (px no minimapa) que já conta como chegou no ponto (aí já vai para o próximo)."),
    "rota_nome": ("", str, None, None, "Rota escolhida no Cavebot. Vazio = a rota principal."),
    "cavebot_chat_tecla": ("enter", str, None, None, "Tecla que abre o chat antes de falar num ponto da rota. - = o chat já fica aberto."),
    # ----- Cura (aba Cura; hotkey - = tipo desligado) -----
    "cura_tecla_liga": ("home", str, None, None, "Tecla global que liga/desliga a Cura (de qualquer janela)."),
    "cura_magia_ligada": (True, bool, None, None, "Liga a magia de cura (interruptor na aba Cura; a hotkey fica guardada)."),
    "cura_pocao_ligada": (True, bool, None, None, "Liga a poção de vida (interruptor na aba Cura; a hotkey fica guardada)."),
    "cura_runa_ligada": (True, bool, None, None, "Liga a runa de cura/UH (interruptor na aba Cura; a hotkey fica guardada)."),
    "cura_magia_tecla": ("-", str, None, None, "Hotkey da magia de cura no client. - = não usa."),
    "cura_magia_pct": (70, int, 0, 100, "Usa a magia quando a vida fica abaixo disso (%)."),
    "cura_magia_mana": (0, int, 0, 2000, "Mana que a magia de cura gasta. 0 = o helper descobre sozinho na 1ª vez que ela sai."),
    # níveis leve e forte (23/12): cura_magia_* é o nível MÉDIO (guarda os ajustes de quem já usava)
    "cura_leve_ligada": (False, bool, None, None, "Liga a magia de cura LEVE (machucado pequeno)."),
    "cura_leve_tecla": ("-", str, None, None, "Hotkey da magia de cura leve no client. - = não usa."),
    "cura_leve_pct": (90, int, 0, 100, "Usa a magia leve quando a vida fica abaixo disso (%)."),
    "cura_leve_mana": (0, int, 0, 2000, "Mana que a magia leve gasta. 0 = descobre sozinho na 1ª vez."),
    "cura_forte_ligada": (False, bool, None, None, "Liga a magia de cura FORTE (vida baixa)."),
    "cura_forte_tecla": ("-", str, None, None, "Hotkey da magia de cura forte no client. - = não usa."),
    "cura_forte_pct": (40, int, 0, 100, "Usa a magia forte quando a vida fica abaixo disso (%)."),
    "cura_forte_mana": (0, int, 0, 2000, "Mana que a magia forte gasta. 0 = descobre sozinho na 1ª vez."),
    "cura_pocao_tecla": ("-", str, None, None, "Hotkey da poção de vida no client. - = não usa."),
    "cura_pocao_pct": (50, int, 0, 100, "Usa a poção quando a vida fica abaixo disso (%)."),
    "cura_runa_tecla": ("-", str, None, None, "Hotkey da runa de cura no client (usar em você). - = não usa."),
    "cura_runa_pct": (35, int, 0, 100, "Usa a runa quando a vida fica abaixo disso (%)."),
    "cura_runa_troca_ligada": (True, bool, None, None, "Pouca mana: a runa cura no lugar da magia e passa a valer no limite da MAGIA (não no da runa). Desligado = a runa só usa o limite dela."),
    "cura_runa_mana_pct": (15, int, 0, 100, "Com a mana abaixo disso (%) e a vida pedindo a magia, cura com a runa no lugar da magia (e não toma poção de mana). 0 = só quando não tem mana nem para a magia."),
    "cura_mana_tecla": ("-", str, None, None, "Hotkey da poção de mana no client. - = não usa."),
    "cura_mana_ligada": (False, bool, None, None, "Liga a poção de mana na Cura. Desligada = nunca toma (bom quando você está gastando mana de propósito)."),
    "cura_mana_pct": (30, int, 0, 100, "Usa a poção de mana quando a mana fica abaixo disso (%), se a vida não precisar de item. Com a magia de cura configurada, só em último caso: quando a mana não dá nem para a magia."),
    "cura_emergencia_pct": (40, int, 0, 100, "Vida abaixo disso = emergência: a Cura reage mais rápido e o Auto-ataque não looteia (mouse livre)."),
    # ----- Anti-paralyze (aba Cura) -----
    "paralisia_tecla": ("Shift+F2", str, None, None, "Hotkey da magia incuro no client (tira o paralyze). - = só mostra."),
    "paralisia_vida_pct": (80, int, 0, 100, "Só solta o incuro com a vida ACIMA disso (%); abaixo, a Cura tem prioridade."),
    # ----- Magia de área (aba Ataque) -----
    "area_nome": ("minotaur guard", str, None, None, "Nome do bicho (como na Battlelist) que a magia/runa de área conta. - = desligado."),
    "area_qtd": (3, int, 1, 20, "Solta a área quando a Battlelist tem pelo menos essa quantidade do bicho."),
    "area_tecla": ("-", str, None, None, "Hotkey da magia ou runa de área no client (ex.: Great Fireball). - = só mostra a contagem."),
    "area_intervalo_min": (2.0, float, 1.0, 30.0, "Menor tempo (s) entre uma área e a próxima."),
    "area_intervalo_max": (2.6, float, 1.0, 30.0, "Maior tempo (s) entre uma área e a próxima."),
    "area_exigir_alvo": (1, int, 0, 1, "1 = só solta com um bicho marcado como alvo (a runa em alvo falha sem alvo); 0 = solta sempre."),
    "area_mana": (0, int, 0, 5000, "Mana que a magia gasta; só solta com mana igual ou maior. 0 = não confere (runa)."),
    "area_lista": ([], list, None, None, "Magias de área em ordem (nome, tecla, qtd, dist, mana, vida, bichos). Vazia = usa os campos antigos."),
    # ----- Utani hur, mana shield, anti-idle, anel e amuleto (aba Ferramentas) -----
    "haste_tecla": ("-", str, None, None, "Hotkey da magia de velocidade (utani hur) no client. - = só mostra."),
    "haste_mana": (60, int, 0, 5000, "Só solta a velocidade com essa mana ou mais."),
    "haste_so_andando": (False, bool, None, None, "Só usa a velocidade com o Cavebot ou o Kite ligado."),
    "shield_tecla": ("-", str, None, None, "Hotkey do mana shield (utamo vita) no client. - = só mostra."),
    "shield_mana": (50, int, 0, 5000, "Só solta o mana shield com essa mana ou mais."),
    "shield_vida_pct": (100, int, 1, 100, "Usa o mana shield com a vida até isso (%). 100 = sempre."),
    "idle_min": (6.0, float, 1.0, 14.0, "Menor tempo (min) parado antes de o Anti-idle virar o personagem."),
    "idle_max": (11.0, float, 1.0, 14.0, "Maior tempo (min) parado antes de o Anti-idle virar o personagem."),
    "equipar_anel_ligado": (True, bool, None, None, "Põe outro anel quando o lugar do anel fica vazio."),
    "equipar_anel_tecla": ("-", str, None, None, "Hotkey do client que equipa o anel. - = não usa."),
    "equipar_amuleto_ligado": (True, bool, None, None, "Põe outro amuleto quando o lugar do amuleto fica vazio."),
    "equipar_amuleto_tecla": ("-", str, None, None, "Hotkey do client que equipa o amuleto. - = não usa."),
    # ----- Alarmes (caixa Alarmes; o de GM e PK tem função própria) -----
    "aviso_queda_ligado": (True, bool, None, None, "Alarme: caiu do jogo."),
    "aviso_cavebot_ligado": (True, bool, None, None, "Alarme: o Cavebot travou ou parou sozinho."),
    "aviso_vida_ligado": (True, bool, None, None, "Alarme: vida baixa."),
    "aviso_vida_pct": (30, int, 1, 99, "Toca com a vida abaixo disso (%)."),
    "aviso_player_ligado": (False, bool, None, None, "Alarme: outro player na tela."),
    "aviso_msg_ligado": (False, bool, None, None, "Alarme: mensagem privada."),
    "aviso_atacou_ligado": (False, bool, None, None, "Alarme: um player te atacou."),
    "aviso_item_ligado": (False, bool, None, None, "Alarme: acabou item (flecha, comida, spear)."),
    "aviso_player_acao": ("tocar", str, None, None, "Player na tela: tocar, pausar_cavebot ou pausar_tudo."),
    "aviso_msg_acao": ("tocar", str, None, None, "Mensagem privada: tocar, pausar_cavebot ou pausar_tudo."),
    "aviso_atacou_acao": ("pausar_cavebot", str, None, None, "Player atacou: tocar, pausar_cavebot ou pausar_tudo."),
    "aviso_item_acao": ("pausar_cavebot", str, None, None, "Acabou item: tocar, pausar_cavebot ou pausar_tudo."),
    "aviso_ignorar": ("-", str, None, None, "Players que não tocam o alarme (amigos), separados por vírgula. - = nenhum."),
    # ----- Comida -----
    "tecla_comida": ("f6", str, None, None, "Hotkey de increo nutri no client."),
    "comida_min": (5, int, 0, 60, "Sorteia a hora de comer entre 0 e isso (min de Fed). 0 = deixa acabar."),
    "comida_alvo": (18, int, 1, 60, "Come até o Fed chegar nisso (min)."),
    "comida_fome_min": (5, int, 0, 600, "Quando deixa acabar: fica com fome pelo menos isso (s)."),
    "comida_fome_max": (60, int, 0, 600, "Quando deixa acabar: fica com fome no máximo isso (s)."),
    "comida_reserva": (100, int, 0, 5000, "Mana que a Comida deixa sobrando depois do increo nutri (para flash/cura). Sem ela, espera e não conjura."),
    # ----- Magic Level -----
    "magia_gatilho_min": (300, int, 0, 10000, "Menor mana sorteada para começar a gastar."),
    "magia_gatilho_max": (545, int, 0, 10000, "Maior mana sorteada para começar a gastar."),
    "mana_total": (545, int, 1, 10000, "Mana máxima do personagem (a barra é lida em %)."),
    "magia1_tecla": ("-", str, None, None, "Hotkey da magia 1 no client (- = desligada)."),
    "magia1_mana": (25, int, 1, 2000, "Mana que a magia 1 gasta."),
    "magia2_tecla": ("-", str, None, None, "Hotkey da magia 2 no client (- = desligada)."),
    "magia2_mana": (40, int, 1, 2000, "Mana que a magia 2 gasta."),
    "magia3_tecla": ("-", str, None, None, "Hotkey da magia 3 no client (- = desligada)."),
    "magia3_mana": (35, int, 1, 2000, "Mana que a magia 3 gasta."),
    "magia_intervalo_min": (1.02, float, 0.5, 10.0, "Menor tempo (s) entre uma magia e a próxima."),
    "magia_intervalo_max": (1.25, float, 0.5, 10.0, "Maior tempo (s) entre uma magia e a próxima."),
    "magia_reserva": (70, int, 0, 10000, "Mana que o Magic Level nunca gasta (sobra pra spear e comida)."),
    # ----- Conjurar até o cap -----
    "conjurar_tecla": ("f11", str, None, None, "Hotkey da magia de conjurar flecha no client."),
    "conjurar_mana": (80, int, 1, 2000, "Mana que a magia de conjurar gasta."),
    "conjurar_gatilho_min": (20, int, 0, 100, "Menor % da mana sorteada para começar uma rodada de conjurar."),
    "conjurar_gatilho_max": (100, int, 0, 100, "Maior % da mana sorteada para começar uma rodada de conjurar."),
    "conjurar_cap_min": (30, int, 0, 50000, "Para quando a cap fica abaixo disso (oz)."),
    "reserva_combate": (250, int, 0, 5000, "Mana que o Conjurar e o Magic Level nunca gastam, além da reserva deles (para flash, cura, spear, comida). Ponha o custo do seu flash + folga."),
    "conjurar_reserva": (70, int, 0, 10000, "Mana que o Conjurar nunca gasta (sobra pra spear e comida)."),
    "conjurar_intervalo_min": (1.05, float, 0.5, 10.0, "Menor tempo (s) entre uma conjurada e a próxima."),
    "conjurar_depois_magia": (True, bool, None, None, "Quando a cap acabar, o Conjurar desliga e liga o Magic Level sozinho (para seguir treinando com o personagem parado)."),
    "conjurar_intervalo_max": (1.4, float, 0.5, 10.0, "Maior tempo (s) entre uma conjurada e a próxima."),
    # ----- Placar da caçada -----
    "placar_intervalo": (20.0, float, 5.0, 300.0, "Segundos entre leituras da Experience no painel Skills (OCR)."),
    "placar_janela": (30, int, 5, 240, "Minutos usados na média de exp/h e kills/h."),
    # ----- Ciclo offline -----
    "offline_exe": (r"C:\medivia\Medivia.exe", str, None, None, "Caminho do Medivia.exe."),
    "offline_seg_carga": (2.0, float, 0.2, 10.0, "Segundos que cada carga da spear dura com o jogo fechado (medido: ~2)."),
    "offline_puxar_min": (1400, int, 0, 1500, "Só puxa da mochila spear com pelo menos isso de cargas; senão faz uma nova."),
    "offline_margem_min": (20, int, 0, 1800, "Menor atraso (s) depois da spear acabar para entrar."),
    "offline_margem_max": (100, int, 0, 1800, "Maior atraso (s) depois da spear acabar para entrar."),
    "offline_zona_min": (30, int, 0, 1440, "Para os logins se o Training Zone tiver menos que isso (min)."),
    "offline_proximo": (0.0, float, 0.0, 1e11, "Hora (epoch) do próximo login. Gerenciado pela função."),
    # ----- Reconectar -----
    "reconectar_espera_min": (8, int, 2, 600, "Menor tempo (s) fora do jogo antes de tentar reconectar (confirma a queda)."),
    "reconectar_espera_max": (20, int, 2, 600, "Maior tempo (s) fora do jogo antes de tentar reconectar."),
    "reconectar_max_hora": (6, int, 1, 60, "Mais reconexões que isso em 1 hora = algo errado (kick, ban): desliga e dá bip."),
    "reconectar_abrir_client": (False, bool, None, None, "Se o client fechar/travar, abre de novo (usa o caminho do Ciclo offline)."),
    "reconectar_parar_andar": (True, bool, None, None, "Depois de reconectar, desliga Cavebot e Kite para você conferir onde o personagem está."),
    # ----- Vigia -----
    "vigia_comida": (True, bool, None, None, "Vigia: avisa/corrige quando o personagem fica com fome e a Comida não resolve."),
    "vigia_treino": (True, bool, None, None, "Vigia: avisa/corrige quando o treino para (spear, mana cheia, exp parada)."),
    "vigia_queda": (True, bool, None, None, "Vigia: avisa quando o personagem cai ou o client fecha e mantém o Reconectar ligado."),
    "vigia_travado": (True, bool, None, None, "Vigia: reinicia função travada ou que caiu por erro, e avisa se o painel travar."),
    "vigia_fome_s": (300, int, 60, 3600, "Segundos seguidos com fome/Fed zerado antes de o Vigia agir."),
    "vigia_treino_min": (10, int, 2, 120, "Minutos sem treinar (cargas iguais, mana cheia, exp parada) antes de o Vigia agir."),
    "vigia_queda_s": (30, int, 10, 600, "Segundos fora do jogo (client fechado ou sem Inventory) antes de o Vigia dar a queda."),
    "vigia_corrigir": (True, bool, None, None, "O Vigia religa/reinicia funções sozinho (nunca aperta tecla nem clica). Desligado: só avisa."),
    "vigia_max_correcoes_hora": (4, int, 1, 20, "Máximo de correções do Vigia por hora (no total; cada função, no máximo 2 por hora)."),
    "vigia_manter_reconectar": (True, bool, None, None, "O Vigia liga o Reconectar quando vê o personagem dentro do jogo (se o Ciclo offline está desligado)."),
    "vigia_religar_funcoes": (True, bool, None, None, "O Vigia pode religar função que caiu por erro e ligar a Comida que nunca foi ligada."),
    "vigia_intervalo": (5.0, float, 2.0, 60.0, "Segundos entre as olhadas do Vigia."),
    "vigia_travado_s": (120, int, 30, 900, "Segundos sem sinal de vida (função ou painel) para o Vigia dar como travado."),
    "vigia_reabrir_painel": (False, bool, None, None, "Fase 2: o vigia_externo.py reabre o painel se ele cair ou travar (precisa estar rodando)."),
    # ----- painel -----
    "painel_geometria": ("", str, None, None, "Tamanho/posição da janela do painel."),
    "painel_por_cima": (True, bool, None, None, "Painel sempre por cima."),
    "painel_abertos": ([], list, None, None, "Cartões com ajustes abertos."),
    "painel_ligadas": ([], list, None, None, "Funções ligadas quando o painel foi fechado. Gerenciado pelo painel."),
    "atalhos": ([], list, None, None, "Atalhos do painel: lista de {tecla, acao}. acao = funcao:<chave>, perfil:<nome>, pausa ou desligar."),
    "painel_aba": ("treino", str, None, None, "Aba aberta no painel."),
    "perfis": ([], list, None, None, "Perfis do painel (Treino, Hunt...): nome e chaves das funções que cada um liga. Vazio = os padrões (ver app/perfis.py)."),
}

# chaves antigas -> novas (o valor do config.json é levado para a nova ao abrir)
RENOMEADAS = {
    "cavebot_ataque": "ataque_modo",
    "cavebot_meta": "ataque_meta",
    "cavebot_mortos": "ataque_mortos",
    "cavebot_lootear": "ataque_lootear",
    "cavebot_loot_dist": "ataque_loot_dist",
    "cavebot_luta_max": "ataque_luta_max",
    "cavebot_cura_tecla": "cura_magia_tecla",   # a cura saiu do Cavebot (08/12)
    "cavebot_cura_pct": "cura_magia_pct",
}


# valores de humanização de cada ritmo (o painel só mostra os três botões)
RITMOS = {
    "rapido": {"variacao": 0.15, "reacao_min": 0.08, "reacao_max": 0.30, "segurar_min": 0.03,
               "segurar_max": 0.08, "clique_desvio": 3, "distracao_chance": 0.01, "distracao_max": 2.0},
    "normal": {"variacao": 0.25, "reacao_min": 0.15, "reacao_max": 0.65, "segurar_min": 0.04,
               "segurar_max": 0.13, "clique_desvio": 4, "distracao_chance": 0.04, "distracao_max": 6.0},
    "calmo": {"variacao": 0.40, "reacao_min": 0.40, "reacao_max": 1.40, "segurar_min": 0.06,
              "segurar_max": 0.18, "clique_desvio": 5, "distracao_chance": 0.08, "distracao_max": 15.0},
}


def eh_hotkey(chave):
    """Campos que guardam uma tecla do teclado (validados ao gravar)."""
    return (chave in ("tecla", "tecla_pausa", "tecla_comida") or chave.endswith("_tecla")
            or chave.endswith("_tecla_liga"))


def tecla_valida(nome):
    """True se o teclado conhece a tecla/combinação ('f3', 'shift+f1', 'page up', '-').
    09/12: 'F3www' foi aceito no campo e a Cura caiu 3x seguidas ao apertar."""
    nome = str(nome).strip().lower()
    if nome == "-":
        return True
    try:
        import keyboard
        keyboard.parse_hotkey(nome)
    except ValueError:
        return False
    except Exception:
        return True  # sem a biblioteca (teste fora do Windows): não dá para conferir
    return True


def _converter(chave, valor):
    """Converte e limita `valor` conforme o ESQUEMA. Levanta ValueError se não der."""
    padrao, tipo, minimo, maximo, _ = ESQUEMA[chave]
    if valor is None:
        if padrao is None:
            return None
        raise ValueError("vazio")
    if tipo is bool:
        if isinstance(valor, str):
            valor = valor.strip().lower() in ("1", "true", "sim", "s", "on")
        return bool(valor)
    if tipo is list:
        if not isinstance(valor, (list, tuple)):
            raise ValueError("esperava lista")
        return list(valor)
    if tipo is str:
        valor = str(valor).strip()
        if eh_hotkey(chave):
            if not valor and padrao == "-":
                return "-"  # campo de hotkey apagado = não usa
            if valor and not tecla_valida(valor):
                raise ValueError(f"tecla desconhecida: {valor}")
        if not valor:
            if padrao == "":
                return ""  # o padrão já é vazio (ex.: geometria do painel ainda não gravada)
            raise ValueError("vazio")
        return valor
    if isinstance(valor, str):
        valor = valor.strip().replace(",", ".")
    valor = tipo(float(valor)) if tipo is int else tipo(valor)
    if minimo is not None:
        valor = max(minimo, valor)
    if maximo is not None:
        valor = min(maximo, valor)
    return valor


class Config:
    """Dicionário de configuração seguro para usar de várias threads."""

    def __init__(self, arquivo=ARQUIVO):
        self.arquivo = Path(arquivo)
        self._trava = threading.RLock()
        self._d = {k: v[0] for k, v in ESQUEMA.items()}
        self.avisos = []
        self.ao_falhar_salvar = None  # o painel liga isto para mostrar a falha no registro
        self._carregar()

    def _carregar(self):
        if not self.arquivo.exists():
            self.salvar()
            return
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
            if not isinstance(dados, dict):
                raise ValueError("não é um objeto JSON")
        except Exception as e:
            ruim = self.arquivo.with_suffix(f".corrompido_{time.strftime('%Y%m%d_%H%M%S')}.json")
            try:
                self.arquivo.replace(ruim)
            except OSError:
                pass
            self.avisos.append(f"config.json ilegível ({e}); usei os padrões e guardei o antigo em {ruim.name}")
            self.salvar()
            return
        for velha, nova in RENOMEADAS.items():  # chave que mudou de nome: leva o valor junto
            if velha in dados:
                valor = dados.pop(velha)
                dados.setdefault(nova, valor)
        for chave, valor in dados.items():
            if chave not in ESQUEMA:
                self._d[chave] = valor  # chave desconhecida: mantém, não atrapalha
                continue
            try:
                self._d[chave] = _converter(chave, valor)
            except (ValueError, TypeError):
                self.avisos.append(f"config '{chave}' inválido ({valor!r}); usando {ESQUEMA[chave][0]!r}")
        if self._d.get("ritmo") not in RITMOS:
            self._d["ritmo"] = "normal"
        self._ordenar_faixas()
        self.salvar()  # grava chaves novas que ainda não existiam no arquivo

    def _ordenar_faixas(self):
        for a, b in (("limite_min", "limite_max"), ("reacao_min", "reacao_max"),
                     ("segurar_min", "segurar_max"), ("comida_fome_min", "comida_fome_max"),
                     ("magia_gatilho_min", "magia_gatilho_max"),
                     ("magia_intervalo_min", "magia_intervalo_max"),
                     ("conjurar_intervalo_min", "conjurar_intervalo_max"),
                     ("conjurar_gatilho_min", "conjurar_gatilho_max"),
                     ("offline_margem_min", "offline_margem_max"),
                     ("reconectar_espera_min", "reconectar_espera_max"),
                     ("flecha_limite_min", "flecha_limite_max"),
                     ("kite_dist_min", "kite_dist_max"), ("idle_min", "idle_max")):
            if self._d[a] > self._d[b]:
                self._d[a], self._d[b] = self._d[b], self._d[a]

    def __getitem__(self, chave):
        with self._trava:
            return self._d[chave]

    def get(self, chave, padrao=None):
        with self._trava:
            return self._d.get(chave, padrao)

    def faixa(self, a, b):
        """(menor, maior) de duas chaves, mesmo se o usuário inverter."""
        with self._trava:
            x, y = self._d[a], self._d[b]
        return (x, y) if x <= y else (y, x)

    def definir(self, chave, valor, salvar=True):
        """Valida, grava e devolve o valor final (pode ter sido ajustado). ValueError se inválido."""
        final = _converter(chave, valor)
        with self._trava:
            if self._d.get(chave) == final:
                return final
            self._d[chave] = final
        if salvar:
            self.salvar()
        return final

    def definir_ritmo(self, ritmo):
        if ritmo not in RITMOS:
            raise ValueError(ritmo)
        with self._trava:
            self._d["ritmo"] = ritmo
            self._d.update(RITMOS[ritmo])
        self.salvar()

    def _chaves_de_fora(self):
        """Chaves que estão no arquivo e que este painel não conhece (gravadas por uma versão mais
        nova do helper, ex.: teste ou --verificar com código novo enquanto o painel velho está
        aberto). Elas são mantidas ao salvar, senão o painel velho apagaria os ajustes novos."""
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(dados, dict):
            return {}
        return {k: v for k, v in dados.items() if k not in self._d and k not in RENOMEADAS}

    def salvar(self):
        with self._trava:
            de_fora = self._chaves_de_fora()
            texto = json.dumps({**self._d, **de_fora}, indent=2, ensure_ascii=False)
            erro = None
            tmp = self.arquivo.with_suffix(".json.tmp")
            for tentativa in range(5):
                try:
                    tmp.write_text(texto, encoding="utf-8")
                    os.replace(tmp, self.arquivo)
                    return True
                except OSError as e:
                    erro = e
                    time.sleep(0.1 * (tentativa + 1))  # OneDrive/antivírus segurando o arquivo
            msg = f"não consegui salvar o {self.arquivo.name} ({erro}); a mudança vale só até fechar o painel"
            self.avisos.append(msg)
            if self.ao_falhar_salvar:
                try:
                    self.ao_falhar_salvar(msg)
                except Exception:
                    pass
            return False

    @staticmethod
    def descricao(chave):
        return ESQUEMA.get(chave, (None, None, None, None, ""))[4]

    @staticmethod
    def tipo(chave):
        return ESQUEMA[chave][1]
