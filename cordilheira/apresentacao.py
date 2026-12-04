"""Formatação das respostas para leitura humana (interface e CLI). Funções puras, sem Streamlit: testáveis.

- Nomes amigáveis dos documentos (o nome original do arquivo continua disponível nos detalhes).
- Citações internas [S#] viram números sequenciais 1, 2, 3 na ordem em que aparecem no texto.
- Referências agrupadas por documento, preservando todas as localizações (página, seção, aba, linha).
- Status da resposta: conferida com os documentos, informação ausente da base ou não confirmada.
- Tabela do orçamento gerada a partir do resultado da ferramenta (determinística, não depende do LLM).
"""
from __future__ import annotations

import re
from datetime import date

from .datas import br
from .validate import _CITACAO, _ID, FRASES_RECUSA

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
_CITACOES = re.compile(f"(?:{_CITACAO.pattern})+")  # mesma regra do validador; citações vizinhas formam um grupo


# --------------------------------------------------------------------------- documentos

def _mes_ano(iso: str | None) -> str:
    if not iso or not re.match(r"\d{4}-\d{2}", iso):
        return ""
    return f"{MESES[int(iso[5:7]) - 1]} de {iso[:4]}"


def nome_amigavel(doc: str, catalogo: list[dict], fontes_cfg: dict | None = None) -> str:
    """'Politica_Comercial_v3.docx' -> 'Política Comercial v3 · outubro de 2026'. O rótulo vem de config/fontes.yaml (tipo),
    a versão do nome do arquivo e o mês da data do documento ou do início da vigência."""
    entrada = next((d for d in catalogo if d["nome"] == doc), {})
    rotulo = next((t.get("rotulo") for t in (fontes_cfg or {}).get("tipos", []) if t.get("tipo") == entrada.get("tipo")), None)
    base = re.sub(r"\.[^.]+$", "", doc)
    if not rotulo:
        rotulo = re.sub(r"[_\-]+", " ", re.sub(r"[_\-]?v\d+$", "", base, flags=re.I)).strip()
    versao = re.search(r"[_\-]v(\d+)$", base, re.I)
    if versao:
        rotulo += f" v{versao.group(1)}"
    datas = entrada.get("datas", {})
    quando = _mes_ano(datas.get("data_documento") or datas.get("vigencia_inicio"))
    return f"{rotulo} · {quando}" if quando else rotulo


def local_amigavel(local: str) -> str:
    """'aba Preços, linha 7' -> 'Aba Preços · linha 7'; 'p. 5 (seção 5. Prazos) [transcrição OCR]' ->
    'Página 5 · seção 5. Prazos · transcrição OCR'; 'pergunta 1: "..."' -> 'Pergunta 1'."""
    txt = local.strip()
    ocr = "[transcrição OCR]" in txt
    txt = txt.replace("[transcrição OCR]", "").strip()
    txt = re.sub(r'^pergunta (\d+):.*$', r"pergunta \1", txt, flags=re.S)
    txt = re.sub(r"^p\. (\d+)", r"página \1", txt)
    txt = re.sub(r"\s*\((seção [^)]*)\)", r" · \1", txt)
    txt = re.sub(r"^(aba [^,]+),\s*", r"\1 · ", txt)
    txt = re.sub(r"^(página \d+), (tabela)", r"\1 · \2", txt)
    txt = re.sub(r"(\d+)-(\d+)", "\\1–\\2", txt)
    if ocr:
        txt += " · transcrição OCR"
    return txt[:1].upper() + txt[1:]


def vigencia_texto(entrada: dict) -> str:
    """Datas do documento para o usuário, sempre DD/MM/AAAA (ou mês por extenso quando o documento só informa o mês)."""
    d = entrada.get("datas", {})
    ini, fim, emissao = d.get("vigencia_inicio"), d.get("vigencia_fim"), d.get("data_documento")
    partes = []
    if ini and fim:
        partes.append(f"Validade: {br(ini)} a {br(fim)}")
    elif ini:
        partes.append(f"Vigência a partir de {br(ini)}")
    if emissao:
        partes.append(f"emitido em {br(emissao)}" if len(emissao) == 10 else f"data do documento: {_mes_ano(emissao)}")
    texto = " · ".join(partes) or "Sem data de vigência no documento"
    return texto[:1].upper() + texto[1:]


def situacao_curta(entrada: dict, ref: date) -> tuple[str, str]:
    """(código, rótulo) da vigência de um documento na data de referência."""
    d, hoje = entrada.get("datas", {}), ref.isoformat()
    ini, fim = d.get("vigencia_inicio"), d.get("vigencia_fim")
    if fim and hoje > fim:
        return "vencido", "Vencido"
    if ini and hoje < ini:
        return "futuro", "Ainda não vigente"
    if ini or fim:
        return "vigente", "Vigente"
    return "referencia", "Sem vigência"


# --------------------------------------------------------------------------- citações e referências

def numerar_citacoes(texto: str, ids_validos) -> tuple[str, dict[str, int]]:
    """Troca [S3][S9] / [S3, S9] por marcadores numerados ⟦1,2⟧ na ordem de aparição.
    Devolve o texto com marcadores e o mapa S# -> número. IDs inexistentes são descartados."""
    validos, numeros = set(ids_validos), {}

    def trocar(m: re.Match) -> str:
        ids = [s for s in _ID.findall(m.group(0)) if s in validos]
        nums = []
        for s in ids:
            numeros.setdefault(s, len(numeros) + 1)
            if numeros[s] not in nums:
                nums.append(numeros[s])
        return f"⟦{','.join(map(str, nums))}⟧" if nums else ""

    return _CITACOES.sub(trocar, texto), numeros


def referencias(resultado: dict, numeros: dict[str, int], catalogo: list[dict], fontes_cfg: dict | None = None) -> list[dict]:
    """Fontes agrupadas por documento, na ordem do primeiro número citado. Linhas de tabela usadas só no cálculo
    (não citadas no texto) recebem os números seguintes e a marca 'calculo'."""
    proximo = max(numeros.values(), default=0)
    itens = []
    for f in resultado.get("fontes_citadas", []):
        if f["id"] in numeros:
            itens.append({**f, "n": numeros[f["id"]], "calculo": False})
    for f in resultado.get("fontes_calculo", []):
        if f["id"] not in numeros:
            proximo += 1
            itens.append({**f, "n": proximo, "calculo": True})
    grupos: dict[str, dict] = {}
    for it in sorted(itens, key=lambda i: i["n"]):
        g = grupos.setdefault(it["doc"], {"doc": it["doc"], "nome": nome_amigavel(it["doc"], catalogo, fontes_cfg), "itens": []})
        g["itens"].append({"id": it["id"], "n": it["n"], "local": local_amigavel(it["local"]),
                           "local_original": it["local"], "trecho": it.get("trecho", ""), "calculo": it["calculo"]})
    return list(grupos.values())


def amigavel_em_texto(texto: str, catalogo: list[dict], fontes_cfg: dict | None = None) -> str:
    """Troca nomes de arquivo por nomes amigáveis em avisos e premissas (o original segue nos detalhes das fontes)."""
    for d in sorted(catalogo, key=lambda d: -len(d["nome"])):
        texto = texto.replace(d["nome"], nome_amigavel(d["nome"], catalogo, fontes_cfg))
    return texto


# --------------------------------------------------------------------------- status

def eh_recusa_principal(texto: str) -> bool:
    """A resposta PRINCIPAL é uma recusa (frase de recusa no início), e não uma ressalva no meio do texto."""
    inicio = texto.strip().lower()[:200]
    return any(f in inicio for f in FRASES_RECUSA)


def status_resposta(resultado: dict) -> tuple[str, str]:
    """'verificada' só quando há fontes que sustentam uma resposta factual. Recusa não recebe selo de verificação."""
    if not resultado.get("validada"):
        return "nao_confirmada", "Não confirmada nos documentos"
    texto = resultado.get("texto") or resultado.get("resposta", "")
    if not resultado.get("fontes_citadas") or eh_recusa_principal(texto):
        return "sem_evidencia", "Informação não encontrada na base"
    return "verificada", "Conferida com os documentos citados"


# --------------------------------------------------------------------------- texto

_DESTAQUE = re.compile(
    r"R\$\s?\d{1,3}(?:\.\d{3})*(?:,\d{2})?"                      # R$ 1.234,56
    r"|\b\d+(?:,\d+)?\s?%"                                         # 6% / 2,5%
    r"|\b\d+\s+a\s+\d+\s+dias\s+úteis|\b\d+\s+dias\s+(?:úteis|corridos)")  # 27 a 30 dias úteis / 15 dias corridos


def formatar_resposta(texto: str, ids_validos, rotulos: dict[str, str] | None = None) -> tuple[str, dict[str, int]]:
    """Texto do LLM -> markdown seguro com valores destacados e citações numeradas.
    Cada citação é um selo em linha (<span class="cit">), com o nome da fonte no título (aparece ao passar o mouse).
    rotulos: S# -> 'Documento · localização'. Qualquer HTML vindo do LLM é escapado."""
    marcado, numeros = numerar_citacoes(texto, ids_validos)
    id_de = {n: s for s, n in numeros.items()}
    seguro = marcado.replace("&", "&amp;").replace("<", "&lt;")
    seguro = _DESTAQUE.sub(lambda m: f'<span class="hl">{m.group(0)}</span>', seguro)

    def selo(m: re.Match) -> str:
        nums = [int(n) for n in m.group(1).split(",")]
        titulo = "; ".join(f"{n}. {(rotulos or {}).get(id_de.get(n, ''), 'fonte')}" for n in sorted(set(nums)))
        titulo = titulo.replace('"', "&quot;").replace("<", "&lt;")
        return '<span class="cits" title="' + titulo + '">' + "".join(
            f'<span class="cit">{r}</span>' for r in faixas(nums)) + "</span>"

    seguro = re.sub(r"\s*⟦([\d,]+)⟧", selo, seguro)
    return seguro, numeros


def faixas(numeros: list[int]) -> list[str]:
    """[1,2,3,4,7] -> ['1–4', '7']: sequências de 3 ou mais viram intervalo (menos marcadores, mesma informação)."""
    ordem, saida, i = sorted(set(numeros)), [], 0
    while i < len(ordem):
        j = i
        while j + 1 < len(ordem) and ordem[j + 1] == ordem[j] + 1:
            j += 1
        saida += [f"{ordem[i]}–{ordem[j]}"] if j - i >= 2 else [str(n) for n in ordem[i:j + 1]]
        i = j + 1
    return saida


def sem_citacoes(texto: str) -> str:
    """Texto limpo (sem [S#]) para histórico e exportação."""
    return re.sub(r"\s*" + _CITACOES.pattern, "", texto)


# --------------------------------------------------------------------------- orçamento

CABECALHO_ORCAMENTO = ("Produto / SKU", "Quantidade", "Preço base", "Reajuste", "Preço unitário", "Total")


def calculo_efetivo(orc: dict | None) -> bool:
    """Há conta de fato (e não só a repetição de um valor informado)? Reajuste, desconto, frete ou vários itens."""
    if not orc:
        return False
    itens = orc.get("itens", [])
    desconto = not str(orc.get("desconto") or "nenhum").startswith("nenhum")
    return (len(itens) > 1 or desconto or bool((orc.get("frete") or {}).get("valor"))
            or any(i.get("reajuste") not in (None, "nenhum") for i in itens))


def prazo_efetivo(prazo: dict | None) -> bool:
    """Prazo com soma de lead time (conta de fato); só transporte é leitura direta da tabela."""
    return bool(prazo) and "lead time" in str(prazo.get("memoria_de_calculo", ""))


def tabela_orcamento_md(orc: dict) -> str:
    """Tabela markdown do orçamento, montada só com o resultado da ferramenta."""
    linhas = [f"| {' | '.join(CABECALHO_ORCAMENTO)} |", "|---|---:|---:|---:|---:|---:|"]
    for i in orc.get("itens", []):
        linhas.append(f"| {i['sku']} | {i['quantidade']} | {i['preco_base']} | {i['reajuste']} | {i['preco_unitario']} | {i['total']} |")
    resumo = [("Subtotal", orc.get("subtotal"))]
    if orc.get("desconto") and not str(orc["desconto"]).startswith("nenhum"):
        resumo.append(("Desconto", orc["desconto"]))
    fr = orc.get("frete") or {}
    if fr.get("valor"):
        resumo.append((f"Frete ({fr['modalidade']})", fr["valor"]))
    elif fr.get("modalidade"):
        resumo.append(("Frete", fr["modalidade"]))
    resumo.append(("**Total**", f"**{orc.get('total')}**"))
    linhas += [f"| {k} | | | | | {v} |" for k, v in resumo]
    return "\n".join(linhas)


def resumo_orcamento(orc: dict) -> list[tuple[str, str]]:
    """Linhas de resumo (rótulo, valor) para a tabela da interface."""
    saida = [("Subtotal", orc.get("subtotal", ""))]
    desc = str(orc.get("desconto") or "")
    if desc and not desc.startswith("nenhum"):
        rotulo, _, valor = desc.rpartition(" = ")
        saida.append((f"Desconto {rotulo}", f"− {valor}"))
    fr = orc.get("frete") or {}
    if fr.get("valor"):
        saida.append((f"Frete ({fr.get('modalidade')})", fr["valor"]))
    elif fr.get("modalidade"):
        saida.append(("Frete", fr["modalidade"]))
    saida.append(("Total", str(orc.get("total", ""))))
    return saida
