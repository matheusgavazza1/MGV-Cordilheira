"""Regressão de datas: formato brasileiro, nada de leitura americana, vigência na data de faturamento. Sem API."""
from datetime import date

import pytest

from cordilheira.datas import br, datas_no_texto, invertida, ler_data
from cordilheira.prompts import data_br, situacao

from test_ingest_tools import _sid, ambiente, ferramentas  # noqa: F401  (fixtures reaproveitadas)


def test_formatacao_sempre_dd_mm_aaaa():
    assert br("2026-10-01") == "01/10/2026"  # Política v3: vigente desde 01/10/2026 (nunca 10/01/2026)
    assert br("2026-12-01") == "01/12/2026"  # Comunicado: a partir de 01/12/2026
    assert br(date(2026, 12, 7)) == "07/12/2026" and br("2025-03") == "03/2025"
    assert data_br("2026-10-01") == "01/10/2026"


def test_leitura_brasileira_nunca_americana():
    assert ler_data("10/12/2026") == date(2026, 12, 10)  # 10 de dezembro, não 12 de outubro
    assert ler_data("07/12/2026") == date(2026, 12, 7)
    assert ler_data("2026-12-07") == date(2026, 12, 7)
    with pytest.raises(ValueError):
        ler_data("12/31/2026")  # mês 31 não existe: data americana recusada, não reinterpretada
    with pytest.raises(ValueError):
        ler_data("Dec 7, 2026")
    assert datas_no_texto("faturamento em 07/12/2026 e entrega 10/12/2026") == [date(2026, 12, 7), date(2026, 12, 10)]


def test_deteccao_de_data_invertida():
    citadas = [date(2026, 12, 10)]
    assert invertida(date(2026, 10, 12), citadas) == date(2026, 12, 10)  # 2026-10-12 = leitura americana de 10/12
    assert invertida(date(2026, 12, 10), citadas) is None
    assert invertida(date(2026, 12, 25), [date(2026, 12, 7)]) is None  # dia > 12: não há ambiguidade


def test_situacao_dos_documentos_no_catalogo():
    pol = {"datas": {"vigencia_inicio": "2026-10-01"}}
    com = {"datas": {"vigencia_inicio": "2026-12-01", "data_documento": "2026-11-18"}}
    assert "vigente desde 01/10/2026" in situacao(pol, date(2026, 12, 4))
    assert "começa em 01/12/2026" in situacao(com, date(2026, 11, 20))
    assert "emitido em 18/11/2026" in situacao(com, date(2026, 12, 4))


def test_ferramenta_recusa_data_invertida_pelo_modelo(ferramentas):
    f, fontes, _ = ferramentas
    com = _sid(fontes, "Comunicado_Reajuste.txt")
    f.datas_pergunta = [date(2026, 12, 10)]  # o vendedor escreveu 10/12/2026
    r = f.executar("calcular_orcamento", {"itens": [{"sku": "ST-AUT-750-23", "quantidade": 1}],
                                          "data_faturamento": "2026-10-12",
                                          "reajuste": {"pct": 6, "skus": ["ST-AUT-750-23"], "fonte": com}})
    assert "invertida" in r["erro"] and "2026-12-10" in r["erro"]
    ok = f.executar("calcular_orcamento", {"itens": [{"sku": "ST-AUT-750-23", "quantidade": 1}],
                                           "data_faturamento": "10/12/2026",  # DD/MM/AAAA também é aceito
                                           "reajuste": {"pct": 6, "skus": ["ST-AUT-750-23"], "fonte": com}})
    assert ok["itens"][0]["preco_unitario"] == "R$ 295,74" and ok["data_faturamento"] == "10/12/2026"


def test_reajuste_so_vale_a_partir_da_data_do_comunicado(ferramentas):
    """Faturamento em 20/11/2026: tabela de novembro vigente e o Comunicado (a partir de 01/12/2026) NÃO se aplica."""
    f, fontes, _ = ferramentas
    com = _sid(fontes, "Comunicado_Reajuste.txt")
    r = f.calcular_orcamento([{"sku": "ST-500-25", "quantidade": 1}], data_faturamento="2026-11-20",
                             reajuste={"pct": 6, "skus": ["ST-500-25"], "fonte": com})
    assert "fora da vigência" in r["erro"] and "01/12/2026" in r["erro"]
    sem = f.calcular_orcamento([{"sku": "ST-500-25", "quantidade": 1}], data_faturamento="2026-11-20")
    assert sem["itens"][0]["preco_unitario"] == "R$ 64,50" and not sem["avisos_usuario"]
    dez = f.calcular_orcamento([{"sku": "ST-500-25", "quantidade": 1}], data_faturamento="2026-12-01",
                               reajuste={"pct": 6, "skus": ["ST-500-25"], "fonte": com})
    assert dez["itens"][0]["preco_unitario"] == "R$ 68,37"  # 64,50 x 1,06, já no primeiro dia de vigência


def test_documento_posterior_nao_comprova_condicao_historica(ferramentas):
    """Data anterior a toda a base: nem a tabela de novembro nem a Política v3 (desde 01/10/2026) valem."""
    f, fontes, _ = ferramentas
    pol = _sid(fontes, "Politica_Comercial_v3.docx", "2. Condições")
    r = f.executar("calcular_orcamento", {"itens": [{"sku": "ST-500-25", "quantidade": 1}], "data_faturamento": "2026-10-15"})
    assert "Não há na base tabela de preços válida em 15/10/2026" in r["erro"]
    r = f.calcular_orcamento([{"valor": 5000}], data_faturamento="2026-09-15",
                             desconto_antecipado={"pct": 2, "fonte": pol})
    assert "fora da vigência" in r["erro"] and "01/10/2026" in r["erro"]
    p5 = _sid(fontes, "Manual_Atendimento_Cordilheira.pdf", "p. 5")
    r = f.executar("calcular_prazo", {"transporte_min": 7, "transporte_max": 10, "fonte": p5, "sku": "SC-4050",
                                      "data_faturamento": "2026-10-15"})
    assert "Não há na base tabela de preços válida" in r["erro"]  # estoque de novembro não comprova outubro


def test_reajuste_vazio_nao_contorna_trava_da_tabela_vencida(ferramentas):
    """Rodada 13, Q17: o modelo mandou reajuste {pct: 0, skus: []} e o cálculo saiu sem o reajuste de dezembro."""
    f, fontes, _ = ferramentas
    pol = _sid(fontes, "Politica_Comercial_v3.docx", "2. Condições")
    r = f.calcular_orcamento([{"sku": "ST-500-30", "quantidade": 50}], data_faturamento="2026-12-07",
                             reajuste={"pct": 0, "skus": [], "fonte": pol})
    assert "CÁLCULO BLOQUEADO" in r["erro"] and r["documentos_posteriores_vigentes"]
