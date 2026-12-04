"""Histórico local de conversas (SQLite): criar, salvar, listar, reabrir, renomear, excluir, persistência. Sem API."""
from datetime import date

from cordilheira import historico as h

RESULTADO = {"texto": "O pedido mínimo é R$ 2.000,00 [S2].", "validada": True,
             "fontes_citadas": [{"id": "S2", "doc": "Politica_Comercial_v3.docx", "local": "seção 1. Pedido mínimo",
                                 "trecho": "Pedido mínimo: R$ 2.000,00 por nota fiscal."}],
             "premissas": ["Frete calculado sobre o valor após o desconto."],
             "orcamento": {"memoria_de_calculo": ["Desconto pagamento antecipado 2% sobre R$ 4.637,50 = R$ 92,75"]}}


def test_criar_salvar_e_reabrir_sem_perder_nada(tmp_path):
    db = tmp_path / "conversas.sqlite3"
    cid = h.criar(h.titulo_curto("Qual é o pedido mínimo?"), db)
    h.adicionar(cid, "user", "Qual é o pedido mínimo?", db=db)
    h.adicionar(cid, "assistant", "O pedido mínimo é R$ 2.000,00 [S2].", RESULTADO, db=db)
    msgs = h.carregar(cid, db)  # nova conexão: simula página recarregada / servidor reiniciado
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["resultado"] == RESULTADO  # fontes, trechos, premissas e memória de cálculo restaurados
    assert h.existe(cid, db) and not h.existe("outro-id", db)


def test_identificadores_unicos_e_ordem_mais_recente_primeiro(tmp_path):
    db = tmp_path / "c.sqlite3"
    a = h.criar("Primeira", db)
    b = h.criar("Segunda", db)
    assert a != b and len(a) == 36
    h.adicionar(a, "user", "nova pergunta", db=db)  # 'a' passa a ser a mais recente
    assert [c["id"] for c in h.listar(db)][0] == a


def test_renomear_e_excluir_em_cascata(tmp_path):
    db = tmp_path / "c.sqlite3"
    cid = h.criar("Antigo", db)
    h.adicionar(cid, "user", "x", db=db)
    h.renomear(cid, "  Orçamento   Curitiba ", db)
    assert h.titulo(cid, db) == "Orçamento Curitiba"
    h.renomear(cid, "   ", db)  # nome vazio é ignorado
    assert h.titulo(cid, db) == "Orçamento Curitiba"
    h.excluir(cid, db)
    assert h.listar(db) == [] and h.carregar(cid, db) == []


def test_titulo_curto_deterministico():
    assert h.titulo_curto("Qual é o pedido mínimo?") == "Qual é o pedido mínimo?"
    longo = "Monte o orçamento: 50 rolos de ST-500-30 e 10 caixas de FT-48-45, entrega em Curitiba (PR)"
    t = h.titulo_curto(longo)
    assert t.endswith("…") and len(t) <= 49 and t.startswith("Monte o orçamento: 50 rolos")
    assert h.titulo_curto("   ") == "Nova conversa"


def test_nao_grava_chave_de_api(tmp_path, monkeypatch):
    db = tmp_path / "c.sqlite3"
    monkeypatch.setenv("OPENAI_API_KEY", "chave-secreta-de-teste-123456")
    cid = h.criar("t", db)
    h.adicionar(cid, "assistant", "x sk-proj-ABCDEFGHIJKLMNOPQRSTUV", {"erro": "chave-secreta-de-teste-123456"}, db=db)
    bruto = (db.read_bytes()).decode("utf-8", "ignore")
    assert "chave-secreta-de-teste-123456" not in bruto and "sk-proj-ABCDEFGHIJKLMNOPQRSTUV" not in bruto


def test_agrupamento_por_data_em_formato_brasileiro():
    conv = [{"id": "1", "atualizada_em": "2026-12-04T10:00:00"}, {"id": "2", "atualizada_em": "2026-12-03T09:00:00"},
            {"id": "3", "atualizada_em": "2026-11-02T08:00:00"}]
    grupos = h.agrupar_por_data(conv, hoje=date(2026, 12, 4))
    assert [g for g, _ in grupos] == ["Hoje", "Ontem", "02/11/2026"]  # DD/MM/AAAA, nunca MM/DD
