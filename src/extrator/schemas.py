"""Modelos Pydantic dos documentos suportados.

Os mesmos modelos servem para duas coisas:

1. gerar o ``input_schema`` das ferramentas (tool use) enviadas ao Claude;
2. validar o JSON devolvido pelo modelo antes de entregá-lo ao usuário.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, WithJsonSchema, model_validator

from .utils import (
    cnpj_valido,
    formatar_cnpj,
    linha_digitavel_valida,
    normalizar_cnpj_cpf,
    normalizar_linha_digitavel,
    parse_data,
    parse_referencia_mes,
    parse_valor,
)

# --------------------------------------------------------------------------- #
# Tipos reutilizáveis
# --------------------------------------------------------------------------- #


def _validar_cnpj(valor: str) -> str:
    if not cnpj_valido(valor):
        raise ValueError(f"CNPJ inválido: {valor!r}")
    return formatar_cnpj(valor)


def _validar_linha(valor: str) -> str:
    digitos = normalizar_linha_digitavel(valor)
    if len(digitos) not in (47, 48):
        raise ValueError("Linha digitável deve ter 47 (bancário) ou 48 (arrecadação) dígitos")
    if not linha_digitavel_valida(digitos):
        raise ValueError("Dígitos verificadores da linha digitável não conferem")
    return digitos


Dinheiro = Annotated[
    Decimal,
    BeforeValidator(parse_valor),
    Field(ge=0),
    WithJsonSchema({"type": "number", "minimum": 0, "description": "Valor em reais (ex.: 1234.56)"}),
]
"""Valor monetário em reais: aceita ``1234.56`` ou ``"R$ 1.234,56"``; guarda como Decimal com 2 casas."""

Data = Annotated[
    date,
    BeforeValidator(parse_data),
    WithJsonSchema({"type": "string", "format": "date", "description": "Data no formato AAAA-MM-DD"}),
]

CNPJ = Annotated[
    str,
    AfterValidator(_validar_cnpj),
    WithJsonSchema({"type": "string", "description": "CNPJ (com ou sem pontuação)"}),
]

CNPJouCPF = Annotated[
    str,
    AfterValidator(normalizar_cnpj_cpf),
    WithJsonSchema({"type": "string", "description": "CNPJ ou CPF (com ou sem pontuação)"}),
]

LinhaDigitavel = Annotated[
    str,
    AfterValidator(_validar_linha),
    WithJsonSchema({"type": "string", "description": "Linha digitável completa (47 ou 48 dígitos)"}),
]

TextoNaoVazio = Annotated[str, Field(min_length=1)]


class _Base(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    def resumo(self) -> dict[str, Any]:  # pragma: no cover - sobrescrito
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# Nota Fiscal de Serviço (NFS-e)
# --------------------------------------------------------------------------- #


class Prestador(_Base):
    nome: TextoNaoVazio = Field(description="Razão social do prestador do serviço")
    cnpj: CNPJ


class Tomador(_Base):
    nome: TextoNaoVazio = Field(description="Nome ou razão social do tomador do serviço")
    cnpj_cpf: CNPJouCPF | None = Field(default=None, description="CNPJ ou CPF do tomador, se presente")


class NotaFiscalServico(_Base):
    """Nota Fiscal de Serviço Eletrônica (NFS-e)."""

    numero: TextoNaoVazio = Field(description="Número da nota")
    data_emissao: Data
    prestador: Prestador
    tomador: Tomador
    descricao_servico: TextoNaoVazio = Field(description="Discriminação do serviço prestado")
    valor_servicos: Dinheiro = Field(description="Valor total dos serviços")
    iss_retido: Dinheiro = Field(default=Decimal("0.00"), description="Valor do ISS retido na fonte (0 se não houver)")
    valor_liquido: Dinheiro = Field(description="Valor líquido da nota")

    @model_validator(mode="after")
    def _conferir_valores(self) -> NotaFiscalServico:
        if self.valor_liquido > self.valor_servicos:
            raise ValueError("valor_liquido não pode ser maior que valor_servicos")
        if self.iss_retido > self.valor_servicos:
            raise ValueError("iss_retido não pode ser maior que valor_servicos")
        return self

    def resumo(self) -> dict[str, Any]:
        return {
            "valor": self.valor_liquido,
            "data": self.data_emissao.isoformat(),
            "emitente": self.prestador.nome,
            "identificador": self.numero,
        }


# --------------------------------------------------------------------------- #
# Boleto
# --------------------------------------------------------------------------- #


class Boleto(_Base):
    """Boleto bancário ou guia de arrecadação."""

    beneficiario: TextoNaoVazio = Field(description="Nome do beneficiário (quem recebe)")
    cnpj_beneficiario: CNPJouCPF
    linha_digitavel: LinhaDigitavel
    vencimento: Data
    valor: Dinheiro = Field(description="Valor do documento")
    pagador: str | None = Field(default=None, description="Nome do pagador, se presente")

    def resumo(self) -> dict[str, Any]:
        return {
            "valor": self.valor,
            "data": self.vencimento.isoformat(),
            "emitente": self.beneficiario,
            "identificador": self.linha_digitavel,
        }


# --------------------------------------------------------------------------- #
# Conta de consumo (energia, água, gás, telecom...)
# --------------------------------------------------------------------------- #


class Consumo(_Base):
    quantidade: Annotated[
        Decimal,
        Field(ge=0),
        WithJsonSchema({"type": "number", "minimum": 0}),
    ] = Field(description="Quantidade consumida no período")
    unidade: TextoNaoVazio = Field(description="Unidade de medida (kWh, m³, GB...)")


class ContaConsumo(_Base):
    """Conta/fatura de consumo."""

    fornecedor: TextoNaoVazio = Field(description="Empresa fornecedora do serviço")
    tipo: Literal["energia", "agua", "gas", "telecom", "outro"] = Field(description="Categoria da conta")
    referencia_mes: Annotated[
        str,
        BeforeValidator(parse_referencia_mes),
        WithJsonSchema({"type": "string", "description": "Mês de referência no formato AAAA-MM"}),
    ]
    vencimento: Data
    valor_total: Dinheiro = Field(description="Valor total a pagar")
    consumo: Consumo | None = Field(default=None, description="Consumo medido, se informado")

    def resumo(self) -> dict[str, Any]:
        return {
            "valor": self.valor_total,
            "data": self.vencimento.isoformat(),
            "emitente": self.fornecedor,
            "identificador": self.referencia_mes,
        }


TipoDocumento = Literal["nfse", "boleto", "conta"]

MODELOS: dict[str, type[_Base]] = {
    "nfse": NotaFiscalServico,
    "boleto": Boleto,
    "conta": ContaConsumo,
}
