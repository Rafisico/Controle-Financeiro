"""Janelas de diálogo: lançamento de transações, recorrências e cadastros."""
from __future__ import annotations

from datetime import date

from PyQt5.QtCore import QDate, Qt, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QCompleter, QDateEdit, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                             QSpinBox, QVBoxLayout, QWidget)

from ..armazenamento import ArquivoAlteradoExternamente, ErroPersistencia
from ..dominio import (ENTRADA, MOVIMENTACAO, SAIDA, TIPOS_SAIDA, Transacao, formatar_brl, parse_valor, somar_meses, data_segura)
from .componentes import Estado, Segmentado, botao, rotulo
from .tema import T, barra_titulo_nativa


def preparar_janela(janela: QDialog) -> None:
    janela.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
    barra_titulo_nativa(janela, T.nome == "escuro")


class Campo(QWidget):
    """Rótulo, controle e espaço para mensagem de erro logo abaixo."""

    def __init__(self, titulo: str, controle: QWidget, ajuda: str = "", parent=None):
        super().__init__(parent)
        self.controle = controle
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.titulo = rotulo(titulo, "rotulo")
        layout.addWidget(self.titulo)
        layout.addWidget(controle)
        self.ajuda = rotulo(ajuda, "mudo")
        self.ajuda.setVisible(bool(ajuda))
        layout.addWidget(self.ajuda)
        self.erro = rotulo("", "erro")
        self.erro.setWordWrap(True)
        self.erro.hide()
        layout.addWidget(self.erro)

    def definir_erro(self, mensagem: str = "") -> None:
        self.erro.setText(mensagem)
        self.erro.setVisible(bool(mensagem))
        self.controle.setProperty("invalido", "true" if mensagem else "false")
        self.controle.style().unpolish(self.controle)
        self.controle.style().polish(self.controle)


def combo_editavel(itens: list[str], atual: str = "") -> QComboBox:
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)
    combo.addItems(itens)
    combo.completer().setCompletionMode(QCompleter.PopupCompletion)
    combo.completer().setFilterMode(Qt.MatchContains)
    combo.completer().setCaseSensitivity(Qt.CaseInsensitive)
    combo.setEditText(atual)
    return combo


class DialogoTransacao(QDialog):
    """Lançamento e edição. Também serve de modelo para as recorrências."""

    salvo = pyqtSignal()
    TITULOS = {ENTRADA: "Nova entrada", SAIDA: "Novo gasto", MOVIMENTACAO: "Nova movimentação"}

    def __init__(self, estado: Estado, parent=None, tipo: str = SAIDA, id_transacao: int | None = None,
                 base: Transacao | None = None, modelo: dict | None = None, modo_recorrente: bool = False):
        super().__init__(parent)
        self.estado = estado
        self.repo = estado.repo
        self.id_transacao = id_transacao
        self.modo_recorrente = modo_recorrente
        self.modelo = modelo
        self._manual: set[str] = set()
        self.setMinimumWidth(500)
        preparar_janela(self)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 22, 24, 20)
        raiz.setSpacing(12)

        self.tipos = Segmentado([(SAIDA, "Gasto"), (ENTRADA, "Entrada"), (MOVIMENTACAO, "Movimentação")])
        raiz.addWidget(self.tipos)

        self.nome = QLineEdit(placeholderText="Ex.: Supermercado")
        completador = QCompleter(self.repo.descricoes(), self)
        completador.setCaseSensitivity(Qt.CaseInsensitive)
        completador.setFilterMode(Qt.MatchContains)
        self.nome.setCompleter(completador)
        self.campo_nome = Campo("Descrição", self.nome)
        raiz.addWidget(self.campo_nome)

        self.valor = QLineEdit(placeholderText="0,00")
        self.valor.setProperty("tipo", "valor")
        self.campo_valor = Campo("Valor (R$)", self.valor, " ")
        self.data = QDateEdit(calendarPopup=True, displayFormat="dd/MM/yyyy")
        self.data.setDate(QDate.currentDate())
        self.dia = QSpinBox(minimum=1, maximum=31, value=1)
        self.campo_data = Campo("Data", self.data)
        self.campo_dia = Campo("Dia do mês", self.dia)
        linha = QHBoxLayout()
        linha.setSpacing(12)
        linha.addWidget(self.campo_valor, 3, Qt.AlignTop)
        linha.addWidget(self.campo_data if not modo_recorrente else self.campo_dia, 2, Qt.AlignTop)
        raiz.addLayout(linha)

        self.categoria = combo_editavel([])
        self.classificacao = QComboBox()
        self.classificacao.addItems(TIPOS_SAIDA)
        self.subcategoria = combo_editavel([])
        self.campo_categoria = Campo("Categoria", self.categoria)
        self.campo_subcategoria = Campo("Subcategoria (opcional)", self.subcategoria)
        self.campo_classificacao = Campo("Classificação", self.classificacao)
        linha2 = QHBoxLayout()
        linha2.setSpacing(12)
        linha2.addWidget(self.campo_categoria, 3, Qt.AlignTop)
        linha2.addWidget(self.campo_subcategoria, 3, Qt.AlignTop)
        linha2.addWidget(self.campo_classificacao, 2, Qt.AlignTop)
        raiz.addLayout(linha2)

        bancos = self.repo.bancos()
        self.origem = combo_editavel(bancos)
        self.destino = combo_editavel(bancos)
        self.campo_origem = Campo("Conta", self.origem)
        self.campo_destino = Campo("Conta", self.destino)
        linha3 = QHBoxLayout()
        linha3.setSpacing(12)
        linha3.addWidget(self.campo_origem, 1, Qt.AlignTop)
        linha3.addWidget(self.campo_destino, 1, Qt.AlignTop)
        raiz.addLayout(linha3)

        self.repetir = QSpinBox(minimum=1, maximum=60, value=1, suffix=" mês")
        self.campo_repetir = Campo("Repetir por", self.repetir)
        raiz.addWidget(self.campo_repetir)
        self.campo_repetir.setVisible(id_transacao is None and not modo_recorrente)

        raiz.addSpacing(6)
        botoes = QHBoxLayout()
        botoes.setSpacing(8)
        self.outra = botao("Salvar e adicionar outra")
        self.outra.setAutoDefault(False)
        self.outra.setVisible(id_transacao is None and not modo_recorrente)
        cancelar = botao("Cancelar", tipo="fantasma")
        cancelar.setAutoDefault(False)
        self.salvar = botao("Salvar", tipo="primario")
        self.salvar.setDefault(True)
        botoes.addWidget(cancelar)
        botoes.addStretch()
        botoes.addWidget(self.outra)
        botoes.addWidget(self.salvar)
        raiz.addLayout(botoes)

        self.tipos.mudou.connect(self._ao_mudar_tipo)
        self.valor.textChanged.connect(self._previa_valor)
        self.repetir.valueChanged.connect(self._atualizar_ajuda_repetir)
        completador.activated[str].connect(self._aplicar_sugestao)
        self.nome.editingFinished.connect(lambda: self._aplicar_sugestao(self.nome.text()))
        self.categoria.activated.connect(lambda _: self._manual.add("categoria"))
        self.categoria.currentTextChanged.connect(self._sincronizar_subcategorias)
        self.classificacao.activated.connect(lambda _: self._manual.add("classificacao"))
        self.origem.activated.connect(lambda _: self._manual.add("origem"))
        self.destino.activated.connect(lambda _: self._manual.add("destino"))
        self.salvar.clicked.connect(lambda: self._confirmar(fechar=True))
        self.outra.clicked.connect(lambda: self._confirmar(fechar=False))
        cancelar.clicked.connect(self.reject)

        self._definir_tipo(tipo)
        self._contas_padrao()
        if base is not None:
            self._preencher(base)
        if modelo is not None:
            self._preencher_modelo(modelo)
        if id_transacao is not None:
            self.setWindowTitle("Editar transação")
        elif modo_recorrente:
            self.setWindowTitle("Editar recorrência" if modelo and modelo.get("id") else "Nova recorrência")
        self.nome.setFocus()

    # ------------------------------------------------------------------ preenchimento
    def tipo(self) -> str:
        return self.tipos.atual()

    def _definir_tipo(self, tipo: str) -> None:
        self.tipos.selecionar(tipo)
        self._ao_mudar_tipo(tipo)

    def _ao_mudar_tipo(self, tipo: str) -> None:
        if self.id_transacao is None and not self.modo_recorrente:
            self.setWindowTitle(self.TITULOS[tipo])
        atual = self.categoria.currentText()
        self.categoria.blockSignals(True)
        self.categoria.clear()
        self.categoria.addItems(self.repo.categorias_por_uso(tipo))
        self.categoria.setEditText(atual)
        self.categoria.blockSignals(False)
        mov = tipo == MOVIMENTACAO
        self.campo_categoria.setVisible(not mov)
        self.campo_subcategoria.setVisible(not mov)
        self.campo_classificacao.setVisible(tipo == SAIDA)
        self.campo_origem.setVisible(tipo != ENTRADA)
        self.campo_destino.setVisible(tipo != SAIDA)
        self.campo_origem.titulo.setText("De" if mov else "Conta")
        self.campo_destino.titulo.setText("Para" if mov else "Conta")
        for campo in (self.campo_categoria, self.campo_origem, self.campo_destino):
            campo.definir_erro()
        self.adjustSize()

    def _sincronizar_subcategorias(self, categoria: str) -> None:
        atual = self.subcategoria.currentText()
        self.subcategoria.blockSignals(True)
        self.subcategoria.clear()
        self.subcategoria.addItems(self.repo.subcategorias(categoria.strip()))
        self.subcategoria.setEditText(atual)
        self.subcategoria.blockSignals(False)
        usual = self.repo.classe_usual(categoria.strip())
        if usual and "classificacao" not in self._manual:
            self.classificacao.setCurrentText(usual)

    def _contas_padrao(self) -> None:
        df = self.repo.df
        self.origem.setEditText("")
        self.destino.setEditText("")
        if not df.empty:
            saidas = df.loc[df["Saída de"] != "", "Saída de"]
            entradas = df.loc[df["Entrada em"] != "", "Entrada em"]
            if len(saidas):
                self.origem.setEditText(saidas.iloc[-1])
            if len(entradas):
                self.destino.setEditText(entradas.iloc[-1])
        elif self.repo.bancos():
            self.origem.setEditText(self.repo.bancos()[0])
            self.destino.setEditText(self.repo.bancos()[0])

    def _preencher(self, t: Transacao) -> None:
        self._definir_tipo(t.tipo)
        self.nome.setText(t.nome)
        self.valor.setText(f"{t.valor:.2f}".replace(".", ","))
        self.data.setDate(QDate(t.data.year, t.data.month, t.data.day))
        self.categoria.setEditText(t.categoria)
        self.subcategoria.setEditText(t.subcategoria)
        if t.tipo_saida:
            self.classificacao.setCurrentText(t.tipo_saida)
        self.origem.setEditText(t.saida_de)
        self.destino.setEditText(t.entrada_em)
        self._manual = {"categoria", "classificacao", "origem", "destino"}

    def _preencher_modelo(self, m: dict) -> None:
        self._definir_tipo(m.get("tipo", SAIDA))
        if not m:
            return
        self.nome.setText(m.get("nome", ""))
        if m.get("valor"):
            self.valor.setText(f"{float(m['valor']):.2f}".replace(".", ","))
        self.dia.setValue(max(1, min(31, int(m.get("dia", 1)))))
        self.categoria.setEditText(m.get("categoria", ""))
        self.subcategoria.setEditText(m.get("subcategoria", ""))
        if m.get("tipo_saida"):
            self.classificacao.setCurrentText(m["tipo_saida"])
        self.origem.setEditText(m.get("saida_de", ""))
        self.destino.setEditText(m.get("entrada_em", ""))

    def _aplicar_sugestao(self, nome: str) -> None:
        """Ao reconhecer a descrição, preenche o resto do formulário como da última vez."""
        if self.id_transacao is not None or self.modelo is not None:
            return
        sugestao = self.repo.sugestao_por_descricao(nome)
        if not sugestao:
            return
        if sugestao["tipo"] != self.tipo():
            self._definir_tipo(sugestao["tipo"])
        if "categoria" not in self._manual and sugestao["categoria"]:
            self.categoria.setEditText(sugestao["categoria"])
            self.subcategoria.setEditText(sugestao.get("subcategoria", ""))
        if "classificacao" not in self._manual and sugestao["tipo_saida"]:
            self.classificacao.setCurrentText(sugestao["tipo_saida"])
        if "origem" not in self._manual and sugestao["saida_de"]:
            self.origem.setEditText(sugestao["saida_de"])
        if "destino" not in self._manual and sugestao["entrada_em"]:
            self.destino.setEditText(sugestao["entrada_em"])
        if not self.valor.text().strip():
            self.valor.setPlaceholderText(f"Último: {formatar_brl(sugestao['valor'])[3:]}")

    def _previa_valor(self, texto: str) -> None:
        self.campo_valor.definir_erro()
        if not texto.strip():
            self.campo_valor.ajuda.setText(" ")
            return
        try:
            self.campo_valor.ajuda.setText(f"= {formatar_brl(parse_valor(texto))}")
        except ValueError:
            self.campo_valor.ajuda.setText("Use o formato 1.234,56")

    def _atualizar_ajuda_repetir(self, n: int) -> None:
        self.repetir.setSuffix(" mês" if n == 1 else " meses")
        texto = f"{n} lançamentos de mesmo valor, um por mês. A descrição recebe (1/{n}), (2/{n})..." if n > 1 else ""
        self.campo_repetir.ajuda.setText(texto)
        self.campo_repetir.ajuda.setVisible(bool(texto))

    # ------------------------------------------------------------------ gravação
    def _montar(self) -> Transacao | None:
        for campo in (self.campo_nome, self.campo_valor, self.campo_categoria, self.campo_origem, self.campo_destino):
            campo.definir_erro()
        try:
            valor = parse_valor(self.valor.text())
        except ValueError as erro:
            self.campo_valor.ajuda.setText(" ")
            self.campo_valor.definir_erro(str(erro))
            valor = None
        qd = self.data.date()
        transacao = Transacao(self.nome.text().strip(), valor or 0.0, self.tipo(), date(qd.year(), qd.month(), qd.day()),
                              self.categoria.currentText().strip(), self.classificacao.currentText(),
                              self.origem.currentText().strip(), self.destino.currentText().strip(),
                              self.subcategoria.currentText().strip())
        erros = transacao.validar()
        if valor is None:
            erros.pop("valor", None)
        campos = {"nome": self.campo_nome, "valor": self.campo_valor, "categoria": self.campo_categoria,
                  "saida_de": self.campo_origem, "entrada_em": self.campo_destino}
        for chave, mensagem in erros.items():
            campos[chave].definir_erro(mensagem)
        if erros or valor is None:
            primeiro = next((c for c in (self.campo_nome, self.campo_valor, self.campo_categoria, self.campo_origem,
                                         self.campo_destino) if c.erro.text()), None)
            if primeiro:
                primeiro.controle.setFocus()
            self.adjustSize()
            return None
        return transacao

    def _confirmar(self, fechar: bool) -> None:
        transacao = self._montar()
        if transacao is None:
            return
        if self.modo_recorrente:
            self.resultado_modelo = {
                "id": (self.modelo or {}).get("id"), "nome": transacao.nome, "valor": transacao.valor, "tipo": transacao.tipo,
                "dia": self.dia.value(), "categoria": transacao.categoria if transacao.tipo != MOVIMENTACAO else "",
                "subcategoria": transacao.subcategoria if transacao.tipo != MOVIMENTACAO else "",
                "tipo_saida": transacao.tipo_saida if transacao.tipo == SAIDA else "",
                "saida_de": transacao.saida_de if transacao.tipo != ENTRADA else "",
                "entrada_em": transacao.entrada_em if transacao.tipo != SAIDA else ""}
            self.accept()
            return
        try:
            if self.id_transacao is not None:
                self.repo.atualizar(self.id_transacao, transacao)
                mensagem = "Transação atualizada"
            else:
                n = self.repetir.value()
                lote = [transacao]
                if n > 1:
                    lote = []
                    for i in range(n):
                        ano, mes = somar_meses(transacao.data.year, transacao.data.month, i)
                        lote.append(Transacao(f"{transacao.nome} ({i + 1}/{n})", transacao.valor, transacao.tipo,
                                              data_segura(ano, mes, transacao.data.day), transacao.categoria,
                                              transacao.tipo_saida, transacao.saida_de, transacao.entrada_em, transacao.subcategoria))
                self.repo.adicionar(lote, "Nova transação")
                mensagem = (f"{n} lançamentos criados" if n > 1
                            else f"{transacao.nome}: {formatar_brl(transacao.valor)} em {transacao.data:%d/%m/%Y}")
        except ArquivoAlteradoExternamente as erro:
            self.repo.recarregar()
            self.estado.dados_mudaram.emit()
            QMessageBox.warning(self, "Planilha alterada", str(erro))
            return
        except ErroPersistencia as erro:
            QMessageBox.critical(self, "Não foi possível salvar", str(erro))
            return
        self.estado.dados_mudaram.emit()
        self.estado.aviso.emit(mensagem, True)
        if fechar:
            self.accept()
        else:
            self._preparar_proxima()

    def _preparar_proxima(self) -> None:
        """Mantém data, conta e tipo: agiliza o lançamento de um extrato inteiro."""
        self.nome.clear()
        self.valor.clear()
        self.valor.setPlaceholderText("0,00")
        self.categoria.setEditText("")
        self.subcategoria.setEditText("")
        self.repetir.setValue(1)
        self._manual.clear()
        completador = QCompleter(self.repo.descricoes(), self)
        completador.setCaseSensitivity(Qt.CaseInsensitive)
        completador.setFilterMode(Qt.MatchContains)
        completador.activated[str].connect(self._aplicar_sugestao)
        self.nome.setCompleter(completador)
        self.nome.setFocus()


class DialogoNome(QDialog):
    """Nome (com escolha opcional em uma lista) e valor opcional."""

    def __init__(self, titulo: str, rotulo_nome: str, atual: str = "", parent=None, rotulo_valor: str = "", valor: float | None = None):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(380)
        preparar_janela(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        self.nome = QLineEdit(atual)
        self.nome.selectAll()
        self.campo = Campo(rotulo_nome, self.nome)
        layout.addWidget(self.campo)
        self.valor = None
        if rotulo_valor:
            self.valor = QLineEdit("" if valor is None else f"{valor:.2f}".replace(".", ","), placeholderText="0,00")
            self.campo_valor = Campo(rotulo_valor, self.valor)
            layout.addWidget(self.campo_valor)
        linha = QHBoxLayout()
        cancelar = botao("Cancelar", tipo="fantasma")
        cancelar.setAutoDefault(False)
        ok = botao("Salvar", tipo="primario")
        ok.setDefault(True)
        linha.addWidget(cancelar)
        linha.addStretch()
        linha.addWidget(ok)
        layout.addLayout(linha)
        cancelar.clicked.connect(self.reject)
        ok.clicked.connect(self._validar)

    def _validar(self) -> None:
        if not self.nome.text().strip():
            self.campo.definir_erro("Informe um nome.")
            return
        if self.valor is not None and self.valor.text().strip():
            try:
                self.numero = parse_valor(self.valor.text())
            except ValueError as erro:
                self.campo_valor.definir_erro(str(erro))
                return
        else:
            self.numero = 0.0
        self.accept()


class DialogoSubstituir(QDialog):
    """Confirma a remoção de um cadastro em uso, escolhendo para onde mover os lançamentos."""

    def __init__(self, titulo: str, mensagem: str, opcoes: list[str], parent=None, exige_escolha: bool = True, texto_botao: str = "Remover"):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(420)
        preparar_janela(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        texto = QLabel(mensagem)
        texto.setWordWrap(True)
        layout.addWidget(texto)
        self.combo = None
        if exige_escolha:
            self.combo = combo_editavel(opcoes, opcoes[0] if opcoes else "")
            layout.addWidget(Campo("Mover lançamentos para", self.combo))
        linha = QHBoxLayout()
        cancelar = botao("Cancelar", tipo="fantasma")
        cancelar.setAutoDefault(False)
        ok = botao(texto_botao, tipo="perigo")
        linha.addWidget(cancelar)
        linha.addStretch()
        linha.addWidget(ok)
        layout.addLayout(linha)
        cancelar.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)

    def escolha(self) -> str:
        return self.combo.currentText().strip() if self.combo else ""


def confirmar(pai: QWidget, titulo: str, mensagem: str, texto_botao: str = "Confirmar") -> bool:
    return DialogoSubstituir(titulo, mensagem, [], pai, exige_escolha=False, texto_botao=texto_botao).exec_() == QDialog.Accepted

