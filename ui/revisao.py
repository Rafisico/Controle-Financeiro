"""Revisão: confere que todo dinheiro tem origem e destino e aponta o que falta corrigir."""
from __future__ import annotations

from dataclasses import replace

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QIcon
from PyQt5.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
                             QVBoxLayout)

from .. import analise
from ..dominio import ENTRADA, MOVIMENTACAO, SAIDA, formatar_brl
from .componentes import Estado, IconeStatus, botao, rotulo
from .dialogos import DialogoTransacao, preparar_janela
from .tema import T, pixmap_icone


def revisar(estado: Estado) -> list[analise.Pendencia]:
    repo = estado.repo
    return analise.revisar(repo.df, repo.bancos_cadastrados, repo.categorias_cadastradas, repo.config["saldos_iniciais"])


class DialogoRevisao(QDialog):
    """Lista as pendências; corrigir abre o lançamento (ou os lançamentos da conta) e a lista se atualiza sozinha."""

    COLUNAS = ["Problema", "Data", "Descrição", "Valor"]

    def __init__(self, estado: Estado, parent=None, ao_abrir_conta=None):
        super().__init__(parent)
        self.estado = estado
        self.ao_abrir_conta = ao_abrir_conta
        self.pendencias: list[analise.Pendencia] = []
        self.setWindowTitle("Revisão dos lançamentos")
        self.setMinimumSize(820, 520)
        preparar_janela(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        cabecalho = QHBoxLayout()
        cabecalho.setSpacing(10)
        self.icone = QLabel()
        self.icone.setFixedSize(24, 24)
        cabecalho.addWidget(self.icone, 0, Qt.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.titulo = rotulo("", "h2")
        self.resumo = rotulo("", "sub")
        self.resumo.setWordWrap(True)
        textos.addWidget(self.titulo)
        textos.addWidget(self.resumo)
        cabecalho.addLayout(textos, 1)
        layout.addLayout(cabecalho)

        self.tabela = QTableWidget(0, len(self.COLUNAS))
        self.tabela.setHorizontalHeaderLabels(self.COLUNAS)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tabela.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabela.setShowGrid(False)
        self.tabela.setWordWrap(False)
        self.tabela.verticalHeader().hide()
        self.tabela.verticalHeader().setDefaultSectionSize(36)
        cab = self.tabela.horizontalHeader()
        cab.setHighlightSections(False)
        cab.setSectionResizeMode(QHeaderView.Interactive)
        cab.setSectionResizeMode(2, QHeaderView.Stretch)
        for coluna, largura in {0: 300, 1: 95, 3: 115}.items():
            self.tabela.setColumnWidth(coluna, largura)
        self.tabela.itemSelectionChanged.connect(self._mostrar_detalhe)
        self.tabela.doubleClicked.connect(lambda _: self.corrigir())
        layout.addWidget(self.tabela, 1)

        detalhe = QHBoxLayout()
        detalhe.setSpacing(10)
        self.detalhe_icone = QLabel()
        self.detalhe_icone.setFixedSize(20, 20)
        self.detalhe = rotulo("", "sub")
        self.detalhe.setWordWrap(True)
        detalhe.addWidget(self.detalhe_icone, 0, Qt.AlignTop)
        detalhe.addWidget(self.detalhe, 1)
        layout.addLayout(detalhe)

        linha = QHBoxLayout()
        self.btn_atualizar = botao("Conferir de novo", "repetir", tipo="fantasma")
        self.btn_atualizar.setAutoDefault(False)
        fechar = botao("Fechar", tipo="fantasma")
        fechar.setAutoDefault(False)
        self.btn_corrigir = botao("Corrigir", "lapis", tipo="primario")
        self.btn_corrigir.setDefault(True)
        linha.addWidget(self.btn_atualizar)
        linha.addStretch()
        linha.addWidget(fechar)
        linha.addWidget(self.btn_corrigir)
        layout.addLayout(linha)
        self.btn_atualizar.clicked.connect(self.atualizar)
        fechar.clicked.connect(self.accept)
        self.btn_corrigir.clicked.connect(self.corrigir)

        estado.dados_mudaram.connect(self.atualizar)
        T.mudou.connect(self.atualizar)
        self.atualizar()

    def done(self, resultado: int) -> None:
        for sinal in (self.estado.dados_mudaram, T.mudou):
            try:
                sinal.disconnect(self.atualizar)
            except TypeError:
                pass
        super().done(resultado)

    # ------------------------------------------------------------------ conteúdo
    def atualizar(self) -> None:
        selecionada = self.selecionada()
        chave = (selecionada.id, selecionada.conta, selecionada.problema) if selecionada else None
        self.pendencias = revisar(self.estado)
        criticos = sum(p.nivel == "critico" for p in self.pendencias)
        avisos = len(self.pendencias) - criticos
        df = self.estado.df
        entradas = float(df.loc[df["Tipo de Transacao"] == ENTRADA, "Valor"].sum())
        gastos = float(df.loc[df["Tipo de Transacao"] == SAIDA, "Valor"].sum())
        totais = f"{len(df)} lançamentos conferidos · entradas {formatar_brl(entradas)} · gastos {formatar_brl(gastos)}."

        if not self.pendencias:
            self.titulo.setText("Tudo certo")
            self.resumo.setText(f"Todo dinheiro que entrou tem conta de destino e todo gasto tem conta de origem. {totais}")
            nivel = "bom"
        else:
            partes = []
            if criticos:
                partes.append(f"{criticos} {'problema' if criticos == 1 else 'problemas'} que afetam os saldos")
            if avisos:
                partes.append(f"{avisos} {'aviso' if avisos == 1 else 'avisos'} de informação faltando")
            self.titulo.setText(" e ".join(partes).capitalize())
            self.resumo.setText(f"Dê dois cliques (ou Enter) para corrigir. {totais}")
            nivel = "critico" if criticos else "alerta"
        nome, token = IconeStatus.NIVEIS[nivel]
        self.icone.setPixmap(pixmap_icone(nome, T.c[token], 22))

        icones = {n: QIcon(pixmap_icone(IconeStatus.NIVEIS[n][0], T.c[IconeStatus.NIVEIS[n][1]], 16)) for n in ("critico", "alerta")}
        self.tabela.setRowCount(len(self.pendencias))
        alvo = 0
        for linha, p in enumerate(self.pendencias):
            if chave == (p.id, p.conta, p.problema):
                alvo = linha
            problema = QTableWidgetItem(icones[p.nivel], p.problema)
            problema.setToolTip(p.detalhe)
            data = QTableWidgetItem(p.data.strftime("%d/%m/%Y") if p.data else "—")
            descricao = QTableWidgetItem(f"Conta {p.conta}" if p.conta else (p.nome or "(sem descrição)"))
            sinal = {ENTRADA: "+", SAIDA: "−"}.get(p.tipo, "")
            valor = QTableWidgetItem(f"{sinal}{formatar_brl(p.valor)}" if not p.conta else formatar_brl(p.valor))
            valor.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
            for coluna, item in enumerate((problema, data, descricao, valor)):
                if coluna in (1, 2) and not (p.nome or p.conta):
                    item.setForeground(QColor(T.c["tinta3"]))
                self.tabela.setItem(linha, coluna, item)
        self.tabela.setVisible(bool(self.pendencias))
        self.btn_corrigir.setEnabled(bool(self.pendencias))
        if self.pendencias:
            self.tabela.selectRow(alvo)
        self._mostrar_detalhe()

    def selecionada(self) -> analise.Pendencia | None:
        linhas = self.tabela.selectionModel().selectedRows()
        if not linhas or linhas[0].row() >= len(self.pendencias):
            return None
        return self.pendencias[linhas[0].row()]

    def _mostrar_detalhe(self) -> None:
        p = self.selecionada()
        self.detalhe.setText(p.detalhe if p else "")
        self.detalhe.setVisible(bool(p and p.detalhe))
        self.detalhe_icone.setVisible(bool(p and p.detalhe))
        if p:
            self.detalhe_icone.setPixmap(pixmap_icone("info", T.c["tinta3"], 18))
        if p and p.conta:
            self.btn_corrigir.setText("Ver lançamentos da conta")
        else:
            self.btn_corrigir.setText("Corrigir")

    # ------------------------------------------------------------------ ações
    def corrigir(self) -> None:
        p = self.selecionada()
        if p is None:
            return
        if p.conta:
            if self.ao_abrir_conta:
                self.ao_abrir_conta(p.conta)
            self.accept()
            return
        try:
            base = self.estado.repo.obter(p.id)
        except KeyError:
            self.atualizar()
            return
        if base.tipo not in (ENTRADA, SAIDA, MOVIMENTACAO):
            base = replace(base, tipo=SAIDA)  # o formulário mostra os três tipos; o usuário escolhe o certo
        DialogoTransacao(self.estado, self, tipo=base.tipo, id_transacao=p.id, base=base).exec_()
