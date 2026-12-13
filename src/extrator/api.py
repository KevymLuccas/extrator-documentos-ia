"""API HTTP (FastAPI).

Rodar localmente::

    uvicorn extrator.api:app --reload
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

import anthropic
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from . import __version__
from .erros import ArquivoNaoSuportado, ConfiguracaoAusente, DocumentoNaoSuportado, ExtracaoInvalida
from .extractor import MEDIA_TYPES_SUPORTADOS, Documento, Extrator
from .llm import AnthropicClient
from .schemas import TipoDocumento
from .utils import detectar_media_type

TAMANHO_MAXIMO = 10 * 1024 * 1024  # 10 MB

app = FastAPI(
    title="Extrator de Documentos IA",
    description="Extrai dados estruturados de NFS-e, boletos e contas de consumo usando Claude.",
    version=__version__,
)


@lru_cache(maxsize=1)
def get_extrator() -> Extrator:
    """Dependência: cria o extrator uma única vez (lê ANTHROPIC_API_KEY do ambiente)."""
    return Extrator(AnthropicClient())


@app.exception_handler(ConfiguracaoAusente)
def _configuracao_ausente(_: Request, exc: ConfiguracaoAusente) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(anthropic.APIError)
def _erro_api(_: Request, exc: anthropic.APIError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": "Falha ao consultar o provedor de IA."})


@app.get("/saude")
def saude() -> dict[str, str]:
    return {"status": "ok", "versao": __version__}


@app.post("/extrair")
def extrair(
    arquivo: Annotated[UploadFile, File(description="PDF ou imagem (PNG, JPEG, GIF, WEBP) até 10 MB")],
    extrator: Annotated[Extrator, Depends(get_extrator)],
    tipo: Annotated[TipoDocumento | None, Form(description="nfse, boleto ou conta (opcional)")] = None,
) -> dict[str, Any]:
    # Endpoint síncrono: o FastAPI o executa em threadpool, sem bloquear o event loop.
    content_type = (arquivo.content_type or "").split(";")[0].strip().lower()
    if content_type not in MEDIA_TYPES_SUPORTADOS:
        raise HTTPException(415, f"Tipo de arquivo não suportado: {content_type or 'desconhecido'}")

    conteudo = arquivo.file.read(TAMANHO_MAXIMO + 1)
    if len(conteudo) > TAMANHO_MAXIMO:
        raise HTTPException(413, "Arquivo maior que 10 MB")
    if not conteudo:
        raise HTTPException(400, "Arquivo vazio")
    if detectar_media_type(conteudo) != content_type:
        raise HTTPException(415, "O conteúdo do arquivo não corresponde ao tipo informado")

    try:
        documento = Documento.de_bytes(conteudo, nome=arquivo.filename or "documento")
        return extrator.extrair(documento, tipo=tipo).para_dict()
    except ArquivoNaoSuportado as exc:
        raise HTTPException(415, str(exc)) from exc
    except DocumentoNaoSuportado as exc:
        raise HTTPException(422, str(exc)) from exc
    except ExtracaoInvalida as exc:
        raise HTTPException(422, {"mensagem": str(exc), "erros": exc.erros}) from exc
