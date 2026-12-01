"""Versão de terminal do Controle Financeiro. Usa as mesmas regras e a mesma planilha do aplicativo.

Uso: py -3.13 controle_financeiro.py
"""
from __future__ import annotations

from datetime import date, datetime

from financeiro import analise
from financeiro.armazenamento import ErroPersistencia, Repositorio
from financeiro.dominio import (ENTRADA, MESES, MOVIMENTACAO, SAIDA, TIPOS_SAIDA, Transacao, formatar_brl, parse_valor,
                                rotulo_periodo)


def perguntar_valor(rotulo: str = "Valor: R$ ") -> float:
    while True:
        try:
            valor = parse_valor(input(rotulo))
            if valor > 0:
                return valor
            print("O valor precisa ser maior que zero.")
        except ValueError as erro:
            print(erro)


def perguntar_data() -> date:
    while True:
        texto = input("Data (dd/mm/aaaa, vazio = hoje): ").strip()
        if not texto:
            return date.today()
        try:
            return datetime.strptime(texto, "%d/%m/%Y").date()
        except ValueError:
            print("Data inválida. Exemplo: 25/01/2026.")


def perguntar_texto(rotulo: str, sugestoes: list[str] | None = None, obrigatorio: bool = True) -> str:
    if sugestoes:
        print(f"  Opções: {', '.join(sugestoes)}")
    while True:
        texto = input(rotulo).strip()
        if texto or not obrigatorio:
            return texto
        print("Este campo é obrigatório.")


def perguntar_periodo(repo: Repositorio) -> tuple[int, int]:
    padrao = analise.periodo_inicial(repo.df)
    texto = input(f"Mês (mm/aaaa, vazio = {padrao[1]:02d}/{padrao[0]}): ").strip()
    if texto:
        try:
            momento = datetime.strptime(texto, "%m/%Y")
            return momento.year, momento.month
        except ValueError:
            print("Formato inválido; usando o padrão.")
    return padrao


def nova_transacao(repo: Repositorio, tipo: str) -> None:
    nome = perguntar_texto("Descrição: ")
    valor = perguntar_valor()
    data = perguntar_data()
    bancos = repo.bancos()
    categoria = classe = origem = destino = ""
    if tipo == MOVIMENTACAO:
        origem = perguntar_texto("Conta de origem: ", bancos)
        destino = perguntar_texto("Conta de destino: ")
    else:
        categoria = perguntar_texto("Categoria: ", repo.categorias_por_uso(tipo)[:10])
        conta = perguntar_texto("Conta: ", bancos)
        if tipo == SAIDA:
            origem = conta
            print("  Classificação:", ", ".join(f"{i + 1}={t}" for i, t in enumerate(TIPOS_SAIDA)))
            escolha = input("Classificação (vazio = 1): ").strip() or "1"
            classe = TIPOS_SAIDA[int(escolha) - 1] if escolha in ("1", "2", "3") else TIPOS_SAIDA[0]
        else:
            destino = conta
    transacao = Transacao(nome, valor, tipo, data, categoria, classe, origem, destino)
    try:
        repo.adicionar(transacao)
    except (ValueError, ErroPersistencia) as erro:
        print(f"Não foi salvo: {erro}")
        return
    print(f"Registrado: {nome}, {formatar_brl(valor)} em {data:%d/%m/%Y}.")


def listar_mes(repo: Repositorio, ano: int, mes: int):
    parte = analise.do_mes(repo.df, ano, mes)
    print(f"\n{rotulo_periodo(ano, mes)}")
    for numero, (_, linha) in enumerate(parte.iterrows(), start=1):
        print(f"{numero:>4}  {linha['Dia']:02d}  {linha['Nome'][:30]:<30} {linha['Categoria'][:16]:<16} "
              f"{linha['Tipo de Transacao'][:5]:<5} {formatar_brl(linha['Valor']):>14}")
    return parte


def editar(repo: Repositorio) -> None:
    ano, mes = perguntar_periodo(repo)
    parte = listar_mes(repo, ano, mes)
    if parte.empty:
        print("Nenhuma transação neste mês.")
        return
    texto = input("Número da transação (vazio = voltar): ").strip()
    if not texto.isdigit() or not 1 <= int(texto) <= len(parte):
        return
    id_transacao = int(parte.iloc[int(texto) - 1]["_id"])
    t = repo.obter(id_transacao)
    acao = input("[e]ditar ou [a]pagar? ").strip().lower()
    try:
        if acao == "a":
            repo.remover([id_transacao])
            print("Apagada.")
        elif acao == "e":
            print("Deixe vazio para manter o valor atual.")
            t.nome = input(f"Descrição [{t.nome}]: ").strip() or t.nome
            novo = input(f"Valor [{t.valor:.2f}]: ").strip()
            if novo:
                t.valor = parse_valor(novo)
            if t.tipo != MOVIMENTACAO:
                t.categoria = input(f"Categoria [{t.categoria}]: ").strip() or t.categoria
            repo.atualizar(id_transacao, t)
            print("Atualizada.")
    except (ValueError, ErroPersistencia) as erro:
        print(f"Não foi salvo: {erro}")


def relatorio(repo: Repositorio) -> None:
    ano, mes = perguntar_periodo(repo)
    df = repo.df
    r = analise.resumo(df, ano, mes)
    print(f"\n{rotulo_periodo(ano, mes)}")
    print(f"  Entradas   {formatar_brl(r['entradas']):>14}")
    print(f"  Gastos     {formatar_brl(r['saidas']):>14}")
    print(f"  Resultado  {formatar_brl(r['resultado']):>14}")
    print("\nGastos por categoria")
    for item in analise.por_categoria(df, ano, mes):
        print(f"  {item['nome'][:22]:<22} {formatar_brl(item['valor']):>14}  {item['pct']:5.1f}%")
    print("\nPerfil dos gastos")
    for item in analise.por_classificacao(df, ano, mes):
        print(f"  {item['nome'][:22]:<22} {formatar_brl(item['valor']):>14}  {item['pct']:5.1f}%")
    print("\nSaldo por conta")
    for nome, saldo in analise.saldos_por_banco(df, repo.config["saldos_iniciais"], repo.bancos()).items():
        print(f"  {nome[:22]:<22} {formatar_brl(saldo):>14}")
    print(f"\nEvolução de {ano}")
    for d in analise.serie_anual(df, ano):
        if d["entradas"] or d["saidas"]:
            print(f"  {MESES[d['mes'] - 1]:<10} entradas {formatar_brl(d['entradas']):>14}   gastos {formatar_brl(d['saidas']):>14}")
    for achado in analise.gerar_insights(df, ano, mes, repo.config["orcamentos"]):
        print(f"\n* {achado.titulo}: {achado.texto}", end="")
    print()


def main() -> None:
    try:
        repo = Repositorio()
    except ErroPersistencia as erro:
        print(erro)
        return
    opcoes = {
        "1": lambda: nova_transacao(repo, ENTRADA),
        "2": lambda: nova_transacao(repo, SAIDA),
        "3": lambda: nova_transacao(repo, MOVIMENTACAO),
        "4": lambda: editar(repo),
        "5": lambda: relatorio(repo),
    }
    while True:
        print("\n--- CONTROLE FINANCEIRO ---")
        print("1. Nova entrada\n2. Novo gasto\n3. Movimentação\n4. Editar ou apagar\n5. Relatórios\n6. Sair")
        escolha = input("Escolha uma opção: ").strip()
        if escolha == "6":
            return
        acao = opcoes.get(escolha)
        if acao:
            acao()
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    main()
