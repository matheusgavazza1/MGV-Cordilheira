"""Datas: internamente objetos date / ISO 8601; para o usuário, sempre DD/MM/AAAA.

Regra do projeto: uma data escrita com barras é SEMPRE lida como brasileira (dia/mês/ano). Nunca se interpreta
silenciosamente uma data no formato americano (mês/dia).
"""
from __future__ import annotations

import re
from datetime import date

_BR = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def ler_data(txt: str) -> date:
    """'2026-12-10' ou '10/12/2026' -> date(2026, 12, 10). Qualquer outro formato é recusado (ValueError)."""
    t = str(txt).strip()
    if _ISO.match(t):
        return date.fromisoformat(t)
    m = _BR.fullmatch(t)
    if m:
        dia, mes, ano = map(int, m.groups())
        return date(ano, mes, dia)  # ValueError se não existir (ex.: 31/02/2026 ou mês 13)
    raise ValueError(f"data '{txt}' em formato não aceito: use AAAA-MM-DD (ISO) ou DD/MM/AAAA")


def datas_no_texto(texto: str) -> list[date]:
    """Datas DD/MM/AAAA válidas citadas num texto (ex.: a pergunta do vendedor), lidas como brasileiras."""
    saida = []
    for dia, mes, ano in _BR.findall(texto or ""):
        try:
            saida.append(date(int(ano), int(mes), int(dia)))
        except ValueError:
            continue
    return saida


def br(d: date | str | None) -> str:
    """date ou ISO -> DD/MM/AAAA. 'AAAA-MM' -> MM/AAAA."""
    if d is None or d == "":
        return "?"
    if isinstance(d, date):
        return d.strftime("%d/%m/%Y")
    s = str(d)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return date.fromisoformat(s).strftime("%d/%m/%Y")
    if re.fullmatch(r"\d{4}-\d{2}", s):
        return f"{s[5:7]}/{s[:4]}"
    return s  # já está em DD/MM/AAAA ou é texto livre


def invertida(d: date, citadas: list[date]) -> date | None:
    """Se 'd' não foi citada mas a versão com dia e mês trocados foi, devolve a data citada (sinal de leitura americana)."""
    if d in citadas or d.day > 12:
        return None
    trocada = date(d.year, d.day, d.month)
    return trocada if trocada in citadas else None
