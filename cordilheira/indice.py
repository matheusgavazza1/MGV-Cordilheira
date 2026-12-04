"""Índice de busca: ChromaDB (semântico) + BM25 (lexical) + tabelas estruturadas + catálogo.

Layout em disco (tudo gerado pela ingestão):
    data/indice/ATUAL.txt          -> nome da versão ativa do índice
    data/indice/<versão>/          -> chunks.json, tabelas.json, catalogo.json, chroma/
    data/cache/embeddings.jsonl    -> cache de embeddings (texto -> vetor), evita pagar duas vezes
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

import chromadb
from rank_bm25 import BM25Okapi

from . import custos
from .settings import DADOS

COLECAO = "trechos"


def tokens(texto: str) -> list[str]:
    """Minúsculas, sem acento; mantém códigos como 'st-500-25' e valores como '2.000,00' inteiros."""
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+(?:[-.,/][a-z0-9]+)*", t)


def texto_para_embedding(chunk: dict) -> str:
    return f"{chunk['doc']} — {chunk['local']}\n{chunk['texto']}"


def chroma(pasta: Path):
    return chromadb.PersistentClient(path=str(pasta), settings=chromadb.Settings(anonymized_telemetry=False))


# --------------------------------------------------------------------------- embeddings

class EmbedderOpenAI:
    """Gera embeddings com cache em disco; registra consumo e respeita o orçamento."""

    def __init__(self, cliente, modelo: str, pasta_cache: Path = DADOS / "cache"):
        self.cliente, self.modelo = cliente, modelo
        self.arquivo = Path(pasta_cache) / "embeddings.jsonl"
        self.cache: dict[str, list[float]] = {}
        if self.arquivo.exists():
            with open(self.arquivo, encoding="utf-8") as f:
                for linha in f:
                    if linha.strip():
                        r = json.loads(linha)
                        self.cache[r["k"]] = r["v"]

    def _chave(self, texto: str) -> str:
        return hashlib.sha256(f"{self.modelo}\n{texto}".encode()).hexdigest()

    def __call__(self, textos: list[str], etapa: str = "embeddings") -> list[list[float]]:
        faltando = list(dict.fromkeys(t for t in textos if self._chave(t) not in self.cache))
        for i in range(0, len(faltando), 100):
            lote = faltando[i:i + 100]
            custos.checar_orcamento()
            resp = self.cliente.embeddings.create(model=self.modelo, input=lote)
            custos.registrar(self.modelo, resp.usage, etapa)
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            with open(self.arquivo, "a", encoding="utf-8") as f:
                for texto, item in zip(lote, resp.data):
                    k = self._chave(texto)
                    self.cache[k] = item.embedding
                    f.write(json.dumps({"k": k, "v": item.embedding}) + "\n")
        return [self.cache[self._chave(t)] for t in textos]


# --------------------------------------------------------------------------- índice carregado

class Indice:
    def __init__(self, embedder, pasta_dados: Path = DADOS):
        raiz = Path(pasta_dados) / "indice"
        ponteiro = raiz / "ATUAL.txt"
        if not ponteiro.exists():
            raise FileNotFoundError("Índice não encontrado. Rode: python -m cordilheira.ingest")
        self.pasta = raiz / ponteiro.read_text(encoding="utf-8").strip()
        ler = lambda nome: json.loads((self.pasta / nome).read_text(encoding="utf-8"))
        self.catalogo: list[dict] = ler("catalogo.json")
        self.chunks: list[dict] = ler("chunks.json")
        self.tabelas: list[dict] = ler("tabelas.json")
        self.por_id = {c["id"]: c for c in self.chunks}
        self.bm25 = BM25Okapi([tokens(texto_para_embedding(c)) for c in self.chunks]) if self.chunks else None
        self.colecao = chroma(self.pasta / "chroma").get_collection(COLECAO)
        self.embedder = embedder

    def doc(self, nome: str) -> dict | None:
        return next((d for d in self.catalogo if d["nome"] == nome), None)

    def buscar(self, consulta: str, k: int = 6, candidatos: int = 20) -> list[dict]:
        """Busca híbrida: une os rankings semântico e lexical por Reciprocal Rank Fusion (RRF)."""
        if not self.chunks:
            return []
        n = min(candidatos, len(self.chunks))
        # Lexical (BM25): bom para SKU, UF, siglas e números.
        notas = self.bm25.get_scores(tokens(consulta))
        lexico = [self.chunks[i]["id"] for i in sorted(range(len(notas)), key=lambda i: -notas[i])[:n] if notas[i] > 0]
        # Semântico (embeddings): bom para paráfrases ("frete grátis" ~ "CIF").
        vetor = self.embedder([consulta], etapa="consulta")[0]
        semantico = self.colecao.query(query_embeddings=[vetor], n_results=n)["ids"][0]
        pontos: dict[str, float] = {}
        for ranking in (lexico, semantico):
            for pos, cid in enumerate(ranking):
                pontos[cid] = pontos.get(cid, 0.0) + 1.0 / (60 + pos)
        melhores = sorted(pontos, key=lambda c: -pontos[c])[:k]
        return [{**self.por_id[c], "rrf": round(pontos[c], 5)} for c in melhores]
