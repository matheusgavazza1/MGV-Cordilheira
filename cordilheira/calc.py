"""Cálculos comerciais determinísticos (Decimal, sem I/O, sem LLM).

Princípio: o código contém só a MECÂNICA (somar, aplicar percentual, escolher o maior);
as REGRAS (percentuais, faixas, limites) vêm dos documentos e chegam como parâmetros,
já validados contra a evidência (ver validate.py). Se a Política mudar, o código não muda.

Percentuais são sempre expressos em pontos percentuais (6 = 6%).
Ambiguidades reais dos documentos não são resolvidas em silêncio: viram 'premissas',
com o resultado alternativo quando ele for diferente.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENTAVO = Decimal("0.01")
CEM = Decimal(100)


def dec(valor) -> Decimal:
    """Converte para Decimal sem herdar ruído de float (86.40000000000001 -> 86.4)."""
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, float):
        return Decimal(str(round(valor, 10)))
    return Decimal(str(valor))


def moeda(valor) -> Decimal:
    return dec(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def brl(valor) -> str:
    txt = f"{moeda(valor):,.2f}"
    return "R$ " + txt.replace(",", "§").replace(".", ",").replace("§", ".")


def pct_txt(valor) -> str:
    return f"{dec(valor).normalize():f}".replace(".", ",") + "%"


# --------------------------------------------------------------------------- preço

def preco_reajustado(preco_base, reajuste_pct) -> Decimal:
    """Preço unitário com reajuste, arredondado ao centavo (premissa: arredondamento por unidade)."""
    return moeda(dec(preco_base) * (1 + dec(reajuste_pct) / CEM))


# --------------------------------------------------------------------------- descontos

def desconto_por_faixa(valor, faixas: list[dict]) -> Decimal:
    """Percentual da faixa em que o valor se enquadra. faixas: [{"minimo", "maximo"(opcional), "pct"}].
    Fora de todas as faixas -> 0."""
    valor = dec(valor)
    for f in sorted(faixas, key=lambda f: dec(f["minimo"]), reverse=True):
        maximo = f.get("maximo")
        if valor >= dec(f["minimo"]) and (maximo is None or valor <= dec(maximo)):
            return dec(f["pct"])
    return Decimal(0)


# --------------------------------------------------------------------------- frete

def frete(base, percentual, minimo) -> dict:
    """Frete = maior entre percentual x base e o mínimo."""
    pelo_pct = moeda(dec(base) * dec(percentual) / CEM)
    minimo = moeda(minimo)
    valor = max(pelo_pct, minimo)
    regra = "percentual" if pelo_pct >= minimo else "mínimo"
    return {"valor": valor, "pelo_percentual": pelo_pct, "minimo": minimo, "regra_aplicada": regra,
            "memoria": f"{pct_txt(percentual)} x {brl(base)} = {brl(pelo_pct)}; mínimo {brl(minimo)}; "
                       f"vale o maior: {brl(valor)}"}


def _frete_pedido(base, percentual, minimo, limite_cif) -> dict:
    if limite_cif is not None and dec(base) >= dec(limite_cif):
        return {"valor": Decimal(0), "modalidade": "CIF",
                "memoria": f"{brl(base)} >= limite CIF {brl(limite_cif)}: frete por conta da Cordilheira"}
    if percentual is None or minimo is None:
        return {"valor": None, "modalidade": "não calculado",
                "memoria": "sem percentual/mínimo de frete para o destino na base"}
    return {**frete(base, percentual, minimo), "modalidade": "cobrado"}


# --------------------------------------------------------------------------- orçamento

def calcular_orcamento(
    itens: list[dict],
    faixas_volume: list[dict] | None = None,
    desconto_antecipado_pct=None,
    descontos_cumulativos: bool = False,
    frete_percentual=None,
    frete_minimo=None,
    limite_cif=None,
    pedido_minimo=None,
) -> dict:
    """Orçamento completo, passo a passo.

    itens: [{"sku", "descricao", "quantidade", "preco_base", "reajuste_pct"(opcional, padrão 0)}]
    """
    premissas, alertas, memoria = [], [], []

    # 1) Itens
    linhas, subtotal, subtotal_alt = [], Decimal(0), Decimal(0)
    for it in itens:
        qtd = dec(it["quantidade"])
        base = dec(it["preco_base"])
        reaj = dec(it.get("reajuste_pct") or 0)
        unit = preco_reajustado(base, reaj)
        total = moeda(unit * qtd)
        subtotal += total
        subtotal_alt += base * (1 + reaj / CEM) * qtd  # sem arredondar por unidade
        texto = f"{it.get('sku', '')}: {qtd} x {brl(unit)} = {brl(total)}"
        if reaj:
            fator = f"{(1 + reaj / CEM).normalize():f}".replace(".", ",")
            texto += f" (base {brl(base)} x {fator} = reajuste de {pct_txt(reaj)})"
        memoria.append(texto)
        linhas.append({**it, "preco_unitario": unit, "total": total})
    subtotal_alt = moeda(subtotal_alt)
    if subtotal_alt != subtotal:
        premissas.append(
            f"Preço reajustado arredondado ao centavo por unidade antes de multiplicar pela quantidade "
            f"(os documentos não definem o arredondamento). Arredondando só no total, o subtotal seria {brl(subtotal_alt)}.")

    # 2) Descontos (por padrão, não cumulativos: vale o maior)
    candidatos = []
    if faixas_volume:
        p = desconto_por_faixa(subtotal, faixas_volume)
        if p:
            candidatos.append(("volume", p))
        else:
            memoria.append(f"Subtotal {brl(subtotal)} fora das faixas de desconto por volume")
    if desconto_antecipado_pct:
        candidatos.append(("pagamento antecipado", dec(desconto_antecipado_pct)))
    if not candidatos:
        pct, nome = Decimal(0), "nenhum"
    elif descontos_cumulativos:
        pct, nome = sum(p for _, p in candidatos), " + ".join(n for n, _ in candidatos)
    else:
        pct = max(p for _, p in candidatos)
        nome = next(n for n, p in candidatos if p == pct)
        if len(candidatos) > 1:
            memoria.append("Descontos não cumulativos: "
                           + ", ".join(f"{n} {pct_txt(p)}" for n, p in candidatos)
                           + f" -> vale o maior ({pct_txt(pct)})"
                           + (" (empate)" if sum(1 for _, p in candidatos if p == pct) > 1 else ""))
    desconto = moeda(subtotal * pct / CEM)
    valor_mercadoria = subtotal - desconto
    if pct:
        memoria.append(f"Desconto {nome} {pct_txt(pct)} sobre {brl(subtotal)} = {brl(desconto)}")

    # 3) Pedido mínimo
    if pedido_minimo is not None and subtotal < dec(pedido_minimo):
        alertas.append(f"Subtotal {brl(subtotal)} abaixo do pedido mínimo de {brl(pedido_minimo)} por nota fiscal.")

    # 4) Frete. Base ambígua nos documentos: antes ou depois do desconto? Premissa: depois.
    fr = _frete_pedido(valor_mercadoria, frete_percentual, frete_minimo, limite_cif)
    if pct:
        alt = _frete_pedido(subtotal, frete_percentual, frete_minimo, limite_cif)
        if (alt["valor"], alt["modalidade"]) != (fr["valor"], fr["modalidade"]):
            premissas.append(
                "Frete e limite de CIF calculados sobre o valor após o desconto (os documentos não dizem se é antes "
                f"ou depois). Sobre o valor antes do desconto: {alt['memoria']}.")
    memoria.append("Frete: " + fr["memoria"])
    if fr["valor"] is None:
        alertas.append("Frete não calculado: destino sem percentual/mínimo na tabela de frete.")

    total = valor_mercadoria + (fr["valor"] or 0)
    return {
        "itens": linhas,
        "subtotal": subtotal,
        "desconto_pct": pct,
        "desconto_tipo": nome,
        "desconto_valor": desconto,
        "valor_mercadoria": valor_mercadoria,
        "frete": fr,
        "total": moeda(total),
        "total_parcial": fr["valor"] is None,
        "premissas": premissas,
        "alertas": alertas,
        "memoria": memoria,
    }


# --------------------------------------------------------------------------- prazo

def prazo_entrega(transporte_min: int, transporte_max: int, lead_time: int | None = None) -> dict:
    """Prazo em dias úteis a partir do faturamento; para item sem estoque soma o lead time."""
    lt = int(lead_time or 0)
    pmin, pmax = int(transporte_min) + lt, int(transporte_max) + lt
    memoria = f"transporte {transporte_min} a {transporte_max} dias úteis"
    if lt:
        memoria = f"lead time {lt} + {memoria} = {pmin} a {pmax} dias úteis"
    return {"minimo": pmin, "maximo": pmax, "memoria": memoria}
