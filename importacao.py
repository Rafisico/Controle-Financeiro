"""Importação de extratos e faturas: leitura, memória de classificação e cruzamento entre bancos.

Fluxo: ``ler_arquivo`` → ``planejar`` → (usuário responde) → ``Repositorio.registrar_importacao``.
Nada aqui grava em disco nem depende da interface.
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import io
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .dominio import ENTRADA, MOVIMENTACAO, SAIDA, Transacao, data_segura, parse_valor, sem_acento, somar_meses

IGNORAR = "Ignorar"
CONTAS = {"bb": "Banco do Brasil", "nubank": "Nu", "inter": "Inter", "picpay": "Picpay"}
JANELA_MOV = 5  # dias de tolerância entre as duas pontas de uma transferência
JANELA_LANCADO = 3  # dias de tolerância ao comparar com o que já está na planilha

# O que fazer quando um lançamento do extrato parece já estar na planilha
MANTER, SUBSTITUIR, DUPLICAR = "manter", "substituir", "duplicar"
NOMES_DECISAO = {MANTER: "Manter o que já está", SUBSTITUIR: "Substituir pelo extrato", DUPLICAR: "Adicionar mesmo assim", "": "Falta decidir"}

# Estados de uma linha do plano
AUTOMATICO, MOV_CONFIRMADA, PERGUNTAR, JA_LANCADO, IGNORADO = "automatico", "movimentacao", "perguntar", "ja_lancado", "ignorado"

_PREFIXOS = re.compile(r"^(ifd|mp|pg|ec|pdv|99food|dl|frogpay|mlp|zig)\s*\*\s*", re.I)
_PARCELA = re.compile(r"\s*[-(]?\s*parcela\s+(\d+)\s*(?:/|de)\s*(\d+)\)?\s*$", re.I)
_PALAVRAS_VAZIAS = {"ltda", "sa", "eireli", "me"}


class ArquivoNaoReconhecido(Exception):
    pass


@dataclass
class Movimento:
    conta: str
    data: date
    descricao: str
    valor: float  # positivo = entrou; negativo = saiu
    documento: str = "extrato"  # "extrato" ou "fatura"
    arquivo: str = ""
    natureza: str = "normal"  # normal, pagamento_fatura, pagamento_interno, estorno_compra
    destino: str = ""  # conta de destino já conhecida pelo próprio lançamento
    parcela: tuple[int, int] | None = None
    agrupar: str = ""  # nome da linha mensal em que este lançamento é somado
    hashes: list[str] = field(default_factory=list)


@dataclass
class Leitura:
    arquivo: str
    banco: str
    documento: str
    movimentos: list[Movimento]
    ignorados: list[tuple[str, float, str]] = field(default_factory=list)
    aviso: str = ""
    erro: str = ""


@dataclass
class Linha:
    estado: str
    tipo: str
    data: date
    valor: float
    descricao: str
    chave: str
    conta: str
    de: str = ""
    para: str = ""
    nome: str = ""
    categoria: str = ""
    subcategoria: str = ""
    tipo_saida: str = ""
    hashes: list[str] = field(default_factory=list)
    motivo: str = ""
    aprender: bool = True
    credito: bool = False
    existente: dict | None = None  # linha da planilha que parece ser este mesmo lançamento
    decisao: str = ""

    def respondida(self) -> bool:
        if self.tipo == IGNORAR:
            return True
        if self.tipo == MOVIMENTACAO:
            return bool(self.de and self.para and self.de != self.para)
        return bool(self.categoria.strip() and self.nome.strip())

    def transacao(self) -> Transacao:
        if self.tipo == MOVIMENTACAO:
            return Transacao(self.nome or "Transferência", self.valor, MOVIMENTACAO, self.data, "", "", self.de, self.para)
        if self.tipo == ENTRADA:
            return Transacao(self.nome, self.valor, ENTRADA, self.data, self.categoria, "", "", self.conta, self.subcategoria)
        return Transacao(self.nome, self.valor, SAIDA, self.data, self.categoria, self.tipo_saida or "Não essencial", self.conta, "", self.subcategoria)


@dataclass
class Plano:
    linhas: list[Linha] = field(default_factory=list)
    repetidos: int = 0  # já importados antes ou presentes em mais de um arquivo

    def por_estado(self, estado: str) -> list[Linha]:
        return [l for l in self.linhas if l.estado == estado]


# ---------------------------------------------------------------------- normalização
def chave_de(descricao: str) -> str:
    """Forma comparável da descrição: "RAIA352" e "Raia2535" viram "raia"; "ZUL Tag 22U4OX", "zul tag"."""
    texto = _PARCELA.sub("", str(descricao))
    texto = _PREFIXOS.sub("", texto.strip())
    tokens = []
    for bruto in re.split(r"[^0-9a-z]+", sem_acento(texto)):
        if not bruto or bruto in _PALAVRAS_VAZIAS:
            continue
        if bruto[0].isdigit() and len(bruto) >= 4:
            continue  # códigos como 6702ed51 ou 4d67
        t = re.sub(r"(?<=[a-z])\d{2,}$", "", bruto)
        digitos = sum(c.isdigit() for c in t)
        if digitos == len(t) or (len(t) >= 4 and digitos / len(t) >= 0.3):
            continue  # números, códigos e identificadores
        tokens.append(t)
    return " ".join(tokens) or sem_acento(descricao)


def bonito(descricao: str) -> str:
    texto = _PARCELA.sub("", str(descricao)).strip()
    texto = re.sub(r"\s+", " ", texto)
    return texto.title() if texto.isupper() else texto


def eh_titular(descricao: str, titular: str) -> bool:
    """Reconhece o próprio usuário: "RAFAEL APAR" é prefixo de "Rafael Aparecido da Silva"; homônimos parciais não."""
    if not titular:
        return False
    tokens = [t for t in re.split(r"[^a-z]+", sem_acento(descricao)) if t]
    alvo = [t for t in re.split(r"[^a-z]+", sem_acento(titular)) if t]
    return len(tokens) >= 2 and len(tokens) <= len(alvo) and all(a.startswith(t) for t, a in zip(tokens, alvo))


def _valor(texto: str) -> float:
    return parse_valor(str(texto).replace("+", "").strip())


def _parcela(descricao: str) -> tuple[int, int] | None:
    m = _PARCELA.search(descricao)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _carimbar(movimentos: list[Movimento]) -> None:
    """Identidade estável: mesma conta, data, descrição e valor, numerados na ordem em que aparecem."""
    vistos: Counter = Counter()
    for m in movimentos:
        base = f"{m.conta}|{m.data.isoformat()}|{sem_acento(m.descricao)}|{m.valor:.2f}"
        vistos[base] += 1
        m.hashes = [hashlib.sha1(f"{base}|{vistos[base]}".encode()).hexdigest()[:16]]


# ---------------------------------------------------------------------- leitores
def _ler_picpay(texto: str, nome: str) -> Leitura:
    conta = CONTAS["picpay"]
    movimentos, ignorados = [], []
    for r in list(csv.reader(io.StringIO(texto)))[1:]:
        if len(r) < 5:
            continue
        dia, _, tipo, destino, valor = r[:5]
        v, d = _valor(valor), datetime.strptime(dia, "%Y-%m-%d").date()
        if tipo.startswith("Dinheiro guardado") or tipo.startswith("Dinheiro resgatado"):
            ignorados.append((destino, v, "Cofrinho: dinheiro continua na conta"))
        elif tipo.startswith("Rendimento"):
            movimentos.append(Movimento(conta, d, destino, v, arquivo=nome, agrupar="Rendimento Picpay"))
        else:
            movimentos.append(Movimento(conta, d, destino, v, arquivo=nome))
    return Leitura(nome, "PicPay", "extrato", movimentos, ignorados)


def _ler_nubank_fatura(texto: str, nome: str) -> Leitura:
    conta = CONTAS["nubank"]
    movimentos = []
    for r in list(csv.DictReader(io.StringIO(texto))):
        titulo, d = r["title"].strip(), datetime.strptime(r["date"], "%Y-%m-%d").date()
        v = -_valor(r["amount"])  # na fatura, compra é positiva
        natureza = "normal"
        if titulo.casefold().startswith("pagamento recebido"):
            natureza = "pagamento_fatura"
        elif v > 0:
            natureza = "estorno_compra"
            m = re.match(r'Estorno de "(.+?)"', titulo)
            titulo = m.group(1) if m else titulo
        movimentos.append(Movimento(conta, d, titulo, v, "fatura", nome, natureza, parcela=_parcela(titulo)))
    return Leitura(nome, "Nubank", "fatura", movimentos)


def _ler_nubank_conta(texto: str, nome: str) -> Leitura:
    conta = CONTAS["nubank"]
    movimentos = []
    for r in list(csv.DictReader(io.StringIO(texto))):
        d = datetime.strptime(r["Data"], "%d/%m/%Y").date()
        v = _valor(r["Valor"])
        partes = [p.strip() for p in r.get("Descrição", r.get("Descricao", "")).split(" - ")]
        descricao = partes[1] if len(partes) > 1 else partes[0]
        natureza = "pagamento_interno" if partes[0].casefold().startswith("pagamento de fatura") else "normal"
        movimentos.append(Movimento(conta, d, descricao, v, "extrato", nome, natureza))
    return Leitura(nome, "Nubank", "extrato", movimentos)


def _ler_inter_extrato(texto: str, nome: str) -> Leitura:
    conta = CONTAS["inter"]
    linhas = texto.splitlines()
    inicio = next(i for i, l in enumerate(linhas) if l.startswith("Data Lançamento"))
    movimentos, ignorados = [], []
    for r in csv.reader(linhas[inicio + 1:], delimiter=";"):
        if len(r) < 4 or not r[0].strip():
            continue
        d = datetime.strptime(r[0].strip(), "%d/%m/%Y").date()
        hist, desc, v = r[1].strip(), r[2].strip(), _valor(r[3])
        if hist in ("Aplicação", "Resgate") or (hist == "Estorno" and desc.startswith("Aplica")):
            ignorados.append((desc, v, "Aplicação/resgate: dinheiro continua no Inter"))
        elif hist == "Crédito Evento B3":
            movimentos.append(Movimento(conta, d, desc, v, arquivo=nome, agrupar="Proventos de investimentos (B3)"))
        elif re.search(r"Pagamento Fatura|Fatura cartão", desc):
            movimentos.append(Movimento(conta, d, desc, v, arquivo=nome, natureza="pagamento_interno"))
        elif desc.upper().startswith("NU PAGAMENTOS"):
            movimentos.append(Movimento(conta, d, desc, v, arquivo=nome, destino=CONTAS["nubank"]))
        else:
            movimentos.append(Movimento(conta, d, desc, v, arquivo=nome))
    return Leitura(nome, "Inter", "extrato", movimentos, ignorados)


_MESES = {m: i + 1 for i, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split())}
_LINHA_FATURA = re.compile(r"^(\d{2}) de ([a-zç]{3})\. (\d{4}) (.*?) - (\+ )?R\$ ([\d.]+,\d{2})$")


def interpretar_fatura_inter(texto: str, nome: str = "fatura") -> Leitura:
    """Lê o texto da fatura e confere a soma de cada cartão com o total impresso."""
    conta = CONTAS["inter"]
    linhas = [re.sub(r"\s+", " ", l).strip() for l in texto.splitlines() if l.strip()]
    juntas, i = [], 0
    while i < len(linhas):
        l = linhas[i]
        if re.match(r"^\d{2} de [a-zç]{3}\. \d{4}", l):
            while not re.search(r"R\$ [\d.]+,\d{2}$", l) and i + 1 < len(linhas):
                i += 1
                l += linhas[i]  # o PDF às vezes quebra a linha no meio do nome
        juntas.append(l)
        i += 1
    movimentos: list[Movimento] = []
    por_cartao: dict[str, float] = defaultdict(float)
    impresso: dict[str, float] = {}
    cartao = ""
    for l in juntas:
        m = re.match(r"^CARTÃO \d+\*+(\d+)$", l)
        if m:
            cartao = m.group(1)
            continue
        m = re.match(r"^Total CARTÃO \d+\*+(\d+) R\$ ([\d.]+,\d{2})$", l)
        if m:
            impresso[m.group(1)] = parse_valor(m.group(2))
            continue
        m = _LINHA_FATURA.match(l)
        if not m:
            continue
        dia, mes, ano, desc, mais, val = m.groups()
        v = parse_valor(val)
        d = date(int(ano), _MESES[mes], int(dia))
        if mais:
            pagamento = re.match(r"PAGAMENTO", desc, re.I) is not None
            movimentos.append(Movimento(conta, d, desc.strip(), v, "fatura", nome, "pagamento_fatura" if pagamento else "estorno_compra"))
            continue
        por_cartao[cartao] += v
        parcela = _parcela(desc)
        if parcela:  # a fatura traz a data da compra; cada parcela entra no mês em que foi cobrada
            a, me = somar_meses(d.year, d.month, parcela[0] - 1)
            d = data_segura(a, me, d.day)
        movimentos.append(Movimento(conta, d, desc.strip(), -v, "fatura", nome, parcela=parcela))
    divergentes = [c for c, t in impresso.items() if abs(round(por_cartao.get(c, 0), 2) - t) > 0.005]
    aviso = f"A soma do cartão final {', '.join(divergentes)} não bate com o total impresso. Confira esta fatura." if divergentes else ""
    if not movimentos:
        raise ArquivoNaoReconhecido("Não encontrei lançamentos neste PDF.")
    return Leitura(nome, "Inter", "fatura", movimentos, aviso=aviso)


def _ler_bb(texto: str, nome: str) -> Leitura:
    conta = CONTAS["bb"]
    movimentos: list[Movimento] = []
    ignorados: list[tuple[str, float, str]] = []
    for r in list(csv.reader(io.StringIO(texto)))[1:]:
        if len(r) < 6 or r[5] not in ("Entrada", "Saída"):
            continue
        d = datetime.strptime(r[0], "%d/%m/%Y").date()
        lancamento, detalhe, v = r[1].strip(), r[2].strip(), _valor(r[4])
        descricao = re.sub(r"^\d{2}/\d{2} \d{2}:\d{2}\s+", "", detalhe)
        descricao = re.sub(r"^[\d./-]{8,}\s+", "", descricao).strip() or lancamento
        if lancamento.startswith("Estorno de Débito"):
            # débito que falhou e voltou no mesmo dia: nenhum dos dois aconteceu
            for j in range(len(movimentos) - 1, -1, -1):
                o = movimentos[j]
                if o.data == d and abs(o.valor + v) < 0.005:
                    ignorados.append((o.descricao, o.valor, "Débito estornado no mesmo dia"))
                    del movimentos[j]
                    break
            else:
                movimentos.append(Movimento(conta, d, descricao, v, arquivo=nome))
            continue
        movimentos.append(Movimento(conta, d, descricao, v, arquivo=nome))
    return Leitura(nome, "Banco do Brasil", "extrato", movimentos, ignorados)


def _texto_do_arquivo(caminho: Path) -> str:
    bruto = caminho.read_bytes()
    if bruto[:2] == b"PK":  # o PicPay exporta Excel com extensão .csv
        try:
            import openpyxl
            livro = openpyxl.load_workbook(io.BytesIO(bruto), data_only=True, read_only=True)
        except (zipfile.BadZipFile, KeyError, ValueError) as erro:
            raise ArquivoNaoReconhecido(f"Planilha ilegível: {erro}") from erro
        saida = []
        for linha in livro.active.iter_rows(values_only=True):
            valores = [v for v in linha if v is not None]
            if not valores:
                continue
            if len(valores) == 1:
                saida.append(str(valores[0]))
            else:
                buffer = io.StringIO()
                csv.writer(buffer).writerow(valores)
                saida.append(buffer.getvalue().strip())
        return "\n".join(saida)
    for codificacao in ("utf-8-sig", "latin1"):
        try:
            return bruto.decode(codificacao)
        except UnicodeDecodeError:
            continue
    raise ArquivoNaoReconhecido("Codificação desconhecida.")


def ler_arquivo(caminho: str | Path) -> Leitura:
    """Identifica o banco pelo conteúdo. Erro vira ``Leitura.erro``: um arquivo ruim não derruba os outros."""
    caminho = Path(caminho)
    nome = caminho.name
    try:
        if caminho.read_bytes()[:4] == b"%PDF":
            try:
                from pypdf import PdfReader
            except ImportError as erro:
                raise ArquivoNaoReconhecido("Falta o pacote pypdf para ler PDF: rode  py -3.13 -m pip install pypdf") from erro
            texto = "\n".join(p.extract_text() or "" for p in PdfReader(str(caminho)).pages)
            if "bancointer" not in texto.casefold() and "CARTÃO" not in texto:
                raise ArquivoNaoReconhecido("Este PDF não parece uma fatura do Inter.")
            leitura = interpretar_fatura_inter(texto, nome)
        else:
            texto = _texto_do_arquivo(caminho)
            cabecalho = texto.lstrip()[:200]
            if cabecalho.startswith("data,hora,tipo"):
                leitura = _ler_picpay(texto, nome)
            elif cabecalho.startswith("date,title,amount"):
                leitura = _ler_nubank_fatura(texto, nome)
            elif cabecalho.startswith("Data,Valor,Identificador"):
                leitura = _ler_nubank_conta(texto, nome)
            elif "Extrato Conta Corrente" in cabecalho:
                leitura = _ler_inter_extrato(texto, nome)
            elif cabecalho.startswith('"Data","Lan'):
                leitura = _ler_bb(texto, nome)
            else:
                raise ArquivoNaoReconhecido("Formato não reconhecido. Aceito: BB, Nubank, Inter e PicPay.")
    except ArquivoNaoReconhecido as erro:
        return Leitura(nome, "", "", [], erro=str(erro))
    except (OSError, ValueError, KeyError, IndexError, StopIteration, csv.Error) as erro:
        return Leitura(nome, "", "", [], erro=f"Não consegui ler este arquivo: {erro}")
    _carimbar(leitura.movimentos)
    return leitura


# ---------------------------------------------------------------------- memória
def _chave_regra(valor: float, chave: str) -> str:
    return f"{'E' if valor > 0 else 'S'}:{chave}"


def buscar_regra(regras: dict, valor: float, chave: str) -> tuple[dict | None, str, str]:
    """Retorna (regra, modo, chave da regra); modo é exata, parcial, similar ou vazio."""
    alvo = _chave_regra(valor, chave)
    prefixo = alvo[:2]
    regra = regras.get(alvo)
    modo, usada = "exata", alvo
    if regra is None:
        modo, usada = "", ""
        melhor = 0
        for k, r in regras.items():
            if not k.startswith(prefixo):
                continue
            kk = k[2:]
            if (chave.startswith(kk + " ") or kk.startswith(chave + " ")) and min(len(kk), len(chave)) >= 6 and len(kk) > melhor:
                regra, modo, usada, melhor = r, "parcial", k, len(kk)
    if regra is None:
        chaves = [k[2:] for k in regras if k.startswith(prefixo)]
        proximas = difflib.get_close_matches(chave, chaves, n=1, cutoff=0.86)
        if proximas:
            usada = prefixo + proximas[0]
            regra, modo = regras[usada], "similar"
    if regra is None:
        return None, "", ""
    especifica = regra.get("por_valor", {}).get(f"{abs(valor):.2f}")
    if especifica:
        return {**regra, **especifica}, modo, usada
    if not regra.get("tipo"):  # só há respostas para outros valores: não dá para presumir
        return None, "", ""
    return regra, modo, usada


def aprender(regras: dict, linha: Linha, so_este_valor: bool = False) -> None:
    alvo = _chave_regra(-1 if not linha.credito else 1, linha.chave)
    dados = {"tipo": linha.tipo, "categoria": linha.categoria, "subcategoria": linha.subcategoria, "tipo_saida": linha.tipo_saida, "nome": re.sub(r"\s*\(\d+/\d+\)\s*$", "", linha.nome),
             "para": linha.para if linha.tipo == MOVIMENTACAO and not linha.credito else "",
             "de": linha.de if linha.tipo == MOVIMENTACAO and linha.credito else ""}
    regra = regras.setdefault(alvo, {})
    if so_este_valor:
        regra.setdefault("por_valor", {})[f"{linha.valor:.2f}"] = dados
    else:
        regra.update(dados)
    regra["origem"] = "usuario"
    regra["usos"] = int(regra.get("usos", 0)) + 1


def treinar_da_planilha(df, regras: dict) -> int:
    """Aprende com o que já está lançado, sem sobrescrever o que o usuário já respondeu."""
    grupos: dict[str, Counter] = defaultdict(Counter)
    nomes: dict[str, str] = {}
    base = df[df["Tipo de Transacao"].isin([ENTRADA, SAIDA]) & (df["Nome"] != "") & (df["Categoria"] != "")]
    for _, l in base.iterrows():
        nome = _PARCELA.sub("", re.sub(r"\s*\(\d+/\d+\)\s*$", "", l["Nome"])).strip()
        if re.match(r"(pix |transfer|pagamento fatura)", nome, re.I) or "a identificar" in nome or "sem detalhe" in nome or "não agrupadas" in nome:
            continue
        chave = chave_de(nome)
        if len(chave) < 3:
            continue
        alvo = f"{'E' if l['Tipo de Transacao'] == ENTRADA else 'S'}:{chave}"
        grupos[alvo][(l["Tipo de Transacao"], l["Categoria"], l["Tipo de Saída"], l["Subcategoria"])] += 1
        nomes[alvo] = nome
    novas = 0
    for alvo, votos in grupos.items():
        if alvo in regras:
            continue
        (tipo, categoria, classe, subcat), usos = votos.most_common(1)[0]
        regras[alvo] = {"tipo": tipo, "categoria": categoria, "subcategoria": subcat, "tipo_saida": classe, "nome": nomes[alvo], "usos": usos, "origem": "planilha"}
        novas += 1
    return novas


# ---------------------------------------------------------------------- planejamento
def _sem_repetidos(leituras: list[Leitura], importados: set[str]) -> tuple[list[Movimento], int]:
    vistos, saida, repetidos = set(importados), [], 0
    for leitura in leituras:
        for m in leitura.movimentos:
            if m.hashes[0] in vistos:
                repetidos += 1
                continue
            vistos.add(m.hashes[0])
            saida.append(m)
    return saida, repetidos


def _agrupar_por_mes(movimentos: list[Movimento]) -> list[Movimento]:
    soltos, grupos = [], {}
    for m in movimentos:
        if not m.agrupar:
            soltos.append(m)
            continue
        k = (m.conta, m.agrupar, m.data.year, m.data.month)
        g = grupos.get(k)
        if g is None:
            grupos[k] = Movimento(m.conta, m.data, m.agrupar, m.valor, m.documento, m.arquivo, hashes=list(m.hashes))
        else:
            g.valor = round(g.valor + m.valor, 2)
            g.data = max(g.data, m.data)
            g.hashes += m.hashes
    return soltos + list(grupos.values())


def _abater_estornos(movimentos: list[Movimento]) -> tuple[list[Movimento], list[tuple[Movimento, str]]]:
    """Estorno no cartão reduz a compra de mesmo nome, em vez de virar uma entrada."""
    compras = [m for m in movimentos if m.documento == "fatura" and m.valor < 0]
    restantes, ignorados = [], []
    for m in movimentos:
        if m.natureza != "estorno_compra":
            restantes.append(m)
            continue
        chave = chave_de(m.descricao)
        candidatas = [c for c in compras if c.conta == m.conta and chave_de(c.descricao) == chave and -c.valor >= m.valor - 0.005]
        if not candidatas:
            m.natureza = "normal"
            restantes.append(m)
            continue
        alvo = min(candidatas, key=lambda c: abs((c.data - m.data).days))
        alvo.valor = round(alvo.valor + m.valor, 2)
        alvo.hashes += m.hashes
        ignorados.append((m, f"Estorno abatido da compra de {alvo.data:%d/%m}"))
    final = []
    for m in restantes:
        if m.documento == "fatura" and abs(m.valor) < 0.005:
            ignorados.append((m, "Compra estornada por inteiro"))
        else:
            final.append(m)
    return final, ignorados


class _Planilha:
    """Linhas já lançadas; cada uma só confirma um movimento."""

    def __init__(self, df):
        self.linhas = []
        for _, l in df.iterrows():
            if l["_data"] == l["_data"]:  # descarta NaT
                self.linhas.append({"tipo": l["Tipo de Transacao"], "de": l["Saída de"], "para": l["Entrada em"], "v": round(float(l["Valor"]), 2),
                                    "d": l["_data"].date(), "usada": False, "id": int(l["_id"]), "nome": l["Nome"], "categoria": l["Categoria"],
                                    "subcategoria": l["Subcategoria"], "tipo_saida": l["Tipo de Saída"]})

    def _procurar(self, teste, janela: int, dia: date) -> dict | None:
        candidatas = [l for l in self.linhas if not l["usada"] and teste(l) and abs((l["d"] - dia).days) <= janela]
        if not candidatas:
            return None
        melhor = min(candidatas, key=lambda l: abs((l["d"] - dia).days))
        melhor["usada"] = True
        return melhor

    def movimento(self, m: Movimento) -> dict | None:
        v = round(abs(m.valor), 2)
        if m.valor < 0:
            return self._procurar(lambda l: l["v"] == v and l["de"] == m.conta, JANELA_LANCADO, m.data)
        return self._procurar(lambda l: l["v"] == v and l["para"] == m.conta, JANELA_LANCADO, m.data)

    def transferencia(self, de: str, para: str, v: float, dia: date) -> dict | None:
        return self._procurar(lambda l: l["tipo"] == MOVIMENTACAO and l["v"] == round(v, 2) and l["de"] == de and l["para"] == para, JANELA_MOV, dia)

    def entrada_de_transferencia(self, para: str, v: float, dia: date) -> dict | None:
        return self._procurar(lambda l: l["tipo"] == MOVIMENTACAO and l["v"] == round(v, 2) and l["para"] == para, JANELA_MOV, dia)


def _emparelhar(debitos: list[Movimento], creditos: list[Movimento]) -> tuple[list[tuple[Movimento, Movimento]], list[Movimento], list[Movimento]]:
    pares, livres = [], list(creditos)
    sobras = []
    for d in sorted(debitos, key=lambda m: (-abs(m.valor), m.data)):
        candidatos = [c for c in livres if c.conta != d.conta and abs(c.valor + d.valor) < 0.005 and abs((c.data - d.data).days) <= JANELA_MOV]
        if d.destino:
            candidatos = [c for c in candidatos if c.conta == d.destino] or candidatos
        if not candidatos:
            sobras.append(d)
            continue
        melhor = min(candidatos, key=lambda c: abs((c.data - d.data).days))
        livres.remove(melhor)
        pares.append((d, melhor))
    return pares, sobras, livres


def _linha_conflito(m: Movimento, existente: dict, tipo: str, de: str, para: str, regra: dict | None = None) -> Linha:
    """Prepara o lançamento do extrato para o caso de o usuário querer substituir ou adicionar."""
    fonte = regra if regra and regra.get("tipo") in (ENTRADA, SAIDA) else existente
    tipo_final = regra["tipo"] if fonte is regra else tipo
    sufixo = f" ({m.parcela[0]}/{m.parcela[1]})" if m.parcela else ""
    nome = (fonte.get("nome") or existente["nome"] or bonito(m.descricao))
    return Linha(JA_LANCADO, tipo_final, m.data, round(abs(m.valor), 2), m.descricao, chave_de(m.descricao), m.conta, de, para, nome=nome + sufixo if sufixo and sufixo not in nome else nome,
                 categoria=fonte.get("categoria", ""), subcategoria=fonte.get("subcategoria", ""), tipo_saida=fonte.get("tipo_saida", ""),
                 hashes=m.hashes, motivo="Parecido com um lançamento da planilha", credito=m.valor > 0, existente=existente, aprender=False)


def planejar(leituras: list[Leitura], df, regras: dict, importados: set[str], titular: str, pequenas: dict | None = None) -> Plano:
    """``pequenas``: entradas de quem o app não conhece, até um limite, somadas por mês (ex.: caronas)."""
    plano = Plano()
    pequenas = pequenas or {}
    limite_pequenas = float(pequenas.get("limite", 0) or 0)
    somadas: dict[tuple, Linha] = {}
    movimentos, plano.repetidos = _sem_repetidos([l for l in leituras if not l.erro], importados)
    movimentos = _agrupar_por_mes(movimentos)
    movimentos, abatidos = _abater_estornos(movimentos)
    planilha = _Planilha(df)
    contas_com_extrato = {l.movimentos[0].conta for l in leituras if not l.erro and l.documento == "extrato" and l.movimentos}

    def ignorar(m: Movimento, motivo: str) -> None:
        plano.linhas.append(Linha(IGNORADO, IGNORAR, m.data, abs(m.valor), m.descricao, chave_de(m.descricao), m.conta, hashes=m.hashes, motivo=motivo, credito=m.valor > 0))

    for leitura in leituras:
        for desc, valor, motivo in leitura.ignorados:
            plano.linhas.append(Linha(IGNORADO, IGNORAR, date.min, abs(valor), desc, chave_de(desc), CONTAS.get(leitura.banco.lower(), leitura.banco), motivo=motivo, credito=valor > 0))
    for m, motivo in abatidos:
        ignorar(m, motivo)

    # 1. Pagamento de fatura dentro do mesmo banco
    pagamentos = [m for m in movimentos if m.natureza == "pagamento_fatura"]
    internos = [m for m in movimentos if m.natureza == "pagamento_interno"]
    for i in list(internos):
        par = next((p for p in pagamentos if p.conta == i.conta and abs(p.valor + i.valor) < 0.005 and abs((p.data - i.data).days) <= JANELA_MOV), None)
        if par:
            pagamentos.remove(par)
            internos.remove(i)
            ignorar(i, "Pagamento da fatura dentro do próprio banco, conferido")
            ignorar(par, "Pagamento da fatura dentro do próprio banco, conferido")
    for i in internos:
        ignorar(i, "Pagamento da fatura dentro do próprio banco")

    # 2. Transferências: uma linha só, com as duas pontas conferidas
    normais = [m for m in movimentos if m.natureza == "normal"]
    deb = [m for m in normais if m.valor < 0 and (eh_titular(m.descricao, titular) or m.destino)]
    cre = [m for m in normais if m.valor > 0 and eh_titular(m.descricao, titular)] + pagamentos
    pares, deb_sem_par, cre_sem_par = _emparelhar(deb, cre)
    for d, c in pares:
        valor = abs(d.valor)
        existente = planilha.transferencia(d.conta, c.conta, valor, d.data)
        if existente:
            plano.linhas.append(Linha(JA_LANCADO, MOVIMENTACAO, d.data, valor, d.descricao, chave_de(d.descricao), d.conta, d.conta, c.conta, nome=existente["nome"] or "Transferência",
                                      hashes=d.hashes + c.hashes, motivo="Transferência parecida na planilha", existente=existente, aprender=False))
        else:
            plano.linhas.append(Linha(MOV_CONFIRMADA, MOVIMENTACAO, d.data, valor, d.descricao, chave_de(d.descricao), d.conta, d.conta, c.conta,
                                      nome=f"Transferência para {c.conta}", hashes=d.hashes + c.hashes, motivo="Confirmada nos dois extratos", aprender=False))
    tratados = {id(m) for par in pares for m in par}

    for m in deb_sem_par:
        tratados.add(id(m))
        valor = abs(m.valor)
        existente = (m.destino and planilha.transferencia(m.conta, m.destino, valor, m.data)) or planilha.movimento(m)
        if existente:
            plano.linhas.append(_linha_conflito(m, existente, MOVIMENTACAO, m.conta, m.destino or existente["para"]))
        else:
            plano.linhas.append(Linha(PERGUNTAR, MOVIMENTACAO, m.data, valor, m.descricao, f"#{m.hashes[0]}", m.conta, m.conta, m.destino, nome=f"Transferência para {m.destino}" if m.destino else "Transferência",
                                      hashes=m.hashes, motivo="Saiu para você mesmo, mas não achei a chegada em outro banco. Para onde foi?", aprender=False))
    for m in cre_sem_par:
        tratados.add(id(m))
        valor = abs(m.valor)
        existente = planilha.entrada_de_transferencia(m.conta, valor, m.data) or planilha.movimento(m)
        if existente:
            plano.linhas.append(_linha_conflito(m, existente, MOVIMENTACAO, existente["de"], m.conta))
        elif m.natureza == "pagamento_fatura" and m.conta == CONTAS["inter"] and m.conta not in contas_com_extrato:
            ignorar(m, "Pagamento da fatura: sem o extrato da conta não dá para conferir")
        else:
            motivo = "Pagamento da fatura sem origem nos extratos enviados. De onde saiu?" if m.natureza == "pagamento_fatura" else "Veio de você mesmo, mas não achei a saída em outro banco. De onde veio?"
            plano.linhas.append(Linha(PERGUNTAR, MOVIMENTACAO, m.data, valor, m.descricao, f"#{m.hashes[0]}", m.conta, "", m.conta, nome="Transferência",
                                      hashes=m.hashes, motivo=motivo, aprender=False, credito=True))

    # 3. Compras, gastos e entradas comuns
    regras_efetivas = regras
    for m in normais:
        if id(m) in tratados:
            continue
        chave = chave_de(m.descricao)
        valor = round(abs(m.valor), 2)
        credito = m.valor > 0
        existente = planilha.movimento(m)
        regra, modo, _ = buscar_regra(regras_efetivas, m.valor, chave)
        if existente:
            plano.linhas.append(_linha_conflito(m, existente, existente["tipo"], existente["de"], existente["para"], regra if modo in ("exata", "parcial") else None))
            continue
        sufixo = f" ({m.parcela[0]}/{m.parcela[1]})" if m.parcela else ""
        tipo_padrao = ENTRADA if credito else SAIDA
        if regra is None and credito and valor <= limite_pequenas:
            k = (m.conta, m.data.year, m.data.month)
            nome = pequenas.get("nome", "Carona")
            s = somadas.get(k)
            if s is None:
                somadas[k] = Linha(AUTOMATICO, ENTRADA, m.data, valor, f"{nome}s do mês (Pix até {limite_pequenas:.0f})", chave_de(nome), m.conta, nome=nome,
                                   categoria=pequenas.get("categoria", ""), subcategoria=pequenas.get("subcategoria", ""), hashes=list(m.hashes), credito=True)
                plano.linhas.append(somadas[k])
            else:
                s.valor = round(s.valor + valor, 2)
                s.data = max(s.data, m.data)
                s.hashes += m.hashes
            continue
        if regra is None or modo == "similar":
            linha = Linha(PERGUNTAR, tipo_padrao, m.data, valor, m.descricao, chave, m.conta, nome=bonito(m.descricao) + sufixo, hashes=m.hashes, credito=credito)
            if regra is not None:
                linha.tipo = regra.get("tipo", tipo_padrao)
                linha.categoria = regra.get("categoria", "")
                linha.subcategoria = regra.get("subcategoria", "")
                linha.tipo_saida = regra.get("tipo_saida", "")
                linha.motivo = f"Parecido com \"{regra.get('nome') or chave}\". Confirme."
            plano.linhas.append(linha)
            continue
        tipo = regra.get("tipo", tipo_padrao)
        if tipo in (ENTRADA, SAIDA) and not regra.get("categoria"):
            plano.linhas.append(Linha(PERGUNTAR, tipo, m.data, valor, m.descricao, chave, m.conta, nome=(regra.get("nome") or bonito(m.descricao)) + sufixo, hashes=m.hashes, credito=credito))
            continue
        if tipo == IGNORAR:
            ignorar(m, "Você pediu para ignorar")
            continue
        if tipo == MOVIMENTACAO:
            de, para = (regra.get("de", ""), m.conta) if credito else (m.conta, regra.get("para", ""))
            plano.linhas.append(Linha(AUTOMATICO, MOVIMENTACAO, m.data, valor, m.descricao, chave, m.conta, de, para, nome=(regra.get("nome") or "Transferência") + sufixo, hashes=m.hashes, credito=credito))
            continue
        plano.linhas.append(Linha(AUTOMATICO, tipo, m.data, valor, m.descricao, chave, m.conta, nome=(regra.get("nome") or bonito(m.descricao)) + sufixo,
                                  categoria=regra.get("categoria", ""), subcategoria=regra.get("subcategoria", ""), tipo_saida=regra.get("tipo_saida", ""), hashes=m.hashes, credito=credito))
    plano.linhas.sort(key=lambda l: l.data)
    return plano
