"""Retentativas e AnthropicClient com um SDK falso (sem rede)."""

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from extrator.erros import ConfiguracaoAusente
from extrator.llm import MODELO_PADRAO, AnthropicClient, LLMClient, com_retentativas, erro_transitorio

_REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _status(cls, codigo):
    return cls("erro simulado", response=httpx.Response(codigo, request=_REQ), body=None)


class SDKFalso:
    """Imita ``anthropic.Anthropic`` só no que usamos: ``messages.create``."""

    def __init__(self, efeitos):
        self.efeitos = list(efeitos)
        self.kwargs = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.kwargs.append(kwargs)
        efeito = self.efeitos.pop(0)
        if isinstance(efeito, BaseException):
            raise efeito
        return efeito


def test_classificacao_de_erros_transitorios():
    assert erro_transitorio(_status(anthropic.RateLimitError, 429))
    assert erro_transitorio(_status(anthropic.InternalServerError, 500))
    assert erro_transitorio(_status(anthropic.APIStatusError, 529))
    assert erro_transitorio(anthropic.APIConnectionError(request=_REQ))
    assert not erro_transitorio(_status(anthropic.BadRequestError, 400))
    assert not erro_transitorio(_status(anthropic.AuthenticationError, 401))
    assert not erro_transitorio(ValueError("x"))


def test_retenta_com_backoff_e_depois_sucede():
    esperas = []
    sdk = SDKFalso([_status(anthropic.RateLimitError, 429), anthropic.APIConnectionError(request=_REQ), "ok"])
    cliente = AnthropicClient(sdk=sdk, dormir=esperas.append, espera_base=0.5)

    assert cliente.create_message(system="s", messages=[], tools=[], tool_choice={}, max_tokens=10) == "ok"
    assert esperas == [0.5, 1.0]
    assert len(sdk.kwargs) == 3


def test_desiste_apos_tres_tentativas():
    esperas = []
    erros = [_status(anthropic.InternalServerError, 503) for _ in range(3)]
    sdk = SDKFalso(erros)
    cliente = AnthropicClient(sdk=sdk, dormir=esperas.append)
    with pytest.raises(anthropic.InternalServerError):
        cliente.create_message(system="s", messages=[], tools=[], tool_choice={}, max_tokens=10)
    assert len(sdk.kwargs) == 3
    assert esperas == [1.0, 2.0]


def test_nao_retenta_erro_do_cliente():
    chamadas = []

    def falha():
        chamadas.append(1)
        raise _status(anthropic.BadRequestError, 400)

    with pytest.raises(anthropic.BadRequestError):
        com_retentativas(falha, dormir=lambda _: None)
    assert len(chamadas) == 1


def test_modelo_padrao_e_override_por_env(monkeypatch):
    sdk = SDKFalso(["ok"])
    cliente = AnthropicClient(sdk=sdk)
    assert cliente.model == MODELO_PADRAO == "claude-sonnet-5-5"
    assert isinstance(cliente, LLMClient)
    cliente.create_message(system="s", messages=[], tools=[], tool_choice={}, max_tokens=10)
    assert sdk.kwargs[0]["model"] == "claude-sonnet-5-5"

    monkeypatch.setenv("ANTHROPIC_MODEL", "outro-modelo")
    assert AnthropicClient(sdk=SDKFalso([])).model == "outro-modelo"


def test_sem_chave_levanta_erro_de_configuracao():
    with pytest.raises(ConfiguracaoAusente):
        AnthropicClient()
