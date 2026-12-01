"""Tema claro/escuro, tipografia, folha de estilo e ícones vetoriais."""
from __future__ import annotations

import ctypes
import sys
import tempfile
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import QByteArray, QObject, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QApplication

FAMILIAS = ["Barlow", "Segoe UI", "Helvetica Neue", "Arial"]  # Helvetica Neue: fonte do Mac

PALETAS = {
    "claro": {
        "fundo": "#f4f4f1", "superficie": "#fcfcfb", "superficie2": "#f0efec", "lateral": "#fcfcfb",
        "tinta": "#0b0b0b", "tinta2": "#52514e", "tinta3": "#75736e", "borda": "#e1e0d9", "borda_forte": "#c3c2b7",
        "grade": "#e1e0d9", "base": "#c3c2b7", "hover": "#ecebe6", "destaque": "#1c5cab", "destaque_hover": "#184f95",
        "destaque_suave": "#e3eefb", "sobre_destaque": "#ffffff", "positivo": "#006300", "negativo": "#b3261e",
        "entradas": "#2a78d6", "saidas": "#eb6834", "serie3": "#1baf7a", "serie4": "#eda100",
        "bom": "#0ca30c", "alerta": "#fab219", "critico": "#d03b3b", "selecao": "#dce9f9",
        "categ": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
        "calor": ["#e8f1fc", "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"],
    },
    "escuro": {
        "fundo": "#0d0d0d", "superficie": "#1a1a19", "superficie2": "#242422", "lateral": "#141413",
        "tinta": "#f0efec", "tinta2": "#c3c2b7", "tinta3": "#9c9a93", "borda": "#2c2c2a", "borda_forte": "#454542",
        "grade": "#2c2c2a", "base": "#454542", "hover": "#2a2a28", "destaque": "#5598e7", "destaque_hover": "#6da7ec",
        "destaque_suave": "#1b2c42", "sobre_destaque": "#0b0b0b", "positivo": "#3cc23c", "negativo": "#f08080",
        "entradas": "#3987e5", "saidas": "#d95926", "serie3": "#199e70", "serie4": "#c98500",
        "bom": "#0ca30c", "alerta": "#fab219", "critico": "#d03b3b", "selecao": "#1f3350",
        "categ": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"],
        "calor": ["#16263a", "#104281", "#184f95", "#1c5cab", "#256abf", "#3987e5", "#6da7ec", "#b7d3f6"],
    },
}

_ICONES = {
    "painel": '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
    "lista": '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "grafico": '<path d="M3 3v18h18M18 17V9M13 17V5M8 17v-3"/>',
    "alvo": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "repetir": '<path d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3"/>',
    "carteira": '<path d="M21 12V7H5a2 2 0 0 1 0-4h14v4M3 5v14a2 2 0 0 0 2 2h16v-5M18 12a2 2 0 0 0 0 4h4v-4Z"/>',
    "ajustes": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    "mais": '<path d="M5 12h14M12 5v14"/>',
    "entrada": '<path d="M17 7 7 17M17 17H7V7"/>',
    "saida": '<path d="M7 17 17 7M7 7h10v10"/>',
    "troca": '<path d="m8 3-4 4 4 4M4 7h16M16 21l4-4-4-4M20 17H4"/>',
    "busca": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "esquerda": '<path d="m15 18-6-6 6-6"/>',
    "direita": '<path d="m9 18 6-6-6-6"/>',
    "lapis": '<path d="M17 3a2.85 2.85 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    "lixeira": '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "copiar": '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "baixar": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
    "enviar": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
    "sol": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    "lua": '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    "fechar": '<path d="M18 6 6 18M6 6l12 12"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "aviso": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3ZM12 9v4M12 17h.01"/>',
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    "desfazer": '<path d="M3 7v6h6M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
    "refazer": '<path d="M21 7v6h-6M3 17a9 9 0 0 1 9-9 9 9 0 0 1 6 2.3L21 13"/>',
    "tendencia": '<path d="M22 7 13.5 15.5l-5-5L2 17M16 7h6v6"/>',
    "pasta": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "tag": '<path d="M12.59 2.59A2 2 0 0 0 11.17 2H4a2 2 0 0 0-2 2v7.17a2 2 0 0 0 .59 1.41l8.83 8.83a2 2 0 0 0 2.83 0l7.17-7.17a2 2 0 0 0 0-2.83ZM7.5 7.5h.01"/>',
}


class _Tema(QObject):
    mudou = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.nome = "claro"
        self.c = PALETAS["claro"]
        self._registrados: list[tuple] = []

    def aplicar(self, nome: str) -> None:
        self.nome = nome if nome in PALETAS else "claro"
        self.c = PALETAS[self.nome]
        app = QApplication.instance()
        if app:
            app.setStyleSheet(folha_de_estilo())
        vivos = []
        for botao, icone_nome, cor, cor_on, tamanho in self._registrados:
            if not sip.isdeleted(botao):
                botao.setIcon(self.icone_qt(icone_nome, cor, cor_on, tamanho))
                vivos.append((botao, icone_nome, cor, cor_on, tamanho))
        self._registrados = vivos
        self.mudou.emit()

    def cor(self, token: str) -> QColor:
        return QColor(self.c[token])

    def icone_qt(self, nome: str, cor: str = "tinta2", cor_on: str | None = None, tamanho: int = 18) -> QIcon:
        icone = QIcon()
        icone.addPixmap(pixmap_icone(nome, self.c.get(cor, cor), tamanho), QIcon.Normal, QIcon.Off)
        if cor_on:
            icone.addPixmap(pixmap_icone(nome, self.c.get(cor_on, cor_on), tamanho), QIcon.Normal, QIcon.On)
        return icone

    def icone(self, botao, nome: str, cor: str = "tinta2", cor_on: str | None = None, tamanho: int = 18) -> None:
        """Define o ícone de um botão e o redesenha quando o tema muda."""
        botao.setIcon(self.icone_qt(nome, cor, cor_on, tamanho))
        botao.setIconSize(QSize(tamanho, tamanho))
        self._registrados = [r for r in self._registrados if r[0] is not botao]  # trocar o ícone não acumula registros
        self._registrados.append((botao, nome, cor, cor_on, tamanho))


T = _Tema()


def pixmap_icone(nome: str, cor: str, tamanho: int = 18, traco: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{cor}" '
           f'stroke-width="{traco}" stroke-linecap="round" stroke-linejoin="round">{_ICONES[nome]}</svg>')
    app = QApplication.instance()
    escala = app.devicePixelRatio() if app else 1.0
    lado = int(tamanho * escala)
    pixmap = QPixmap(lado, lado)
    pixmap.fill(Qt.transparent)
    pintor = QPainter(pixmap)
    pintor.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(pintor, QRectF(0, 0, lado, lado))
    pintor.end()
    pixmap.setDevicePixelRatio(escala)
    return pixmap


def fonte(pixels: int, peso: int = QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FAMILIAS)
    f.setPixelSize(pixels)
    f.setWeight(peso)
    f.setHintingPreference(QFont.PreferNoHinting)  # com hinting, o ponto do Barlow parece vírgula em tamanhos pequenos
    return f


def barra_titulo_nativa(janela, escuro: bool) -> None:
    """Pede ao Windows a barra de título no mesmo modo do tema."""
    if sys.platform != "win32":
        return
    try:
        valor = ctypes.c_int(1 if escuro else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(janela.winId()), 20, ctypes.byref(valor), ctypes.sizeof(valor))
    except (AttributeError, OSError):
        pass


_PASTA_RECURSOS = Path(tempfile.gettempdir()) / "controle_financeiro_recursos"


def _seta_combo() -> str:
    """O QSS só aceita imagem de arquivo para a seta das listas: gera uma por tema."""
    _PASTA_RECURSOS.mkdir(exist_ok=True)
    caminho = _PASTA_RECURSOS / f"seta_{T.nome}.png"
    if not caminho.exists():
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{T.c["tinta2"]}" '
               'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>')
        imagem = QPixmap(48, 48)
        imagem.fill(Qt.transparent)
        pintor = QPainter(imagem)
        pintor.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(QByteArray(svg.encode())).render(pintor, QRectF(0, 0, 48, 48))
        pintor.end()
        imagem.save(str(caminho))
    return caminho.as_posix()


def folha_de_estilo() -> str:
    c = T.c
    seta = _seta_combo()
    return f"""
    * {{ font-family: "Barlow", "Segoe UI", Arial; font-size: 14px; outline: none; }}
    QMainWindow, QDialog, #raiz {{ background: {c['fundo']}; color: {c['tinta']}; }}
    QWidget {{ color: {c['tinta']}; }}
    QToolTip {{ background: {c['superficie']}; color: {c['tinta']}; border: 1px solid {c['borda_forte']}; padding: 4px 8px; }}
    QLabel {{ background: transparent; }}
    QLabel[papel="h1"] {{ font-size: 24px; font-weight: 600; }}
    QLabel[papel="h2"] {{ font-size: 16px; font-weight: 600; }}
    QLabel[papel="sub"] {{ color: {c['tinta2']}; font-size: 14px; }}
    QLabel[papel="mudo"] {{ color: {c['tinta3']}; font-size: 14px; }}
    QLabel[papel="rotulo"] {{ color: {c['tinta2']}; font-size: 13px; font-weight: 500; }}
    QLabel[papel="erro"] {{ color: {c['negativo']}; font-size: 12px; }}
    QLabel[papel="kpi"] {{ font-size: 27px; font-weight: 600; }}
    QLabel[papel="marca"] {{ font-size: 16px; font-weight: 700; }}
    QLabel[tom="positivo"] {{ color: {c['positivo']}; }}
    QLabel[tom="negativo"] {{ color: {c['negativo']}; }}
    QLabel[tom="neutro"] {{ color: {c['tinta2']}; }}

    #lateral {{ background: {c['lateral']}; border-right: 1px solid {c['borda']}; }}
    QPushButton#nav {{ text-align: left; padding: 9px 12px; border: none; border-radius: 8px; color: {c['tinta2']};
        background: transparent; font-weight: 500; }}
    QPushButton#nav:hover {{ background: {c['hover']}; color: {c['tinta']}; }}
    QPushButton#nav:checked {{ background: {c['destaque_suave']}; color: {c['destaque']}; font-weight: 600; }}
    #barraTopo {{ background: transparent; }}

    QFrame#cartao {{ background: {c['superficie']}; border: 1px solid {c['borda']}; border-radius: 12px; }}
    QFrame#linha {{ background: {c['borda']}; max-height: 1px; min-height: 1px; border: none; }}
    QFrame#faixa {{ background: {c['destaque_suave']}; border-radius: 10px; }}

    QPushButton {{ background: {c['superficie']}; border: 1px solid {c['borda_forte']}; border-radius: 8px;
        padding: 7px 14px; color: {c['tinta']}; font-weight: 500; }}
    QPushButton:hover {{ background: {c['hover']}; }}
    QPushButton:pressed {{ background: {c['borda']}; }}
    QPushButton:focus {{ border: 1px solid {c['destaque']}; }}
    QPushButton:disabled {{ color: {c['tinta3']}; background: {c['superficie2']}; border-color: {c['borda']}; }}
    QPushButton[tipo="primario"] {{ background: {c['destaque']}; color: {c['sobre_destaque']}; border: 1px solid {c['destaque']}; font-weight: 600; }}
    QPushButton[tipo="primario"]:hover {{ background: {c['destaque_hover']}; border-color: {c['destaque_hover']}; }}
    QPushButton[tipo="primario"]:disabled {{ background: {c['borda_forte']}; border-color: {c['borda_forte']}; color: {c['superficie']}; }}
    QPushButton[tipo="fantasma"] {{ background: transparent; border: 1px solid transparent; color: {c['tinta2']}; padding: 7px 9px; }}
    QPushButton[tipo="fantasma"]:hover {{ background: {c['hover']}; color: {c['tinta']}; }}
    QPushButton[tipo="fantasma"]:disabled {{ background: transparent; color: {c['borda_forte']}; }}
    QPushButton[tipo="perigo"] {{ color: {c['negativo']}; }}
    QPushButton[tipo="link"] {{ background: transparent; border: none; padding: 2px 0; color: {c['destaque']}; font-weight: 600; text-align: left; }}
    QPushButton[tipo="link"]:hover {{ text-decoration: underline; }}
    QPushButton[tipo="segmento"] {{ background: transparent; border: none; border-radius: 6px; padding: 6px 12px; color: {c['tinta2']}; }}
    QPushButton[tipo="segmento"]:hover {{ color: {c['tinta']}; }}
    QPushButton[tipo="segmento"]:checked {{ background: {c['superficie']}; color: {c['tinta']}; font-weight: 600; border: 1px solid {c['borda']}; }}
    QFrame#segmentado {{ background: {c['superficie2']}; border-radius: 8px; }}

    QLineEdit, QComboBox, QDateEdit, QSpinBox {{ background: {c['superficie']}; border: 1px solid {c['borda_forte']};
        border-radius: 8px; padding: 7px 10px; selection-background-color: {c['destaque']}; selection-color: {c['sobre_destaque']}; }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus {{ border: 1px solid {c['destaque']}; }}
    QLineEdit[invalido="true"], QComboBox[invalido="true"] {{ border: 1px solid {c['critico']}; }}
    QLineEdit:disabled, QComboBox:disabled {{ color: {c['tinta3']}; background: {c['superficie2']}; }}
    QLineEdit[tipo="valor"] {{ font-size: 22px; font-weight: 600; padding: 8px 10px; }}
    QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url({seta}); width: 14px; height: 14px; margin-right: 8px; }}
    QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
    QComboBox QAbstractItemView {{ background: {c['superficie']}; border: 1px solid {c['borda_forte']}; selection-background-color: {c['selecao']};
        selection-color: {c['tinta']}; padding: 4px; outline: none; }}
    QListView {{ background: {c['superficie']}; color: {c['tinta']}; }}

    QCalendarWidget QWidget {{ background: {c['superficie']}; color: {c['tinta']}; alternate-background-color: {c['superficie2']}; }}
    QCalendarWidget QToolButton {{ color: {c['tinta']}; background: transparent; padding: 4px 8px; border-radius: 6px; font-weight: 600; }}
    QCalendarWidget QToolButton:hover {{ background: {c['hover']}; }}
    QCalendarWidget QAbstractItemView:enabled {{ color: {c['tinta']}; selection-background-color: {c['destaque']}; selection-color: {c['sobre_destaque']}; }}
    QCalendarWidget QAbstractItemView:disabled {{ color: {c['borda_forte']}; }}
    QCalendarWidget #qt_calendar_navigationbar {{ background: {c['superficie2']}; }}

    QTableView {{ background: {c['superficie']}; border: none; gridline-color: transparent;
        selection-background-color: {c['selecao']}; selection-color: {c['tinta']}; }}
    QTableView::item {{ border-bottom: 1px solid {c['borda']}; padding: 0 8px; }}
    QTableView::item:selected {{ background: {c['selecao']}; color: {c['tinta']}; }}
    QHeaderView {{ background: {c['superficie']}; }}
    QHeaderView::section {{ background: {c['superficie']}; color: {c['tinta3']}; border: none; border-bottom: 1px solid {c['borda_forte']};
        padding: 8px 11px; font-size: 13px; font-weight: 600; }}
    QHeaderView::section:hover {{ color: {c['tinta']}; }}
    QTableCornerButton::section {{ background: {c['superficie']}; border: none; }}

    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['borda_forte']}; border-radius: 3px; min-height: 28px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {c['borda_forte']}; border-radius: 3px; min-width: 28px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}

    QMenu {{ background: {c['superficie']}; border: 1px solid {c['borda_forte']}; padding: 5px; border-radius: 8px; }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; background: transparent; }}
    QMenu::item:selected {{ background: {c['hover']}; }}
    QMenu::icon {{ padding-left: 8px; }}
    QMenu::separator {{ height: 1px; background: {c['borda']}; margin: 4px 6px; }}
    QMessageBox {{ background: {c['superficie']}; }}
    QCheckBox {{ spacing: 8px; }}
    QProgressBar {{ border: none; }}
    #toast {{ background: {c['tinta']}; border-radius: 10px; }}
    #toast QLabel {{ color: {c['superficie']}; }}
    #toast QPushButton {{ background: transparent; border: none; color: {'#9ec5f4' if T.nome == 'claro' else '#184f95'}; font-weight: 700; padding: 4px 8px; }}
    """
