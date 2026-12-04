"""Registro de consumo da API e trava de orçamento.

Toda chamada paga passa por `checar_orcamento()` antes e por `registrar()` depois.
O consumo fica em data/uso.jsonl (uma linha por chamada, sem nenhum dado sensível).
Preços em US$ por 1 milhão de tokens; conferir em https://openai.com/api/pricing antes de usar em produção.
"""
from __future__ import annotations

import json
import os
import time

from .settings import DADOS

PRECOS = {
    "gpt-4.1-mini": {"entrada": 0.40, "entrada_cache": 0.10, "saida": 1.60},
    "text-embedding-3-small": {"entrada": 0.02, "entrada_cache": 0.02, "saida": 0.0},
}
ARQUIVO_USO = DADOS / "uso.jsonl"


class OrcamentoExcedido(RuntimeError):
    pass


def limite_usd() -> float:
    return float(os.getenv("ORCAMENTO_USD") or 1.0)


def custo_usd(modelo: str, entrada: int, saida: int = 0, entrada_cache: int = 0) -> float:
    p = next((v for k, v in PRECOS.items() if modelo.startswith(k)), None)
    if p is None:
        raise ValueError(f"Sem preço cadastrado para o modelo {modelo}; cadastre em custos.PRECOS.")
    return ((entrada - entrada_cache) * p["entrada"] + entrada_cache * p["entrada_cache"] + saida * p["saida"]) / 1e6


def registrar(modelo: str, uso, etapa: str) -> dict:
    """uso = objeto `usage` da resposta da OpenAI."""
    entrada = getattr(uso, "prompt_tokens", 0) or getattr(uso, "input_tokens", 0) or 0
    saida = getattr(uso, "completion_tokens", 0) or 0
    detalhes = getattr(uso, "prompt_tokens_details", None)
    cache = (getattr(detalhes, "cached_tokens", 0) or 0) if detalhes else 0
    linha = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "etapa": etapa, "modelo": modelo,
             "entrada": entrada, "entrada_cache": cache, "saida": saida,
             "custo_usd": round(custo_usd(modelo, entrada, saida, cache), 6)}
    ARQUIVO_USO.parent.mkdir(parents=True, exist_ok=True)
    with open(ARQUIVO_USO, "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    return linha


def gasto_total() -> float:
    if not ARQUIVO_USO.exists():
        return 0.0
    with open(ARQUIVO_USO, encoding="utf-8") as f:
        return sum(json.loads(l)["custo_usd"] for l in f if l.strip())


def checar_orcamento(margem: float = 0.95) -> None:
    gasto = gasto_total()
    if gasto >= limite_usd() * margem:
        raise OrcamentoExcedido(
            f"Orçamento estimado atingido: US$ {gasto:.4f} de US$ {limite_usd():.2f}. Nenhuma nova chamada paga foi feita.")
