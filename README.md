# Auxiliador

[![Testes](https://github.com/mathshow10/helper-medivia/actions/workflows/testes.yml/badge.svg)](https://github.com/mathshow10/helper-medivia/actions/workflows/testes.yml)

Painel para Windows que lê a tela do Medivia, um MMORPG 2D, e cuida das partes repetitivas do jogo: curar, comer,
repor flecha, treinar, avisar quando cai um item raro. Ele trabalha só com a imagem da janela: não lê a memória do
jogo e não altera nenhum arquivo dele.

<p align="center">
  <img src="docs/imagens/painel-cacada.png" width="390" alt="Painel na aba Caçada, com cartões de funções ligadas e desligadas e o status de cada uma">
  <img src="docs/imagens/painel-ajustes.png" width="390" alt="Ajustes da função Cura, com teclas e limites de vida e mana">
</p>
<p align="center"><sub>Telas da versão anterior, ainda em abas, com dados de exemplo.</sub></p>

**[Testar a leitura de tela no navegador](https://mathshow10.github.io/portifolio-pessoal/#projeto-auxiliador)**: as mesmas contas,
refeitas em JavaScript, em cima de um jogo inventado. Não precisa instalar nada.

## Como ele enxerga o jogo

![Recortes da tela ao lado do que o programa leu em cada um](docs/imagens/leitura.png)

Os valores em verde são a saída do programa para esses recortes. Os nomes dos outros jogadores foram trocados.

```mermaid
flowchart LR
  J[Janela do jogo] -->|captura| I[Imagem]
  I --> T["Busca de imagens<br/>(OpenCV)"]
  I --> B["Barras e cores<br/>(NumPy)"]
  I --> O["Texto<br/>(OCR do Windows)"]
  T --> F["Funções ligadas,<br/>uma thread para cada"]
  B --> F
  O --> F
  F --> E["Tecla, clique<br/>ou aviso sonoro"]
```

1. **Captura.** A imagem vem direto da janela (`PrintWindow`), então a leitura funciona mesmo com outra janela na frente.
2. **Achar.** A primeira busca olha a área mais provável, e as seguintes só em volta da última posição. Num quadro de
   1920 x 1009, no meu PC, procurar na tela inteira leva 65 ms; na área provável, 16 ms; em volta da última posição, 0,7 ms.
3. **Ler.** Barras de vida e mana saem da cor dos pixels. Números e nomes passam pelo OCR que já vem no Windows.
4. **Agir.** Tecla simples vai direto para a janela do jogo, sem tirar o foco do que você está fazendo. Só clique e
   combinação de teclas trazem o jogo para a frente, por um instante.

## Problemas que apareceram no caminho

- **O OCR trocava dígitos.** "396" virava "3%", e "3 990 666" virava "3 90 66". Hoje o mesmo recorte é preparado de
  quatro jeitos, e o número só vale quando sai igual em duas leituras ([ocr_windows.py](auxiliador/app/ocr_windows.py)).
- **Cada leitura de texto demorava de 1 a 2 segundos**, porque abria um PowerShell novo. Agora um processo só fica
  aberto e atende todas as funções.
- **Bicho quase morto sumia da lista.** A parte colorida da barra de vida desaparece no fim, e o programa achava que ele
  tinha morrido. Passou a valer só a borda preta da barra ([ataque.py](auxiliador/app/funcoes/ataque.py)).
- **Duas funções queriam soltar magia ao mesmo tempo.** O jogo aceita uma por segundo, mais ou menos. Um relógio único
  organiza a vez de cada função, e a cura passa na frente ([base.py](auxiliador/app/funcoes/base.py)).

## Funções

São 26, separadas em caixas numa janela só. Cada uma tem liga/desliga, ajustes próprios e status ao vivo.

| Grupo | Funções |
|---|---|
| Treino | Ethereal Spear, Magic Level, Conjurar até o cap, Ciclo offline |
| Caçada | Repor flecha, Tirar pele, Pele ao lootear, Loot do corpo, Aviso de loot raro, Alarme de GM e PK, Placar da caçada, Gravar rota, Cavebot |
| Cura | Cura (magia em três níveis, poção ou runa), Anti-paralyze, Mana shield |
| Ataque | Auto-ataque, Magia de área, Kite, Utani hur |
| Ferramentas | Comida, Reconectar, Anti-idle, Anel e amuleto, Alarmes, Vigia |

Também tem perfis (um clique liga um conjunto de funções), modo compacto, transparência e teclas globais. O
[README técnico](auxiliador/README.md) explica cada função e como criar uma nova.

<p align="center">
  <img src="docs/imagens/painel-compacto.png" width="215" alt="Modo compacto do painel, só com os interruptores">
</p>

## Como rodar

Precisa de Windows 10 ou 11 e Python 3.10 ou mais novo (eu uso o 3.15).

```bash
cd auxiliador
python -m pip install -r requirements.txt
python painel.py --verificar
python painel.py
```

O `--verificar` confere pacotes, imagens de referência, configuração e OCR sem precisar do jogo aberto. Na primeira
vez, todas as funções começam desligadas.

As imagens de referência foram tiradas em 1920 x 1080. Em outra resolução ou escala do Windows, parte delas precisa ser
refeita.

## Testes

```bash
cd auxiliador
python ferramentas/rodar_testes.py
```

São mais de 30 roteiros de teste. Eles usam recortes de tela salvos e um jogo de mentira, então não precisam do
Medivia e não apertam nada. O GitHub Actions roda todos a cada envio.

## Estrutura

```
auxiliador/
  painel.py              entrada do programa
  app/
    tela.py              janela do jogo, captura e busca de imagens
    entrada.py           teclas e cliques
    ocr_windows.py       leitura de texto com o OCR do Windows
    funcoes/             uma classe por função, todas filhas de Funcao (base.py)
    ui/                  o painel, em Tkinter
  recursos/              imagens de referência
  ferramentas/           testes e diagnóstico
  config.exemplo.json    todos os ajustes com o valor padrão
```

A configuração pessoal, os registros e as gravações de tela ficam só no PC (veja o [.gitignore](.gitignore)).

## Aviso

Jogos online costumam proibir automação, e a conta pode ser punida. Este repositório existe para mostrar a parte
técnica; quem usar assume o risco. As imagens em `auxiliador/recursos/` e `auxiliador/ferramentas/` são recortes do jogo e
pertencem aos donos dele. O projeto não tem ligação com o Medivia.
