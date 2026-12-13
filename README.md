# extrator-documentos-ia

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/) ![Testes](https://img.shields.io/badge/testes-65%20passando-2ea44f) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

Python 3.11+ · Claude (Anthropic) · Pydantic v2 · FastAPI · Licença MIT

Serviço em Python que lê **notas fiscais de serviço (NFS-e), boletos e contas de consumo** (PDF ou foto) e devolve os dados em **JSON estruturado e validado**, usando a API do Claude (Anthropic) e Pydantic. Pode ser usado pela **linha de comando** ou por uma **API HTTP** (FastAPI).

<p align="center"><img src="docs/terminal.png" alt="extrator-documentos-ia rodando no terminal" width="90%"></p>

## O problema

Em escritórios, financeiros e pequenas empresas, alguém passa horas **digitando na mão** o número da nota, o CNPJ do prestador, a linha digitável do boleto, o vencimento e o valor da conta de luz. É um trabalho repetitivo, lento e sujeito a erro de digitação, que só aparece quando o pagamento ou a conciliação dá errado.

Este projeto automatiza essa etapa: você envia o arquivo e recebe os campos prontos para lançar no ERP, na planilha ou no sistema de contas a pagar, **com os dígitos verificadores já conferidos**.

## Como funciona

```mermaid
flowchart LR
    A[PDF ou imagem] --> B{Tipo informado?}
    B -- não --> C[Claude classifica<br/>tool: classificar_documento]
    C --> D
    B -- sim --> D[Claude extrai<br/>tool forçada com schema Pydantic]
    D --> E{Validação Pydantic<br/>CNPJ/CPF, linha digitável,<br/>valores, datas}
    E -- ok --> F[JSON estruturado]
    E -- erro --> G[Devolve os erros ao modelo<br/>e pede nova leitura]
    G --> D
    F --> H[CLI: JSON / CSV]
    F --> I[API: POST /extrair]
```

1. O arquivo é enviado ao Claude pela Messages API: PDF como bloco `document` e imagem como bloco `image` (base64).
2. Se o tipo não for informado, uma chamada curta com uma ferramenta de **classificação** (enum `nfse | boleto | conta | outro`) decide o tipo.
3. Para cada tipo existe **uma ferramenta** cujo `input_schema` é gerado direto do modelo Pydantic (`model_json_schema()`). A chamada usa `tool_choice: {"type": "tool", "name": ...}`, então o modelo é obrigado a responder no formato do schema.
4. A entrada da ferramenta é validada com Pydantic. Se algo não bate (ex.: CNPJ com dígito verificador errado), os erros voltam ao modelo como `tool_result` com `is_error: true` para **uma rodada de correção**.
5. Erros transitórios da API (429, 5xx/529, falha de conexão) são repetidos com **backoff exponencial** (até 3 tentativas).

## Funcionalidades

- **3 tipos de documento**: NFS-e, boleto (bancário de 47 dígitos e arrecadação de 48) e conta de consumo (energia, água, gás, telecom).
- **Saída tipada** com Pydantic v2: valores em `Decimal` (sem erro de arredondamento de float), datas ISO, CNPJ/CPF formatados.
- **Validações reais**: dígitos verificadores de CNPJ (incluindo o **CNPJ alfanumérico**), CPF e linha digitável (módulo 10/11); aceita `"R$ 1.234,56"`, `05/11/2026`, `NOV/2026` etc.
- **Classificação automática** quando o tipo não é informado.
- **CLI** com modo arquivo único (JSON) e modo pasta (CSV de resumo pronto para Excel).
- **API FastAPI** com limite de 10 MB, checagem de tipo de arquivo por *content type* e por assinatura de bytes.
- **Testável sem rede**: o cliente do LLM é um `Protocol` (`LLMClient`), e os testes usam um `FakeClient` com respostas prontas.
- Dockerfile e CI no GitHub Actions (Python 3.11 a 3.13).

## Campos extraídos

| Tipo | Modelo | Campos |
|------|--------|--------|
| `nfse` | `NotaFiscalServico` | `numero`, `data_emissao`, `prestador{nome, cnpj}`, `tomador{nome, cnpj_cpf}`, `descricao_servico`, `valor_servicos`, `iss_retido`, `valor_liquido` |
| `boleto` | `Boleto` | `beneficiario`, `cnpj_beneficiario`, `linha_digitavel`, `vencimento`, `valor`, `pagador` |
| `conta` | `ContaConsumo` | `fornecedor`, `tipo` (`energia`/`agua`/`gas`/`telecom`/`outro`), `referencia_mes` (AAAA-MM), `vencimento`, `valor_total`, `consumo{quantidade, unidade}` |

Os modelos ficam em [`src/extrator/schemas.py`](src/extrator/schemas.py) e os validadores em [`src/extrator/utils.py`](src/extrator/utils.py).

## Instalação

Requer Python 3.11 ou superior.

```bash
git clone https://github.com/KevymLuccas/extrator-documentos-ia.git
cd extrator-documentos-ia
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### Configuração

Copie o `.env.example` para `.env` e coloque a sua chave da Anthropic:

```bash
cp .env.example .env
```

```dotenv
ANTHROPIC_API_KEY=sk-ant-sua-chave-aqui
# ANTHROPIC_MODEL=claude-sonnet-5-5   # opcional
```

A chave é lida **somente** da variável de ambiente `ANTHROPIC_API_KEY`. Para a CLI, exporte as variáveis no terminal:

```bash
set -a; source .env; set +a                 # Linux/macOS
```

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-sua-chave-aqui"   # Windows PowerShell
```

## Uso pela linha de comando

```bash
# Tipo informado
extrator nota.pdf --tipo nfse

# Classificação automática + salvar o resultado
extrator foto_boleto.jpg --saida resultado.json

# Lote: processa todos os PDFs/imagens da pasta e gera um CSV de resumo
extrator documentos/ --saida resumo.csv
```

No modo pasta, o CSV usa `;` como separador e UTF-8 com BOM (abre direto no Excel em português), com as colunas `arquivo; status; tipo; valor; data; emitente; identificador; erro`. O comando retorna código 1 se algum arquivo falhar.

## Uso pela API

```bash
uvicorn extrator.api:app --env-file .env --reload
```

A documentação interativa fica em `http://localhost:8000/docs`.

```bash
# Saúde
curl http://localhost:8000/saude

# Extração (o campo "tipo" é opcional)
curl -X POST http://localhost:8000/extrair \
  -F "arquivo=@nota.pdf;type=application/pdf" \
  -F "tipo=nfse"
```

| Código | Quando |
|--------|--------|
| 200 | Extração concluída |
| 413 | Arquivo maior que 10 MB |
| 415 | Tipo de arquivo não aceito (PDF, PNG, JPEG, GIF, WEBP) ou conteúdo que não bate com o tipo |
| 422 | Tipo inválido, documento não suportado ou dados que não passaram na validação |
| 502 | Falha ao consultar o provedor de IA |
| 503 | `ANTHROPIC_API_KEY` não configurada |

### Docker

```bash
docker build -t extrator-documentos-ia .
docker run --rm -p 8000:8000 --env-file .env extrator-documentos-ia
```

## Exemplo de saída

Dados **fictícios** (veja também a pasta [`examples/`](examples/)):

```json
{
  "arquivo": "nota_exemplo.pdf",
  "tipo": "nfse",
  "modelo": "claude-sonnet-5-5",
  "dados": {
    "numero": "2026000123",
    "data_emissao": "2026-11-05",
    "prestador": {
      "nome": "Empresa Exemplo LTDA",
      "cnpj": "11.222.333/0001-81"
    },
    "tomador": {
      "nome": "Cliente Ficticio Comercio ME",
      "cnpj_cpf": "12.345.678/0001-95"
    },
    "descricao_servico": "Desenvolvimento de software sob demanda - novembro/2026",
    "valor_servicos": "2500.00",
    "iss_retido": "125.00",
    "valor_liquido": "2375.00"
  }
}
```

Valores monetários saem como **string decimal** (`"2375.00"`) de propósito, para não perder precisão ao passar por `float`.

## Uso como biblioteca

```python
from extrator import AnthropicClient, Documento, Extrator

extrator = Extrator(AnthropicClient())
resultado = extrator.extrair(Documento.de_arquivo("conta_luz.pdf"))  # classifica sozinho
print(resultado.tipo, resultado.dados.valor_total)
```

## Testes

```bash
pytest
```

Os testes **não acessam a rede e não precisam de chave de API**: o `LLMClient` é substituído por um `FakeClient` que devolve respostas `tool_use` prontas. Cobrem:

- validadores de CNPJ (numérico e alfanumérico), CPF, linha digitável, valores e datas;
- validação dos schemas (casos válidos e inválidos);
- pipeline de extração para cada tipo, classificação automática e rodada de correção;
- lógica de retentativa com backoff (429, 5xx, conexão) e erros que não devem ser repetidos;
- endpoints da API com `TestClient` e *dependency override*;
- CLI em arquivo único e em lote (com `tmp_path`).

## Estrutura

```
src/extrator/
├── schemas.py     # modelos Pydantic (NFS-e, Boleto, ContaConsumo)
├── utils.py       # CNPJ/CPF, linha digitável, valores, datas, tipo de arquivo
├── llm.py         # protocolo LLMClient, AnthropicClient e retentativas
├── extractor.py   # classificação, extração via tool use e rodada de correção
├── cli.py         # comando `extrator`
└── api.py         # FastAPI: POST /extrair, GET /saude
```

## Privacidade e LGPD

- **Os documentos são enviados ao provedor da API de IA** (Anthropic) para processamento. Notas, boletos e contas costumam conter dados pessoais (nome, CPF, endereço, consumo).
- **Não processe documentos de terceiros sem base legal ou consentimento**, conforme a LGPD (Lei 13.709/2018). Avalie a política de retenção de dados do provedor antes de usar em produção.
- O projeto não guarda os arquivos enviados: a API processa em memória e a CLI só grava o que você pedir em `--saida`.
- Nunca faça commit do `.env` nem de documentos reais (o `.gitignore` já ignora `.env` e saídas comuns).
- Todos os dados de exemplo e de teste deste repositório são **fictícios**.

## Limitações

- A qualidade depende da legibilidade do arquivo; fotos tortas ou borradas podem exigir a rodada de correção ou falhar na validação, o que é preferível a devolver um dado errado.
- A API do Claude tem limites próprios de tamanho por imagem e por PDF; arquivos muito grandes podem ser recusados pelo provedor mesmo abaixo de 10 MB.
- O layout de NFS-e varia por município; o modelo lida bem com a variação, mas campos muito específicos (retenções federais, por exemplo) não fazem parte do schema.

## Autor

**Kevym Luccas** — Fantom Tecnologias
<https://fantomstore.com.br/kevymluccas>

## Licença

[MIT](LICENSE)
