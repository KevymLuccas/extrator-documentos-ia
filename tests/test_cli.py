import csv
import json

from extrator.cli import main
from extrator.extractor import NOMES_FERRAMENTAS

from .conftest import PDF_FALSO, PNG_FALSO, FakeClient, resposta_tool_use


def test_cli_arquivo_unico_com_saida(tmp_path, capsys, dados_boleto):
    arquivo = tmp_path / "boleto.pdf"
    arquivo.write_bytes(PDF_FALSO)
    saida = tmp_path / "resultado.json"
    fake = FakeClient([resposta_tool_use(NOMES_FERRAMENTAS["boleto"], dados_boleto)])

    codigo = main([str(arquivo), "--tipo", "boleto", "--saida", str(saida)], fabrica_cliente=lambda: fake)

    assert codigo == 0
    impresso = json.loads(capsys.readouterr().out)
    assert impresso["tipo"] == "boleto"
    assert impresso["dados"]["valor"] == "1500.00"
    assert json.loads(saida.read_text(encoding="utf-8")) == impresso


def test_cli_pasta_gera_csv(tmp_path, dados_nfse, dados_conta):
    (tmp_path / "a_nota.pdf").write_bytes(PDF_FALSO)
    (tmp_path / "b_conta.png").write_bytes(PNG_FALSO)
    (tmp_path / "c_ruim.pdf").write_bytes(PDF_FALSO)
    (tmp_path / "ignorado.txt").write_text("não é documento", encoding="utf-8")
    fake = FakeClient(
        [
            resposta_tool_use("classificar_documento", {"tipo": "nfse"}),
            resposta_tool_use(NOMES_FERRAMENTAS["nfse"], dados_nfse),
            resposta_tool_use("classificar_documento", {"tipo": "conta"}),
            resposta_tool_use(NOMES_FERRAMENTAS["conta"], dados_conta),
            resposta_tool_use("classificar_documento", {"tipo": "outro"}),
        ]
    )
    resumo = tmp_path / "resumo.csv"

    codigo = main([str(tmp_path), "--saida", str(resumo)], fabrica_cliente=lambda: fake)

    assert codigo == 1  # um arquivo falhou
    with resumo.open(encoding="utf-8-sig", newline="") as fh:
        linhas = list(csv.DictReader(fh, delimiter=";"))
    assert [l["arquivo"] for l in linhas] == ["a_nota.pdf", "b_conta.png", "c_ruim.pdf"]
    assert linhas[0]["status"] == "ok" and linhas[0]["valor"] == "2375.00"
    assert linhas[1]["tipo"] == "conta" and linhas[1]["identificador"] == "2026-11"
    assert linhas[2]["status"] == "erro" and "outro" in linhas[2]["erro"]


def test_cli_caminho_inexistente(tmp_path, capsys):
    codigo = main([str(tmp_path / "nao_existe.pdf")], fabrica_cliente=lambda: FakeClient([]))
    assert codigo == 2
    assert "não encontrado" in capsys.readouterr().err


def test_cli_sem_chave_mostra_erro_amigavel(tmp_path, capsys):
    arquivo = tmp_path / "nota.pdf"
    arquivo.write_bytes(PDF_FALSO)
    codigo = main([str(arquivo), "--tipo", "nfse"])  # usa AnthropicClient real -> sem chave
    assert codigo == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
