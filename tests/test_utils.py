from datetime import date
from decimal import Decimal

import pytest

from extrator.utils import (
    cnpj_valido,
    cpf_valido,
    detectar_media_type,
    linha_digitavel_valida,
    normalizar_cnpj_cpf,
    normalizar_linha_digitavel,
    parse_data,
    parse_referencia_mes,
    parse_valor,
)

from .conftest import LINHA_ARRECADACAO, LINHA_BANCARIA, PDF_FALSO, PNG_FALSO


@pytest.mark.parametrize("cnpj", ["11.222.333/0001-81", "12345678000195", "12.ABC.345/01DE-35", "12abc34501de35"])
def test_cnpj_valido(cnpj):
    assert cnpj_valido(cnpj)


@pytest.mark.parametrize(
    "cnpj",
    ["11.222.333/0001-82", "11111111111111", "1234567800019", "", "12.ABC.345/01DE-36", "12ABC34501DEAB"],
)
def test_cnpj_invalido(cnpj):
    assert not cnpj_valido(cnpj)


@pytest.mark.parametrize("cpf,esperado", [("529.982.247-25", True), ("52998224724", False), ("000.000.000-00", False), ("123", False)])
def test_cpf(cpf, esperado):
    assert cpf_valido(cpf) is esperado


def test_normalizar_cnpj_cpf_formata_e_rejeita():
    assert normalizar_cnpj_cpf("11222333000181") == "11.222.333/0001-81"
    assert normalizar_cnpj_cpf("52998224725") == "529.982.247-25"
    with pytest.raises(ValueError):
        normalizar_cnpj_cpf("529.982.247-26")
    with pytest.raises(ValueError):
        normalizar_cnpj_cpf("12345")


def test_linha_digitavel_bancaria_e_arrecadacao():
    assert normalizar_linha_digitavel(LINHA_BANCARIA) == "00190000090012345678290123456783112340000150000"
    assert linha_digitavel_valida(LINHA_BANCARIA)
    assert linha_digitavel_valida(LINHA_ARRECADACAO)


def test_linha_digitavel_com_digito_trocado_e_invalida():
    digitos = normalizar_linha_digitavel(LINHA_BANCARIA)
    adulterada = digitos[:-1] + str((int(digitos[-1]) + 1) % 10)  # muda o valor -> DV geral falha
    assert not linha_digitavel_valida(adulterada)
    assert not linha_digitavel_valida("123")


@pytest.mark.parametrize(
    "entrada,esperado",
    [("R$ 1.234,56", "1234.56"), ("1234.5", "1234.50"), (99, "99.00"), (10.005, "10.01"), ("0,1", "0.10")],
)
def test_parse_valor(entrada, esperado):
    assert parse_valor(entrada) == Decimal(esperado)


def test_parse_valor_invalido():
    with pytest.raises(ValueError):
        parse_valor("dez reais")
    with pytest.raises(ValueError):
        parse_valor(True)


def test_parse_data_e_referencia():
    assert parse_data("05/11/2026") == date(2026, 11, 5)
    assert parse_data("2026-11-05") == date(2026, 11, 5)
    with pytest.raises(ValueError):
        parse_data("31/02/2026")
    assert parse_referencia_mes("11/2026") == "2026-11"
    assert parse_referencia_mes("NOV/2026") == "2026-11"
    assert parse_referencia_mes("2026-3") == "2026-03"
    with pytest.raises(ValueError):
        parse_referencia_mes("13/2026")


def test_detectar_media_type():
    assert detectar_media_type(PDF_FALSO) == "application/pdf"
    assert detectar_media_type(PNG_FALSO) == "image/png"
    assert detectar_media_type(b"\xff\xd8\xff\xe0") == "image/jpeg"
    assert detectar_media_type(b"texto qualquer") is None
