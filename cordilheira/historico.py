"""Histórico local de conversas em SQLite (biblioteca padrão do Python; nenhum serviço externo).

- Arquivo: data/conversas.sqlite3 (pasta data/ fora do Git). Pode ser trocado pela variável HISTORICO_DB.
- Cada conversa tem um identificador único (UUID4), título, data de criação e de atualização (ISO 8601).
- Cada mensagem guarda o papel (usuário/assistente), o texto e, para o assistente, o resultado completo da resposta
  (fontes, trechos, premissas, avisos, orçamento, memória de cálculo). Reabrir uma conversa NÃO chama a API.
- Antes de gravar, qualquer coisa com formato de chave de API é removida (o resultado nunca contém a chave, mas a
  regra protege contra acidentes).

Uso local e individual: não há autenticação nem isolamento entre usuários.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from . import settings

_SEGREDO = re.compile(r"sk-[A-Za-z0-9_\-]{16,}")


def caminho_db() -> Path:
    return Path(os.getenv("HISTORICO_DB") or settings.DADOS / "conversas.sqlite3")


def _conectar(db: Path | None = None) -> sqlite3.Connection:
    db = Path(db or caminho_db())
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS conversas (
            id TEXT PRIMARY KEY, titulo TEXT NOT NULL, criada_em TEXT NOT NULL, atualizada_em TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS mensagens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversa_id TEXT NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
            papel TEXT NOT NULL CHECK (papel IN ('user', 'assistant')),
            conteudo TEXT NOT NULL, resultado TEXT, criada_em TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_mensagens_conversa ON mensagens(conversa_id, id);""")
    return con


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sem_segredos(texto: str) -> str:
    chave = os.getenv("OPENAI_API_KEY")
    if chave and len(chave) > 8:
        texto = texto.replace(chave, "[removido]")
    return _SEGREDO.sub("[removido]", texto)


def titulo_curto(pergunta: str, limite: int = 48) -> str:
    """Título determinístico a partir da primeira pergunta (sem chamar a API)."""
    t = re.sub(r"\s+", " ", pergunta).strip()
    if len(t) <= limite:
        return t or "Nova conversa"
    corte = t[:limite].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return corte + "…"


def criar(titulo: str, db: Path | None = None) -> str:
    cid, agora = str(uuid.uuid4()), _agora()
    with closing(_conectar(db)) as con, con:
        con.execute("INSERT INTO conversas VALUES (?, ?, ?, ?)", (cid, _sem_segredos(titulo.strip())[:120] or "Nova conversa",
                                                                 agora, agora))
    return cid


def adicionar(cid: str, papel: str, conteudo: str, resultado: dict | None = None, db: Path | None = None) -> None:
    agora = _agora()
    res = _sem_segredos(json.dumps(resultado, ensure_ascii=False, default=str)) if resultado is not None else None
    with closing(_conectar(db)) as con, con:
        con.execute("INSERT INTO mensagens (conversa_id, papel, conteudo, resultado, criada_em) VALUES (?, ?, ?, ?, ?)",
                    (cid, papel, _sem_segredos(conteudo), res, agora))
        con.execute("UPDATE conversas SET atualizada_em = ? WHERE id = ?", (agora, cid))


def existe(cid: str | None, db: Path | None = None) -> bool:
    if not cid:
        return False
    with closing(_conectar(db)) as con:
        return con.execute("SELECT 1 FROM conversas WHERE id = ?", (cid,)).fetchone() is not None


def listar(db: Path | None = None) -> list[dict]:
    """Conversas da mais recente para a mais antiga (pela última atividade)."""
    with closing(_conectar(db)) as con:
        return [dict(l) for l in con.execute(
            "SELECT id, titulo, criada_em, atualizada_em FROM conversas ORDER BY atualizada_em DESC, criada_em DESC")]


def carregar(cid: str, db: Path | None = None) -> list[dict]:
    """Mensagens no formato usado pela interface: {'role', 'content', 'resultado'?}."""
    with closing(_conectar(db)) as con:
        linhas = con.execute("SELECT papel, conteudo, resultado FROM mensagens WHERE conversa_id = ? ORDER BY id", (cid,))
        saida = []
        for l in linhas:
            m = {"role": l["papel"], "content": l["conteudo"]}
            if l["resultado"]:
                m["resultado"] = json.loads(l["resultado"])
            saida.append(m)
        return saida


def titulo(cid: str, db: Path | None = None) -> str:
    with closing(_conectar(db)) as con:
        l = con.execute("SELECT titulo FROM conversas WHERE id = ?", (cid,)).fetchone()
        return l["titulo"] if l else ""


def renomear(cid: str, novo: str, db: Path | None = None) -> None:
    novo = re.sub(r"\s+", " ", novo).strip()[:120]
    if not novo:
        return
    with closing(_conectar(db)) as con, con:
        con.execute("UPDATE conversas SET titulo = ? WHERE id = ?", (_sem_segredos(novo), cid))


def excluir(cid: str, db: Path | None = None) -> None:
    with closing(_conectar(db)) as con, con:
        con.execute("DELETE FROM conversas WHERE id = ?", (cid,))  # mensagens saem em cascata


def agrupar_por_data(conversas: list[dict], hoje: date | None = None) -> list[tuple[str, list[dict]]]:
    """[('Hoje', [...]), ('Ontem', [...]), ('02/12/2026', [...])], mantendo a ordem recebida (mais recentes primeiro)."""
    hoje = hoje or date.today()
    grupos: dict[str, list[dict]] = {}
    for c in conversas:
        d = datetime.fromisoformat(c["atualizada_em"]).date()
        rotulo = "Hoje" if d == hoje else "Ontem" if d == hoje - timedelta(days=1) else d.strftime("%d/%m/%Y")
        grupos.setdefault(rotulo, []).append(c)
    return list(grupos.items())
