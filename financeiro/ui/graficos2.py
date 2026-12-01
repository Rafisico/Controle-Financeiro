"""Gráficos de análise: pizza, linhas, calendário, mapa de áreas, cascata e afins."""
from __future__ import annotations

import math
from datetime import date, timedelta

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen

from ..dominio import MESES, MESES_CURTOS, formatar_brl, formatar_compacto, formatar_pct
from .graficos import GraficoBase, barra_arredondada, escala_redonda, tinta_sobre
from .tema import T, fonte

DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def cor_categoria(nome: str, ordem: list[str]) -> QColor:
    """A cor acompanha a categoria em todos os gráficos; da oitava em diante, cinza."""
    paleta = T.c["categ"]
    if nome in ordem and ordem.index(nome) < len(paleta):
        return QColor(paleta[ordem.index(nome)])
    return QColor(T.c["borda_forte"])


def juntar_sem_cor(itens: list[dict], ordem: list[str]) -> list[dict]:
    """Duas fatias do mesmo cinza não se distinguem: as categorias sem cor própria vão para "Outras"."""
    com_cor = set(ordem[:len(T.c["categ"])])
    resto = [i for i in itens if i.get("agregado") or i["nome"] not in com_cor]
    if len(resto) < 2:
        return itens
    qtd = sum(i.get("qtd", 1) for i in resto)
    return [i for i in itens if i not in resto] + [{"nome": f"Outras ({qtd})", "valor": round(sum(i["valor"] for i in resto), 2),
                                                    "pct": sum(i["pct"] for i in resto), "agregado": True, "qtd": qtd}]


class Pizza(GraficoBase):
    """Partes do todo, com legenda ao lado. Clique para ver os lançamentos."""

    item_clicado = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(260)
        self.itens: list[dict] = []
        self.ordem: list[str] = []
        self._hover = -1

    def definir(self, itens: list[dict], ordem: list[str], animar: bool = True) -> None:
        self.itens, self.ordem = juntar_sem_cor(itens, ordem), ordem
        self._hover = -1
        self.setMinimumHeight(max(260, len(self.itens) * 26 + 8))
        if animar:
            self.animar()
        self.update()

    def _geometria(self) -> tuple[QRectF, float]:
        lado = min(self.height() - 8, self.width() * 0.5)
        return QRectF(4, (self.height() - lado) / 2, lado, lado), lado

    def _indice(self, pos) -> int:
        r, lado = self._geometria()
        dx, dy = pos.x() - r.center().x(), pos.y() - r.center().y()
        dist = math.hypot(dx, dy)
        if lado * 0.31 <= dist <= lado / 2:
            ang = (90 - math.degrees(math.atan2(-dy, dx))) % 360
            soma = 0.0
            for i, it in enumerate(self.itens):
                soma += it["pct"] * 3.6
                if ang <= soma:
                    return i
        lx = r.right() + 18
        if pos.x() >= lx:
            i = int((pos.y() - self._topo_legenda()) // 26)
            if 0 <= i < len(self.itens):
                return i
        return -1

    def _topo_legenda(self) -> float:
        return (self.height() - len(self.itens) * 26) / 2

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = self._indice(e.pos())
        self.setCursor(Qt.PointingHandCursor if self._hover >= 0 and not self.itens[self._hover].get("agregado") else Qt.ArrowCursor)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def mousePressEvent(self, e) -> None:
        i = self._indice(e.pos())
        if i >= 0 and e.button() == Qt.LeftButton and not self.itens[i].get("agregado"):
            self.item_clicado.emit(self.itens[i]["nome"])

    def paintEvent(self, _e) -> None:
        if not self.itens:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        r, lado = self._geometria()
        inicio = 90.0
        anel = lado * 0.19
        for i, it in enumerate(self.itens):
            arco = it["pct"] * 3.6 * self._progresso
            cor = cor_categoria(it["nome"], self.ordem)
            if self._hover >= 0 and i != self._hover:
                cor.setAlphaF(0.35)
            caneta = QPen(cor, anel, Qt.SolidLine, Qt.FlatCap)
            p.setPen(caneta)
            margem = anel / 2
            folga = 1.2 if arco > 2.4 else 0  # o espaço separa as fatias, sem contorno
            p.drawArc(r.adjusted(margem, margem, -margem, -margem), int((inicio - folga / 2) * 16), int(-(arco - folga) * 16))
            inicio -= arco
        total = sum(i["valor"] for i in self.itens)
        foco = self.itens[self._hover] if 0 <= self._hover < len(self.itens) else None
        p.setPen(QColor(c["tinta"]))
        p.setFont(fonte(17, QFont.DemiBold))
        p.drawText(r.adjusted(0, -12, 0, -12), Qt.AlignCenter, formatar_compacto(foco["valor"] if foco else total))
        p.setFont(fonte(12))
        p.setPen(QColor(c["tinta3"]))
        p.drawText(r.adjusted(0, 16, 0, 16), Qt.AlignCenter, formatar_pct(foco["pct"], 1) if foco else "total em R$")
        x = r.right() + 18
        y = self._topo_legenda()
        fm = QFontMetrics(fonte(13))
        for i, it in enumerate(self.itens):
            p.setPen(Qt.NoPen)
            cor = cor_categoria(it["nome"], self.ordem)
            p.setBrush(cor)
            p.drawRoundedRect(QRectF(x, y + 8, 10, 10), 3, 3)
            p.setFont(fonte(13, QFont.DemiBold if i == self._hover else QFont.Normal))
            p.setPen(QColor(c["tinta2"]))
            direita = self.width() - x - 16 - 44
            p.drawText(QRectF(x + 16, y, direita, 26), Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(it["nome"], Qt.ElideRight, int(direita)))
            p.setPen(QColor(c["tinta"]))
            p.drawText(QRectF(x, y, self.width() - x, 26), Qt.AlignRight | Qt.AlignVCenter, formatar_pct(it["pct"]))
            y += 26
        if foco and self._mouse is not None:
            self.desenhar_dica(p, self._mouse, foco["nome"], [(cor_categoria(foco["nome"], self.ordem), formatar_pct(foco["pct"], 1), formatar_brl(foco["valor"]))])


class LinhasRendaGastos(GraficoBase):
    """Renda e gastos no mesmo eixo. A distância entre as linhas é o que sobra."""

    mes_clicado = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.dados: list[dict] = []
        self._hover = -1
        self._xs: list[float] = []

    def definir(self, dados: list[dict], animar: bool = True) -> None:
        self.dados = dados
        self._hover = -1
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        if self._xs:
            self._hover = min(range(len(self._xs)), key=lambda i: abs(self._xs[i] - e.pos().x()))
            self.setCursor(Qt.PointingHandCursor)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def mousePressEvent(self, e) -> None:
        if 0 <= self._hover < len(self.dados) and e.button() == Qt.LeftButton:
            self.mes_clicado.emit(self.dados[self._hover]["ano"], self.dados[self._hover]["mes"])

    def paintEvent(self, _e) -> None:
        if not self.dados:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        cor_e, cor_s = QColor(c["entradas"]), QColor(c["saidas"])
        self.desenhar_legenda(p, 0, 0, [(cor_e, "Renda"), (cor_s, "Gastos")])
        topo, passo = escala_redonda(max(max(d["entradas"], d["saidas"]) for d in self.dados))
        p.setFont(fonte(12))
        esq = max(QFontMetrics(p.font()).horizontalAdvance(formatar_compacto(topo)) + 10, 38)
        area = QRectF(esq, 30, self.width() - esq - 60, self.height() - 30 - 24)
        for i in range(max(1, round(topo / passo)) + 1):
            v = passo * i
            y = area.bottom() - area.height() * v / topo
            p.setPen(QPen(QColor(c["base"] if i == 0 else c["grade"]), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(0, y - 9, esq - 8, 18), Qt.AlignRight | Qt.AlignVCenter, formatar_compacto(v))
        n = len(self.dados)
        passo_x = area.width() / max(1, n - 1)
        self._xs = [area.left() + i * passo_x for i in range(n)]
        for i, d in enumerate(self.dados):
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(self._xs[i] - 22, area.bottom() + 5, 44, 18), Qt.AlignCenter, d["rotulo"])

        def caminho(chave):
            pontos = [QPointF(self._xs[i], area.bottom() - area.height() * self.dados[i][chave] / topo) for i in range(n)]
            trilha = QPainterPath(pontos[0])
            for pt in pontos[1:]:
                trilha.lineTo(pt)
            return pontos, trilha

        p.save()
        p.setClipRect(QRectF(0, 0, area.left() + (area.width() + 80) * self._progresso, self.height()))
        for chave, cor, nome in (("entradas", cor_e, "Renda"), ("saidas", cor_s, "Gastos")):
            pontos, trilha = caminho(chave)
            p.setPen(QPen(cor, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(trilha)
            p.setPen(QPen(QColor(c["superficie"]), 2))
            p.setBrush(cor)
            p.drawEllipse(pontos[-1], 5, 5)
            p.setFont(fonte(12, QFont.DemiBold))
            p.setPen(QColor(c["tinta"]))
            p.drawText(QRectF(pontos[-1].x() + 8, pontos[-1].y() - 9, 54, 18), Qt.AlignLeft | Qt.AlignVCenter, formatar_compacto(self.dados[-1][chave]))
        p.restore()
        if 0 <= self._hover < n and self._mouse is not None:
            d = self.dados[self._hover]
            x = self._xs[self._hover]
            p.setPen(QPen(QColor(c["base"]), 1))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            for chave, cor in (("entradas", cor_e), ("saidas", cor_s)):
                y = area.bottom() - area.height() * d[chave] / topo
                p.setPen(QPen(QColor(c["superficie"]), 2))
                p.setBrush(cor)
                p.drawEllipse(QPointF(x, y), 5, 5)
            self.desenhar_dica(p, QPointF(x, self._mouse.y()), f"{MESES[d['mes'] - 1]} {d['ano']}", [
                (cor_e, "Renda", formatar_brl(d["entradas"])), (cor_s, "Gastos", formatar_brl(d["saidas"])),
                (None, "Sobra", formatar_brl(d["resultado"], sinal=True))])


class BarrasResultado(GraficoBase):
    """Quanto sobrou ou faltou em cada mês, a partir de uma única linha de base."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.dados: list[dict] = []
        self._hover = -1
        self._faixas: list[QRectF] = []

    def definir(self, dados: list[dict], animar: bool = True) -> None:
        self.dados = dados
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = next((i for i, f in enumerate(self._faixas) if f.contains(self._mouse)), -1)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _e) -> None:
        if not self.dados:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        valores = [d["resultado"] for d in self.dados]
        limite, passo = escala_redonda(max(max(map(abs, valores)), 1))
        sup = passo * math.ceil(max(max(valores), 0) / passo)
        inf = passo * math.floor(min(min(valores), 0) / passo)
        amp = (sup - inf) or 1
        p.setFont(fonte(12))
        esq = max(QFontMetrics(p.font()).horizontalAdvance(formatar_compacto(limite)) + 14, 44)
        area = QRectF(esq, 8, self.width() - esq, self.height() - 8 - 24)

        def y_de(v):
            return area.bottom() - area.height() * (v - inf) / amp

        v = inf
        while v <= sup + 0.01:
            p.setPen(QPen(QColor(c["base"] if abs(v) < 0.01 else c["grade"]), 1))
            p.drawLine(QPointF(area.left(), y_de(v)), QPointF(area.right(), y_de(v)))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(0, y_de(v) - 9, esq - 8, 18), Qt.AlignRight | Qt.AlignVCenter, formatar_compacto(v))
            v += passo
        faixa = area.width() / len(self.dados)
        barra = min(24.0, faixa * 0.55)
        self._faixas = []
        zero = y_de(0)
        for i, d in enumerate(self.dados):
            x = area.left() + i * faixa
            self._faixas.append(QRectF(x, area.top(), faixa, area.height() + 24))
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c["hover"]))
                p.drawRoundedRect(QRectF(x + 2, area.top(), faixa - 4, area.height() + 22), 6, 6)
            bx = x + (faixa - barra) / 2
            v = d["resultado"] * self._progresso
            altura = abs(y_de(v) - zero)
            if v >= 0:
                p.fillPath(barra_arredondada(bx, zero - altura, barra, altura), QColor(c["entradas"]))
            elif altura > 0:
                raio = min(4.0, barra / 2, altura)
                caminho = QPainterPath(QPointF(bx, zero))  # base reta na linha zero, ponta arredondada para baixo
                caminho.lineTo(bx, zero + altura - raio)
                caminho.quadTo(bx, zero + altura, bx + raio, zero + altura)
                caminho.lineTo(bx + barra - raio, zero + altura)
                caminho.quadTo(bx + barra, zero + altura, bx + barra, zero + altura - raio)
                caminho.lineTo(bx + barra, zero)
                caminho.closeSubpath()
                p.fillPath(caminho, QColor(c["saidas"]))
            p.setPen(QColor(c["tinta3"]))
            p.setFont(fonte(12))
            p.drawText(QRectF(x, area.bottom() + 5, faixa, 18), Qt.AlignCenter, d["rotulo"])
        if 0 <= self._hover < len(self.dados) and self._mouse is not None:
            d = self.dados[self._hover]
            pct = d["resultado"] / d["entradas"] * 100 if d["entradas"] else 0
            self.desenhar_dica(p, self._mouse, f"{MESES[d['mes'] - 1]} {d['ano']}", [
                (None, "Sobra" if d["resultado"] >= 0 else "Falta", formatar_brl(d["resultado"], sinal=True)),
                (None, "Da renda", formatar_pct(pct, 0, sinal=True))])


class BarrasPerfil(GraficoBase):
    """Fração essencial, não essencial e investimento em cada mês."""

    CORES = {"Essencial": "entradas", "Não essencial": "saidas", "Investimento": "serie3"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.dados: list[dict] = []
        self._hover = -1
        self._faixas: list[QRectF] = []

    def definir(self, dados: list[dict], animar: bool = True) -> None:
        self.dados = dados
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = next((i for i, f in enumerate(self._faixas) if f.contains(self._mouse)), -1)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _e) -> None:
        if not self.dados:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        nomes = [n for n in self.CORES if any(d["partes"].get(n) for d in self.dados)]
        self.desenhar_legenda(p, 0, 0, [(QColor(c[self.CORES[n]]), n) for n in nomes])
        area = QRectF(38, 28, self.width() - 38, self.height() - 28 - 24)
        p.setFont(fonte(12))
        for pct in (0, 50, 100):
            y = area.bottom() - area.height() * pct / 100
            p.setPen(QPen(QColor(c["base"] if pct == 0 else c["grade"]), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(0, y - 9, 32, 18), Qt.AlignRight | Qt.AlignVCenter, f"{pct}%")
        faixa = area.width() / len(self.dados)
        barra = min(24.0, faixa * 0.55)
        self._faixas = []
        for i, d in enumerate(self.dados):
            x = area.left() + i * faixa
            self._faixas.append(QRectF(x, area.top(), faixa, area.height() + 24))
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c["hover"]))
                p.drawRoundedRect(QRectF(x + 2, area.top(), faixa - 4, area.height() + 22), 6, 6)
            total = sum(d["partes"].values())
            y = area.bottom()
            for n in nomes:
                v = d["partes"].get(n, 0)
                if not total or not v:
                    continue
                h = area.height() * v / total * self._progresso
                p.fillRect(QRectF(x + (faixa - barra) / 2, y - h + 1, barra, max(h - 2, 1)), QColor(c[self.CORES[n]]))
                y -= h
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(x, area.bottom() + 5, faixa, 18), Qt.AlignCenter, d["rotulo"])
        if 0 <= self._hover < len(self.dados) and self._mouse is not None:
            d = self.dados[self._hover]
            total = sum(d["partes"].values()) or 1
            self.desenhar_dica(p, self._mouse, f"{MESES[d['mes'] - 1]} {d['ano']}", [
                (QColor(c[self.CORES[n]]), f"{n} ({formatar_pct(d['partes'].get(n, 0) / total * 100)})", formatar_brl(d["partes"].get(n, 0))) for n in nomes])


class Calendario(GraficoBase):
    """Um quadrado por dia do ano; quanto mais intensa a cor, maior o gasto. Clique para abrir o mês."""

    mes_clicado = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.ano = date.today().year
        self.valores: dict[date, float] = {}
        self._hover: date | None = None
        self._celulas: dict[date, QRectF] = {}

    def definir(self, ano: int, valores: dict[date, float], animar: bool = True) -> None:
        self.ano, self.valores = ano, valores
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = next((d for d, r in self._celulas.items() if r.contains(self._mouse)), None)
        self.setCursor(Qt.PointingHandCursor if self._hover else Qt.ArrowCursor)
        self.update()

    def ao_sair(self) -> None:
        self._hover = None

    def mousePressEvent(self, e) -> None:
        if self._hover and e.button() == Qt.LeftButton:
            self.mes_clicado.emit(self._hover.year, self._hover.month)

    def _cor(self, v: float, maximo: float) -> QColor:
        rampa = T.c["calor"]
        if v <= 0:
            return QColor(T.c["superficie2"])
        return QColor(rampa[min(len(rampa) - 1, int(math.sqrt(v / maximo) * len(rampa)))])

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        primeiro = date(self.ano, 1, 1)
        inicio = primeiro - timedelta(days=primeiro.weekday())
        semanas = ((date(self.ano, 12, 31) - inicio).days // 7) + 1
        esq, topo = 32, 20
        lado = min((self.width() - esq) / semanas, (self.height() - topo - 26) / 7)
        self._celulas = {}
        maximo = max(self.valores.values()) if self.valores else 1
        p.setFont(fonte(11))
        p.setPen(QColor(c["tinta3"]))
        for i, nome in enumerate(DIAS):
            if i % 2 == 0:
                p.drawText(QRectF(0, topo + i * lado, esq - 6, lado), Qt.AlignRight | Qt.AlignVCenter, nome)
        for mes in range(1, 13):
            dia = date(self.ano, mes, 1)
            semana = (dia - inicio).days // 7
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(esq + semana * lado, 0, 40, topo - 2), Qt.AlignLeft | Qt.AlignVCenter, MESES_CURTOS[mes - 1])
        d = primeiro
        while d.year == self.ano:
            s = (d - inicio).days // 7
            r = QRectF(esq + s * lado + 1, topo + d.weekday() * lado + 1, lado - 2, lado - 2)
            self._celulas[d] = r
            cor = self._cor(self.valores.get(d, 0.0), maximo)
            cor.setAlphaF(max(self._progresso, 0.05))
            p.setPen(Qt.NoPen)
            p.setBrush(cor)
            p.drawRoundedRect(r, 2.5, 2.5)
            if d == self._hover:
                p.setPen(QPen(QColor(c["tinta"]), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r, 2.5, 2.5)
            d += timedelta(days=1)
        y = topo + 7 * lado + 8
        p.setPen(QColor(c["tinta3"]))
        p.setFont(fonte(12))
        p.drawText(QRectF(esq, y, 50, 14), Qt.AlignLeft | Qt.AlignVCenter, "Menos")
        for i, cor in enumerate(c["calor"]):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(cor))
            p.drawRoundedRect(QRectF(esq + 44 + i * 14, y + 2, 11, 11), 2, 2)
        p.setPen(QColor(c["tinta3"]))
        p.drawText(QRectF(esq + 44 + len(c["calor"]) * 14 + 4, y, 60, 14), Qt.AlignLeft | Qt.AlignVCenter, "Mais")
        if self._hover and self._mouse is not None:
            self.desenhar_dica(p, self._mouse, f"{DIAS[self._hover.weekday()]}, {self._hover:%d/%m/%Y}", [(None, "Gastos", formatar_brl(self.valores.get(self._hover, 0.0)))])


class ColunasDestaque(GraficoBase):
    """Colunas de uma única série; a maior leva a cor de destaque."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.itens: list[dict] = []
        self._hover = -1
        self._faixas: list[QRectF] = []

    def definir(self, itens: list[dict], animar: bool = True) -> None:
        self.itens = itens
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = next((i for i, f in enumerate(self._faixas) if f.contains(self._mouse)), -1)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _e) -> None:
        if not self.itens:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        maximo = max(i["valor"] for i in self.itens) or 1
        area = QRectF(0, 24, self.width(), self.height() - 24 - 24)
        faixa = area.width() / len(self.itens)
        barra = min(24.0, faixa * 0.5)
        self._faixas = []
        p.setPen(QPen(QColor(c["base"]), 1))
        p.drawLine(QPointF(0, area.bottom()), QPointF(self.width(), area.bottom()))
        for i, it in enumerate(self.itens):
            x = i * faixa
            self._faixas.append(QRectF(x, 0, faixa, self.height()))
            h = area.height() * it["valor"] / maximo * self._progresso
            cor = QColor(c["saidas"]) if it["valor"] == maximo else QColor(c["borda_forte"])
            p.fillPath(barra_arredondada(x + (faixa - barra) / 2, area.bottom() - h, barra, h), cor)
            p.setPen(QColor(c["tinta"] if it["valor"] == maximo else c["tinta2"]))
            p.setFont(fonte(13, QFont.DemiBold if it["valor"] == maximo else QFont.Normal))
            p.drawText(QRectF(x, area.bottom() - h - 22, faixa, 20), Qt.AlignCenter, formatar_compacto(it["valor"]))
            p.setFont(fonte(12))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(x, area.bottom() + 5, faixa, 18), Qt.AlignCenter, it["nome"])
        if 0 <= self._hover < len(self.itens) and self._mouse is not None:
            it = self.itens[self._hover]
            self.desenhar_dica(p, self._mouse, it["nome"], [(None, it.get("rotulo", "Média"), formatar_brl(it["valor"]))])


class Ritmo(GraficoBase):
    """Gasto acumulado dia a dia, comparado ao mês anterior."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.atual: list[float] = []
        self.anterior: list[float] = []
        self.dias = 30
        self.rotulos = ("Este mês", "Mês anterior")
        self._hover = -1
        self._x0 = 0.0
        self._passo = 1.0

    def definir(self, atual: list[float], anterior: list[float], dias: int, rotulos: tuple[str, str], animar: bool = True) -> None:
        self.atual, self.anterior, self.dias, self.rotulos = atual, anterior, dias, rotulos
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = max(0, min(self.dias - 1, round((e.pos().x() - self._x0) / self._passo)))
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _e) -> None:
        if not self.atual and not self.anterior:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        cor_a, cor_b = QColor(c["saidas"]), QColor(c["borda_forte"])
        self.desenhar_legenda(p, 0, 0, [(cor_a, self.rotulos[0]), (cor_b, self.rotulos[1])])
        topo, passo = escala_redonda(max(self.atual + self.anterior + [1]))
        p.setFont(fonte(12))
        esq = max(QFontMetrics(p.font()).horizontalAdvance(formatar_compacto(topo)) + 10, 38)
        area = QRectF(esq, 30, self.width() - esq - 8, self.height() - 30 - 24)
        for i in range(max(1, round(topo / passo)) + 1):
            v = passo * i
            y = area.bottom() - area.height() * v / topo
            p.setPen(QPen(QColor(c["base"] if i == 0 else c["grade"]), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(0, y - 9, esq - 8, 18), Qt.AlignRight | Qt.AlignVCenter, formatar_compacto(v))
        self._x0, self._passo = area.left(), area.width() / max(1, self.dias - 1)
        for dia in range(1, self.dias + 1, 5):
            p.setPen(QColor(c["tinta3"]))
            p.drawText(QRectF(self._x0 + (dia - 1) * self._passo - 15, area.bottom() + 5, 30, 18), Qt.AlignCenter, str(dia))
        p.save()
        p.setClipRect(QRectF(0, 0, area.left() + area.width() * self._progresso + 6, self.height()))
        for serie, cor in ((self.anterior, cor_b), (self.atual, cor_a)):
            if not serie:
                continue
            trilha = QPainterPath(QPointF(self._x0, area.bottom() - area.height() * serie[0] / topo))
            for i, v in enumerate(serie[1:], start=1):
                trilha.lineTo(self._x0 + i * self._passo, area.bottom() - area.height() * v / topo)
            p.setPen(QPen(cor, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(trilha)
        p.restore()
        if self.atual:
            ult = QPointF(self._x0 + (len(self.atual) - 1) * self._passo, area.bottom() - area.height() * self.atual[-1] / topo)
            p.setPen(QPen(QColor(c["superficie"]), 2))
            p.setBrush(cor_a)
            p.drawEllipse(ult, 5, 5)
        if self._hover >= 0 and self._mouse is not None:
            x = self._x0 + self._hover * self._passo
            p.setPen(QPen(QColor(c["base"]), 1))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            linhas = []
            if self._hover < len(self.atual):
                linhas.append((cor_a, self.rotulos[0], formatar_brl(self.atual[self._hover])))
            if self._hover < len(self.anterior):
                linhas.append((cor_b, self.rotulos[1], formatar_brl(self.anterior[self._hover])))
            if linhas:
                self.desenhar_dica(p, QPointF(x, self._mouse.y()), f"Até o dia {self._hover + 1}", linhas)


class Cascata(GraficoBase):
    """Da renda até o que sobrou, degrau por degrau."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.passos: list[dict] = []
        self._hover = -1
        self._faixas: list[QRectF] = []

    def definir(self, passos: list[dict], animar: bool = True) -> None:
        self.passos = passos
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = next((i for i, f in enumerate(self._faixas) if f.contains(self._mouse)), -1)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def paintEvent(self, _e) -> None:
        if not self.passos:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = T.c
        nivel, alturas = 0.0, []
        for s in self.passos:
            if s["tipo"] == "total":
                alturas.append((0.0, s["valor"]))
                nivel = s["valor"]
            else:
                alturas.append((nivel, nivel - s["valor"]))
                nivel -= s["valor"]
        maior = max(max(a, b) for a, b in alturas)
        menor = min(min(a, b) for a, b in alturas + [(0, 0)])
        amp = (maior - menor) or 1
        area = QRectF(0, 22, self.width(), self.height() - 22 - 40)

        def y_de(v):
            return area.bottom() - area.height() * (v - menor) / amp

        p.setPen(QPen(QColor(c["base"]), 1))
        p.drawLine(QPointF(0, y_de(0)), QPointF(self.width(), y_de(0)))
        faixa = area.width() / len(self.passos)
        barra = min(46.0, faixa * 0.62)
        self._faixas = []
        for i, (s, (a, b)) in enumerate(zip(self.passos, alturas)):
            x = i * faixa
            self._faixas.append(QRectF(x, 0, faixa, self.height()))
            topo, fundo = y_de(max(a, b)), y_de(min(a, b))
            h = (fundo - topo) * self._progresso
            token = {"total": "entradas", "gasto": "saidas"}.get(s["tipo"], "tinta2")
            if s["tipo"] == "total" and i and s["valor"] < 0:
                token = "critico"
            cam = QPainterPath()
            cam.addRoundedRect(QRectF(x + (faixa - barra) / 2, topo, barra, max(h, 1)), 4, 4)
            p.fillPath(cam, QColor(c[token]))
            if i + 1 < len(self.passos):
                p.setPen(QPen(QColor(c["base"]), 1))
                ny = y_de(b)
                p.drawLine(QPointF(x + (faixa + barra) / 2, ny), QPointF(x + faixa + (faixa - barra) / 2, ny))
            p.setPen(QColor(c["tinta"]))
            p.setFont(fonte(12, QFont.DemiBold))
            prefixo = "−" if s["tipo"] == "gasto" else ""
            p.drawText(QRectF(x, topo - 20, faixa, 18), Qt.AlignCenter, prefixo + formatar_compacto(s["valor"]))
            p.setFont(fonte(12))
            p.setPen(QColor(c["tinta2"]))
            p.drawText(QRectF(x + 2, area.bottom() + 4, faixa - 4, 34), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, s["nome"])
        if 0 <= self._hover < len(self.passos) and self._mouse is not None:
            s = self.passos[self._hover]
            self.desenhar_dica(p, self._mouse, s["nome"], [(None, "Valor", formatar_brl(s["valor"]))])


def _squarify(itens: list[tuple], r: QRectF) -> list[tuple]:
    """Divide o retângulo em áreas proporcionais, mantendo-as o mais quadradas possível."""
    itens = [i for i in itens if i[1] > 0]
    total = sum(v for _, v in itens)
    if not itens or total <= 0:
        return []
    escala = (r.width() * r.height()) / total
    saida, pendentes, x, y, w, h = [], [(n, v * escala) for n, v in itens], r.x(), r.y(), r.width(), r.height()
    while pendentes:
        lado = min(w, h)
        linha, soma = [], 0.0
        pior = math.inf
        while pendentes:
            a = pendentes[0][1]
            s2 = soma + a
            amax, amin = max([x2 for _, x2 in linha] + [a]), min([x2 for _, x2 in linha] + [a])
            nova = max(lado ** 2 * amax / s2 ** 2, s2 ** 2 / (lado ** 2 * amin))
            if linha and nova > pior:
                break
            linha.append(pendentes.pop(0))
            soma, pior = s2, nova
        espessura = soma / lado
        pos = 0.0
        for n, a in linha:
            comp = a / espessura
            saida.append((n, QRectF(x, y + pos, espessura, comp) if w >= h else QRectF(x + pos, y, comp, espessura)))
            pos += comp
        if w >= h:
            x += espessura
            w -= espessura
        else:
            y += espessura
            h -= espessura
    return saida


class MapaAreas(GraficoBase):
    """Cada retângulo é uma subcategoria, com área proporcional ao gasto. Clique para ver os lançamentos."""

    item_clicado = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(340)
        self.grupos: list[dict] = []
        self.ordem: list[str] = []
        self._ret: list[tuple] = []
        self._hover = -1

    def definir(self, grupos: list[dict], ordem: list[str], animar: bool = True) -> None:
        self.grupos, self.ordem = grupos, ordem
        self._hover = -1
        if animar:
            self.animar()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._mouse = QPointF(e.pos())
        self._hover = next((i for i, (_, _, r, *_x) in enumerate(self._ret) if r.contains(self._mouse)), -1)
        self.setCursor(Qt.PointingHandCursor if self._hover >= 0 else Qt.ArrowCursor)
        self.update()

    def ao_sair(self) -> None:
        self._hover = -1

    def mousePressEvent(self, e) -> None:
        if 0 <= self._hover < len(self._ret) and e.button() == Qt.LeftButton:
            self.item_clicado.emit(self._ret[self._hover][0])

    def paintEvent(self, _e) -> None:
        if not self.grupos:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(0, 0, self.width(), self.height())
        total = sum(g["valor"] for g in self.grupos) or 1
        self._ret = []
        for nome, ret in _squarify([(g["nome"], g["valor"]) for g in self.grupos], area):
            grupo = next(g for g in self.grupos if g["nome"] == nome)
            filhos = grupo["itens"] or [{"nome": nome, "valor": grupo["valor"]}]
            cabecalho = 20 if ret.height() > 56 and ret.width() > 70 else 0
            interno = ret.adjusted(1, 1 + cabecalho, -1, -1)
            base = cor_categoria(nome, self.ordem)
            if cabecalho:
                p.setPen(QColor(T.c["tinta"]))
                p.setFont(fonte(12, QFont.DemiBold))
                fm = QFontMetrics(p.font())
                p.drawText(ret.adjusted(3, 0, -3, -(ret.height() - 20)), Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(f"{nome}  {formatar_compacto(grupo['valor'])}", Qt.ElideRight, int(ret.width()) - 6))
            for j, (sub, r) in enumerate(_squarify([(f["nome"], f["valor"]) for f in filhos], interno)):
                valor = next(f["valor"] for f in filhos if f["nome"] == sub)
                self._ret.append((nome, sub, r, valor, valor / total * 100))
                cor = QColor(base)
                cor.setAlphaF((1.0 - 0.13 * min(j, 4)) * self._progresso)
                indice = len(self._ret) - 1
                if self._hover >= 0 and self._hover != indice:
                    cor.setAlphaF(cor.alphaF() * 0.75)
                p.setPen(Qt.NoPen)
                p.setBrush(cor)
                p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 3, 3)
                sub_rotulo = sub if sub != nome or not cabecalho else ""
                fm = QFontMetrics(fonte(12))
                if sub_rotulo and r.width() > 56 and r.height() > 22:
                    p.setFont(fonte(12))
                    fundo = QColor(base)
                    fundo.setAlphaF(1.0)
                    p.setPen(QColor(tinta_sobre(fundo)))
                    p.drawText(r.adjusted(5, 3, -4, -2), Qt.AlignLeft | Qt.AlignTop, fm.elidedText(sub_rotulo, Qt.ElideRight, int(r.width()) - 9))
                    if r.height() > 38:
                        p.drawText(r.adjusted(5, 19, -4, -2), Qt.AlignLeft | Qt.AlignTop, formatar_compacto(valor))
        if 0 <= self._hover < len(self._ret) and self._mouse is not None:
            nome, sub, _r, valor, pct = self._ret[self._hover]
            self.desenhar_dica(p, self._mouse, f"{nome} · {sub}" if sub != nome else nome, [(cor_categoria(nome, self.ordem), formatar_pct(pct, 1), formatar_brl(valor))])

