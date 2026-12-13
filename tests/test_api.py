import pytest
from fastapi.testclient import TestClient

from extrator import Extrator
from extrator.api import TAMANHO_MAXIMO, app, get_extrator
from extrator.extractor import NOMES_FERRAMENTAS

from .conftest import PDF_FALSO, PNG_FALSO, FakeClient, resposta_tool_use


@pytest.fixture
def cliente_api():
    """Devolve (TestClient, função para configurar o FakeClient)."""
    estado = {}

    def configurar(respostas):
        estado["fake"] = FakeClient(respostas)
        return estado["fake"]

    app.dependency_overrides[get_extrator] = lambda: Extrator(estado["fake"])
    with TestClient(app) as tc:
        yield tc, configurar
    app.dependency_overrides.clear()


def test_saude(cliente_api):
    tc, _ = cliente_api
    resp = tc.get("/saude")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_extrair_com_tipo(cliente_api, dados_nfse):
    tc, configurar = cliente_api
    fake = configurar([resposta_tool_use(NOMES_FERRAMENTAS["nfse"], dados_nfse)])
    resp = tc.post(
        "/extrair",
        files={"arquivo": ("nota.pdf", PDF_FALSO, "application/pdf")},
        data={"tipo": "nfse"},
    )
    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    assert corpo["tipo"] == "nfse"
    assert corpo["dados"]["prestador"]["cnpj"] == "11.222.333/0001-81"
    assert corpo["dados"]["valor_liquido"] == "2375.00"
    assert len(fake.chamadas) == 1


def test_extrair_classificando_imagem(cliente_api, dados_conta):
    tc, configurar = cliente_api
    configurar(
        [
            resposta_tool_use("classificar_documento", {"tipo": "conta"}),
            resposta_tool_use(NOMES_FERRAMENTAS["conta"], dados_conta),
        ]
    )
    resp = tc.post("/extrair", files={"arquivo": ("conta.png", PNG_FALSO, "image/png")})
    assert resp.status_code == 200, resp.text
    assert resp.json()["dados"]["referencia_mes"] == "2026-11"


def test_rejeita_content_type(cliente_api):
    tc, configurar = cliente_api
    configurar([])
    resp = tc.post("/extrair", files={"arquivo": ("a.txt", b"oi", "text/plain")})
    assert resp.status_code == 415


def test_rejeita_conteudo_que_nao_bate_com_tipo(cliente_api):
    tc, configurar = cliente_api
    configurar([])
    resp = tc.post("/extrair", files={"arquivo": ("falso.pdf", b"nao sou pdf", "application/pdf")})
    assert resp.status_code == 415


def test_rejeita_arquivo_grande(cliente_api):
    tc, configurar = cliente_api
    configurar([])
    grande = PDF_FALSO + b"0" * TAMANHO_MAXIMO
    resp = tc.post("/extrair", files={"arquivo": ("grande.pdf", grande, "application/pdf")})
    assert resp.status_code == 413


def test_tipo_invalido(cliente_api):
    tc, configurar = cliente_api
    configurar([])
    resp = tc.post(
        "/extrair",
        files={"arquivo": ("nota.pdf", PDF_FALSO, "application/pdf")},
        data={"tipo": "recibo"},
    )
    assert resp.status_code == 422


def test_extracao_invalida_retorna_422(cliente_api, dados_boleto):
    tc, configurar = cliente_api
    ruim = {**dados_boleto, "cnpj_beneficiario": "00.000.000/0000-00"}
    configurar([resposta_tool_use(NOMES_FERRAMENTAS["boleto"], ruim)] * 2)
    resp = tc.post(
        "/extrair",
        files={"arquivo": ("boleto.pdf", PDF_FALSO, "application/pdf")},
        data={"tipo": "boleto"},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["erros"]


def test_sem_chave_retorna_503():
    get_extrator.cache_clear()
    with TestClient(app) as tc:
        resp = tc.post("/extrair", files={"arquivo": ("nota.pdf", PDF_FALSO, "application/pdf")})
    assert resp.status_code == 503
    assert "ANTHROPIC_API_KEY" in resp.json()["detail"]
