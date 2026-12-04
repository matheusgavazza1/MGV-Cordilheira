"""Verificações determinísticas de evidência.

Uso nesta etapa: antes de uma regra comercial (percentual, limite, faixa) entrar numa ferramenta
de cálculo, conferir que o número aparece no trecho do documento citado como fonte.
Na etapa do chat, a mesma função verifica os números da resposta final.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# Datas, horários e marcadores de linha ([L8], inseridos pelo loader de TXT) contêm números que não são
# valores comerciais; são removidos antes da extração.
_DATAS = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d{1,2}:\d{2}\b|\[L\d+\]")
# 1.234.567,89 | 1.234 | 12,5 | 12.5 | 12
_NUMERO = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")


def _para_decimal(txt: str) -> Decimal | None:
    try:
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", txt):  # padrão brasileiro com milhar
            return Decimal(txt.replace(".", "").replace(",", "."))
        return Decimal(txt.replace(",", "."))
    except InvalidOperation:
        return None


def numeros_no_texto(texto: str) -> set[Decimal]:
    texto = _DATAS.sub(" ", texto)
    return {d.normalize() for m in _NUMERO.findall(texto) if (d := _para_decimal(m)) is not None}


def numero_consta(valor, texto: str) -> bool:
    """True se o valor numérico aparece no texto (em qualquer formatação usual)."""
    alvo = Decimal(str(valor)).normalize()
    return alvo in numeros_no_texto(texto)


FRASES_RECUSA = ("não encontrei", "não consta", "não está disponível", "não há informação", "não há essa informação",
                 "não foi possível confirmar", "não existe na base", "não está na base")
# Aceita [S1], [S1][S2], [S1, S2], [S1; S2] e variações com texto curto após o ID, como [S2, linha 6; S7]
# (o modelo às vezes acrescenta a localização). O texto dentro dos colchetes não conta como número da resposta.
_CITACAO = re.compile(r"\[\s*(S\d+[^\[\]\n]{0,80})\]")
_ID = re.compile(r"\bS\d+\b")


def extrair_citacoes(texto: str) -> list[str]:
    """IDs citados, na ordem, sem repetição."""
    ids = [s for grupo in _CITACAO.findall(texto) for s in _ID.findall(grupo)]
    return list(dict.fromkeys(ids))


def eh_recusa(resposta: str) -> bool:
    baixo = resposta.lower()
    return any(f in baixo for f in FRASES_RECUSA)


def validar_resposta(resposta: str, fontes: dict, textos_extras: list[str]) -> list[str]:
    """Problemas encontrados na resposta do LLM (lista vazia = aprovada).

    1. Toda citação [S#] precisa existir.
    2. Resposta factual (não é recusa) precisa de pelo menos uma citação.
    3. Todo número da resposta precisa aparecer em alguma fonte, saída de ferramenta ou na pergunta.
    """
    problemas = []
    citadas = set(extrair_citacoes(resposta))
    inexistentes = sorted(citadas - set(fontes))
    if inexistentes:
        problemas.append(f"citações inexistentes: {', '.join(inexistentes)}")
    if not citadas and not eh_recusa(resposta):
        problemas.append("resposta sem nenhuma citação [S#]")
    permitidos = set()
    for texto in [f["texto"] for f in fontes.values()] + list(textos_extras):
        permitidos |= numeros_no_texto(texto)
    sem_fonte = sorted({n for n in numeros_no_texto(_CITACAO.sub(" ", resposta))
                        if n not in permitidos and not (2000 <= n <= 2100)}, key=float)  # anos são livres
    if sem_fonte:
        problemas.append("números sem respaldo nas fontes/ferramentas: " + ", ".join(f"{n:f}" for n in sem_fonte))
    return problemas


def parametros_sem_evidencia(parametros: dict, texto_evidencia: str) -> list[str]:
    """Nomes dos parâmetros cujo valor NÃO aparece no texto de evidência.
    Aceita valores simples ou listas de faixas ({"minimo", "maximo", "pct"})."""
    faltando = []
    for nome, valor in parametros.items():
        if valor is None:
            continue
        valores = []
        if isinstance(valor, list):
            for faixa in valor:
                valores += [v for v in faixa.values() if v is not None]
        else:
            valores = [valor]
        if not all(numero_consta(v, texto_evidencia) for v in valores):
            faltando.append(nome)
    return faltando
