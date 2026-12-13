"""Interface de linha de comando: ``extrator arquivo.pdf`` ou ``extrator pasta/``."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from . import __version__
from .erros import ErroExtrator
from .extractor import EXTENSOES_SUPORTADAS, TIPOS_SUPORTADOS, Documento, Extrator
from .llm import AnthropicClient, LLMClient

COLUNAS_CSV = ["arquivo", "status", "tipo", "valor", "data", "emitente", "identificador", "erro"]


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extrator",
        description="Extrai dados estruturados (JSON) de NFS-e, boletos e contas de consumo usando Claude.",
    )
    parser.add_argument("caminho", type=Path, help="Arquivo (PDF/imagem) ou pasta para processamento em lote")
    parser.add_argument(
        "--tipo",
        choices=TIPOS_SUPORTADOS,
        help="Tipo do documento. Se omitido, o modelo classifica automaticamente.",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        help="Arquivo de saída: JSON (arquivo único) ou CSV de resumo (pasta). "
        "Padrão no modo pasta: <pasta>/resumo_extracao.csv",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Mostra logs detalhados")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _processar_arquivo(extrator: Extrator, documento: Documento, tipo: str | None, saida: Path | None) -> int:
    resultado = extrator.extrair(documento, tipo=tipo)
    texto = json.dumps(resultado.para_dict(), ensure_ascii=False, indent=2)
    print(texto)
    if saida:
        saida.write_text(texto + "\n", encoding="utf-8")
    return 0


def _processar_pasta(extrator: Extrator, pasta: Path, tipo: str | None, saida: Path | None) -> int:
    arquivos = sorted(p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSOES_SUPORTADAS)
    if not arquivos:
        print(f"Nenhum PDF/imagem encontrado em {pasta}", file=sys.stderr)
        return 1

    saida = saida or pasta / "resumo_extracao.csv"
    falhas = 0
    # utf-8-sig + ';' abre direto no Excel em português.
    with saida.open("w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.DictWriter(fh, fieldnames=COLUNAS_CSV, delimiter=";")
        escritor.writeheader()
        for caminho in arquivos:
            linha = {"arquivo": caminho.name}
            try:
                resultado = extrator.extrair(Documento.de_arquivo(caminho), tipo=tipo)
                linha.update(status="ok", tipo=resultado.tipo, **resultado.dados.resumo())
                print(f"[ok]   {caminho.name} ({resultado.tipo})", file=sys.stderr)
            except ErroExtrator as exc:
                falhas += 1
                linha.update(status="erro", erro=str(exc))
                print(f"[erro] {caminho.name}: {exc}", file=sys.stderr)
            escritor.writerow(linha)

    print(f"{len(arquivos) - falhas}/{len(arquivos)} processados com sucesso. Resumo: {saida}")
    return 1 if falhas else 0


def main(
    argv: Sequence[str] | None = None,
    *,
    fabrica_cliente: Callable[[], LLMClient] = AnthropicClient,
) -> int:
    args = _criar_parser().parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        # Garante acentos corretos em consoles Windows ao redirecionar a saída.
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    if not args.caminho.exists():
        print(f"Caminho não encontrado: {args.caminho}", file=sys.stderr)
        return 2

    try:
        if args.caminho.is_dir():
            return _processar_pasta(Extrator(fabrica_cliente()), args.caminho, args.tipo, args.saida)
        documento = Documento.de_arquivo(args.caminho)  # valida o formato antes de exigir a chave
        return _processar_arquivo(Extrator(fabrica_cliente()), documento, args.tipo, args.saida)
    except ErroExtrator as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
