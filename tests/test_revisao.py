"""Revisão: todo dinheiro precisa ter conta de origem e destino, e nada pode faltar."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd

from financeiro import analise
from financeiro.armazenamento import Repositorio
from financeiro.dominio import COLUNAS, ENTRADA, MOVIMENTACAO, SAIDA, Transacao

BANCOS = ["Picpay", "Nu", "Inter"]
CATEGORIAS = ["Bolsa", "Supermercado"]


def tabela(linhas: list[dict]) -> pd.DataFrame:
    """Monta o DataFrame como o repositório faria ao ler uma planilha editada à mão."""
    pasta = Path(tempfile.mkdtemp())
    try:
        padrao = {"Nome": "X", "Valor": 10, "Tipo de Transacao": SAIDA, "Dia": 5, "Mês": "Janeiro", "Ano": 2026,
                  "Categoria": "Supermercado", "Tipo de Saída": "Essencial", "Saída de": "Nu", "Entrada em": "", "Subcategoria": ""}
        pd.DataFrame([{**padrao, **l} for l in linhas], columns=COLUNAS).to_excel(pasta / "gastos.xlsx", index=False)
        return Repositorio(pasta).df
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def problemas(df, iniciais=None) -> list[str]:
    return [p.problema for p in analise.revisar(df, BANCOS, CATEGORIAS, iniciais or {"Nu": 1000, "Picpay": 1000, "Inter": 1000})]


class TesteRevisar(unittest.TestCase):
    def test_tudo_certo(self):
        df = tabela([
            {"Tipo de Transacao": ENTRADA, "Categoria": "Bolsa", "Tipo de Saída": "", "Saída de": "", "Entrada em": "Picpay"},
            {},
            {"Tipo de Transacao": MOVIMENTACAO, "Categoria": "", "Tipo de Saída": "", "Saída de": "Picpay", "Entrada em": "Nu"},
        ])
        self.assertEqual(problemas(df), [])

    def test_entrada_sem_destino_e_gasto_sem_origem(self):
        df = tabela([
            {"Tipo de Transacao": ENTRADA, "Categoria": "Bolsa", "Tipo de Saída": "", "Saída de": "", "Entrada em": ""},
            {"Saída de": ""},
        ])
        achados = analise.revisar(df, BANCOS, CATEGORIAS, {"Nu": 1000})
        self.assertEqual({p.problema for p in achados}, {"Entrada sem conta de destino", "Gasto sem conta de origem"})
        self.assertTrue(all(p.nivel == "critico" and p.id for p in achados))

    def test_movimentacao_incompleta_ou_circular(self):
        df = tabela([
            {"Tipo de Transacao": MOVIMENTACAO, "Categoria": "", "Saída de": "Picpay", "Entrada em": ""},
            {"Tipo de Transacao": MOVIMENTACAO, "Categoria": "", "Saída de": "", "Entrada em": ""},
            {"Tipo de Transacao": MOVIMENTACAO, "Categoria": "", "Saída de": "Nu", "Entrada em": "nu"},
        ])
        self.assertEqual(sorted(problemas(df)), ["Movimentação para a mesma conta", "Movimentação sem destino",
                                                 "Movimentação sem origem e destino"])

    def test_conta_digitada_errado_sugere_a_cadastrada(self):
        df = tabela([{"Saída de": "Nubank"}, {"Saída de": "Pic pay", "Valor": 5}])
        achados = analise.revisar(df, BANCOS + ["Nubank cartão"], CATEGORIAS, {"Nu": 1000})
        nomes = {p.problema: p.detalhe for p in achados}
        self.assertIn("Conta “Pic pay” não cadastrada", nomes)
        self.assertIn("Picpay", nomes["Conta “Pic pay” não cadastrada"])
        self.assertIn("Conta “Nubank” não cadastrada", nomes)

    def test_sem_cadastro_nao_acusa_conta(self):
        df = tabela([{"Saída de": "Qualquer"}])
        self.assertEqual([p.problema for p in analise.revisar(df, [], [], {"Qualquer": 100})], [])

    def test_informacao_faltando_e_alerta(self):
        df = tabela([{"Nome": "", "Categoria": "", "Tipo de Saída": ""}, {"Categoria": "Supermecado", "Tipo de Saída": "Luxo"}])
        achados = analise.revisar(df, BANCOS, CATEGORIAS, {"Nu": 1000})
        self.assertEqual(sorted(p.problema for p in achados),
                         ["Categoria “Supermecado” não cadastrada", "Classificação desconhecida", "Gasto sem classificação",
                          "Sem categoria", "Sem descrição"])
        self.assertTrue(all(p.nivel == "alerta" for p in achados))

    def test_campos_que_nao_combinam_com_o_tipo(self):
        df = tabela([{"Entrada em": "Picpay"},
                     {"Tipo de Transacao": ENTRADA, "Categoria": "Bolsa", "Tipo de Saída": "", "Saída de": "Nu", "Entrada em": "Inter"}])
        self.assertEqual(sorted(problemas(df)), ["Entrada com conta de saída preenchida", "Gasto com conta de entrada preenchida"])

    def test_valor_data_e_tipo_invalidos(self):
        df = tabela([{"Valor": 0}, {"Mês": "Mesmo"}, {"Tipo de Transacao": "Transferência"}])
        self.assertEqual(sorted(problemas(df)), ["Data inválida", "Tipo de transação desconhecido", "Valor zerado ou inválido"])

    def test_saldo_negativo_mostra_desde_quando(self):
        df = tabela([{"Valor": 300, "Dia": 3}, {"Valor": 900, "Dia": 10}])
        achados = analise.revisar(df, BANCOS, CATEGORIAS, {"Nu": 1000})
        self.assertEqual(len(achados), 1)
        self.assertEqual(achados[0].conta, "Nu")
        self.assertEqual(achados[0].data, date(2026, 1, 10))
        self.assertAlmostEqual(achados[0].valor, -200)

    def test_criticos_primeiro(self):
        df = tabela([{"Nome": ""}, {"Saída de": "", "Dia": 1}])
        niveis = [p.nivel for p in analise.revisar(df, BANCOS, CATEGORIAS, {"Nu": 1000})]
        self.assertEqual(niveis, ["critico", "alerta"])


class TesteBotaoRevisar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from financeiro.ui.janela import criar_aplicacao
        cls.app = criar_aplicacao(["testes"])

    def setUp(self):
        from financeiro.ui.janela import JanelaPrincipal
        from financeiro.ui.tema import T
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        self.repo = Repositorio(self.pasta)
        self.repo.adicionar([
            Transacao("Salário", 3000, ENTRADA, date(2026, 1, 5), "Bolsa", "", "", "Picpay"),
            Transacao("Mercado", 400, SAIDA, date(2026, 1, 8), "Supermercado", "Essencial", "Picpay"),
        ])
        T.aplicar("claro")
        self.janela = JanelaPrincipal(self.repo)
        self.addCleanup(self.janela.deleteLater)
        self.addCleanup(self.janela.close)

    def test_botao_conta_pendencias_e_dialogo_corrige(self):
        from financeiro.ui.revisao import DialogoRevisao
        self.assertEqual(self.janela.btn_revisar.text(), "Revisar")
        # Planilha editada à mão: a entrada perdeu a conta de destino.
        self.repo.df.loc[self.repo.df["Nome"] == "Salário", "Entrada em"] = ""
        self.janela.estado.dados_mudaram.emit()
        # A entrada sem conta e, por consequência, o Picpay negativo (o gasto saiu dele).
        self.assertEqual(self.janela.btn_revisar.text(), "Revisar (2)")

        dialogo = DialogoRevisao(self.janela.estado, self.janela, ao_abrir_conta=self.janela.abrir_conta)
        self.addCleanup(dialogo.deleteLater)
        self.assertEqual(dialogo.selecionada().problema, "Entrada sem conta de destino")

        def corrigir_no_formulario(formulario):
            formulario.destino.setEditText("Picpay")
            formulario._confirmar(fechar=True)
            return 1

        with mock.patch("financeiro.ui.revisao.DialogoTransacao.exec_", new=corrigir_no_formulario):
            dialogo.corrigir()
        self.assertEqual(dialogo.pendencias, [])
        self.assertEqual(dialogo.titulo.text(), "Tudo certo")
        self.assertEqual(self.janela.btn_revisar.text(), "Revisar")

    def test_saldo_negativo_abre_lancamentos_da_conta(self):
        from financeiro.ui.revisao import DialogoRevisao
        self.repo.adicionar([Transacao("Aluguel", 5000, SAIDA, date(2026, 1, 9), "Supermercado", "Essencial", "Picpay")])
        self.janela.estado.dados_mudaram.emit()
        dialogo = DialogoRevisao(self.janela.estado, self.janela, ao_abrir_conta=self.janela.abrir_conta)
        self.addCleanup(dialogo.deleteLater)
        self.assertEqual(dialogo.selecionada().conta, "Picpay")
        self.assertEqual(dialogo.btn_corrigir.text(), "Ver lançamentos da conta")
        dialogo.corrigir()
        self.assertIs(self.janela.pilha.currentWidget(), self.janela.transacoes)
        self.assertEqual(self.janela.transacoes.conta.currentData(), "Picpay")
        self.assertEqual(self.janela.transacoes.modelo.rowCount(), 3)


if __name__ == "__main__":
    unittest.main()
