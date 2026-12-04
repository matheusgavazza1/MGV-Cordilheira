"""OCR de páginas de PDF sem camada de texto (ex.: Manual, p. 5), com cache em disco.

- Motor: modelo de visão da OpenAI (mesma API do projeto, sem instalação local).
- Cache: chave = hash do ARQUIVO + página + versão do prompt. Reingestões não repetem custo nem
  variam o resultado; um PDF substituído gera hash novo e é transcrito de novo.
- Sem cliente (sem chave), devolve None: a página vira pendência explícita no relatório,
  nunca conteúdo inventado.
"""
from __future__ import annotations

import base64
from pathlib import Path

from .loaders import FuncaoOCR, sha256_arquivo

VERSAO_PROMPT = "v1"
PROMPT = (
    "Transcreva fielmente, em português, todo o texto desta página digitalizada. "
    "Mantenha títulos (use '#' para o título de seção numerada, ex.: '# 5. Prazos de entrega'), "
    "parágrafos e a ordem original. Tabelas devem sair em markdown, uma linha da tabela por linha. "
    "Não resuma, não corrija, não complete e não acrescente nada que não esteja visível. "
    "Trecho ilegível: escreva [ilegível]. Ignore carimbos e marcas decorativas, mas transcreva o rodapé."
)


def renderizar_pagina(caminho: Path, pagina: int, dpi: int = 200) -> bytes:
    import pymupdf

    with pymupdf.open(caminho) as pdf:
        return pdf[pagina - 1].get_pixmap(dpi=dpi).tobytes("png")


def transcrever_imagem(cliente, modelo: str, png: bytes) -> str:
    """Única chamada paga deste módulo."""
    from . import custos

    custos.checar_orcamento()
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    resp = cliente.chat.completions.create(
        model=modelo,
        temperature=0,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": url, "detail": "high"}},
        ]}],
    )
    if getattr(resp, "usage", None) is not None:
        custos.registrar(modelo, resp.usage, "ocr")
    return resp.choices[0].message.content.strip()


def criar_ocr(pasta_cache: Path, cliente=None, modelo: str = "gpt-4.1-mini") -> FuncaoOCR:
    pasta_cache = Path(pasta_cache)

    def ocr(caminho: Path, pagina: int) -> str | None:
        arquivo = pasta_cache / f"{sha256_arquivo(caminho)[:16]}_p{pagina}_{VERSAO_PROMPT}.md"
        if arquivo.exists():
            return arquivo.read_text(encoding="utf-8")
        if cliente is None:
            return None
        texto = transcrever_imagem(cliente, modelo, renderizar_pagina(caminho, pagina))
        pasta_cache.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")
        return texto

    return ocr
