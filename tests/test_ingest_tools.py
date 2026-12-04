"""Ingestão (adicionar/substituir/remover), ferramentas e validador, SEM API: embedder e OCR falsos.
Tudo acontece em cópias numa pasta temporária; documents/ nunca é alterada."""
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from cordilheira.indice import Indice, tokens
from cordilheira.ingest import ingerir
from cordilheira.tools import Ferramentas, RegistroFontes
from cordilheira.validate import validar_resposta

DOCS = Path(__file__).resolve().parent.parent / "documents"
# OCR FALSO (sintético) só para exercitar o mecanismo; o conteúdo real vem do OCR verificado em data/cache.
OCR_FALSO = "# 5. Prazos de entrega\n| Região / Estado | Prazo (dias úteis) |\n|---|---|\n| Nordeste (todos os estados) | 7 a 10 |"


def embedder_falso(textos, etapa=None):
    """Saco de palavras em 64 dimensões: determinístico e gratuito."""
    vetores = []
    for t in textos:
        v = [0.0] * 64
        for tok in tokens(t):
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % 64] += 1.0
        vetores.append(v)
    return vetores


@pytest.fixture()
def ambiente(tmp_path):
    docs = tmp_path / "documents"
    shutil.copytree(DOCS, docs)
    dados = tmp_path / "data"
    ingerir(docs, dados, ocr=lambda caminho, pagina: OCR_FALSO, embedder=embedder_falso)
    return docs, dados


def _ids_docs(dados):
    idx = Indice(embedder_falso, dados)
    return idx, {c["doc"] for c in idx.chunks}, idx.colecao.count()


def test_ingestao_completa(ambiente):
    _, dados = ambiente
    idx, docs, n_vetores = _ids_docs(dados)
    assert len(docs) == 5 and n_vetores == len(idx.chunks)
    assert any(c["meta"].get("origem") == "ocr" for c in idx.chunks)
    assert idx.buscar("ST-500-25", k=1)[0]["doc"] == "Tabela_Precos_Nov2026.xlsx"


def test_remover_documento_some_do_indice(ambiente):
    docs, dados = ambiente
    (docs / "Comunicado_Reajuste.txt").unlink()
    rel = ingerir(docs, dados, ocr=lambda c, p: OCR_FALSO, embedder=embedder_falso)
    assert rel["removidos"] == ["Comunicado_Reajuste.txt"]
    idx, nomes, n_vetores = _ids_docs(dados)
    assert "Comunicado_Reajuste.txt" not in nomes and n_vetores == len(idx.chunks)
    assert all(r["doc"] != "Comunicado_Reajuste.txt" for r in idx.buscar("reajuste resina stretch dezembro", k=10))
    assert [p.name for p in (dados / "indice").iterdir() if p.is_dir()] == [rel["versao"]]  # versão antiga apagada


def test_substituir_documento_nao_deixa_texto_antigo(ambiente):
    docs, dados = ambiente
    (docs / "FAQ_site.html").write_text(
        "<html><body><h2>Qual o valor mínimo?</h2><p>Pedido mínimo de R$ 9.999,00.</p></body></html>", encoding="utf-8")
    rel = ingerir(docs, dados, ocr=lambda c, p: OCR_FALSO, embedder=embedder_falso)
    assert rel["alterados"] == ["FAQ_site.html"]
    idx, _, _ = _ids_docs(dados)
    faq = " ".join(c["texto"] for c in idx.chunks if c["doc"] == "FAQ_site.html")
    assert "9.999,00" in faq and "1.500,00" not in faq


def test_adicionar_documento_e_aviso_de_classificacao(ambiente):
    docs, dados = ambiente
    (docs / "Circular_Logistica.txt").write_text("Data: 01/12/2026\nNovo horário de retirada: 7h às 15h.", encoding="utf-8")
    (docs / "planilha.csv").write_text("a,b", encoding="utf-8")
    rel = ingerir(docs, dados, ocr=lambda c, p: OCR_FALSO, embedder=embedder_falso)
    assert rel["adicionados"] == ["Circular_Logistica.txt"] and rel["ignorados_extensao"] == ["planilha.csv"]
    assert any("Circular_Logistica.txt: sem padrão" in a for a in rel["avisos"])


# --------------------------------------------------------------------------- ferramentas

@pytest.fixture()
def ferramentas(ambiente):
    _, dados = ambiente
    idx = Indice(embedder_falso, dados)
    fontes = RegistroFontes()
    for c in idx.chunks:
        fontes.adicionar(c["doc"], c["local"], c["texto"])
    sid = {c["doc"].split("_")[0]: s for s, c in fontes.itens.items()}  # primeira fonte de cada documento
    return Ferramentas(idx, date(2026, 12, 4), fontes), fontes, sid


def _sid(fontes, doc, trecho_local=""):
    return next(s for s, f in fontes.itens.items() if f["doc"] == doc and trecho_local in f["local"])


def test_reajuste_validado_contra_comunicado(ferramentas):
    f, fontes, _ = ferramentas
    com = _sid(fontes, "Comunicado_Reajuste.txt")
    r = f.calcular_orcamento([{"sku": "ST-AUT-750-23", "quantidade": 1}, {"sku": "SL-200-PT", "quantidade": 1}],
                             data_faturamento="2026-12-10",
                             reajuste={"pct": 6, "skus": ["ST-AUT-750-23"], "fonte": com})
    assert r["itens"][0]["preco_unitario"] == "R$ 295,74"
    assert r["itens"][1]["preco_unitario"] == "R$ 89,50"  # SKU fora da lista do reajuste
    assert any("NÃO há na base tabela de preços oficial vigente" in a for a in r["alertas"])
    assert any(d["documento"] == "Comunicado_Reajuste.txt" for d in r["documentos_posteriores_vigentes"])


def test_tabela_vencida_exige_decisao_sobre_documento_posterior(ferramentas):
    f, fontes, _ = ferramentas
    com = _sid(fontes, "Comunicado_Reajuste.txt")
    r = f.calcular_orcamento([{"sku": "SL-200-PT", "quantidade": 1}], data_faturamento="2026-12-10")
    assert "CÁLCULO BLOQUEADO" in r["erro"] and r["documentos_posteriores_vigentes"]
    r = f.calcular_orcamento([{"sku": "SL-200-PT", "quantidade": 1}], data_faturamento="2026-12-10",
                             sem_reajuste={"motivo": "Os demais produtos não mudam.", "fonte": com})
    assert r["itens"][0]["preco_unitario"] == "R$ 89,50"
    assert any("Preços mantidos sem reajuste" in a for a in r["alertas"])


def test_reajuste_inventado_e_recusado(ferramentas):
    f, fontes, _ = ferramentas
    com = _sid(fontes, "Comunicado_Reajuste.txt")
    r = f.calcular_orcamento([{"sku": "ST-500-20", "quantidade": 1}],
                             reajuste={"pct": 8, "skus": ["ST-500-20"], "fonte": com})
    assert "erro" in r and "8 não aparece no texto de " + com in r["erro"]  # recusado, mesmo existindo "8h" em outro trecho
    r = f.calcular_orcamento([{"sku": "ST-500-20", "quantidade": 1}],
                             reajuste={"pct": 7.5, "skus": ["ST-500-20"], "fonte": com})
    assert "erro" in r and "buscar_documentos" in r["erro"]  # número inexistente na base
    r = f.calcular_orcamento([{"sku": "ST-500-20", "quantidade": 1}],
                             reajuste={"pct": 6, "skus": ["ST-500-20"], "fonte": "Comunicado_Reajuste.txt"})
    assert "erro" in r and "inválida" in r["erro"] and com in r["erro"]  # aponta onde o número está


def test_tabela_vigente_sem_aviso(ferramentas):
    f, _, _ = ferramentas
    r = f.calcular_orcamento([{"sku": "SL-200-PT", "quantidade": 2}], data_faturamento="2026-11-15")
    assert r["total"] == "R$ 179,00" and not r["alertas"]
    assert r["frete"]["modalidade"].startswith("não calculado (UF não informada)")


def test_frete_es_e_uf_fora_da_tabela(ferramentas):
    f, fontes, _ = ferramentas
    pol = _sid(fontes, "Politica_Comercial_v3.docx", "4. Frete")
    es = f.calcular_orcamento([{"valor": 8000}], uf="ES", limite_cif={"valor": 15000, "fonte": pol})
    assert es["frete"] == {"modalidade": "cobrado", "valor": "R$ 320,00"} and es["fontes_das_linhas_de_tabela"]
    mt = f.calcular_orcamento([{"valor": 6000}], uf="MT", limite_cif={"valor": 15000, "fonte": pol})
    assert mt["frete"]["valor"] is None and any("MT não consta" in a for a in mt["alertas"])


def test_prazo_com_lead_time_e_aviso_de_estoque(ferramentas):
    f, fontes, _ = ferramentas
    p5 = _sid(fontes, "Manual_Atendimento_Cordilheira.pdf", "p. 5")
    r = f.calcular_prazo(7, 10, p5, sku="SC-4050", data_faturamento="2026-11-20")
    assert r["prazo_dias_uteis"] == "27 a 30"
    assert any("NÃO confirma a disponibilidade atual" in a for a in r["alertas"])
    assert "erro" in f.calcular_prazo(7, 11, p5)  # 11 não está na fonte


def test_avisos_ao_vendedor_estimativas_e_impostos(ferramentas):
    """Dezembro com dados de novembro: preço, frete e estoque aparecem como ESTIMADOS, em texto comercial;
    a observação 'sem impostos' vem do próprio documento, com fonte citável."""
    f, fontes, _ = ferramentas
    com = _sid(fontes, "Comunicado_Reajuste.txt")
    r = f.calcular_orcamento([{"sku": "ST-500-30", "quantidade": 50}], data_faturamento="2026-12-07", uf="PR",
                             reajuste={"pct": 6, "skus": ["ST-500-30"], "fonte": com})
    assert any(a.startswith("Valores estimados") and "04/12" not in a and "07/12/2026" in a for a in r["avisos_usuario"])
    assert any(a.startswith("Frete estimado") and "PR" in a for a in r["avisos_usuario"])
    assert not any("informe isso ao usuário" in a or "NÃO" in a for a in r["avisos_usuario"])  # sem instrução interna
    imp = r["valores_sem_impostos"]
    assert "sem impostos" in imp["texto"] and imp["fonte"] in r["fontes_das_linhas_de_tabela"]
    assert fontes.itens[imp["fonte"]]["doc"] == "Tabela_Precos_Nov2026.xlsx"
    # Em novembro (tabela vigente), nada é estimado.
    nov = f.calcular_orcamento([{"sku": "SL-200-PT", "quantidade": 1}], data_faturamento="2026-11-15", uf="PR")
    assert not any("estimad" in a.lower() for a in nov["avisos_usuario"])
    # UF fora da tabela: aviso traz a orientação escrita na própria tabela.
    mt = f.calcular_orcamento([{"valor": 6000}], uf="MT")
    assert any("MT não consta" in a and "consultar o comercial" in a for a in mt["avisos_usuario"])


def test_prazo_avisa_estoque_de_tabela_vencida(ferramentas):
    f, fontes, _ = ferramentas
    p5 = _sid(fontes, "Manual_Atendimento_Cordilheira.pdf", "p. 5")
    r = f.calcular_prazo(7, 10, p5, sku="SC-4050", data_faturamento="2026-12-07")
    assert r["prazo_dias_uteis"] == "27 a 30"
    assert any("não confirma a disponibilidade atual" in a for a in r["avisos_usuario"])
    assert any(a.startswith("Prazo estimado") for a in r["avisos_usuario"])


def test_consultar_tabela_registra_fonte_por_linha(ferramentas):
    f, fontes, _ = ferramentas
    r = f.consultar_tabela("Frete por UF", "UF", "PE")
    assert len(r["linhas"]) == 1 and r["linhas"][0]["ref"] == "aba Frete por UF, linha 12"
    assert fontes.itens[r["linhas"][0]["fonte"]]["local"] == "aba Frete por UF, linha 12"


def test_filtro_por_palavra_inteira_nao_confunde_es_com_nordeste(ambiente):
    """Regressão: 'ES' casava por substring com 'Nordeste (todos os estados)' e gerava prazo inventado para o ES."""
    _, dados = ambiente
    idx = Indice(embedder_falso, dados)
    real = "| Região / Estado | Prazo |\n|---|---|\n| Centro-Oeste (GO, DF, MT, MS) | 5 a 7 |\n| Nordeste (todos os estados) | 7 a 10 |"
    from cordilheira.loaders import tabelas_markdown
    idx.tabelas = [vars(t) for t in tabelas_markdown(real, "Manual_Atendimento_Cordilheira.pdf", "p. 5")]
    f = Ferramentas(idx, date(2026, 12, 4), RegistroFontes())
    r = f.consultar_tabela("p. 5", "Região / Estado", "ES")
    assert r["linhas"] == [] and "não consta" in r["resultado"]
    assert len(f.consultar_tabela("p. 5", "Região / Estado", "MT")["linhas"]) == 1


def test_faixa_aberta_e_fonte_em_varias_linhas(ferramentas):
    """Regressão: 'maximo' artificial na faixa 'a partir de' e regra espalhada em várias linhas de tabela."""
    f, fontes, _ = ferramentas
    linhas = f.consultar_tabela("Descontos por volume")["linhas"]
    ids = ", ".join(l["fonte"] for l in linhas)  # cada linha da tabela é uma fonte separada
    faixas = [{"minimo": 10000, "maximo": 19999.99, "pct": 2}, {"minimo": 20000, "maximo": 49999.99, "pct": 4},
              {"minimo": 50000, "maximo": 999999999, "pct": 6}]
    r = f.calcular_orcamento([{"valor": 25000}], desconto_volume={"faixas": faixas, "fonte": ids})
    assert r["desconto"] == "volume 4% = R$ 1.000,00"


# --------------------------------------------------------------------------- validador da resposta

def test_citacoes_agrupadas():
    from cordilheira.validate import extrair_citacoes

    assert extrair_citacoes("a [S3, S9] b [S1][S3] c [S2; S4]") == ["S3", "S9", "S1", "S2", "S4"]
    fontes = {"S3": {"texto": "R$ 279,00"}, "S9": {"texto": "6%"}}
    assert validar_resposta("Base R$ 279,00 e reajuste de 6% [S3, S9].", fontes, []) == []

def test_validador_de_resposta():
    fontes = {"S1": {"texto": "O pedido mínimo é de R$ 2.000,00 por nota fiscal."}}
    assert validar_resposta("O pedido mínimo é R$ 2.000,00 [S1].", fontes, []) == []
    assert validar_resposta("O pedido mínimo é R$ 2.500,00 [S1].", fontes, [])          # número inventado
    assert validar_resposta("O pedido mínimo é R$ 2.000,00 [S7].", fontes, [])          # citação inexistente
    assert validar_resposta("O pedido mínimo é R$ 2.000,00.", fontes, [])               # sem citação
    assert validar_resposta("Não encontrei essa informação na base de documentos.", fontes, []) == []
    assert validar_resposta("Vigente desde 2026-10-01 [S1]: R$ 2.000,00.", fontes, []) == []  # data ISO não é valor
