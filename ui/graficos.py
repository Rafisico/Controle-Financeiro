"""Gráficos desenhados com QPainter: animam, respondem ao mouse e seguem o tema."""
from __future__ import annotations

import math

from PyQt5.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from ..dominio import MESES, MESES_CURTOS, formatar_brl, formatar_compacto, formatar_pct
from .tema import T, fonte


def escala_redonda(maximo: float, passos: int = 4) -> tuple[float, float]:
    """Retorna (topo, passo) com números redondos para o eixo."""
    if maximo <= 0:
        return 100.0, 25.0
    bruto = maximo / passos
    magnitude = 10 ** math.floor(math.log10(bruto))
    for fator in (1, 2, 2.5, 5, 10):
        passo = fator * magnitude
        if passo >= bruto:
            return passo * math.ceil(maximo / passo), passo
    return maximo, bruto


def tinta_sobre(cor: QColor) -> str:
    """Branco ou quase preto, o que tiver mais contraste com o fundo (WCAG)."""
    def linear(canal: float) -> float:
        return canal / 12.92 if canal <= 0.03928 else ((canal + 0.055) / 1.055) ** 2.4

    luz = 0.2126 * linear(cor.redF()) + 0.7152 * linear(cor.greenF()) + 0.0722 * linear(cor.blueF())
    return "#ffffff" if 1.05 / (luz + 0.05) >= (luz + 0.05) / 0.05 else "#0b0b0b"


def barra_arredondada(x: float, y: float, largura: float, altura: float, raio: float = 4) -> QPainterPath:
    """Barra com ponta arredondada e base reta, ancorada na linha de base."""
    caminho = QPainterPath()
    if altura <= 0:
        return caminho
    raio = min(raio, largura / 2, altura)
    caminho.moveTo(x, y + altura)
    caminho.lineTo(x, y + raio)
    caminho.quadTo(x, y, x + raio, y)
    caminho.lineTo(x + largura - raio, y)
    caminho.quadTo(x + largura, y, x + largura, y + raio)
    caminho.lineTo(x + largura, y + altura)
    caminho.closeSubpath()
    return caminho


class GraficoBase(QWidget):
    """Animação de entrada, área de dica flutuante e atualização com o tema."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._progresso = 1.0
        self._animacao = QVariantAnimation(self, duration=450, startValue=0.0, endValue=1.0,
                                           easingCurve=QEasingCurve.OutCubic)
        self._animacao.valueChanged.connect(self._ao_animar)
        self._mouse: QPointF | None = None
        T.mudou.connect(self.update)

    def _ao_animar(self, valor) -> None:
        self._progresso = float(valor)
        self.update()

    def animar(self) -> None:
        self._animacao.stop()
        self._progresso = 0.0
        self._animacao.start()

    def leaveEvent(self, evento) -> None:
        self._mouse = None
        self.ao_sair()
        self.update()
        super().leaveEvent(evento)

    def ao_sair(self) -> None:
        pass

    def desenhar_dica(self, p: QPainter, ancora: QPointF, titulo: str, linhas: list[tuple[QColor | None, str, str]]) -> None:
        """Cartão flutuante que nunca sai dos limites do gráfico."""
        fonte_titulo, fonte_linha = fonte(14, QFont.DemiBold), fonte(14)
        mt, ml = QFontMetrics(fonte_titulo), QFontMetrics(fonte_linha)
        largura = mt.horizontalAdvance(titulo)
        for _, rotulo, valor in linhas:
            largura = max(largura, 14 + ml.horizontalAdvance(rotulo) + 18 + ml.horizontalAdvance(valor))
        largura += 24
        altura = 16 + mt.height() + len(linhas) * (ml.height() + 3)
        x = ancora.x() + 14
        if x + largura > self.width() - 4:
            x = ancora.x() - largura - 14
        x = max(4, x)
        y = min(max(4, ancora.y() - altura / 2), self.height() - altura - 4)
        cartao = QRectF(x, y, largura, altura)
        c = T.c
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(c["borda_forte"]), 1))
        p.setBrush(QColor(c["superficie"]))
        p.drawRoundedRect(cartao, 8, 8)
        p.setFont(fonte_titulo)
        p.setPen(QColor(c["tinta"]))
        p.drawText(QRectF(x + 12, y + 8, largura - 24, mt.height()), Qt.AlignLeft | Qt.AlignVCenter, titulo)
        p.setFont(fonte_linha)
        yy = y + 11 + mt.height()
        for cor, rotulo, valor in linhas:
            rx = x + 12
            if cor is not None:
                p.setPen(Qt.NoPen)
                p.setBrush(cor)
                p.drawRoundedRect(QRectF(rx, yy + ml.height() / 2 - 4, 8, 8), 2, 2)
                rx += 14
            p.setPen(QColor(c["tinta2"]))
            p.drawText(QRectF(rx, yy, largura, ml.height()), Qt.AlignLeft | Qt.AlignVCenter, rotulo)
            p.setPen(QColor(c["tinta"]))
            p.drawText(QRectF(x + 12, yy, largura - 24, ml.height()), Qt.AlignRight | Qt.AlignVCenter, valor)
            yy += ml.height() + 3

    def desenhar_legenda(self, p: QPainter, x: float, y: float, itens: list[tuple[QColor, str]]) -> None:
        p.setFont(fonte(14))
        metrica = QFontMetrics(p.font())
        for cor, rotulo in itens:
            p.setPen(Qt.NoPen)
            p.setBrush(cor)
            p.drawRoundedRect(QRectF(x, y + 3, 10, 10), 3, 3)
            p.setPen(QColor(T.c["tinta2"]))
            p.drawText(QRectF(x + 15, y, 300, 16), Qt.AlignLeft | Qt.AlignVCenter, rotulo)
            x += 15 + metrica.horizontalAdvance(rotulo) + 16


class BarrasFluxo(GraficoBase):
    """Entradas e gastos por mês. Clique em um mês para abri-lo."""

    mes_clicado = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(270)
        self.dados: list[dict] = []
        self.selecionado: tuple[int, int] | None = None
        self._hover = -1
        self._faixas: list[QRectF] = []

    def definir(self, dados: list[dict], selecionado: tuple[int, int] | None = None, animar: bool = True) -> None:
        self.dados, self.selecionado = dados, selecionado
        self._hover = -1
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, evento) -> None:
        self._mouse = QPointF(evento.pos())
        novo = next((i for i, f in enumerate(self._faixas) if f.contains(self._mouse)), -1)
        if novo != self._hover or novo >= 0:
            self._hover = novo
            self.setCursor(Qt.PointingHandCursor if novo >= 0 else Qt.ArrowCursor)
            self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def mousePressEvent(self, evento) -> None:
        if evento.button() == Qt.LeftButton and 0 <= self._hover < len(self.dados):
            d = self.dados[self._hover]
            self.mes_clicado.emit(d["ano"], d["mes"])

    def paintEvent(self, _evento) -> None:
        if not self.dados:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        cor_e, cor_s = QColor(c["entradas"]), QColor(c["saidas"])
        self.desenhar_legenda(p, 0, 0, [(cor_e, "Entradas"), (cor_s, "Gastos")])
        p.setFont(fonte(12))
        topo, passo = escala_redonda(max(max(d["entradas"], d["saidas"]) for d in self.dados))
        esquerda = max(QFontMetrics(p.font()).horizontalAdvance(formatar_compacto(topo)) + 10, 38)
        area = QRectF(esquerda, 30, self.width() - esquerda, self.height() - 30 - 26)
        passos = max(1, round(topo / passo))
        for i in range(passos + 1):
            valor = passo * i
            y = area.bottom() - area.height() * valor / topo
            p.setPen(QPen(QColor(c["base"] if i == 0 else c["grade"]), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(0, y - 9, esquerda - 8, 18), Qt.AlignRight | Qt.AlignVCenter, formatar_compacto(valor))

        faixa_l = area.width() / len(self.dados)
        barra = min(14.0, max(4.0, faixa_l * 0.28))
        self._faixas = []
        for i, d in enumerate(self.dados):
            x = area.left() + i * faixa_l
            faixa = QRectF(x, area.top(), faixa_l, area.height() + 26)
            self._faixas.append(faixa)
            atual = self.selecionado == (d["ano"], d["mes"])
            if atual or i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c["destaque_suave"] if atual else c["hover"]))
                p.drawRoundedRect(faixa.adjusted(2, -4, -2, 0), 8, 8)
            centro = x + faixa_l / 2
            for j, (valor, cor) in enumerate(((d["entradas"], cor_e), (d["saidas"], cor_s))):
                altura = area.height() * valor / topo * self._progresso
                if valor > 0:
                    altura = max(altura, 2 * self._progresso)
                bx = centro - barra - 1 if j == 0 else centro + 1
                p.fillPath(barra_arredondada(bx, area.bottom() - altura, barra, altura), cor)
            p.setFont(fonte(12, QFont.DemiBold if atual else QFont.Normal))
            p.setPen(QColor(c["tinta"] if atual else c["tinta3"]))
            p.drawText(QRectF(x, area.bottom() + 5, faixa_l, 18), Qt.AlignCenter, d["rotulo"])

        if 0 <= self._hover < len(self.dados) and self._mouse is not None:
            d = self.dados[self._hover]
            self.desenhar_dica(p, self._mouse, f"{MESES[d['mes'] - 1]} {d['ano']}", [
                (cor_e, "Entradas", formatar_brl(d["entradas"])),
                (cor_s, "Gastos", formatar_brl(d["saidas"])),
                (None, "Resultado", formatar_brl(d["resultado"], sinal=True))])


class BarrasRanking(GraficoBase):
    """Categorias ordenadas; o traço marca o valor do mês anterior. Clique para filtrar."""

    item_clicado = pyqtSignal(str)
    ALTURA_LINHA = 34

    def __init__(self, cor: str = "saidas", parent=None):
        super().__init__(parent)
        self.token_cor = cor
        self.itens: list[dict] = []
        self.mostrar_anterior = True
        self._hover = -1

    def definir(self, itens: list[dict], limite: int = 8, animar: bool = True) -> None:
        if len(itens) > limite:
            resto = itens[limite - 1:]
            agregado = {"nome": f"Outras ({len(resto)})", "valor": sum(i["valor"] for i in resto),
                        "anterior": sum(i["anterior"] for i in resto), "pct": sum(i["pct"] for i in resto), "agregado": True}
            itens = itens[:limite - 1] + [agregado]
        self.itens = itens
        self._hover = -1
        self.setFixedHeight(max(1, len(itens)) * self.ALTURA_LINHA + (26 if self.mostrar_anterior else 4))
        if animar:
            self.animar()
        self.update()

    def _indice(self, y: float) -> int:
        indice = int(y // self.ALTURA_LINHA)
        return indice if 0 <= indice < len(self.itens) else -1

    def mouseMoveEvent(self, evento) -> None:
        self._mouse = QPointF(evento.pos())
        self._hover = self._indice(evento.pos().y())
        clicavel = self._hover >= 0 and not self.itens[self._hover].get("agregado")
        self.setCursor(Qt.PointingHandCursor if clicavel else Qt.ArrowCursor)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def mousePressEvent(self, evento) -> None:
        indice = self._indice(evento.pos().y())
        if indice >= 0 and not self.itens[indice].get("agregado") and evento.button() == Qt.LeftButton:
            self.item_clicado.emit(self.itens[indice]["nome"])

    def paintEvent(self, _evento) -> None:
        if not self.itens:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        p.setFont(fonte(14))
        metrica = QFontMetrics(p.font())
        col_nome = min(150, max(metrica.horizontalAdvance(i["nome"]) for i in self.itens) + 14)
        col_valor = max(metrica.horizontalAdvance(formatar_brl(i["valor"])) for i in self.itens) + 12
        trilha = max(20.0, self.width() - col_nome - col_valor)
        maximo = max(max(i["valor"], i["anterior"]) for i in self.itens) or 1
        cor = QColor(c[self.token_cor])
        for i, item in enumerate(self.itens):
            y = i * self.ALTURA_LINHA
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c["hover"]))
                p.drawRoundedRect(QRectF(-0, y + 1, self.width(), self.ALTURA_LINHA - 2), 6, 6)
            p.setPen(QColor(c["tinta2"]))
            nome = metrica.elidedText(item["nome"], Qt.ElideRight, col_nome - 12)
            p.drawText(QRectF(6, y, col_nome - 6, self.ALTURA_LINHA), Qt.AlignLeft | Qt.AlignVCenter, nome)
            largura = trilha * item["valor"] / maximo * self._progresso
            cy = y + self.ALTURA_LINHA / 2
            caminho = QPainterPath()
            caminho.addRoundedRect(QRectF(col_nome, cy - 6, max(largura, 2), 12), 4, 4)
            p.fillPath(caminho, cor)
            if item["anterior"] > 0:
                x = col_nome + trilha * item["anterior"] / maximo
                p.setPen(QPen(QColor(c["tinta"]), 2))
                p.drawLine(QPointF(x, cy - 9), QPointF(x, cy + 9))
            p.setPen(QColor(c["tinta"]))
            p.drawText(QRectF(self.width() - col_valor, y, col_valor - 6, self.ALTURA_LINHA),
                       Qt.AlignRight | Qt.AlignVCenter, formatar_brl(item["valor"]))
        if self.mostrar_anterior:
            rodape = len(self.itens) * self.ALTURA_LINHA + 8
            p.setPen(QPen(QColor(c["tinta"]), 2))
            p.drawLine(QPointF(8, rodape + 2), QPointF(8, rodape + 14))
            p.setFont(fonte(12))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(15, rodape, 300, 16), Qt.AlignLeft | Qt.AlignVCenter, "Mês anterior")
        if 0 <= self._hover < len(self.itens) and self._mouse is not None:
            item = self.itens[self._hover]
            linhas = [(cor, "Valor" if not self.mostrar_anterior else "Neste mês", formatar_brl(item["valor"]))]
            if self.mostrar_anterior:
                linhas.append((None, "Mês anterior", formatar_brl(item["anterior"])))
            linhas.append((None, "Participação", formatar_pct(item["pct"], 1)))
            self.desenhar_dica(p, self._mouse, item["nome"], linhas)


class BarraSegmentada(GraficoBase):
    """Um todo dividido em partes: essencial, não essencial e investimento."""

    CORES = {"Essencial": "entradas", "Não essencial": "saidas", "Investimento": "serie3"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self.partes: list[dict] = []
        self._retangulos: list[QRectF] = []
        self._hover = -1

    def definir(self, partes: list[dict], animar: bool = True) -> None:
        self.partes = partes
        self.setFixedHeight(max(92, 40 + 20 * len(partes)))
        if animar:
            self.animar()
        self.update()

    def _cor(self, nome: str) -> QColor:
        return QColor(T.c[self.CORES.get(nome, "serie4")])

    def mouseMoveEvent(self, evento) -> None:
        self._mouse = QPointF(evento.pos())
        self._hover = next((i for i, r in enumerate(self._retangulos) if r.contains(self._mouse)), -1)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _evento) -> None:
        if not self.partes:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lacuna = 2
        util = self.width() - lacuna * (len(self.partes) - 1)
        x = 0.0
        self._retangulos = []
        p.setFont(fonte(14, QFont.DemiBold))
        metrica = QFontMetrics(p.font())
        for parte in self.partes:
            largura = util * parte["pct"] / 100
            r = QRectF(x, 0, max(1.0, largura * self._progresso), 28)
            self._retangulos.append(QRectF(x, 0, largura, 28))
            cor = self._cor(parte["nome"])
            caminho = QPainterPath()
            caminho.addRoundedRect(r, 4, 4)
            p.fillPath(caminho, cor)
            rotulo = formatar_pct(parte["pct"])
            if metrica.horizontalAdvance(rotulo) + 16 <= largura and self._progresso > 0.8:
                p.setPen(QColor("#ffffff"))
                p.drawText(r.adjusted(8, 0, -4, 0), Qt.AlignLeft | Qt.AlignVCenter, rotulo)
            x += largura + lacuna
        p.setFont(fonte(14))
        y = 40
        for parte in self.partes:
            p.setPen(Qt.NoPen)
            p.setBrush(self._cor(parte["nome"]))
            p.drawRoundedRect(QRectF(0, y + 4, 10, 10), 3, 3)
            p.setPen(QColor(T.c["tinta2"]))
            p.drawText(QRectF(16, y, self.width() - 16, 18), Qt.AlignLeft | Qt.AlignVCenter, parte["nome"])
            p.setPen(QColor(T.c["tinta"]))
            p.drawText(QRectF(0, y, self.width(), 18), Qt.AlignRight | Qt.AlignVCenter, formatar_brl(parte["valor"]))
            y += 20
        if 0 <= self._hover < len(self.partes) and self._mouse is not None:
            parte = self.partes[self._hover]
            self.desenhar_dica(p, self._mouse, parte["nome"], [(self._cor(parte["nome"]), formatar_pct(parte["pct"], 1), formatar_brl(parte["valor"]))])


class Sparkline(GraficoBase):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(30)
        self.valores: list[float] = []

    def definir(self, valores: list[float]) -> None:
        self.valores = valores
        self.animar()

    def paintEvent(self, _evento) -> None:
        if len(self.valores) < 2 or max(map(abs, self.valores)) == 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        minimo, maximo = min(self.valores), max(self.valores)
        amplitude = (maximo - minimo) or 1
        margem = 5
        largura, altura = self.width() - 2 * margem, self.height() - 2 * margem
        passo = largura / (len(self.valores) - 1)
        pontos = [QPointF(margem + i * passo, margem + altura * (1 - (v - minimo) / amplitude)) for i, v in enumerate(self.valores)]
        visiveis = max(2, round(len(pontos) * self._progresso))
        caminho = QPainterPath(pontos[0])
        for ponto in pontos[1:visiveis]:
            caminho.lineTo(ponto)
        p.setPen(QPen(QColor(T.c["borda_forte"]), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(caminho)
        if visiveis == len(pontos):
            p.setPen(QPen(QColor(T.c["superficie"]), 2))
            p.setBrush(QColor(T.c["destaque"]))
            p.drawEllipse(pontos[-1], 4, 4)


class Medidor(GraficoBase):
    """Barra de progresso de orçamento; a cor indica o nível e o texto ao lado confirma."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(8)
        self.pct = 0.0
        self.nivel = "ok"

    def definir(self, pct: float, nivel: str) -> None:
        self.pct, self.nivel = pct, nivel
        self.animar()

    def paintEvent(self, _evento) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.c["superficie2"]))
        r = QRectF(0, 0, self.width(), self.height())
        p.drawRoundedRect(r, 4, 4)
        token = {"ok": "destaque", "alerta": "alerta", "critico": "critico"}[self.nivel]
        p.setBrush(QColor(T.c[token]))
        largura = self.width() * min(self.pct, 100) / 100 * self._progresso
        if largura > 0:
            p.drawRoundedRect(QRectF(0, 0, max(largura, 8), self.height()), 4, 4)


class MapaCalor(GraficoBase):
    """Categoria × mês em tons de uma só cor, com os valores escritos nas células."""

    celula_clicada = pyqtSignal(str, int)
    ALTURA = 32

    def __init__(self, parent=None):
        super().__init__(parent)
        self.matriz = None
        self._hover: tuple[int, int] | None = None
        self._geo = (130.0, 50.0)

    def definir(self, matriz, animar: bool = True) -> None:
        self.matriz = matriz
        self._hover = None
        self.setFixedHeight((len(matriz) + 1) * self.ALTURA + 44 if len(matriz) else 60)
        if animar:
            self.animar()
        self.update()

    def _cor(self, valor: float, maximo: float) -> QColor:
        rampa = T.c["calor"]
        indice = min(len(rampa) - 1, int(math.sqrt(valor / maximo) * len(rampa))) if maximo else 0
        return QColor(rampa[indice])

    def _celula(self, pos) -> tuple[int, int] | None:
        col_nome, col = self._geo
        linha = int(pos.y() // self.ALTURA) - 1
        coluna = int((pos.x() - col_nome) // col)
        if self.matriz is not None and 0 <= linha < len(self.matriz) and 0 <= coluna < 12 and pos.x() >= col_nome:
            return linha, coluna
        return None

    def mouseMoveEvent(self, evento) -> None:
        self._mouse = QPointF(evento.pos())
        self._hover = self._celula(evento.pos())
        self.setCursor(Qt.PointingHandCursor if self._hover else Qt.ArrowCursor)
        self.update()

    def ao_sair(self) -> None:
        self._hover = None

    def mousePressEvent(self, evento) -> None:
        celula = self._celula(evento.pos())
        if celula and evento.button() == Qt.LeftButton:
            self.celula_clicada.emit(str(self.matriz.index[celula[0]]), celula[1] + 1)

    def paintEvent(self, _evento) -> None:
        if self.matriz is None or not len(self.matriz):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        col_nome = 130.0
        col_total = 82.0
        col = (self.width() - col_nome - col_total) / 12
        self._geo = (col_nome, col)
        p.setFont(fonte(12, QFont.DemiBold))
        p.setPen(QColor(c["tinta3"]))
        for i, nome in enumerate(MESES_CURTOS):
            p.drawText(QRectF(col_nome + i * col, 0, col, self.ALTURA), Qt.AlignCenter, nome)
        p.drawText(QRectF(self.width() - col_total, 0, col_total - 6, self.ALTURA), Qt.AlignRight | Qt.AlignVCenter, "Total")
        valores = self.matriz.values
        maximo = float(valores.max()) if valores.size else 0.0
        metrica = QFontMetrics(fonte(12))
        for l, (categoria, linha) in enumerate(self.matriz.iterrows()):
            y = (l + 1) * self.ALTURA
            p.setFont(fonte(14))
            p.setPen(QColor(c["tinta2"]))
            nome = QFontMetrics(p.font()).elidedText(str(categoria), Qt.ElideRight, int(col_nome) - 12)
            p.drawText(QRectF(0, y, col_nome - 8, self.ALTURA), Qt.AlignLeft | Qt.AlignVCenter, nome)
            p.setFont(fonte(12))
            for m, valor in enumerate(linha.values):
                r = QRectF(col_nome + m * col + 1, y + 1, col - 2, self.ALTURA - 2)
                if valor > 0:
                    cor = self._cor(float(valor), maximo)
                    cor.setAlphaF(self._progresso)
                    p.setPen(Qt.NoPen)
                    p.setBrush(cor)
                    p.drawRoundedRect(r, 4, 4)
                    texto = formatar_compacto(float(valor))
                    if metrica.horizontalAdvance(texto) + 6 <= r.width():
                        p.setPen(QColor(tinta_sobre(cor)))
                        p.drawText(r, Qt.AlignCenter, texto)
                else:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(c["superficie2"]))
                    p.drawRoundedRect(r, 4, 4)
                if self._hover == (l, m):
                    p.setPen(QPen(QColor(c["tinta"]), 2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r, 4, 4)
            p.setFont(fonte(14, QFont.DemiBold))
            p.setPen(QColor(c["tinta"]))
            p.drawText(QRectF(self.width() - col_total, y, col_total - 6, self.ALTURA), Qt.AlignRight | Qt.AlignVCenter,
                       formatar_compacto(float(linha.sum())))
        # Totais por mês
        y = (len(self.matriz) + 1) * self.ALTURA
        p.setPen(QPen(QColor(c["base"]), 1))
        p.drawLine(QPointF(0, y + 1), QPointF(self.width(), y + 1))
        p.setFont(fonte(12, QFont.DemiBold))
        p.setPen(QColor(c["tinta"]))
        p.drawText(QRectF(0, y + 2, col_nome, 26), Qt.AlignLeft | Qt.AlignVCenter, "Total")
        for m in range(12):
            soma = float(self.matriz.iloc[:, m].sum())
            if soma:
                p.drawText(QRectF(col_nome + m * col, y + 2, col, 26), Qt.AlignCenter, formatar_compacto(soma))
        p.drawText(QRectF(self.width() - col_total, y + 2, col_total - 6, 26), Qt.AlignRight | Qt.AlignVCenter,
                   formatar_compacto(float(valores.sum())))
        if self._hover and self._mouse is not None:
            l, m = self._hover
            valor = float(self.matriz.iat[l, m])
            total = float(self.matriz.iloc[:, m].sum())
            self.desenhar_dica(p, self._mouse, f"{self.matriz.index[l]} · {MESES[m]}", [
                (None, "Gasto", formatar_brl(valor)), (None, "Do mês", formatar_pct(valor / total * 100 if total else 0, 1))])


class LinhaSaldo(GraficoBase):
    """Evolução do saldo somado de todas as contas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.pontos: list[dict] = []
        self._hover = -1
        self._xs: list[float] = []

    def definir(self, pontos: list[dict], animar: bool = True) -> None:
        self.pontos = pontos
        self._hover = -1
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, evento) -> None:
        self._mouse = QPointF(evento.pos())
        if self._xs:
            self._hover = min(range(len(self._xs)), key=lambda i: abs(self._xs[i] - evento.pos().x()))
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _evento) -> None:
        if not self.pontos:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        valores = [d["valor"] for d in self.pontos]
        maior = max(max(valores), 0.0)
        menor = min(min(valores), 0.0)
        topo, passo = escala_redonda(max(abs(maior), abs(menor)))
        limite_sup = passo * math.ceil(maior / passo) if maior > 0 else 0.0
        limite_inf = passo * math.floor(menor / passo) if menor < 0 else 0.0
        amplitude = (limite_sup - limite_inf) or 1
        p.setFont(fonte(12))
        esquerda = max(QFontMetrics(p.font()).horizontalAdvance(formatar_compacto(limite_inf if abs(limite_inf) > limite_sup else limite_sup)) + 10, 44)
        area = QRectF(esquerda, 12, self.width() - esquerda - 74, self.height() - 12 - 26)

        def y_de(valor: float) -> float:
            return area.bottom() - area.height() * (valor - limite_inf) / amplitude

        marca = limite_inf
        while marca <= limite_sup + 0.01:
            y = y_de(marca)
            p.setPen(QPen(QColor(c["base"] if abs(marca) < 0.01 else c["grade"]), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(0, y - 9, esquerda - 8, 18), Qt.AlignRight | Qt.AlignVCenter, formatar_compacto(marca))
            marca += passo

        n = len(self.pontos)
        passo_x = area.width() / max(1, n - 1)
        self._xs = [area.left() + (i * passo_x if n > 1 else area.width() / 2) for i in range(n)]
        pontos = [QPointF(self._xs[i], y_de(valores[i])) for i in range(n)]
        salto = max(1, n // 12)
        p.setPen(QColor(c["tinta3"]))
        for i, d in enumerate(self.pontos):
            if i % salto == 0 or i == n - 1:
                p.drawText(QRectF(self._xs[i] - 30, area.bottom() + 6, 60, 18), Qt.AlignCenter, d["rotulo"])

        cor = QColor(c["entradas"])
        p.save()
        p.setClipRect(QRectF(0, 0, area.left() + (area.width() + 80) * self._progresso, self.height()))
        if n > 1:
            area_path = QPainterPath(QPointF(pontos[0].x(), y_de(0)))
            for ponto in pontos:
                area_path.lineTo(ponto)
            area_path.lineTo(pontos[-1].x(), y_de(0))
            area_path.closeSubpath()
            lavagem = QColor(cor)
            lavagem.setAlphaF(0.10)
            p.fillPath(area_path, lavagem)
            linha = QPainterPath(pontos[0])
            for ponto in pontos[1:]:
                linha.lineTo(ponto)
            p.setPen(QPen(cor, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(linha)
        p.setPen(QPen(QColor(c["superficie"]), 2))
        p.setBrush(cor)
        p.drawEllipse(pontos[-1], 5, 5)
        p.setFont(fonte(12, QFont.DemiBold))
        p.setPen(QColor(c["tinta"]))
        p.drawText(QRectF(pontos[-1].x() + 8, pontos[-1].y() - 9, 70, 18), Qt.AlignLeft | Qt.AlignVCenter, formatar_compacto(valores[-1]))
        p.restore()
        if 0 <= self._hover < n and self._mouse is not None:
            ponto = pontos[self._hover]
            p.setPen(QPen(QColor(c["base"]), 1))
            p.drawLine(QPointF(ponto.x(), area.top()), QPointF(ponto.x(), area.bottom()))
            p.setPen(QPen(QColor(c["superficie"]), 2))
            p.setBrush(cor)
            p.drawEllipse(ponto, 5, 5)
            d = self.pontos[self._hover]
            self.desenhar_dica(p, ponto, f"{MESES[d['mes'] - 1]} {d['ano']}", [(cor, "Saldo total", formatar_brl(d["valor"]))])
