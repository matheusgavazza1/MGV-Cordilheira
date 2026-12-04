"""Configuração central: caminhos, variáveis de ambiente e classificação das fontes."""
from __future__ import annotations

import fnmatch
import os
from datetime import date
from pathlib import Path

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
DOCUMENTOS = RAIZ / "documents"
DADOS = RAIZ / "data"
CONFIG_FONTES = RAIZ / "config" / "fontes.yaml"

load_dotenv(RAIZ / ".env")

OPENAI_MODEL = os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
OPENAI_EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL") or "text-embedding-3-small"


def tem_chave_openai() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def data_referencia() -> date:
    """Data usada como 'hoje' para vigência. DATA_REFERENCIA=AAAA-MM-DD no .env sobrescreve."""
    valor = os.getenv("DATA_REFERENCIA", "").strip()
    return date.fromisoformat(valor) if valor else date.today()


def carregar_fontes(caminho: Path = CONFIG_FONTES) -> dict:
    with open(caminho, encoding="utf-8") as f:
        return yaml.safe_load(f)


def classificar(nome_arquivo: str, fontes: dict | None = None) -> dict:
    """Devolve {tipo, autoridade, descricao, classificado} para o nome do arquivo."""
    fontes = fontes or carregar_fontes()
    for regra in fontes.get("tipos", []):
        if fnmatch.fnmatch(nome_arquivo.lower(), regra["padrao"].lower()):
            return {**{k: regra[k] for k in ("tipo", "autoridade", "descricao")}, "classificado": True}
    return {**fontes["padrao_desconhecido"], "classificado": False}
