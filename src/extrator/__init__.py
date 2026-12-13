"""extrator-documentos-ia: dados estruturados de NFS-e, boletos e contas com Claude + Pydantic."""

from .erros import (
    ArquivoNaoSuportado,
    ConfiguracaoAusente,
    DocumentoNaoSuportado,
    ErroExtrator,
    ExtracaoInvalida,
)
from .extractor import Documento, Extrator, ResultadoExtracao
from .llm import AnthropicClient, LLMClient
from .schemas import Boleto, ContaConsumo, NotaFiscalServico

__version__ = "0.1.0"

__all__ = [
    "AnthropicClient",
    "ArquivoNaoSuportado",
    "Boleto",
    "ConfiguracaoAusente",
    "ContaConsumo",
    "Documento",
    "DocumentoNaoSuportado",
    "ErroExtrator",
    "ExtracaoInvalida",
    "Extrator",
    "LLMClient",
    "NotaFiscalServico",
    "ResultadoExtracao",
    "__version__",
]
