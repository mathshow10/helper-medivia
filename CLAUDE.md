# Auxiliador (helper do Medivia)

Painel para Windows, em Python e tkinter, que lê a imagem da janela do jogo (OpenCV e OCR do Windows) e cuida das partes
repetitivas: cura, comida, ataque, treino. Código, comentários, commits e textos do painel em português do Brasil.

## Onde está cada coisa
- `auxiliador/painel.py`: entrada. `app/funcoes/`: uma classe por função, filha de `Funcao` (`base.py`), cada uma numa thread.
- `app/config.py`: toda chave do config fica no `ESQUEMA`. `app/ui/`: a janela. `recursos/`: imagens de referência.
- `auxiliador/README.md` explica cada função e como criar uma nova: atualize junto com o código.
- `docs/PRINCIPIOS.md` diz como decidir.

## Como testar
De dentro de `auxiliador/`:
- `python ferramentas/rodar_testes.py`: roda tudo, sem o jogo e sem apertar tecla. Com um nome (`cura`), roda só aqueles.
- `python ferramentas/rodar_testes.py --ao-vivo`: inclui o teste que lê a tela do jogo aberto.
- Teste novo é um `ferramentas/teste_<assunto>.py` que imprime `OK`/`FALHA` e sai com código 1 se falhar. Use um config
  temporário, nunca o `config.json`.

## Regras do código
- Tudo que aperta tecla ou clica tem limite de tentativas e confere na tela se funcionou. Leitura duvidosa não vira ação.
- Magia passa pelo relógio comum (`self.relogio`) e pela `PRIORIDADE_MAGIA`. A cura vem primeiro.
- Erro nunca some em silêncio: vai para o registro.
- Mudou o `ESQUEMA`: rode `python ferramentas/gerar_config_exemplo.py`. Chave renomeada entra em `RENOMEADAS`.
- Arquivos em UTF-8 com LF; só `.bat` e `.cmd` em CRLF.

## Nunca
- Apertar tecla, clicar, mexer no mouse ou no foco da janela para testar. Quem testa no jogo é o dono do projeto.
- Fechar o painel ou o jogo. Código novo só vale quando o painel for reaberto: avise no fim.
- Mudar valores do `config.json` ou apagar arquivo do dono. Mudança que não é sua: pergunte antes de sobrescrever.
- Subir `config.json`, rota gravada, registros, nome de personagem ou nick. O repositório é público, e o `.gitignore` é a
  lista do que pode subir: arquivo público novo precisa entrar nela.

## Git
- Toda mudança vai num branch, com PR, e só entra na `main` quando o dono aprovar. Nunca junte um PR por conta própria.
- Antes de cada PR: use a skill `verify`, rode `/code-review medium` e leia o diff inteiro procurando dado pessoal.
- Commit e PR, inclusive a descrição, sem coautoria nem assinatura do Claude. Branch e título de PR dizem o que mudou, sem "claude".
- O autor do commit é sempre o dono do repositório. Antes do primeiro commit, confira `git config user.name` e `user.email`. O e-mail
  é sempre o que termina em `@users.noreply.github.com`: se faltar (comum em sessão na nuvem), procure-o com
  `git log --no-merges --format="%an <%ae>"`. Nunca use outro e-mail dele.
