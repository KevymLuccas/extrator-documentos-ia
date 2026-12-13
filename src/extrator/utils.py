"""Funções utilitárias: validação de CNPJ/CPF, linha digitável, valores e datas.

Tudo aqui é puro (sem I/O) para ser fácil de testar e reutilizar.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

__all__ = [
    "somente_digitos",
    "normalizar_cnpj",
    "cnpj_valido",
    "cpf_valido",
    "formatar_cnpj",
    "formatar_cpf",
    "normalizar_cnpj_cpf",
    "normalizar_linha_digitavel",
    "linha_digitavel_valida",
    "parse_valor",
    "parse_data",
    "parse_referencia_mes",
    "detectar_media_type",
]


def somente_digitos(valor: str) -> str:
    """Remove tudo que não for dígito."""
    return re.sub(r"\D", "", valor or "")


# --------------------------------------------------------------------------- #
# CNPJ (numérico e alfanumérico) e CPF
# --------------------------------------------------------------------------- #

_CNPJ_RE = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_PESOS_CNPJ_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PESOS_CNPJ_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


def normalizar_cnpj(cnpj: str) -> str:
    """Remove pontuação e coloca em maiúsculas (suporta o CNPJ alfanumérico)."""
    return re.sub(r"[^0-9A-Za-z]", "", cnpj or "").upper()


def _dv_cnpj(base: str, pesos: tuple[int, ...]) -> int:
    # No CNPJ alfanumérico cada caractere vale ord(c) - 48 ("0" = 0, "A" = 17...).
    soma = sum((ord(c) - 48) * p for c, p in zip(base, pesos))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def cnpj_valido(cnpj: str) -> bool:
    """Valida os dígitos verificadores de um CNPJ (numérico ou alfanumérico)."""
    c = normalizar_cnpj(cnpj)
    if not _CNPJ_RE.match(c) or c == c[0] * 14:
        return False
    dv1 = _dv_cnpj(c[:12], _PESOS_CNPJ_1)
    dv2 = _dv_cnpj(c[:12] + str(dv1), _PESOS_CNPJ_2)
    return c[12:] == f"{dv1}{dv2}"


def cpf_valido(cpf: str) -> bool:
    """Valida os dígitos verificadores de um CPF."""
    d = somente_digitos(cpf)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for pos in (9, 10):
        soma = sum(int(d[i]) * (pos + 1 - i) for i in range(pos))
        if int(d[pos]) != (soma * 10) % 11 % 10:
            return False
    return True


def formatar_cnpj(cnpj: str) -> str:
    c = normalizar_cnpj(cnpj)
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"


def formatar_cpf(cpf: str) -> str:
    d = somente_digitos(cpf)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def normalizar_cnpj_cpf(valor: str) -> str:
    """Valida e formata um documento que pode ser CNPJ ou CPF.

    Levanta ``ValueError`` se o documento for inválido.
    """
    bruto = normalizar_cnpj(valor)
    if len(bruto) == 11 and bruto.isdigit():
        if not cpf_valido(bruto):
            raise ValueError(f"CPF inválido: {valor!r}")
        return formatar_cpf(bruto)
    if len(bruto) == 14:
        if not cnpj_valido(bruto):
            raise ValueError(f"CNPJ inválido: {valor!r}")
        return formatar_cnpj(bruto)
    raise ValueError(f"Documento deve ser CPF (11) ou CNPJ (14 caracteres): {valor!r}")


# --------------------------------------------------------------------------- #
# Linha digitável (boleto bancário com 47 dígitos e arrecadação com 48)
# --------------------------------------------------------------------------- #


def _modulo10(numero: str) -> int:
    soma = 0
    peso = 2
    for ch in reversed(numero):
        produto = int(ch) * peso
        soma += produto // 10 + produto % 10
        peso = 1 if peso == 2 else 2
    return (10 - soma % 10) % 10


def _modulo11_bancario(numero: str) -> int:
    soma = 0
    peso = 2
    for ch in reversed(numero):
        soma += int(ch) * peso
        peso = 2 if peso == 9 else peso + 1
    dv = 11 - soma % 11
    return 1 if dv in (0, 10, 11) else dv


def _modulo11_arrecadacao(numero: str) -> int:
    soma = 0
    peso = 2
    for ch in reversed(numero):
        soma += int(ch) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    return 0 if resto in (0, 1) else 11 - resto


def normalizar_linha_digitavel(linha: str) -> str:
    """Remove pontos, espaços e hífens, devolvendo só os dígitos."""
    return somente_digitos(linha)


def _bancaria_valida(d: str) -> bool:
    campos = ((d[0:9], d[9]), (d[10:20], d[20]), (d[21:31], d[31]))
    if any(_modulo10(corpo) != int(dv) for corpo, dv in campos):
        return False
    # Reconstrói o código de barras (44 dígitos) e confere o DV geral.
    codigo_sem_dv = d[0:4] + d[33:47] + d[4:9] + d[10:20] + d[21:31]
    return _modulo11_bancario(codigo_sem_dv) == int(d[32])


def _arrecadacao_valida(d: str) -> bool:
    if d[0] != "8" or d[2] not in "6789":
        return False
    calcula = _modulo10 if d[2] in "67" else _modulo11_arrecadacao
    blocos = [d[i : i + 12] for i in range(0, 48, 12)]
    return all(calcula(b[:11]) == int(b[11]) for b in blocos)


def linha_digitavel_valida(linha: str) -> bool:
    """Confere os dígitos verificadores de uma linha digitável.

    * 47 dígitos: boleto bancário (DVs módulo 10 dos campos + DV geral módulo 11);
    * 48 dígitos: guia de arrecadação/convênio (DVs de cada bloco).
    """
    d = normalizar_linha_digitavel(linha)
    if len(d) == 47:
        return _bancaria_valida(d)
    if len(d) == 48:
        return _arrecadacao_valida(d)
    return False


# --------------------------------------------------------------------------- #
# Valores monetários e datas
# --------------------------------------------------------------------------- #

_CENTAVOS = Decimal("0.01")


def parse_valor(valor: object) -> Decimal:
    """Converte números e textos como ``"R$ 1.234,56"`` em ``Decimal`` com 2 casas."""
    if isinstance(valor, bool):
        raise ValueError("Valor monetário não pode ser booleano")
    if isinstance(valor, Decimal):
        numero = valor
    elif isinstance(valor, int):
        numero = Decimal(valor)
    elif isinstance(valor, float):
        numero = Decimal(str(valor))
    elif isinstance(valor, str):
        texto = valor.strip().replace("R$", "").replace(" ", "").replace(" ", "")
        if "," in texto:  # formato brasileiro: 1.234,56
            texto = texto.replace(".", "").replace(",", ".")
        try:
            numero = Decimal(texto)
        except InvalidOperation as exc:
            raise ValueError(f"Valor monetário inválido: {valor!r}") from exc
    else:
        raise ValueError(f"Tipo de valor não suportado: {type(valor).__name__}")
    if not numero.is_finite():
        raise ValueError(f"Valor monetário inválido: {valor!r}")
    return numero.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def parse_data(valor: object) -> object:
    """Aceita ``date``, ``AAAA-MM-DD`` ou ``DD/MM/AAAA``."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        texto = valor.strip()
        for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                return datetime.strptime(texto, formato).date()
            except ValueError:
                continue
        raise ValueError(f"Data inválida (use AAAA-MM-DD ou DD/MM/AAAA): {valor!r}")
    return valor


_MESES = {
    "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
}


def parse_referencia_mes(valor: object) -> str:
    """Normaliza o mês de referência para ``AAAA-MM``.

    Aceita ``AAAA-MM``, ``MM/AAAA`` e ``JAN/2026`` (abreviação em português).
    """
    if not isinstance(valor, str):
        raise ValueError("Mês de referência deve ser texto")
    texto = valor.strip().lower()
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})", texto):
        ano, mes = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"(\d{1,2})/(\d{4})", texto):
        mes, ano = int(m[1]), int(m[2])
    elif (m := re.fullmatch(r"([a-zç]{3})[a-zç]*[/\s-]+(\d{4})", texto)) and m[1] in _MESES:
        mes, ano = _MESES[m[1]], int(m[2])
    else:
        raise ValueError(f"Mês de referência inválido: {valor!r}")
    if not 1 <= mes <= 12:
        raise ValueError(f"Mês fora do intervalo: {valor!r}")
    return f"{ano:04d}-{mes:02d}"


# --------------------------------------------------------------------------- #
# Detecção do tipo de arquivo pelo conteúdo ("magic bytes")
# --------------------------------------------------------------------------- #


def detectar_media_type(dados: bytes) -> str | None:
    """Identifica PDF/PNG/JPEG/GIF/WEBP pelos primeiros bytes. ``None`` se desconhecido."""
    if dados.startswith(b"%PDF-"):
        return "application/pdf"
    if dados.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if dados.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if dados[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    return None
