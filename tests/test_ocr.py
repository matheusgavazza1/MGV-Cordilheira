"""Mecanismo de OCR com cliente FALSO: nenhuma chamada à API acontece nestes testes."""
import shutil
from pathlib import Path
from types import SimpleNamespace

from cordilheira.ocr import criar_ocr

PDF = Path(__file__).resolve().parent.parent / "documents" / "Manual_Atendimento_Cordilheira.pdf"


class ClienteFalso:
    def __init__(self):
        self.chamadas = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.chamadas += 1
        assert kwargs["temperature"] == 0
        assert kwargs["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="TEXTO SINTÉTICO"))])


def test_transcricao_real_em_cache_confere_com_leitura_visual():
    """Precisão do OCR real da p. 5: compara com a tabela lida visualmente na página digitalizada."""
    import pytest

    from cordilheira.loaders import tabelas_markdown
    from cordilheira.ocr import criar_ocr as _criar
    from cordilheira.settings import DADOS

    texto = _criar(DADOS / "cache" / "ocr")(PDF, 5)  # sem cliente: só lê o cache, nunca chama a API
    if texto is None:
        pytest.skip("OCR ainda não executado (rode python -m cordilheira.ingest)")
    esperado = {"Grande São Paulo": "1 a 2", "Interior de SP": "2 a 3", "RJ e MG": "3 a 4", "PR e SC": "3 a 5",
                "RS": "4 a 6", "Centro-Oeste (GO, DF, MT, MS)": "5 a 7", "Nordeste (todos os estados)": "7 a 10",
                "Norte: PA e TO": "8 a 12", "Norte: AM, RR, AP, AC e RO": "12 a 18"}
    linhas = tabelas_markdown(texto, "Manual", "p. 5")[0].linhas
    assert {l["Região / Estado"]: l["Prazo (dias úteis)"] for l in linhas} == esperado
    assert "14h" in texto and "até 5 dias úteis" in texto and "lead time" in texto


def test_sem_cliente_devolve_none(tmp_path):
    assert criar_ocr(tmp_path)(PDF, 5) is None


def test_cache_evita_segunda_chamada(tmp_path):
    cliente = ClienteFalso()
    ocr = criar_ocr(tmp_path / "cache", cliente)
    assert ocr(PDF, 5) == "TEXTO SINTÉTICO"
    assert ocr(PDF, 5) == "TEXTO SINTÉTICO"
    assert cliente.chamadas == 1
    # Mesmo sem cliente, o cache continua valendo (reingestão sem custo).
    assert criar_ocr(tmp_path / "cache")(PDF, 5) == "TEXTO SINTÉTICO"


def test_arquivo_diferente_nao_reaproveita_cache(tmp_path):
    cliente = ClienteFalso()
    ocr = criar_ocr(tmp_path / "cache", cliente)
    ocr(PDF, 5)
    copia = tmp_path / "outro.pdf"
    shutil.copy(PDF, copia)
    with open(copia, "ab") as f:  # altera o conteúdo -> hash novo (a cópia está em pasta temporária)
        f.write(b"\n%alterado")
    ocr(copia, 5)
    assert cliente.chamadas == 2
