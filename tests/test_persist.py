"""Testes de persistência e regras de negócio.

Rodam sempre em pasta temporária: a planilha real nunca é tocada.
Execução: py -3.13 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from financeiro import analise
from financeiro.armazenamento import ArquivoAlteradoExternamente, ErroPersistencia, Repositorio
from financeiro.dominio import (ENTRADA, MOVIMENTACAO, SAIDA, Transacao, data_segura, formatar_brl, normalizar_mes,
                                parse_valor, somar_meses)


def gasto(valor=10.0, nome="Mercado", cat="Supermercado", banco="Nu", dia=date(2026, 1, 15), classe="Essencial"):
    return Transacao(nome, valor, SAIDA, dia, cat, classe, banco)


def entrada(valor=100.0, nome="Salário", cat="Bolsa", banco="Picpay", dia=date(2026, 1, 5)):
    return Transacao(nome, valor, ENTRADA, dia, cat, "", "", banco)


class ComRepositorio(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        self.repo = Repositorio(self.pasta)


class TestParseValor(unittest.TestCase):
    def test_formatos_aceitos(self):
        casos = {"12.50": 12.5, "12,50": 12.5, "1.234,56": 1234.56, "1,234.56": 1234.56, "1.234": 1234.0,
                 "1234": 1234.0, "R$ 10": 10.0, "0.125": 0.12, "1.234.567": 1234567.0, " 7,5 ": 7.5, "-3,00": -3.0}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(parse_valor(texto), esperado)

    def test_regressao_ponto_decimal_nao_multiplica_por_cem(self):
        self.assertEqual(parse_valor("12.50"), 12.50)

    def test_invalidos_nao_viram_zero(self):
        for texto in ["", "abc", "12a", ".", "1,2.3,4"]:
            with self.subTest(texto=texto), self.assertRaises(ValueError):
                parse_valor(texto)


class TestDominio(unittest.TestCase):
    def test_normalizar_mes(self):
        for bruto, esperado in {"Fevareiro": "Fevereiro", "February": "Fevereiro", "marco": "Março", "3": "Março",
                                "DEZ": "Dezembro", "xyz": "xyz"}.items():
            self.assertEqual(normalizar_mes(bruto), esperado)

    def test_data_ajusta_fim_do_mes(self):
        self.assertEqual(data_segura(2026, 2, 31), date(2026, 2, 28))

    def test_somar_meses_vira_o_ano(self):
        self.assertEqual(somar_meses(2026, 1, -1), (2025, 12))
        self.assertEqual(somar_meses(2025, 12, 1), (2026, 1))

    def test_formatar(self):
        self.assertEqual(formatar_brl(1234.5), "R$ 1.234,50")
        self.assertEqual(formatar_brl(-1), "−R$ 1,00")

    def test_validacao(self):
        self.assertIn("valor", gasto(valor=0).validar())
        self.assertIn("nome", gasto(nome=" ").validar())
        mov = Transacao("x", 1, MOVIMENTACAO, date(2026, 1, 1), "", "", "Nu", "nu")
        self.assertIn("entrada_em", mov.validar())


class TestPersistencia(ComRepositorio):
    def test_cria_planilha_com_colunas_originais(self):
        colunas = list(pd.read_excel(self.pasta / "gastos.xlsx").columns)
        self.assertEqual(colunas, ["Nome", "Valor", "Tipo de Transacao", "Dia", "Mês", "Ano", "Categoria",
                                   "Tipo de Saída", "Saída de", "Entrada em", "Subcategoria"])

    def test_ida_e_volta(self):
        self.repo.adicionar(gasto(12.34))
        novo = Repositorio(self.pasta)
        self.assertEqual(novo.df.iloc[0]["Valor"], 12.34)
        self.assertEqual(novo.df.iloc[0]["Mês"], "Janeiro")
        self.assertFalse(any(c.startswith("_") for c in pd.read_excel(self.pasta / "gastos.xlsx").columns))

    def test_nome_na_nao_vira_vazio(self):
        self.repo.adicionar(gasto(nome="NA"))
        self.assertEqual(Repositorio(self.pasta).df.iloc[0]["Nome"], "NA")

    def test_preserva_ordem_das_linhas_ao_editar(self):
        ids = self.repo.adicionar([gasto(1, nome="A", dia=date(2026, 3, 1)), gasto(2, nome="B", dia=date(2025, 1, 1))])
        self.repo.atualizar(ids[1], gasto(3, nome="B2", dia=date(2025, 1, 1)))
        self.assertEqual(list(pd.read_excel(self.pasta / "gastos.xlsx")["Nome"]), ["A", "B2"])

    def test_falha_ao_gravar_reverte_memoria_e_nao_corrompe(self):
        self.repo.adicionar(gasto(1))
        antes = (self.pasta / "gastos.xlsx").read_bytes()
        with mock.patch("financeiro.armazenamento.os.replace", side_effect=PermissionError), \
                mock.patch("financeiro.armazenamento.time.sleep"):
            with self.assertRaises(ErroPersistencia):
                self.repo.adicionar(gasto(2))
        self.assertEqual(len(self.repo.df), 1)
        self.assertEqual((self.pasta / "gastos.xlsx").read_bytes(), antes)
        self.assertEqual(list(self.pasta.glob(".gastos_*")), [])

    def test_bloqueio_momentaneo_do_onedrive_nao_falha(self):
        real = os.replace
        falhas = {"n": 0}

        def replace_instavel(origem, destino):
            if str(destino).endswith("bancos.json") and falhas["n"] < 2:
                falhas["n"] += 1
                raise PermissionError
            return real(origem, destino)

        with mock.patch("financeiro.armazenamento.os.replace", replace_instavel), \
                mock.patch("financeiro.armazenamento.time.sleep"):
            self.repo.adicionar(gasto(1, banco="Novo"))
        self.assertEqual(falhas["n"], 2)
        self.assertEqual(json.loads((self.pasta / "bancos.json").read_text("utf-8")), ["Novo"])
        self.assertEqual(len(Repositorio(self.pasta).df), 1)

    def test_falha_nos_cadastros_nao_deixa_planilha_a_frente(self):
        self.repo.adicionar(gasto(1))
        antes = (self.pasta / "gastos.xlsx").read_bytes()
        real = os.replace

        def replace_ruim(origem, destino):
            if str(destino).endswith("categorias.json"):
                raise PermissionError
            return real(origem, destino)

        with mock.patch("financeiro.armazenamento.os.replace", replace_ruim), \
                mock.patch("financeiro.armazenamento.time.sleep"):
            with self.assertRaises(ErroPersistencia):
                self.repo.adicionar(gasto(2, cat="Nova"))
        self.assertEqual((self.pasta / "gastos.xlsx").read_bytes(), antes)
        self.assertEqual(len(self.repo.df), 1)
        self.assertNotIn("Nova", self.repo.categorias())
        self.assertFalse(self.repo.mudou_externamente())

    def test_janela_antiga_nao_desfaz_configuracao(self):
        antigo = Repositorio(self.pasta)
        novo = Repositorio(self.pasta)
        novo.definir_saldo_inicial("Nu", 123.0)
        antigo.salvar_preferencia("geometria", "abc")
        final = Repositorio(self.pasta).config
        self.assertEqual(final["saldos_iniciais"], {"Nu": 123.0})
        self.assertEqual(final["geometria"], "abc")

    def test_recarregar_atualiza_cadastros_e_config(self):
        antigo = Repositorio(self.pasta)
        novo = Repositorio(self.pasta)
        novo.adicionar(gasto(1, cat="Nova", banco="Conta"))
        novo.definir_orcamento("Nova", 50)
        antigo.recarregar()
        self.assertEqual(antigo.config["orcamentos"], {"Nova": 50})
        self.assertIn("Conta", antigo.bancos_cadastrados)

    def test_alteracao_externa_bloqueia_gravacao(self):
        self.repo.adicionar(gasto(1))
        outro = Repositorio(self.pasta)
        import time
        time.sleep(0.02)
        outro.adicionar(gasto(2))
        with self.assertRaises(ArquivoAlteradoExternamente):
            self.repo.adicionar(gasto(3))
        self.assertEqual(len(pd.read_excel(self.pasta / "gastos.xlsx")), 2)

    def test_desfazer_e_refazer(self):
        ids = self.repo.adicionar(gasto(1))
        self.repo.remover(ids)
        self.assertEqual(len(self.repo.df), 0)
        self.repo.desfazer()
        self.assertEqual(len(Repositorio(self.pasta).df), 1)
        self.repo.refazer()
        self.assertEqual(len(Repositorio(self.pasta).df), 0)

    def test_backup_da_sessao_uma_vez(self):
        self.repo.adicionar(gasto(1))
        self.repo.adicionar(gasto(2))
        self.assertEqual(len(self.repo.listar_backups()), 1)

    def test_restaurar_backup(self):
        self.repo.adicionar(gasto(1))
        destino = self.repo.criar_backup()
        self.repo.adicionar(gasto(2))
        self.repo.restaurar_backup(destino)
        self.assertEqual(len(Repositorio(self.pasta).df), 1)

    def test_planilha_antiga_com_coluna_extra_e_mes_ingles(self):
        pd.DataFrame([{"Nome": "x", "Valor": "1,50", "Tipo de Transacao": "Saida", "Dia": 2, "Mês": "February", "Ano": 2025,
                       "Categoria": "A", "Tipo de Saída": "", "Saída de": "Nu", "Entrada em": "", "Obs": "fica"}]
                     ).to_excel(self.pasta / "gastos.xlsx", index=False)
        repo = Repositorio(self.pasta)
        self.assertEqual(repo.df.iloc[0]["Valor"], 1.5)
        self.assertEqual(repo.df.iloc[0]["_mes"], 2)
        repo.adicionar(gasto(2))
        self.assertEqual(pd.read_excel(self.pasta / "gastos.xlsx").iloc[0]["Obs"], "fica")


class TestCadastros(ComRepositorio):
    def test_grafia_existente_e_preservacao_de_siglas(self):
        self.repo.adicionar(gasto(banco="BB"))
        self.repo.adicionar(gasto(banco="bb"))
        self.assertEqual(self.repo.bancos(), ["BB"])
        self.assertEqual(json.loads((self.pasta / "bancos.json").read_text("utf-8")), ["BB"])

    def test_renomear_categoria_atualiza_tudo(self):
        self.repo.adicionar(gasto(cat="Mercadinho"))
        self.repo.definir_orcamento("Mercadinho", 100)
        self.repo.renomear_categoria("Mercadinho", "Mercado")
        self.assertEqual(self.repo.df.iloc[0]["Categoria"], "Mercado")
        self.assertEqual(self.repo.config["orcamentos"], {"Mercado": 100})

    def test_mesclar_categorias_soma_orcamento(self):
        self.repo.adicionar([gasto(cat="A"), gasto(cat="B")])
        self.repo.definir_orcamento("A", 10)
        self.repo.definir_orcamento("B", 20)
        self.repo.renomear_categoria("A", "b")
        self.assertEqual(set(self.repo.df["Categoria"]), {"B"})
        self.assertEqual(self.repo.config["orcamentos"], {"B": 30})

    def test_remover_categoria_em_uso_exige_substituta(self):
        self.repo.adicionar(gasto(cat="A"))
        with self.assertRaises(ValueError):
            self.repo.remover_categoria("A")
        self.repo.remover_categoria("A", "B")
        self.assertEqual(self.repo.categorias(), ["B"])

    def test_renomear_banco_nas_duas_colunas(self):
        self.repo.adicionar(Transacao("t", 5, MOVIMENTACAO, date(2026, 1, 1), "", "", "A", "C"))
        self.repo.adicionar(gasto(banco="A"))
        self.repo.renomear_banco("A", "Z")
        self.assertEqual(self.repo.contar_banco("Z"), 2)
        self.assertEqual(self.repo.contar_banco("A"), 0)

    def test_sugestao_por_descricao(self):
        self.repo.adicionar(gasto(nome="Gasolina", cat="Carro", banco="Inter", classe="Não essencial"))
        sugestao = self.repo.sugestao_por_descricao("gasolina")
        self.assertEqual((sugestao["categoria"], sugestao["saida_de"]), ("Carro", "Inter"))
        self.assertIsNone(self.repo.sugestao_por_descricao("desconhecida"))


class TestRecorrentes(ComRepositorio):
    def test_lancar_nao_duplica(self):
        self.repo.salvar_recorrente({"nome": "Aluguel", "valor": 990, "tipo": SAIDA, "dia": 31, "categoria": "Aluguel",
                                     "tipo_saida": "Essencial", "saida_de": "Nu", "entrada_em": ""})
        modelos = self.repo.recorrentes()
        self.assertEqual(self.repo.lancar_recorrentes(modelos, 2026, 2), 1)
        self.assertEqual(self.repo.lancar_recorrentes(modelos, 2026, 2), 0)
        self.assertEqual(self.repo.df.iloc[0]["_data"].date(), date(2026, 2, 28))

    def test_sugestoes(self):
        self.repo.adicionar([gasto(990, nome="Aluguel", dia=date(2026, 1, 1)), gasto(990, nome="Aluguel", dia=date(2026, 2, 1)),
                             gasto(5, nome="Café", dia=date(2026, 1, 1)), gasto(5, nome="Café", dia=date(2026, 1, 2)),
                             gasto(5, nome="Café", dia=date(2026, 2, 1))])
        nomes = [s["nome"] for s in analise.sugerir_recorrentes(self.repo.df, [])]
        self.assertEqual(nomes, ["Aluguel"])


class TestAnalise(ComRepositorio):
    def preparar(self):
        self.repo.adicionar([entrada(1000), gasto(300), gasto(100, cat="Lazer", classe="Não essencial", banco="Picpay"),
                             Transacao("Fatura", 200, MOVIMENTACAO, date(2026, 1, 20), "", "", "Picpay", "Nu"),
                             gasto(50, dia=date(2025, 12, 10)), entrada(500, dia=date(2025, 1, 5))])
        return self.repo.df

    def test_resumo_ignora_movimentacao(self):
        r = analise.resumo(self.preparar(), 2026, 1)
        self.assertEqual((r["entradas"], r["saidas"], r["resultado"]), (1000, 400, 600))
        self.assertEqual(r["comprometimento"], 40)

    def test_serie_nao_mistura_anos(self):
        serie = analise.serie_mensal(self.preparar(), 2026, 1, 13)
        self.assertEqual(serie[0]["entradas"], 500)  # janeiro/2025
        self.assertEqual(serie[-1]["entradas"], 1000)  # janeiro/2026
        self.assertEqual(serie[-2]["saidas"], 50)  # dezembro/2025

    def test_saldos(self):
        saldos = analise.saldos_por_banco(self.preparar(), {"Nu": 10})
        self.assertEqual(saldos["Picpay"], 500 + 1000 - 100 - 200)
        self.assertEqual(saldos["Nu"], 10 + 200 - 300 - 50)

    def test_transferencia_nao_muda_saldo_total(self):
        df = self.preparar()
        total = sum(analise.saldos_por_banco(df).values())
        self.assertEqual(total, analise.evolucao_saldo(df)[-1]["valor"])

    def test_categoria_compara_mes_anterior(self):
        itens = analise.por_categoria(self.preparar(), 2026, 1)
        self.assertEqual(itens[0]["nome"], "Supermercado")
        self.assertEqual(itens[0]["anterior"], 50)
        self.assertEqual(round(sum(i["pct"] for i in itens)), 100)

    def test_periodo_inicial_cai_no_ultimo_mes_com_dados(self):
        df = self.preparar()
        self.assertEqual(analise.periodo_inicial(df, date(2026, 11, 5)), (2026, 1))
        self.assertEqual(analise.periodo_inicial(df, date(2026, 1, 9)), (2026, 1))

    def test_orcamento_niveis(self):
        df = self.preparar()
        niveis = {i["categoria"]: i["nivel"] for i in analise.status_orcamentos(df, 2026, 1, {"Supermercado": 200, "Lazer": 110, "X": 10})}
        self.assertEqual(niveis, {"Supermercado": "critico", "Lazer": "alerta", "X": "ok"})

    def test_insights(self):
        titulos = [i.titulo for i in analise.gerar_insights(self.preparar(), 2026, 1, {"Supermercado": 200}, date(2026, 1, 20))]
        self.assertTrue(any("estourado" in t for t in titulos))
        self.assertTrue(any("Projeção" in t for t in titulos))

    def test_insights_mes_vazio(self):
        self.assertEqual(analise.gerar_insights(self.preparar(), 2030, 1), [])

    def test_matriz(self):
        matriz = analise.matriz_categorias(self.preparar(), 2026)
        self.assertEqual(matriz.loc["Supermercado", 1], 300)
        self.assertEqual(list(matriz.columns), list(range(1, 13)))


if __name__ == "__main__":
    unittest.main()
