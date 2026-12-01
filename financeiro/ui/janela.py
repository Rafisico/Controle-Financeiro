"""Janela principal: navegação, barra superior, atalhos e ciclo de vida do aplicativo."""
from __future__ import annotations

import sys
import traceback
from datetime import datetime

from PyQt5.QtCore import QByteArray, QEvent, QLocale, Qt
from PyQt5.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath, QPixmap
from PyQt5.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                             QShortcut, QStackedWidget, QVBoxLayout, QWidget)

from .. import __autor_curto__, __version__
from ..armazenamento import ErroPersistencia, Repositorio
from ..dominio import ENTRADA, MOVIMENTACAO, SAIDA
from .componentes import Estado, SeletorPeriodo, Toast, aparecer, botao, rotulo
from .dialogos import DialogoTransacao
from .paginas import (PaginaAjustes, PaginaCadastros, PaginaOrcamentos, PaginaPainel, PaginaRecorrencias, PaginaRelatorios,
                      PaginaTransacoes)
from .importar import PaginaImportar
from .revisao import DialogoRevisao, revisar
from .tema import FAMILIAS, T, barra_titulo_nativa


def icone_aplicativo() -> QIcon:
    """Três barras crescentes sobre um quadrado: desenhado aqui para não depender de arquivo."""
    icone = QIcon()
    for lado in (16, 32, 48, 256):
        pixmap = QPixmap(lado, lado)
        pixmap.fill(Qt.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1c5cab"))
        p.drawRoundedRect(0, 0, lado, lado, lado * 0.22, lado * 0.22)
        p.setBrush(QColor("#ffffff"))
        largura = lado * 0.16
        for i, altura in enumerate((0.26, 0.42, 0.6)):
            x = lado * (0.2 + i * 0.22)
            caminho = QPainterPath()
            caminho.addRoundedRect(x, lado * (0.8 - altura), largura, lado * altura, lado * 0.03, lado * 0.03)
            p.drawPath(caminho)
        p.end()
        icone.addPixmap(pixmap)
    return icone


class JanelaPrincipal(QMainWindow):
    def __init__(self, repo: Repositorio):
        super().__init__()
        self.repo = repo
        self.estado = Estado(repo)
        self.setWindowTitle("Controle Financeiro")
        self.setWindowIcon(icone_aplicativo())
        self.setMinimumSize(1120, 680)
        self.resize(1320, 840)
        self._montar()
        self._conectar()
        self._atalhos()
        geometria = repo.config.get("geometria")
        if geometria:
            self.restoreGeometry(QByteArray.fromHex(geometria.encode()))
        self.ir_para(0, animar=False)

    def _montar(self) -> None:
        raiz = QWidget()
        raiz.setObjectName("raiz")
        horizontal = QHBoxLayout(raiz)
        horizontal.setContentsMargins(0, 0, 0, 0)
        horizontal.setSpacing(0)
        self.setCentralWidget(raiz)

        lateral = QFrame()
        lateral.setObjectName("lateral")
        lateral.setFixedWidth(216)
        lat = QVBoxLayout(lateral)
        lat.setContentsMargins(12, 18, 12, 14)
        lat.setSpacing(3)
        marca = QHBoxLayout()
        marca.setContentsMargins(8, 0, 0, 14)
        marca.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(icone_aplicativo().pixmap(24, 24))
        logo.setToolTip(f"Controle Financeiro {__version__}\nDesenvolvido por {__autor_curto__}")
        marca.addWidget(logo)
        marca.addWidget(rotulo("Controle Financeiro", "marca"))
        marca.addStretch()
        lat.addLayout(marca)

        self.pilha = QStackedWidget()
        self.painel = PaginaPainel(self.estado)
        self.transacoes = PaginaTransacoes(self.estado)
        self.relatorios = PaginaRelatorios(self.estado)
        self.orcamentos = PaginaOrcamentos(self.estado)
        self.recorrencias = PaginaRecorrencias(self.estado)
        self.importar = PaginaImportar(self.estado)
        self.cadastros = PaginaCadastros(self.estado)
        self.ajustes = PaginaAjustes(self.estado)
        self.paginas = [(self.painel, "painel"), (self.transacoes, "lista"), (self.relatorios, "grafico"),
                        (self.orcamentos, "alvo"), (self.recorrencias, "repetir"), (self.importar, "enviar"), (self.cadastros, "carteira"),
                        (self.ajustes, "ajustes")]
        self.grupo_nav = QButtonGroup(self)
        self.nav: list[QPushButton] = []
        for indice, (pagina, icone) in enumerate(self.paginas):
            self.pilha.addWidget(pagina)
            b = QPushButton(pagina.titulo)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            T.icone(b, icone, "tinta2", "destaque", 18)
            b.setToolTip(f"{pagina.titulo} (Ctrl+{indice + 1})")
            b.clicked.connect(lambda _=False, i=indice: self.ir_para(i))
            self.grupo_nav.addButton(b)
            self.nav.append(b)
            if indice == 6:
                lat.addStretch()
            lat.addWidget(b)
        horizontal.addWidget(lateral)

        coluna = QVBoxLayout()
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(0)
        topo = QWidget()
        topo.setObjectName("barraTopo")
        t = QHBoxLayout(topo)
        t.setContentsMargins(28, 18, 28, 12)
        t.setSpacing(8)
        self.titulo = rotulo("", "h1")
        self.titulo.setMinimumWidth(170)  # o seletor de mês não muda de lugar entre as páginas
        t.addWidget(self.titulo)
        t.addSpacing(12)
        self.seletor = SeletorPeriodo(self.estado)
        t.addWidget(self.seletor)
        t.addStretch()
        self.btn_revisar = botao("Revisar", "check", tipo="fantasma",
                                 dica="Conferir se todo dinheiro tem conta de origem e destino (Ctrl+R)")
        t.addWidget(self.btn_revisar)
        t.addSpacing(6)
        self.btn_desfazer = botao(icone="desfazer", tipo="fantasma", dica="Desfazer (Ctrl+Z)")
        self.btn_refazer = botao(icone="refazer", tipo="fantasma", dica="Refazer (Ctrl+Y)")
        t.addWidget(self.btn_desfazer)
        t.addWidget(self.btn_refazer)
        t.addSpacing(6)
        self.btn_entrada = botao("Entrada", "entrada", dica="Nova entrada (Ctrl+E)")
        self.btn_mov = botao("Movimentar", "troca", dica="Nova movimentação (Ctrl+M)")
        self.btn_gasto = botao("Novo gasto", "mais", tipo="primario", dica="Novo gasto (Ctrl+N)")
        t.addWidget(self.btn_entrada)
        t.addWidget(self.btn_mov)
        t.addWidget(self.btn_gasto)
        coluna.addWidget(topo)
        coluna.addWidget(self.pilha, 1)
        horizontal.addLayout(coluna, 1)
        self.toast = Toast(raiz)

    def _conectar(self) -> None:
        e = self.estado
        e.aviso.connect(self.toast.mostrar)
        e.dados_mudaram.connect(self._atualizar_historico)
        self.toast.desfazer.connect(self.desfazer)
        self.btn_desfazer.clicked.connect(self.desfazer)
        self.btn_revisar.clicked.connect(self.revisar)
        e.dados_mudaram.connect(self._atualizar_revisao)
        self.btn_refazer.clicked.connect(self.refazer)
        self.btn_gasto.clicked.connect(lambda: self.lancar(SAIDA))
        self.btn_entrada.clicked.connect(lambda: self.lancar(ENTRADA))
        self.btn_mov.clicked.connect(lambda: self.lancar(MOVIMENTACAO))
        self.painel.abrir_categoria.connect(self.abrir_categoria)
        self.painel.abrir_transacao.connect(self.transacoes.editar)
        self.painel.ir_contas.connect(lambda: self.ir_para(self.paginas.index((self.cadastros, "carteira"))))
        self.relatorios.abrir_celula.connect(self.abrir_celula)
        self.relatorios.abrir_ano.connect(self.abrir_categoria_no_ano)
        self.ajustes.tema_pedido.connect(self.definir_tema)
        self._atualizar_historico()
        self._atualizar_revisao()

    def _atalhos(self) -> None:
        pares = [("Ctrl+N", lambda: self.lancar(SAIDA)), ("Ctrl+E", lambda: self.lancar(ENTRADA)),
                 ("Ctrl+M", lambda: self.lancar(MOVIMENTACAO)), ("Ctrl+F", self.buscar), ("Ctrl+Z", self.desfazer),
                 ("Ctrl+Y", self.refazer), ("Alt+Left", lambda: self.estado.avancar(-1)),
                 ("Alt+Right", lambda: self.estado.avancar(1)), ("F5", self.ajustes.recarregar),
                 ("Ctrl+R", self.revisar)]
        pares += [(f"Ctrl+{i + 1}", lambda _=False, indice=i: self.ir_para(indice)) for i in range(len(self.paginas))]
        for tecla, acao in pares:
            QShortcut(QKeySequence(tecla), self, activated=acao)

    # ------------------------------------------------------------------ navegação
    def ir_para(self, indice: int, animar: bool = True) -> None:
        pagina, _ = self.paginas[indice]
        self.nav[indice].setChecked(True)
        self.titulo.setText(pagina.titulo)
        self.seletor.setVisible(pagina.usa_periodo)
        if self.pilha.currentWidget() is pagina:
            return
        self.pilha.setCurrentWidget(pagina)
        if animar:
            aparecer(pagina)

    def abrir_categoria(self, categoria: str) -> None:
        self.ir_para(1)
        self.transacoes.filtrar_categoria(categoria)

    def abrir_celula(self, categoria: str, ano: int, mes: int) -> None:
        self.estado.ir_para(ano, mes)
        self.abrir_categoria(categoria)

    def abrir_categoria_no_ano(self, categoria: str, ano: int) -> None:
        self.estado.ir_para(ano, self.estado.mes)
        self.ir_para(1)
        self.transacoes.filtrar_categoria_no_ano(categoria)

    def buscar(self) -> None:
        self.ir_para(1)
        self.transacoes.focar_busca()

    def lancar(self, tipo: str) -> None:
        DialogoTransacao(self.estado, self, tipo=tipo).exec_()

    def revisar(self) -> None:
        DialogoRevisao(self.estado, self, ao_abrir_conta=self.abrir_conta).exec_()

    def abrir_conta(self, conta: str) -> None:
        self.ir_para(1)
        self.transacoes.filtrar_conta(conta)

    def _atualizar_revisao(self) -> None:
        pendencias = revisar(self.estado)
        criticos = sum(p.nivel == "critico" for p in pendencias)
        self.btn_revisar.setText(f"Revisar ({len(pendencias)})" if pendencias else "Revisar")
        icone, cor = ("aviso", "critico") if criticos else ("aviso", "alerta") if pendencias else ("check", "bom")
        T.icone(self.btn_revisar, icone, cor, tamanho=16)

    # ------------------------------------------------------------------ histórico
    def _atualizar_historico(self) -> None:
        self.btn_desfazer.setEnabled(self.repo.pode_desfazer)
        self.btn_refazer.setEnabled(self.repo.pode_refazer)

    def desfazer(self) -> None:
        ok, descricao = self.estado.executar(self, self.repo.desfazer)
        if ok and descricao:
            self.toast.mostrar(f"Desfeito: {descricao}")

    def refazer(self) -> None:
        ok, descricao = self.estado.executar(self, self.repo.refazer)
        if ok and descricao:
            self.toast.mostrar(f"Refeito: {descricao}")

    # ------------------------------------------------------------------ tema e janela
    def definir_tema(self, nome: str) -> None:
        T.aplicar(nome)
        barra_titulo_nativa(self, nome == "escuro")
        self._salvar_preferencia("tema", nome)
        self.estado.dados_mudaram.emit()

    def _salvar_preferencia(self, chave: str, valor) -> None:
        try:
            self.repo.salvar_preferencia(chave, valor)
        except ErroPersistencia:
            pass  # preferência visual: não vale interromper o usuário

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self.toast.reposicionar()

    def changeEvent(self, evento) -> None:
        super().changeEvent(evento)
        if evento.type() == QEvent.ActivationChange and self.isActiveWindow() and self.repo.mudou_externamente():
            try:
                self.repo.recarregar()
            except ErroPersistencia:
                return  # bloqueada agora; tenta de novo na próxima ativação
            self.estado.dados_mudaram.emit()
            self.toast.mostrar("Planilha alterada fora do aplicativo: dados recarregados")

    def closeEvent(self, evento) -> None:
        self._salvar_preferencia("geometria", bytes(self.saveGeometry().toHex()).decode())
        super().closeEvent(evento)


def _instalar_tratador_de_erros(repo: Repositorio) -> None:
    """Erro inesperado vira mensagem e registro em arquivo, em vez de fechar o programa."""
    def tratar(tipo, valor, rastro) -> None:
        texto = "".join(traceback.format_exception(tipo, valor, rastro))
        sys.stderr.write(texto)
        try:
            with open(repo.pasta / "erros.log", "a", encoding="utf-8") as registro:
                registro.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} ---\n{texto}")
        except OSError:
            pass
        if QApplication.instance():
            QMessageBox.critical(None, "Erro inesperado",
                                 f"Algo deu errado, mas seus dados salvos estão preservados.\n\n{valor}\n\n"
                                 f"Detalhes em {repo.pasta / 'erros.log'}")
    sys.excepthook = tratar


def criar_aplicacao(argv=None) -> QApplication:
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Controle Financeiro")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    QLocale.setDefault(QLocale(QLocale.Portuguese, QLocale.Brazil))
    fonte_base = QFont()
    fonte_base.setFamilies(FAMILIAS)
    fonte_base.setPixelSize(14)
    fonte_base.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(fonte_base)
    return app


def executar() -> int:
    app = criar_aplicacao()
    try:
        repo = Repositorio()
    except ErroPersistencia as erro:
        QMessageBox.critical(None, "Não foi possível abrir os dados", str(erro))
        return 1
    _instalar_tratador_de_erros(repo)
    T.aplicar(repo.config.get("tema", "claro"))
    janela = JanelaPrincipal(repo)
    janela.show()
    barra_titulo_nativa(janela, T.nome == "escuro")
    return app.exec_()

