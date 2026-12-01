"""Peças reutilizáveis: estado compartilhado, cartões, KPIs, seletores e avisos."""
from __future__ import annotations

from PyQt5.QtCore import (QEasingCurve, QObject, QPoint, QPropertyAnimation, Qt, QTimer, QVariantAnimation, pyqtSignal)
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (QButtonGroup, QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                             QMessageBox, QPushButton, QVBoxLayout, QWidget)

from .. import analise
from ..armazenamento import ArquivoAlteradoExternamente, ErroPersistencia, Repositorio
from ..dominio import formatar_brl, formatar_pct, rotulo_periodo, somar_meses
from .graficos import Sparkline
from .tema import T, fonte, pixmap_icone


class Estado(QObject):
    """Dados e período selecionado, compartilhados por todas as páginas."""

    dados_mudaram = pyqtSignal()
    periodo_mudou = pyqtSignal()
    aviso = pyqtSignal(str, bool)  # texto, oferecer "Desfazer"

    def __init__(self, repo: Repositorio):
        super().__init__()
        self.repo = repo
        self.ano, self.mes = analise.periodo_inicial(repo.df)

    @property
    def df(self):
        return self.repo.df

    @property
    def periodo(self) -> tuple[int, int]:
        return self.ano, self.mes

    def ir_para(self, ano: int, mes: int) -> None:
        if (ano, mes) != (self.ano, self.mes):
            self.ano, self.mes = ano, mes
            self.periodo_mudou.emit()

    def avancar(self, delta: int) -> None:
        self.ir_para(*somar_meses(self.ano, self.mes, delta))

    def executar(self, janela, funcao, *args, sucesso: str = "", desfazivel: bool = True):
        """Executa uma alteração e mostra qualquer falha como mensagem clara.

        Retorna ``(True, resultado)`` ou ``(False, None)``.
        """
        try:
            resultado = funcao(*args)
        except ArquivoAlteradoExternamente as erro:
            self.repo.recarregar()
            self.dados_mudaram.emit()
            QMessageBox.warning(janela, "Planilha alterada", str(erro))
            return False, None
        except ErroPersistencia as erro:
            QMessageBox.critical(janela, "Não foi possível salvar", str(erro))
            return False, None
        except ValueError as erro:
            QMessageBox.information(janela, "Verifique os dados", str(erro))
            return False, None
        self.dados_mudaram.emit()
        if sucesso:
            self.aviso.emit(sucesso, desfazivel)
        return True, resultado


def rotulo(texto: str = "", papel: str = "", tom: str = "") -> QLabel:
    w = QLabel(texto)
    if papel:
        w.setProperty("papel", papel)
    if tom:
        w.setProperty("tom", tom)
    return w


def definir_tom(w: QWidget, tom: str) -> None:
    w.setProperty("tom", tom)
    w.style().unpolish(w)
    w.style().polish(w)


def botao(texto: str = "", icone: str = "", tipo: str = "", cor_icone: str = "tinta2", dica: str = "", tamanho: int = 16) -> QPushButton:
    b = QPushButton(texto)
    b.setCursor(Qt.PointingHandCursor)
    if tipo:
        b.setProperty("tipo", tipo)
    if icone:
        T.icone(b, icone, "sobre_destaque" if tipo == "primario" else cor_icone, tamanho=tamanho)
    if dica:
        b.setToolTip(dica)
    return b


def separador() -> QFrame:
    w = QFrame()
    w.setObjectName("linha")
    return w


class Cartao(QFrame):
    def __init__(self, titulo: str = "", subtitulo: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("cartao")
        self.corpo = QVBoxLayout(self)
        self.corpo.setContentsMargins(20, 18, 20, 18)
        self.corpo.setSpacing(12)
        self.cabecalho = QHBoxLayout()
        self.cabecalho.setSpacing(8)
        textos = QVBoxLayout()
        textos.setSpacing(1)
        if titulo:
            self.titulo = rotulo(titulo, "h2")
            textos.addWidget(self.titulo)
        if subtitulo:
            self.subtitulo = rotulo(subtitulo, "mudo")
            textos.addWidget(self.subtitulo)
        if titulo or subtitulo:
            self.cabecalho.addLayout(textos, 1)
            self.corpo.addLayout(self.cabecalho)


class CartaoKPI(QFrame):
    """Rótulo, valor com contagem animada, comparação e tendência de 12 meses."""

    def __init__(self, titulo: str, parent=None):
        super().__init__(parent)
        self.setObjectName("cartao")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 13)
        layout.setSpacing(3)
        layout.addWidget(rotulo(titulo, "rotulo"))
        self.valor = rotulo("—", "kpi")
        layout.addWidget(self.valor)
        self.delta = rotulo(" ", "sub")
        layout.addWidget(self.delta)
        self.tendencia = Sparkline()
        layout.addWidget(self.tendencia)
        self._numero = 0.0
        self._formato = formatar_brl
        self._animacao = QVariantAnimation(self, duration=450, easingCurve=QEasingCurve.OutCubic)
        self._animacao.valueChanged.connect(lambda v: self.valor.setText(self._formato(float(v))))

    def definir(self, numero: float | None, formato=formatar_brl, delta: str = "", tom: str = "neutro",
                serie: list[float] | None = None) -> None:
        self._formato = formato
        self._animacao.stop()
        if numero is None:
            self.valor.setText("—")
            self._numero = 0.0
        else:
            self._animacao.setStartValue(float(self._numero))
            self._animacao.setEndValue(float(numero))
            self._animacao.start()
            self._numero = float(numero)
        self.delta.setText(delta or " ")
        definir_tom(self.delta, tom)
        self.tendencia.definir(serie or [])


class Segmentado(QFrame):
    """Grupo de opções excludentes."""

    mudou = pyqtSignal(str)

    def __init__(self, opcoes: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segmentado")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self._grupo = QButtonGroup(self)
        self._botoes: dict[str, QPushButton] = {}
        for chave, texto in opcoes:
            b = botao(texto, tipo="segmento")
            b.setCheckable(True)
            self._grupo.addButton(b)
            layout.addWidget(b)
            self._botoes[chave] = b
            b.clicked.connect(lambda _=False, k=chave: self.mudou.emit(k))
        if opcoes:
            self._botoes[opcoes[0][0]].setChecked(True)

    def selecionar(self, chave: str) -> None:
        if chave in self._botoes:
            self._botoes[chave].setChecked(True)

    def atual(self) -> str:
        for chave, b in self._botoes.items():
            if b.isChecked():
                return chave
        return ""


class SeletorPeriodo(QWidget):
    def __init__(self, estado: Estado, parent=None):
        super().__init__(parent)
        self.estado = estado
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.anterior = botao(icone="esquerda", tipo="fantasma", dica="Mês anterior (Alt+←)")
        self.proximo = botao(icone="direita", tipo="fantasma", dica="Próximo mês (Alt+→)")
        self.texto = QLabel()
        self.texto.setAlignment(Qt.AlignCenter)
        self.texto.setMinimumWidth(138)
        self.texto.setFont(fonte(15, QFont.DemiBold))
        layout.addWidget(self.anterior)
        layout.addWidget(self.texto)
        layout.addWidget(self.proximo)
        self.anterior.clicked.connect(lambda: estado.avancar(-1))
        self.proximo.clicked.connect(lambda: estado.avancar(1))
        estado.periodo_mudou.connect(self.atualizar)
        self.atualizar()

    def atualizar(self) -> None:
        self.texto.setText(rotulo_periodo(*self.estado.periodo))


class IconeStatus(QLabel):
    """Ícone colorido + texto ao lado: o significado nunca depende só da cor."""

    NIVEIS = {"critico": ("aviso", "critico"), "alerta": ("aviso", "alerta"), "bom": ("check", "bom"), "info": ("info", "tinta3")}

    def __init__(self, nivel: str, parent=None):
        super().__init__(parent)
        self.nivel = nivel
        self.setFixedSize(20, 20)
        self.atualizar()
        T.mudou.connect(self.atualizar)

    def atualizar(self) -> None:
        nome, token = self.NIVEIS[self.nivel]
        self.setPixmap(pixmap_icone(nome, T.c[token], 18))


class EstadoVazio(QWidget):
    def __init__(self, titulo: str, texto: str = "", icone: str = "info", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 28, 16, 28)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignCenter)
        self._icone = QLabel()
        self._icone.setAlignment(Qt.AlignCenter)
        self._nome = icone
        layout.addWidget(self._icone)
        self.titulo = rotulo(titulo, "h2")
        self.titulo.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.titulo)
        self.texto = rotulo(texto, "mudo")
        self.texto.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.texto)
        self._pintar()
        T.mudou.connect(self._pintar)

    def _pintar(self) -> None:
        self._icone.setPixmap(pixmap_icone(self._nome, T.c["tinta3"], 28))


class Toast(QFrame):
    """Aviso flutuante e breve, com botão opcional de desfazer."""

    desfazer = pyqtSignal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(12)
        self.texto = QLabel()
        layout.addWidget(self.texto)
        self.acao = QPushButton("Desfazer")
        self.acao.setCursor(Qt.PointingHandCursor)
        self.acao.clicked.connect(self._ao_desfazer)
        layout.addWidget(self.acao)
        sombra = QGraphicsDropShadowEffect(self, blurRadius=24, offset=QPoint(0, 6))
        sombra.setColor(QColor(0, 0, 0, 110))
        self.setGraphicsEffect(sombra)
        self._timer = QTimer(self, singleShot=True, timeout=self._esconder)
        self._anim = QPropertyAnimation(self, b"pos", self, duration=220, easingCurve=QEasingCurve.OutCubic)
        self.hide()

    def _ao_desfazer(self) -> None:
        self._esconder()
        self.desfazer.emit()

    def _posicoes(self) -> tuple[QPoint, QPoint]:
        pai = self.parentWidget()
        x = (pai.width() - self.width()) // 2
        return QPoint(x, pai.height()), QPoint(x, pai.height() - self.height() - 24)

    def mostrar(self, texto: str, com_desfazer: bool = False) -> None:
        self.texto.setText(texto)
        self.acao.setVisible(com_desfazer)
        self.adjustSize()
        fora, dentro = self._posicoes()
        self._anim.stop()
        try:
            self._anim.finished.disconnect()
        except TypeError:
            pass
        self.move(fora)
        self.show()
        self.raise_()
        self._anim.setStartValue(fora)
        self._anim.setEndValue(dentro)
        self._anim.start()
        self._timer.start(6000 if com_desfazer else 3000)

    def _esconder(self) -> None:
        self._timer.stop()
        fora, _ = self._posicoes()
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(fora)
        self._anim.finished.connect(self.hide)
        self._anim.start()

    def reposicionar(self) -> None:
        if self.isVisible():
            self.move(self._posicoes()[1])


def aparecer(widget: QWidget, duracao: int = 180) -> None:
    """Transição suave de opacidade; o efeito é removido ao terminar."""
    efeito = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(efeito)
    animacao = QPropertyAnimation(efeito, b"opacity", widget, duration=duracao, startValue=0.0, endValue=1.0,
                                  easingCurve=QEasingCurve.OutCubic)
    animacao.finished.connect(lambda: widget.setGraphicsEffect(None))
    animacao.start(QPropertyAnimation.DeleteWhenStopped)
