"""Ferramentas que o LLM pode chamar (function calling).

Regras de projeto:
- Números de tabela (preço, frete, estoque, lead time) são lidos pelo CÓDIGO nas tabelas estruturadas;
  o LLM só informa SKU, UF, quantidades.
- Regras comerciais (percentuais, faixas, limites) são passadas pelo LLM COM a fonte [S#];
  a ferramenta recusa qualquer número que não apareça no texto dessa fonte.
- Toda linha de tabela usada vira uma fonte citável [S#].
- A tabela de preços é escolhida pela vigência na data de faturamento; se nenhuma cobre a data,
  a ferramenta usa a mais recente e AVISA que ela está fora da validade.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date

from .calc import brl, calcular_orcamento, dec, pct_txt, prazo_entrega
from .datas import br, invertida, ler_data
from .indice import tokens
from .prompts import data_br
from .validate import parametros_sem_evidencia


class RegistroFontes:
    """Mapa [S#] -> trecho (documento, localização, texto). É o que torna as citações verificáveis."""

    def __init__(self):
        self.itens: dict[str, dict] = {}

    def adicionar(self, doc: str, local: str, texto: str, **extra) -> str:
        for sid, f in self.itens.items():
            if f["doc"] == doc and f["local"] == local:
                return sid
        sid = f"S{len(self.itens) + 1}"
        self.itens[sid] = {"doc": doc, "local": local, "texto": texto, **extra}
        return sid


def _norm(txt) -> str:
    t = unicodedata.normalize("NFKD", str(txt).strip().lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _coluna(tabela: dict, *trechos: str) -> str | None:
    return next((c for c in tabela["colunas"] if any(t in _norm(c) for t in trechos)), None)


def _fmt(valor) -> str:
    if valor is None:
        return "(vazio)"
    try:
        return f"{dec(valor).normalize():f}".replace(".", ",")
    except Exception:
        return str(valor)


def _linha_txt(linha: dict) -> str:
    return "; ".join(f"{k}: {_fmt(v)}" for k, v in linha.items() if k != "_ref")


SCHEMAS = [
    {"type": "function", "function": {
        "name": "buscar_documentos",
        "description": "Busca mais trechos na base (semântica + palavras-chave). Use quando os trechos recebidos não bastarem.",
        "parameters": {"type": "object", "properties": {"consulta": {"type": "string"}}, "required": ["consulta"]}}},
    {"type": "function", "function": {
        "name": "consultar_tabela",
        "description": "Lê linhas de uma tabela estruturada da base (ex.: 'Preços', 'Frete por UF', 'p. 5, tabela 1'). "
                       "Filtro opcional por coluna/valor. Cada linha retornada vira uma fonte citável.",
        "parameters": {"type": "object", "properties": {
            "tabela": {"type": "string", "description": "Nome (ou parte do nome) da tabela, conforme a lista do sistema."},
            "coluna": {"type": "string"}, "valor": {"type": "string"}}, "required": ["tabela"]}}},
    {"type": "function", "function": {
        "name": "calcular_orcamento",
        "description": "Calcula preço/total de pedido com Decimal: preço de cada SKU lido da tabela vigente na data de "
                       "faturamento, reajuste, desconto (não cumulativo: vale o maior) e frete pela UF. Passe SÓ as regras "
                       "que a pergunta envolve. Cada regra exige a fonte 'S#' (ex.: \"S3\") do trecho onde o número aparece.",
        "parameters": {"type": "object", "properties": {
            "itens": {"type": "array", "items": {"type": "object", "properties": {
                "sku": {"type": "string"}, "quantidade": {"type": "number"},
                "valor": {"type": "number", "description": "Valor em R$ quando não houver SKU (ex.: pedido de R$ 8.000)."}}}},
            "data_faturamento": {"type": "string", "description": "Data de faturamento em AAAA-MM-DD (ISO). A pergunta usa DD/MM/AAAA: 07/12/2026 = 2026-12-07. Omitida = data de referência."},
            "uf": {"type": "string", "description": "UF de entrega: o frete é lido da tabela de frete."},
            "reajuste": {"type": "object", "description": "Reajuste determinado por documento (ex.: comunicado).", "properties": {
                "pct": {"type": "number", "description": "Pontos percentuais (6 = 6%)."},
                "skus": {"type": "array", "items": {"type": "string"}, "description": "SKUs atingidos pelo reajuste."},
                "fonte": {"type": "string", "description": "S# do trecho com o percentual."}}, "required": ["pct", "skus", "fonte"]},
            "desconto_volume": {"type": "object", "properties": {
                "faixas": {"type": "array", "items": {"type": "object", "properties": {
                    "minimo": {"type": "number"}, "maximo": {"type": "number", "description": "Omita na faixa 'a partir de'."},
                    "pct": {"type": "number"}}}},
                "fonte": {"type": "string", "description": "S# do trecho com a tabela de faixas (ou ids separados por vírgula)."}},
                "required": ["faixas", "fonte"]},
            "desconto_antecipado": {"type": "object", "description": "Use SOMENTE se a pergunta disser que o pagamento é "
                                    "antecipado (PIX/depósito). Se a forma de pagamento não foi informada, NÃO envie.",
                                    "properties": {"pct": {"type": "number"}, "fonte": {"type": "string"}},
                                    "required": ["pct", "fonte"]},
            "sem_reajuste": {"type": "object", "description": "Use quando a tabela estiver fora da validade e um documento "
                             "posterior vigente declarar que estes itens NÃO mudam de preço.", "properties": {
                                 "motivo": {"type": "string"}, "fonte": {"type": "string"}}, "required": ["motivo", "fonte"]},
            "descontos_cumulativos": {"type": "boolean", "description": "true só se o documento disser que são cumulativos."},
            "limite_cif": {"type": "object", "description": "Valor a partir do qual o frete é CIF para esta UF, segundo a política.",
                           "properties": {"valor": {"type": "number"}, "fonte": {"type": "string"}}, "required": ["valor", "fonte"]}},
            "required": ["itens"]}}},
    {"type": "function", "function": {
        "name": "calcular_prazo",
        "description": "Prazo de entrega em dias úteis = transporte da região (passe min/max e a fonte [S#] da tabela de prazos) "
                       "+ lead time do SKU quando ele estiver sem estoque na tabela de preços.",
        "parameters": {"type": "object", "properties": {
            "transporte_min": {"type": "integer"}, "transporte_max": {"type": "integer"},
            "fonte": {"type": "string", "description": "[S#] do trecho com o prazo de transporte."},
            "sku": {"type": "string"}, "data_faturamento": {"type": "string", "description": "Data de faturamento em AAAA-MM-DD (ISO). A pergunta usa DD/MM/AAAA: 07/12/2026 = 2026-12-07. Omitida = data de referência."}},
            "required": ["transporte_min", "transporte_max", "fonte"]}}},
]


class Ferramentas:
    def __init__(self, indice, data_ref: date, fontes: RegistroFontes):
        self.indice, self.data_ref, self.fontes = indice, data_ref, fontes
        self.saidas: list[str] = []  # para o validador de números
        self.datas_pergunta: list[date] = []  # datas DD/MM/AAAA citadas pelo vendedor (para detectar inversão dia/mês)

    # ------------------------------------------------------------------ infraestrutura

    def executar(self, nome: str, args: dict) -> dict:
        try:
            saida = getattr(self, nome)(**args)
        except TypeError as e:
            saida = {"erro": f"Argumentos inválidos para {nome}: {e}"}
        except KeyError as e:
            saida = {"erro": f"Dado não encontrado: {e}"}
        except ValueError as e:  # datas inválidas, invertidas ou sem documento válido na data
            saida = {"erro": str(e)}
        self.saidas.append(json.dumps(saida, ensure_ascii=False))
        return saida

    def _registrar_trecho(self, chunk: dict) -> str:
        return self.fontes.adicionar(chunk["doc"], chunk["local"], chunk["texto"])

    def _info_doc(self, nome: str) -> dict:
        return self.indice.doc(nome) or {"datas": {}}

    def _validade(self, doc: str) -> str:
        d = self._info_doc(doc)["datas"]
        if d.get("vigencia_inicio") or d.get("vigencia_fim"):
            fim = data_br(d["vigencia_fim"]) if d.get("vigencia_fim") else "sem fim declarado"
            return f"validade {data_br(d.get('vigencia_inicio'))} a {fim}"
        return "sem validade declarada"

    def _registrar_linha(self, tabela: dict, linha: dict) -> str:
        texto = f"{tabela['doc']} ({self._validade(tabela['doc'])}), {linha['_ref']}: {_linha_txt(linha)}"
        return self.fontes.adicionar(tabela["doc"], linha["_ref"], texto)

    def _verificar_regras(self, regras: dict, fontes: dict | None) -> str | None:
        fontes = fontes or {}
        erros = []
        for nome, valor in regras.items():
            if valor in (None, [], 0):
                continue
            bruto = fontes.get(nome) or ""
            ids = [str(s).strip("[] ") for s in (bruto if isinstance(bruto, list) else re.split(r"[,;\s]+", str(bruto)))]
            ids = [s for s in ids if s]
            sid = ", ".join(ids)
            validos = [s for s in ids if s in self.fontes.itens]
            evidencia = "\n".join(self.fontes.itens[s]["texto"] for s in validos)  # a regra pode estar em várias linhas
            if validos and len(validos) == len(ids) and not parametros_sem_evidencia({nome: valor}, evidencia):
                continue
            onde = [f"{s} ({f['doc']} — {f['local']})" for s, f in self.fontes.itens.items()
                    if not parametros_sem_evidencia({nome: valor}, f["texto"])]
            motivo = f"fonte '{sid}' inválida (use o id, ex.: \"S3\", ou lista de ids)" if len(validos) != len(ids) or not ids \
                else f"{valor} não aparece no texto de {sid}"
            dica = (f"o número aparece em: {'; '.join(onde)}. Escolha a fonte vigente de maior autoridade" if onde else
                    "o número não aparece em nenhum trecho recuperado: use buscar_documentos para achar a regra; "
                    "se ela não existir na base, não a use")
            erros.append(f"'{nome}': {motivo}; {dica}")
        return "; ".join(erros) or None

    def _data(self, data_txt: str | None) -> date:
        """Data de faturamento: ISO ou DD/MM/AAAA (nunca mês/dia). Recusa a data se ela parece a citada com dia e mês
        trocados (sinal de leitura no formato americano)."""
        if not data_txt:
            return self.data_ref
        d = ler_data(data_txt)
        if (certa := invertida(d, self.datas_pergunta)) is not None:
            raise ValueError(f"data_faturamento {data_txt} parece invertida: a pergunta cita {br(certa)} (DD/MM/AAAA), "
                             f"que em ISO é {certa.isoformat()}. Chame de novo com a data correta.")
        return d

    def _validade_na_data(self, doc: str, quando: date) -> str | None:
        """Motivo pelo qual o documento NÃO vale na data (ou None se vale)."""
        d = self._info_doc(doc)["datas"]
        ini, fim = d.get("vigencia_inicio"), d.get("vigencia_fim")
        if ini and quando.isoformat() < ini:
            return f"{doc} só vale a partir de {br(ini)}"
        if fim and quando.isoformat() > fim:
            return f"{doc} valeu até {br(fim)}"
        return None

    def _tabela_precos(self, quando: date) -> tuple[dict, str | None]:
        """Tabela de preços cuja vigência cobre a data; senão a mais recente, com aviso."""
        candidatas = [t for t in self.indice.tabelas if _coluna(t, "sku") and _coluna(t, "preco")]
        if not candidatas:
            raise KeyError("nenhuma tabela de preços (colunas SKU e Preço) na base")
        def datas(t):
            return self._info_doc(t["doc"])["datas"]
        for t in candidatas:
            d = datas(t)
            if d.get("vigencia_inicio", "0000") <= quando.isoformat() <= d.get("vigencia_fim", "9999"):
                return t, None
        if all(datas(t).get("vigencia_inicio", "0000") > quando.isoformat() for t in candidatas):
            # Data ANTERIOR a todas as tabelas: uma tabela posterior não comprova preço histórico.
            mais_antiga = min(candidatas, key=lambda t: datas(t).get("vigencia_inicio", ""))
            raise ValueError(f"Não há na base tabela de preços válida em {br(quando)}: a tabela mais antiga "
                             f"({mais_antiga['doc']}) só começa em {br(datas(mais_antiga).get('vigencia_inicio'))}. "
                             "Não use tabela posterior para preço de data anterior: informe essa limitação ao usuário.")
        t = max(candidatas, key=lambda t: datas(t).get("vigencia_inicio", ""))
        return t, (f"NÃO há na base tabela de preços oficial vigente em {br(quando)}. Preços-base lidos de "
                   f"{t['doc']} ({self._validade(t['doc'])}), que está fora da validade nessa data: informe isso ao usuário "
                   "e apresente o resultado como valor ESTIMADO (calculado a partir dessa tabela e, se houver, do "
                   "comunicado de reajuste), não como tabela oficial.")

    def _vencida(self, doc: str, quando: date) -> bool:
        fim = self._info_doc(doc)["datas"].get("vigencia_fim")
        return bool(fim) and quando.isoformat() > fim

    def _nota_impostos(self, doc: str, preferir_local: str = "") -> dict | None:
        """Frase do próprio documento que diz se os valores têm ou não impostos (ex.: 'Preços em R$, sem impostos.')."""
        trechos = sorted((c for c in self.indice.chunks if c["doc"] == doc),
                         key=lambda c: preferir_local not in c["local"])
        for c in trechos:
            for frase in re.split(r"(?<=[.;])\s+|\n", c["texto"]):
                if "sem impostos" in frase.lower():
                    return {"texto": re.sub(r"^linha \d+:\s*", "", frase.strip()), "fonte": self._registrar_trecho(c)}
        return None

    def _docs_posteriores(self, tabela: dict, quando: date) -> list[dict]:
        """Documentos com vigência iniciada depois da tabela e válidos na data: podem alterar os preços dela
        (critérios de vigência e especificidade). Seus trechos viram fontes citáveis."""
        ini_tab = self._info_doc(tabela["doc"])["datas"].get("vigencia_inicio", "")
        saida = []
        for d in self.indice.catalogo:
            ini, fim = d["datas"].get("vigencia_inicio"), d["datas"].get("vigencia_fim", "9999")
            if d["nome"] != tabela["doc"] and ini and ini > ini_tab and ini <= quando.isoformat() <= fim:
                for c in (c for c in self.indice.chunks if c["doc"] == d["nome"]):
                    saida.append({"fonte": self._registrar_trecho(c), "documento": c["doc"], "local": c["local"],
                                  "texto": c["texto"]})
        return saida

    def _linha_sku(self, tabela: dict, sku: str) -> dict:
        col = _coluna(tabela, "sku")
        linha = next((l for l in tabela["linhas"] if _norm(l[col]) == _norm(sku)), None)
        if linha is None:
            raise KeyError(f"SKU {sku} não existe em {tabela['doc']}")
        return linha

    # ------------------------------------------------------------------ ferramentas

    def buscar_documentos(self, consulta: str) -> dict:
        trechos = self.indice.buscar(consulta, k=4)
        return {"trechos": [{"fonte": self._registrar_trecho(c), "documento": c["doc"], "local": c["local"],
                             "texto": c["texto"]} for c in trechos]}

    def consultar_tabela(self, tabela: str, coluna: str | None = None, valor: str | None = None) -> dict:
        t = next((t for t in self.indice.tabelas if _norm(tabela) == _norm(t["nome"])), None) or \
            next((t for t in self.indice.tabelas if _norm(tabela) in _norm(t["nome"])), None)
        if t is None:
            return {"erro": f"Tabela '{tabela}' não existe. Disponíveis: {[x['nome'] for x in self.indice.tabelas]}"}
        linhas = t["linhas"]
        if coluna and valor is not None:
            col = _coluna(t, _norm(coluna))
            if col is None:
                return {"erro": f"Coluna '{coluna}' não existe. Colunas: {t['colunas']}"}
            # Casamento por PALAVRA inteira (não substring): 'ES' não pode casar com 'Nordeste' ou 'estados'.
            procurado = set(tokens(str(valor)))
            linhas = [l for l in linhas if procurado and procurado <= set(tokens(str(l.get(col) or "")))]
            if not linhas:
                existentes = list(dict.fromkeys(str(l.get(col)) for l in t["linhas"] if l.get(col)))[:30]
                return {"documento": t["doc"], "tabela": t["nome"], "linhas": [], "valores_da_coluna": existentes,
                        "resultado": f"Nenhuma linha da tabela '{t['nome']}' contém '{valor}' na coluna '{col}'. "
                                     "Se a tabela é organizada por região e uma linha cobre EXPLICITAMENTE a região dessa UF "
                                     "(ex.: 'Nordeste (todos os estados)' para PE), consulte essa linha. Se nenhuma linha a "
                                     "cobre, a informação não consta: não use a linha de outro estado ou produto."}
        return {"documento": t["doc"], "tabela": t["nome"], "situacao_documento": self._validade(t["doc"]),
                "observacoes": t.get("notas", []),
                "linhas": [{"fonte": self._registrar_linha(t, l), "ref": l["_ref"], "dados": _linha_txt(l)} for l in linhas[:30]]}

    def calcular_orcamento(self, itens: list[dict], data_faturamento: str | None = None, uf: str | None = None,
                           reajuste: dict | None = None, desconto_volume: dict | None = None,
                           desconto_antecipado: dict | None = None, descontos_cumulativos: bool = False,
                           limite_cif: dict | None = None, sem_reajuste: dict | None = None) -> dict:
        if desconto_volume and desconto_volume.get("faixas"):
            # Faixa aberta ("a partir de"): o LLM costuma mandar um máximo artificial (ex.: 999999999); sem limite = sem máximo.
            desconto_volume["faixas"] = [{k: v for k, v in f.items() if not (k == "maximo" and (v is None or v >= 1e8))}
                                         for f in desconto_volume["faixas"]]
        if reajuste and (not reajuste.get("pct") or not reajuste.get("skus")):
            reajuste = None  # reajuste de 0% ou sem SKUs = nenhum reajuste (não pode contornar a trava da tabela vencida)
        regras = {"reajuste": (reajuste or {}).get("pct"), "desconto_volume": (desconto_volume or {}).get("faixas"),
                  "desconto_antecipado": (desconto_antecipado or {}).get("pct"), "limite_cif": (limite_cif or {}).get("valor")}
        fontes = {"reajuste": (reajuste or {}).get("fonte"), "desconto_volume": (desconto_volume or {}).get("fonte"),
                  "desconto_antecipado": (desconto_antecipado or {}).get("fonte"), "limite_cif": (limite_cif or {}).get("fonte")}
        if erro := self._verificar_regras(regras, fontes):
            return {"erro": f"Regras sem evidência: {erro}."}
        quando = self._data(data_faturamento)
        fora = []
        for nome, valor in regras.items():
            if valor in (None, [], 0):
                continue
            bruto = fontes.get(nome) or ""
            ids = [str(s).strip("[] ") for s in (bruto if isinstance(bruto, list) else re.split(r"[,;\s]+", str(bruto)))]
            for s in ids:
                if s in self.fontes.itens and (motivo := self._validade_na_data(self.fontes.itens[s]["doc"], quando)):
                    fora.append(f"'{nome}' ({motivo})")
        if fora:
            return {"erro": f"Regra fora da vigência na data de faturamento {br(quando)}: {'; '.join(fora)}. Um documento "
                            "só comprova condições do seu período de vigência. Não aplique a regra; se a base não tiver "
                            "regra válida para essa data, informe essa limitação ao usuário."}
        faixas_volume = regras["desconto_volume"]
        desconto_antecipado_pct = regras["desconto_antecipado"]
        skus_reajuste = {_norm(s) for s in (reajuste or {}).get("skus", [])}
        for it in itens:
            it["reajuste_pct"] = regras["reajuste"] if it.get("sku") and _norm(it["sku"]) in skus_reajuste else 0
        limite_cif = regras["limite_cif"]

        fontes_usadas, avisos, avisos_usuario = [], [], []  # avisos: para o LLM; avisos_usuario: texto para o vendedor
        itens_calc = []
        precisa_tabela = any(it.get("sku") for it in itens)
        tabela, aviso_tabela = self._tabela_precos(quando) if precisa_tabela else (None, None)
        posteriores = []
        if aviso_tabela:
            avisos.append(aviso_tabela)
            avisos_usuario.append(f"Valores estimados: a tabela de preços mais recente da base ({tabela['doc']}, "
                                  f"{self._validade(tabela['doc'])}) não está vigente em {br(quando)}. "
                                  "Confirme os preços antes de fechar o pedido.")
            posteriores = self._docs_posteriores(tabela, quando)
            ids_post = {p["fonte"] for p in posteriores}
            if posteriores and not reajuste and str((sem_reajuste or {}).get("fonte", "")).strip("[] ") not in ids_post:
                # Preço de tabela vencida não pode ser usado sem decidir sobre os documentos posteriores vigentes.
                return {"erro": "CÁLCULO BLOQUEADO: a tabela de preços está fora da validade na data de faturamento e há "
                                "documentos posteriores vigentes (abaixo) que podem alterar esses preços. Leia-os e chame "
                                "de novo informando OU 'reajuste' {pct, skus, fonte} para os itens reajustados, OU "
                                "'sem_reajuste' {motivo, fonte} citando o trecho que mantém o preço.",
                        "documentos_posteriores_vigentes": posteriores}
            if sem_reajuste:
                avisos.append(f"Preços mantidos sem reajuste: {sem_reajuste.get('motivo')} [{sem_reajuste.get('fonte')}]")
        for it in itens:
            if it.get("sku"):
                linha = self._linha_sku(tabela, it["sku"])
                fontes_usadas.append(self._registrar_linha(tabela, linha))
                itens_calc.append({"sku": it["sku"], "quantidade": it.get("quantidade") or 1,
                                   "preco_base": linha[_coluna(tabela, "preco")], "reajuste_pct": it.get("reajuste_pct") or 0})
            elif it.get("valor") is not None:
                itens_calc.append({"sku": "valor informado", "quantidade": 1, "preco_base": it["valor"],
                                   "reajuste_pct": it.get("reajuste_pct") or 0})
            else:
                return {"erro": "Cada item precisa de 'sku' (+ quantidade) ou de 'valor'."}

        frete_pct = frete_min = None
        tf = None
        if uf:
            fretes = [t for t in self.indice.tabelas if _coluna(t, "uf") and _coluna(t, "%")]
            fretes.sort(key=lambda t: t["doc"] != (tabela or {}).get("doc"))  # prefere a mesma planilha dos preços
            tf = fretes[0] if fretes else None
            linha = next((l for l in tf["linhas"] if _norm(l[_coluna(tf, "uf")]) == _norm(uf)), None) if tf else None
            if linha:
                fontes_usadas.append(self._registrar_linha(tf, linha))
                frete_pct, frete_min = linha[_coluna(tf, "%")], linha[_coluna(tf, "minimo")]
                if self._vencida(tf["doc"], quando):
                    avisos.append(f"Frete lido de {tf['doc']} ({self._validade(tf['doc'])}), fora da validade em "
                                  f"{br(quando)}: apresente o frete como ESTIMADO.")
                    avisos_usuario.append(f"Frete estimado: o percentual e o mínimo de frete para {uf.upper()} vêm de "
                                          f"{tf['doc']} ({self._validade(tf['doc'])}); a base não traz tabela de frete "
                                          f"vigente em {br(quando)}. Confirme o valor antes de fechar o pedido.")
            else:
                avisos.append(f"UF {uf} não consta na tabela de frete. Observações da tabela: {tf.get('notas') if tf else []}")
                orientacao = next((s.strip() for n in (tf or {}).get("notas", []) for s in re.split(r"(?<=\.)\s+", n)
                                   if "listad" in s.lower()), "")
                avisos_usuario.append(f"Frete não calculado: {uf.upper()} não consta na tabela de frete."
                                      + (f" Orientação da tabela: “{re.sub(r'^linha \d+:\s*', '', orientacao)}”"
                                         if orientacao else ""))

        r = calcular_orcamento(itens_calc, faixas_volume=faixas_volume, desconto_antecipado_pct=desconto_antecipado_pct,
                               descontos_cumulativos=descontos_cumulativos, frete_percentual=frete_pct,
                               frete_minimo=frete_min, limite_cif=limite_cif)
        fr = r["frete"]
        if not uf and limite_cif is None:  # frete não foi pedido: sem alerta, sem rótulo de total parcial
            r["alertas"] = [a for a in r["alertas"] if not a.startswith("Frete não calculado")]
            r["memoria"] = [m for m in r["memoria"] if not m.startswith("Frete:")]
            fr = {"modalidade": "não calculado (UF não informada)", "valor": None}
            r["total_parcial"] = False
        # Alertas do cálculo já são texto comercial; o de frete não calculado já foi explicado acima quando há UF.
        avisos_usuario += [a for a in r["alertas"] if not (uf and a.startswith("Frete não calculado"))]
        doc_imp = (tabela or tf or {}).get("doc")
        impostos = self._nota_impostos(doc_imp, (tabela or tf or {}).get("nome", "")) if doc_imp else None
        if impostos:
            fontes_usadas.append(impostos["fonte"])
        return {
            "data_faturamento": br(quando),
            "tabela_de_precos_usada": f"{tabela['doc']} ({self._validade(tabela['doc'])})" if tabela else None,
            "itens": [{"sku": i["sku"], "quantidade": _fmt(i["quantidade"]), "preco_base": brl(i["preco_base"]),
                       "reajuste": pct_txt(i["reajuste_pct"]) if i["reajuste_pct"] else "nenhum",
                       "preco_unitario": brl(i["preco_unitario"]), "total": brl(i["total"])} for i in r["itens"]],
            "subtotal": brl(r["subtotal"]),
            "desconto": f"{r['desconto_tipo']} {pct_txt(r['desconto_pct'])} = {brl(r['desconto_valor'])}",
            "valor_mercadoria": brl(r["valor_mercadoria"]),
            "frete": {"modalidade": fr["modalidade"], "valor": brl(fr["valor"]) if fr["valor"] is not None else None},
            "total": brl(r["total"]) + (" (sem frete: frete não calculado)" if r["total_parcial"] else ""),
            "memoria_de_calculo": r["memoria"],
            "premissas": r["premissas"],
            "alertas": avisos + r["alertas"],
            "avisos_usuario": avisos_usuario,
            **({"valores_sem_impostos": impostos} if impostos else {}),
            "fontes_das_linhas_de_tabela": fontes_usadas,
            **({"documentos_posteriores_vigentes": posteriores} if posteriores else {}),
        }

    def calcular_prazo(self, transporte_min: int, transporte_max: int, fonte: str, sku: str | None = None,
                       data_faturamento: str | None = None) -> dict:
        if erro := self._verificar_regras({"transporte_min": transporte_min, "transporte_max": transporte_max},
                                          {"transporte_min": fonte, "transporte_max": fonte}):
            return {"erro": f"Prazo sem evidência: {erro}."}
        lead, fontes_usadas, avisos, avisos_usuario = None, [], [], []
        if sku:
            quando = self._data(data_faturamento)
            tabela, aviso = self._tabela_precos(quando)
            linha = self._linha_sku(tabela, sku)
            fontes_usadas.append(self._registrar_linha(tabela, linha))
            estoque = linha.get(_coluna(tabela, "estoque"))
            lead_bruto = linha.get(_coluna(tabela, "lead"))
            avisos.append(f"Situação de estoque conforme {tabela['doc']} ({self._validade(tabela['doc'])}): "
                          f"'{_fmt(estoque)}'. Isso NÃO confirma a disponibilidade atual.")
            avisos_usuario.append(f"Estoque e lead time conforme {tabela['doc']} ({self._validade(tabela['doc'])}): "
                                  f"em estoque = “{_fmt(estoque)}”. Isso não confirma a disponibilidade atual; "
                                  "confirme antes de prometer o prazo ao cliente.")
            if aviso:
                avisos.append(aviso)
                avisos_usuario.append(f"Prazo estimado: a tabela usada não está vigente em {br(quando)}.")
            if _norm(estoque).startswith("nao"):
                if lead_bruto is None:
                    avisos.append("Item sem estoque e sem lead time informado na tabela: prazo total não pode ser calculado.")
                    avisos_usuario.append("Item sem estoque e sem lead time na tabela: o prazo total não pode ser calculado.")
                    return {"alertas": avisos, "avisos_usuario": avisos_usuario, "fontes_das_linhas_de_tabela": fontes_usadas}
                lead = int(dec(lead_bruto))
        p = prazo_entrega(transporte_min, transporte_max, lead)
        return {"prazo_dias_uteis": f"{p['minimo']} a {p['maximo']}", "memoria_de_calculo": p["memoria"],
                "conta_a_partir_de": "faturamento" + (" (que só ocorre após a chegada do material)" if lead else ""),
                "alertas": avisos, "avisos_usuario": avisos_usuario, "fontes_das_linhas_de_tabela": fontes_usadas}
