"""Perfis: grupos de funções que ligam juntas com um clique (ex.: Treino, Hunt).

Cada perfil é {"nome": "Hunt", "funcoes": ["ataque", "cura", ...]} (chaves das funções) e a lista
inteira fica no config.json em `perfis`. Escolher um perfil liga as funções dele e desliga todas as
outras; escolher de novo o perfil que já está valendo desliga as dele.

Sem perfis salvos (ou com a lista vazia/estragada), valem os padrões abaixo, tirados das abas:
- Treino: as funções da aba Treino que combinam entre si (Ethereal Spear e Magic Level) + Comida.
  Ficam de fora o Ciclo offline (fecha o jogo e briga com a Spear) e o Conjurar (briga com o
  Magic Level pela mana).
- Hunt: as das abas Caçada, Ataque e Cura + Comida, menos Cavebot, Gravar rota e Kite (andam
  sozinhos e precisam de rota/ajuste antes).
O usuário muda tudo isso no painel (⚙ ao lado dos perfis).

Este módulo não sabe nada de tela: o painel (app/ui) chama `aplicar` e mostra o resultado.
"""

FORA_DO_PADRAO = {
    "treino": {"offline", "conjurar"},
    "hunt": {"cavebot", "rota_gravar", "kite", "haste", "shield"},  # as duas últimas precisam de tecla
}
ABAS_DO_PADRAO = {"treino": ("treino",), "hunt": ("cacada", "ataque", "cura")}
# Funções que nenhum perfil liga nem desliga (o Vigia fica ligado por cima de qualquer perfil)
SEMPRE = {"vigia", "avisos"}
NOME_MAX = 20
PERFIS_MAX = 12


def padroes(funcoes, aba_de):
    """Perfis iniciais a partir das abas. `funcoes`: objetos com .chave; `aba_de(f)` -> aba."""
    perfis = []
    for chave, nome in (("treino", "Treino"), ("hunt", "Hunt")):
        lista = [f.chave for f in funcoes
                 if aba_de(f) in ABAS_DO_PADRAO[chave] and f.chave not in FORA_DO_PADRAO[chave]
                 and f.chave not in SEMPRE]
        if any(f.chave == "comida" for f in funcoes):
            lista.append("comida")
        perfis.append({"nome": nome, "funcoes": lista})
    return perfis


def limpar_nome(nome):
    return " ".join(str(nome or "").split())[:NOME_MAX]


def normalizar(perfis, chaves_validas):
    """Lista válida de perfis: nomes sem repetir (sem ligar p/ maiúsculas), só chaves conhecidas,
    sem chave repetida, na ordem das funções do painel. Devolve None se não sobrar nada usável."""
    if not isinstance(perfis, list):
        return None
    ordem = {c: i for i, c in enumerate(chaves_validas)}
    saida, vistos = [], set()
    for p in perfis:
        if not isinstance(p, dict):
            continue
        nome = limpar_nome(p.get("nome"))
        if not nome or nome.lower() in vistos:
            continue
        fns = p.get("funcoes")
        fns = fns if isinstance(fns, (list, tuple)) else []
        fns = sorted({c for c in fns if c in ordem}, key=ordem.get)
        vistos.add(nome.lower())
        saida.append({"nome": nome, "funcoes": fns})
        if len(saida) >= PERFIS_MAX:
            break
    return saida or None


def carregar(cfg, funcoes, aba_de):
    """Perfis do config (ou os padrões, gravados no config na 1ª vez)."""
    chaves = [f.chave for f in funcoes]
    perfis = normalizar(cfg.get("perfis"), chaves)
    if perfis is None:
        perfis = normalizar(padroes(funcoes, aba_de), chaves) or []
        cfg.definir("perfis", perfis)
    return perfis


def achar(perfis, nome):
    nome = limpar_nome(nome).lower()
    return next((p for p in perfis if p["nome"].lower() == nome), None)


def valendo(perfis, ligadas):
    """Nome do perfil cujas funções são exatamente as que estão ligadas agora (ou None)."""
    ligadas = set(ligadas) - SEMPRE
    if not ligadas:
        return None
    return next((p["nome"] for p in perfis if p["funcoes"] and set(p["funcoes"]) == ligadas), None)


def plano(perfil, funcoes):
    """O que fazer ao escolher `perfil`: (ligar, desligar, puladas).
    - desligar: funções ligadas que não são do perfil (o Vigia, em SEMPRE, nunca entra);
    - ligar: funções do perfil ainda desligadas, na ordem do painel;
    - puladas: [(função, a outra do perfil com que ela briga)]: a primeira da lista fica, a que
      briga com ela não liga (ex.: Magic Level e Conjurar no mesmo perfil).
    Se o perfil inteiro já está ligado (e só ele), o plano é desligar as dele (escolher de novo
    = desligar)."""
    quer = set(perfil["funcoes"]) - SEMPRE
    ligadas = {f.chave for f in funcoes if f.ligada} - SEMPRE
    if quer and ligadas == quer:
        return [], [f for f in funcoes if f.ligada and f.chave not in SEMPRE], []
    desligar = [f for f in funcoes if f.ligada and f.chave not in quer and f.chave not in SEMPRE]
    ficam = []  # do perfil, na ordem do painel, sem as que brigam com uma anterior
    puladas = []
    for f in funcoes:
        if f.chave not in quer:
            continue
        briga = next((g for g in ficam if g.chave in f.conflitos or f.chave in g.conflitos), None)
        if briga is not None:
            puladas.append((f, briga))
            continue
        ficam.append(f)
    ligar = [f for f in ficam if not f.ligada]
    return ligar, desligar, puladas


def resumo(nome, ligar, desligar, puladas):
    """Frase para o registro do painel."""
    partes = []
    if ligar:
        partes.append("liguei " + ", ".join(f.nome for f in ligar))
    if desligar:
        partes.append("desliguei " + ", ".join(f.nome for f in desligar))
    if puladas:
        partes.append("não liguei " + ", ".join(f"{f.nome} (briga com {g.nome})" for f, g in puladas))
    return f"perfil {nome}: " + ("; ".join(partes) if partes else "já estava tudo certo")
