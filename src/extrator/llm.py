"""Camada de acesso ao LLM.

``LLMClient`` é um protocolo mínimo: qualquer objeto com ``create_message`` que
devolva algo com ``.content`` (lista de blocos com ``type``, ``name``, ``input``,
``id``) serve. Em produção usamos ``AnthropicClient``; nos testes, um cliente
falso que devolve respostas prontas, sem rede.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from typing import Any, Protocol, TypeVar, runtime_checkable

import anthropic

from .erros import ConfiguracaoAusente

log = logging.getLogger(__name__)

MODELO_PADRAO = "claude-sonnet-5-5"
TENTATIVAS_PADRAO = 3

T = TypeVar("T")


@runtime_checkable
class LLMClient(Protocol):
    """Contrato mínimo de um cliente de LLM com suporte a tool use."""

    model: str

    def create_message(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_choice: dict[str, Any],
        max_tokens: int,
    ) -> Any: ...


def erro_transitorio(exc: BaseException) -> bool:
    """Erros que valem nova tentativa: 429, 5xx/529 e falhas de conexão/timeout."""
    if isinstance(exc, (anthropic.RateLimitError, anthropic.APIConnectionError)):
        return True
    if isinstance(exc, anthropic.APIStatusError):
        return exc.status_code >= 500
    return False


def com_retentativas(
    funcao: Callable[[], T],
    *,
    tentativas: int = TENTATIVAS_PADRAO,
    espera_base: float = 1.0,
    dormir: Callable[[float], None] = time.sleep,
) -> T:
    """Executa ``funcao`` com até ``tentativas`` chamadas e backoff exponencial (1s, 2s, 4s...)."""
    for tentativa in range(1, tentativas + 1):
        try:
            return funcao()
        except Exception as exc:
            if not erro_transitorio(exc) or tentativa >= tentativas:
                raise
            espera = espera_base * 2 ** (tentativa - 1)
            log.warning(
                "Erro transitório (%s), tentativa %d/%d; nova tentativa em %.1fs",
                type(exc).__name__, tentativa, tentativas, espera,
            )
            dormir(espera)
    raise RuntimeError("inalcançável")  # pragma: no cover


class AnthropicClient:
    """Implementação de ``LLMClient`` usando o SDK oficial ``anthropic`` (Messages API)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        tentativas: int = TENTATIVAS_PADRAO,
        espera_base: float = 1.0,
        sdk: Any | None = None,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        if sdk is None:
            chave = api_key or os.environ.get("ANTHROPIC_API_KEY")
            if not chave:
                raise ConfiguracaoAusente(
                    "Variável ANTHROPIC_API_KEY não definida. Copie .env.example para .env e preencha."
                )
            # As retentativas ficam por nossa conta (com_retentativas), então desligamos as do SDK.
            sdk = anthropic.Anthropic(api_key=chave, max_retries=0)
        self._sdk = sdk
        self.model = model or os.environ.get("ANTHROPIC_MODEL") or MODELO_PADRAO
        self._tentativas = tentativas
        self._espera_base = espera_base
        self._dormir = dormir

    def create_message(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_choice: dict[str, Any],
        max_tokens: int,
    ) -> Any:
        return com_retentativas(
            lambda: self._sdk.messages.create(
                model=self.model,
                system=system,
                messages=messages,
                tools=tools,
                tool_choice=tool_choice,
                max_tokens=max_tokens,
            ),
            tentativas=self._tentativas,
            espera_base=self._espera_base,
            dormir=self._dormir,
        )
