"""Interface (Streamlit AppTest) com o histórico: tela inicial só com conversa vazia, gravação, reabertura sem
nova chamada ao modelo, renomear e excluir com confirmação. O assistente é substituído por uma resposta fixa (sem API)."""
from pathlib import Path

import pytest

from cordilheira import historico as h
from cordilheira import settings

APP = (Path(__file__).resolve().parents[1] / "app.py").as_posix()
pytestmark = pytest.mark.skipif(not (settings.DADOS / "indice" / "ATUAL.txt").exists(),
                                reason="índice não construído (rode python -m cordilheira.ingest)")

RESPOSTA = {"resposta": "O pedido mínimo é R$ 2.000,00 por nota fiscal [S2].",
            "texto": "O pedido mínimo é R$ 2.000,00 por nota fiscal [S2].", "validada": True, "tentativas": [{}],
            "fontes_citadas": [{"id": "S2", "doc": "Politica_Comercial_v3.docx", "local": "seção 1. Pedido mínimo",
                                "trecho": "Pedido mínimo: R$ 2.000,00 por nota fiscal."}],
            "fontes_calculo": [], "avisos": [], "premissas": [], "ferramentas": [], "uso": {}, "data_referencia": "2026-12-04"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import cordilheira.chat as chat

    monkeypatch.setenv("HISTORICO_DB", str(tmp_path / "conversas.sqlite3"))
    chamadas = []
    monkeypatch.setattr(chat.Assistente, "responder", lambda self, p, hist=None: chamadas.append(p) or RESPOSTA)
    return lambda: AppTest.from_file(APP, default_timeout=60), chamadas


def _html(at) -> str:
    return " ".join(m.value for m in at.markdown)


def test_fluxo_completo_do_historico(app):
    novo, chamadas = app
    at = novo().run()
    assert not at.exception and 'class="hero"' in _html(at)

    at.chat_input[0].set_value("Qual é o pedido mínimo?").run()
    cid = at.session_state["conversa_id"]
    assert 'class="hero"' not in _html(at)  # tela inicial some após a primeira pergunta
    assert not any(b.key and b.key.startswith("sug-") for b in at.button)
    assert 'class="cit"' in _html(at) and at.query_params["c"] in (cid, [cid])
    assert h.titulo(cid) == "Qual é o pedido mínimo?" and len(chamadas) == 1

    reaberto = novo()  # página atualizada / servidor reiniciado: a URL traz o id da conversa
    reaberto.query_params["c"] = cid
    reaberto.run()
    assert len(reaberto.session_state["mensagens"]) == 2 and len(chamadas) == 1  # nada é gerado de novo
    assert "R$ 2.000,00" in _html(reaberto)

    reaberto.button(key="nova").click().run()
    assert 'class="hero"' in _html(reaberto)  # nova conversa: tela inicial volta
    reaberto.button(key=f"hist-{cid}").click().run()
    assert len(reaberto.session_state["mensagens"]) == 2 and len(chamadas) == 1

    reaberto.text_input(key=f"nome-{cid}").set_value("Pedido mínimo")
    reaberto.button(key=f"ren-{cid}").click().run()
    assert h.titulo(cid) == "Pedido mínimo"

    reaberto.button(key=f"del-{cid}").click().run()
    reaberto.button(key="dlg-cancelar").click().run()
    assert h.existe(cid)  # cancelar não apaga
    reaberto.button(key=f"del-{cid}").click().run()
    reaberto.button(key="dlg-excluir").click().run()
    assert not h.existe(cid) and 'class="hero"' in _html(reaberto) and not reaberto.exception
