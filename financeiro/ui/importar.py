"""Página de importação: envia arquivos, revisa o que o app identificou e responde o que ele não conhece."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QCursor, QFont, QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QPushButton, QShortcut, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget)

from ..dominio import ENTRADA, MOVIMENTACAO, SAIDA, TIPOS_SAIDA, formatar_brl, nome_equivalente, parse_valor
from ..importacao import (AUTOMATICO, DUPLICAR, IGNORADO, IGNORAR, JA_LANCADO, MANTER, MOV_CONFIRMADA, NOMES_DECISAO, PERGUNTAR, SUBSTITUIR, Linha,
                          ler_arquivo, planejar, treinar_da_planilha)
from .componentes import Cartao, Estado, EstadoVazio, Segmentado, botao, rotulo
from .dialogos import Campo, DialogoNome, combo_editavel, preparar_janela
from .paginas import Pagina
from .tema import T, fonte

TIPOS = [("Gasto", SAIDA), ("Entrada", ENTRADA), ("Movimentação", MOVIMENTACAO), ("Ignorar", IGNORAR)]


class Grupo:
    """Uma pergunta por estabelecimento: a resposta vale para todas as linhas iguais."""

    def __init__(self, linhas: list[Linha]):
        self.linhas = linhas
        p = linhas[0]
        self.tipo = p.tipo
        self.nome = bonito_sem_parcela(p.nome)
        self.categoria = p.categoria
        self.subcategoria = p.subcategoria
        self.classe = p.tipo_saida or "Não essencial"
        self.conta = p.para if not p.credito else p.de
        self.lembrar = p.aprender
        self.so_valor = False

    @property
    def primeira(self) -> Linha:
        return self.linhas[0]

    def total(self) -> float:
        return round(sum(l.valor for l in self.linhas), 2)

    def respondido(self) -> bool:
        if self.tipo == IGNORAR:
            return True
        if self.tipo == MOVIMENTACAO:
            return bool(self.conta.strip()) and self.conta.strip() != self.primeira.conta
        return bool(self.categoria.strip() and self.nome.strip())

    def aplicar(self) -> None:
        """Copia a resposta para as linhas, preservando o "(2/10)" de cada parcela."""
        for l in self.linhas:
            sufixo = _sufixo_parcela(l.nome)
            l.tipo = self.tipo
            l.nome = self.nome.strip() + sufixo
            l.categoria = self.categoria.strip()
            l.subcategoria = self.subcategoria.strip()
            l.tipo_saida = self.classe
            if self.tipo == MOVIMENTACAO:
                l.de, l.para = (self.conta.strip(), l.conta) if l.credito else (l.conta, self.conta.strip())


def _sufixo_parcela(nome: str) -> str:
    inicio = nome.rfind(" (")
    return nome[inicio:] if inicio >= 0 and nome.endswith(")") and "/" in nome[inicio:] and nome[inicio + 2:-1].replace("/", "").isdigit() else ""


def bonito_sem_parcela(nome: str) -> str:
    sufixo = _sufixo_parcela(nome)
    return nome[:-len(sufixo)] if sufixo else nome


class DialogoRegra(QDialog):
    def __init__(self, repo, chave: str, regra: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar o que o app aprendeu")
        self.setMinimumWidth(460)
        preparar_janela(self)
        self.regra = regra
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(10)
        raiz.addWidget(rotulo(chave[2:], "h2"))
        credito = chave.startswith("E:")
        self.tipo = QComboBox()
        for texto, c in TIPOS:
            self.tipo.addItem(texto, c)
        self.tipo.setCurrentIndex(max(0, self.tipo.findData(regra.get("tipo") or (ENTRADA if credito else SAIDA))))
        self.nome = QLineEdit(regra.get("nome", ""))
        self.categoria = combo_editavel(repo.categorias_por_uso(ENTRADA if credito else SAIDA), regra.get("categoria", ""))
        self.subcategoria = combo_editavel(repo.subcategorias(regra.get("categoria", "")), regra.get("subcategoria", ""))
        self.classe = QComboBox()
        self.classe.addItems(TIPOS_SAIDA)
        self.classe.setCurrentText(regra.get("tipo_saida") or "Não essencial")
        self.conta = combo_editavel(repo.bancos(), regra.get("de" if credito else "para", ""))
        self.credito = credito
        for titulo, w in (("Isto é", self.tipo), ("Nome na planilha", self.nome), ("Categoria", self.categoria), ("Subcategoria", self.subcategoria),
                          ("Classificação", self.classe), ("Conta (se for movimentação)", self.conta)):
            raiz.addWidget(Campo(titulo, w))
        linha = QHBoxLayout()
        cancelar = botao("Cancelar", tipo="fantasma")
        ok = botao("Salvar", tipo="primario")
        linha.addWidget(cancelar)
        linha.addStretch()
        linha.addWidget(ok)
        raiz.addLayout(linha)
        cancelar.clicked.connect(self.reject)
        ok.clicked.connect(self._salvar)

    def _salvar(self) -> None:
        self.regra.update({"tipo": self.tipo.currentData(), "nome": self.nome.text().strip(), "categoria": self.categoria.currentText().strip(),
                           "subcategoria": self.subcategoria.currentText().strip(), "tipo_saida": self.classe.currentText(), "origem": "usuario",
                           ("de" if self.credito else "para"): self.conta.currentText().strip()})
        self.accept()


class DialogoConflitos(QDialog):
    """Antes de gravar: nenhum conflito é decidido sem o usuário saber."""

    def __init__(self, quantidade: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lançamentos em conflito")
        self.setMinimumWidth(500)
        preparar_janela(self)
        self.escolha = ""
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 22, 24, 20)
        raiz.setSpacing(10)
        raiz.addWidget(rotulo(f"{quantidade} lançamento(s) parecem já estar na planilha", "h2"))
        texto = rotulo("Têm a mesma conta e o mesmo valor, em datas próximas. O que fazer com os que você ainda não decidiu?", "sub")
        texto.setWordWrap(True)
        raiz.addWidget(texto)
        for chave, titulo, ajuda, tipo in ((MANTER, "Manter o que já está", "Não grava nada para estes lançamentos.", "primario"),
                                           (SUBSTITUIR, "Substituir pelo extrato", "Apaga a linha da planilha e grava a do extrato, com a data e o valor dele.", ""),
                                           (DUPLICAR, "Adicionar mesmo assim", "Grava os dois: use se forem gastos diferentes.", "")):
            b = botao(titulo, tipo=tipo)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, c=chave: self._escolher(c))
            raiz.addWidget(b)
            raiz.addWidget(rotulo(ajuda, "mudo"))
        voltar = botao("Voltar e decidir um por um", tipo="fantasma")
        voltar.setAutoDefault(False)
        voltar.clicked.connect(self.reject)
        raiz.addWidget(voltar)

    def _escolher(self, chave: str) -> None:
        self.escolha = chave
        self.accept()


class PaginaImportar(Pagina):
    titulo = "Importar extratos"
    usa_periodo = False

    def __init__(self, estado: Estado, parent=None):
        super().__init__(estado, parent)
        self.leituras = []
        self.plano = None
        self.grupos: list[Grupo] = []
        self._carregando = False
        self.setAcceptDrops(True)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 4, 28, 20)
        raiz.setSpacing(12)
        self.modo = Segmentado([("importar", "Importar arquivos"), ("regras", "O que o app já aprendeu")])
        linha_modo = QHBoxLayout()
        linha_modo.addWidget(self.modo)
        linha_modo.addStretch()
        raiz.addLayout(linha_modo)
        self.pilha = QStackedWidget()
        raiz.addWidget(self.pilha, 1)
        self._montar_importar()
        self._montar_regras()
        self.modo.mudou.connect(lambda m: (self.pilha.setCurrentWidget(self.v_regras if m == "regras" else self.v_importar), self._carregar_regras()))

    # ------------------------------------------------------------------ montagem
    def _montar_importar(self) -> None:
        self.v_importar = QWidget()
        v = QVBoxLayout(self.v_importar)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.area = QStackedWidget()
        v.addWidget(self.area, 1)

        inicio = Cartao()
        inicio.corpo.setContentsMargins(40, 40, 40, 40)
        inicio.corpo.addStretch()
        inicio.corpo.addWidget(EstadoVazio("Solte aqui os extratos e faturas", "Banco do Brasil (extrato), Nubank (fatura e conta), Inter (extrato e fatura em PDF) e PicPay (extrato).", "enviar"))
        escolher = botao("Escolher arquivos", "enviar", tipo="primario")
        escolher.clicked.connect(self.escolher)
        linha = QHBoxLayout()
        linha.addStretch()
        linha.addWidget(escolher)
        linha.addStretch()
        inicio.corpo.addLayout(linha)
        explica = rotulo("Nada é gravado até você confirmar. Pode enviar vários bancos de uma vez: é assim que as transferências entre eles são conferidas.", "mudo")
        explica.setAlignment(Qt.AlignCenter)
        explica.setWordWrap(True)
        inicio.corpo.addWidget(explica)
        inicio.corpo.addStretch()
        self.area.addWidget(inicio)

        revisao = QWidget()
        r = QVBoxLayout(revisao)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(10)
        self.arquivos = rotulo("", "sub")
        self.arquivos.setWordWrap(True)
        r.addWidget(self.arquivos)
        self.filtro = Segmentado([(PERGUNTAR, "A responder"), (AUTOMATICO, "Automáticos"), (MOV_CONFIRMADA, "Movimentações"), (JA_LANCADO, "Conflitos"), (IGNORADO, "Ignorados")])
        linha = QHBoxLayout()
        linha.addWidget(self.filtro)
        linha.addStretch()
        r.addLayout(linha)
        self.b_conflito = QWidget()
        bc = QHBoxLayout(self.b_conflito)
        bc.setContentsMargins(0, 0, 0, 0)
        bc.setSpacing(8)
        self.t_conflito = rotulo("", "sub")
        self.t_conflito.setWordWrap(True)
        bc.addWidget(self.t_conflito, 1)
        for chave, titulo in ((MANTER, "Manter o que já está"), (SUBSTITUIR, "Substituir pelo extrato"), (DUPLICAR, "Adicionar mesmo assim")):
            b = botao(titulo)
            b.clicked.connect(lambda _=False, c=chave: self.decidir(c))
            bc.addWidget(b)
        self.b_conflito.hide()
        r.addWidget(self.b_conflito)
        self.visao = QStackedWidget()
        self.visao.addWidget(self._montar_perguntas())
        cartao_tabela = Cartao()
        cartao_tabela.corpo.setContentsMargins(6, 4, 6, 4)
        self.tabela = self._tabela(["Data", "No extrato", "Vai lançar como", "Categoria", "Conta", "Valor"], 1, {0: 96, 2: 210, 3: 210, 4: 170, 5: 110})
        self.tabela.doubleClicked.connect(self._corrigir)
        self.tabela.setToolTip("Dê dois cliques para corrigir uma linha.")
        cartao_tabela.corpo.addWidget(self.tabela)
        self.visao.addWidget(cartao_tabela)
        r.addWidget(self.visao, 1)
        rodape = QHBoxLayout()
        self.resumo = rotulo("", "sub")
        self.resumo.setWordWrap(True)
        rodape.addWidget(self.resumo, 1)
        self.b_cancelar = botao("Descartar", tipo="fantasma")
        self.b_lancar = botao("Lançar", "check", tipo="primario")
        self.b_cancelar.clicked.connect(self.descartar)
        self.b_lancar.clicked.connect(self.lancar)
        rodape.addWidget(self.b_cancelar)
        rodape.addWidget(self.b_lancar)
        r.addLayout(rodape)
        self.area.addWidget(revisao)
        self.pilha.addWidget(self.v_importar)
        self.filtro.mudou.connect(lambda _: self._mostrar_filtro())

    @staticmethod
    def _tabela(titulos: list[str], elastica: int, larguras: dict[int, int]) -> QTableWidget:
        t = QTableWidget(0, len(titulos))
        t.setHorizontalHeaderLabels(titulos)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setShowGrid(False)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(36)
        t.setWordWrap(False)
        cab = t.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.Interactive)
        cab.setSectionResizeMode(elastica, QHeaderView.Stretch)
        for coluna, largura in larguras.items():
            t.setColumnWidth(coluna, largura)
        return t

    def _montar_perguntas(self) -> QWidget:
        divisor = QSplitter(Qt.Horizontal)
        divisor.setChildrenCollapsible(False)
        esquerda = Cartao()
        esquerda.corpo.setContentsMargins(6, 4, 6, 4)
        self.lista = self._tabela(["", "O que apareceu no extrato", "Qtd.", "Total"], 1, {0: 28, 2: 44, 3: 104})
        self.lista.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.lista.setToolTip("Selecione várias linhas para dar a mesma resposta a todas.")
        self.lista.itemSelectionChanged.connect(self._ao_selecionar)
        esquerda.corpo.addWidget(self.lista)
        divisor.addWidget(esquerda)

        self.form = Cartao()
        self.form.corpo.setSpacing(10)
        self.f_titulo = QLabel()
        self.f_titulo.setFont(fonte(16, QFont.DemiBold))
        self.f_titulo.setWordWrap(True)
        self.form.corpo.addWidget(self.f_titulo)
        self.f_info = rotulo("", "mudo")
        self.f_info.setWordWrap(True)
        self.form.corpo.addWidget(self.f_info)
        self.f_motivo = rotulo("", "sub")
        self.f_motivo.setWordWrap(True)
        self.form.corpo.addWidget(self.f_motivo)
        self.tipo = QComboBox()
        for texto, chave in TIPOS:
            self.tipo.addItem(texto, chave)
        self.nome = QLineEdit()
        self.categoria = combo_editavel([])
        self.subcategoria = combo_editavel([])
        self.classe = QComboBox()
        self.classe.addItems(TIPOS_SAIDA)
        self.conta = combo_editavel([])
        self.c_tipo, self.c_nome = Campo("Isto é", self.tipo), Campo("Nome na planilha", self.nome)
        self.c_cat, self.c_sub = Campo("Categoria", self.categoria), Campo("Subcategoria", self.subcategoria)
        self.c_classe, self.c_conta = Campo("Classificação", self.classe), Campo("Conta", self.conta)
        self._subs_novas: dict[str, list[str]] = {}  # subcategorias criadas aqui: passam a existir ao lançar
        self.b_nova_cat = self._botao_novo(self.c_cat, "Criar uma categoria que ainda não existe", self.nova_categoria)
        self.b_nova_sub = self._botao_novo(self.c_sub, "Criar uma subcategoria nesta categoria", self.nova_subcategoria)
        grade = QGridLayout()
        grade.setHorizontalSpacing(10)
        grade.setVerticalSpacing(8)
        grade.addWidget(self.c_tipo, 0, 0)
        grade.addWidget(self.c_classe, 0, 1)
        grade.addWidget(self.c_nome, 1, 0, 1, 2)
        grade.addWidget(self.c_cat, 2, 0)
        grade.addWidget(self.c_sub, 2, 1)
        grade.addWidget(self.c_conta, 3, 0, 1, 2)
        grade.setColumnStretch(0, 1)
        grade.setColumnStretch(1, 1)
        self.form.corpo.addLayout(grade)
        self.lembrar = QCheckBox("Lembrar para as próximas")
        self.so_valor = QCheckBox("Só quando for este valor")
        self.so_valor.setToolTip("Para quem manda valores diferentes com significados diferentes, como salário e reembolso da mesma fonte.")
        self.form.corpo.addWidget(self.lembrar)
        self.form.corpo.addWidget(self.so_valor)
        self.form.corpo.addStretch()
        linha = QHBoxLayout()
        linha.addStretch()
        self.b_proxima = botao("Próxima sem resposta", tipo="primario", dica="Ctrl+Enter")
        self.b_proxima.clicked.connect(self.proxima)
        linha.addWidget(self.b_proxima)
        self.form.corpo.addLayout(linha)
        QShortcut(QKeySequence("Ctrl+Return"), self.form, activated=self.proxima, context=Qt.WidgetWithChildrenShortcut)
        divisor.addWidget(self.form)
        divisor.setStretchFactor(0, 5)
        divisor.setStretchFactor(1, 4)

        self.tipo.currentIndexChanged.connect(lambda _: self._ao_editar())
        self.categoria.currentTextChanged.connect(self._ao_mudar_categoria)
        for sinal in (self.nome.textChanged, self.categoria.editTextChanged, self.subcategoria.editTextChanged, self.conta.editTextChanged, self.classe.currentTextChanged):
            sinal.connect(lambda *_: self._ao_editar())
        self.lembrar.toggled.connect(lambda _: self._ao_editar())
        self.so_valor.toggled.connect(lambda _: self._ao_editar())

        self.p_pilha = QStackedWidget()
        self.p_pilha.addWidget(divisor)
        self.p_pilha.addWidget(EstadoVazio("Nada para responder", "O app reconheceu tudo o que veio nestes arquivos.", "check"))
        return self.p_pilha

    @staticmethod
    def _botao_novo(campo: Campo, dica: str, acao) -> QPushButton:
        """Link discreto ao lado do título do campo."""
        b = botao("+ nova", tipo="link", dica=dica)
        b.setFocusPolicy(Qt.NoFocus)
        b.setStyleSheet("font-size: 12px; font-weight: 500; padding: 0;")
        topo = QHBoxLayout()
        topo.setContentsMargins(0, 0, 0, 0)
        campo.layout().removeWidget(campo.titulo)
        topo.addWidget(campo.titulo)
        topo.addStretch()
        topo.addWidget(b)
        campo.layout().insertLayout(0, topo)
        b.clicked.connect(acao)
        return b

    @staticmethod
    def _sugestao(combo: QComboBox, existentes: list[str]) -> str:
        """O que foi digitado, se ainda não existe: poupa redigitar."""
        texto = combo.currentText().strip()
        return "" if texto.casefold() in {e.casefold() for e in existentes} else texto

    def _subcategorias(self, categoria: str) -> list[str]:
        categoria = categoria.strip()
        usadas = self.repo.subcategorias(categoria)
        novas = [n for n in self._subs_novas.get(categoria.casefold(), []) if n.casefold() not in {u.casefold() for u in usadas}]
        return sorted(usadas + novas, key=str.casefold)

    def nova_categoria(self) -> None:
        existentes = self.repo.categorias()
        d = DialogoNome("Nova categoria", "Nome da categoria", self._sugestao(self.categoria, existentes), self)
        if d.exec_() != QDialog.Accepted:
            return
        nome = nome_equivalente(d.nome.text(), existentes)  # "lazer" reaproveita "Lazer" em vez de duplicar
        if nome not in existentes:
            ok, _ = self.estado.executar(self, self.repo.adicionar_categoria, nome, sucesso=f"Categoria “{nome}” criada")
            if not ok:
                return
        tipo = ENTRADA if self.tipo.currentData() == ENTRADA else SAIDA
        self._preencher_combo(self.categoria, self.repo.categorias_por_uso(tipo), nome)
        self._ao_mudar_categoria(nome)
        self._ao_editar()
        self.subcategoria.setFocus()

    def nova_subcategoria(self) -> None:
        categoria = self.categoria.currentText().strip()
        if not categoria:
            self.c_cat.definir_erro("Escolha a categoria antes da subcategoria.")
            return
        self.c_cat.definir_erro()
        existentes = self._subcategorias(categoria)
        d = DialogoNome(f"Nova subcategoria em {categoria}", "Nome da subcategoria", self._sugestao(self.subcategoria, existentes), self)
        if d.exec_() != QDialog.Accepted:
            return
        nome = nome_equivalente(d.nome.text(), existentes)
        if nome not in existentes:
            self._subs_novas.setdefault(categoria.casefold(), []).append(nome)
        self._preencher_combo(self.subcategoria, self._subcategorias(categoria), nome)
        self._ao_editar()

    def _montar_regras(self) -> None:
        self.v_regras = QWidget()
        v = QVBoxLayout(self.v_regras)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        linha = QHBoxLayout()
        linha.addWidget(rotulo("Titular das contas", "rotulo"))
        self.titular = QLineEdit(placeholderText="Seu nome completo, como aparece nos Pix")
        self.titular.setMinimumWidth(280)
        self.titular.setToolTip("Serve para reconhecer transferências entre as suas contas.")
        self.titular.editingFinished.connect(lambda: self.repo.definir_titular(self.titular.text()))
        linha.addWidget(self.titular)
        linha.addSpacing(16)
        linha.addWidget(rotulo("Pix até R$", "rotulo"))
        self.limite = QLineEdit()
        self.limite.setMaximumWidth(64)
        self.limite.setToolTip("Entradas de pessoas desconhecidas até este valor viram Carona, somadas por mês. Deixe 0 para o app perguntar uma a uma.")
        self.limite.editingFinished.connect(self._salvar_limite)
        linha.addWidget(self.limite)
        linha.addWidget(rotulo("de desconhecidos viram carona", "sub"))
        linha.addStretch()
        v.addLayout(linha)
        linha2 = QHBoxLayout()
        self.busca_regra = QLineEdit(placeholderText="Buscar descrição ou categoria")
        self.busca_regra.setMaximumWidth(320)
        self.busca_regra.textChanged.connect(lambda _: self._carregar_regras())
        linha2.addWidget(self.busca_regra)
        linha2.addStretch()
        treinar = botao("Aprender com a planilha", dica="Aproveita o que já está lançado, sem mudar o que você respondeu")
        treinar.clicked.connect(self._treinar)
        linha2.addWidget(treinar)
        v.addLayout(linha2)
        c = Cartao()
        c.corpo.setContentsMargins(6, 4, 6, 4)
        self.t_regras = self._tabela(["Quando aparecer", "Direção", "Lançar como", "Categoria", "Classificação", "Usos"], 0, {1: 80, 2: 220, 3: 220, 4: 120, 5: 60})
        self.t_regras.doubleClicked.connect(lambda _: self._editar_regra())
        c.corpo.addWidget(self.t_regras)
        v.addWidget(c, 1)
        rodape = QHBoxLayout()
        self.n_regras = rotulo("", "sub")
        rodape.addWidget(self.n_regras)
        rodape.addStretch()
        editar = botao("Editar", "lapis")
        remover = botao("Esquecer", "lixeira")
        editar.clicked.connect(self._editar_regra)
        remover.clicked.connect(self._remover_regra)
        rodape.addWidget(editar)
        rodape.addWidget(remover)
        v.addLayout(rodape)
        self.pilha.addWidget(self.v_regras)

    # ------------------------------------------------------------------ arquivos
    def _salvar_limite(self) -> None:
        try:
            limite = max(0.0, parse_valor(self.limite.text() or "0"))
        except ValueError:
            limite = 0.0
        self.repo.conhecimento["pequenas"]["limite"] = limite
        self.repo.salvar_conhecimento()

    def atualizar(self) -> None:
        self.titular.setText(self.repo.conhecimento.get("titular", ""))
        self.limite.setText(f"{float(self.repo.conhecimento['pequenas'].get('limite', 0)):.0f}")
        if self.pilha.currentWidget() is self.v_regras:
            self._carregar_regras()

    def dragEnterEvent(self, evento) -> None:
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()

    def dropEvent(self, evento) -> None:
        caminhos = [u.toLocalFile() for u in evento.mimeData().urls() if u.isLocalFile()]
        arquivos = []
        for c in caminhos:
            p = Path(c)
            arquivos += [str(x) for x in sorted(p.iterdir()) if x.is_file()] if p.is_dir() else [c]
        self.processar(arquivos)

    def escolher(self) -> None:
        arquivos, _ = QFileDialog.getOpenFileNames(self, "Escolher extratos e faturas", str(Path.home() / "Downloads"), "Extratos e faturas (*.csv *.pdf *.xlsx);;Todos (*)")
        if arquivos:
            self.processar(arquivos)

    def processar(self, caminhos: list[str]) -> None:
        if not caminhos:
            return
        if not self.titular.text().strip():
            self.estado.aviso.emit("Informe o titular em \"O que o app já aprendeu\" para conferir transferências entre contas", False)
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            self.leituras = [ler_arquivo(c) for c in caminhos]
            treinar_da_planilha(self.estado.df, self.repo.conhecimento["regras"])
            self.plano = planejar(self.leituras, self.estado.df, self.repo.conhecimento["regras"], set(self.repo.conhecimento["importados"]),
                                  self.repo.conhecimento.get("titular", ""), self.repo.conhecimento.get("pequenas"))
        finally:
            QApplication.restoreOverrideCursor()
        self._renderizar()

    def _renderizar(self) -> None:
        ok = [l for l in self.leituras if not l.erro]
        contagem: Counter = Counter()
        arquivos: Counter = Counter()
        for l in ok:
            contagem[(l.banco, l.documento)] += len(l.movimentos)
            arquivos[(l.banco, l.documento)] += 1
        partes = [f"{b} ({d}): {arquivos[(b, d)]} arquivo(s), {n} lançamentos" for (b, d), n in contagem.items()]
        problemas = [f"{l.arquivo}: {l.erro}" for l in self.leituras if l.erro] + [f"{l.arquivo}: {l.aviso}" for l in self.leituras if l.aviso]
        texto = "  ·  ".join(partes) or "Nenhum arquivo reconhecido."
        if self.plano.repetidos:
            texto += f"  ·  {self.plano.repetidos} já vistos antes ou repetidos entre os arquivos"
        if problemas:
            texto += "\n" + "\n".join(problemas)
        self.arquivos.setText(texto)
        self.area.setCurrentIndex(1)
        self._montar_grupos()
        conflitos = self.plano.por_estado(JA_LANCADO)
        self.filtro.selecionar(JA_LANCADO if conflitos else (PERGUNTAR if self.grupos else AUTOMATICO))
        self._mostrar_filtro()

    # ------------------------------------------------------------------ perguntas
    def _montar_grupos(self) -> None:
        por_chave: dict[tuple, list[Linha]] = {}
        for l in self.plano.por_estado(PERGUNTAR):
            por_chave.setdefault((l.chave, l.credito), []).append(l)
        self.grupos = sorted((Grupo(g) for g in por_chave.values()), key=lambda g: -g.total())
        self.lista.blockSignals(True)
        self.lista.setRowCount(len(self.grupos))
        for i, g in enumerate(self.grupos):
            sinal = "+" if g.primeira.credito else "−"
            for coluna, texto in enumerate(("", g.primeira.descricao, str(len(g.linhas)), f"{sinal}{formatar_brl(g.total())}")):
                item = QTableWidgetItem(texto)
                if coluna >= 2:
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                self.lista.setItem(i, coluna, item)
            self._marcar_linha(i)
        self.lista.blockSignals(False)
        self.p_pilha.setCurrentIndex(0 if self.grupos else 1)
        if self.grupos:
            self.lista.selectRow(0)
        self.atualizar_contagem()

    def _marcar_linha(self, i: int) -> None:
        item = self.lista.item(i, 0)
        if self.grupos[i].respondido():
            item.setText("✓")
            item.setForeground(QColor(T.c["bom"]))
        else:
            item.setText("")

    def _selecionados(self) -> list[Grupo]:
        return [self.grupos[i.row()] for i in self.lista.selectionModel().selectedRows()]

    def _ao_selecionar(self) -> None:
        grupos = self._selecionados()
        if not grupos:
            return
        self._carregando = True
        g = grupos[0]
        p = g.primeira
        varios = len(grupos) > 1
        if varios:
            self.f_titulo.setText(f"{len(grupos)} descrições selecionadas")
            self.f_info.setText(f"{sum(len(x.linhas) for x in grupos)} lançamentos  ·  {formatar_brl(sum(x.total() for x in grupos))}  ·  A resposta vale para todas.")
            self.f_motivo.setText("")
        else:
            datas = sorted(l.data for l in g.linhas)
            periodo = f"{datas[0]:%d/%m/%Y}" + (f" a {datas[-1]:%d/%m/%Y}" if datas[-1] != datas[0] else "")
            contas = ", ".join(sorted({l.conta for l in g.linhas}))
            self.f_titulo.setText(p.descricao)
            self.f_info.setText(f"{contas}  ·  {len(g.linhas)} lançamento(s)  ·  {formatar_brl(g.total())}  ·  {periodo}")
            self.f_motivo.setText(p.motivo)
        self.f_motivo.setVisible(bool(self.f_motivo.text()))
        self.tipo.setCurrentIndex(max(0, self.tipo.findData(g.tipo)))
        self.nome.setText(g.nome if not varios else "")
        self.nome.setEnabled(not varios)
        self.nome.setPlaceholderText("Cada uma mantém o próprio nome" if varios else "")
        self._preencher_combo(self.categoria, self.repo.categorias_por_uso(ENTRADA if p.credito else SAIDA), g.categoria)
        self._preencher_combo(self.subcategoria, self._subcategorias(g.categoria), g.subcategoria)
        self.classe.setCurrentText(g.classe)
        self._preencher_combo(self.conta, [b for b in self.repo.bancos() if b != p.conta], g.conta)
        self.c_conta.titulo.setText("De qual conta veio?" if p.credito else "Para qual conta foi?")
        self.lembrar.setChecked(g.lembrar)
        self.lembrar.setVisible(p.aprender)
        self.so_valor.setChecked(g.so_valor)
        self.so_valor.setVisible(p.aprender and not varios and len({l.valor for l in g.linhas}) == 1)
        self._carregando = False
        self._visibilidade()

    @staticmethod
    def _preencher_combo(combo: QComboBox, itens: list[str], atual: str) -> None:
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(itens)
        combo.setEditText(atual)
        combo.blockSignals(False)

    def _visibilidade(self) -> None:
        tipo = self.tipo.currentData()
        comum = tipo in (ENTRADA, SAIDA)
        self.c_nome.setVisible(tipo != IGNORAR)
        self.c_cat.setVisible(comum)
        self.c_sub.setVisible(comum)
        self.c_classe.setVisible(tipo == SAIDA)
        self.c_conta.setVisible(tipo == MOVIMENTACAO)

    def _ao_mudar_categoria(self, categoria: str) -> None:
        if self._carregando:
            return
        self._preencher_combo(self.subcategoria, self._subcategorias(categoria), self.subcategoria.currentText())
        usual = self.repo.classe_usual(categoria.strip())
        if usual:
            self.classe.setCurrentText(usual)

    def _ao_editar(self) -> None:
        if self._carregando or not self.grupos:
            return
        selecionadas = self.lista.selectionModel().selectedRows()
        varios = len(selecionadas) > 1
        for indice in selecionadas:
            g = self.grupos[indice.row()]
            g.tipo = self.tipo.currentData()
            if not varios:
                g.nome = self.nome.text()
            g.categoria = self.categoria.currentText()
            g.subcategoria = self.subcategoria.currentText()
            g.classe = self.classe.currentText()
            g.conta = self.conta.currentText()
            g.lembrar = self.lembrar.isChecked()
            g.so_valor = self.so_valor.isChecked()
            self._marcar_linha(indice.row())
        self._visibilidade()
        self.atualizar_contagem()

    def proxima(self) -> None:
        if not self.grupos:
            return
        atual = self.lista.currentRow()
        n = len(self.grupos)
        for passo in range(1, n + 1):
            i = (atual + passo) % n
            if not self.grupos[i].respondido():
                self.lista.selectRow(i)
                self.lista.scrollToItem(self.lista.item(i, 1))
                self.categoria.setFocus()
                return
        self.estado.aviso.emit("Todas respondidas. Confira e clique em Lançar", False)

    def _mostrar_filtro(self) -> None:
        estado = self.filtro.atual()
        self.b_conflito.setVisible(estado == JA_LANCADO and bool(self.plano and self.plano.por_estado(JA_LANCADO)))
        if estado == PERGUNTAR:
            self.visao.setCurrentIndex(0)
            return
        self.visao.setCurrentIndex(1)
        linhas = self.plano.por_estado(estado) if self.plano else []
        self.tabela.setRowCount(len(linhas))
        conflito = estado == JA_LANCADO
        self.tabela.setHorizontalHeaderLabels(["Data", "No extrato", "Já na planilha", "Decisão", "Conta", "Valor"] if conflito else
                                              ["Data", "No extrato", "Vai lançar como", "Categoria", "Conta", "Valor"])
        self.tabela.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabela.setToolTip("Selecione as linhas e escolha uma decisão acima. Sem seleção, a decisão vale para todas as pendentes." if conflito else "Dê dois cliques para corrigir uma linha.")
        self.t_conflito.setText("Mesma conta e mesmo valor, em datas próximas. Selecione linhas e decida; sem seleção, vale para todas as pendentes.")
        for i, l in enumerate(linhas):
            como = l.motivo if estado == IGNORADO else (l.nome or l.tipo)
            if conflito and l.existente:
                como = f"{l.existente['d']:%d/%m/%Y}  {l.existente['nome'] or '(sem nome)'}"
            categoria = " · ".join(x for x in (l.categoria, l.subcategoria) if x)
            if l.tipo == MOVIMENTACAO and estado != IGNORADO:
                categoria = f"{l.de or '?'} → {l.para or '?'}"
            if conflito:
                categoria = NOMES_DECISAO[l.decisao]
            data = "—" if l.data.year <= 1 else f"{l.data:%d/%m/%Y}"
            sinal = "+" if l.credito or l.tipo == ENTRADA else ("" if l.tipo == MOVIMENTACAO else "−")
            for coluna, texto in enumerate((data, l.descricao, como, categoria, l.conta, f"{sinal}{formatar_brl(l.valor)}")):
                item = QTableWidgetItem(str(texto))
                item.setData(Qt.UserRole, id(l))
                if coluna == 5:
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                self.tabela.setItem(i, coluna, item)

    def atualizar_contagem(self) -> None:
        if not self.plano:
            return
        rotulos = {PERGUNTAR: "A responder", AUTOMATICO: "Automáticos", MOV_CONFIRMADA: "Movimentações", JA_LANCADO: "Conflitos", IGNORADO: "Ignorados"}
        for chave, texto in rotulos.items():
            self.filtro._botoes[chave].setText(f"{texto} ({len(self.plano.por_estado(chave))})")
        prontas = len(self.plano.por_estado(AUTOMATICO)) + len(self.plano.por_estado(MOV_CONFIRMADA))
        respondidas = sum(len(g.linhas) for g in self.grupos if g.respondido() and g.tipo != IGNORAR)
        faltam = sum(len(g.linhas) for g in self.grupos if not g.respondido())
        conflitos = self.plano.por_estado(JA_LANCADO)
        pendentes = sum(1 for l in conflitos if not l.decisao)
        grava = sum(1 for l in conflitos if l.decisao in (SUBSTITUIR, DUPLICAR))
        texto = f"{prontas + respondidas + grava} lançamento(s) prontos"
        if pendentes:
            texto += f"  ·  {pendentes} conflito(s) aguardando sua decisão"
        if faltam:
            texto += f"  ·  {faltam} sem resposta ficam de fora e voltam a ser perguntados na próxima importação"
        self.resumo.setText(texto)
        self.b_lancar.setText(f"Lançar {prontas + respondidas + grava}")
        self.b_lancar.setEnabled(prontas + respondidas + grava > 0 or bool(conflitos) or any(g.respondido() for g in self.grupos))

    def _corrigir(self, indice) -> None:
        estado = self.filtro.atual()
        item = self.tabela.item(indice.row(), 0)
        if item is None or estado in (IGNORADO, JA_LANCADO):
            return
        alvo = next((l for l in self.plano.linhas if id(l) == item.data(Qt.UserRole)), None)
        if alvo is None:
            return
        for g in self.grupos:
            g.aplicar()
        alvo.estado = PERGUNTAR
        alvo.motivo = {AUTOMATICO: "Corrigindo uma linha que o app tinha classificado.", MOV_CONFIRMADA: "Corrigindo uma transferência."}.get(estado, "")
        self._montar_grupos()
        self.filtro.selecionar(PERGUNTAR)
        self._mostrar_filtro()

    # ------------------------------------------------------------------ conflitos
    def decidir(self, decisao: str) -> None:
        """Vale para as linhas selecionadas; sem seleção, para todas as pendentes."""
        conflitos = self.plano.por_estado(JA_LANCADO)
        ids = {self.tabela.item(i.row(), 0).data(Qt.UserRole) for i in self.tabela.selectionModel().selectedRows()}
        for l in conflitos:
            if id(l) in ids or (not ids and not l.decisao):
                l.decisao = decisao
        self._mostrar_filtro()
        self.atualizar_contagem()

    def _perguntar_conflitos(self, quantidade: int) -> str:
        dialogo = DialogoConflitos(quantidade, self)
        return dialogo.escolha if dialogo.exec_() == QDialog.Accepted else ""

    # ------------------------------------------------------------------ gravação
    def lancar(self) -> None:
        pendentes = [l for l in self.plano.por_estado(JA_LANCADO) if not l.decisao]
        if pendentes:
            escolha = self._perguntar_conflitos(len(pendentes))
            if not escolha:
                self.filtro.selecionar(JA_LANCADO)
                self._mostrar_filtro()
                return
            for l in pendentes:
                l.decisao = escolha
        aprendidas, hashes, transacoes, substituir = [], [], [], []
        for g in self.grupos:
            if not g.respondido():
                continue
            g.aplicar()
            if g.lembrar and g.primeira.aprender:
                aprendidas.append((g.primeira, g.so_valor and len({l.valor for l in g.linhas}) == 1))
            for l in g.linhas:
                hashes += l.hashes
                if l.tipo != IGNORAR:
                    transacoes.append(l.transacao())
        for estado in (AUTOMATICO, MOV_CONFIRMADA):
            for l in self.plano.por_estado(estado):
                hashes += l.hashes
                transacoes.append(l.transacao())
        for l in self.plano.por_estado(IGNORADO):
            hashes += l.hashes
        for l in self.plano.por_estado(JA_LANCADO):
            hashes += l.hashes
            if l.decisao in (SUBSTITUIR, DUPLICAR):
                transacoes.append(l.transacao())
            if l.decisao == SUBSTITUIR:
                substituir.append(l.existente["id"])
        ok, n = self.estado.executar(self, self.repo.registrar_importacao, transacoes, aprendidas, hashes, substituir)
        if ok:
            self.estado.aviso.emit(f"{n} lançamento(s) importados" + (f"; {len(aprendidas)} resposta(s) guardadas" if aprendidas else ""), True)
            self.descartar()

    def descartar(self) -> None:
        self.leituras, self.plano, self.grupos = [], None, []
        self.lista.setRowCount(0)
        self.area.setCurrentIndex(0)

    # ------------------------------------------------------------------ regras
    def _treinar(self) -> None:
        novas = treinar_da_planilha(self.estado.df, self.repo.conhecimento["regras"])
        self.repo.salvar_conhecimento()
        self._carregar_regras()
        self.estado.aviso.emit(f"{novas} nova(s) regra(s) aprendidas com a planilha", False)

    def _carregar_regras(self) -> None:
        regras = self.repo.conhecimento["regras"]
        termo = self.busca_regra.text().casefold().strip()
        itens = [(k, r) for k, r in sorted(regras.items(), key=lambda kv: kv[0][2:]) if termo in k.casefold() or termo in str(r.get("categoria", "")).casefold()]
        self.t_regras.setRowCount(len(itens))
        nomes = {SAIDA: "Gasto", ENTRADA: "Entrada", MOVIMENTACAO: "Movimentação", IGNORAR: "Ignorar"}
        for i, (k, r) in enumerate(itens):
            tipo = r.get("tipo", "")
            como = r.get("nome", "") if tipo in (SAIDA, ENTRADA) else nomes.get(tipo, "Depende do valor")
            categoria = " · ".join(x for x in (r.get("categoria", ""), r.get("subcategoria", "")) if x)
            if tipo == MOVIMENTACAO:
                categoria = f"→ {r.get('para') or r.get('de') or '?'}"
            valores = (k[2:], "Entra" if k.startswith("E:") else "Sai", como, categoria, r.get("tipo_saida", "") if tipo == SAIDA else "", str(r.get("usos", 0)))
            for coluna, texto in enumerate(valores):
                item = QTableWidgetItem(texto)
                item.setData(Qt.UserRole, k)
                self.t_regras.setItem(i, coluna, item)
        self.n_regras.setText(f"{len(regras)} descrição(ões) conhecidas  ·  {len(self.repo.conhecimento['importados'])} lançamentos de extrato já vistos")

    def _regra_selecionada(self) -> str:
        item = self.t_regras.item(self.t_regras.currentRow(), 0)
        return item.data(Qt.UserRole) if item else ""

    def _editar_regra(self) -> None:
        chave = self._regra_selecionada()
        if chave and DialogoRegra(self.repo, chave, self.repo.conhecimento["regras"][chave], self).exec_() == QDialog.Accepted:
            self.repo.salvar_conhecimento()
            self._carregar_regras()

    def _remover_regra(self) -> None:
        chave = self._regra_selecionada()
        if chave:
            self.repo.remover_regra(chave)
            self._carregar_regras()
            self.estado.aviso.emit("Regra esquecida: o app volta a perguntar", False)
