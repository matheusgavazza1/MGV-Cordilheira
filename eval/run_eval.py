"""Avaliação das 20 perguntas.

    python -m eval.run_eval                       # roda as perguntas (pago) e gera JSON + relatório
    python -m eval.run_eval --relatorio ARQ.json  # só regera o relatório (grátis), juntando a revisão qualitativa

Saídas em eval/resultados/: resultados_<carimbo>.json e relatorio_<carimbo>.md.
A revisão qualitativa (feita por IA, pendente de confirmação humana) fica em eval/revisao_qualitativa.yaml, no formato  <carimbo>: {<id>: {veredito, nota}}.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import date
from pathlib import Path

import yaml

from cordilheira import custos
from cordilheira.validate import eh_recusa

PASTA = Path(__file__).resolve().parent
RESULTADOS = PASTA / "resultados"
REVISAO = PASTA / "revisao_qualitativa.yaml"


def checar(p: dict, r: dict) -> list[str]:
    """Falhas da checagem automática (lista vazia = passou)."""
    txt = r["resposta"]
    falhas = []
    for padrao in p.get("deve_conter", []):
        if not re.search(padrao, txt, re.I):
            falhas.append(f"faltou /{padrao}/")
    for padrao in p.get("nao_deve_conter", []):
        if re.search(padrao, txt, re.I):
            falhas.append(f"contém proibido /{padrao}/")
    citados = {f["doc"] for f in r["fontes_citadas"] + r.get("fontes_calculo", [])}
    for doc in p.get("fontes_esperadas", []):
        if doc not in citados:
            falhas.append(f"não citou {doc}")
    if p.get("deve_recusar") and not eh_recusa(txt):
        falhas.append("deveria declarar que a informação não está na base")
    if not r["validada"]:
        falhas.append("resposta reprovada pelo validador (não confirmada)")
    return falhas


def rodar() -> Path:
    from cordilheira.chat import criar_assistente

    conjunto = yaml.safe_load((PASTA / "perguntas.yaml").read_text(encoding="utf-8"))
    assistente = criar_assistente()
    assistente.data_ref = date.fromisoformat(conjunto["data_referencia"])
    carimbo = time.strftime("%Y%m%d-%H%M%S")
    saida = []
    gasto_inicio = custos.gasto_total()
    for p in conjunto["perguntas"]:
        custos.checar_orcamento()
        t0 = time.time()
        r = assistente.responder(p["pergunta"])
        r["segundos"] = round(time.time() - t0, 1)
        falhas = checar(p, r)
        saida.append({**p, "resultado": r, "falhas_automaticas": falhas})
        print(f"[{p['id']:>2}] {'OK ' if not falhas else 'FALHOU'} US$ {r['uso'].get('custo_usd', 0):.5f}  {p['pergunta'][:70]}"
              + (f"\n       {falhas}" if falhas else ""))
    RESULTADOS.mkdir(exist_ok=True)
    arq = RESULTADOS / f"resultados_{carimbo}.json"
    arq.write_text(json.dumps({"carimbo": carimbo, "data_referencia": conjunto["data_referencia"],
                               "modelo": assistente.modelo, "custo_execucao_usd": custos.gasto_total() - gasto_inicio,
                               "itens": saida}, ensure_ascii=False, indent=1), encoding="utf-8")
    return arq


def _cel(txt: str) -> str:
    return str(txt).replace("|", "\\|").replace("\n", "<br>")


def relatorio(arq_json: Path) -> Path:
    dados = json.loads(Path(arq_json).read_text(encoding="utf-8"))
    revisoes = (yaml.safe_load(REVISAO.read_text(encoding="utf-8")) or {}) if REVISAO.exists() else {}
    rev = revisoes.get(dados["carimbo"], {}) or {}
    itens = dados["itens"]
    n = len(itens)
    auto_ok = sum(1 for i in itens if not i["falhas_automaticas"])
    humanos = [rev.get(i["id"], {}).get("veredito") for i in itens]
    tot = {k: sum(i["resultado"]["uso"].get(k, 0) for i in itens) for k in ("entrada", "entrada_cache", "saida", "custo_usd", "chamadas")}

    L = [f"# Relatório de avaliação — execução {dados['carimbo']}", "",
         f"- Modelo: `{dados['modelo']}` · data de referência: {dados['data_referencia']} · {n} perguntas",
         f"- Checagem automática: **{auto_ok}/{n}** aprovadas",
         f"- Revisão qualitativa (feita por IA; não confirmada por pessoa): **{sum(1 for h in humanos if h == 'correta')}/{n}** corretas, "
         f"{sum(1 for h in humanos if h == 'parcial')} parciais, {sum(1 for h in humanos if h == 'incorreta')} incorretas, "
         f"{sum(1 for h in humanos if not h)} pendentes",
         f"- Tokens: {tot['entrada']:,} de entrada ({tot['entrada_cache']:,} em cache) e {tot['saida']:,} de saída, "
         f"em {tot['chamadas']} chamadas ao LLM",
         f"- Custo do LLM nesta execução: **US$ {tot['custo_usd']:.4f}** (média US$ {tot['custo_usd'] / n:.5f} por pergunta; "
         f"embeddings de consulta à parte, ver custo total da execução: US$ {dados['custo_execucao_usd']:.4f})", "",
         "| # | Categoria | Automática | Revisão (IA) | Tokens (ent./saída) | US$ |", "|---|---|---|---|---|---|"]
    for i in itens:
        u = i["resultado"]["uso"]
        h = rev.get(i["id"], {}).get("veredito") or "pendente"
        L.append(f"| {i['id']} | {i['categoria']} | {'aprovada' if not i['falhas_automaticas'] else 'reprovada'} | {h} | "
                 f"{u.get('entrada', 0)}/{u.get('saida', 0)} | {u.get('custo_usd', 0):.5f} |")
    L.append("")
    for i in itens:
        r = i["resultado"]
        fontes = "<br>".join([f"[{f['id']}] {f['doc']} — {f['local']}" for f in r["fontes_citadas"]] +
                             [f"[{f['id']}] {f['doc']} — {f['local']} (dado de tabela usado no cálculo)"
                              for f in r.get("fontes_calculo", [])]) or "(nenhuma)"
        ferramentas = ", ".join(t["ferramenta"] for t in r["ferramentas"]) or "nenhuma"
        h = rev.get(i["id"], {})
        L += [f"## {i['id']}. {i['pergunta']}", "",
              f"**Categoria:** {i['categoria']}  ", f"**Resposta esperada:** {i['resposta_esperada']}  ",
              f"**Fontes esperadas:** {', '.join(i.get('fontes_esperadas', [])) or '— (deve recusar)'}", "",
              "**Resposta real do chatbot:**", "", "> " + r["resposta"].replace("\n", "\n> "), "",
              f"**Fontes citadas:**<br>{fontes}  ", f"**Ferramentas usadas:** {ferramentas}  ",
              f"**Validador:** {'aprovou' if r['validada'] else 'reprovou'} em {len(r['tentativas'])} tentativa(s)"
              + "".join(f"<br>tentativa {t['tentativa']}: {t['problemas']}" for t in r["tentativas"] if t["problemas"]) + "  ",
              f"**Checagem automática:** {'aprovada' if not i['falhas_automaticas'] else 'reprovada: ' + '; '.join(i['falhas_automaticas'])}  ",
              f"**Revisão qualitativa (IA):** {h.get('veredito', 'pendente')}" + (f" — {h['nota']}" if h.get("nota") else ""), ""]
    md = RESULTADOS / f"relatorio_{dados['carimbo']}.md"
    md.write_text("\n".join(L), encoding="utf-8")
    return md


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--relatorio", help="regera só o relatório a partir de um resultados_*.json")
    a = ap.parse_args()
    arq = Path(a.relatorio) if a.relatorio else rodar()
    print("Relatório:", relatorio(arq))
    print(f"Gasto acumulado do projeto: US$ {custos.gasto_total():.4f} de US$ {custos.limite_usd():.2f}")


if __name__ == "__main__":
    main()
