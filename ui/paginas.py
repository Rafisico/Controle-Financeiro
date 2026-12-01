"""As páginas do aplicativo. Cada uma recalcula só quando está visível."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from PyQt5.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMenu, QPushButton, QScrollArea, QShortcut, QStackedWidget, QTableView, QVBoxLayout,
                             QWidget)

from .. import __autor__, __version__, analise
from ..armazenamento import ErroPersistencia
from ..dominio import (ENTRADA, MESES_CURTOS, MOVIMENTACAO, SAIDA, formatar_brl, formatar_pct, parse_valor,
                       rotulo_periodo, sem_acento, somar_meses)
from .componentes import (Cartao, CartaoKPI, Estado, EstadoVazio, IconeStatus, Segmentado, botao, rotulo, separador)
from .dialogos import DialogoNome, DialogoSubstituir, DialogoTransacao, combo_editavel, confirmar
from .graficos import BarraSegmentada, BarrasFluxo, BarrasRanking, LinhaSaldo, MapaCalor, Medidor
from .graficos2 import BarrasPerfil, BarrasResultado, Calendario, Cascata, ColunasDestaque, LinhasRendaGastos, MapaAreas, Pizza, Ritmo
from .tema import T, fonte, pixmap_icone


def limpar_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout():
            limpar_layout(item.layout())


class Pagina(QWidget):
    titulo = ""
    subtitulo = ""
    usa_periodo = True

    def __init__(self, estado: Estado, parent=None):
        super().__init__(parent)
        self.estado = estado
        self.repo = estado.repo
        self._sujo = True
        self._primeira = True
        estado.dados_mudaram.connect(self.marcar)
        estado.periodo_mudou.connect(self.marcar)

    def marcar(self) -> None:
        self._sujo = True
        if self.isVisible():
            self.atualizar_se_preciso()

    def atualizar_se_preciso(self) -> None:
        if self._sujo:
            self._sujo = False
            self.atualizar()

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        self.atualizar_se_preciso()

    def atualizar(self) -> None:
        raise NotImplementedError


class PaginaRolavel(Pagina):
    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        externo = QVBoxLayout(self)
        externo.setContentsMargins(0, 0, 0, 0)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        conteudo = QWidget()
        self.layout_conteudo = QVBoxLayout(conteudo)
        self.layout_conteudo.setContentsMargins(28, 4, 28, 28)
        self.layout_conteudo.setSpacing(16)
        rolagem.setWidget(conteudo)
        externo.addWidget(rolagem)


# ====================================================================== Painel
class PaginaPainel(PaginaRolavel):
    titulo = "Painel"
    abrir_categoria = pyqtSignal(str)
    abrir_transacao = pyqtSignal(int)
    ir_orcamentos = pyqtSignal()
    ir_contas = pyqtSignal()

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        self.faixa = QWidget()
        faixa_l = QHBoxLayout(self.faixa)
        faixa_l.setContentsMargins(0, 0, 0, 0)
        self.faixa_texto = rotulo("", "sub")
        self.faixa_acao = botao("Ir para o mês atual", tipo="link")
        faixa_l.addWidget(self.faixa_texto)
        faixa_l.addSpacing(6)
        faixa_l.addWidget(self.faixa_acao)
        faixa_l.addStretch()
        self.layout_conteudo.addWidget(self.faixa)
        self.faixa_acao.clicked.connect(self._ir_mes_atual)

        kpis = QGridLayout()
        kpis.setSpacing(14)
        self.kpi_entradas = CartaoKPI("Entradas")
        self.kpi_saidas = CartaoKPI("Gastos")
        self.kpi_resultado = CartaoKPI("Resultado do mês")
        self.kpi_comprometimento = CartaoKPI("Entradas comprometidas")
        for i, k in enumerate((self.kpi_entradas, self.kpi_saidas, self.kpi_resultado, self.kpi_comprometimento)):
            kpis.addWidget(k, 0, i)
            kpis.setColumnStretch(i, 1)
        self.layout_conteudo.addLayout(kpis)

        grade = QGridLayout()
        grade.setSpacing(14)
        grade.setColumnStretch(0, 3)
        grade.setColumnStretch(1, 2)

        c_fluxo = Cartao("Fluxo de caixa", "Últimos 12 meses. Clique em um mês para abri-lo.")
        self.fluxo = BarrasFluxo()
        self.fluxo.mes_clicado.connect(estado.ir_para)
        c_fluxo.corpo.addWidget(self.fluxo)
        grade.addWidget(c_fluxo, 0, 0)

        c_insights = Cartao("Destaques do mês")
        self.lista_insights = QVBoxLayout()
        self.lista_insights.setSpacing(12)
        c_insights.corpo.addLayout(self.lista_insights)
        c_insights.corpo.addStretch()
        grade.addWidget(c_insights, 0, 1)

        c_cat = Cartao("Gastos por categoria", "Clique para ver os lançamentos.")
        self.ranking = BarrasRanking()
        self.ranking.item_clicado.connect(self.abrir_categoria)
        self.cat_vazio = EstadoVazio("Nenhum gasto neste mês", "Os gastos lançados aparecem aqui.", "grafico")
        c_cat.corpo.addWidget(self.ranking)
        c_cat.corpo.addWidget(self.cat_vazio)
        c_cat.corpo.addStretch()
        grade.addWidget(c_cat, 1, 0, 2, 1)

        c_saldos = Cartao("Saldo por conta", "Saldo inicial mais todos os lançamentos.")
        ajustar = botao("Ajustar", tipo="link")
        ajustar.clicked.connect(self.ir_contas)
        c_saldos.cabecalho.addWidget(ajustar, 0, Qt.AlignTop)
        self.lista_saldos = QVBoxLayout()
        self.lista_saldos.setSpacing(8)
        c_saldos.corpo.addLayout(self.lista_saldos)
        grade.addWidget(c_saldos, 1, 1)

        c_perfil = Cartao("Perfil dos gastos")
        self.perfil = BarraSegmentada()
        c_perfil.corpo.addWidget(self.perfil)
        self.perfil_vazio = rotulo("Sem gastos neste mês.", "mudo")
        c_perfil.corpo.addWidget(self.perfil_vazio)
        c_perfil.corpo.addWidget(separador())
        c_perfil.corpo.addWidget(rotulo("Maiores gastos", "rotulo"))
        self.lista_maiores = QVBoxLayout()
        self.lista_maiores.setSpacing(2)
        c_perfil.corpo.addLayout(self.lista_maiores)
        c_perfil.corpo.addStretch()
        grade.addWidget(c_perfil, 2, 1)
        c_linha = Cartao("Renda e gastos", "A distância entre as linhas é o que sobra. Clique para abrir o mês.")
        self.linha_renda = LinhasRendaGastos()
        self.linha_renda.mes_clicado.connect(estado.ir_para)
        c_linha.corpo.addWidget(self.linha_renda)
        grade.addWidget(c_linha, 3, 0)
        c_pizza = Cartao("Para onde foi o dinheiro", "Categorias do mês, sem o INSS, que é estornado.")
        self.pizza = Pizza()
        self.pizza.item_clicado.connect(self.abrir_categoria)
        c_pizza.corpo.addWidget(self.pizza)
        grade.addWidget(c_pizza, 3, 1)
        self.layout_conteudo.addLayout(grade)
        self.layout_conteudo.addStretch()

    def _ir_mes_atual(self) -> None:
        hoje = datetime.today()
        self.estado.ir_para(hoje.year, hoje.month)

    def atualizar(self) -> None:
        df = self.estado.df
        ano, mes = self.estado.periodo
        hoje = datetime.today()
        r = analise.resumo(df, ano, mes)
        anterior = analise.resumo(df, *somar_meses(ano, mes, -1))
        serie = analise.serie_mensal(df, ano, mes, 12)

        fora_do_atual = (ano, mes) != (hoje.year, hoje.month)
        self.faixa.setVisible(fora_do_atual)
        self.faixa_texto.setText(f"Você está vendo {rotulo_periodo(ano, mes)}.")

        nome_ant = MESES_CURTOS[somar_meses(ano, mes, -1)[1] - 1].lower()

        def comparar(atual, previo, sobe_bom=True):
            delta = analise.variacao(atual, previo)
            if delta is None:
                return f"Sem dados de {nome_ant}", "neutro"
            tom = "neutro" if abs(delta) < 0.5 else ("positivo" if (delta > 0) == sobe_bom else "negativo")
            return f"{formatar_pct(delta, sinal=True)} vs. {nome_ant}", tom

        texto, tom = comparar(r["entradas"], anterior["entradas"])
        self.kpi_entradas.definir(r["entradas"], delta=texto, tom=tom, serie=[d["entradas"] for d in serie])
        texto, tom = comparar(r["saidas"], anterior["saidas"], sobe_bom=False)
        self.kpi_saidas.definir(r["saidas"], delta=texto, tom=tom, serie=[d["saidas"] for d in serie])
        diferenca = r["resultado"] - anterior["resultado"]
        tem_ant = anterior["lancamentos"] > 0
        self.kpi_resultado.definir(r["resultado"], formato=lambda v: formatar_brl(v),
                                   delta=(f"{formatar_brl(diferenca, sinal=True)} vs. {nome_ant}" if tem_ant else f"Sem dados de {nome_ant}"),
                                   tom=("positivo" if diferenca > 0 else "negativo") if tem_ant else "neutro",
                                   serie=[d["resultado"] for d in serie])
        if r["comprometimento"] is None:
            self.kpi_comprometimento.definir(None, delta="Sem entradas neste mês", serie=[])
        else:
            excedeu = r["comprometimento"] > 100
            self.kpi_comprometimento.definir(
                r["comprometimento"], formato=lambda v: formatar_pct(v),
                delta="Gastos acima das entradas" if excedeu else "das entradas foram gastas",
                tom="negativo" if excedeu else "neutro",
                serie=[d["saidas"] / d["entradas"] * 100 if d["entradas"] else 0 for d in serie])

        self.fluxo.definir(serie, (ano, mes))
        self.linha_renda.definir(analise.aparar(serie))
        self.pizza.definir(analise.pizza_categorias(df, ano, mes), analise.ordem_categorias(df))
        categorias = analise.por_categoria(df, ano, mes)
        self.ranking.setVisible(bool(categorias))
        self.cat_vazio.setVisible(not categorias)
        self.ranking.definir(categorias, limite=10)

        partes = analise.por_classificacao(df, ano, mes)
        self.perfil.setVisible(bool(partes))
        self.perfil_vazio.setVisible(not partes)
        self.perfil.definir(partes)
        self._preencher_insights(ano, mes)
        self._preencher_saldos()
        self._preencher_maiores(ano, mes)

    def _preencher_insights(self, ano: int, mes: int) -> None:
        limpar_layout(self.lista_insights)
        achados = analise.gerar_insights(self.estado.df, ano, mes, self.repo.config["orcamentos"])
        if not achados:
            self.lista_insights.addWidget(EstadoVazio("Nada a destacar", "Sem lançamentos neste mês.", "info"))
        for achado in achados[:6]:
            linha = QHBoxLayout()
            linha.setSpacing(10)
            linha.addWidget(IconeStatus(achado.nivel), 0, Qt.AlignTop)
            textos = QVBoxLayout()
            textos.setSpacing(0)
            titulo = QLabel(achado.titulo)
            titulo.setFont(fonte(14, QFont.DemiBold))
            titulo.setWordWrap(True)
            textos.addWidget(titulo)
            detalhe = rotulo(achado.texto, "sub")
            detalhe.setWordWrap(True)
            textos.addWidget(detalhe)
            linha.addLayout(textos, 1)
            self.lista_insights.addLayout(linha)

    def _preencher_saldos(self) -> None:
        limpar_layout(self.lista_saldos)
        saldos = analise.saldos_por_banco(self.estado.df, self.repo.config["saldos_iniciais"], self.repo.bancos())
        if not saldos:
            self.lista_saldos.addWidget(rotulo("Cadastre uma conta para ver os saldos.", "mudo"))
        for nome, saldo in saldos.items():
            self.lista_saldos.addLayout(self._linha_valor(nome, saldo))
        if saldos:
            self.lista_saldos.addWidget(separador())
            total = self._linha_valor("Total", sum(saldos.values()), negrito=True)
            self.lista_saldos.addLayout(total)
        if not self.repo.config["saldos_iniciais"] and saldos:
            aviso = rotulo("Sem saldos iniciais informados, estes valores mostram só o que foi lançado, não o que há em cada conta.", "mudo")
            aviso.setWordWrap(True)
            self.lista_saldos.addWidget(aviso)

    @staticmethod
    def _linha_valor(nome: str, valor: float, negrito: bool = False) -> QHBoxLayout:
        linha = QHBoxLayout()
        esquerda = QLabel(nome)
        direita = QLabel(formatar_brl(valor))
        direita.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if negrito:
            esquerda.setFont(fonte(14, QFont.DemiBold))
            direita.setFont(fonte(15, QFont.DemiBold))
        if valor < 0:
            direita.setProperty("tom", "negativo")
        linha.addWidget(esquerda)
        linha.addStretch()
        linha.addWidget(direita)
        return linha

    def _preencher_maiores(self, ano: int, mes: int) -> None:
        limpar_layout(self.lista_maiores)
        for item in analise.maiores_gastos(self.estado.df, ano, mes, 5):
            b = QPushButton(f"{item['nome']}")
            b.setProperty("tipo", "fantasma")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("text-align: left; padding: 4px 6px; font-weight: 400;")
            b.setToolTip(f"{item['categoria']}, dia {item['dia']}. Clique para editar.")
            b.clicked.connect(lambda _=False, i=item["id"]: self.abrir_transacao.emit(i))
            linha = QHBoxLayout()
            linha.setSpacing(4)
            linha.addWidget(b, 1)
            linha.addWidget(QLabel(formatar_brl(item["valor"])))
            self.lista_maiores.addLayout(linha)


# ====================================================================== Transações
class ModeloTransacoes(QAbstractTableModel):
    COLUNAS = ["Data", "Descrição", "Categoria", "Conta", "Classificação", "Valor"]
    _ICONES = {ENTRADA: ("entrada", "entradas"), SAIDA: ("saida", "saidas"), MOVIMENTACAO: ("troca", "tinta3")}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.linhas: list[dict] = []
        self.ordem_coluna = 0
        self.ordem = Qt.DescendingOrder
        self._pix: dict[str, object] = {}

    def definir(self, df: pd.DataFrame) -> None:
        self.beginResetModel()
        self._pix.clear()
        self.linhas = [{
            "id": int(l["_id"]), "data": l["_data"], "nome": l["Nome"], "categoria": l["Categoria"], "sub": l["Subcategoria"], "tipo": l["Tipo de Transacao"],
            "classe": l["Tipo de Saída"], "conta": self._conta(l), "valor": float(l["Valor"]),
        } for _, l in df.iterrows()]
        self._ordenar()
        self.endResetModel()

    @staticmethod
    def _conta(l) -> str:
        if l["Tipo de Transacao"] == MOVIMENTACAO:
            return f"{l['Saída de']} → {l['Entrada em']}"
        return l["Saída de"] or l["Entrada em"]

    def repintar(self) -> None:
        """Redesenha com as cores do tema atual."""
        self._pix.clear()
        self.layoutChanged.emit()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.linhas)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.COLUNAS)

    def headerData(self, secao, orientacao, papel=Qt.DisplayRole):
        if orientacao != Qt.Horizontal:
            return None
        if papel == Qt.DisplayRole:
            return self.COLUNAS[secao]
        if papel == Qt.TextAlignmentRole:
            return int((Qt.AlignRight if secao == 5 else Qt.AlignLeft) | Qt.AlignVCenter)
        return None

    def data(self, indice, papel=Qt.DisplayRole):
        if not indice.isValid():
            return None
        linha, coluna = self.linhas[indice.row()], indice.column()
        if papel == Qt.DisplayRole:
            if coluna == 0:
                return linha["data"].strftime("%d/%m/%Y") if pd.notna(linha["data"]) else "—"
            if coluna == 1:
                return linha["nome"] or "(sem descrição)"
            if coluna == 2:
                base = linha["categoria"] or ("—" if linha["tipo"] == MOVIMENTACAO else "Sem categoria")
                return f"{base} · {linha['sub']}" if linha["sub"] else base
            if coluna == 3:
                return linha["conta"]
            if coluna == 4:
                return linha["classe"] or "—"
            sinal = {ENTRADA: "+", SAIDA: "−"}.get(linha["tipo"], "")
            return f"{sinal}{formatar_brl(linha['valor'])}"
        if papel == Qt.TextAlignmentRole:
            return int((Qt.AlignRight if coluna == 5 else Qt.AlignLeft) | Qt.AlignVCenter)
        if papel == Qt.ForegroundRole:
            if coluna == 5:
                if linha["tipo"] == ENTRADA:
                    return QColor(T.c["positivo"])
                if linha["tipo"] == MOVIMENTACAO:
                    return QColor(T.c["tinta3"])
            if coluna == 1 and not linha["nome"]:
                return QColor(T.c["tinta3"])
            if coluna in (0, 3, 4):
                return QColor(T.c["tinta2"])
            return QColor(T.c["tinta"])
        if papel == Qt.DecorationRole and coluna == 1:
            nome, token = self._ICONES.get(linha["tipo"], ("info", "tinta3"))
            if nome not in self._pix:
                self._pix[nome] = pixmap_icone(nome, T.c[token], 15, 2.4)
            return self._pix[nome]
        if papel == Qt.ToolTipRole and coluna == 1:
            return {ENTRADA: "Entrada", SAIDA: "Gasto", MOVIMENTACAO: "Movimentação entre contas"}.get(linha["tipo"], "")
        if papel == Qt.UserRole:
            return linha["id"]
        return None

    def sort(self, coluna, ordem=Qt.AscendingOrder) -> None:
        self.layoutAboutToBeChanged.emit()
        self.ordem_coluna, self.ordem = coluna, ordem
        self._ordenar()
        self.layoutChanged.emit()

    def _ordenar(self) -> None:
        def chave_data(l):
            return l["data"].timestamp() if pd.notna(l["data"]) else float("-inf")

        chaves = {0: chave_data, 1: lambda l: sem_acento(l["nome"]), 2: lambda l: sem_acento(l["categoria"]),
                  3: lambda l: sem_acento(l["conta"]), 4: lambda l: sem_acento(l["classe"]),
                  5: lambda l: l["valor"] * (-1 if l["tipo"] == SAIDA else 1)}
        decrescente = self.ordem == Qt.DescendingOrder
        self.linhas.sort(key=lambda l: l["id"], reverse=decrescente)
        self.linhas.sort(key=chaves[self.ordem_coluna], reverse=decrescente)


class PaginaTransacoes(Pagina):
    titulo = "Transações"

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        self._filtro_df = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 4, 28, 20)
        layout.setSpacing(12)

        barra = QHBoxLayout()
        barra.setSpacing(8)
        self.busca = QLineEdit(placeholderText="Buscar lançamentos")
        self.busca.setToolTip("Busca em descrição, categoria, conta e valor (Ctrl+F)")
        self.busca.setMinimumWidth(170)
        self.busca.setClearButtonEnabled(True)
        self.busca.addAction(T.icone_qt("busca", "tinta3", tamanho=16), QLineEdit.LeadingPosition)
        barra.addWidget(self.busca, 1)
        self.periodo = QComboBox()
        self.periodo.addItems(["Mês selecionado", "Ano selecionado", "Todo o período"])
        self.tipo = Segmentado([("", "Todos"), (ENTRADA, "Entradas"), (SAIDA, "Gastos"), (MOVIMENTACAO, "Movim.")])
        self.categoria = QComboBox()
        self.conta = QComboBox()
        self.categoria.setMinimumWidth(170)
        self.conta.setMinimumWidth(140)
        barra.addWidget(self.periodo)
        barra.addWidget(self.tipo)
        barra.addWidget(self.categoria)
        barra.addWidget(self.conta)
        self.limpar = botao("Limpar", tipo="fantasma")
        barra.addWidget(self.limpar)
        layout.addLayout(barra)

        cartao = Cartao()
        cartao.corpo.setContentsMargins(6, 4, 6, 4)
        cartao.corpo.setSpacing(0)
        self.pilha = QStackedWidget()
        self.modelo = ModeloTransacoes(self)
        self.tabela = QTableView()
        self.tabela.setModel(self.modelo)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabela.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabela.setShowGrid(False)
        self.tabela.setSortingEnabled(True)
        self.tabela.setWordWrap(False)
        self.tabela.verticalHeader().hide()
        self.tabela.verticalHeader().setDefaultSectionSize(38)
        self.tabela.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.tabela.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        cabecalho = self.tabela.horizontalHeader()
        cabecalho.setHighlightSections(False)
        cabecalho.setSortIndicator(0, Qt.DescendingOrder)
        cabecalho.setSectionResizeMode(QHeaderView.Interactive)
        cabecalho.setStretchLastSection(False)
        cabecalho.setSectionResizeMode(1, QHeaderView.Stretch)
        for coluna, largura in {0: 100, 2: 210, 3: 150, 4: 120, 5: 120}.items():
            self.tabela.setColumnWidth(coluna, largura)
        self.tabela.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabela.customContextMenuRequested.connect(self._menu)
        self.tabela.doubleClicked.connect(lambda _: self.editar())
        self.tabela.selectionModel().selectionChanged.connect(lambda *_: self._atualizar_rodape())
        self.pilha.addWidget(self.tabela)
        self.vazio = EstadoVazio("Nada encontrado", "Ajuste os filtros ou lance uma nova transação (Ctrl+N).", "busca")
        self.pilha.addWidget(self.vazio)
        cartao.corpo.addWidget(self.pilha)
        layout.addWidget(cartao, 1)

        rodape = QHBoxLayout()
        self.resumo = rotulo("", "sub")
        rodape.addWidget(self.resumo)
        rodape.addStretch()
        self.btn_exportar = botao("Exportar", "baixar", dica="Salvar a lista filtrada em Excel ou CSV")
        self.btn_exportar.clicked.connect(self.exportar)
        rodape.addWidget(self.btn_exportar)
        layout.addLayout(rodape)

        self._adiar = QTimer(self, singleShot=True, interval=140, timeout=self.aplicar_filtros)
        self.busca.textChanged.connect(lambda _: self._adiar.start())
        self.periodo.currentIndexChanged.connect(lambda _: self.aplicar_filtros())
        self.tipo.mudou.connect(lambda _: self.aplicar_filtros())
        self.categoria.currentIndexChanged.connect(lambda _: self.aplicar_filtros())
        self.conta.currentIndexChanged.connect(lambda _: self.aplicar_filtros())
        self.limpar.clicked.connect(self.limpar_filtros)
        QShortcut(QKeySequence.Delete, self.tabela, activated=self.apagar, context=Qt.WidgetShortcut)
        QShortcut(QKeySequence(Qt.Key_Return), self.tabela, activated=self.editar, context=Qt.WidgetShortcut)
        T.mudou.connect(self.modelo.repintar)

    # ------------------------------------------------------------------ filtros
    def _sincronizar_combos(self) -> None:
        for combo, itens, todos in ((self.categoria, self.repo.categorias(), "Todas as categorias"),
                                    (self.conta, self.repo.bancos(), "Todas as contas")):
            atual = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(todos, "")
            for item in itens:
                combo.addItem(item, item)
            indice = combo.findData(atual) if atual else 0
            combo.setCurrentIndex(max(0, indice))
            combo.blockSignals(False)

    def atualizar(self) -> None:
        self._sincronizar_combos()
        self.aplicar_filtros()

    def aplicar_filtros(self) -> None:
        df = self.estado.df
        ano, mes = self.estado.periodo
        escopo = self.periodo.currentIndex()
        if escopo == 0:
            df = df[(df["Ano"] == ano) & (df["_mes"] == mes)]
        elif escopo == 1:
            df = df[df["Ano"] == ano]
        if self.tipo.atual():
            df = df[df["Tipo de Transacao"] == self.tipo.atual()]
        categoria = self.categoria.currentData()
        if categoria:
            df = df[df["Categoria"] == categoria]
        conta = self.conta.currentData()
        if conta:
            df = df[(df["Saída de"] == conta) | (df["Entrada em"] == conta)]
        termo = sem_acento(self.busca.text())
        if termo:
            def combina(l) -> bool:
                texto = " ".join((l["Nome"], l["Categoria"], l["Subcategoria"], l["Saída de"], l["Entrada em"], l["Tipo de Saída"],
                                  formatar_brl(l["Valor"]), f"{l['Valor']:.2f}"))
                return all(parte in sem_acento(texto) for parte in termo.split())
            df = df[df.apply(combina, axis=1)] if len(df) else df
        self._filtro_df = df
        self.modelo.definir(df)
        self.pilha.setCurrentWidget(self.tabela if len(df) else self.vazio)
        self._atualizar_rodape()

    def _atualizar_rodape(self) -> None:
        df = self._filtro_df
        if df is None:
            return
        selecionados = self.ids_selecionados()
        if len(selecionados) > 1:
            parte = df[df["_id"].isin(selecionados)]
        else:
            parte = df
        entradas = parte.loc[parte["Tipo de Transacao"] == ENTRADA, "Valor"].sum()
        saidas = parte.loc[parte["Tipo de Transacao"] == SAIDA, "Valor"].sum()
        prefixo = f"{len(parte)} selecionados" if len(selecionados) > 1 else f"{len(parte)} lançamentos"
        self.resumo.setText(f"{prefixo}  ·  Entradas {formatar_brl(entradas)}  ·  Gastos {formatar_brl(saidas)}  ·  "
                            f"Resultado {formatar_brl(entradas - saidas, sinal=True)}")
        self.btn_exportar.setEnabled(len(df) > 0)

    def limpar_filtros(self) -> None:
        for w in (self.busca, self.periodo, self.categoria, self.conta):
            w.blockSignals(True)
        self.busca.clear()
        self.periodo.setCurrentIndex(0)
        self.categoria.setCurrentIndex(0)
        self.conta.setCurrentIndex(0)
        self.tipo.selecionar("")
        for w in (self.busca, self.periodo, self.categoria, self.conta):
            w.blockSignals(False)
        self.aplicar_filtros()

    def filtrar_categoria(self, categoria: str) -> None:
        self.limpar_filtros()
        indice = self.categoria.findData(categoria)
        if indice < 0:
            self._sincronizar_combos()
            indice = self.categoria.findData(categoria)
        if indice >= 0:
            self.categoria.setCurrentIndex(indice)
        elif categoria == analise.SEM_CATEGORIA:
            self.tipo.selecionar(SAIDA)
            self.aplicar_filtros()

    def filtrar_conta(self, conta: str) -> None:
        """Todos os lançamentos da conta, do mais recente ao mais antigo."""
        self.limpar_filtros()
        self._sincronizar_combos()
        indice = self.conta.findData(conta)
        self.periodo.setCurrentIndex(2)
        if indice >= 0:
            self.conta.setCurrentIndex(indice)

    def filtrar_categoria_no_ano(self, categoria: str) -> None:
        self.filtrar_categoria(categoria)
        self.periodo.setCurrentIndex(1)

    def focar_busca(self) -> None:
        self.busca.setFocus()
        self.busca.selectAll()

    # ------------------------------------------------------------------ ações
    def ids_selecionados(self) -> list[int]:
        return [self.modelo.data(i, Qt.UserRole) for i in self.tabela.selectionModel().selectedRows()]

    def _menu(self, posicao) -> None:
        indice = self.tabela.indexAt(posicao)
        if not indice.isValid():
            return
        if not self.tabela.selectionModel().isRowSelected(indice.row(), QModelIndex()):
            self.tabela.selectRow(indice.row())
        ids = self.ids_selecionados()
        menu = QMenu(self)
        if len(ids) == 1:
            menu.addAction(T.icone_qt("lapis", "tinta2", tamanho=16), "Editar", self.editar)
            menu.addAction(T.icone_qt("copiar", "tinta2", tamanho=16), "Duplicar", self.duplicar)
        menu.addAction(T.icone_qt("tag", "tinta2", tamanho=16), "Alterar categoria...", self.alterar_categoria)
        menu.addSeparator()
        menu.addAction(T.icone_qt("lixeira", "negativo", tamanho=16), f"Apagar {len(ids)} lançamento(s)" if len(ids) > 1 else "Apagar", self.apagar)
        menu.exec_(self.tabela.viewport().mapToGlobal(posicao))

    def editar(self, id_transacao: int | None = None) -> None:
        ids = [id_transacao] if id_transacao else self.ids_selecionados()
        if len(ids) != 1:
            return
        base = self.repo.obter(ids[0])
        DialogoTransacao(self.estado, self, tipo=base.tipo, id_transacao=ids[0], base=base).exec_()

    def duplicar(self) -> None:
        ids = self.ids_selecionados()
        if len(ids) == 1:
            base = self.repo.obter(ids[0])
            DialogoTransacao(self.estado, self, tipo=base.tipo, base=base).exec_()

    def apagar(self) -> None:
        ids = self.ids_selecionados()
        if ids:
            self.estado.executar(self, self.repo.remover, ids, sucesso=f"{len(ids)} lançamento(s) apagado(s)")

    def alterar_categoria(self) -> None:
        ids = self.ids_selecionados()
        dialogo = DialogoNome("Alterar categoria", f"Nova categoria para {len(ids)} lançamento(s)", parent=self)
        lista = combo_editavel(self.repo.categorias())
        dialogo.campo.layout().replaceWidget(dialogo.nome, lista)
        dialogo.nome.hide()
        lista.editTextChanged.connect(dialogo.nome.setText)
        if dialogo.exec_() == QDialog.Accepted:
            self.estado.executar(self, self.repo.alterar_categoria, ids, dialogo.nome.text(), sucesso="Categoria alterada")

    def exportar(self) -> None:
        df = self._filtro_df
        if df is None or df.empty:
            return
        ano, mes = self.estado.periodo
        sugestao = f"transacoes_{ano}-{mes:02d}.xlsx"
        caminho, _ = QFileDialog.getSaveFileName(self, "Exportar transações", str(Path.home() / sugestao), "Excel (*.xlsx);;CSV (*.csv)")
        if not caminho:
            return
        colunas = [c for c in df.columns if not c.startswith("_")]
        try:
            if caminho.lower().endswith(".csv"):
                df[colunas].to_csv(caminho, index=False, sep=";", decimal=",", encoding="utf-8-sig")
            else:
                df[colunas].to_excel(caminho, index=False, engine="openpyxl")
        except OSError as erro:
            self.estado.executar(self, _falhar, f"Não foi possível exportar: {erro}")
            return
        self.estado.aviso.emit(f"{len(df)} lançamentos exportados", False)


def _falhar(mensagem: str) -> None:
    raise ErroPersistencia(mensagem)


# ====================================================================== Relatórios
class PaginaRelatorios(PaginaRolavel):
    titulo = "Relatórios"
    abrir_celula = pyqtSignal(str, int, int)
    abrir_ano = pyqtSignal(str, int)

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        barra = QHBoxLayout()
        barra.addWidget(rotulo("Ano", "rotulo"))
        self.ano = QComboBox()
        self.ano.setMinimumWidth(90)
        barra.addWidget(self.ano)
        barra.addSpacing(16)
        self.secao = Segmentado([("geral", "Visão geral"), ("categorias", "Categorias"), ("habitos", "Hábitos"), ("mes", "Mês selecionado")])
        barra.addWidget(self.secao)
        barra.addStretch()
        self.layout_conteudo.addLayout(barra)

        kpis = QGridLayout()
        kpis.setSpacing(14)
        self.kpi_entradas = CartaoKPI("Entradas no ano")
        self.kpi_saidas = CartaoKPI("Gastos no ano")
        self.kpi_resultado = CartaoKPI("Resultado no ano")
        self.kpi_media = CartaoKPI("Gasto médio por mês")
        for i, k in enumerate((self.kpi_entradas, self.kpi_saidas, self.kpi_resultado, self.kpi_media)):
            kpis.addWidget(k, 0, i)
            kpis.setColumnStretch(i, 1)
        self.layout_conteudo.addLayout(kpis)

        c_linha = Cartao("Renda e gastos ao longo do ano", "A distância entre as linhas é o que sobra. Clique para abrir o mês.")
        self.linha_renda = LinhasRendaGastos()
        self.linha_renda.mes_clicado.connect(estado.ir_para)
        c_linha.corpo.addWidget(self.linha_renda)
        self.layout_conteudo.addWidget(c_linha)

        c_res = Cartao("Quanto sobrou em cada mês", "Acima da linha sobrou; abaixo, faltou.")
        self.resultado = BarrasResultado()
        c_res.corpo.addWidget(self.resultado)
        self.layout_conteudo.addWidget(c_res)

        c1 = Cartao("Entradas e gastos por mês", "Clique em um mês para abri-lo no Painel.")
        self.fluxo = BarrasFluxo()
        self.fluxo.mes_clicado.connect(estado.ir_para)
        c1.corpo.addWidget(self.fluxo)
        self.layout_conteudo.addWidget(c1)

        linha_cat = QGridLayout()
        linha_cat.setSpacing(14)
        linha_cat.setColumnStretch(0, 2)
        linha_cat.setColumnStretch(1, 3)
        c_pizza = Cartao("Pizza por categoria", "Gastos do ano, sem o INSS, que é estornado. Clique para ver os lançamentos.")
        self.pizza = Pizza()
        self.pizza.item_clicado.connect(lambda c: self.abrir_ano.emit(c, int(self.ano.currentText())))
        c_pizza.corpo.addWidget(self.pizza)
        c_pizza.corpo.addStretch()
        linha_cat.addWidget(c_pizza, 0, 0)
        c_perfil = Cartao("Essencial x não essencial", "Quanto de cada mês foi para o que é indispensável.")
        self.perfil = BarrasPerfil()
        c_perfil.corpo.addWidget(self.perfil)
        linha_cat.addWidget(c_perfil, 0, 1)
        self.w_linha_cat = QWidget()
        self.w_linha_cat.setLayout(linha_cat)
        linha_cat.setContentsMargins(0, 0, 0, 0)
        self.layout_conteudo.addWidget(self.w_linha_cat)

        c_areas = Cartao("Mapa dos gastos", "Quanto maior o bloco, mais dinheiro. Cada categoria aberta em subcategorias, sem o INSS. Clique para ver os lançamentos.")
        self.areas = MapaAreas()
        self.areas.item_clicado.connect(lambda c: self.abrir_ano.emit(c, int(self.ano.currentText())))
        c_areas.corpo.addWidget(self.areas)
        self.layout_conteudo.addWidget(c_areas)

        c2 = Cartao("Gastos por categoria e mês", "Quanto mais intensa a cor, maior o gasto. Clique para ver os lançamentos.")
        self.mapa = MapaCalor()
        self.mapa.celula_clicada.connect(lambda cat, mes: self.abrir_celula.emit(cat, int(self.ano.currentText()), mes))
        c2.corpo.addWidget(self.mapa)
        self.mapa_vazio = EstadoVazio("Sem gastos neste ano", "", "grafico")
        c2.corpo.addWidget(self.mapa_vazio)
        self.layout_conteudo.addWidget(c2)

        self.c_sub = Cartao("Detalhe por subcategoria", "Abre uma categoria no ano selecionado. Clique para ver no Transações.")
        self.sub_categoria = QComboBox()
        self.sub_categoria.setMinimumWidth(200)
        self.c_sub.cabecalho.addWidget(self.sub_categoria, 0, Qt.AlignTop)
        self.sub_ranking = BarrasRanking()
        self.c_sub.corpo.addWidget(self.sub_ranking)
        self.sub_ranking.mostrar_anterior = False
        self.layout_conteudo.addWidget(self.c_sub)
        self.sub_categoria.currentIndexChanged.connect(lambda _: self._mostrar_sub())

        c_cal = Cartao("Calendário de gastos", "Um quadrado por dia do ano. Mostra os dias de pico e os períodos calmos. Clique para abrir o mês.")
        self.calendario = Calendario()
        self.calendario.mes_clicado.connect(estado.ir_para)
        c_cal.corpo.addWidget(self.calendario)
        self.layout_conteudo.addWidget(c_cal)

        c_sem = Cartao("Em que dia da semana você mais gasta", "Média por dia, sem contas fixas (casa, INSS, financiamento, IPVA, empréstimos).")
        self.semana = ColunasDestaque()
        c_sem.corpo.addWidget(self.semana)
        self.layout_conteudo.addWidget(c_sem)

        c_top = Cartao("Onde o dinheiro mais vai", "Os 12 maiores destinos do ano, juntando variações do mesmo nome e sem contas fixas.")
        self.top = BarrasRanking()
        self.top.mostrar_anterior = False
        c_top.corpo.addWidget(self.top)
        self.layout_conteudo.addWidget(c_top)

        self.c_cascata = Cartao("Da renda até a sobra", "O caminho do dinheiro no mês selecionado, degrau por degrau.")
        self.cascata = Cascata()
        self.c_cascata.corpo.addWidget(self.cascata)
        self.layout_conteudo.addWidget(self.c_cascata)

        self.c_ritmo = Cartao("Ritmo dos gastos no mês", "Gasto acumulado dia a dia, comparado ao mês anterior. Linha acima da cinza: gastando mais rápido.")
        self.ritmo = Ritmo()
        self.c_ritmo.corpo.addWidget(self.ritmo)
        self.layout_conteudo.addWidget(self.c_ritmo)

        c3 = Cartao("Evolução do saldo total", "Soma de todas as contas ao fim de cada mês, incluindo saldos iniciais.")
        self.linha = LinhaSaldo()
        c3.corpo.addWidget(self.linha)
        self.layout_conteudo.addWidget(c3)
        self.layout_conteudo.addStretch()
        self.secoes = {"geral": [c_linha, c_res, c1, c3], "categorias": [self.w_linha_cat, c_areas, c2, self.c_sub],
                       "habitos": [c_cal, c_sem, c_top], "mes": [self.c_cascata, self.c_ritmo]}
        self._kpis = [self.kpi_entradas, self.kpi_saidas, self.kpi_resultado, self.kpi_media]
        self.secao.mudou.connect(self._mostrar_secao)
        self.ano.currentIndexChanged.connect(lambda _: self._calcular())
        self._mostrar_secao("geral")

    def _mostrar_secao(self, atual: str) -> None:
        for chave, cartoes in self.secoes.items():
            for c in cartoes:
                c.setVisible(chave == atual)
        for k in self._kpis:
            k.setVisible(atual == "geral")
        if atual == "categorias":
            self.c_sub.setVisible(self.sub_categoria.count() > 0)
        for grafico in (self.pizza, self.areas, self.calendario, self.semana, self.top, self.cascata, self.ritmo, self.perfil):
            grafico.animar()

    def atualizar(self) -> None:
        anos = analise.anos_com_dados(self.estado.df) or [self.estado.ano]
        if self.estado.ano not in anos:
            anos = sorted(set(anos) | {self.estado.ano})
        atual = self.ano.currentText() or str(self.estado.ano)
        self.ano.blockSignals(True)
        self.ano.clear()
        self.ano.addItems([str(a) for a in reversed(anos)])
        self.ano.setCurrentText(atual if atual in [str(a) for a in anos] else str(self.estado.ano))
        self.ano.blockSignals(False)
        self._calcular()

    def _calcular(self) -> None:
        if not self.ano.currentText():
            return
        df, ano = self.estado.df, int(self.ano.currentText())
        serie = analise.serie_anual(df, ano)
        entradas = sum(d["entradas"] for d in serie)
        saidas = sum(d["saidas"] for d in serie)
        ativos = [d for d in serie if d["entradas"] or d["saidas"]]
        self.kpi_entradas.definir(entradas, delta=f"{len(ativos)} mês(es) com lançamentos", serie=[d["entradas"] for d in serie])
        self.kpi_saidas.definir(saidas, serie=[d["saidas"] for d in serie])
        self.kpi_resultado.definir(entradas - saidas, delta="Sobrou no período" if entradas >= saidas else "Faltou no período",
                                   tom="positivo" if entradas >= saidas else "negativo", serie=[d["resultado"] for d in serie])
        self.kpi_media.definir(saidas / len(ativos) if ativos else None, delta="Só meses com lançamentos")
        self.fluxo.definir(serie, self.estado.periodo)
        matriz = analise.matriz_categorias(df, ano)
        self.mapa.setVisible(len(matriz) > 0)
        self.mapa_vazio.setVisible(len(matriz) == 0)
        self.mapa.definir(matriz)
        self.linha.definir(analise.evolucao_saldo(df, self.repo.config["saldos_iniciais"]))
        categorias = analise.categorias_com_subcategoria(df, ano)
        atual = self.sub_categoria.currentText()
        self.sub_categoria.blockSignals(True)
        self.sub_categoria.clear()
        self.sub_categoria.addItems(categorias)
        if atual in categorias:
            self.sub_categoria.setCurrentText(atual)
        self.sub_categoria.blockSignals(False)
        self.c_sub.setVisible(bool(categorias) and self.secao.atual() == "categorias")
        self._mostrar_sub()
        ordem = analise.ordem_categorias(df)
        self.linha_renda.definir(analise.aparar(serie))
        self.resultado.definir(analise.aparar(serie))
        self.pizza.definir(analise.pizza_categorias(df, ano), ordem)
        self.areas.definir(analise.mapa_categorias(df, ano), ordem)
        self.perfil.definir(analise.perfil_mensal(df, ano))
        self.calendario.definir(ano, analise.gastos_por_dia(df, ano))
        self.semana.definir(analise.media_por_dia_semana(df, ano))
        self.top.definir(analise.top_estabelecimentos(df, ano), limite=12)
        a, m = self.estado.periodo
        self.cascata.definir(analise.cascata_do_mes(df, a, m))
        ritmo = analise.ritmo_do_mes(df, a, m)
        self.ritmo.definir(ritmo["atual"], ritmo["anterior"], ritmo["dias"], ritmo["rotulos"])
        self.c_cascata.titulo.setText(f"Da renda até a sobra: {rotulo_periodo(a, m)}")
        self.c_ritmo.titulo.setText(f"Ritmo dos gastos: {rotulo_periodo(a, m)}")

    def _mostrar_sub(self) -> None:
        if self.sub_categoria.currentText() and self.ano.currentText():
            self.sub_ranking.definir(analise.por_subcategoria(self.estado.df, self.sub_categoria.currentText(), int(self.ano.currentText())), limite=10)


# ====================================================================== Orçamentos
class LinhaOrcamento(QWidget):
    alterado = pyqtSignal()

    def __init__(self, estado: Estado, categoria: str, gasto: float, limite: float, media: float, parent=None):
        super().__init__(parent)
        self.estado, self.categoria = estado, categoria
        self.gasto, self.media = gasto, media
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(14)
        nome = QLabel(categoria)
        nome.setFont(fonte(14, QFont.Medium))
        nome.setFixedWidth(150)
        layout.addWidget(nome)
        centro = QVBoxLayout()
        centro.setSpacing(4)
        self.medidor = Medidor()
        centro.addStretch()
        centro.addWidget(self.medidor)
        self.detalhe = rotulo("", "mudo")
        centro.addWidget(self.detalhe)
        centro.addStretch()
        layout.addLayout(centro, 1)
        self.icone = QLabel()
        self.icone.setFixedSize(20, 20)
        layout.addWidget(self.icone)
        self.campo = QLineEdit(f"{limite:.2f}".replace(".", ",") if limite else "")
        self.campo.setPlaceholderText(f"{media:.0f}" if media else "Limite")
        self.campo.setFixedWidth(110)
        self.campo.setAlignment(Qt.AlignRight)
        self.campo.setToolTip(f"Limite mensal. Média recente: {formatar_brl(media)}" if media else "Limite mensal")
        layout.addWidget(self.campo)
        self.campo.editingFinished.connect(self._salvar)
        self._mostrar(limite)

    def _mostrar(self, limite: float) -> None:
        if not limite:
            self.medidor.hide()
            self.icone.clear()
            extra = f"  ·  Média recente {formatar_brl(self.media)}" if self.media else ""
            self.detalhe.setText(f"Gasto {formatar_brl(self.gasto)}{extra}  ·  Sem limite definido")
            return
        pct = self.gasto / limite * 100
        nivel = "critico" if pct > 100 else "alerta" if pct >= 80 else "ok"
        self.medidor.show()
        self.medidor.definir(pct, nivel)
        restante = limite - self.gasto
        situacao = f"restam {formatar_brl(restante)}" if restante >= 0 else f"{formatar_brl(-restante)} acima do limite"
        self.detalhe.setText(f"{formatar_brl(self.gasto)} de {formatar_brl(limite)}  ·  {formatar_pct(pct)}  ·  {situacao}")
        if nivel == "ok":
            self.icone.clear()
        else:
            self.icone.setPixmap(pixmap_icone("aviso", T.c["critico" if nivel == "critico" else "alerta"], 18))

    def _salvar(self) -> None:
        texto = self.campo.text().strip()
        try:
            limite = parse_valor(texto) if texto else 0.0
            if limite < 0:
                raise ValueError
        except ValueError:
            self.campo.setProperty("invalido", "true")
            self.campo.style().polish(self.campo)
            self.estado.aviso.emit(f"Limite de {self.categoria} inválido", False)
            return
        self.campo.setProperty("invalido", "false")
        self.campo.style().polish(self.campo)
        repo = self.estado.repo
        if repo.config["orcamentos"].get(self.categoria, 0.0) == limite:
            return
        ok, _ = self.estado.executar(self, repo.definir_orcamento, self.categoria, limite, sucesso="", desfazivel=False)
        if ok:
            self.campo.setText(f"{limite:.2f}".replace(".", ",") if limite else "")
            self._mostrar(limite)


class PaginaOrcamentos(PaginaRolavel):
    titulo = "Orçamentos"

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        kpis = QGridLayout()
        kpis.setSpacing(14)
        self.kpi_limite = CartaoKPI("Total orçado")
        self.kpi_gasto = CartaoKPI("Gasto nas categorias orçadas")
        self.kpi_restante = CartaoKPI("Disponível")
        for i, k in enumerate((self.kpi_limite, self.kpi_gasto, self.kpi_restante)):
            k.tendencia.hide()
            kpis.addWidget(k, 0, i)
        self.layout_conteudo.addLayout(kpis)
        self.cartao = Cartao("Limites por categoria", "Digite o limite mensal; salva ao sair do campo. Deixe vazio para remover.")
        self.linhas = QVBoxLayout()
        self.linhas.setSpacing(4)
        self.cartao.corpo.addLayout(self.linhas)
        self.layout_conteudo.addWidget(self.cartao)
        self.layout_conteudo.addStretch()
        self._recalculando = False

    def atualizar(self) -> None:
        if self._recalculando:
            return
        self._recalculando = True
        QTimer.singleShot(0, self._reconstruir)

    def _reconstruir(self) -> None:
        self._recalculando = False
        df = self.estado.df
        ano, mes = self.estado.periodo
        orcamentos = self.repo.config["orcamentos"]
        status = analise.status_orcamentos(df, ano, mes, orcamentos)
        limite = sum(i["limite"] for i in status)
        gasto = sum(i["gasto"] for i in status)
        self.kpi_limite.definir(limite, delta=f"{len(status)} categoria(s) com limite")
        self.kpi_gasto.definir(gasto, delta=formatar_pct(gasto / limite * 100) + " do orçado" if limite else " ")
        self.kpi_restante.definir(limite - gasto, delta="Dentro do orçamento" if gasto <= limite else "Acima do orçamento",
                                  tom="positivo" if gasto <= limite else "negativo")
        focada = self.focusWidget()
        foco_cat = focada.parent().categoria if isinstance(focada, QLineEdit) and isinstance(focada.parent(), LinhaOrcamento) else None
        limpar_layout(self.linhas)
        gastos = {i["nome"]: i["valor"] for i in analise.por_categoria(df, ano, mes)}
        categorias = self.repo.categorias_por_uso(SAIDA)
        ordenadas = sorted(categorias, key=lambda c: (c not in orcamentos, -gastos.get(c, 0.0), c.casefold()))
        for categoria in ordenadas:
            linha = LinhaOrcamento(self.estado, categoria, gastos.get(categoria, 0.0), float(orcamentos.get(categoria, 0.0)),
                                   analise.media_categoria(df, categoria, ano, mes))
            self.linhas.addWidget(linha)
            if categoria == foco_cat:
                linha.campo.setFocus()


# ====================================================================== Recorrências
class PaginaRecorrencias(PaginaRolavel):
    titulo = "Recorrências"

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        self.cartao = Cartao("Modelos de lançamento", "Contas e receitas que se repetem. Lance o mês inteiro com um clique.")
        self.btn_novo = botao("Nova", "mais")
        self.btn_novo.clicked.connect(lambda: self.editar_modelo(None))
        self.btn_lancar = botao("Lançar pendentes", tipo="primario")
        self.btn_lancar.clicked.connect(self.lancar_pendentes)
        self.cartao.cabecalho.addWidget(self.btn_novo, 0, Qt.AlignTop)
        self.cartao.cabecalho.addWidget(self.btn_lancar, 0, Qt.AlignTop)
        self.linhas = QVBoxLayout()
        self.linhas.setSpacing(0)
        self.cartao.corpo.addLayout(self.linhas)
        self.layout_conteudo.addWidget(self.cartao)
        self.c_sugestoes = Cartao("Sugestões", "Lançamentos que apareceram uma vez por mês em dois ou mais meses.")
        self.sugestoes = QVBoxLayout()
        self.sugestoes.setSpacing(0)
        self.c_sugestoes.corpo.addLayout(self.sugestoes)
        self.layout_conteudo.addWidget(self.c_sugestoes)
        self.layout_conteudo.addStretch()

    def atualizar(self) -> None:
        ano, mes = self.estado.periodo
        limpar_layout(self.linhas)
        modelos = self.repo.recorrentes()
        pendentes = [m for m in modelos if not self.repo.recorrente_lancada(m, ano, mes)]
        self.btn_lancar.setVisible(bool(modelos))
        self.btn_lancar.setEnabled(bool(pendentes))
        self.btn_lancar.setText(f"Lançar {len(pendentes)} em {MESES_CURTOS[mes - 1]}/{ano}" if pendentes else "Tudo lançado")
        if not modelos:
            self.linhas.addWidget(EstadoVazio("Nenhuma recorrência", "Crie uma nova ou adicione uma sugestão abaixo.", "repetir"))
        for modelo in sorted(modelos, key=lambda m: int(m.get("dia", 1))):
            self.linhas.addWidget(self._linha_modelo(modelo, ano, mes))
        limpar_layout(self.sugestoes)
        sugestoes = analise.sugerir_recorrentes(self.estado.df, modelos)
        self.c_sugestoes.setVisible(bool(sugestoes))
        for sugestao in sugestoes:
            self.sugestoes.addWidget(self._linha_sugestao(sugestao))

    def _detalhe(self, m: dict) -> str:
        conta = f"{m['saida_de']} → {m['entrada_em']}" if m["tipo"] == MOVIMENTACAO else (m.get("saida_de") or m.get("entrada_em", ""))
        return "  ·  ".join(p for p in (f"Dia {m.get('dia', 1)}", m.get("categoria", ""), conta) if p)

    def _base_linha(self, m: dict, detalhe: str) -> tuple[QWidget, QHBoxLayout]:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(12)
        icone = QLabel()
        nome_icone, token = {ENTRADA: ("entrada", "entradas"), SAIDA: ("saida", "saidas")}.get(m["tipo"], ("troca", "tinta3"))
        icone.setPixmap(pixmap_icone(nome_icone, T.c[token], 16, 2.4))
        h.addWidget(icone)
        textos = QVBoxLayout()
        textos.setSpacing(0)
        nome = QLabel(m["nome"])
        nome.setFont(fonte(14, QFont.Medium))
        textos.addWidget(nome)
        textos.addWidget(rotulo(detalhe, "mudo"))
        h.addLayout(textos, 1)
        valor = QLabel(formatar_brl(float(m["valor"])))
        valor.setFont(fonte(14, QFont.DemiBold))
        h.addWidget(valor)
        return w, h

    def _linha_modelo(self, m: dict, ano: int, mes: int) -> QWidget:
        w, h = self._base_linha(m, self._detalhe(m))
        lancada = self.repo.recorrente_lancada(m, ano, mes)
        status = QHBoxLayout()
        status.setSpacing(4)
        marcador = QLabel()
        marcador.setPixmap(pixmap_icone("check" if lancada else "info", T.c["bom" if lancada else "tinta3"], 15))
        status.addWidget(marcador)
        texto = rotulo("Lançada" if lancada else "Pendente", "sub")
        texto.setFixedWidth(62)
        status.addWidget(texto)
        h.addLayout(status)
        editar = botao(icone="lapis", tipo="fantasma", dica="Editar")
        editar.clicked.connect(lambda: self.editar_modelo(m))
        remover = botao(icone="lixeira", tipo="fantasma", dica="Remover")
        remover.clicked.connect(lambda: self.remover_modelo(m))
        h.addWidget(editar)
        h.addWidget(remover)
        return w

    def _linha_sugestao(self, s: dict) -> QWidget:
        w, h = self._base_linha(s, f"Apareceu em {s['meses']} meses  ·  " + self._detalhe(s))
        adicionar = botao("Adicionar", "mais")
        modelo = {k: v for k, v in s.items() if k != "meses"}
        adicionar.clicked.connect(lambda: self._adicionar_sugestao(modelo))
        h.addWidget(adicionar)
        return w

    def _adicionar_sugestao(self, modelo: dict) -> None:
        self.estado.executar(self, self.repo.salvar_recorrente, modelo, sucesso=f"{modelo['nome']} adicionada às recorrências", desfazivel=False)

    def editar_modelo(self, modelo: dict | None) -> None:
        tipo = (modelo or {}).get("tipo", SAIDA)
        dialogo = DialogoTransacao(self.estado, self, tipo=tipo, modelo=modelo or {}, modo_recorrente=True)
        if dialogo.exec_() == QDialog.Accepted:
            self.estado.executar(self, self.repo.salvar_recorrente, dialogo.resultado_modelo, sucesso="Recorrência salva", desfazivel=False)

    def remover_modelo(self, modelo: dict) -> None:
        if confirmar(self, "Remover recorrência", f"Remover o modelo \"{modelo['nome']}\"? Os lançamentos já feitos continuam na planilha."):
            self.estado.executar(self, self.repo.remover_recorrente, modelo["id"], sucesso="Recorrência removida", desfazivel=False)

    def lancar_pendentes(self) -> None:
        ano, mes = self.estado.periodo
        ok, n = self.estado.executar(self, self.repo.lancar_recorrentes, self.repo.recorrentes(), ano, mes)
        if ok:
            self.estado.aviso.emit(f"{n} lançamento(s) criados em {rotulo_periodo(ano, mes)}", True)


# ====================================================================== Contas e categorias
class PaginaCadastros(PaginaRolavel):
    titulo = "Contas e categorias"
    usa_periodo = False

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        grade = QGridLayout()
        grade.setSpacing(14)
        grade.setColumnStretch(0, 1)
        grade.setColumnStretch(1, 1)
        self.c_contas = Cartao("Contas", "O saldo inicial é quanto havia antes do primeiro lançamento.")
        nova = botao("Nova", "mais")
        nova.clicked.connect(self.nova_conta)
        self.c_contas.cabecalho.addWidget(nova, 0, Qt.AlignTop)
        self.contas = QVBoxLayout()
        self.contas.setSpacing(0)
        self.c_contas.corpo.addLayout(self.contas)
        self.c_contas.corpo.addStretch()
        grade.addWidget(self.c_contas, 0, 0)
        self.c_cats = Cartao("Categorias", "Renomear para um nome existente junta as duas.")
        nova_cat = botao("Nova", "mais")
        nova_cat.clicked.connect(self.nova_categoria)
        self.c_cats.cabecalho.addWidget(nova_cat, 0, Qt.AlignTop)
        self.cats = QVBoxLayout()
        self.cats.setSpacing(0)
        self.c_cats.corpo.addLayout(self.cats)
        self.c_cats.corpo.addStretch()
        grade.addWidget(self.c_cats, 0, 1)
        self.layout_conteudo.addLayout(grade)
        self.layout_conteudo.addStretch()

    def atualizar(self) -> None:
        limpar_layout(self.contas)
        saldos = analise.saldos_por_banco(self.estado.df, self.repo.config["saldos_iniciais"], self.repo.bancos())
        iniciais = self.repo.config["saldos_iniciais"]
        for nome in self.repo.bancos():
            detalhe = f"Saldo inicial {formatar_brl(float(iniciais.get(nome, 0)))}  ·  {self.repo.contar_banco(nome)} lançamento(s)"
            self.contas.addWidget(self._linha(nome, detalhe, formatar_brl(saldos.get(nome, 0.0)), self.editar_conta, self.remover_conta))
        limpar_layout(self.cats)
        for nome in self.repo.categorias():
            n = self.repo.contar_categoria(nome)
            total = float(self.estado.df.loc[self.estado.df["Categoria"] == nome, "Valor"].sum())
            self.cats.addWidget(self._linha(nome, f"{n} lançamento(s)", formatar_brl(total) if n else "", self.editar_categoria, self.remover_categoria))

    def _linha(self, nome: str, detalhe: str, valor: str, ao_editar, ao_remover) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(8)
        textos = QVBoxLayout()
        textos.setSpacing(0)
        t = QLabel(nome)
        t.setFont(fonte(14, QFont.Medium))
        textos.addWidget(t)
        textos.addWidget(rotulo(detalhe, "mudo"))
        h.addLayout(textos, 1)
        if valor:
            h.addWidget(QLabel(valor))
        editar = botao(icone="lapis", tipo="fantasma", dica="Editar")
        editar.clicked.connect(lambda: ao_editar(nome))
        remover = botao(icone="lixeira", tipo="fantasma", dica="Remover")
        remover.clicked.connect(lambda: ao_remover(nome))
        h.addWidget(editar)
        h.addWidget(remover)
        return w

    def nova_conta(self) -> None:
        d = DialogoNome("Nova conta", "Nome", parent=self, rotulo_valor="Saldo inicial (R$)")
        if d.exec_() == QDialog.Accepted:
            self.estado.executar(self, self.repo.adicionar_banco, d.nome.text(), d.numero, sucesso="Conta criada")

    def editar_conta(self, nome: str) -> None:
        inicial = float(self.repo.config["saldos_iniciais"].get(nome, 0.0))
        d = DialogoNome("Editar conta", "Nome", nome, self, "Saldo inicial (R$)", inicial)
        if d.exec_() != QDialog.Accepted:
            return
        novo = d.nome.text().strip()
        destino = nome
        if novo != nome:
            ok, _ = self.estado.executar(self, self.repo.renomear_banco, nome, novo, sucesso="Conta renomeada")
            if not ok:
                return
            destino = novo
        if d.numero != inicial:
            self.estado.executar(self, self.repo.definir_saldo_inicial, destino, d.numero, sucesso="Saldo inicial atualizado", desfazivel=False)

    def remover_conta(self, nome: str) -> None:
        n = self.repo.contar_banco(nome)
        outras = [b for b in self.repo.bancos() if b != nome]
        mensagem = f"\"{nome}\" tem {n} lançamento(s). Escolha para onde movê-los." if n else f"Remover a conta \"{nome}\"?"
        d = DialogoSubstituir("Remover conta", mensagem, outras, self, exige_escolha=bool(n))
        if d.exec_() == QDialog.Accepted:
            self.estado.executar(self, self.repo.remover_banco, nome, d.escolha(), sucesso="Conta removida")

    def nova_categoria(self) -> None:
        d = DialogoNome("Nova categoria", "Nome", parent=self)
        if d.exec_() == QDialog.Accepted:
            self.estado.executar(self, self.repo.adicionar_categoria, d.nome.text(), sucesso="Categoria criada")

    def editar_categoria(self, nome: str) -> None:
        d = DialogoNome("Renomear categoria", "Nome", nome, self)
        if d.exec_() == QDialog.Accepted and d.nome.text().strip() != nome:
            self.estado.executar(self, self.repo.renomear_categoria, nome, d.nome.text(), sucesso="Categoria atualizada")

    def remover_categoria(self, nome: str) -> None:
        n = self.repo.contar_categoria(nome)
        outras = [c for c in self.repo.categorias() if c != nome]
        mensagem = f"\"{nome}\" tem {n} lançamento(s). Escolha para onde movê-los." if n else f"Remover a categoria \"{nome}\"?"
        d = DialogoSubstituir("Remover categoria", mensagem, outras, self, exige_escolha=bool(n))
        if d.exec_() == QDialog.Accepted:
            self.estado.executar(self, self.repo.remover_categoria, nome, d.escolha(), sucesso="Categoria removida")


# ====================================================================== Ajustes
class PaginaAjustes(PaginaRolavel):
    titulo = "Ajustes"
    usa_periodo = False
    tema_pedido = pyqtSignal(str)

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        c_aparencia = Cartao("Aparência")
        self.tema = Segmentado([("claro", "Claro"), ("escuro", "Escuro")])
        self.tema.mudou.connect(self.tema_pedido)
        linha = QHBoxLayout()
        linha.addWidget(self.tema)
        linha.addStretch()
        c_aparencia.corpo.addLayout(linha)
        self.layout_conteudo.addWidget(c_aparencia)

        c_dados = Cartao("Seus dados", "Tudo fica na sua máquina, na planilha gastos.xlsx, que continua abrindo no Excel.")
        self.caminho = rotulo(str(self.repo.pasta), "sub")
        self.caminho.setTextInteractionFlags(Qt.TextSelectableByMouse)
        c_dados.corpo.addWidget(self.caminho)
        acoes = QHBoxLayout()
        abrir = botao("Abrir pasta", "pasta")
        abrir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.repo.pasta))))
        excel = botao("Abrir planilha")
        excel.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.repo.caminho_planilha))))
        recarregar = botao("Recarregar (F5)")
        recarregar.clicked.connect(self.recarregar)
        for b in (abrir, excel, recarregar):
            acoes.addWidget(b)
        acoes.addStretch()
        c_dados.corpo.addLayout(acoes)
        self.layout_conteudo.addWidget(c_dados)

        c_backups = Cartao("Cópias de segurança", "Criadas automaticamente uma vez por sessão, antes da primeira alteração. As 30 mais recentes ficam guardadas.")
        criar = botao("Criar agora", "mais")
        criar.clicked.connect(self.criar_backup)
        c_backups.cabecalho.addWidget(criar, 0, Qt.AlignTop)
        self.backups = QVBoxLayout()
        self.backups.setSpacing(0)
        c_backups.corpo.addLayout(self.backups)
        self.layout_conteudo.addWidget(c_backups)

        c_atalhos = Cartao("Atalhos")
        atalhos = [("Ctrl+N", "Novo gasto"), ("Ctrl+E", "Nova entrada"), ("Ctrl+M", "Nova movimentação"),
                   ("Ctrl+F", "Buscar transações"), ("Ctrl+Z / Ctrl+Y", "Desfazer / refazer"),
                   ("Alt+← / Alt+→", "Mês anterior / próximo"), ("Ctrl+1 a 8", "Trocar de página"),
                   ("Del", "Apagar selecionados"), ("Enter", "Editar selecionado"), ("F5", "Recarregar a planilha"),
                   ("Ctrl+R", "Revisar lançamentos")]
        grade = QGridLayout()
        grade.setHorizontalSpacing(24)
        grade.setVerticalSpacing(6)
        for i, (tecla, descricao) in enumerate(atalhos):
            coluna = (i % 2) * 2
            t = QLabel(tecla)
            t.setFont(fonte(13, QFont.DemiBold))
            grade.addWidget(t, i // 2, coluna)
            grade.addWidget(rotulo(descricao, "sub"), i // 2, coluna + 1)
        grade.setColumnStretch(1, 1)
        grade.setColumnStretch(3, 1)
        c_atalhos.corpo.addLayout(grade)
        self.layout_conteudo.addWidget(c_atalhos)
        self.layout_conteudo.addStretch()
        assinatura = rotulo(f"Controle Financeiro {__version__}  ·  desenvolvido por {__autor__}", "mudo")
        assinatura.setAlignment(Qt.AlignCenter)
        assinatura.setFont(fonte(11))
        self.layout_conteudo.addWidget(assinatura)

    def atualizar(self) -> None:
        self.tema.selecionar(T.nome)
        limpar_layout(self.backups)
        lista = self.repo.listar_backups()
        if not lista:
            self.backups.addWidget(rotulo("Nenhuma cópia ainda. A primeira é criada na próxima alteração.", "mudo"))
        for caminho in lista[:8]:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 3, 0, 3)
            momento = datetime.fromtimestamp(os.path.getmtime(caminho))
            h.addWidget(QLabel(f"{momento:%d/%m/%Y %H:%M}"))
            h.addWidget(rotulo(f"{caminho.stat().st_size / 1024:.0f} KB", "mudo"))
            h.addStretch()
            restaurar = botao("Restaurar", tipo="fantasma")
            restaurar.clicked.connect(lambda _=False, c=caminho: self.restaurar(c))
            h.addWidget(restaurar)
            self.backups.addWidget(w)

    def recarregar(self) -> None:
        self.estado.executar(self, self.repo.recarregar, sucesso="Planilha recarregada", desfazivel=False)

    def criar_backup(self) -> None:
        self.estado.executar(self, self.repo.criar_backup, sucesso="Cópia criada", desfazivel=False)

    def restaurar(self, caminho) -> None:
        if confirmar(self, "Restaurar cópia", "A planilha atual será substituída por esta cópia. Você pode desfazer com Ctrl+Z.", "Restaurar"):
            self.estado.executar(self, self.repo.restaurar_backup, caminho, sucesso="Cópia restaurada")
