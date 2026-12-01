"""Regras de negócio puras: constantes, conversão de valores, datas e a transação."""
from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
         "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
MESES_CURTOS = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
_MESES_INGLES = ["january", "february", "march", "april", "may", "june", "july",
                 "august", "september", "october", "november", "december"]

# Colunas da planilha: mesmos nomes e ordem de sempre, para manter o Excel compatível.
COLUNAS = ["Nome", "Valor", "Tipo de Transacao", "Dia", "Mês", "Ano", "Categoria",
           "Tipo de Saída", "Saída de", "Entrada em", "Subcategoria"]

ENTRADA = "Entrada"
SAIDA = "Saida"
MOVIMENTACAO = "Movimentação"
TIPOS_SAIDA = ["Essencial", "Não essencial", "Investimento"]


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in decomposto if not unicodedata.combining(c)).casefold().strip()


def parse_valor(texto) -> float:
    """Converte texto em número aceitando formatos brasileiros e internacionais.

    "1.234,56", "1,234.56", "12.50", "12,5", "R$ 10" e "1.234" (milhar) são válidos.
    Texto que não seja um número gera ``ValueError``: nunca vira zero em silêncio.
    """
    if isinstance(texto, (int, float)) and not isinstance(texto, bool):
        if texto != texto:  # NaN
            raise ValueError("Valor inválido.")
        return round(float(texto), 2)
    t = re.sub(r"\s", "", str(texto).replace("R$", ""))
    if not t:
        raise ValueError("Informe um valor.")
    negativo = t[0] in "-−"
    if negativo:
        t = t[1:]
    if not re.fullmatch(r"[\d.,]*\d[\d.,]*", t):
        raise ValueError("Use apenas números, como 1.234,56.")
    tem_ponto, tem_virgula = "." in t, "," in t
    if tem_ponto and tem_virgula:
        decimal = "," if t.rfind(",") > t.rfind(".") else "."
        milhar = "." if decimal == "," else ","
        t = t.replace(milhar, "").replace(decimal, ".")
    elif tem_virgula:
        t = t.replace(",", "") if t.count(",") > 1 else t.replace(",", ".")
    elif tem_ponto:
        inteiro, _, fracao = t.rpartition(".")
        eh_milhar = t.count(".") > 1 or (len(fracao) == 3 and 1 <= len(inteiro) <= 3 and inteiro != "0")
        if eh_milhar:
            t = t.replace(".", "")
    try:
        valor = float(t)
    except ValueError:
        raise ValueError("Não entendi este valor. Exemplo: 1.234,56.") from None
    return round(-valor if negativo else valor, 2)


def formatar_numero(valor: float) -> str:
    return f"{abs(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_brl(valor: float, sinal: bool = False) -> str:
    prefixo = "−" if valor < -0.004 else ("+" if sinal and valor > 0.004 else "")
    return f"{prefixo}R$ {formatar_numero(valor)}"


def formatar_compacto(valor: float) -> str:
    """Rótulos curtos para eixos e células: 950, 1.200, 12,5 mil."""
    sinal = "−" if valor < 0 else ""
    v = abs(valor)
    if v >= 1_000_000:
        return f"{sinal}{v / 1_000_000:.1f} mi".replace(".", ",")
    if v >= 10_000:
        return f"{sinal}{v / 1000:.1f} mil".replace(".", ",").replace(",0 ", " ")
    return f"{sinal}{v:,.0f}".replace(",", ".")


def formatar_pct(valor: float, casas: int = 0, sinal: bool = False) -> str:
    texto = f"{abs(valor):.{casas}f}".replace(".", ",")
    prefixo = "−" if valor < 0 else ("+" if sinal and valor > 0 else "")
    return f"{prefixo}{texto}%"


def normalizar_mes(valor) -> str:
    """Retorna o mês em português ("feb", "2", "marco" → nome oficial).

    Um texto desconhecido volta como veio: o dado do usuário nunca é descartado.
    """
    if valor is None:
        return ""
    bruto = str(valor).strip()
    if bruto.endswith(".0"):
        bruto = bruto[:-2]
    chave = sem_acento(bruto)
    if not chave:
        return ""
    if chave.isdigit():
        return MESES[int(chave) - 1] if 1 <= int(chave) <= 12 else bruto
    for i, mes in enumerate(MESES):
        nome = sem_acento(mes)
        if chave == nome or chave == _MESES_INGLES[i] or (len(chave) >= 3 and chave[:3] in (nome[:3], _MESES_INGLES[i][:3])):
            return mes
    return bruto


def numero_mes(nome) -> int:
    """1-12, ou 0 quando o mês não é reconhecido."""
    normalizado = normalizar_mes(nome)
    return MESES.index(normalizado) + 1 if normalizado in MESES else 0


def data_segura(ano: int, mes: int, dia: int) -> date | None:
    """Monta a data ajustando o dia ao tamanho do mês (31/02 → 28/02)."""
    if not (1 <= mes <= 12 and 1 <= ano <= 9999):
        return None
    return date(ano, mes, max(1, min(dia, calendar.monthrange(ano, mes)[1])))


def somar_meses(ano: int, mes: int, delta: int) -> tuple[int, int]:
    total = ano * 12 + (mes - 1) + delta
    return total // 12, total % 12 + 1


def rotulo_periodo(ano: int, mes: int) -> str:
    return f"{MESES[mes - 1]} {ano}"


def nome_equivalente(nome: str, existentes) -> str:
    """Reaproveita a grafia já cadastrada ("picpay" vira "Picpay"), sem mudar novos nomes."""
    nome = str(nome).strip()
    chave = nome.casefold()
    for existente in existentes:
        if str(existente).casefold() == chave:
            return str(existente)
    return nome


@dataclass
class Transacao:
    nome: str
    valor: float
    tipo: str
    data: date
    categoria: str = ""
    tipo_saida: str = ""
    saida_de: str = ""
    entrada_em: str = ""
    subcategoria: str = ""

    def validar(self) -> dict[str, str]:
        """Retorna {campo: mensagem}; vazio quando a transação é válida."""
        erros: dict[str, str] = {}
        if not str(self.nome).strip():
            erros["nome"] = "Descreva a transação."
        if not self.valor or self.valor <= 0:
            erros["valor"] = "O valor precisa ser maior que zero."
        if self.tipo == ENTRADA:
            if not self.entrada_em.strip():
                erros["entrada_em"] = "Informe a conta."
            if not self.categoria.strip():
                erros["categoria"] = "Informe a categoria."
        elif self.tipo == SAIDA:
            if not self.saida_de.strip():
                erros["saida_de"] = "Informe a conta."
            if not self.categoria.strip():
                erros["categoria"] = "Informe a categoria."
        elif self.tipo == MOVIMENTACAO:
            if not self.saida_de.strip():
                erros["saida_de"] = "Informe a conta de origem."
            if not self.entrada_em.strip():
                erros["entrada_em"] = "Informe a conta de destino."
            if self.saida_de.strip() and self.saida_de.strip().casefold() == self.entrada_em.strip().casefold():
                erros["entrada_em"] = "Origem e destino precisam ser diferentes."
        else:
            erros["tipo"] = "Tipo de transação desconhecido."
        return erros

    def para_linha(self) -> dict:
        return {
            "Nome": self.nome.strip(),
            "Valor": round(float(self.valor), 2),
            "Tipo de Transacao": self.tipo,
            "Dia": self.data.day,
            "Mês": MESES[self.data.month - 1],
            "Ano": self.data.year,
            "Categoria": self.categoria.strip() if self.tipo != MOVIMENTACAO else "",
            "Tipo de Saída": self.tipo_saida if self.tipo == SAIDA else "",
            "Saída de": self.saida_de.strip() if self.tipo != ENTRADA else "",
            "Entrada em": self.entrada_em.strip() if self.tipo != SAIDA else "",
            "Subcategoria": self.subcategoria.strip() if self.tipo != MOVIMENTACAO else "",
        }
