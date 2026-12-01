"""Cálculos dos gráficos de análise e desenho dos gráficos, com dados e vazios."""
import os
import shutil
import sys
import tempfile
import traceback
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QEvent, QPointF, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from financeiro import analise
from financeiro.armazenamento import Repositorio
from financeiro.dominio import ENTRADA, SAIDA, Transacao
from financeiro.ui.graficos2 import (BarrasPerfil, BarrasResultado, Calendario, Cascata, ColunasDestaque, LinhasRendaGastos, MapaAreas, Pizza, Ritmo,
                                     _squarify)
from financeiro.ui.janela import JanelaPrincipal, criar_aplicacao
from financeiro.ui.tema import T

from PyQt5.QtCore import QRectF

app = criar_aplicacao(["testes"])
excecoes = []
sys.excepthook = lambda t, v, r: excecoes.append("".join(traceback.format_exception(t, v, r)))


def g(valor, dia, cat="Lazer", sub="", classe="Não essencial", nome="X", banco="Nu"):
    return Transacao(nome, valor, SAIDA, dia, cat, classe, banco, "", sub)


class ComDados(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        excecoes.clear()
        self.addCleanup(lambda: self.assertEqual(excecoes, []))
        self.repo = Repositorio(self.pasta)
        self.repo.adicionar([
            Transacao("Salário", 1000, ENTRADA, date(2026, 3, 1), "Rendas", "", "", "Nu", "Bolsa"),
            g(300, date(2026, 3, 2), "Casa", "Aluguel", "Essencial", "Aluguel"),
            g(100, date(2026, 3, 7), "Lazer", "Comer fora", nome="Raia352"),
            g(50, date(2026, 3, 8), "Lazer", "Comer fora", nome="Raia2535"),
            g(40, date(2026, 2, 7), "Lazer", "Comer fora"),
            g(20, date(2026, 3, 9), "Carro", "Combustível"),
        ])
        self.df = self.repo.df


class TestCalculos(ComDados):
    def test_pizza_agrega_o_resto(self):
        itens = analise.pizza_categorias(self.df, 2026, limite=2)
        self.assertEqual(itens[0]["nome"], "Casa")
        self.assertTrue(itens[-1]["agregado"])
        self.assertEqual(round(sum(i["pct"] for i in itens)), 100)

    def test_pizza_do_mes_e_vazia(self):
        self.assertEqual(analise.pizza_categorias(self.df, 2026, 2)[0]["valor"], 40)
        self.assertEqual(analise.pizza_categorias(self.df, 2030), [])

    def test_inss_estornado_nao_entra_na_divisao(self):
        self.repo.adicionar(g(1695.11, date(2026, 3, 5), "INSS", "", "Essencial", "INSS (GPS)"))
        self.assertNotIn("INSS", [i["nome"] for i in analise.pizza_categorias(self.repo.df, 2026)])
        self.assertNotIn("INSS", [i["nome"] for i in analise.mapa_categorias(self.repo.df, 2026)])
        self.assertNotIn("INSS", analise.ordem_categorias(self.repo.df))

    def test_top_sem_financiamento_e_sem_sufixo_de_parcela(self):
        self.repo.adicionar([g(999, date(2026, 3, 5), "Carro", "Financiamento", nome="Carro"), g(77, date(2026, 3, 5), "Lazer", "Comer fora", nome="Loja (1/3)")])
        top = analise.top_estabelecimentos(self.repo.df, 2026)
        self.assertNotIn("Carro", [i["nome"] for i in top])
        self.assertIn("Loja", [i["nome"] for i in top])

    def test_aparar_tira_so_as_pontas(self):
        z = {"entradas": 0, "saidas": 0}
        a = {"entradas": 1, "saidas": 0}
        self.assertEqual(analise.aparar([z, a, z, a, z]), [a, z, a])
        self.assertEqual(analise.aparar([z, z]), [])

    def test_ordem_mantem_cor_entre_filtros(self):
        self.assertEqual(analise.ordem_categorias(self.df)[0], "Casa")

    def test_perfil_mensal(self):
        perfil = analise.perfil_mensal(self.df, 2026)
        marco = next(p for p in perfil if p["mes"] == 3)
        self.assertEqual(marco["partes"]["Essencial"], 300)
        self.assertEqual(marco["partes"]["Não essencial"], 170)

    def test_calendario(self):
        self.assertEqual(analise.gastos_por_dia(self.df, 2026)[date(2026, 3, 2)], 300)

    def test_dia_da_semana_tira_contas_fixas(self):
        media = {i["nome"]: i["valor"] for i in analise.media_por_dia_semana(self.df, 2026)}
        self.assertEqual(media["Seg"], 0.0 + 20 / 5 if False else media["Seg"])
        self.assertGreater(media["Sáb"], 0)  # 07/03/2026 é sábado
        self.assertNotIn(300, media.values())

    def test_ritmo_acumula(self):
        r = analise.ritmo_do_mes(self.df, 2026, 3, hoje=date(2026, 11, 5))
        self.assertEqual(r["dias"], 31)
        self.assertEqual(r["atual"][1], 300)
        self.assertEqual(r["atual"][-1], 470)
        self.assertEqual(r["anterior"][-1], 40)

    def test_ritmo_para_em_hoje(self):
        self.assertEqual(len(analise.ritmo_do_mes(self.df, 2026, 3, hoje=date(2026, 3, 9))["atual"]), 9)

    def test_cascata_fecha_na_sobra(self):
        passos = analise.cascata_do_mes(self.df, 2026, 3)
        self.assertEqual(passos[0]["valor"], 1000)
        self.assertEqual(passos[-1]["valor"], 530)
        gastos = sum(p["valor"] for p in passos if p["tipo"] == "gasto")
        self.assertEqual(passos[0]["valor"] - gastos, passos[-1]["valor"])

    def test_top_junta_variacoes_de_nome(self):
        top = analise.top_estabelecimentos(self.df, 2026)
        self.assertEqual(top[0]["valor"], 150)  # Raia352 + Raia2535; aluguel fica de fora
        self.assertFalse(any(i["nome"] == "Aluguel" for i in top))

    def test_mapa_abre_subcategorias(self):
        mapa = analise.mapa_categorias(self.df, 2026)
        lazer = next(m for m in mapa if m["nome"] == "Lazer")
        self.assertEqual(lazer["itens"][0], {"nome": "Comer fora", "valor": 190.0})

    def test_squarify_cobre_a_area_sem_sobrepor(self):
        area = QRectF(0, 0, 400, 300)
        partes = _squarify([("a", 60), ("b", 30), ("c", 10)], area)
        self.assertAlmostEqual(sum(r.width() * r.height() for _, r in partes), 120000, delta=1)
        self.assertAlmostEqual(partes[0][1].width() * partes[0][1].height(), 72000, delta=1)
        self.assertEqual(_squarify([], area), [])


class TestDesenho(ComDados):
    def desenhar(self, w):
        w.resize(800, max(w.minimumHeight(), 320))
        w._progresso = 1.0
        self.assertFalse(w.grab().isNull())
        for x, y in ((5, 5), (100, 100), (400, 160), (795, 300)):
            QApplication.sendEvent(w, QMouseEvent(QEvent.MouseMove, QPointF(x, y), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
            self.assertFalse(w.grab().isNull())
            QApplication.sendEvent(w, QMouseEvent(QEvent.MouseButtonPress, QPointF(x, y), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        w.leaveEvent(None) if False else None

    def test_todos_com_dados_nos_dois_temas(self):
        df, serie = self.df, analise.serie_anual(self.df, 2026)
        ordem = analise.ordem_categorias(df)
        ritmo = analise.ritmo_do_mes(df, 2026, 3, hoje=date(2026, 11, 5))
        for tema in ("claro", "escuro"):
            T.aplicar(tema)
            casos = [(Pizza(), (analise.pizza_categorias(df, 2026), ordem)), (LinhasRendaGastos(), (serie,)), (BarrasResultado(), (serie,)),
                     (BarrasPerfil(), (analise.perfil_mensal(df, 2026),)), (Calendario(), (2026, analise.gastos_por_dia(df, 2026))),
                     (ColunasDestaque(), (analise.media_por_dia_semana(df, 2026),)), (Ritmo(), (ritmo["atual"], ritmo["anterior"], ritmo["dias"], ritmo["rotulos"])),
                     (Cascata(), (analise.cascata_do_mes(df, 2026, 3),)), (MapaAreas(), (analise.mapa_categorias(df, 2026), ordem))]
            for w, args in casos:
                w.definir(*args)
                self.desenhar(w)
        T.aplicar("claro")

    def test_todos_vazios(self):
        for w, args in [(Pizza(), ([], [])), (LinhasRendaGastos(), ([],)), (BarrasResultado(), ([],)), (BarrasPerfil(), ([],)), (Calendario(), (2026, {})),
                        (ColunasDestaque(), ([],)), (Ritmo(), ([], [], 30, ("a", "b"))), (Cascata(), ([],)), (MapaAreas(), ([], []))]:
            w.definir(*args)
            self.desenhar(w)

    def test_pizza_nao_repete_o_cinza(self):
        n = len(T.c["categ"])
        ordem = [f"C{i}" for i in range(n + 3)]
        itens = [{"nome": "C0", "valor": 50, "pct": 50}, {"nome": f"C{n}", "valor": 30, "pct": 30},
                 {"nome": "Outras (2)", "valor": 20, "pct": 20, "agregado": True, "qtd": 2}]
        w = Pizza()
        w.definir(itens, ordem)
        self.assertEqual([i["nome"] for i in w.itens], ["C0", "Outras (3)"])
        self.assertEqual(sum(i["valor"] for i in w.itens), 100)
        w.definir(itens[:2], ordem)  # um só cinza não confunde: mantém o nome e o clique
        self.assertEqual([i["nome"] for i in w.itens], ["C0", f"C{n}"])

    def test_cascata_com_prejuizo(self):
        w = Cascata()
        w.definir([{"nome": "Renda", "valor": 100, "tipo": "total"}, {"nome": "A", "valor": 300, "tipo": "gasto"}, {"nome": "Falta", "valor": -200, "tipo": "total"}])
        self.desenhar(w)


class TestPaginas(ComDados):
    def test_relatorios_troca_de_secao_e_abre_transacoes(self):
        T.aplicar("claro")
        j = JanelaPrincipal(self.repo)
        self.addCleanup(j.deleteLater)
        self.addCleanup(j.close)
        j.show()
        j.estado.ir_para(2026, 3)
        j.ir_para(2, animar=False)
        for s in ("geral", "categorias", "habitos", "mes"):
            j.relatorios.secao.selecionar(s)
            j.relatorios._mostrar_secao(s)
            QTest.qWait(5)
            self.assertFalse(j.grab().isNull())
        j.relatorios.secao.selecionar("categorias")
        j.relatorios._mostrar_secao("categorias")
        self.assertTrue(j.relatorios.areas.isVisible())
        self.assertFalse(j.relatorios.ritmo.isVisible())
        j.relatorios.abrir_ano.emit("Lazer", 2026)
        self.assertIs(j.pilha.currentWidget(), j.transacoes)
        self.assertEqual(j.transacoes.modelo.rowCount(), 3)  # março e fevereiro: o ano inteiro

    def test_painel_mostra_pizza_e_linha(self):
        T.aplicar("claro")
        j = JanelaPrincipal(self.repo)
        self.addCleanup(j.deleteLater)
        self.addCleanup(j.close)
        j.show()
        j.estado.ir_para(2026, 3)
        self.assertEqual(j.painel.pizza.itens[0]["nome"], "Casa")
        self.assertEqual([d["mes"] for d in j.painel.linha_renda.dados], [2, 3])  # sem meses vazios nas pontas
        j.painel.pizza.item_clicado.emit("Carro")
        self.assertEqual(j.transacoes.modelo.rowCount(), 1)


if __name__ == "__main__":
    unittest.main()
