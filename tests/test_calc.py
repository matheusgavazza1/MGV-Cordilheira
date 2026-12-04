"""Casos-ouro de cálculo. Os valores de entrada vêm dos documentos; os esperados foram conferidos à mão."""
from decimal import Decimal as D

from cordilheira.calc import brl, calcular_orcamento, dec, desconto_por_faixa, frete, prazo_entrega, preco_reajustado

# Política Comercial v3, seção 3 (tabela de desconto por volume)
FAIXAS = [{"minimo": "10000", "maximo": "19999.99", "pct": 2},
          {"minimo": "20000", "maximo": "49999.99", "pct": 4},
          {"minimo": "50000", "pct": 6}]


def item(sku, qtd, preco, reajuste=0):
    return {"sku": sku, "quantidade": qtd, "preco_base": preco, "reajuste_pct": reajuste}


def test_float_sem_ruido():
    assert dec(86.40000000000001) == D("86.4")
    assert brl(D("1234.5")) == "R$ 1.234,50"


def test_reajuste_dezembro_stretch():
    assert preco_reajustado("279.00", 6) == D("295.74")   # ST-AUT-750-23
    assert preco_reajustado("58.90", 6) == D("62.43")     # 62,434
    assert preco_reajustado("71.20", 6) == D("75.47")     # 75,472
    assert preco_reajustado("89.50", 0) == D("89.50")     # produto sem reajuste


def test_faixas_de_volume_nos_limites():
    assert desconto_por_faixa(D("9999.99"), FAIXAS) == 0
    assert desconto_por_faixa(D("10000"), FAIXAS) == 2
    assert desconto_por_faixa(D("19999.99"), FAIXAS) == 2
    assert desconto_por_faixa(D("20000"), FAIXAS) == 4
    assert desconto_por_faixa(D("50000"), FAIXAS) == 6


def test_frete_vale_o_maior_entre_percentual_e_minimo():
    sp = frete(4000, "2.5", 80)
    assert sp["valor"] == D("100.00") and sp["regra_aplicada"] == "percentual"
    baixo = frete(2000, "2.5", 80)  # 2,5% de 2.000 = 50 < 80
    assert baixo["valor"] == D("80.00") and baixo["regra_aplicada"] == "mínimo"


def test_es_r8000_nao_tem_cif_de_5000():
    # ES fora da lista de CIF a partir de R$ 5.000 -> limite R$ 15.000; frete ES 4%, mínimo 180
    r = calcular_orcamento([item("X", 1, 8000)], frete_percentual=4, frete_minimo=180, limite_cif=15000)
    assert r["frete"]["modalidade"] == "cobrado" and r["frete"]["valor"] == D("320.00")
    assert r["total"] == D("8320.00")


def test_sp_acima_do_limite_cif():
    r = calcular_orcamento([item("X", 1, 6000)], frete_percentual="2.5", frete_minimo=80, limite_cif=5000)
    assert r["frete"]["modalidade"] == "CIF" and r["frete"]["valor"] == 0 and r["total"] == D("6000.00")


def test_descontos_nao_cumulativos_vale_o_maior():
    r = calcular_orcamento([item("X", 1, 25000)], faixas_volume=FAIXAS, desconto_antecipado_pct=2)
    assert r["desconto_pct"] == 4 and r["desconto_tipo"] == "volume" and r["desconto_valor"] == D("1000.00")
    assert any("não cumulativos" in m for m in r["memoria"])


def test_descontos_empatados_aplica_so_um():
    r = calcular_orcamento([item("X", 1, 12000)], faixas_volume=FAIXAS, desconto_antecipado_pct=2)
    assert r["desconto_pct"] == 2 and r["desconto_valor"] == D("240.00")
    assert any("empate" in m for m in r["memoria"])


def test_flag_cumulativo_soma_se_politica_mudar():
    r = calcular_orcamento([item("X", 1, 25000)], faixas_volume=FAIXAS, desconto_antecipado_pct=2,
                           descontos_cumulativos=True)
    assert r["desconto_pct"] == 6


def test_alerta_pedido_minimo():
    r = calcular_orcamento([item("X", 1, 1500)], pedido_minimo=2000)
    assert r["alertas"] and "abaixo do pedido mínimo" in r["alertas"][0]


def test_uf_sem_frete_na_tabela_nao_inventa_valor():
    r = calcular_orcamento([item("X", 1, 6000)], limite_cif=15000)  # ex.: MT, ausente da aba Frete
    assert r["frete"]["valor"] is None and r["total_parcial"] is True
    assert any("Frete não calculado" in a for a in r["alertas"])


def test_pedido_curitiba_dezembro_pix_com_premissas():
    # 50 rolos ST-500-30 (71,20 + 6%) + 10 cx FT-48-45 (86,40, sem reajuste); PIX 2%; PR 3,5%, mín. 150; CIF >= 5.000
    r = calcular_orcamento(
        [item("ST-500-30", 50, "71.20", 6), item("FT-48-45", 10, "86.40")],
        faixas_volume=FAIXAS, desconto_antecipado_pct=2,
        frete_percentual="3.5", frete_minimo=150, limite_cif=5000, pedido_minimo=2000)
    assert r["subtotal"] == D("4637.50")          # 3.773,50 + 864,00
    assert r["desconto_valor"] == D("92.75")      # 2% (abaixo das faixas de volume)
    assert r["valor_mercadoria"] == D("4544.75")
    assert r["frete"]["valor"] == D("159.07")     # 3,5% x 4.544,75 = 159,066 > 150
    assert r["total"] == D("4703.82")
    texto = " ".join(r["premissas"])
    assert "arredondado ao centavo por unidade" in texto and "R$ 4.637,60" in texto  # 50 x 75,472 = 3.773,60
    assert "após o desconto" in texto and "R$ 162,31" in texto                        # alternativa antes do desconto
    assert not r["alertas"]


def test_ambiguidade_muda_decisao_de_cif():
    # 5.050 com PIX 2% -> 4.949 depois do desconto: abaixo do limite de 5.000; antes do desconto seria CIF
    r = calcular_orcamento([item("X", 1, 5050)], desconto_antecipado_pct=2,
                           frete_percentual="2.5", frete_minimo=80, limite_cif=5000)
    assert r["frete"]["modalidade"] == "cobrado"
    assert any("frete por conta da Cordilheira" in p for p in r["premissas"])


def test_sem_premissa_quando_nao_ha_ambiguidade():
    r = calcular_orcamento([item("X", 2, "89.50")], frete_percentual="2.5", frete_minimo=80)
    assert r["premissas"] == []


def test_prazo_com_lead_time():
    assert prazo_entrega(7, 10, 20)["minimo"] == 27 and prazo_entrega(7, 10, 20)["maximo"] == 30
    assert prazo_entrega(1, 2, 15) == {"minimo": 16, "maximo": 17,
                                       "memoria": "lead time 15 + transporte 1 a 2 dias úteis = 16 a 17 dias úteis"}
    assert prazo_entrega(3, 4)["maximo"] == 4
