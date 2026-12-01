"""Exercita o aplicativo como um usuário, sem abrir janelas na tela, em pasta temporária."""
import os
import shutil
import sys
import tempfile
import traceback
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QModelIndex, QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QMessageBox

from financeiro.armazenamento import ErroPersistencia, Repositorio
from financeiro.dominio import ENTRADA, MOVIMENTACAO, SAIDA, Transacao
from financeiro.ui.dialogos import DialogoTransacao
from financeiro.ui.janela import JanelaPrincipal, criar_aplicacao
from financeiro.ui.tema import T

app = criar_aplicacao(["testes"])
excecoes_em_slots = []
sys.excepthook = lambda tipo, valor, rastro: excecoes_em_slots.append("".join(traceback.format_exception(tipo, valor, rastro)))


class TesteInterface(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        excecoes_em_slots.clear()
        self.addCleanup(lambda: self.assertEqual(excecoes_em_slots, [], "Exceção não tratada em slot do Qt"))
        self.repo = Repositorio(self.pasta)
        self.repo.adicionar([
            Transacao("Salário", 3000, ENTRADA, date(2026, 1, 5), "Bolsa", "", "", "Picpay"),
            Transacao("Mercado", 400, SAIDA, date(2026, 1, 8), "Supermercado", "Essencial", "Nu"),
            Transacao("Gasolina", 200, SAIDA, date(2026, 1, 9), "Carro", "Não essencial", "Inter"),
            Transacao("Fatura", 100, MOVIMENTACAO, date(2026, 1, 9), "", "", "Picpay", "Nu"),
            Transacao("Mercado", 500, SAIDA, date(2025, 12, 8), "Supermercado", "Essencial", "Nu"),
        ])
        T.aplicar("claro")
        self.janela = JanelaPrincipal(self.repo)
        self.janela.show()
        self.addCleanup(self.janela.deleteLater)
        self.addCleanup(self.janela.close)
        self.estado = self.janela.estado

    def dialogo(self, **kw):
        d = DialogoTransacao(self.estado, self.janela, **kw)
        self.addCleanup(d.deleteLater)
        return d

    def test_abre_no_ultimo_mes_com_dados(self):
        self.assertEqual(self.estado.periodo, (2026, 1))
        self.assertEqual(self.janela.painel.kpi_entradas._numero, 3000)
        self.assertEqual(self.janela.painel.kpi_saidas._numero, 600)

    def test_todas_as_paginas_nos_dois_temas(self):
        for tema in ("claro", "escuro"):
            self.janela.definir_tema(tema)
            for i in range(len(self.janela.paginas)):
                self.janela.ir_para(i, animar=False)
                QTest.qWait(10)
                self.assertFalse(self.janela.grab().isNull())

    def test_navegar_entre_meses_atualiza_painel(self):
        self.estado.avancar(-1)
        self.assertEqual(self.janela.painel.kpi_saidas._numero, 500)
        self.janela.painel.fluxo.mes_clicado.emit(2026, 1)
        self.assertEqual(self.estado.periodo, (2026, 1))

    def test_lancar_pelo_formulario(self):
        d = self.dialogo(tipo=SAIDA)
        d.nome.setText("Padaria")
        d.valor.setText("12.50")
        self.assertIn("12,50", d.campo_valor.ajuda.text())
        d.categoria.setEditText("Refeição")
        d.origem.setEditText("nu")
        d.data.setDate(date(2026, 1, 20))
        d._confirmar(fechar=True)
        linha = self.repo.df[self.repo.df["Nome"] == "Padaria"].iloc[0]
        self.assertEqual(linha["Valor"], 12.5)
        self.assertEqual(linha["Saída de"], "Nu")
        self.assertIn("Refeição", self.repo.categorias())
        self.assertEqual(self.janela.painel.kpi_saidas._numero, 612.5)

    def test_formulario_recusa_dados_invalidos(self):
        d = self.dialogo(tipo=SAIDA)
        d.valor.setText("abc")
        antes = len(self.repo.df)
        d._confirmar(fechar=True)
        self.assertEqual(len(self.repo.df), antes)
        self.assertTrue(d.campo_nome.erro.text())
        self.assertTrue(d.campo_valor.erro.text())

    def test_movimentacao_para_mesma_conta_recusada(self):
        d = self.dialogo(tipo=MOVIMENTACAO)
        d.nome.setText("x")
        d.valor.setText("10")
        d.origem.setEditText("Nu")
        d.destino.setEditText("nu")
        antes = len(self.repo.df)
        d._confirmar(fechar=True)
        self.assertEqual(len(self.repo.df), antes)
        self.assertTrue(d.campo_destino.erro.text())

    def test_descricao_conhecida_preenche_o_resto(self):
        d = self.dialogo(tipo=SAIDA)
        d._aplicar_sugestao("gasolina")
        self.assertEqual(d.categoria.currentText(), "Carro")
        self.assertEqual(d.origem.currentText(), "Inter")
        self.assertEqual(d.classificacao.currentText(), "Não essencial")

    def test_repetir_cria_parcelas(self):
        d = self.dialogo(tipo=SAIDA)
        d.nome.setText("Curso")
        d.valor.setText("100")
        d.categoria.setEditText("Educação")
        d.origem.setEditText("Nu")
        d.data.setDate(date(2026, 1, 31))
        d.repetir.setValue(3)
        d._confirmar(fechar=True)
        novos = self.repo.df[self.repo.df["Nome"].str.startswith("Curso")]
        self.assertEqual(list(novos["Nome"]), ["Curso (1/3)", "Curso (2/3)", "Curso (3/3)"])
        self.assertEqual(novos.iloc[1]["_data"].date(), date(2026, 2, 28))
        self.repo.desfazer()
        self.assertFalse(self.repo.df["Nome"].str.startswith("Curso").any())

    def test_salvar_e_adicionar_outra_mantem_conta_e_data(self):
        d = self.dialogo(tipo=SAIDA)
        d.nome.setText("A")
        d.valor.setText("1")
        d.categoria.setEditText("X")
        d.origem.setEditText("Inter")
        d.data.setDate(date(2026, 1, 20))
        d._confirmar(fechar=False)
        self.assertEqual(d.nome.text(), "")
        self.assertEqual(d.origem.currentText(), "Inter")
        self.assertEqual(d.data.date().day(), 20)

    def test_erro_ao_salvar_mantem_formulario_aberto(self):
        d = self.dialogo(tipo=SAIDA)
        d.nome.setText("A")
        d.valor.setText("1")
        d.categoria.setEditText("X")
        d.origem.setEditText("Nu")
        with mock.patch.object(self.repo, "adicionar", side_effect=ErroPersistencia("Excel aberto")), \
                mock.patch.object(QMessageBox, "critical") as alerta:
            d._confirmar(fechar=True)
        alerta.assert_called_once()
        self.assertEqual(d.nome.text(), "A")

    def test_editar_transacao_existente(self):
        id_ = int(self.repo.df[self.repo.df["Nome"] == "Gasolina"].iloc[0]["_id"])
        base = self.repo.obter(id_)
        d = self.dialogo(tipo=base.tipo, id_transacao=id_, base=base)
        self.assertEqual(d.valor.text(), "200,00")
        d.valor.setText("250")
        d._confirmar(fechar=True)
        self.assertEqual(self.repo.obter(id_).valor, 250)

    def test_filtros_da_tabela(self):
        self.janela.ir_para(1, animar=False)
        t = self.janela.transacoes
        self.assertEqual(t.modelo.rowCount(), 4)
        t.tipo.selecionar(SAIDA)
        t.aplicar_filtros()
        self.assertEqual(t.modelo.rowCount(), 2)
        t.limpar_filtros()
        t.busca.setText("gaso")
        t.aplicar_filtros()
        self.assertEqual(t.modelo.rowCount(), 1)
        t.limpar_filtros()
        t.periodo.setCurrentIndex(2)
        self.assertEqual(t.modelo.rowCount(), 5)

    def test_busca_ignora_acento_e_encontra_valor(self):
        self.janela.ir_para(1, animar=False)
        t = self.janela.transacoes
        t.busca.setText("salario")
        t.aplicar_filtros()
        self.assertEqual(t.modelo.rowCount(), 1)
        t.busca.setText("400,00")
        t.aplicar_filtros()
        self.assertEqual(t.modelo.rowCount(), 1)

    def test_ordenar_coluna_de_valor(self):
        self.janela.ir_para(1, animar=False)
        t = self.janela.transacoes
        t.modelo.sort(5, Qt.DescendingOrder)
        self.assertEqual(t.modelo.linhas[0]["nome"], "Salário")
        t.modelo.sort(5, Qt.AscendingOrder)
        self.assertEqual(t.modelo.linhas[0]["nome"], "Mercado")

    def test_apagar_e_desfazer(self):
        self.janela.ir_para(1, animar=False)
        t = self.janela.transacoes
        t.tabela.selectRow(0)
        nome = t.modelo.linhas[0]["nome"]
        t.apagar()
        self.assertFalse((self.repo.df["Nome"] == nome).any())
        self.assertEqual(t.modelo.rowCount(), 3)
        self.janela.desfazer()
        self.assertTrue((self.repo.df["Nome"] == nome).any())
        self.assertEqual(t.modelo.rowCount(), 4)

    def test_ranking_abre_transacoes_filtradas(self):
        self.janela.painel.ranking.item_clicado.emit("Carro")
        self.assertIs(self.janela.pilha.currentWidget(), self.janela.transacoes)
        self.assertEqual(self.janela.transacoes.modelo.rowCount(), 1)

    def test_mapa_de_calor_vai_ao_mes_e_categoria(self):
        self.janela.ir_para(2, animar=False)
        self.janela.relatorios.abrir_celula.emit("Supermercado", 2025, 12)
        self.assertEqual(self.estado.periodo, (2025, 12))
        self.assertEqual(self.janela.transacoes.modelo.rowCount(), 1)

    def test_orcamento_digitado_persiste(self):
        self.janela.ir_para(3, animar=False)
        QTest.qWait(10)
        linha = self.janela.orcamentos.linhas.itemAt(0).widget()
        linha.campo.setText("1.000,00")
        linha._salvar()
        self.assertEqual(Repositorio(self.pasta).config["orcamentos"][linha.categoria], 1000.0)

    def test_recorrencia_lanca_mes(self):
        self.repo.salvar_recorrente({"nome": "Aluguel", "valor": 990, "tipo": SAIDA, "dia": 5, "categoria": "Moradia",
                                     "tipo_saida": "Essencial", "saida_de": "Nu", "entrada_em": ""})
        self.janela.ir_para(4, animar=False)
        self.janela.recorrencias.atualizar()
        self.assertIn("Lançar 1", self.janela.recorrencias.btn_lancar.text())
        self.janela.recorrencias.lancar_pendentes()
        self.assertEqual(self.janela.recorrencias.btn_lancar.text(), "Tudo lançado")
        self.assertTrue((self.repo.df["Nome"] == "Aluguel").any())

    def test_importar_responde_lembra_e_nao_repete(self):
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-03-05,Loja Nova,"10,00"\n2026-03-07,Loja Nova,"20,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        self.assertEqual(len(pagina.grupos), 1)  # mesma loja: uma pergunta só
        self.assertEqual(pagina.b_lancar.text(), "Lançar 0")
        pagina.categoria.setEditText("Casa")
        pagina.subcategoria.setEditText("Compras para a casa")
        self.assertEqual(pagina.lista.item(0, 0).text(), "✓")
        self.assertEqual(pagina.b_lancar.text(), "Lançar 2")
        antes = len(self.repo.df)
        pagina.lancar()
        self.assertEqual(len(self.repo.df), antes + 2)
        self.assertEqual(set(self.repo.df.tail(2)["Subcategoria"]), {"Compras para a casa"})
        self.assertIn("S:loja nova", self.repo.conhecimento["regras"])
        # mesmo arquivo: nada de novo
        pagina.processar([str(arq)])
        self.assertEqual(pagina.b_lancar.text(), "Lançar 0")
        pagina.descartar()
        # mesma loja em outro mês: lança sozinho
        arq2 = self.pasta / "nu2.csv"
        arq2.write_text('date,title,amount\n2026-04-05,LOJA NOVA,"33,00"\n', encoding="utf-8")
        pagina.processar([str(arq2)])
        self.assertEqual(pagina.grupos, [])
        self.assertEqual(pagina.b_lancar.text(), "Lançar 1")
        pagina.lancar()
        self.assertEqual(self.repo.df.iloc[-1]["Categoria"], "Casa")
        self.janela.desfazer()
        self.assertNotEqual(self.repo.df.iloc[-1]["Valor"], 33.0)

    def test_importar_cria_categoria_e_subcategoria_novas(self):
        from PyQt5.QtWidgets import QDialog
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-03-05,Petshop Bicho,"80,00"\n2026-03-09,Outro Petshop,"40,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        pagina.lista.selectRow(0)
        respostas = []

        def responder(dialogo):
            respostas.append(dialogo.nome.text())  # o que veio pré-preenchido
            dialogo.nome.setText(nomes.pop(0))
            return QDialog.Accepted

        nomes = ["Pets", "Ração"]
        pagina.categoria.setEditText("Pets")  # digitado, ainda não existe: sugere o próprio texto
        with mock.patch("financeiro.ui.importar.DialogoNome.exec_", new=responder):
            pagina.nova_categoria()
            pagina.nova_subcategoria()
        self.assertEqual(respostas, ["Pets", ""])
        self.assertIn("Pets", self.repo.categorias_cadastradas)
        self.assertEqual((pagina.categoria.currentText(), pagina.subcategoria.currentText()), ("Pets", "Ração"))
        # A subcategoria nova aparece também para as outras descrições da mesma categoria.
        pagina.lista.selectRow(1)
        pagina.categoria.setEditText("pets")
        self.assertIn("Ração", [pagina.subcategoria.itemText(i) for i in range(pagina.subcategoria.count())])
        # Categoria já existente com outra grafia: reaproveita, não duplica.
        nomes = ["PETS"]
        with mock.patch("financeiro.ui.importar.DialogoNome.exec_", new=responder):
            pagina.nova_categoria()
        self.assertEqual(sum(c.casefold() == "pets" for c in self.repo.categorias_cadastradas), 1)
        self.assertEqual(pagina.categoria.currentText(), "Pets")
        pagina.descartar()

    def test_importar_varias_de_uma_vez_e_proxima(self):
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-03-05,Loja A,"30,00"\n2026-03-06,Loja B,"20,00"\n2026-03-07,Loja C,"10,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        self.assertEqual(pagina.lista.rowCount(), 3)
        pagina.lista.selectRow(0)
        pagina.lista.setRangeSelected(__import__("PyQt5.QtWidgets", fromlist=["x"]).QTableWidgetSelectionRange(0, 0, 1, 3), True)
        self.assertEqual(len(pagina._selecionados()), 2)
        pagina.categoria.setEditText("Outros")
        self.assertTrue(pagina.grupos[0].respondido() and pagina.grupos[1].respondido())
        self.assertEqual(pagina.grupos[1].nome, "Loja B")  # cada uma mantém o próprio nome
        self.assertFalse(pagina.grupos[2].respondido())
        pagina.proxima()
        self.assertEqual(pagina._selecionados(), [pagina.grupos[2]])
        pagina.lancar()
        self.assertEqual(len(self.repo.df[self.repo.df["Categoria"] == "Outros"]), 2)
        self.assertNotIn("S:loja c", self.repo.conhecimento["regras"])

    def test_categoria_sugere_a_classificacao_usual(self):
        self.repo.adicionar([Transacao("A", 10, SAIDA, date(2026, 3, 5), "Oficina", "Essencial", "Nu"),
                             Transacao("B", 10, SAIDA, date(2026, 3, 6), "Oficina", "Essencial", "Nu"),
                             Transacao("C", 10, SAIDA, date(2026, 3, 7), "Oficina", "Não essencial", "Nu")])
        self.assertEqual(self.repo.classe_usual("Oficina"), "Essencial")
        self.assertEqual(self.repo.classe_usual("Nunca usada"), "")
        d = DialogoTransacao(self.estado, self.janela)
        self.addCleanup(d.deleteLater)
        d.classificacao.setCurrentText("Não essencial")
        d.categoria.setEditText("Oficina")
        self.assertEqual(d.classificacao.currentText(), "Essencial")
        d.classificacao.setCurrentText("Investimento")  # escolha do usuário não é trocada
        d._manual.add("classificacao")
        d.categoria.setEditText("Oficina ")
        self.assertEqual(d.classificacao.currentText(), "Investimento")

    def test_importar_categoria_sugere_a_classificacao_usual(self):
        self.repo.adicionar(Transacao("A", 10, SAIDA, date(2026, 3, 5), "Oficina", "Essencial", "Nu"))
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-04-05,Loja nova,"30,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        pagina.categoria.setEditText("Oficina")
        pagina.nome.setText("Loja nova")
        pagina.lancar()
        self.assertEqual(self.repo.df.iloc[-1]["Tipo de Saída"], "Essencial")

    def test_importar_ignorar_e_movimentacao(self):
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-03-05,Loja A,"30,00"\n2026-03-06,Loja B,"20,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        antes = len(self.repo.df)
        pagina.tipo.setCurrentIndex(pagina.tipo.findData("Ignorar"))
        self.assertFalse(pagina.c_cat.isVisible())
        pagina.lista.selectRow(1)
        pagina.tipo.setCurrentIndex(pagina.tipo.findData(MOVIMENTACAO))
        self.assertEqual(pagina.b_lancar.text(), "Lançar 0")
        pagina.conta.setEditText("Picpay")
        self.assertEqual(pagina.b_lancar.text(), "Lançar 1")
        pagina.lancar()
        self.assertEqual(len(self.repo.df), antes + 1)
        linha = self.repo.df.iloc[-1]
        self.assertEqual((linha["Saída de"], linha["Entrada em"]), ("Nu", "Picpay"))
        self.assertEqual(self.repo.conhecimento["regras"]["S:loja a"]["tipo"], "Ignorar")

    def _importar_com_conflito(self):
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        self.repo.adicionar(Transacao("Mercado manual", 400, SAIDA, date(2026, 3, 6), "Supermercado", "Essencial", "Nu", "", "Feira"))
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-03-05,Sempre Vale Lj,"400,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        return pagina, str(arq)

    def test_conflito_avisa_e_abre_na_aba_certa(self):
        pagina, _ = self._importar_com_conflito()
        self.assertEqual(pagina.filtro.atual(), "ja_lancado")
        self.assertTrue(pagina.b_conflito.isVisible())
        self.assertIn("Mercado manual", pagina.tabela.item(0, 2).text())
        self.assertEqual(pagina.tabela.item(0, 3).text(), "Falta decidir")
        self.assertIn("1 conflito", pagina.resumo.text())

    def test_conflito_sem_decisao_pergunta_antes_de_gravar(self):
        pagina, _ = self._importar_com_conflito()
        antes = len(self.repo.df)
        with mock.patch.object(pagina, "_perguntar_conflitos", return_value="") as pergunta:
            pagina.lancar()
        pergunta.assert_called_once_with(1)
        self.assertEqual(len(self.repo.df), antes)  # voltou para revisar: nada gravado
        self.assertTrue(pagina.b_conflito.isVisible())

    def test_conflito_manter(self):
        pagina, arq = self._importar_com_conflito()
        antes = len(self.repo.df)
        pagina.decidir("manter")
        pagina.lancar()
        self.assertEqual(len(self.repo.df), antes)
        self.assertEqual(self.repo.df.iloc[-1]["Nome"], "Mercado manual")
        pagina.processar([arq])  # já decidido: não pergunta de novo
        self.assertEqual(pagina.plano.por_estado("ja_lancado"), [])

    def test_conflito_substituir_troca_a_linha_e_desfaz(self):
        pagina, _ = self._importar_com_conflito()
        antes = len(self.repo.df)
        pagina.decidir("substituir")
        self.assertEqual(pagina.b_lancar.text(), "Lançar 1")
        pagina.lancar()
        self.assertEqual(len(self.repo.df), antes)
        # Data e valor vêm do extrato; nome e categoria dados pelo usuário são mantidos
        linhas = self.repo.df[self.repo.df["Nome"] == "Mercado manual"]
        self.assertEqual(len(linhas), 1)
        linha = linhas.iloc[0]
        self.assertEqual((linha["Dia"], linha["Categoria"], linha["Subcategoria"], linha["Valor"]), (5, "Supermercado", "Feira", 400.0))
        self.janela.desfazer()
        linhas = self.repo.df[self.repo.df["Nome"] == "Mercado manual"]
        self.assertEqual(list(linhas["Dia"]), [6])

    def test_conflito_adicionar_duplicado(self):
        pagina, _ = self._importar_com_conflito()
        antes = len(self.repo.df)
        pagina.decidir("duplicar")
        pagina.lancar()
        self.assertEqual(len(self.repo.df), antes + 1)
        self.assertTrue((self.repo.df["Nome"] == "Mercado manual").any())

    def test_conflito_decide_por_selecao(self):
        pagina = self.janela.importar
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        self.repo.adicionar([Transacao("A", 11, SAIDA, date(2026, 3, 5), "X", "Essencial", "Nu"), Transacao("B", 22, SAIDA, date(2026, 3, 5), "X", "Essencial", "Nu")])
        arq = self.pasta / "nu.csv"
        arq.write_text('date,title,amount\n2026-03-05,Loja,"11,00"\n2026-03-05,Outra,"22,00"\n', encoding="utf-8")
        pagina.processar([str(arq)])
        pagina.tabela.selectRow(0)
        pagina.decidir("duplicar")
        decisoes = sorted(l.decisao for l in pagina.plano.por_estado("ja_lancado"))
        self.assertEqual(decisoes, ["", "duplicar"])
        pagina.tabela.clearSelection()
        pagina.decidir("manter")  # só as pendentes: não mexe na já decidida
        self.assertEqual(sorted(l.decisao for l in pagina.plano.por_estado("ja_lancado")), ["duplicar", "manter"])

    def test_importar_arquivo_ruim_avisa_sem_quebrar(self):
        pagina = self.janela.importar
        arq = self.pasta / "x.csv"
        arq.write_text("nada,a,ver\n", encoding="utf-8")
        pagina.processar([str(arq)])
        self.assertIn("não reconhecido", pagina.arquivos.text())

    def test_pagina_de_regras(self):
        pagina = self.janela.importar
        self.repo.conhecimento["regras"]["S:loja"] = {"tipo": SAIDA, "categoria": "A", "nome": "Loja", "usos": 2}
        self.janela.ir_para(self.janela.paginas.index((pagina, "enviar")), animar=False)
        pagina.modo.selecionar("regras")
        pagina.pilha.setCurrentWidget(pagina.v_regras)
        pagina._carregar_regras()
        self.assertEqual(pagina.t_regras.rowCount(), 1)
        pagina.t_regras.selectRow(0)
        pagina._remover_regra()
        self.assertEqual(self.repo.conhecimento["regras"], {})

    def test_toast_aparece_e_oferece_desfazer(self):
        self.estado.aviso.emit("Feito", True)
        self.assertTrue(self.janela.toast.isVisible())
        self.assertTrue(self.janela.toast.acao.isVisible())

    def test_alteracao_externa_recarrega_ao_ativar(self):
        outro = Repositorio(self.pasta)
        QTest.qWait(20)
        outro.adicionar(Transacao("Externa", 7, SAIDA, date(2026, 1, 2), "A", "Essencial", "Nu"))
        self.assertTrue(self.repo.mudou_externamente())
        self.repo.recarregar()
        self.estado.dados_mudaram.emit()
        self.assertTrue((self.repo.df["Nome"] == "Externa").any())

    def test_hover_nos_graficos_nao_falha(self):
        painel = self.janela.painel
        for grafico in (painel.fluxo, painel.ranking, painel.perfil):
            grafico.resize(600, max(grafico.height(), 280))
            QTest.mouseMove(grafico, QPoint(grafico.width() - 40, 60))
            QTest.qWait(5)
            self.assertFalse(grafico.grab().isNull())

    def test_tabela_sem_indice_invalido(self):
        self.assertIsNone(self.janela.transacoes.modelo.data(QModelIndex()))


if __name__ == "__main__":
    unittest.main()
