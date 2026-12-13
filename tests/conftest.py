"""Fixtures compartilhadas. Nenhum teste acessa a rede: o LLM é sempre um FakeClient."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

import pytest

# Dados 100% fictícios (CNPJs/CPF com dígitos verificadores válidos, gerados para teste).
CNPJ_PRESTADOR = "11.222.333/0001-81"
CNPJ_TOMADOR = "12345678000195"
CPF_EXEMPLO = "529.982.247-25"
LINHA_BANCARIA = "00190.00009 00123.456782 90123.456783 1 12340000150000"
LINHA_ARRECADACAO = "826300000013 234500012021 612150000000 009900000002"

PDF_FALSO = b"%PDF-1.4\n% documento ficticio para testes\n%%EOF\n"
PNG_FALSO = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def dados_nfse() -> dict[str, Any]:
    return {
        "numero": "2026000123",
        "data_emissao": "05/11/2026",
        "prestador": {"nome": "Empresa Exemplo LTDA", "cnpj": CNPJ_PRESTADOR},
        "tomador": {"nome": "Cliente Fictício S.A.", "cnpj_cpf": CNPJ_TOMADOR},
        "descricao_servico": "Desenvolvimento de software sob demanda",
        "valor_servicos": "R$ 2.500,00",
        "iss_retido": 125,
        "valor_liquido": 2375.0,
    }


@pytest.fixture
def dados_boleto() -> dict[str, Any]:
    return {
        "beneficiario": "Empresa Exemplo LTDA",
        "cnpj_beneficiario": CNPJ_PRESTADOR,
        "linha_digitavel": LINHA_BANCARIA,
        "vencimento": "2026-12-20",
        "valor": 1500.00,
        "pagador": "Fulano de Tal",
    }


@pytest.fixture
def dados_conta() -> dict[str, Any]:
    return {
        "fornecedor": "Energia Exemplo S.A.",
        "tipo": "energia",
        "referencia_mes": "11/2026",
        "vencimento": "2026-12-10",
        "valor_total": "318,47",
        "consumo": {"quantidade": 412, "unidade": "kWh"},
    }


def resposta_tool_use(nome: str, entrada: dict[str, Any], id_: str = "toolu_fake_01") -> SimpleNamespace:
    """Imita o objeto Message do SDK com um único bloco tool_use."""
    bloco = SimpleNamespace(type="tool_use", id=id_, name=nome, input=copy.deepcopy(entrada))
    return SimpleNamespace(content=[bloco], stop_reason="tool_use")


class FakeClient:
    """Implementa o protocolo LLMClient devolvendo respostas pré-definidas, em ordem."""

    model = "modelo-falso"

    def __init__(self, respostas: list[Any]) -> None:
        self._respostas = list(respostas)
        self.chamadas: list[dict[str, Any]] = []

    def create_message(self, **kwargs: Any) -> Any:
        self.chamadas.append(kwargs)
        if not self._respostas:
            raise AssertionError("FakeClient recebeu mais chamadas do que o esperado")
        resposta = self._respostas.pop(0)
        if isinstance(resposta, BaseException):
            raise resposta
        return resposta


@pytest.fixture(autouse=True)
def _sem_chave_real(monkeypatch: pytest.MonkeyPatch) -> None:
    """Garante que nenhum teste use uma chave real que exista no ambiente."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
