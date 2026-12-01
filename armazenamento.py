"""Persistência: planilha, cadastros e configurações, com gravação segura e histórico.

Garantias:
* a planilha nunca fica pela metade: grava em arquivo temporário e troca no fim;
* se a gravação falhar (Excel aberto, por exemplo), a memória volta ao estado anterior;
* toda sessão com alterações cria uma cópia em ``Data/backups``;
* toda mutação pode ser desfeita e refeita.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .dominio import (COLUNAS, ENTRADA, MOVIMENTACAO, SAIDA, Transacao, data_segura, nome_equivalente,
                      normalizar_mes, numero_mes, parse_valor)



def _pasta_documentos() -> Path:
    """Pasta Documentos de verdade, mesmo quando o Windows a move para o OneDrive."""
    if sys.platform == "win32":
        try:
            import ctypes
            buffer = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0 and buffer.value:  # 5 = Meus Documentos
                return Path(buffer.value)
        except (OSError, AttributeError):
            pass
    return Path.home() / "Documents"


def _pasta_padrao() -> Path:
    """Rodando pelo Python: ``Data`` ao lado do código. Instalado (executável): Documentos/Controle Financeiro,
    porque a pasta do programa pode não aceitar gravação e o usuário precisa achar a planilha."""
    if getattr(sys, "frozen", False):
        return _pasta_documentos() / "Controle Financeiro"
    return Path(__file__).resolve().parent.parent / "Data"


PASTA_PADRAO = _pasta_padrao()
MAX_BACKUPS = 30
_TEXTO = ["Nome", "Tipo de Transacao", "Mês", "Categoria", "Tipo de Saída", "Saída de", "Entrada em", "Subcategoria"]
CONHECIMENTO_PADRAO = {"titular": "", "regras": {}, "importados": [],
                       "pequenas": {"limite": 0, "nome": "Carona", "categoria": "Carro", "subcategoria": "Caronas"}}
CONFIG_PADRAO = {"tema": "claro", "orcamentos": {}, "saldos_iniciais": {}, "recorrentes": [], "geometria": ""}


class ErroPersistencia(Exception):
    """Falha ao ler ou gravar arquivos, com mensagem pronta para o usuário."""


class ArquivoAlteradoExternamente(ErroPersistencia):
    """A planilha mudou fora do aplicativo desde a última leitura."""


def _substituir(temporario: Path, destino: Path, tentativas: int = 6) -> None:
    """Troca o arquivo, insistindo um pouco: o OneDrive e antivírus seguram arquivos por instantes."""
    for tentativa in range(tentativas):
        try:
            os.replace(temporario, destino)
            return
        except PermissionError:
            if tentativa == tentativas - 1:
                raise
            time.sleep(0.25)


def _gravar_json(caminho: Path, dados) -> None:
    conteudo = json.dumps(dados, ensure_ascii=False, indent=2)
    try:
        if caminho.read_text(encoding="utf-8") == conteudo:
            return  # nada mudou: evita uma escrita (e um possível bloqueio) à toa
    except (OSError, ValueError):
        pass
    temporario = caminho.with_name(caminho.name + ".tmp")
    try:
        temporario.write_text(conteudo, encoding="utf-8")
        _substituir(temporario, caminho)
    except OSError as erro:
        temporario.unlink(missing_ok=True)
        raise ErroPersistencia(f"Não foi possível salvar {caminho.name}: {erro}") from erro


def _ler_json(caminho: Path, padrao):
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(padrao)
    return dados if isinstance(dados, type(padrao)) else copy.deepcopy(padrao)


class Repositorio:
    def __init__(self, pasta: str | Path | None = None):
        self.pasta = Path(pasta or os.environ.get("CF_DATA_DIR") or PASTA_PADRAO)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.caminho_planilha = self.pasta / "gastos.xlsx"
        self.caminho_bancos = self.pasta / "bancos.json"
        self.caminho_categorias = self.pasta / "categorias.json"
        self.caminho_config = self.pasta / "config.json"
        self.caminho_conhecimento = self.pasta / "conhecimento.json"
        self.pasta_backups = self.pasta / "backups"
        self._desfazer: list[tuple] = []
        self._refazer: list[tuple] = []
        self._backup_feito = False
        self._proximo_id = 1
        self._mtime = 0.0
        self._ler_cadastros()
        self.df = self._dataframe_vazio()
        self.recarregar()

    def _ler_cadastros(self) -> None:
        self.config = {**copy.deepcopy(CONFIG_PADRAO), **_ler_json(self.caminho_config, {})}
        self.conhecimento = {**copy.deepcopy(CONHECIMENTO_PADRAO), **_ler_json(self.caminho_conhecimento, {})}
        self.bancos_cadastrados = [str(b) for b in _ler_json(self.caminho_bancos, [])]
        self.categorias_cadastradas = [str(c) for c in _ler_json(self.caminho_categorias, [])]

    # ------------------------------------------------------------------ leitura
    def _dataframe_vazio(self) -> pd.DataFrame:
        return self._preparar(pd.DataFrame(columns=COLUNAS))

    def recarregar(self) -> None:
        self._ler_cadastros()
        if not self.caminho_planilha.exists():
            self.df = self._dataframe_vazio()
            self._escrever_planilha()
            return
        try:
            bruto = pd.read_excel(self.caminho_planilha, keep_default_na=False, na_values=[""], engine="openpyxl")
        except PermissionError as erro:
            raise ErroPersistencia("A planilha está bloqueada por outro programa. Feche-a e tente novamente.") from erro
        except Exception as erro:
            raise ErroPersistencia(f"Não foi possível ler {self.caminho_planilha.name}: {erro}") from erro
        self.df = self._preparar(bruto)
        self._mtime = self._mtime_disco()
        self._desfazer.clear()
        self._refazer.clear()

    def _preparar(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        for coluna in COLUNAS:
            if coluna not in df.columns:
                df[coluna] = None
        for coluna in _TEXTO:
            df[coluna] = df[coluna].map(lambda v: "" if pd.isna(v) else str(v).strip()).astype(object)
        df["Valor"] = df["Valor"].map(self._valor_seguro).astype(float)
        for coluna in ("Ano", "Dia"):
            df[coluna] = pd.to_numeric(df[coluna], errors="coerce").fillna(0).astype(int)
        df["Mês"] = df["Mês"].map(normalizar_mes).astype(object)
        df["_id"] = range(self._proximo_id, self._proximo_id + len(df))
        self._proximo_id += len(df)
        return self._derivar(df)

    @staticmethod
    def _valor_seguro(valor) -> float:
        try:
            return parse_valor(valor)
        except (ValueError, TypeError):
            return 0.0

    @staticmethod
    def _derivar(df: pd.DataFrame) -> pd.DataFrame:
        """Colunas auxiliares (prefixo ``_``): existem só em memória."""
        meses = df["Mês"].map(numero_mes).astype(int)
        df["_mes"] = meses
        datas = [data_segura(int(a), int(m), int(d)) for a, m, d in zip(df["Ano"], meses, df["Dia"])]
        df["_data"] = pd.to_datetime(pd.Series(datas, index=df.index, dtype=object), errors="coerce")
        return df

    # ------------------------------------------------------------------ gravação
    def _mtime_disco(self) -> float:
        try:
            return self.caminho_planilha.stat().st_mtime
        except OSError:
            return 0.0

    def mudou_externamente(self) -> bool:
        return self._mtime != 0.0 and self._mtime_disco() != self._mtime

    def _escrever_planilha(self) -> None:
        colunas = [c for c in self.df.columns if not c.startswith("_")]
        colunas = COLUNAS + [c for c in colunas if c not in COLUNAS]
        temporario = self.pasta / f".gastos_{uuid.uuid4().hex[:8]}.xlsx"
        try:
            with pd.ExcelWriter(temporario, engine="openpyxl") as escritor:
                self.df[colunas].to_excel(escritor, index=False, sheet_name="Sheet1")
                folha = escritor.sheets["Sheet1"]
                folha.freeze_panes = "A2"
                folha.auto_filter.ref = folha.dimensions
                larguras = {"Nome": 36, "Valor": 12, "Tipo de Transacao": 18, "Categoria": 18,
                            "Tipo de Saída": 15, "Saída de": 12, "Entrada em": 12, "Mês": 12, "Subcategoria": 18}
                for indice, coluna in enumerate(colunas, start=1):
                    letra = folha.cell(row=1, column=indice).column_letter
                    folha.column_dimensions[letra].width = larguras.get(coluna, 8)
                coluna_valor = colunas.index("Valor") + 1
                for linha in range(2, folha.max_row + 1):
                    folha.cell(row=linha, column=coluna_valor).number_format = "#,##0.00"
            _substituir(temporario, self.caminho_planilha)
        except PermissionError as erro:
            raise ErroPersistencia(
                "Não foi possível salvar porque a planilha está aberta em outro programa.\n"
                "Feche o Excel e tente novamente. Nenhuma alteração foi perdida no arquivo.") from erro
        except OSError as erro:
            raise ErroPersistencia(f"Não foi possível salvar a planilha: {erro}") from erro
        finally:
            temporario.unlink(missing_ok=True)
        self._mtime = self._mtime_disco()

    def _estado(self) -> tuple:
        return (self.df.copy(), list(self.bancos_cadastrados), list(self.categorias_cadastradas),
                copy.deepcopy(self.config), copy.deepcopy(self.conhecimento))

    def _restaurar_estado(self, estado: tuple) -> None:
        self.df, self.bancos_cadastrados, self.categorias_cadastradas, self.config, self.conhecimento = estado

    def _gravar_cadastros(self) -> None:
        _gravar_json(self.caminho_bancos, self.bancos_cadastrados)
        _gravar_json(self.caminho_categorias, self.categorias_cadastradas)
        _gravar_json(self.caminho_config, self.config)
        _gravar_json(self.caminho_conhecimento, self.conhecimento)

    def _gravar_tudo(self) -> None:
        """Planilha por último: se algo falhar antes, ela segue igual à memória restaurada."""
        self._gravar_cadastros()
        self._escrever_planilha()

    def _reverter(self, estado: tuple) -> None:
        self._restaurar_estado(estado)
        try:
            self._gravar_cadastros()
        except ErroPersistencia:
            pass  # a falha original é a que interessa ao usuário

    @contextmanager
    def _mutacao(self, descricao: str):
        if self.mudou_externamente():
            raise ArquivoAlteradoExternamente(
                "A planilha foi alterada fora do aplicativo. Os dados foram recarregados: confira e repita a ação.")
        anterior = self._estado()
        try:
            yield
            self.df = self._derivar(self.df)
            self._criar_backup_da_sessao()
            self._gravar_tudo()
        except Exception:
            self._reverter(anterior)
            raise
        self._desfazer.append((descricao, anterior))
        del self._desfazer[:-50]
        self._refazer.clear()

    def _criar_backup_da_sessao(self) -> None:
        if self._backup_feito or not self.caminho_planilha.exists():
            return
        self.criar_backup()
        self._backup_feito = True

    def criar_backup(self) -> Path:
        self.pasta_backups.mkdir(exist_ok=True)
        destino = self.pasta_backups / f"gastos_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx"
        try:
            shutil.copy2(self.caminho_planilha, destino)
        except OSError as erro:
            raise ErroPersistencia(f"Não foi possível criar o backup: {erro}") from erro
        for antigo in self.listar_backups()[MAX_BACKUPS:]:
            antigo.unlink(missing_ok=True)
        return destino

    def listar_backups(self) -> list[Path]:
        if not self.pasta_backups.exists():
            return []
        return sorted(self.pasta_backups.glob("gastos_*.xlsx"), reverse=True)

    def restaurar_backup(self, caminho: str | Path) -> None:
        origem = Path(caminho)
        try:
            bruto = pd.read_excel(origem, keep_default_na=False, na_values=[""], engine="openpyxl")
        except Exception as erro:
            raise ErroPersistencia(f"Backup ilegível: {erro}") from erro
        if self.mudou_externamente():
            self.recarregar()
        with self._mutacao(f"Restaurar {origem.name}"):
            self.df = self._preparar(bruto)

    # ------------------------------------------------------------------ desfazer
    @property
    def pode_desfazer(self) -> bool:
        return bool(self._desfazer)

    @property
    def pode_refazer(self) -> bool:
        return bool(self._refazer)

    def _alternar(self, origem: list, destino: list) -> str | None:
        if not origem:
            return None
        if self.mudou_externamente():
            raise ArquivoAlteradoExternamente(
                "A planilha foi alterada fora do aplicativo. Os dados foram recarregados: confira e repita a ação.")
        descricao, estado = origem[-1]
        atual = self._estado()
        self._restaurar_estado(estado)
        try:
            self._gravar_tudo()
        except Exception:
            self._reverter(atual)
            raise
        origem.pop()
        destino.append((descricao, atual))
        return descricao

    def desfazer(self) -> str | None:
        return self._alternar(self._desfazer, self._refazer)

    def refazer(self) -> str | None:
        return self._alternar(self._refazer, self._desfazer)

    # ------------------------------------------------------------------ transações
    def _canonicalizar(self, t: Transacao) -> None:
        t.categoria = nome_equivalente(t.categoria, self.categorias())
        t.saida_de = nome_equivalente(t.saida_de, self.bancos())
        t.entrada_em = nome_equivalente(t.entrada_em, self.bancos())
        if t.tipo != MOVIMENTACAO and t.categoria and t.categoria not in self.categorias():
            self.categorias_cadastradas.append(t.categoria)
        for banco in (t.saida_de if t.tipo != ENTRADA else "", t.entrada_em if t.tipo != SAIDA else ""):
            if banco and banco not in self.bancos():
                self.bancos_cadastrados.append(banco)

    def adicionar(self, transacoes: list[Transacao] | Transacao, descricao: str = "Nova transação") -> list[int]:
        lista = [transacoes] if isinstance(transacoes, Transacao) else list(transacoes)
        for t in lista:
            erros = t.validar()
            if erros:
                raise ValueError(next(iter(erros.values())))
        with self._mutacao(descricao):
            return self._inserir(lista)

    def _inserir(self, lista: list[Transacao]) -> list[int]:
        ids: list[int] = []
        linhas = []
        for t in lista:
            self._canonicalizar(t)
            linha = t.para_linha()
            linha["_id"] = self._proximo_id
            self._proximo_id += 1
            ids.append(linha["_id"])
            linhas.append(linha)
        if not linhas:
            return ids
        novas = pd.DataFrame(linhas).astype({c: object for c in _TEXTO})
        self.df = pd.concat([self.df.drop(columns=["_mes", "_data"]), novas], ignore_index=True)
        for coluna in self.df.columns:
            if coluna not in COLUNAS and not coluna.startswith("_"):
                self.df[coluna] = self.df[coluna].astype(object).where(self.df[coluna].notna(), None)
        return ids

    def registrar_importacao(self, transacoes: list[Transacao], aprendidas: list[tuple], hashes: list[str], substituir: list[int] | None = None) -> int:
        """Grava lançamentos, respostas e arquivos vistos de uma só vez: o Ctrl+Z desfaz os três juntos."""
        from .importacao import aprender
        for t in transacoes:
            erros = t.validar()
            if erros:
                raise ValueError(f"{t.nome}: {next(iter(erros.values()))}")
        with self._mutacao(f"Importar {len(transacoes)} lançamento(s)"):
            if substituir:
                self.df = self.df[~self.df["_id"].isin(substituir)].reset_index(drop=True)
            self._inserir(transacoes)
            for linha, so_este_valor in aprendidas:
                aprender(self.conhecimento["regras"], linha, so_este_valor)
            self.conhecimento["importados"] = sorted(set(self.conhecimento["importados"]) | set(hashes))
        return len(transacoes)

    def definir_titular(self, nome: str) -> None:
        self.conhecimento["titular"] = nome.strip()
        _gravar_json(self.caminho_conhecimento, self.conhecimento)

    def salvar_conhecimento(self) -> None:
        _gravar_json(self.caminho_conhecimento, self.conhecimento)

    def remover_regra(self, chave: str) -> None:
        self.conhecimento["regras"].pop(chave, None)
        self.salvar_conhecimento()

    def subcategorias(self, categoria: str) -> list[str]:
        """Subcategorias já usadas nesta categoria, em ordem alfabética."""
        usadas = self.df.loc[(self.df["Categoria"] == categoria) & (self.df["Subcategoria"] != ""), "Subcategoria"]
        return sorted(set(usadas), key=str.casefold)

    def classe_usual(self, categoria: str) -> str:
        """Classificação mais comum da categoria, para sugerir em gastos novos; vazio se não houver."""
        usadas = self.df.loc[(self.df["Categoria"] == categoria) & (self.df["Tipo de Saída"] != ""), "Tipo de Saída"]
        return usadas.value_counts().idxmax() if len(usadas) else ""

    def _indice(self, id_transacao: int):
        linhas = self.df.index[self.df["_id"] == id_transacao]
        if len(linhas) == 0:
            raise KeyError(f"Transação {id_transacao} não encontrada.")
        return linhas[0]

    def obter(self, id_transacao: int) -> Transacao:
        linha = self.df.loc[self._indice(id_transacao)]
        data = linha["_data"].date() if pd.notna(linha["_data"]) else date.today()
        return Transacao(linha["Nome"], float(linha["Valor"]), linha["Tipo de Transacao"], data, linha["Categoria"],
                         linha["Tipo de Saída"], linha["Saída de"], linha["Entrada em"], linha["Subcategoria"])

    def atualizar(self, id_transacao: int, t: Transacao) -> None:
        erros = t.validar()
        if erros:
            raise ValueError(next(iter(erros.values())))
        indice = self._indice(id_transacao)
        with self._mutacao("Editar transação"):
            self._canonicalizar(t)
            for coluna, valor in t.para_linha().items():
                self.df.at[indice, coluna] = valor

    def remover(self, ids: list[int]) -> int:
        with self._mutacao(f"Apagar {len(ids)} transação(ões)"):
            antes = len(self.df)
            self.df = self.df[~self.df["_id"].isin(ids)].reset_index(drop=True)
            return antes - len(self.df)

    def alterar_categoria(self, ids: list[int], categoria: str) -> None:
        categoria = nome_equivalente(categoria, self.categorias())
        with self._mutacao("Alterar categoria"):
            if categoria not in self.categorias():
                self.categorias_cadastradas.append(categoria)
            self.df.loc[self.df["_id"].isin(ids) & (self.df["Tipo de Transacao"] != MOVIMENTACAO), "Categoria"] = categoria

    # ------------------------------------------------------------------ cadastros
    def categorias(self) -> list[str]:
        unicos = {c.casefold(): c for c in self.df["Categoria"] if c}
        unicos.update({c.casefold(): c for c in self.categorias_cadastradas if c})
        return sorted(unicos.values(), key=str.casefold)

    def bancos(self) -> list[str]:
        unicos = {b.casefold(): b for b in list(self.df["Saída de"]) + list(self.df["Entrada em"]) if b}
        unicos.update({b.casefold(): b for b in self.bancos_cadastrados if b})
        return sorted(unicos.values(), key=str.casefold)

    def categorias_por_uso(self, tipo: str) -> list[str]:
        """Categorias do tipo, mais usadas primeiro; depois as demais em ordem alfabética."""
        contagem = self.df.loc[(self.df["Tipo de Transacao"] == tipo) & (self.df["Categoria"] != ""), "Categoria"].value_counts()
        usadas = list(contagem.index)
        return usadas + [c for c in self.categorias() if c not in usadas]

    def contar_categoria(self, nome: str) -> int:
        return int((self.df["Categoria"] == nome).sum())

    def contar_banco(self, nome: str) -> int:
        return int(((self.df["Saída de"] == nome) | (self.df["Entrada em"] == nome)).sum())

    def adicionar_categoria(self, nome: str) -> str:
        nome = nome.strip()
        if not nome:
            raise ValueError("Informe um nome.")
        if nome.casefold() in {c.casefold() for c in self.categorias()}:
            raise ValueError("Esta categoria já existe.")
        with self._mutacao("Nova categoria"):
            self.categorias_cadastradas.append(nome)
        return nome

    def adicionar_banco(self, nome: str, saldo_inicial: float = 0.0) -> str:
        nome = nome.strip()
        if not nome:
            raise ValueError("Informe um nome.")
        if nome.casefold() in {b.casefold() for b in self.bancos()}:
            raise ValueError("Esta conta já existe.")
        with self._mutacao("Nova conta"):
            self.bancos_cadastrados.append(nome)
            if saldo_inicial:
                self.config["saldos_iniciais"][nome] = saldo_inicial
        return nome

    def renomear_categoria(self, antigo: str, novo: str) -> None:
        """Renomeia; se o novo nome já existir, as duas categorias são mescladas."""
        novo = nome_equivalente(novo, [c for c in self.categorias() if c != antigo])
        if not novo:
            raise ValueError("Informe um nome.")
        with self._mutacao(f"Renomear categoria {antigo}"):
            self._trocar_categoria(antigo, novo)

    def remover_categoria(self, nome: str, substituta: str = "") -> None:
        if self.contar_categoria(nome) and not substituta:
            raise ValueError("Escolha para qual categoria mover as transações.")
        with self._mutacao(f"Remover categoria {nome}"):
            self._trocar_categoria(nome, substituta)

    def _trocar_categoria(self, antigo: str, novo: str) -> None:
        self.df.loc[self.df["Categoria"] == antigo, "Categoria"] = novo
        self.categorias_cadastradas = [c for c in self.categorias_cadastradas if c != antigo]
        if novo and novo not in self.categorias_cadastradas:
            self.categorias_cadastradas.append(novo)
        orcamentos = self.config["orcamentos"]
        if antigo in orcamentos:
            limite = orcamentos.pop(antigo)
            if novo:
                orcamentos[novo] = orcamentos.get(novo, 0) + limite
        for r in self.config["recorrentes"]:
            if r.get("categoria") == antigo:
                r["categoria"] = novo
        for regra in self.conhecimento["regras"].values():
            if regra.get("categoria") == antigo:
                regra["categoria"] = novo

    def renomear_banco(self, antigo: str, novo: str) -> None:
        novo = nome_equivalente(novo, [b for b in self.bancos() if b != antigo])
        if not novo:
            raise ValueError("Informe um nome.")
        with self._mutacao(f"Renomear conta {antigo}"):
            self._trocar_banco(antigo, novo)

    def remover_banco(self, nome: str, substituto: str = "") -> None:
        if self.contar_banco(nome) and not substituto:
            raise ValueError("Escolha para qual conta mover as transações.")
        with self._mutacao(f"Remover conta {nome}"):
            self._trocar_banco(nome, substituto)

    def _trocar_banco(self, antigo: str, novo: str) -> None:
        for coluna in ("Saída de", "Entrada em"):
            self.df.loc[self.df[coluna] == antigo, coluna] = novo
        self.bancos_cadastrados = [b for b in self.bancos_cadastrados if b != antigo]
        if novo and novo not in self.bancos_cadastrados:
            self.bancos_cadastrados.append(novo)
        saldos = self.config["saldos_iniciais"]
        if antigo in saldos:
            saldo = saldos.pop(antigo)
            if novo:
                saldos[novo] = saldos.get(novo, 0) + saldo
        for r in self.config["recorrentes"]:
            for campo in ("saida_de", "entrada_em"):
                if r.get(campo) == antigo:
                    r[campo] = novo
        for regra in self.conhecimento["regras"].values():
            for campo in ("de", "para"):
                if regra.get(campo) == antigo:
                    regra[campo] = novo

    # ------------------------------------------------------------------ sugestões
    def descricoes(self) -> list[str]:
        nomes = self.df.loc[self.df["Nome"] != "", "Nome"].value_counts()
        return list(nomes.index)

    def sugestao_por_descricao(self, nome: str) -> dict | None:
        """Dados do último lançamento com a mesma descrição, para preencher o formulário."""
        chave = str(nome).strip().casefold()
        if not chave:
            return None
        iguais = self.df[self.df["Nome"].str.casefold() == chave]
        if iguais.empty:
            return None
        ultimo = iguais.sort_values("_data", na_position="first").iloc[-1]
        return {"tipo": ultimo["Tipo de Transacao"], "categoria": ultimo["Categoria"], "subcategoria": ultimo["Subcategoria"],
                "tipo_saida": ultimo["Tipo de Saída"], "saida_de": ultimo["Saída de"],
                "entrada_em": ultimo["Entrada em"], "valor": float(ultimo["Valor"])}

    # ------------------------------------------------------------------ configurações
    def salvar_config(self) -> None:
        _gravar_json(self.caminho_config, self.config)

    def salvar_preferencia(self, chave: str, valor) -> None:
        """Muda só esta chave no arquivo: uma janela antiga não pode desfazer o resto da configuração."""
        self.config[chave] = valor
        no_disco = {**copy.deepcopy(CONFIG_PADRAO), **_ler_json(self.caminho_config, {})}
        no_disco[chave] = valor
        _gravar_json(self.caminho_config, no_disco)

    def definir_orcamento(self, categoria: str, limite: float) -> None:
        if limite > 0:
            self.config["orcamentos"][categoria] = round(limite, 2)
        else:
            self.config["orcamentos"].pop(categoria, None)
        self.salvar_config()

    def definir_saldo_inicial(self, banco: str, saldo: float) -> None:
        self.config["saldos_iniciais"][banco] = round(saldo, 2)
        self.salvar_config()

    # ------------------------------------------------------------------ recorrências
    def recorrentes(self) -> list[dict]:
        return self.config["recorrentes"]

    def salvar_recorrente(self, modelo: dict) -> None:
        if not modelo.get("id"):
            modelo["id"] = uuid.uuid4().hex[:10]
        lista = self.config["recorrentes"]
        for i, existente in enumerate(lista):
            if existente["id"] == modelo["id"]:
                lista[i] = modelo
                break
        else:
            lista.append(modelo)
        self.salvar_config()

    def remover_recorrente(self, id_modelo: str) -> None:
        self.config["recorrentes"] = [r for r in self.config["recorrentes"] if r["id"] != id_modelo]
        self.salvar_config()

    def recorrente_lancada(self, modelo: dict, ano: int, mes: int) -> bool:
        df = self.df
        return bool(((df["Ano"] == ano) & (df["_mes"] == mes) & (df["Tipo de Transacao"] == modelo["tipo"])
                     & (df["Nome"].str.casefold() == modelo["nome"].casefold())).any())

    def lancar_recorrentes(self, modelos: list[dict], ano: int, mes: int) -> int:
        novas = [Transacao(m["nome"], float(m["valor"]), m["tipo"], data_segura(ano, mes, int(m.get("dia", 1))),
                           m.get("categoria", ""), m.get("tipo_saida", ""), m.get("saida_de", ""), m.get("entrada_em", ""),
                           m.get("subcategoria", ""))
                 for m in modelos if not self.recorrente_lancada(m, ano, mes)]
        if novas:
            self.adicionar(novas, f"Lançar {len(novas)} recorrência(s)")
        return len(novas)
