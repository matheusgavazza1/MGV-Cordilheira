"""Camada de apresentação (interface): nomes amigáveis, citações numeradas, referências, status e orçamento. Sem API."""
from datetime import date

from cordilheira.apresentacao import (amigavel_em_texto, calculo_efetivo, faixas, formatar_resposta, prazo_efetivo,
                                      vigencia_texto, local_amigavel, nome_amigavel, numerar_citacoes,
                                      referencias, resumo_orcamento, situacao_curta, status_resposta,
                                      tabela_orcamento_md)
from cordilheira.chat import NAO_CONFIRMADO, Assistente
from cordilheira.settings import carregar_fontes

CATALOGO = [
    {"nome": "Politica_Comercial_v3.docx", "tipo": "politica_comercial", "datas": {"vigencia_inicio": "2026-10-01"}},
    {"nome": "FAQ_site.html", "tipo": "faq_site", "datas": {"data_documento": "2025-03"}},
    {"nome": "Tabela_Precos_Nov2026.xlsx", "tipo": "tabela_precos",
     "datas": {"vigencia_inicio": "2026-11-01", "vigencia_fim": "2026-11-30"}},
    {"nome": "Comunicado_Reajuste.txt", "tipo": "comunicado_diretoria",
     "datas": {"vigencia_inicio": "2026-12-01", "data_documento": "2026-11-18"}},
    {"nome": "Manual_Atendimento_Cordilheira.pdf", "tipo": "manual_interno", "datas": {"data_documento": "2026-08"}},
]
CFG = carregar_fontes()


def test_nomes_amigaveis_dos_documentos():
    nomes = [nome_amigavel(d["nome"], CATALOGO, CFG) for d in CATALOGO]
    assert nomes == ["Política Comercial v3 · outubro de 2026", "FAQ do site · março de 2025",
                     "Tabela de Preços · novembro de 2026", "Comunicado da Diretoria · novembro de 2026",
                     "Manual de Atendimento · agosto de 2026"]
    assert nome_amigavel("Circular_Logistica.txt", [], CFG) == "Circular Logistica"  # sem classificação: nome do arquivo


def test_localizacoes_amigaveis_preservam_pagina_secao_aba_linha():
    assert local_amigavel("aba Preços, linha 7") == "Aba Preços · linha 7"
    assert local_amigavel("aba Preços, linhas 5-15") == "Aba Preços · linhas 5–15"
    assert local_amigavel("p. 5 (seção 5. Prazos de entrega) [transcrição OCR]") == \
        "Página 5 · seção 5. Prazos de entrega · transcrição OCR"
    assert local_amigavel("p. 5, tabela 1, linha 4") == "Página 5 · tabela 1, linha 4"
    assert local_amigavel("seção 2. Condições de pagamento") == "Seção 2. Condições de pagamento"
    assert local_amigavel('pergunta 1: "Qual o valor mínimo?"') == "Pergunta 1"
    assert local_amigavel("linhas 1-16") == "Linhas 1–16"


def test_situacao_curta():
    ref = date(2026, 12, 4)
    assert situacao_curta(CATALOGO[2], ref)[0] == "vencido"
    assert situacao_curta(CATALOGO[0], ref)[0] == "vigente"
    assert situacao_curta(CATALOGO[1], ref)[0] == "referencia"
    assert situacao_curta(CATALOGO[3], date(2026, 11, 20))[0] == "futuro"


def test_citacoes_numeradas_pela_ordem_de_aparicao():
    texto, mapa = numerar_citacoes("A [S11]. B [S3][S11]. C [S3, S13]. D [S99].", {"S3", "S11", "S13"})
    assert mapa == {"S11": 1, "S3": 2, "S13": 3}
    assert texto == "A ⟦1⟧. B ⟦2,1⟧. C ⟦2,3⟧. D ."  # S99 não existe: descartada


def test_formatar_resposta_destaca_valores_e_escapa_html():
    html, mapa = formatar_resposta("Frete de R$ 320,00 (4%) em 27 a 30 dias úteis [S7]. <script>x</script>", {"S7"})
    assert '<span class="hl">R$ 320,00</span>' in html and '<span class="hl">4%</span>' in html
    assert '<span class="hl">27 a 30 dias úteis</span>' in html
    assert '<span class="cit">1</span>' in html and "[S7]" not in html and "<sup" not in html
    assert "<script>" not in html and "&lt;script>" in html


def test_referencias_agrupadas_por_documento_com_todas_as_localizacoes():
    r = {"fontes_citadas": [{"id": "S2", "doc": "Politica_Comercial_v3.docx", "local": "seção 1. Pedido mínimo", "trecho": "t"},
                            {"id": "S1", "doc": "FAQ_site.html", "local": 'pergunta 1: "x"', "trecho": "t"},
                            {"id": "S5", "doc": "Politica_Comercial_v3.docx", "local": "seção 4. Frete", "trecho": "t"}],
         "fontes_calculo": [{"id": "S9", "doc": "Tabela_Precos_Nov2026.xlsx", "local": "aba Frete por UF, linha 5", "trecho": "t"}]}
    _, mapa = numerar_citacoes("a [S2] b [S1] c [S5]", {"S1", "S2", "S5"})
    grupos = referencias(r, mapa, CATALOGO, CFG)
    assert [g["nome"] for g in grupos] == ["Política Comercial v3 · outubro de 2026", "FAQ do site · março de 2025",
                                           "Tabela de Preços · novembro de 2026"]
    assert [(i["n"], i["local_original"]) for i in grupos[0]["itens"]] == [(1, "seção 1. Pedido mínimo"), (3, "seção 4. Frete")]
    assert grupos[2]["itens"][0] == {"id": "S9", "n": 4, "local": "Aba Frete por UF · linha 5", "local_original": "aba Frete por UF, linha 5",
                                     "trecho": "t", "calculo": True}


def test_status_nao_garante_verificacao_quando_nao_ha_evidencia():
    fonte = [{"id": "S1", "doc": "x", "local": "y"}]
    assert status_resposta({"validada": True, "texto": "O pedido mínimo é R$ 2.000,00 [S1].", "fontes_citadas": fonte})[0] == "verificada"
    # Recusa (com ou sem trecho consultado) não recebe selo de verificação.
    assert status_resposta({"validada": True, "texto": "Não encontrei essa informação na base de documentos.",
                            "fontes_citadas": []})[0] == "sem_evidencia"
    assert status_resposta({"validada": True, "texto": "Não encontrei essa informação na base. A tabela não traz ES [S1].",
                            "fontes_citadas": fonte})[0] == "sem_evidencia"
    assert status_resposta({"validada": False, "texto": NAO_CONFIRMADO, "fontes_citadas": []})[0] == "nao_confirmada"
    # Ressalva no meio de uma resposta factual não a transforma em recusa.
    longa = "O frete é R$ 320,00 [S1]. " + "Detalhe. " * 30 + "O prazo para ES não consta na base."
    assert status_resposta({"validada": True, "texto": longa, "fontes_citadas": fonte})[0] == "verificada"


ORC = {"itens": [{"sku": "ST-500-30", "quantidade": "50", "preco_base": "R$ 71,20", "reajuste": "6%",
                  "preco_unitario": "R$ 75,47", "total": "R$ 3.773,50"},
                 {"sku": "FT-48-45", "quantidade": "10", "preco_base": "R$ 86,40", "reajuste": "nenhum",
                  "preco_unitario": "R$ 86,40", "total": "R$ 864,00"}],
       "subtotal": "R$ 4.637,50", "desconto": "pagamento antecipado 2% = R$ 92,75",
       "frete": {"modalidade": "cobrado", "valor": "R$ 159,07"}, "total": "R$ 4.703,82",
       "premissas": ["Frete calculado sobre o valor após o desconto."]}


def test_tabela_e_resumo_do_orcamento():
    md = tabela_orcamento_md(ORC)
    assert md.startswith("| Produto / SKU | Quantidade | Preço base | Reajuste | Preço unitário | Total |")
    assert "| ST-500-30 | 50 | R$ 71,20 | 6% | R$ 75,47 | R$ 3.773,50 |" in md and "**R$ 4.703,82**" in md
    assert resumo_orcamento(ORC) == [("Subtotal", "R$ 4.637,50"), ("Desconto pagamento antecipado 2%", "− R$ 92,75"),
                                     ("Frete (cobrado)", "R$ 159,07"), ("Total", "R$ 4.703,82")]


def test_resposta_composta_tem_tabela_e_premissas_deterministicas():
    texto = Assistente._compor("O orçamento fica em R$ 4.703,82 [S1].", ORC)
    assert texto.startswith("O orçamento fica em R$ 4.703,82 [S1].")
    assert "| FT-48-45 |" in texto and "Premissas adotadas no cálculo" in texto
    um_item = {**ORC, "itens": ORC["itens"][:1], "premissas": []}
    assert Assistente._compor("Preço R$ 75,47 [S1].", um_item) == "Preço R$ 75,47 [S1]."  # 1 item: sem tabela


def test_avisos_com_nomes_amigaveis():
    aviso = "Valores estimados: a tabela de preços mais recente da base (Tabela_Precos_Nov2026.xlsx, validade 01/11/2026 a 30/11/2026)"
    assert amigavel_em_texto(aviso, CATALOGO, CFG) ==         "Valores estimados: a tabela de preços mais recente da base (Tabela de Preços · novembro de 2026, validade 01/11/2026 a 30/11/2026)"


def test_citacoes_em_sequencia_viram_intervalo():
    assert faixas([3, 1, 2, 4, 7]) == ["1–4", "7"] and faixas([2, 1]) == ["1", "2"]
    html, _ = formatar_resposta("A [S7]. B [S5]. Total R$ 10,00 [S1][S2][S3][S7].", {"S1", "S2", "S3", "S5", "S7"})
    assert html.endswith('<span class="cit">1</span><span class="cit">3–5</span></span>.')  # S7=1, S5=2, S1..S3=3..5


def test_vigencia_dos_documentos_em_dd_mm_aaaa():
    assert vigencia_texto(CATALOGO[0]) == "Vigência a partir de 01/10/2026"          # Política v3 (nunca 10/01/2026)
    assert vigencia_texto(CATALOGO[2]) == "Validade: 01/11/2026 a 30/11/2026"
    assert vigencia_texto(CATALOGO[3]) == "Vigência a partir de 01/12/2026 · emitido em 18/11/2026"
    assert vigencia_texto(CATALOGO[1]) == "Data do documento: março de 2025"


def test_citacao_com_nome_da_fonte_ao_passar_o_mouse():
    html, _ = formatar_resposta("Mínimo R$ 2.000,00 [S2].", {"S2"}, {"S2": "Política Comercial v3 · Seção 1"})
    assert 'title="1. Política Comercial v3 · Seção 1"' in html


def test_memoria_so_com_calculo_efetivo():
    assert calculo_efetivo(ORC)  # reajuste, desconto e frete
    so_valor = {"itens": [{"sku": "valor informado", "reajuste": "nenhum"}], "desconto": "nenhum 0% = R$ 0,00",
                "frete": {"modalidade": "não calculado (UF não informada)", "valor": None}}
    assert not calculo_efetivo(so_valor) and not calculo_efetivo(None)
    assert prazo_efetivo({"memoria_de_calculo": "lead time 20 + transporte 7 a 10 dias úteis = 27 a 30 dias úteis"})
    assert not prazo_efetivo({"memoria_de_calculo": "transporte 1 a 2 dias úteis"})
