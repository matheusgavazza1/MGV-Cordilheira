"""Ingestão: um comando reconstrói a base inteira a partir de documents/.

    python -m cordilheira.ingest

Para adicionar, substituir ou remover um documento: altere a pasta documents/ e rode o comando de novo.
O índice é SEMPRE reconstruído do zero numa pasta nova e só então ativado; versões antigas são apagadas.
Assim, nada de um documento removido ou substituído continua pesquisável.
OCR e embeddings ficam em cache por conteúdo: rodar de novo sem mudanças não gera custo.
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
import uuid
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from . import settings
from .indice import COLECAO, chroma, texto_para_embedding
from .loaders import carregar


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1, default=lambda o: str(o) if isinstance(o, Decimal) else o)


def _catalogo_anterior(raiz: Path) -> dict:
    ponteiro = raiz / "ATUAL.txt"
    try:
        catalogo = json.loads((raiz / ponteiro.read_text(encoding="utf-8").strip() / "catalogo.json").read_text("utf-8"))
        return {d["nome"]: d["sha256"] for d in catalogo}
    except (OSError, ValueError):
        return {}


def ingerir(pasta_docs: Path = settings.DOCUMENTOS, pasta_dados: Path = settings.DADOS,
            ocr=None, embedder=None) -> dict:
    """Lê todos os documentos, gera embeddings e publica um índice novo. Devolve o relatório."""
    pasta_docs, pasta_dados = Path(pasta_docs), Path(pasta_dados)
    raiz = pasta_dados / "indice"
    anterior = _catalogo_anterior(raiz)
    fontes = settings.carregar_fontes()

    catalogo, chunks, tabelas, ignorados, avisos = [], [], [], [], []
    for caminho in sorted(p for p in pasta_docs.iterdir() if p.is_file()):
        if caminho.name.startswith(("~$", ".")):  # temporários do Office / ocultos
            continue
        doc = carregar(caminho, ocr=ocr)
        if doc is None:
            ignorados.append(caminho.name)
            continue
        classe = settings.classificar(doc.nome, fontes)
        if not classe["classificado"]:
            avisos.append(f"{doc.nome}: sem padrão em config/fontes.yaml; tratado como '{classe['tipo']}' (autoridade {classe['autoridade']}).")
        if not {"vigencia_inicio", "vigencia_fim", "data_documento"} & doc.datas.keys():
            avisos.append(f"{doc.nome}: nenhuma data de emissão/vigência encontrada no texto.")
        avisos += [f"{doc.nome}: {p}" for p in doc.pendencias]
        info = {"nome": doc.nome, "sha256": doc.sha256, **{k: classe[k] for k in ("tipo", "autoridade", "descricao")},
                "datas": doc.datas, "pendencias": doc.pendencias, "n_trechos": len(doc.chunks),
                "tabelas": [t.nome for t in doc.tabelas]}
        catalogo.append(info)
        for c in doc.chunks:
            chunks.append({**asdict(c), "tipo": classe["tipo"], "autoridade": classe["autoridade"]})
        tabelas += [asdict(t) for t in doc.tabelas]

    # Publica uma versão nova do índice.
    versao = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]  # único mesmo com duas ingestões no mesmo segundo
    destino = raiz / versao
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "catalogo.json").write_text(_json(catalogo), encoding="utf-8")
    (destino / "chunks.json").write_text(_json(chunks), encoding="utf-8")
    (destino / "tabelas.json").write_text(_json(tabelas), encoding="utf-8")
    colecao = chroma(destino / "chroma").create_collection(COLECAO, metadata={"hnsw:space": "cosine"},
                                                           embedding_function=None)
    if chunks:
        vetores = embedder([texto_para_embedding(c) for c in chunks], etapa="ingestao")
        colecao.add(ids=[c["id"] for c in chunks], embeddings=vetores, documents=[c["texto"] for c in chunks],
                    metadatas=[{"doc": c["doc"], "local": c["local"], "tipo": c["tipo"]} for c in chunks])
    (raiz / "ATUAL.txt").write_text(versao, encoding="utf-8")

    # Remove versões antigas. No Windows/OneDrive a remoção pode falhar por bloqueio momentâneo: tenta de novo;
    # o que sobrar é avisado (e nunca é lido, pois só a versão em ATUAL.txt é usada).
    from chromadb.api.client import SharedSystemClient

    SharedSystemClient.clear_system_cache()  # o Chroma mantém os bancos abertos em cache; no Windows isso impede apagar
    for velha in [p for p in raiz.iterdir() if p.is_dir() and p.name != versao]:
        for _ in range(5):
            shutil.rmtree(velha, ignore_errors=True)
            if not velha.exists():
                break
            time.sleep(0.5)
        else:
            avisos.append(f"versão antiga {velha.name} não pôde ser apagada agora (arquivo em uso); "
                          "ela não é usada e será removida na próxima ingestão.")

    atuais = {d["nome"]: d["sha256"] for d in catalogo}
    return {
        "versao": versao,
        "documentos": len(catalogo),
        "trechos": len(chunks),
        "tabelas": len(tabelas),
        "adicionados": sorted(set(atuais) - set(anterior)),
        "alterados": sorted(n for n in atuais if n in anterior and anterior[n] != atuais[n]),
        "removidos": sorted(set(anterior) - set(atuais)),
        "ignorados_extensao": ignorados,
        "paginas_ocr": [f"{c['doc']} {c['local']}" for c in chunks if c["meta"].get("origem") == "ocr"],
        "avisos": avisos,
    }


def main() -> None:
    from openai import OpenAI

    from . import custos
    from .indice import EmbedderOpenAI
    from .ocr import criar_ocr

    argparse.ArgumentParser(description="Reconstrói a base de conhecimento a partir de documents/.").parse_args()
    if not settings.tem_chave_openai():
        raise SystemExit("OPENAI_API_KEY não configurada no .env (necessária para OCR e embeddings).")
    cliente = OpenAI()
    gasto_antes = custos.gasto_total()
    rel = ingerir(ocr=criar_ocr(settings.DADOS / "cache" / "ocr", cliente, settings.OPENAI_MODEL),
                  embedder=EmbedderOpenAI(cliente, settings.OPENAI_EMBEDDING_MODEL))
    print(f"Índice {rel['versao']}: {rel['documentos']} documentos, {rel['trechos']} trechos, {rel['tabelas']} tabelas.")
    for chave in ("adicionados", "alterados", "removidos", "ignorados_extensao", "paginas_ocr", "avisos"):
        if rel[chave]:
            print(f"- {chave.replace('_', ' ')}:")
            for item in rel[chave]:
                print(f"    {item}")
    print(f"Custo desta ingestão: US$ {custos.gasto_total() - gasto_antes:.5f} "
          f"(acumulado: US$ {custos.gasto_total():.4f} de US$ {custos.limite_usd():.2f}).")


if __name__ == "__main__":
    main()
