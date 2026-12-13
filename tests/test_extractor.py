import base64

import pytest

from extrator import Documento, Extrator
from extrator.erros import ArquivoNaoSuportado, DocumentoNaoSuportado, ExtracaoInvalida
from extrator.extractor import NOMES_FERRAMENTAS

from .conftest import PDF_FALSO, PNG_FALSO, FakeClient, resposta_tool_use


@pytest.fixture
def pdf():
    return Documento.de_bytes(PDF_FALSO, nome="nota.pdf")


@pytest.mark.parametrize("tipo,fixture", [("nfse", "dados_nfse"), ("boleto", "dados_boleto"), ("conta", "dados_conta")])
def test_extrai_cada_tipo_com_tool_forcada(request, pdf, tipo, fixture):
    dados = request.getfixturevalue(fixture)
    nome = NOMES_FERRAMENTAS[tipo]
    cliente = FakeClient([resposta_tool_use(nome, dados)])

    resultado = Extrator(cliente).extrair(pdf, tipo=tipo)

    assert resultado.tipo == tipo
    assert resultado.modelo == "modelo-falso"
    assert resultado.para_dict()["arquivo"] == "nota.pdf"
    chamada = cliente.chamadas[0]
    assert chamada["tool_choice"] == {"type": "tool", "name": nome}
    assert chamada["tools"][0]["name"] == nome
    assert chamada["tools"][0]["input_schema"]["type"] == "object"
    bloco = chamada["messages"][0]["content"][0]
    assert bloco["type"] == "document"
    assert bloco["source"]["media_type"] == "application/pdf"
    assert base64.b64decode(bloco["source"]["data"]) == PDF_FALSO


def test_imagem_vira_bloco_image(dados_conta):
    doc = Documento.de_bytes(PNG_FALSO, nome="conta.png")
    cliente = FakeClient([resposta_tool_use(NOMES_FERRAMENTAS["conta"], dados_conta)])
    Extrator(cliente).extrair(doc, tipo="conta")
    bloco = cliente.chamadas[0]["messages"][0]["content"][0]
    assert bloco["type"] == "image"
    assert bloco["source"]["media_type"] == "image/png"


def test_classifica_antes_de_extrair(pdf, dados_boleto):
    cliente = FakeClient(
        [
            resposta_tool_use("classificar_documento", {"tipo": "boleto"}),
            resposta_tool_use(NOMES_FERRAMENTAS["boleto"], dados_boleto),
        ]
    )
    resultado = Extrator(cliente).extrair(pdf)
    assert resultado.tipo == "boleto"
    assert cliente.chamadas[0]["tool_choice"]["name"] == "classificar_documento"
    assert cliente.chamadas[1]["tool_choice"]["name"] == "registrar_boleto"


def test_documento_desconhecido(pdf):
    cliente = FakeClient([resposta_tool_use("classificar_documento", {"tipo": "outro"})])
    with pytest.raises(DocumentoNaoSuportado):
        Extrator(cliente).extrair(pdf)


def test_rodada_de_correcao_reenvia_erros(pdf, dados_nfse):
    invalido = {**dados_nfse, "prestador": {"nome": "Empresa Exemplo LTDA", "cnpj": "11.222.333/0001-80"}}
    nome = NOMES_FERRAMENTAS["nfse"]
    cliente = FakeClient([resposta_tool_use(nome, invalido), resposta_tool_use(nome, dados_nfse, id_="toolu_2")])

    resultado = Extrator(cliente).extrair(pdf, tipo="nfse")

    assert resultado.dados.prestador.cnpj == "11.222.333/0001-81"
    mensagens = cliente.chamadas[1]["messages"]
    assert [m["role"] for m in mensagens] == ["user", "assistant", "user"]
    tool_result = mensagens[2]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["is_error"] is True
    assert "CNPJ inválido" in tool_result["content"]


def test_falha_apos_correcoes(pdf, dados_nfse):
    invalido = {**dados_nfse, "valor_liquido": 99999}
    nome = NOMES_FERRAMENTAS["nfse"]
    cliente = FakeClient([resposta_tool_use(nome, invalido), resposta_tool_use(nome, invalido)])
    with pytest.raises(ExtracaoInvalida) as exc:
        Extrator(cliente).extrair(pdf, tipo="nfse")
    assert exc.value.erros


def test_modelo_sem_tool_use(pdf):
    from types import SimpleNamespace

    cliente = FakeClient([SimpleNamespace(content=[SimpleNamespace(type="text", text="não sei")])])
    with pytest.raises(ExtracaoInvalida):
        Extrator(cliente).extrair(pdf, tipo="boleto")


def test_arquivo_nao_suportado():
    with pytest.raises(ArquivoNaoSuportado):
        Documento.de_bytes(b"conteudo qualquer", nome="planilha.xlsx")
