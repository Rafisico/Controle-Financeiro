"""Cálculos financeiros sobre a tabela de transações. Sem interface: fáceis de testar.

Movimentações entre contas nunca contam como entrada ou gasto; só afetam os saldos.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

import pandas as pd

from .importacao import chave_de
from .dominio import (ENTRADA, MESES, MESES_CURTOS, MOVIMENTACAO, SAIDA, TIPOS_SAIDA, formatar_brl, formatar_pct,
                      sem_acento, somar_meses)

SEM_CATEGORIA = "Sem categoria"
SEM_CLASSIFICACAO = "Sem classificação"


def do_mes(df: pd.DataFrame, ano: int, mes: int) -> pd.DataFrame:
    return df[(df["Ano"] == ano) & (df["_mes"] == mes)]


def _somar(df: pd.DataFrame, tipo: str) -> float:
    return round(float(df.loc[df["Tipo de Transacao"] == tipo, "Valor"].sum()), 2)


def meses_com_dados(df: pd.DataFrame) -> list[tuple[int, int]]:
    validos = df[df["_mes"] > 0]
    return sorted({(int(a), int(m)) for a, m in zip(validos["Ano"], validos["_mes"])})


def periodo_inicial(df: pd.DataFrame, hoje: date | None = None) -> tuple[int, int]:
    """Mês atual se houver lançamentos; senão o último mês com dados."""
    hoje = hoje or date.today()
    meses = meses_com_dados(df)
    if not meses or (hoje.year, hoje.month) in meses:
        return hoje.year, hoje.month
    anteriores = [m for m in meses if m <= (hoje.year, hoje.month)]
    return anteriores[-1] if anteriores else meses[-1]


def anos_com_dados(df: pd.DataFrame) -> list[int]:
    return sorted({a for a, _ in meses_com_dados(df)})


def resumo(df: pd.DataFrame, ano: int, mes: int) -> dict:
    atual = do_mes(df, ano, mes)
    entradas, saidas = _somar(atual, ENTRADA), _somar(atual, SAIDA)
    return {
        "entradas": entradas,
        "saidas": saidas,
        "resultado": round(entradas - saidas, 2),
        "comprometimento": (saidas / entradas * 100) if entradas else None,
        "lancamentos": len(atual),
    }


def variacao(atual: float, anterior: float) -> float | None:
    return (atual - anterior) / abs(anterior) * 100 if anterior else None


def serie_mensal(df: pd.DataFrame, ano: int, mes: int, quantidade: int = 12) -> list[dict]:
    """Os ``quantidade`` meses terminando em (ano, mes)."""
    somas = df[df["Tipo de Transacao"].isin([ENTRADA, SAIDA])].groupby(["Ano", "_mes", "Tipo de Transacao"])["Valor"].sum()
    serie = []
    for delta in range(-(quantidade - 1), 1):
        a, m = somar_meses(ano, mes, delta)
        entradas = float(somas.get((a, m, ENTRADA), 0.0))
        saidas = float(somas.get((a, m, SAIDA), 0.0))
        serie.append({"ano": a, "mes": m, "rotulo": MESES_CURTOS[m - 1], "entradas": round(entradas, 2),
                      "saidas": round(saidas, 2), "resultado": round(entradas - saidas, 2)})
    return serie


def serie_anual(df: pd.DataFrame, ano: int) -> list[dict]:
    return serie_mensal(df, ano, 12, 12)


def por_categoria(df: pd.DataFrame, ano: int, mes: int, tipo: str = SAIDA) -> list[dict]:
    atual = do_mes(df, ano, mes)
    anterior = do_mes(df, *somar_meses(ano, mes, -1))

    def somar(parte: pd.DataFrame) -> pd.Series:
        parte = parte[parte["Tipo de Transacao"] == tipo]
        return parte.assign(Categoria=parte["Categoria"].replace("", SEM_CATEGORIA)).groupby("Categoria")["Valor"].sum()

    grupos, previos = somar(atual), somar(anterior)
    total = float(grupos.sum())
    itens = [{"nome": nome, "valor": round(float(v), 2), "anterior": round(float(previos.get(nome, 0.0)), 2),
              "pct": float(v) / total * 100 if total else 0.0} for nome, v in grupos.items() if v > 0]
    return sorted(itens, key=lambda i: i["valor"], reverse=True)


def por_subcategoria(df: pd.DataFrame, categoria: str, ano: int, mes: int | None = None) -> list[dict]:
    """Abre uma categoria (gastos) nas suas subcategorias, no mês ou no ano."""
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & (df["Categoria"] == categoria)]
    if mes:
        parte = parte[parte["_mes"] == mes]
    grupos = parte.assign(s=parte["Subcategoria"].replace("", "Sem subcategoria")).groupby("s")["Valor"].sum()
    total = float(grupos.sum())
    itens = [{"nome": n, "valor": round(float(v), 2), "anterior": 0.0, "pct": float(v) / total * 100 if total else 0.0}
             for n, v in grupos.items() if v > 0]
    return sorted(itens, key=lambda i: i["valor"], reverse=True)


def categorias_com_subcategoria(df: pd.DataFrame, ano: int) -> list[str]:
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & (df["Subcategoria"] != "")]
    return sorted(set(parte["Categoria"]), key=str.casefold)


FIXAS = {"Casa", "INSS", "Empréstimos", "Seguro de vida"}
NEUTRAS = {"INSS"}  # gasto devolvido por estorno: não pesa na divisão do dinheiro


def aparar(serie: list[dict]) -> list[dict]:
    """Tira os meses sem lançamento das pontas: um mês que não aconteceu não é "gasto zero"."""
    ativos = [i for i, d in enumerate(serie) if d["entradas"] or d["saidas"]]
    return serie[ativos[0]:ativos[-1] + 1] if ativos else []


def ordem_categorias(df: pd.DataFrame) -> list[str]:
    """Maiores gastos de todo o histórico: a cor de cada categoria não muda com o filtro."""
    parte = df[(df["Tipo de Transacao"] == SAIDA) & ~df["Categoria"].isin(NEUTRAS)]
    return list(parte.assign(c=parte["Categoria"].replace("", SEM_CATEGORIA)).groupby("c")["Valor"].sum().sort_values(ascending=False).index)


def pizza_categorias(df: pd.DataFrame, ano: int, mes: int | None = None, limite: int = 8) -> list[dict]:
    """Fatias da pizza: maiores categorias; o resto vira "Outras"."""
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & ~df["Categoria"].isin(NEUTRAS)]
    if mes:
        parte = parte[parte["_mes"] == mes]
    grupos = parte.assign(c=parte["Categoria"].replace("", SEM_CATEGORIA)).groupby("c")["Valor"].sum().sort_values(ascending=False)
    total = float(grupos.sum())
    if not total:
        return []
    itens = [{"nome": n, "valor": round(float(v), 2), "pct": float(v) / total * 100} for n, v in grupos.items()]
    if len(itens) > limite:
        resto = itens[limite - 1:]
        itens = itens[:limite - 1] + [{"nome": f"Outras ({len(resto)})", "valor": round(sum(i["valor"] for i in resto), 2), "pct": sum(i["pct"] for i in resto), "agregado": True, "qtd": len(resto)}]
    return itens


def mapa_categorias(df: pd.DataFrame, ano: int) -> list[dict]:
    """Categoria e subcategorias do ano, para o mapa de áreas."""
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & ~df["Categoria"].isin(NEUTRAS)]
    grupos = []
    for nome, g in parte.assign(c=parte["Categoria"].replace("", SEM_CATEGORIA)).groupby("c"):
        soma = g.assign(s=g["Subcategoria"].replace("", nome)).groupby("s")["Valor"].sum().sort_values(ascending=False)
        grupos.append({"nome": nome, "valor": round(float(soma.sum()), 2), "itens": [{"nome": s, "valor": round(float(v), 2)} for s, v in soma.items() if v > 0]})
    return sorted([g for g in grupos if g["valor"] > 0], key=lambda g: -g["valor"])


def perfil_mensal(df: pd.DataFrame, ano: int) -> list[dict]:
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA)]
    somas = parte.groupby(["_mes", "Tipo de Saída"])["Valor"].sum()
    saida = []
    for m in range(1, 13):
        partes = {t: round(float(somas.get((m, t), 0.0)), 2) for t in TIPOS_SAIDA}
        if any(partes.values()):
            saida.append({"ano": ano, "mes": m, "rotulo": MESES_CURTOS[m - 1], "partes": partes})
    return saida


def gastos_por_dia(df: pd.DataFrame, ano: int) -> dict:
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & df["_data"].notna()]
    return {d.date(): round(float(v), 2) for d, v in parte.groupby("_data")["Valor"].sum().items()}


def media_por_dia_semana(df: pd.DataFrame, ano: int) -> list[dict]:
    """Gasto médio por dia da semana, sem contas fixas, que distorcem o hábito."""
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & df["_data"].notna() & ~df["Categoria"].isin(FIXAS) & (df["Subcategoria"] != "Financiamento") & (df["Subcategoria"] != "IPVA")]
    if parte.empty:
        return []
    inicio, fim = parte["_data"].min().date(), parte["_data"].max().date()
    contagem = [0] * 7
    d = inicio
    while d <= fim:
        contagem[d.weekday()] += 1
        d = date.fromordinal(d.toordinal() + 1)
    somas = parte.groupby(parte["_data"].dt.weekday)["Valor"].sum()
    nomes = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    return [{"nome": nomes[i], "valor": round(float(somas.get(i, 0.0)) / contagem[i], 2) if contagem[i] else 0.0, "rotulo": "Média por dia"} for i in range(7)]


def ritmo_do_mes(df: pd.DataFrame, ano: int, mes: int, hoje: date | None = None) -> dict:
    """Gasto acumulado dia a dia no mês e no anterior."""
    hoje = hoje or date.today()

    def acumulado(a: int, m: int, ate: int) -> list[float]:
        parte = do_mes(df, a, m)
        parte = parte[parte["Tipo de Transacao"] == SAIDA]
        por_dia = parte.groupby(parte["_data"].dt.day)["Valor"].sum()
        saida, soma = [], 0.0
        for dia in range(1, ate + 1):
            soma += float(por_dia.get(dia, 0.0))
            saida.append(round(soma, 2))
        return saida

    dias = calendar.monthrange(ano, mes)[1]
    ate = hoje.day if (ano, mes) == (hoje.year, hoje.month) else dias
    a2, m2 = somar_meses(ano, mes, -1)
    return {"dias": dias, "atual": acumulado(ano, mes, ate), "anterior": acumulado(a2, m2, calendar.monthrange(a2, m2)[1]),
            "rotulos": (MESES[mes - 1], MESES[m2 - 1])}


def cascata_do_mes(df: pd.DataFrame, ano: int, mes: int, limite: int = 6) -> list[dict]:
    r = resumo(df, ano, mes)
    if not r["lancamentos"]:
        return []
    cats = por_categoria(df, ano, mes)
    passos = [{"nome": "Renda", "valor": r["entradas"], "tipo": "total"}]
    for c in cats[:limite]:
        passos.append({"nome": c["nome"], "valor": c["valor"], "tipo": "gasto"})
    resto = sum(c["valor"] for c in cats[limite:])
    if resto:
        passos.append({"nome": f"Outras ({len(cats) - limite})", "valor": round(resto, 2), "tipo": "gasto"})
    passos.append({"nome": "Sobra" if r["resultado"] >= 0 else "Falta", "valor": r["resultado"], "tipo": "total"})
    return passos


def top_estabelecimentos(df: pd.DataFrame, ano: int, quantidade: int = 12) -> list[dict]:
    """Onde o dinheiro mais vai, juntando variações do mesmo nome ("Raia352" e "RAIA2535")."""
    parte = df[(df["Ano"] == ano) & (df["Tipo de Transacao"] == SAIDA) & (df["Nome"] != "")]
    parte = parte[~parte["Categoria"].isin(FIXAS) & ~parte["Subcategoria"].isin(["Financiamento", "IPVA"])]
    limpo = parte["Nome"].str.replace(r"\s*(\(\d+/\d+\)|- Parcela \d+/\d+)\s*$", "", regex=True)
    parte = parte.assign(k=limpo.map(chave_de), Nome=limpo)
    total = float(parte["Valor"].sum()) or 1.0
    itens = []
    for k, g in parte.groupby("k"):
        itens.append({"nome": g["Nome"].mode().iloc[0], "valor": round(float(g["Valor"].sum()), 2), "anterior": 0.0, "pct": float(g["Valor"].sum()) / total * 100})
    return sorted(itens, key=lambda i: -i["valor"])[:quantidade]


def por_classificacao(df: pd.DataFrame, ano: int, mes: int) -> list[dict]:
    atual = do_mes(df, ano, mes)
    atual = atual[atual["Tipo de Transacao"] == SAIDA]
    grupos = atual.assign(c=atual["Tipo de Saída"].replace("", SEM_CLASSIFICACAO)).groupby("c")["Valor"].sum()
    total = float(grupos.sum())
    ordem = TIPOS_SAIDA + [c for c in grupos.index if c not in TIPOS_SAIDA]
    return [{"nome": c, "valor": round(float(grupos[c]), 2), "pct": float(grupos[c]) / total * 100}
            for c in ordem if c in grupos.index and grupos[c] > 0]


def maiores_gastos(df: pd.DataFrame, ano: int, mes: int, quantidade: int = 5) -> list[dict]:
    atual = do_mes(df, ano, mes)
    atual = atual[atual["Tipo de Transacao"] == SAIDA].nlargest(quantidade, "Valor")
    return [{"id": int(l["_id"]), "nome": l["Nome"] or "(sem descrição)", "categoria": l["Categoria"],
             "valor": float(l["Valor"]), "dia": int(l["Dia"])} for _, l in atual.iterrows()]


def saldos_por_banco(df: pd.DataFrame, iniciais: dict | None = None, bancos: list[str] | None = None) -> dict[str, float]:
    """Saldo = inicial + entradas + transferências recebidas − gastos − transferências enviadas."""
    iniciais = iniciais or {}
    creditos = df[df["Tipo de Transacao"].isin([ENTRADA, MOVIMENTACAO]) & (df["Entrada em"] != "")].groupby("Entrada em")["Valor"].sum()
    debitos = df[df["Tipo de Transacao"].isin([SAIDA, MOVIMENTACAO]) & (df["Saída de"] != "")].groupby("Saída de")["Valor"].sum()
    nomes = set(bancos or []) | set(creditos.index) | set(debitos.index) | set(iniciais)
    saldos = {n: round(float(iniciais.get(n, 0)) + float(creditos.get(n, 0)) - float(debitos.get(n, 0)), 2) for n in nomes}
    return dict(sorted(saldos.items(), key=lambda kv: kv[1], reverse=True))


def evolucao_saldo(df: pd.DataFrame, iniciais: dict | None = None) -> list[dict]:
    """Saldo total acumulado ao fim de cada mês, do primeiro ao último com dados."""
    meses = meses_com_dados(df)
    if not meses:
        return []
    acumulado = float(sum((iniciais or {}).values()))
    resultado_mes = df[df["Tipo de Transacao"].isin([ENTRADA, SAIDA])].groupby(["Ano", "_mes", "Tipo de Transacao"])["Valor"].sum()
    pontos, (ano, mes) = [], meses[0]
    while (ano, mes) <= meses[-1]:
        acumulado += float(resultado_mes.get((ano, mes, ENTRADA), 0)) - float(resultado_mes.get((ano, mes, SAIDA), 0))
        pontos.append({"ano": ano, "mes": mes, "rotulo": f"{MESES_CURTOS[mes - 1]}/{str(ano)[-2:]}", "valor": round(acumulado, 2)})
        ano, mes = somar_meses(ano, mes, 1)
    return pontos


def matriz_categorias(df: pd.DataFrame, ano: int) -> pd.DataFrame:
    """Gastos por categoria (linhas) e mês (colunas 1-12), mais gastas primeiro."""
    parte = df[(df["Ano"] == ano) & (df["_mes"] > 0) & (df["Tipo de Transacao"] == SAIDA)]
    parte = parte.assign(Categoria=parte["Categoria"].replace("", SEM_CATEGORIA))
    tabela = parte.pivot_table(index="Categoria", columns="_mes", values="Valor", aggfunc="sum", fill_value=0.0)
    tabela = tabela.reindex(columns=range(1, 13), fill_value=0.0)
    return tabela.loc[tabela.sum(axis=1).sort_values(ascending=False).index]


def status_orcamentos(df: pd.DataFrame, ano: int, mes: int, orcamentos: dict) -> list[dict]:
    gastos = {i["nome"]: i["valor"] for i in por_categoria(df, ano, mes)}
    itens = []
    for categoria, limite in orcamentos.items():
        gasto = gastos.get(categoria, 0.0)
        pct = gasto / limite * 100 if limite else 0.0
        nivel = "critico" if pct > 100 else "alerta" if pct >= 80 else "ok"
        itens.append({"categoria": categoria, "limite": float(limite), "gasto": gasto, "pct": pct,
                      "restante": round(float(limite) - gasto, 2), "nivel": nivel})
    return sorted(itens, key=lambda i: i["pct"], reverse=True)


def media_categoria(df: pd.DataFrame, categoria: str, ano: int, mes: int, meses: int = 3) -> float:
    """Média dos últimos meses (até o informado) em que houve gasto na categoria."""
    parte = df[(df["Tipo de Transacao"] == SAIDA) & (df["Categoria"] == categoria)]
    valores = []
    for delta in range(-(meses - 1), 1):
        a, m = somar_meses(ano, mes, delta)
        soma = float(do_mes(parte, a, m)["Valor"].sum())
        if soma:
            valores.append(soma)
    return round(sum(valores) / len(valores), 2) if valores else 0.0


def sugerir_recorrentes(df: pd.DataFrame, existentes: list[dict]) -> list[dict]:
    """Lançamentos que aparecem uma única vez por mês em dois ou mais meses."""
    conhecidos = {(r["nome"].casefold(), r["tipo"]) for r in existentes}
    base = df[df["Tipo de Transacao"].isin([ENTRADA, SAIDA]) & (df["Nome"] != "") & (df["_mes"] > 0)].copy()
    if base.empty:
        return []
    base["_chave"] = base["Nome"].str.casefold()
    base["_ref"] = base["Ano"] * 100 + base["_mes"]
    sugestoes = []
    for (chave, tipo), grupo in base.groupby(["_chave", "Tipo de Transacao"]):
        meses = grupo["_ref"].nunique()
        if meses < 2 or len(grupo) != meses or (chave, tipo) in conhecidos:
            continue
        ultimo = grupo.sort_values("_data").iloc[-1]
        sugestoes.append({"nome": ultimo["Nome"], "valor": float(ultimo["Valor"]), "tipo": tipo, "dia": int(ultimo["Dia"]) or 1,
                          "categoria": ultimo["Categoria"], "tipo_saida": ultimo["Tipo de Saída"],
                          "saida_de": ultimo["Saída de"], "entrada_em": ultimo["Entrada em"], "meses": meses})
    return sorted(sugestoes, key=lambda s: s["valor"], reverse=True)


@dataclass
class Insight:
    nivel: str  # "bom", "alerta", "critico" ou "info"
    titulo: str
    texto: str
    categoria: str = ""


def gerar_insights(df: pd.DataFrame, ano: int, mes: int, orcamentos: dict | None = None,
                   hoje: date | None = None) -> list[Insight]:
    """Observações objetivas sobre o mês, das mais urgentes para as informativas."""
    hoje = hoje or date.today()
    atual = resumo(df, ano, mes)
    achados: list[Insight] = []
    if not atual["lancamentos"]:
        return achados

    for item in status_orcamentos(df, ano, mes, orcamentos or {}):
        if item["nivel"] == "critico":
            achados.append(Insight("critico", f"Orçamento de {item['categoria']} estourado",
                                   f"{formatar_brl(-item['restante'])} acima do limite de {formatar_brl(item['limite'])}.",
                                   item["categoria"]))
        elif item["nivel"] == "alerta":
            achados.append(Insight("alerta", f"{item['categoria']} perto do limite",
                                   f"{formatar_pct(item['pct'])} usado; restam {formatar_brl(item['restante'])}.",
                                   item["categoria"]))

    if atual["entradas"] and atual["resultado"] < 0:
        achados.append(Insight("critico", "Gastos acima das entradas",
                               f"O mês está {formatar_brl(-atual['resultado'])} no negativo."))

    if (ano, mes) == (hoje.year, hoje.month) and hoje.day >= 5 and atual["saidas"]:
        dias = calendar.monthrange(ano, mes)[1]
        projecao = atual["saidas"] / hoje.day * dias
        achados.append(Insight("info", "Projeção do mês",
                               f"No ritmo atual, os gastos devem fechar em torno de {formatar_brl(projecao)}."))

    anterior = resumo(df, *somar_meses(ano, mes, -1))
    delta = variacao(atual["saidas"], anterior["saidas"])
    if delta is not None and abs(delta) >= 5:
        nome_anterior = MESES[somar_meses(ano, mes, -1)[1] - 1].lower()
        direcao = "acima" if delta > 0 else "abaixo"
        achados.append(Insight("alerta" if delta > 15 else "bom" if delta < 0 else "info",
                               f"Gastos {formatar_pct(abs(delta))} {direcao} de {nome_anterior}",
                               f"{formatar_brl(atual['saidas'])} contra {formatar_brl(anterior['saidas'])}."))

    categorias = por_categoria(df, ano, mes)
    altas = [c for c in categorias if c["valor"] - c["anterior"] >= 50 and c["anterior"] > 0]
    if altas:
        maior = max(altas, key=lambda c: c["valor"] - c["anterior"])
        achados.append(Insight("info", f"{maior['nome']} foi o que mais subiu",
                               f"Mais {formatar_brl(maior['valor'] - maior['anterior'])} que no mês anterior.",
                               maior["nome"]))

    if atual["entradas"] and atual["resultado"] > 0:
        taxa = atual["resultado"] / atual["entradas"] * 100
        achados.append(Insight("bom", f"Sobraram {formatar_pct(taxa)} das entradas",
                               f"{formatar_brl(atual['resultado'])} livres neste mês."))

    parte = do_mes(df, ano, mes)
    incompletas = int(((parte["Nome"] == "") | (parte["Valor"] <= 0)).sum())
    if incompletas:
        achados.append(Insight("alerta", "Lançamentos a revisar",
                               f"{incompletas} sem descrição ou com valor zerado."))

    ordem = {"critico": 0, "alerta": 1, "bom": 2, "info": 3}
    return sorted(achados, key=lambda a: ordem[a.nivel])


# ====================================================================== revisão
@dataclass
class Pendencia:
    """Algo a corrigir: um lançamento (``id``) ou uma conta inteira (``conta``)."""
    nivel: str  # "critico": o dinheiro não fecha; "alerta": informação faltando ou estranha
    problema: str
    detalhe: str = ""
    id: int | None = None
    conta: str = ""
    data: date | None = None
    nome: str = ""
    valor: float = 0.0
    tipo: str = ""


def _parecida(nome: str, cadastrados: list[str]) -> str:
    """Nome cadastrado mais parecido ("nubank " → "Nubank"), ou vazio."""
    import difflib
    chaves = {sem_acento(c).replace(" ", ""): c for c in cadastrados}
    chave = sem_acento(nome).replace(" ", "")
    if chave in chaves:
        return chaves[chave]
    achado = difflib.get_close_matches(chave, list(chaves), n=1, cutoff=0.75)
    return chaves[achado[0]] if achado else ""


def _desconhecido(nome: str, cadastrados: list[str], o_que: str) -> tuple[str, str]:
    parecida = _parecida(nome, cadastrados)
    dica = f"Você quis dizer “{parecida}”?" if parecida else f"Cadastre {o_que} ou corrija o lançamento."
    return f"{o_que.capitalize()} “{nome}” não cadastrada", dica


def revisar(df: pd.DataFrame, bancos: list[str] | None = None, categorias: list[str] | None = None,
            iniciais: dict | None = None) -> list[Pendencia]:
    """Confere que todo dinheiro tem origem e destino e que nada está faltando.

    ``bancos`` e ``categorias`` são os cadastrados; nomes fora deles (erros de digitação) são apontados.
    Listas vazias desligam essa conferência.
    """
    bancos, categorias = list(bancos or []), list(categorias or [])
    chaves_bancos = {b.casefold() for b in bancos}
    chaves_categorias = {c.casefold() for c in categorias}
    achados: list[Pendencia] = []

    for _, l in df.iterrows():
        tipo = l["Tipo de Transacao"]
        data = l["_data"].date() if pd.notna(l["_data"]) else None

        def anotar(nivel: str, problema: str, detalhe: str = "") -> None:
            achados.append(Pendencia(nivel, problema, detalhe, int(l["_id"]), "", data, l["Nome"], float(l["Valor"]), tipo))

        if tipo not in (ENTRADA, SAIDA, MOVIMENTACAO):
            anotar("critico", "Tipo de transação desconhecido",
                   f"“{tipo}” não é Entrada, Saida nem Movimentação; o valor não entra em nenhum cálculo." if tipo
                   else "Sem tipo, o valor não entra em nenhum cálculo.")
            continue
        if l["Valor"] <= 0:
            anotar("critico", "Valor zerado ou inválido", "Confira o valor na planilha.")
        if data is None:
            anotar("critico", "Data inválida", f"Dia “{l['Dia']}”, mês “{l['Mês']}”, ano “{l['Ano']}”: fica fora de todos os meses.")

        origem, destino = l["Saída de"], l["Entrada em"]
        if tipo == ENTRADA:
            if not destino:
                anotar("critico", "Entrada sem conta de destino", "O dinheiro entrou, mas não foi para nenhuma conta.")
            if origem:
                anotar("alerta", "Entrada com conta de saída preenchida",
                       f"“{origem}” é ignorada no saldo. Se o dinheiro veio de outra conta sua, é uma movimentação.")
        elif tipo == SAIDA:
            if not origem:
                anotar("critico", "Gasto sem conta de origem", "Não se sabe de qual conta o dinheiro saiu.")
            if destino:
                anotar("alerta", "Gasto com conta de entrada preenchida",
                       f"“{destino}” é ignorada no saldo. Se o dinheiro foi para outra conta sua, é uma movimentação.")
        else:
            if not origem or not destino:
                falta = "origem e destino" if not origem and not destino else "origem" if not origem else "destino"
                anotar("critico", f"Movimentação sem {falta}",
                       "O dinheiro sai de uma conta e não chega em outra." if origem else
                       "O dinheiro chega em uma conta sem ter saído de nenhuma.")
            elif origem.casefold() == destino.casefold():
                anotar("critico", "Movimentação para a mesma conta", f"Origem e destino são “{origem}”.")

        if chaves_bancos:
            for conta in dict.fromkeys(c for c in (origem if tipo != ENTRADA else "", destino if tipo != SAIDA else "") if c):
                if conta.casefold() not in chaves_bancos:
                    anotar("critico", *_desconhecido(conta, bancos, "conta"))

        if tipo == MOVIMENTACAO:
            continue
        categoria = l["Categoria"]
        if not categoria:
            anotar("alerta", "Sem categoria", "Fica como “Sem categoria” nos relatórios.")
        elif chaves_categorias and categoria.casefold() not in chaves_categorias:
            anotar("alerta", *_desconhecido(categoria, categorias, "categoria"))
        if tipo == SAIDA:
            if not l["Tipo de Saída"]:
                anotar("alerta", "Gasto sem classificação", "Essencial, não essencial ou investimento.")
            elif l["Tipo de Saída"] not in TIPOS_SAIDA:
                anotar("alerta", "Classificação desconhecida", f"“{l['Tipo de Saída']}” não é {', '.join(TIPOS_SAIDA)}.")
        if not l["Nome"]:
            anotar("alerta", "Sem descrição")

    # Conta não cadastrada já foi apontada acima; o saldo dela só repetiria o problema.
    achados += [p for p in _contas_negativas(df, iniciais or {}) if not chaves_bancos or p.conta.casefold() in chaves_bancos]
    ordem = {"critico": 0, "alerta": 1}
    return sorted(achados, key=lambda p: (ordem[p.nivel], -(p.data.toordinal() if p.data else 10**7), p.id or 0))


def _contas_negativas(df: pd.DataFrame, iniciais: dict) -> list[Pendencia]:
    """Conta com saldo negativo: saiu dinheiro que nunca entrou (falta um lançamento ou o saldo inicial)."""
    achados = []
    for conta, saldo in saldos_por_banco(df, iniciais).items():
        if saldo >= -0.005:
            continue
        entra = df[df["Tipo de Transacao"].isin([ENTRADA, MOVIMENTACAO]) & (df["Entrada em"] == conta)]
        sai = df[df["Tipo de Transacao"].isin([SAIDA, MOVIMENTACAO]) & (df["Saída de"] == conta)]
        movimentos = pd.concat([entra[["_data", "Valor"]], sai[["_data", "Valor"]].assign(Valor=-sai["Valor"])])
        movimentos = movimentos[movimentos["_data"].notna()]
        por_dia = movimentos.groupby("_data")["Valor"].sum().sort_index().cumsum() + float(iniciais.get(conta, 0))
        negativos = por_dia[por_dia < -0.005]
        desde = negativos.index[0].date() if len(negativos) else None
        quando = f" desde {desde.day:02d}/{desde.month:02d}/{desde.year}" if desde else ""
        achados.append(Pendencia("alerta", f"Saldo negativo em {conta}",
                                 f"Saiu mais do que entrou{quando}. Falta lançar uma entrada ou movimentação para esta conta, "
                                 "ou informar o saldo inicial.", conta=conta, data=desde, valor=saldo))
    return achados