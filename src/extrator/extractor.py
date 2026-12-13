"""Pipeline de extração: (classificar) -> extrair via tool use -> validar com Pydantic."""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from .erros import ArquivoNaoSuportado, DocumentoNaoSuportado, ExtracaoInvalida
from .llm import LLMClient
from .schemas import MODELOS, TipoDocumento
from .utils import detectar_media_type

log = logging.getLogger(__name__)

TIPOS_SUPORTADOS: tuple[str, ...] = tuple(MODELOS)
MEDIA_TYPES_IMAGEM = {"image/png", "image/jpeg", "image/gif", "image/webp"}
MEDIA_TYPES_SUPORTADOS = MEDIA_TYPES_IMAGEM | {"application/pdf"}

EXTENSOES_SUPORTADAS = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

NOMES_FERRAMENTAS = {
    "nfse": "registrar_nota_fiscal_servico",
    "boleto": "registrar_boleto",
    "conta": "registrar_conta_consumo",
}

DESCRICOES = {
    "nfse": "Registra os dados de uma Nota Fiscal de Serviço Eletrônica (NFS-e).",
    "boleto": "Registra os dados de um boleto bancário ou guia de arrecadação.",
    "conta": "Registra os dados de uma conta de consumo (energia, água, gás, telecom...).",
}

FERRAMENTA_CLASSIFICACAO = {
    "name": "classificar_documento",
    "description": "Informa qual é o tipo do documento enviado.",
    "input_schema": {
        "type": "object",
        "properties": {
            "tipo": {
                "type": "string",
                "enum": [*TIPOS_SUPORTADOS, "outro"],
                "description": "nfse = nota fiscal de serviço; boleto = boleto/guia; "
                "conta = conta de consumo/fatura; outro = nenhum destes",
            },
        },
        "required": ["tipo"],
    },
}

SYSTEM_PROMPT = (
    "Você é um assistente que extrai dados de documentos fiscais e financeiros brasileiros. "
    "Use apenas informações visíveis no documento; não invente dados. "
    "Campos opcionais ausentes devem ficar nulos. Datas no formato AAAA-MM-DD, "
    "valores em reais como número decimal (ex.: 1234.56). "
    "Copie CNPJ, CPF e linha digitável exatamente como aparecem."
)


@dataclass(frozen=True)
class Documento:
    """Arquivo a ser processado (bytes + tipo MIME)."""

    conteudo: bytes
    media_type: str
    nome: str = "documento"

    @classmethod
    def de_bytes(cls, conteudo: bytes, nome: str = "documento") -> Documento:
        media = detectar_media_type(conteudo) or EXTENSOES_SUPORTADAS.get(Path(nome).suffix.lower())
        if media not in MEDIA_TYPES_SUPORTADOS:
            raise ArquivoNaoSuportado(f"Formato não suportado: {nome} (aceitos: PDF, PNG, JPEG, GIF, WEBP)")
        return cls(conteudo=conteudo, media_type=media, nome=nome)

    @classmethod
    def de_arquivo(cls, caminho: str | Path) -> Documento:
        caminho = Path(caminho)
        return cls.de_bytes(caminho.read_bytes(), nome=caminho.name)

    def bloco_conteudo(self) -> dict[str, Any]:
        """Bloco ``document`` (PDF) ou ``image`` (imagem) da Messages API."""
        dados = base64.standard_b64encode(self.conteudo).decode("ascii")
        tipo_bloco = "document" if self.media_type == "application/pdf" else "image"
        return {
            "type": tipo_bloco,
            "source": {"type": "base64", "media_type": self.media_type, "data": dados},
        }


@dataclass
class ResultadoExtracao:
    tipo: str
    dados: BaseModel
    modelo: str
    arquivo: str

    def para_dict(self) -> dict[str, Any]:
        return {
            "arquivo": self.arquivo,
            "tipo": self.tipo,
            "modelo": self.modelo,
            "dados": self.dados.model_dump(mode="json"),
        }


def ferramenta_para(tipo: str) -> dict[str, Any]:
    """Gera a definição da ferramenta a partir do schema Pydantic do tipo."""
    return {
        "name": NOMES_FERRAMENTAS[tipo],
        "description": DESCRICOES[tipo],
        "input_schema": MODELOS[tipo].model_json_schema(),
    }


def _bloco_tool_use(resposta: Any, nome: str) -> Any:
    for bloco in getattr(resposta, "content", []) or []:
        if getattr(bloco, "type", None) == "tool_use" and getattr(bloco, "name", None) == nome:
            return bloco
    raise ExtracaoInvalida(f"O modelo não chamou a ferramenta esperada ({nome}).")


class Extrator:
    """Orquestra classificação, extração e validação.

    ``max_correcoes``: quantas vezes devolver os erros de validação ao modelo
    pedindo uma nova leitura (0 desliga).
    """

    def __init__(self, cliente: LLMClient, *, max_correcoes: int = 1, max_tokens: int = 2048) -> None:
        self.cliente = cliente
        self.max_correcoes = max_correcoes
        self.max_tokens = max_tokens

    # ------------------------------------------------------------------ #
    def classificar(self, documento: Documento) -> str:
        resposta = self.cliente.create_message(
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": [
                        documento.bloco_conteudo(),
                        {"type": "text", "text": "Classifique o tipo deste documento."},
                    ],
                }
            ],
            tools=[FERRAMENTA_CLASSIFICACAO],
            tool_choice={"type": "tool", "name": FERRAMENTA_CLASSIFICACAO["name"]},
            max_tokens=256,
        )
        bloco = _bloco_tool_use(resposta, FERRAMENTA_CLASSIFICACAO["name"])
        tipo = (bloco.input or {}).get("tipo")
        if tipo not in TIPOS_SUPORTADOS:
            raise DocumentoNaoSuportado(
                f"Documento classificado como {tipo!r}; suportados: {', '.join(TIPOS_SUPORTADOS)}."
            )
        log.info("%s classificado como %s", documento.nome, tipo)
        return tipo

    # ------------------------------------------------------------------ #
    def extrair(self, documento: Documento, tipo: TipoDocumento | None = None) -> ResultadoExtracao:
        if tipo is None:
            tipo = self.classificar(documento)
        elif tipo not in TIPOS_SUPORTADOS:
            raise ValueError(f"Tipo inválido: {tipo!r}. Use um de: {', '.join(TIPOS_SUPORTADOS)}")

        ferramenta = ferramenta_para(tipo)
        nome = ferramenta["name"]
        mensagens: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": [
                    documento.bloco_conteudo(),
                    {"type": "text", "text": f"Extraia os dados deste documento usando a ferramenta {nome}."},
                ],
            }
        ]

        for rodada in range(self.max_correcoes + 1):
            resposta = self.cliente.create_message(
                system=SYSTEM_PROMPT,
                messages=mensagens,
                tools=[ferramenta],
                tool_choice={"type": "tool", "name": nome},
                max_tokens=self.max_tokens,
            )
            bloco = _bloco_tool_use(resposta, nome)
            try:
                dados = MODELOS[tipo].model_validate(bloco.input)
            except ValidationError as exc:
                erros = exc.errors(include_url=False, include_context=False)
                log.warning("Validação falhou (rodada %d) para %s: %s", rodada + 1, documento.nome, erros)
                if rodada >= self.max_correcoes:
                    raise ExtracaoInvalida(
                        f"Dados extraídos de {documento.nome} não passaram na validação.",
                        erros=erros,
                    ) from exc
                # Devolve os erros ao modelo e pede uma nova leitura.
                mensagens = [
                    *mensagens,
                    {
                        "role": "assistant",
                        "content": [{"type": "tool_use", "id": bloco.id, "name": nome, "input": bloco.input}],
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": bloco.id,
                                "is_error": True,
                                "content": "Erros de validação:\n" + json.dumps(erros, ensure_ascii=False, default=str),
                            },
                            {"type": "text", "text": "Releia o documento com atenção e corrija os campos indicados."},
                        ],
                    },
                ]
                continue
            return ResultadoExtracao(
                tipo=tipo,
                dados=dados,
                modelo=getattr(self.cliente, "model", "desconhecido"),
                arquivo=documento.nome,
            )
        raise RuntimeError("inalcançável")  # pragma: no cover
