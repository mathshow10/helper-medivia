---
name: verify
description: Confere uma mudança no Auxiliador rodando os testes e a leitura de tela de verdade. Use antes de todo PR que muda o que o painel lê, decide ou mostra. Não precisa para mudança só de texto ou documentação.
---

Rode tudo de dentro de `auxiliador/`.

1. **Testes:** `python ferramentas/rodar_testes.py`. Não precisa do jogo e não aperta nada. Se a mudança não tem teste,
   crie um `ferramentas/teste_*.py` que falhe sem ela.
2. **Conferência:** `python painel.py --verificar`. Confere pacotes, imagens de referência, configuração e OCR.
3. **Leitura de verdade, só com o jogo aberto:** `python painel.py --teste`. Lê a tela uma vez, sem apertar nada.
   Compare o que ele leu com o que está na tela, principalmente vida, mana e a parte que mudou.
4. **Painel:** se a mudança mexe na janela, abra o painel com todas as funções desligadas e olhe a caixa que mudou no
   modo completo e no compacto. Se já houver um painel aberto, não feche: peça antes.
5. **Tente quebrar:** janela do jogo coberta ou minimizada, imagem de referência faltando, valor inválido no ajuste, a
   mesma função ligada e desligada duas vezes.
6. **Conte o resultado:** o que rodou, o que apareceu e o que só dá para confirmar jogando.

Não ligue função que aperta tecla ou clica no jogo para testar: isso é com o dono do projeto. Não edite o `config.json`.
Em Linux, os testes não rodam: abra o PR e use o resultado do GitHub Actions, que roda no Windows.
