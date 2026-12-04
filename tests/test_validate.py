from pathlib import Path

from cordilheira.loaders import carregar
from cordilheira.validate import numero_consta, numeros_no_texto, parametros_sem_evidencia, validar_resposta

DOCS = Path(__file__).resolve().parent.parent / "documents"


def test_formatos_brasileiros():
    assert numero_consta(2000, "O pedido mínimo é de R$ 2.000,00 por nota fiscal.")
    assert numero_consta("2.5", "| SP | Sudeste | 2,5% | 80 |")
    assert numero_consta("19999.99", "De R$ 10.000,00 a R$ 19.999,99")
    assert not numero_consta(1500, "O pedido mínimo é de R$ 2.000,00")


def test_datas_e_horas_nao_contam_como_valores():
    nums = numeros_no_texto("a partir de 01/12/2026, às 09:12")
    assert 12 not in nums and 2026 not in nums and 9 not in nums


def test_regras_da_politica_tem_evidencia():
    politica = carregar(DOCS / "Politica_Comercial_v3.docx")
    secao3 = next(c.texto for c in politica.chunks if "3. Descontos" in c.local)
    faixas = [{"minimo": 10000, "maximo": "19999.99", "pct": 2}, {"minimo": 50000, "pct": 6}]
    assert parametros_sem_evidencia({"faixas_volume": faixas}, secao3) == []


def test_parametro_inventado_e_recusado():
    comunicado = carregar(DOCS / "Comunicado_Reajuste.txt").chunks[0].texto
    assert parametros_sem_evidencia({"reajuste_pct": 6}, comunicado) == []
    assert parametros_sem_evidencia({"reajuste_pct": 8, "outro": None}, comunicado) == ["reajuste_pct"]


def test_citacao_com_localizacao_dentro_dos_colchetes():
    """Caso real (rodada 9, Q6): o modelo escreveu [S2, linha 6] e a resposta correta foi descartada por 'falta de citação'."""
    from cordilheira.validate import extrair_citacoes
    assert extrair_citacoes("R$ 64,50 [S2, linha 6]. Outro [S2, linha 6; S7].") == ["S2", "S7"]
    fontes = {"S2": {"texto": "ST-500-25 ... Preço (R$): 64,5"}, "S7": {"texto": "x"}}
    assert validar_resposta("O preço era R$ 64,50 [S2, linha 6].", fontes, []) == []  # o 6 da localização não conta
    assert extrair_citacoes("veja [Seção 2] e [S]") == []  # colchetes que não são citação
