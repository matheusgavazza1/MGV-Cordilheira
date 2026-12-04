"""Gera o material de revisão pessoal de uma rodada de avaliação (sem chamar a API).

    python -m eval.gerar_revisao eval/resultados/resultados_<carimbo>.json

Saídas, ao lado do JSON:
  - revisao_<carimbo>.md   : leitura completa (pergunta, resposta obtida, esperada, fontes, classificações)
  - revisao_<carimbo>.xlsx : uma linha por pergunta, com colunas em branco para a classificação do revisor humano
A classificação "IA" vem de eval/revisao_qualitativa.yaml e NÃO é revisão humana.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

REVISAO = Path(__file__).parent / "revisao_qualitativa.yaml"


def _fontes(lista: list[dict]) -> list[str]:
    return [f"[{f['id']}] {f['doc']} — {f['local']}" for f in lista]


def linhas(arq: Path) -> tuple[dict, list[dict]]:
    dados = json.loads(arq.read_text(encoding="utf-8"))
    rev = (yaml.safe_load(REVISAO.read_text(encoding="utf-8")) or {}).get(dados["carimbo"], {}) if REVISAO.exists() else {}
    saida = []
    for i in dados["itens"]:
        r, ia = i["resultado"], rev.get(i["id"], {})
        saida.append({
            "id": i["id"], "categoria": i["categoria"], "pergunta": i["pergunta"],
            "resposta_obtida": r["resposta"], "resposta_esperada": i["resposta_esperada"],
            "fontes_citadas": _fontes(r.get("fontes_citadas", [])),
            "fontes_calculo": _fontes(r.get("fontes_calculo", [])),
            "fontes_esperadas": i.get("fontes_esperadas", []),
            "automatica": "aprovada" if not i["falhas_automaticas"] else "reprovada: " + "; ".join(i["falhas_automaticas"]),
            "validador": "aprovada" if r.get("validada") else "reprovada",
            "ia": ia.get("veredito", "pendente"), "ia_nota": ia.get("nota", ""),
        })
    return dados, saida


def markdown(dados: dict, itens: list[dict]) -> str:
    L = [f"# Revisão pessoal — rodada {dados['carimbo']}",
         "",
         f"Modelo `{dados['modelo']}` · data de referência {dados['data_referencia']} · 20 perguntas · custo da rodada "
         f"US$ {dados['custo_execucao_usd']:.4f}.",
         "",
         "**Como usar:** leia cada resposta contra a resposta esperada e as fontes, e registre sua classificação "
         "(correta / parcial / incorreta) na planilha `.xlsx` gerada junto com este arquivo.",
         "",
         "> A coluna **Classificação IA** foi preenchida pelo assistente de desenvolvimento (Claude). Ela **não é** "
         "revisão humana e serve só como ponto de partida.",
         "",
         "| # | Categoria | Automática | Classificação IA | Sua classificação |", "|---|---|---|---|---|"]
    L += [f"| {i['id']} | {i['categoria']} | {i['automatica'].split(':')[0]} | {i['ia']} | ☐ |" for i in itens]
    for i in itens:
        L += ["", "---", "", f"## {i['id']}. {i['pergunta']}", "",
              f"*Categoria:* {i['categoria']} · *Checagem automática:* {i['automatica']} · *Validador:* {i['validador']}", "",
              "**Resposta obtida**", "", *[f"> {l}" if l else ">" for l in i["resposta_obtida"].splitlines()], "",
              "**Resposta esperada (gabarito)**", "", f"> {i['resposta_esperada']}", "",
              "**Fontes citadas na resposta**", "", *([f"- {f}" for f in i["fontes_citadas"]] or ["- (nenhuma)"])]
        if i["fontes_calculo"]:
            L += ["", "**Linhas de tabela usadas nos cálculos**", "", *[f"- {f}" for f in i["fontes_calculo"]]]
        L += ["", f"**Fontes esperadas:** {', '.join(i['fontes_esperadas']) or '(recusa esperada)'}", "",
              f"**Classificação IA (não humana):** {i['ia']}" + (f" — {i['ia_nota']}" if i["ia_nota"] else ""), "",
              "**Sua classificação:** ☐ correta ☐ parcial ☐ incorreta — comentário: ______________________"]
    return "\n".join(L) + "\n"


def planilha(itens: list[dict], destino: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Revisão"
    cab = ["#", "Categoria", "Pergunta", "Resposta obtida", "Resposta esperada", "Fontes citadas",
           "Linhas de tabela (cálculo)", "Fontes esperadas", "Checagem automática", "Classificação IA (não humana)",
           "Nota da IA", "Sua classificação", "Seu comentário"]
    ws.append(cab)
    for i in itens:
        ws.append([i["id"], i["categoria"], i["pergunta"], i["resposta_obtida"], i["resposta_esperada"],
                   "\n".join(i["fontes_citadas"]), "\n".join(i["fontes_calculo"]), "\n".join(i["fontes_esperadas"]),
                   i["automatica"], i["ia"], i["ia_nota"], "", ""])
    larguras = [5, 18, 40, 80, 55, 45, 40, 28, 22, 16, 40, 18, 40]
    for col, w in zip("ABCDEFGHIJKLM", larguras):
        ws.column_dimensions[col].width = w
    for linha in ws.iter_rows(min_row=2):
        for c in linha:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F5F63")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for c in ws["L"][1:]:
        c.fill = PatternFill("solid", fgColor="FFF4D6")
    dv = DataValidation(type="list", formula1='"correta,parcial,incorreta"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"L2:L{len(itens) + 1}")
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(destino)


def main() -> None:
    arq = Path(sys.argv[1])
    dados, itens = linhas(arq)
    base = arq.parent / f"revisao_{dados['carimbo']}"
    base.with_suffix(".md").write_text(markdown(dados, itens), encoding="utf-8")
    planilha(itens, base.with_suffix(".xlsx"))
    print("Gerados:", base.with_suffix(".md"), "e", base.with_suffix(".xlsx"))


if __name__ == "__main__":
    main()
