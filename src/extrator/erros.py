"""Exceções do extrator."""


class ErroExtrator(Exception):
    """Base para todos os erros do projeto."""


class ConfiguracaoAusente(ErroExtrator):
    """Falta configuração obrigatória (ex.: ANTHROPIC_API_KEY)."""


class ArquivoNaoSuportado(ErroExtrator):
    """O arquivo não é um PDF ou imagem suportada."""


class DocumentoNaoSuportado(ErroExtrator):
    """O modelo classificou o documento como um tipo que não sabemos extrair."""


class ExtracaoInvalida(ErroExtrator):
    """O modelo não devolveu dados válidos mesmo após a rodada de correção."""

    def __init__(self, mensagem: str, erros: list[dict] | None = None) -> None:
        super().__init__(mensagem)
        self.erros = erros or []
