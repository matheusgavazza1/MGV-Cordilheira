"""Loaders sobre os documentos reais (somente leitura) + casos genéricos em pasta temporária."""
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from cordilheira.loaders import carregar, extrair_datas, tabelas_markdown

DOCS = Path(__file__).resolve().parent.parent / "documents"


@pytest.fixture(scope="module")
def manual():
    return carregar(DOCS / "Manual_Atendimento_Cordilheira.pdf")


@pytest.fixture(scope="module")
def politica():
    return carregar(DOCS / "Politica_Comercial_v3.docx")


@pytest.fixture(scope="module")
def tabela():
    return carregar(DOCS / "Tabela_Precos_Nov2026.xlsx")


def _chunk(doc, trecho_local):
    return next(c for c in doc.chunks if trecho_local in c.local)


# --------------------------------------------------------------------------- PDF

def test_pdf_pagina_5_sem_texto_vira_pendencia_e_nao_e_indexada(manual):
    paginas = [c.meta["pagina"] for c in manual.chunks]
    assert paginas == [1, 2, 3, 4, 6, 7, 8]
    assert any("p. 5" in p and "OCR pendente" in p for p in manual.pendencias)


def test_pdf_localizacao_e_tabela_de_contatos_em_linha(manual):
    p2 = _chunk(manual, "p. 2")
    assert "seção 1. Sobre a Cordilheira" in p2.local
    assert "| SAC (telefone) | (11) 2345-6789 | Seg. a sex., 8h às 18h |" in p2.texto


def test_pdf_remove_cabecalho_e_rodape_repetidos(manual):
    for c in manual.chunks:
        assert "Uso interno. Não distribuir a clientes." not in c.texto


def test_pdf_tabela_de_espessura_preserva_linhas(manual):
    p7 = _chunk(manual, "p. 7")
    assert "| 25 micras | de 301 kg a 600 kg | Carga geral |" in p7.texto


def test_pdf_com_ocr_injetado_indexa_pagina_e_extrai_tabela():
    # OCR FALSO (sintético) só para testar o mecanismo; não representa o conteúdo real da p. 5.
    falso = "# 5. Prazos de entrega\nTexto de teste.\n| Região | Prazo |\n|---|---|\n| Região A | 1 a 2 |\n| Região B | 3 a 4 |"
    doc = carregar(DOCS / "Manual_Atendimento_Cordilheira.pdf", ocr=lambda caminho, pagina: falso)
    p5 = _chunk(doc, "p. 5")
    assert p5.meta["origem"] == "ocr"
    assert "seção 5. Prazos de entrega" in p5.local and "OCR" in p5.local
    assert not doc.pendencias
    t = doc.tabelas[0]
    assert t.colunas == ["Região", "Prazo"]
    assert t.linhas[1] == {"Região": "Região B", "Prazo": "3 a 4", "_ref": "p. 5, tabela 1, linha 2"}


# --------------------------------------------------------------------------- DOCX

def test_docx_secoes_por_titulo(politica):
    assert [c.local for c in politica.chunks] == [
        "seção Cabeçalho", "seção 1. Pedido mínimo", "seção 2. Condições de pagamento",
        "seção 3. Descontos por volume", "seção 4. Frete", "seção 5. Trocas e devoluções"]
    assert "R$ 2.000,00 por nota fiscal" in _chunk(politica, "1. Pedido").texto
    assert "não são cumulativos" in _chunk(politica, "3. Descontos").texto


def test_docx_tabela_de_desconto_estruturada(politica):
    t = politica.tabelas[0]
    assert t.colunas == ["Valor do pedido", "Desconto"]
    assert [l["Desconto"] for l in t.linhas] == ["2%", "4%", "6%"]
    assert t.linhas[2]["_ref"] == "seção 3. Descontos por volume, tabela 1, linha 3"


def test_docx_vigencia(politica):
    assert politica.datas["vigencia_inicio"] == "2026-10-01"
    assert "versão 2" in politica.datas["substitui"]


# --------------------------------------------------------------------------- XLSX

def test_xlsx_precos_estruturados_com_referencia_de_linha(tabela):
    precos = next(t for t in tabela.tabelas if t.nome == "Preços")
    por_sku = {l["SKU"]: l for l in precos.linhas}
    assert len(por_sku) == 11
    assert por_sku["ST-500-25"]["Preço (R$)"] == Decimal("64.5")
    assert por_sku["ST-500-25"]["_ref"] == "aba Preços, linha 6"
    assert por_sku["FT-48-45"]["Preço (R$)"] == Decimal("86.4")  # sem ruído de float
    assert por_sku["SC-4050"]["Em estoque?"] == "Não" and por_sku["SC-4050"]["Lead time"] == Decimal(20)
    assert por_sku["ST-500-20"]["Lead time"] is None
    assert "itens com lead time só são faturados" in precos.notas[0]


def test_xlsx_frete_percentual_e_nota(tabela):
    frete = next(t for t in tabela.tabelas if t.nome == "Frete por UF")
    sp = next(l for l in frete.linhas if l["UF"] == "SP")
    assert sp["Frete (% sobre o pedido)"] == Decimal("2.5") and sp["Frete mínimo (R$)"] == Decimal(80)
    assert {l["UF"] for l in frete.linhas} >= {"ES", "PE", "AM"} and "MT" not in {l["UF"] for l in frete.linhas}
    assert "Estados não listados: consultar o comercial" in frete.notas[0]


def test_xlsx_texto_indexado_carrega_vigencia_e_formatacao_br(tabela):
    precos = _chunk(tabela, "aba Preços")
    assert "Válida de 01/11/2026 a 30/11/2026" in precos.texto
    assert "| 6 | ST-500-25 |" in precos.texto and "| 64,50 |" in precos.texto
    assert "| 2 | SP | Sudeste | 2,5% | 80 |" in _chunk(tabela, "aba Frete").texto
    assert tabela.datas["vigencia_inicio"] == "2026-11-01" and tabela.datas["vigencia_fim"] == "2026-11-30"


def test_xlsx_generico_planilha_nova(tmp_path):
    """Uma planilha nova, com outro layout, é lida sem mudar código."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Estoque"
    ws.append(["Posição de estoque em 15/12/2026"])
    ws.append([])
    ws.append(["Código", "Saldo", "Depósito"])
    ws.append(["X-1", 10, "CD1"])
    ws.append(["X-2", 0.1 + 0.2, "CD2"])
    wb.save(tmp_path / "Estoque_Dez.xlsx")
    doc = carregar(tmp_path / "Estoque_Dez.xlsx")
    t = doc.tabelas[0]
    assert t.colunas == ["Código", "Saldo", "Depósito"]
    assert t.linhas[1]["Saldo"] == Decimal("0.3") and t.linhas[1]["_ref"] == "aba Estoque, linha 5"


# --------------------------------------------------------------------------- HTML e TXT

def test_html_um_chunk_por_pergunta_sem_ruido():
    faq = carregar(DOCS / "FAQ_site.html")
    assert len(faq.chunks) == 7
    tudo = "\n".join(c.texto for c in faq.chunks)
    assert "cookies" not in tudo and "Área do cliente" not in tudo
    assert "R$ 1.500,00" in faq.chunks[0].texto
    assert "março de 2025" in faq.chunks[0].texto  # data do rodapé acompanha cada trecho
    assert faq.datas["data_documento"] == "2025-03"


def test_txt_numera_linhas_para_citacao():
    com = carregar(DOCS / "Comunicado_Reajuste.txt")
    assert len(com.chunks) == 1 and com.chunks[0].local == "linhas 1-16"
    assert "[L8] Por conta da alta da resina" in com.chunks[0].texto
    assert com.datas["data_documento"] == "2026-11-18" and com.datas["vigencia_inicio"] == "2026-12-01"


# --------------------------------------------------------------------------- genéricos

def test_extensao_nao_suportada(tmp_path):
    (tmp_path / "x.csv").write_text("a,b", encoding="utf-8")
    assert carregar(tmp_path / "x.csv") is None


def test_extrair_datas_sem_datas():
    assert extrair_datas("texto sem nenhuma data") == {}


def test_tabelas_markdown_ignora_texto_sem_tabela():
    assert tabelas_markdown("só texto\nsem barras", "d", "p. 1") == []
