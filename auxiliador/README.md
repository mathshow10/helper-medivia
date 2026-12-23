# Auxiliador (helper do Medivia)

## Como usar
- **Abrir o painel:** duplo clique em `abrir_painel.bat` (ou `python painel.py`).
- **Testar sem apertar nada:** `testar_leitura.bat`. Primeiro roda `python painel.py --verificar`
  (instalações, imagens de referência, config e OCR do Windows; não precisa do jogo) e depois
  `python painel.py --teste` (lê a tela do jogo uma vez).
- **Instalar o que precisa:** `python -m pip install -r requirements.txt`. Se faltar algo, o painel
  avisa ao abrir e mostra o comando.
- Só abre uma cópia do painel por vez (duas brigariam pelo jogo e pelo config.json).

O painel (janela **Auxiliador**) mostra tudo numa janela só, em caixas: **Cura**, **Ataque**, **Treino** e **Placar da
caçada** à esquerda; **Ferramentas**, **Alarmes**, **Cavebot** e **Atalhos** à direita. Cada função tem a marca de
liga/desliga e os números mais usados ali mesmo; a engrenagem ⚙ do lado (ou o botão direito na marca) abre todos os
ajustes dela. Na 1ª vez tudo começa desligado; depois, veja "Lembrar como estava" abaixo.
- As caixinhas salvam com Enter ou ao sair delas (borda verde = salvou, vermelha = valor inválido).
- **Pausar** (ou a tecla de pausa, padrão `Pause`) pausa tudo. Algumas funções têm tecla global
  própria de ligar/desligar (Auto-ataque: `ataque_tecla_liga`, padrão `Insert`) e você
  pode criar outras: veja "Atalhos". **Desligar tudo** desliga tudo.
  Fechar a janela também desliga tudo.
- Erro inesperado numa função: ela tenta de novo sozinha; 3 erros em 2 min, ela desliga e dá bip.
  Imagem de referência faltando: desliga na hora dizendo qual.
- Registro completo em `logs/painel.log` (botão **pasta de logs**), com INFO, WARNING (avisos) e ERROR.
  Se o config.json não puder ser salvo (OneDrive travando), aparece um aviso no registro.

## Perfis (Treino, Hunt...)
No topo do painel (e do modo compacto) fica uma linha com um botão por perfil.
- **Clique num perfil:** liga as funções dele e desliga todas as outras. O perfil cujas funções são
  exatamente as ligadas fica verde. Clicar de novo nele desliga as dele.
- **💾 salvar:** ligue as funções do jeito que quer e clique: o que está ligado agora vira o perfil.
  Escolha um que já existe (troca o que ele tinha) ou digite um nome novo. Assim dá para ter, por
  exemplo, um Treino com Conjurar e outro com Magic Level.
- **Botão direito no perfil** (ou **✎**): editar nome e funções, marcadas por aba, ou excluir. O editor
  avisa quando duas marcadas brigam (ex.: Magic Level e Conjurar): só a que vem primeiro no painel liga.
- Padrões (1ª vez): **Treino** = Ethereal Spear, Magic Level e Comida; **Hunt** = as das abas Caçada,
  Ataque e Cura menos Cavebot, Gravar rota, Kite, Utani hur e Mana shield, + Comida. Ciclo offline e Conjurar ficam de fora do
  Treino porque brigam com a Spear e o Magic Level. Tudo ajustável.
- Ficam no config em `perfis` (lista de nome + chaves das funções); lógica em `app/perfis.py`.
  Apagar a lista (ou deixar `[]`) volta aos padrões.

## Lembrar como estava (ao fechar e abrir)
- Ao fechar, o painel grava a posição da janela (modo completo e compacto) e as funções
  ligadas (`painel_ligadas`). Ao abrir, volta para o mesmo lugar e religa as mesmas funções assim
  que achar o jogo (espera até 2 min o jogo abrir; depois desiste e avisa).
- Travas: **Cavebot, Gravar rota, Kite e Ciclo offline nunca religam sozinhos** (andam sozinhos ou
  fecham o jogo; atributo `religar_ao_abrir = False`): o registro avisa para ligar na mão. Duas que
  brigam (ex.: Magic Level e Conjurar) não ligam juntas: fica a primeira do painel.
- Posição: se a barra de cima do painel não cair em nenhum monitor (monitor desligado, resolução
  trocada), ele é puxado para dentro do monitor mais perto. Funciona com 2 monitores.
- Desligar: chave **Ao abrir, religar o que estava ligado** nos ajustes gerais (⚙ do topo),
  `painel_religar` no config. Lógica em `app/sessao.py`, teste em `ferramentas/teste_sessao.py`.

## Visual do painel (caixas, desde 23/12)
Janela sem borda, translúcida e sempre por cima, para deixar na frente do client sem atrapalhar.
A leitura do jogo não é afetada por ela (o helper lê a janela do jogo direto, mesmo coberta).
- **Mover:** arraste pela barra do topo (ou pelo rodapé / espaço vazio no modo compacto). A posição é lembrada; o
  tamanho é sempre o certo para o conteúdo (o cantinho ◢ encolhe a altura até você reabrir).
- **Opacidade:** barrinha no topo, de 40% a 100% (roda do mouse em cima = ajuste fino). Vale quando o mouse sai do
  painel; com o mouse em cima ele fica opaco (desligável em ⚙ do topo). Config: `painel_alpha`, `painel_opaco_mouse`.
- **compacto / completo:** o compacto é uma janela pequena só com os liga/desliga por grupo. Config: `painel_compacto`.
- **⚙ do topo:** jeito de agir, nome da janela do jogo, tecla de pausa e opções do visual.
- **📌** sempre por cima (verde = ligado). **—** minimiza, **✕** fecha (desliga tudo).
- **Cores das marcas:** verde = ligada, amarelo = pausada, vermelho = parou com erro, verde apagado = marcada, mas a
  função dona está desligada (ex.: poção de vida com a Cura desligada).
- **Faixa de baixo:** quantas estão ligadas e o que faz (ou está fazendo) a função debaixo do mouse. Erro aparece
  ali sozinho. **registro ▴** abre o registro inteiro (fechado, mostra só a última linha).
- Código: `app/ui/minimal.py` (a tela), `componentes.py` (marca, campo, lista...), `editores.py` (janelas de ajustes)
  e `janela.py` (lógica). Teste: `ferramentas\teste_visual.py`.

## Atalhos
Caixa **Atalhos**, botão **editar**. Além das teclas fixas (pausa, Auto-ataque, Kite, Cura), crie as suas: cada uma
liga/desliga uma função, troca de perfil, pausa tudo ou desliga tudo.
- Atalho de perfil que já está valendo não desliga nada (diferente do clique no perfil).
- Tecla já usada por outro atalho é recusada. Tecla que o helper aperta no jogo é aceita com aviso: as duas coisas
  acontecem. Prefira uma tecla livre.
- Config: `atalhos` (lista de `{"tecla", "acao"}`; ações `pausa`, `desligar`, `perfil:<nome>`, `funcao:<chave>`).

## Jogo sem foco
O jogo não precisa estar em foco, só aberto (não minimizado). No topo aparece: jogo aberto / minimizado /
não encontrado.
- **Leitura:** a imagem vem direto da janela do jogo, então funciona mesmo com outra janela por cima.
- **Teclas simples (F6, F7...):** vão direto para a janela do jogo, sem mexer no foco.
- **Clique para comer (e teclas com Ctrl/Shift):** o jogo só aceita com foco. Ele traz o jogo pra frente
  por ~¼ de segundo, clica e devolve o foco para a janela onde você estava (o mouse também volta).

## Jeito de agir
Nada roda em tempo fixo: tempo de reação, tempo segurando a tecla, ponto do clique e intervalos são
sorteados a cada vez. No painel você escolhe só o ritmo:
- **Rápido:** reage quase na hora, pouca variação.
- **Normal:** reage como alguém prestando atenção (recomendado).
- **Calmo:** demora mais, varia bastante e às vezes dá uma pausa.

Os números de cada ritmo ficam em `RITMOS` (`app/config.py`) e são copiados para o `config.json`.

**Magias (08/12):** o jogo só aceita uma magia por ~1 s. Um relógio só (`RelogioMagias` em
`app/funcoes/base.py`) vale para a Cura, o Magic Level, o Conjurar, a spear, a comida e o Offline: cada
um espera a vez, e a Cura passa na frente. Magia que caiu no exhaust de outra não vira "sem mana" nem
falha. Ao ligar, o registro avisa de funções que disputam a mana, de hotkey com shift/ctrl/alt (rouba o
foco a cada uso) e de valores do cartão que se contradizem.

## Ethereal Spear
Lê as cargas da spear no slot de arma e procura spears guardadas nos containers abertos (Backpack, Bag...).
- **Com spear guardada:** usa a da mão até acabar (sumir ou zerar) e então arrasta para a mão a guardada
  com mais cargas. Não gasta mana. O arrastar traz o jogo pra frente por um instante e devolve o foco e o
  mouse. 3 arrastos sem a mão mudar → desliga e dá bip.
- **Sem spear guardada:** se a da mão sumiu ou chegou no limite, aperta **F7** (`tecla`).
  O limite é sorteado entre `limite_min` e `limite_max` a cada spear nova (aparece no registro).
- O container com as spears precisa estar aberto e visível (no lado direito da tela).
- 3 teclas (`max_tentativas`) sem resolver → desliga e dá bip (sem mana / hotkey errada).
- `tecla` = hotkey de `#s increo telum` (~35 de mana); `-` = sem magia (spear infinita: só mostra as cargas). A spear nova vai direto pra mão com ~1500 cargas.
- Ele acha o título **Inventory** e olha só o espaço da mão logo abaixo: spears guardadas na Backpack
  não confundem. O Inventory precisa estar aberto.

## Repor flecha
Olha o slot de munição do Inventory (logo à direita/abaixo da mão) e, quando as flechas acabam ou chegam
no limite, aperta **F10** (`flecha_tecla`), a hotkey do client que equipa as flechas sozinha.
Com `-` no lugar da tecla, arrasta para o slot o monte com mais flechas dos containers abertos.
- O limite é sorteado entre `flecha_limite_min` e `flecha_limite_max` (padrão 0–15) a cada reposição.
- Lê a quantidade com a mesma fonte das cargas da spear; com 1 flecha o client não mostra número.
- Estoque: procura `recursos/hunting_arrow_ref.png` (monte de Hunting Arrow). Montes com menos de ~50
  têm outro desenho e podem não ser achados. Outra flecha = outra imagem de referência.
- O Inventory precisa estar aberto. Com a hotkey a mochila não precisa estar na tela (só no modo arrastar).
- Modo arrastar sem monte na mochila: avisa no registro, dá um bip e continua olhando.
- 3 tentativas (`max_tentativas`) sem o slot encher → desliga e dá bip (acabou a flecha ou hotkey errada).

## Tirar pele
Todo corpo fresco do seu lado (nos 8 tiles em volta, não em cima) leva a faca (**X**). Tirar pele = levar o
mouse até o corpo e apertar **X** (`pele_tecla`, hotkey da faca de skinning no client, que usa no que
está debaixo do mouse); o mouse e o foco voltam no fim.
- **Corpo fresco:** enquanto o loot não é pego, o corpo fica brilhando (uma faixa clara passa por cima
  dele de tempos em tempos). Com você parado, o helper guarda as capturas de ~1,5 s e procura o tile
  vizinho que mais mudou **só clareando/escurecendo** (luz, sem trocar de cor). Bicho vivo mexendo,
  magia e número de dano trocam a cor dos pixels e não contam. Precisa de `pele_brilho` pixels de brilho
  (padrão 600; bee fresca: 800–1400). Serve para qualquer bicho, inclusive os que morrem de 1 hit.
- **Corpo já sem brilho** (loot pego) não é achado: tire a pele antes de pegar o loot.
- **Bicho vivo em cima do corpo:** acha a barra de vida dele acima do tile e espera ele sair.
- **Andando:** o mapa inteiro muda, então ele descarta as capturas e espera você parar.
- **Uma vez por corpo:** o corpo continua brilhando depois da pele (até o loot ser pego), então cada
  corpo leva a faca uma vez só. Quando você anda e para, ele mede quantos tiles andou (qual deslocamento
  faz a tela de antes bater com a de agora) e continua sabendo onde estão os corpos já feitos.
  Lembra deles por `pele_lembrar` segundos (padrão 300).
- **Mapa:** acha sozinho a borda preta do game window (15 x 11 tiles, personagem no meio), então o
  tamanho do tile acompanha a resolução. Olha a tela a cada `pele_intervalo` (padrão 0,25 s, varia).
- Não age enquanto você segura um botão do mouse. Mexe no mouse por ~¼ s: pode
  atrapalhar um clique seu.
- O `--teste` mostra o brilho de cada tile em volta e salva `logs/diagnostico/pele_teste.png` com a grade.
- `gravar_tela.bat` grava 15 s da tela do jogo (4 por segundo) em `logs/diagnostico/gravacao/`, para medir.

## Aviso de loot raro
Caixa **Cavebot**. Só olha a tela, não aperta nada. Cada corpo aberto vira uma linha no chat
("17:55 Loot of dwarf guard: a double axe, a battle hammer, leather boots..."), e o nome do item raro vem
colorido (verde, azul, roxo...). Linha nova com a cor mínima ou melhor = som curto de moeda.
- **Deixe a aba Loot do chat aberta e visível.** Sem nenhuma linha "Loot of" na tela, o cartão avisa.
- `loot_raridade`: cor mínima (`verde`, `azul`, `roxo` ou `laranja` = dourado; padrão `azul`).
- `loot_volume`: volume do som em % (padrão 35; 0 = sem som). Toca uma vez ao ligar e ao mudar o volume,
  para você ouvir. O .wav é gerado sozinho em `logs/moeda_<volume>.wav` e tocado com o `winsound`
  sem travar nada.
- **Uma vez por corpo:** cada linha avisa uma vez, mesmo com o chat rolando. Ao ligar, as linhas que já
  estavam no chat não avisam; 3 ou mais linhas aparecendo de uma vez (trocou de aba) também não.
- **Cor:** medida na print de 08/12: azul (200, 135, 2 BGR) e verde (2, 210, 2). Roxo e laranja ainda
  não foram vistos; ele decide pelo tom, então qualquer roxo/laranja forte serve. A cor da própria
  linha (cinza na aba Loot) não conta.
- Limitação: linha tão comprida que quebra em duas no chat: a 2ª parte não é olhada.
- Ref: `recursos/loot_ref.png` (o "Loot of" da print). O `--teste` mostra as linhas "Loot of" visíveis e
  as cores. Testes: `ferramentas\teste_loot.py` (usa `ferramentas\loot_linha_exemplo.png`).

## Alarme de GM e PK
Caixa **Alarmes**. Só olha a tela, não aperta nada. Toca uma sirene (dois tons, ~1,6 s) quando aparece
um player com skull (PK) ou um GM.
- **Skull:** as imagens das skulls (11x11) foram tiradas do próprio client (`C:\medivia\data.wad`,
  `images/game/skulls/`) e estão em `recursos/skulls/`. Procura no game window (acima da cabeça) e na
  lista da Battlelist. `alarme_skulls`: quais cores tocam (padrão branca, amarela, laranja, vermelha,
  preta; verde = party fica de fora; `-` = nenhuma). A sua própria skull não conta.
  O botão de filtro da Battlelist (que tem uma skull vermelha) fica de fora.
- **GM:** lê os nomes da Battlelist com o OCR do Windows (numa linha separada, só quando a
  lista muda). Nome começando com um dos `alarme_gm_nomes` (padrão `GM, CM, God`; também aceita o nome
  inteiro de um GM) = alarme. Precisa da Battlelist aberta mostrando players. GM invisível não aparece.
- Skull precisa aparecer em 2 olhadas seguidas (evita quadro errado). Enquanto continuar na tela,
  toca de novo a cada `alarme_repetir` s (padrão 15; 0 = uma vez só).
- `alarme_volume` (padrão 70%; 0 = só registra). O .wav é gerado em `logs/sirene_<volume>.wav`.
  `alarme_intervalo`: olhada a cada 0,6 s (~30 ms por olhada).
- Ainda não foi visto um PK/GM de verdade na tela: se não tocar quando devia, rode `gravar_tela.bat`
  com ele na tela para medir. Testes: `ferramentas	este_alarme.py`.

## Alarmes
Caixa **Alarmes** (a marca do título liga todos os marcados). Toca a sirene no PC (`alarme_volume`); não aperta nada.

| Alarme | Quando toca |
|---|---|
| Caiu do jogo | client fechado, ou o painel **Inventory** sumido por 5 s: deixe ele aberto e descoberto, senão toca à toa (minimizado não conta; com o Ciclo offline não toca) |
| Cavebot travou | ele desligou com erro (toca 3 vezes e para) ou ficou 90 s no mesmo ponto sem luta |
| Vida < N% | `aviso_vida_pct` (padrão 30), em 2 olhadas |
| Player na tela | nome na Battlelist que não é bicho, ou com skull. A Battlelist precisa mostrar players |
| Msg privada | aba de conversa nova (laranja) que não é de canal |
| Player atacou | mensagem de dano com nome de player; a aba com o dano precisa estar aberta |
| Acabou item | Repor flecha, Spear, Comida ou Anel e amuleto pararam por falta de item (acabou só o anel ou só o amuleto: um bip) |

- **o que fazer** escolhe, para player, msg, atacou e item: só tocar, parar o Cavebot e o Kite, ou parar tudo
  menos a cura (Cura, Anti-paralyze, Mana shield e os alarmes continuam). Para voltar, ligue de novo ou use o perfil.
- `aviso_ignorar`: amigos que não tocam. Os nomes lidos não vão para o registro.
- **Player na tela** compara com a lista de bichos de `../docs/wiki/`, que fica só no PC; sem ela só vale skull.
- Ficam fora dos perfis, como o Vigia: trocar de perfil não desliga.
- Ainda não vistos no jogo: a mensagem de dano de player e uma mensagem privada chegando.
  Teste: `ferramentas\teste_avisos.py`.

## Auto-ataque
Função própria na caixa **Ataque**, para usar sozinha (você anda e ela luta) ou junto com o Cavebot.
Precisa da **Battlelist** aberta (direita).
- **Liga/desliga** pela caixinha ou pela tecla global `ataque_tecla_liga` (padrão `Insert`; funciona
  com o jogo em foco). Escolha uma tecla que não seja hotkey no client: a tecla também chega no jogo.
- **Bicho na Battlelist:** ataca na hora. Sem alvo marcado (nome vermelho), aperta `ataque_modo`
  (padrão `space`, próximo alvo) ou, com `battle`, clica no 1º bicho da lista. Ataca tudo que aparecer.
  Bicho que não morre em `ataque_luta_max` s (preso, atrás de parede): ignora a Battlelist por ~12–20 s.
- **Escolha do alvo (08/12):** `ataque_prioridade` (atacar primeiro, em ordem) e `ataque_ignorar`
  (nunca atacar): nomes da Battlelist separados por vírgula, `-` = nenhum. Os nomes são lidos com o
  OCR do Windows numa linha separada (um PowerShell que fica aberto; 4 versões da imagem porque a letra é
  pequena e o OCR erra: "duvarf guard") e guardados pelo desenho das letras, então o mesmo bicho não
  é lido de novo. A leitura é comparada com os seus nomes e vale o mais parecido (semelhança ≥ 0,7).
  Enquanto um nome novo está sendo lido, espera até 3 s antes de atacar. Só bichos ignorados na
  Battlelist: não ataca e o Cavebot segue andando. `ataque_segurar` = 1 (padrão): não troca o alvo
  marcado até ele morrer ou sumir, e quando ele some de marcado volta no mesmo bicho; 0: troca na
  hora para um que está antes na prioridade. No modo `space` aperta de novo até marcar o bicho
  escolhido; se rodou a lista inteira sem acertar, clica nele na Battlelist. Sem listas: igual a
  antes, sem OCR. Código em `app/funcoes/alvos.py`; teste em `ferramentas/teste_alvos.py`.
- **Players (08/12):** linha da Battlelist com skull do lado do nome é player e nunca é atacada; se
  ela estiver marcada e não houver bicho para trocar, aperta Esc para soltar o alvo. Player sem skull
  parece bicho: ligue `ataque_so_lista` = 1 (só ataca os nomes de `ataque_prioridade`) ou esconda os
  players no filtro da Battlelist. A Battlelist é lida dos filtros até o próximo painel embaixo
  (antes eram 260 px fixos). Teste em `ferramentas/teste_battlelist.py`.
- **Morte:** o bicho que você atacava (nome vermelho) sumiu da Battlelist. Conta 1 por vez; bicho
  que só passou e saiu da tela sem ser o seu alvo NÃO conta (desde 08/12), nem o alvo visto por último
  na beirada da tela (saiu andando). Soma em `ataque_mortos`
  (fica no config: fechar o painel não perde). Chegou em `ataque_meta` (padrão 400; 0 = sem meta):
  desliga, desliga o Cavebot se estiver ligado, dá bip e zera o contador. Se o seu alvo fugir para
  fora da tela ainda conta; confira pela task de vez em quando.
- **Task:** com o painel **Tasks** aberto, lê o "Slay N bicho" (OCR do Windows, numa linha separada
  para não atrasar a luta) ao ligar, ~1–2 s depois de cada morte e a cada ~15–25 s. **N é quantos
  faltam** (cai 1 a cada morte): o Auto-ataque não conta mais, só mostra "faltam N" e para quando N
  chega a 0 (ou a task sai do painel com N ≤ 3). Leitura igual ou caindo até 15 vale na hora; subir
  ou cair muito só vale se repetir (o OCR pode errar um dígito). O nome é reconhecido por semelhança
  (o OCR lê "dvvaff guarc"), e só avisa que a task sumiu depois de 3 leituras seguidas sem ela.
  `ataque_task`: `auto` (a única task "Slay"; com várias, a do bicho que você ataca, lendo o nome
  vermelho na Battlelist pelo OCR, ou a que caiu de número; não precisa escrever nada), o nome do bicho
  (ex.: `dwarf guard`) ou `-` (não lê). Só com `-` vale a contagem antiga com `ataque_meta`; com a
  task ligada e o painel fechado ele não conta nada (mostra "task ainda não lida"), para nunca mostrar
  número diferente do jogo. Qualquer texto em `ataque_task` diferente de `-` vale como `auto`. Ref: `recursos/tasks_ref.png` (título Tasks, 08/12).
- **Loot na hora:** a cada olhada guarda o tile do bicho atacado (o client contorna o alvo com uma
  linha vermelho-escura, a mesma que o Kite usa). Morreu: clique direito nesse tile logo em seguida, mesmo com outros bichos na
  Battlelist, e volta a atacar. Corpo a mais de `ataque_loot_dist` tiles (padrão 3): não looteia.
  `ataque_lootear` = 0 desliga.
- **Não rouba o mouse:** com a Cura em emergência, ou com você segurando um botão do mouse (arrastando
  algo), o loot e o clique na Battlelist esperam/pulam. Todo clique do helper espera você soltar o
  botão (até ~2,5 s) antes de mexer no mouse.
- **Rápido:** olha a tela ~6 vezes por segundo; o atraso sorteado é ~1/3 da reação normal.
- Os valores antigos (`cavebot_ataque`, `cavebot_meta`, `cavebot_mortos`, `cavebot_lootear`,
  `cavebot_loot_dist`, `cavebot_luta_max`) passam sozinhos para as chaves `ataque_*` ao abrir o painel.
- O `--teste` mostra quantos bichos tem na Battlelist, onde está o contorno do alvo e as tasks
  "Slay" lidas no painel Tasks.

## Placar da caçada

Aba Caçada. Só lê a tela, não aperta nada. A linha de status do cartão mostra, por exemplo,
`52,3k exp/h · 140 kills/h · task: faltam 398 (~2h51)`.

- **Exp/h:** lê o número da linha **Experience** do painel **Skills** (aberto à esquerda) com o OCR
  do Windows a cada `placar_intervalo` s (padrão 20) e faz a média dos últimos `placar_janela`
  minutos (padrão 30). Leitura estranha (OCR comeu um dígito) só vale se repetir; a exp caiu de
  verdade (morte): a média recomeça. Imagem de referência: `recursos/experiencia_ref.png`.
- **Kills/h:** conta as mortes do Auto-ataque (precisa estar ligado), na mesma janela.
- **Task:** usa o "Slay N" que o Auto-ataque já lê do painel Tasks; tempo = faltam ÷ kills/h.
- Ao desligar, registra um resumo (exp ganha e kills da sessão).
- O `--teste` mostra a Experience lida.

## Kite

Para lutar à distância (Archer): quando o bicho que você ataca chega perto, o helper dá um passo
para trás no teclado e você continua atacando.

- Liga/desliga pelo marca na caixa **Ataque** ou pela tecla global `kite_tecla_liga` (padrão `End`).
- **Alvo** = o bicho com o contorno vermelho (o mesmo do Auto-ataque). Distância em SQM, como no
  jogo (o maior entre horizontal e vertical).
- **Distância**: mantém o alvo entre `kite_dist_min` e `kite_dist_max` SQM (padrão 3 a 4; o limite
  é sorteado a cada passo). Mais perto que isso: um passo (WASD, as mesmas `cavebot_teclas`) para
  o lado que mais afasta. Tile com outro bicho é evitado; passo que não anda (parede, pedra) tenta
  o próximo lado na hora. Nenhum anda = "encurralado": só continua atacando.
- **Bichos** (`kite_bichos`): nomes separados por vírgula (padrão `dwarf guard`), ou `todos`. O nome
  do alvo é lido na Battlelist pelo OCR do Windows uma vez por nome (o mesmo leitor do Auto-ataque);
  depois o helper reconhece o desenho do nome na hora. Fora da lista: luta parado.
- **Com o Cavebot**: enquanto o Kite está com um alvo da lista, o Cavebot não anda a rota (os dois
  usam as mesmas teclas). Depois da luta ele volta pelo ponto mais perto.
- **Com o Auto-ataque**: cada passo avisa o Auto-ataque, para o loot clicar no tile certo.
- Testes sem o jogo: `python ferramentas\teste_kite.py`. Com o jogo: `--teste` mostra a distância
  do alvo e o nome lido.

## Loot do corpo
Função própria na caixa Cavebot (o Auto-ataque continua só atacando e contando mortes). Ligue junto com o
**Auto-ataque** (que avisa quando o bicho morre) e, para esfolar, com a **Pele ao lootear** (tecla da faca).
- Bicho morreu: por padrão (`corpo_andar` = 0) clica com o direito **de longe** e o jogo leva o personagem até o corpo (fluido); o helper espera parar, mede onde o corpo ficou e manda a faca. Com `corpo_andar` = 1 **anda no teclado** (as mesmas `cavebot_teclas`) até ficar colado no corpo, dá o
  **clique direito** nele (loot) e a faca da Pele ao lootear sai logo depois.
- `corpo_dist` (padrão 4): só vai até corpos até esse tanto de tiles. `corpo_andar` = 0 clica de onde está.
- Passo que não anda tenta o outro eixo; 4 falhas = desiste ("corpos inalcançáveis").
- Mouse seu ocupado ou Cura em emergência: espera até 2,5 s em vez de perder o corpo; clique que falha
  repete uma vez. O Cavebot fica parado até acabar.
- Ligada, ela assume o corpo no lugar do loot embutido do Auto-ataque (que continua igual sem ela).
- Testes sem o jogo: `python ferramentas\teste_corpo.py`.

## Cavebot
Duas funções na caixa Cavebot, só de rota e andar. Precisa do **Minimap** (esquerda) e do **Health**
abertos, com o minimapa centrado em você (botão Center) e sempre no mesmo zoom. Para caçar, ligue
também o **Auto-ataque** (é ele que ataca, looteia e conta as mortes).
1. **Cavebot: gravar rota** — ligue no começo da volta, ande a volta inteira e desligue
   perto de onde começou. A cada `rota_passo_px` pixels andados no minimapa (padrão 30) ele guarda um
   ponto (o minimapa inteiro naquele lugar; o da Larva Cave está em 16 px por tile). Desligou = salva em `recursos/rota/` (a rota anterior
   vai para `recursos/rota/anterior/`). Gravar de novo substitui a rota.
2. **Cavebot** — começa no ponto da rota mais perto de você e dá a volta sem parar:
   - **Com o Auto-ataque ligado:** enquanto ele está lutando ou looteando, o Cavebot fica parado; a
     Battlelist esvaziou (ou o bicho está sendo ignorado por estar preso), volta a andar. Sem o
     Auto-ataque, só anda a rota (avisa no registro ao ligar).
   - **Andar (só teclado):** acha o próximo ponto no minimapa e dá um passo por vez nas teclas
     `cavebot_teclas` (padrão `w a s d`; ou `setas`) na direção dele. Na diagonal sorteia o eixo
     (escadinha). A `cavebot_chegou` px do ponto (padrão 12, ~1 tile) já segue para o próximo.
     O mouse fica livre para o loot: nada de clique no minimapa.
   - **Travou** (o passo não andou 2 vezes): tenta o outro eixo e o lado oposto, com 1–3 passos.
     4 desvios no mesmo ponto = pula o ponto; 3 pontos pulados seguidos = desliga e dá bip.
   - **Perdeu a rota** (nenhum ponto no minimapa): dá bip e procura; o ponto gravado mais PERTO (de
     qualquer parte da rota) vira o próximo. Só desliga depois de `cavebot_perdido_seg` s (padrão 10,
     sorteado ±). Enquanto o Auto-ataque luta, não conta como perdido.
   - **Zoom do minimapa mudou** depois de gravar: ele percebe e desliga dizendo se é para apertar
     `+` ou `-` (testado com a rota antiga, que estava 4x mais longe). Também avisa ao ligar.
   - Para gravar a rota, ande como quiser (WASD, setas, clique): ele só olha o minimapa.
   - **Vida:** curar é da função **Cura** (caixa Cura). Abaixo de `cavebot_alerta_pct`% (padrão 30)
     o Cavebot dá bip e não anda até subir (o Auto-ataque continua atacando).
- **Ação no ponto** (botão na caixa Cavebot): só passar, escada ou buraco (descer/subir), abrir porta, esperar, falar,
  apertar tecla ou ir para outro ponto. Para a porta, o ponto precisa estar logo antes dela (1 ou 2 tiles). Falar usa o
  chat do jogo (`cavebot_chat_tecla`, padrão Enter): deixe o chat fechado. Se outra função precisa de uma hotkey de
  letra ou número (ex.: cura no R) no meio da fala, ele manda o que já escreveu, fecha o chat e a hotkey sai em seguida;
  tenta a fala de novo e, na 3ª interrupção, segue sem falar. F1 a F12 (com ou sem Shift/Ctrl/Alt) não esperam a fala.
- **Ação não se repete parada:** se o ponto seguinte não aparece no minimapa (buraco na rota) e ele volta ao mesmo ponto,
  esperar, falar e tecla em geral não saem de novo; depois de 5 voltas assim, desliga e pede para gravar a rota de novo.
  Se uma luta te tira do lugar no meio da ação, ele volta ao ponto: *esperar* continua de onde parou e as outras
  recomeçam (no máximo 5 vezes).
- **Vários andares:** cada ponto guarda o andar. Ao gravar, a troca de andar vira ação de escada no ponto anterior:
  **confira se é descer ou subir**. Andando, ele só segue depois de ver o minimapa do andar novo; tenta 4 vezes e
  desliga avisando.
- **Várias rotas:** em *ação no ponto*, escreva o nome em "Gravar numa rota nova" e grave; escolha a rota na caixa
  (`rota_nome`; vazio = principal). Ficam em `recursos/rota/<nome>/`. Mudança de rota ou de ação só vale ao ligar o
  Cavebot de novo. Teste: `ferramentas\teste_cavebot_acoes.py` (minimapas de mentira).
- Todos os tempos são sorteados (reação, passos, esperas), no ritmo escolhido; a pausa de "distração"
  só acontece andando.
- Não liga junto com a gravação nem com o Ciclo offline.
- O `--teste` mostra se achou o Minimap, a vida e quais pontos da rota aparecem no minimapa agora
  (sem nenhum, diz se o zoom mudou).
- Refs: `recursos/minimap_ref.png` e `recursos/battlelist_ref.png` (tiradas em 08/12, 1920x1080, 100%).

## Cura
Função própria na caixa Cura (saiu do Cavebot em 08/12). Funciona sozinha ou junto com Cavebot,
Auto-ataque e o resto. Precisa do painel **Health** aberto (a vida é a barra vermelha 15 px acima da
borda da mana).
- **Liga/desliga** pela caixinha ou pela tecla global `cura_tecla_liga` (padrão `Home`).
- **Três tipos**, cada um com hotkey e limite de vida (%). Hotkey `-` = tipo desligado.
  - **Magia em 3 níveis:** leve (`cura_leve_*`, padrão 90%), média (`cura_magia_*`) e forte (`cura_forte_*`, padrão
    40%). Vale a de limite menor que a vida pede; sem mana para ela, a seguinte. A runa só entra no
    lugar da média ou da forte, nunca da leve. Leve e forte começam desligadas.
  - **Magia média:** `cura_magia_tecla` abaixo de `cura_magia_pct`% (padrão 70).
    **Sem mana:** antes de soltar, compara a mana com o custo `cura_magia_mana` (0 = descobre sozinho
    medindo quanto a mana caiu na 1ª vez). Soltou e a mana não caiu = não tinha mana: não fica tentando,
    espera a mana chegar no custo (sem custo conhecido, subir ~10% da barra). Poção e runa seguem normais.
    **Não saiu 2 vezes seguidas e mana não falta** (hotkey errada, magia não aprendida): avisa no registro e usa
    outro nível por ~10 s antes de tentar esse de novo. Sem outro nível para usar, continua tentando.
  - **Poção:** `cura_pocao_tecla` abaixo de `cura_pocao_pct`% (padrão 50).
  - **Runa:** `cura_runa_tecla` abaixo de `cura_runa_pct`% (padrão 35). No client, a hotkey da runa
    precisa estar como "usar em você mesmo".
  - **Poção de mana:** `cura_mana_tecla` abaixo de `cura_mana_pct`% de MANA (padrão 30). Só quando a
    vida não precisa de poção/runa naquela hora (vida vem primeiro). Não usa com o Magic Level ligado.
- Magia tem espera própria; poção, runa e poção de mana dividem a espera de item. Se poção e runa
  valem na hora, usa a de limite menor. Pode soltar magia e item na mesma olhada.
- **Emergência:** vida abaixo de `cura_emergencia_pct`% (padrão 40) = reação pela metade, e o
  Auto-ataque não looteia nem clica (mouse e foco livres) até a vida subir.
- **Vida 0%** (morreu ou algo cobre a barra): não aperta nada; bip depois de 3 s. Health sumido por
  10 s: bip e aviso no registro (a Cura está cega).
- Ligar a Cura com o Magic Level ligado avisa: ele gasta a mana até a reserva e a magia de cura pode
  falhar. Na caça, deixe o Magic Level desligado.
- Olha a vida ~6 vezes por segundo. Atraso antes de apertar e espera entre curas (~1,05–1,4 s) sorteados.
- A antiga cura do Cavebot (`cavebot_cura_tecla` e `cavebot_cura_pct`) passa sozinha para a **Magia**
  ao abrir o painel. Se ela era poção, troque de campo.
- Não liga junto com o Ciclo offline. O `--teste` mostra a vida e a mana lidas.
- Testes offline: `ferramentas\teste_cura.py` e `ferramentas\teste_melhorias.py` (este cobre as
  melhorias de 08/12 da Cura, do Auto-ataque e do Cavebot, inclusive o zoom com a rota de verdade).

## Anti-paralyze
Caixa **Cura**. Paralisado com a vida **acima** de `paralisia_vida_pct` (padrão 80%), aperta a hotkey do
`incuro` (`paralisia_tecla`, padrão Shift+F2) para tirar o paralyze. Com a
vida no limite ou abaixo, não aperta: a Cura tem prioridade (a magia de cura também tira o paralyze).
- Lê o ícone de paralyze na linha de ícones à direita do Inventory (onde aparece a fome).
  `recursos/paralisia_ref.png` saiu do `images/game/states/paralyzed.png` do `data.wad`.
- Divide o exhaust com as outras magias: a Cura passa na frente; ele passa na frente do resto.
- Não aperta com a Cura em emergência, pausado ou sem ler a vida. Apertou e o ícone ficou: tenta de
  novo depois de ~1 s; depois de 3 sem efeito avisa no registro (sem mana? hotkey?) e vai mais devagar.
- Hotkey com Shift traz o jogo para a frente por um instante a cada uso; uma tecla sem modificador evita.

## Mana shield e Utani hur
**Mana shield** (caixa Cura): mantém o escudo ligado; `shield_vida_pct` = só abaixo dessa vida. **Utani hur** (caixa
Ataque): mantém a velocidade; `haste_so_andando` = só andando. Os dois leem o ícone no Inventory, apertam a hotkey
do client (`shield_tecla`, `haste_tecla`) quando ele some e esperam a vez da Cura. Sem efeito em 3 apertos, avisam;
em 8, desligam. O ícone do mana shield veio dos arquivos do client e ainda não foi visto no jogo.
Teste: `ferramentas\teste_reforco.py`.

## Magia de área
**Em ordem** (caixa Ataque, *editar lista*, `area_lista`): cada linha tem tecla, número de bichos, distância
(0 = na tela toda), mana mínima, vida mínima e bichos (`todos` ou nomes). Vale a primeira linha, de cima para baixo,
que bate com tudo. `todos` tenta deixar players de fora pelo nome (precisa do bestiário, que fica só no PC), sem garantia:
perto de players, escreva os nomes dos bichos. Com distância, conta as barras de vida perto de você, sem conferir o nome. Com mana mínima e a mana
sem leitura, não solta. Lista vazia = usa a magia única dos ajustes abaixo.

Caixa **Ataque**. Solta a magia ou runa de área (ex.: **Great Fireball**) quando a Battlelist tem pelo
menos `area_qtd` bichos (padrão 3) chamados `area_nome` (padrão `minotaur guard`), apertando a hotkey
`area_tecla` do client. `-` = só mostra a contagem no cartão.
- Só conta o nome escrito: os nomes são lidos com o mesmo OCR do Auto-ataque (lido uma vez por
  desenho) e comparados com folga para letra errada ("minotaur gaurd" conta); "minotaur mage",
  "minotaur archer" e "minotaur" simples não contam. Nome ainda sendo lido e player com skull não contam.
- Só solta depois de 2 olhadas seguidas com a quantidade batendo, e espera `area_intervalo_min..max`
  s (padrão 2,0 a 2,6) entre uma e outra.
- Runa: crie no client o hotkey "usar no alvo" e ponha a tecla aqui. `area_exigir_alvo` = 1 (padrão)
  só solta com um bicho marcado (nome vermelho na Battlelist; a runa em alvo falha sem alvo). Magia
  que não precisa de alvo: ponha 0.
- `area_mana` > 0 (magia): só solta com essa mana (lida no painel Health); 0 = não confere (runa).
- Divide o exhaust com as outras magias (Cura e anti-paralyze passam na frente) e não solta com a
  Cura em emergência.
- A Battlelist mostra todos os bichos da tela, não só os que a área alcança: a contagem é "na tela".
- Teste offline: `ferramentas\teste_area.py`. O `--teste` mostra quantos bichos do nome foram lidos.

## Comida
A hora de comer é sorteada a cada refeição: um número entre 0 e `comida_min`. Se sair 3, come quando
o Fed ficar abaixo de 3m. Se sair 0, deixa o Fed acabar e fica com fome entre `comida_fome_min` e
`comida_fome_max` segundos antes de comer. Na hora de comer:
0. **Dragon Ham primeiro** (~35 min de Fed): se tiver na mochila (em qualquer slot visível), come ele antes de
   qualquer outra comida e não conjura. Come 1 por vez (sem rajada) para não gastar o monte. Precisa do
   desenho em `recursos/comidas/dragon_ham.png`: com o jogo aberto, `python ferramentas\salvar_dragon_ham.py`
   (lista os slots) e depois `... salvar_dragon_ham.py N`. Sem o arquivo, o painel avisa e segue como antes.
1. olha o 1º slot da **Backpack**; se for comida conhecida, clica com o botão direito (o cursor volta);
2. se não tem comida, aperta **F6** (`tecla_comida`, `increo nutri`) e repete;
3. para quando o Fed chega em `comida_alvo` (padrão 18m; regular food vai até 20m).

Comida em monte (tomate vem 5): lembra o que estava no slot antes do F6 e come tudo que for diferente,
mesmo com o desenho mudando (cada desenho novo é guardado em `recursos/comidas/`). Se guardar algo
errado, apague o arquivo. O monte é comido em sequência rápida (~0,1–0,3 s entre cliques, sem a pausa
normal); para quando acaba ou quando o clique não come mais nada (cheio).
- A Backpack precisa estar aberta na tela.
- Travas contra F6 sem fim (15/12): só conjura se a mana lida for ≥ 20 + `comida_reserva` (padrão 100, sobra para
  flash/cura); no máximo 15 F6 por hora e 80 por vez que liga; não conjura se já há comida (inclusive as postas
  de lado) ou se não há slot livre; 3x F6 sem comida → pausa de 30 s, depois 60, 120... (até 15 min) e, depois de
  5 pausas seguidas sem conseguir comer, **desliga com aviso** (e para o Cavebot e o Kite, que não devem seguir
  caçando sem comida). Enquanto o clique não come, não aprende desenho novo. No 1º clique sem efeito guarda a
  tela em `logs/diagnostico/comida_sem_efeito_*.png`.
- 3 cliques sem o timer subir → se ainda tem Fed, considera "cheio"; se está com fome, entra na pausa acima.
- Dragon Ham: o desenho de uma pilha cheia não casa com pilha pequena. Salve um por tamanho:
  `salvar_dragon_ham.py N 2` grava `dragon_ham_2.png` (o prefixo `dragon_ham*` vale para todos).

## Magic Level
Treina magic level gastando mana. A cada rodada sorteia um valor entre `magia_gatilho_min` e
`magia_gatilho_max` (padrão 300–545); quando a mana chega nele, gasta até não sobrar mana para
nenhuma magia. Assim cada rodada gasta uma quantidade diferente.
- Até 3 magias (`magiaN_tecla` + `magiaN_mana`); tecla `-` desliga. A cada vez sorteia uma das que a
  mana atual paga, quase sempre diferente da anterior.
- A mana é lida pela barra roxa do painel **Health** (precisa estar aberto): % da barra × `mana_total`.
  A mana máxima (`mana_total`) é conferida sozinha: ao ligar e a cada 10 min ele lê o texto
  "228 / 710" da barra com o OCR do Windows e, se o level subiu, atualiza o config. Erro de ~3 de
  mana por pixel. Enquanto espera, o cartão mostra quanto falta ("gasta em 400 (~5 min)").
- Rápido de propósito: reage em 0,02–0,10 s e solta a próxima magia entre `magia_intervalo_min` e
  `magia_intervalo_max` (padrão 1,02–1,25 s; o exhaust do jogo é ~1 s), sem a pausa extra do ritmo.
- 3 magias seguidas sem a mana cair → desliga e dá bip (hotkey errada, exhaust, magia premium...).
- Sempre deixa `magia_reserva` de mana sobrando (padrão 70), para a Spear (F7) e a Comida (F6).

## Conjurar até o cap
Aba Treino. Aperta a magia de conjurar flecha (`conjurar_tecla`, padrão `f11`, `#s increo amu amplio mortem`) sempre que a mana
dá e para sozinha quando a capacidade acaba. Não liga junto com o Magic Level (os dois gastam mana).
- Mana: a mesma barra do painel **Health** do Magic Level (a mana máxima é conferida ao ligar). Só
  aperta com mana ≥ `conjurar_mana` (custo, padrão 80) + `conjurar_reserva` (padrão 70); senão espera.
- Rodadas: a cada rodada sorteia uma % da mana máxima entre `conjurar_gatilho_min` e
  `conjurar_gatilho_max` (padrão 20–100%), espera a mana chegar nela e conjura até a mana não dar
  mais. Assim às vezes conjura com pouca mana e às vezes deixa encher.
- Cap: lê a linha "Capacity: 1120" abaixo da barra de % com o OCR do Windows (~0,4 s), a cada magia.
- Para (registro + bip) quando a cap fica abaixo de `conjurar_cap_min` (padrão 30; lida 2x para
  confirmar) ou quando a mana cai 2x seguidas sem a cap cair (sem cap/espaço: a munição iria pro chão).
- Entre uma magia e outra: `conjurar_intervalo_min`–`conjurar_intervalo_max` (padrão 1,05–1,4 s).
- Combinação de teclas (shift+f1) traz o jogo para a frente por uma fração de segundo a cada magia
  (o jogo só aceita combinação em foco). Uma tecla simples (F1–F12) vai em segundo plano.
- `max_tentativas` magias seguidas sem a mana nem a cap caírem → desliga e dá bip.
- **Quando a cap acabar, ligar o Magic Level** (`conjurar_depois_magia`, padrão ligado): ao parar pela
  cap (as duas paradas acima), o Conjurar desliga e liga o Magic Level sozinho, com as magias e a
  reserva do cartão dele. Assim dá para deixar treinando fora de casa: conjura flecha até não caber
  mais e depois segue gastando mana em magia. Parada por erro (hotkey, OCR) não liga nada.
- Teste: `ferramentas\teste_conjurar.py` (com `capacidade_exemplo.png` para o OCR).

## Reconectar
Se o personagem cair, volta sozinho (caixa Ferramentas). Só vigia depois de ver o Inventory com a função
ligada. Sumiu o Inventory por `reconectar_espera_min..max` s (padrão 8–20), clica na ordem o OK do aviso
de desconexão (opcional), o CLOSE do "Latest news", **Login** e **Enter**. Conta e senha ficam no client
(Remember Me): a função **nunca digita nem guarda senha**.
- Não entrou: espera cada vez mais (~1–2, 3–5, 7–10, 15–20, 20–25 min) e na última desliga e dá bip, com
  print em `logs/reconectar_falhou_<data_hora>.png`.
- Mais de `reconectar_max_hora` reconexões em 1 h (padrão 6): desliga e dá bip (kick, ban, conta em uso).
- `reconectar_abrir_client` (desligado): se o client fechar/travar, abre `offline_exe` de novo.
- `reconectar_parar_andar` (ligado): ao voltar, desliga Cavebot e Kite e dá bip, para você conferir a posição.
- Sair de propósito pelo Logout também parece queda: desligue a função antes. Não liga junto com o Ciclo offline.
- Aviso de desconexão: se quiser que ela clique o OK, salve o botão recortado em `recursos/login/desconectado_ok.png`.
- Teste: `ferramentas\teste_reconectar.py`; o `--teste` mostra o que ela vê na tela agora.

## Anti-idle, anel e amuleto
- **Anti-idle:** parado entre `idle_min` e `idle_max` minutos (6 a 11), vira o personagem com Ctrl+seta. Se você ou
  outra função andou, a conta recomeça. Ainda não confirmado no jogo.
- **Anel e amuleto:** lugar vazio no Inventory = aperta a hotkey do client que equipa (`equipar_anel_tecla`,
  `equipar_amuleto_tecla`). 3 tentativas sem equipar = avisa e cuida só do outro;
  acabaram os dois, para. O lugar do amuleto vazio ainda não foi visto no jogo.

## Vigia
Fica de olho no helper e no personagem e resolve sozinho o que der para ele voltar a treinar (caixa Ferramentas).
**Não manda nada para o celular nem para a internet**: os avisos são só o registro do painel e um bip no PC.
Ele **nunca aperta tecla nem clica**, nunca fecha o jogo; só religa/reinicia funções do próprio painel.
Fica fora dos perfis (Treino, Hunt...): trocar de perfil não liga nem desliga o Vigia. Ligue uma vez (ele
volta sozinho ao abrir o painel, como as outras).
- **Comida** (`vigia_comida`): fome/Fed zerado por `vigia_fome_s` (padrão 300 s). Se a Comida caiu por erro
  inesperado, religa (1x a cada 15 min); se nunca foi ligada, liga. Se ela parou por uma trava dela (limite de
  segurança, sem comida, tentativas seguidas), **não fura a trava**: registra "confira a Backpack e a mana" e dá bip.
- **Treino** (`vigia_treino`): função de treino ligada e parada por `vigia_treino_min` (padrão 10 min): Spear com
  as mesmas cargas, Magic Level/Conjurar com a mana cheia (97%+) sem gastar, Auto-ataque/Cavebot com a exp
  parada (precisa do painel Skills aberto). Spear, Magic Level, Conjurar e Auto-ataque são reiniciados (no máximo
  1 vez a cada 30 min); o Cavebot só avisa. Função de treino que caiu por erro inesperado é religada.
- **Queda** (`vigia_queda`): client fechado ou Inventory sumido por `vigia_queda_s` (padrão 30 s); registra se
  viu a tela de login. Com `vigia_manter_reconectar` liga o Reconectar assim que vê o personagem dentro do jogo
  (se o Ciclo offline está desligado). Quem reconecta é o Reconectar; o Vigia só registra "voltei". Se o
  Reconectar desistiu ou está desligado, registra "preciso de você" e dá bip. Client travado (janela sem
  imagem ou que o Windows diz que não responde): só registra.
- **Travamento** (`vigia_travado`): função ligada sem sinal de vida por `vigia_travado_s` (padrão 120 s) fora da
  pausa: desliga, espera até 10 s a thread morrer e religa (se não morrer, **não religa**, para não ter duas
  cópias, e dá bip). Função que caiu por erro inesperado e estava ligada é religada. Cavebot, Kite, Gravar rota
  e Ciclo offline **nunca** são religados sozinhos. O painel (a janela) travado é detectado por um "ping" que
  o painel tem de tirar da fila; sem o vigia_externo só registra e dá bip.
- **Limites anti-loop**: `vigia_max_correcoes_hora` (4) no total e 2 por função por hora; tempo mínimo entre
  duas correções da mesma função; o mesmo aviso só se repete depois de 30 min e o bip, 1 por tipo de caso a
  cada 10 min (e só 1 bip por parada: depois dele, só o registro espaçado). Só religa/reinicia função que ele já viu
  ligada. `vigia_corrigir` desligado: só avisa. Nada acontece durante a pausa; ao voltar dela as contagens
  recomeçam. Com o Ciclo offline ligado (jogo fechado de propósito) ele não vigia comida/treino/queda.
- **Reabrir o painel** (Fase 2, `vigia_reabrir_painel`, desligado): o Vigia grava `logs\vigia_batimento.json` a
  cada passo e guarda em `painel_ligadas` o que está ligado. O `vigia_externo.py` (outro processo, rode
  `python vigia_externo.py` ou agende no Windows) reabre `pythonw painel.py` se o painel sumiu sem ser fechado
  pelo X, parou de dar sinal (90 s) ou a janela não responde por `vigia_travado_s`. No máximo 3 reaberturas por
  hora; só mata processo que tenha `painel.py` na linha de comando; se você desligar o Vigia no painel, ele não
  age. Só age depois de ver a mesma situação em duas olhadas separadas por 30 s, ignora o que viu logo depois
  de o PC dormir e não abre se o painel ainda segura o mutex dele. `--uma-vez` olha uma vez (sem a confirmação)
  e sai; `--simular` só diz o que faria. Religar o painel usa o `painel_ligadas` do config (o religar-ao-abrir
  do painel).
- Teste: `ferramentas\teste_vigia.py`; o `--teste` mostra o que ele lê da tela agora (sem agir).
- Só dá para conferir no jogo: as leituras reais (Fed, mana, exp, tela de login), o Reconectar religado numa
  queda de verdade e o reinício de uma função travada.

## Ciclo offline
No Training Zone o personagem continua treinando com o jogo fechado, mas a spear acaba (1500 cargas,
1 por segundo, ~25 min). Esta função cuida disso:
1. **Jogo aberto por você:** só acompanha as cargas da mão. Quando você fechar o jogo, ela marca o
   próximo login = hora da última leitura + cargas × `offline_seg_carga` + um atraso sorteado entre
   `offline_margem_min` e `offline_margem_max` segundos.
2. **Na hora:** abre `offline_exe`, fecha o "Latest news" se aparecer, clica **Login** (conta e senha
   salvas no client com Remember Me; a função nunca digita senha) e **Enter** no personagem.
3. Dentro do jogo, primeiro confere o título **Training Zone** no alto do mapa. Se não aparecer
   (acabou o tempo da zona, foi parar em outro lugar), sai pelo **LOGOUT** do aviso de fechar
   (se não sair, usa FORCE EXIT), desliga a função e dá bip. Antes guarda um print em
   `logs/zona_falhou_<data_hora>.png` para entender o que aconteceu.
   Também lê o tempo do aviso ("You can train here for 7h 14m.") com o OCR do próprio Windows.
   Com menos de `offline_zona_min` minutos (padrão 30), termina esse login normalmente (spear e
   ataque, pra aproveitar o que sobra), fecha o jogo, **não marca outro login**, desliga e dá bip.
   Se não der pra ler o tempo, avisa no registro e segue.
   Depois ataca o **Dummy Target** clicando nele na Battlelist (confere o nome vermelho);
   **troca a spear em todo login**, tenha ela quantas cargas tiver: puxa a da mochila com mais
   cargas, ou aperta F7 (`tecla`) se não tiver nenhuma melhor. Assim o próximo login fica sempre
   ~25 min depois. Só não troca se a da mão já tem 1450+ (já é nova). A spear que saiu da mão vai
   para a mochila e é usada quando for a melhor que sobrar. Confere o ataque de novo.
4. Marca o próximo login pelas cargas da spear nova e fecha o jogo (X da janela + **FORCE EXIT**;
   se não fechar, encerra o processo).
- A hora do próximo login fica em `offline_proximo` no config: fechar e abrir o painel não perde.
  Ligando a função sem hora marcada (ou com a hora já passada), ela entra em alguns segundos.
- Não entrou (client não abriu, server save, travou no login...): guarda um print em
  `logs/entrar_falhou_<data_hora>.png`, fecha e tenta de novo, esperando cada vez mais
  (~1,5–3 min, ~4–6 min, ~9–12 min); na 4ª falha seguida desliga e dá bip.
  Ficam no máximo 30 prints em `logs/` (os mais velhos são apagados). Sem conseguir pôr spear na mão → fecha o jogo, desliga e dá bip.
- Precisa: Inventory, Backpack (com as spears) e Battlelist abertos no layout salvo do client, e o
  Dummy Target visível na Battlelist (com muitos jogadores ele pode ficar fora da lista visível).
- **Ethereal Spear** e **Ciclo offline** não ligam juntas (as duas mexem na mão): o painel recusa e avisa no registro.
- Com o jogo fechado a spear gasta ~1 carga a cada 2 s (`offline_seg_carga` = 2,0), então dura ~50 min.
- No login só puxa da mochila spear com `offline_puxar_min` cargas ou mais (padrão 1400); senão aperta F7.
  Assim spears meio gastas não fazem o próximo login vir em poucos minutos.
- Imagens em `recursos/login/` (tiradas com o client maximizado em 1920x1009).

## Organização
```
auxiliador/
  painel.py             entrada (abre o painel, --teste ou --verificar)
  abrir_painel.bat      testar_leitura.bat      testar_tudo.bat (todos os testes)
  requirements.txt      pacotes do Python (opencv-python, numpy, keyboard)
  config.json           configuração (criado/completado sozinho; inválido volta ao padrão)
  app/
    config.py           valores padrão, faixas, validação, gravação segura
    tela.py             janela do jogo (achar, capturar mesmo coberta), busca de imagem com cache
    entrada.py          teclas/cliques no jogo sem foco, com tempos e posições sorteados
    ocr.py              separação de glifos para ler números
    verificar.py        conferência sem o jogo (--verificar)
    funcoes/
      base.py           classe Funcao (thread, pausa, erros, contadores, avisos ao ligar) e relógio de magias
      alvos.py          leitor único dos nomes da Battlelist (OCR 1x por nome) e escolha do alvo
      alarme.py         Alarme de GM e PK (skulls na tela e na Battlelist, nomes de GM)
      spear.py          leitura + função Ethereal Spear
      flecha.py         leitura do slot de munição + função Repor flecha
      pele.py           mapa, brilho do corpo fresco, barra de vida + função Tirar pele
      loot.py           Aviso de loot raro (linha Loot of colorida no chat, som de moeda)
      ataque.py         Battlelist, contorno do alvo + função Auto-ataque (ataca, looteia, conta)
      placar.py         Placar da caçada (exp/h pelo painel Skills, kills/h, tempo da task)
      kite.py           Kite: passo para trás quando o alvo chega perto (lista de bichos, distância)
      cavebot.py        minimapa + funções Gravar rota e Cavebot (só rota e andar)
      cura.py           leitura da vida + função Cura (magia, poção, runa)
      comida.py         leitura + função Comida
      magia.py          leitura da barra de mana + função Magic Level
      offline.py        Ciclo offline (abre o client, entra, troca a spear, fecha)
    ocr_windows.py      OCR do Windows: um PowerShell aberto (ocr_servidor.ps1) atende todas as leituras
    som.py              grava e toca os .wav (moeda do loot, sirene do alarme)
      __init__.py       lista FUNCOES (o painel monta um cartão por item)
    ui/                 painel: minimal.py (a tela), janela.py (lógica do painel), componentes.py (peças),
                        editores.py (janelas de ajustes), widgets.py (escala, cores)
  recursos/             imagens de referência, modelos de dígitos, comidas/, login/
  logs/                 painel.log e prints de falha do Ciclo offline
  ferramentas/          scripts de diagnóstico (só leem, não clicam); rodar de dentro de auxiliador\
                        (gravar_tela.py grava a tela do jogo; atalho gravar_tela.bat)
```
Fora desta pasta, só no PC (não vão para o GitHub): `../docs/` (base de conhecimento),
`../backups/AAAA-MM-DD_assunto/` (todo backup vai para lá) e `../HISTORICO.md`.

### Função nova
1. Criar `app/funcoes/minha.py` com uma classe filha de `Funcao` (`chave`, `nome`, `descricao`,
   `ajustes` (frases), `preparar()`, `passo()` devolvendo os segundos até a próxima rodada). Use
   `self.capturar()`, `self.apertar("chave_da_tecla")`, `self.clicar_direito(x, y)`,
   `self.esperar(s)`, `self.status(...)`, `self.log(...)`,
   `self.somar("contador")` e `raise Parada("motivo")` para desligar com aviso
   (`Parada("meta cumprida", "ok")` para um fim normal, em verde). Magia: `self.apertar_magia(...)`
   (respeita o exhaust das outras funções). `conferir_valores()` devolve avisos de valores que se
   contradizem; `avisos_junto = (("chave", "texto"),)` avisa de outra função ligada junto;
   `encerrar()` arruma o que ficou pela metade quando a função para.
   Tecla global de ligar/desligar: `tecla_liga = "chave_do_config"` (o painel registra sozinho).
   Olhar outra função: `self.outra("chave")` (ex.: o Cavebot pergunta `ocupado()` ao Auto-ataque).
2. Pôr as chaves novas em `ESQUEMA` (`app/config.py`).
3. Adicionar a classe em `FUNCOES` (`app/funcoes/__init__.py`).
4. Se usar imagem nova, pôr o nome na lista de `app/verificar.py`.

## Limitações
- Imagens de referência e dígitos foram tirados a 1920x1080, umas com escala 132% (login, spear) e
  outras com 100%. Mudou resolução ou escala do Windows, elas precisam ser refeitas: `python painel.py
  --verificar` com o jogo aberto diz quais só batem em outro tamanho. As áreas de busca já são
  proporcionais à janela.
- Com o jogo minimizado não dá pra ler nada: as funções ficam esperando.
- Backups das versões anteriores: `../backups/` (só no PC).
