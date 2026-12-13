from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from extrator.schemas import Boleto, ContaConsumo, NotaFiscalServico

from .conftest import CPF_EXEMPLO, LINHA_ARRECADACAO


def test_nfse_valida_normaliza_campos(dados_nfse):
    nota = NotaFiscalServico.model_validate(dados_nfse)
    assert nota.data_emissao == date(2026, 11, 5)
    assert nota.prestador.cnpj == "11.222.333/0001-81"
    assert nota.tomador.cnpj_cpf == "12.345.678/0001-95"
    assert nota.valor_servicos == Decimal("2500.00")
    assert nota.iss_retido == Decimal("125.00")
    assert nota.valor_liquido == Decimal("2375.00")
    # Dinheiro sai como string no JSON para não perder precisão.
    assert nota.model_dump(mode="json")["valor_liquido"] == "2375.00"


def test_nfse_tomador_pessoa_fisica(dados_nfse):
    dados_nfse["tomador"] = {"nome": "Fulano de Tal", "cnpj_cpf": "52998224725"}
    assert NotaFiscalServico.model_validate(dados_nfse).tomador.cnpj_cpf == CPF_EXEMPLO


@pytest.mark.parametrize(
    "alteracao,campo",
    [
        ({"prestador": {"nome": "X", "cnpj": "11.222.333/0001-80"}}, "prestador"),
        ({"valor_liquido": 9999}, None),  # líquido maior que o bruto
        ({"data_emissao": "32/13/2026"}, "data_emissao"),
        ({"valor_servicos": "-10"}, "valor_servicos"),
    ],
)
def test_nfse_invalida(dados_nfse, alteracao, campo):
    dados_nfse.update(alteracao)
    with pytest.raises(ValidationError) as exc:
        NotaFiscalServico.model_validate(dados_nfse)
    if campo:
        assert exc.value.errors()[0]["loc"][0] == campo


def test_boleto_valido_e_arrecadacao(dados_boleto):
    boleto = Boleto.model_validate(dados_boleto)
    assert boleto.linha_digitavel == "00190000090012345678290123456783112340000150000"
    assert boleto.valor == Decimal("1500.00")
    dados_boleto["linha_digitavel"] = LINHA_ARRECADACAO
    assert len(Boleto.model_validate(dados_boleto).linha_digitavel) == 48


def test_boleto_linha_invalida(dados_boleto):
    dados_boleto["linha_digitavel"] = "00190.00009 00123.456782 90123.456783 1 12340000150001"
    with pytest.raises(ValidationError, match="verificadores"):
        Boleto.model_validate(dados_boleto)


def test_conta_consumo_valida(dados_conta):
    conta = ContaConsumo.model_validate(dados_conta)
    assert conta.referencia_mes == "2026-11"
    assert conta.valor_total == Decimal("318.47")
    assert conta.consumo.unidade == "kWh"


def test_conta_tipo_fora_do_enum(dados_conta):
    dados_conta["tipo"] = "streaming"
    with pytest.raises(ValidationError):
        ContaConsumo.model_validate(dados_conta)


def test_json_schema_pronto_para_tool_use():
    schema = Boleto.model_json_schema()
    assert schema["type"] == "object"
    assert {"beneficiario", "linha_digitavel", "vencimento", "valor"} <= set(schema["required"])
    assert schema["properties"]["valor"]["type"] == "number"
    assert ContaConsumo.model_json_schema()["properties"]["tipo"]["enum"] == ["energia", "agua", "gas", "telecom", "outro"]
