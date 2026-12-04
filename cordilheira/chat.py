"""Orquestração de uma pergunta: recupera -> LLM (com ferramentas) -> valida -> responde.

    python -m cordilheira.chat "Qual o pedido mínimo?"

Se o validador reprovar a resposta, o LLM recebe os problemas e tem UMA nova tentativa.
Se reprovar de novo, a resposta duvidosa é descartada e o usuário recebe a mensagem de não confirmação.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date

from . import custos, prompts, settings
from .apresentacao import sem_citacoes, tabela_orcamento_md
from .datas import datas_no_texto
from .tools import SCHEMAS, Ferramentas, RegistroFontes
from .validate import extrair_citacoes, validar_resposta

NAO_CONFIRMADO = ("Não foi possível confirmar essa informação nos documentos da base. Para não arriscar um dado errado, "
                  "prefiro não responder. Reformule a pergunta com mais detalhes ou confirme com a área responsável.")
MAX_RODADAS_FERRAMENTA = 8


class Assistente:
    def __init__(self, indice, cliente, modelo: str = settings.OPENAI_MODEL, data_ref: date | None = None, k: int = 6):
        self.indice, self.cliente, self.modelo, self.k = indice, cliente, modelo, k
        self.data_ref = data_ref or settings.data_referencia()

    def _chamar(self, mensagens: list, uso: dict) -> object:
        custos.checar_orcamento()
        resp = self.cliente.chat.completions.create(model=self.modelo, messages=mensagens, tools=SCHEMAS, temperature=0)
        linha = custos.registrar(self.modelo, resp.usage, "chat")
        for k in ("entrada", "entrada_cache", "saida", "custo_usd"):
            uso[k] = uso.get(k, 0) + linha[k]
        uso["chamadas"] = uso.get("chamadas", 0) + 1
        return resp.choices[0].message

    def _rodar(self, mensagens: list, ferramentas: Ferramentas, uso: dict, trilha: list) -> str | None:
        for _ in range(MAX_RODADAS_FERRAMENTA):
            msg = self._chamar(mensagens, uso)
            if not msg.tool_calls:
                return msg.content or ""
            mensagens.append({"role": "assistant", "content": msg.content, "tool_calls": [
                {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls]})
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                saida = ferramentas.executar(tc.function.name, args)
                trilha.append({"ferramenta": tc.function.name, "argumentos": args, "resultado": saida})
                mensagens.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(saida, ensure_ascii=False)})
        return None

    @staticmethod
    def _ultimo(trilha: list, ferramenta: str) -> dict | None:
        return next((t["resultado"] for t in reversed(trilha)
                     if t["ferramenta"] == ferramenta and "erro" not in t["resultado"]), None)

    @staticmethod
    def _compor(texto: str, orcamento: dict | None) -> str:
        """Texto final completo (CLI, avaliação, histórico). Partes determinísticas, que não dependem do LLM:
        tabela do orçamento com mais de um item e premissas do cálculo (ambiguidades declaradas pelo código)."""
        partes = [texto.rstrip()]
        if orcamento and len(orcamento.get("itens", [])) > 1:
            partes.append("**Orçamento**\n\n" + tabela_orcamento_md(orcamento))
        if orcamento and orcamento.get("premissas"):
            partes.append("**Premissas adotadas no cálculo** (os documentos não definem estes pontos):\n"
                          + "\n".join(f"- {p}" for p in orcamento["premissas"]))
        return "\n\n".join(partes)

    def responder(self, pergunta: str, historico: list[dict] | None = None) -> dict:
        fontes = RegistroFontes()
        for c in self.indice.buscar(pergunta, k=self.k):
            fontes.adicionar(c["doc"], c["local"], c["texto"])
        ferramentas = Ferramentas(self.indice, self.data_ref, fontes)
        ferramentas.datas_pergunta = datas_no_texto(pergunta)  # DD/MM/AAAA, nunca lidas como mês/dia
        mensagens = [{"role": "system", "content": prompts.sistema(self.indice.catalogo, self.indice.tabelas, self.data_ref)}]
        for m in (historico or [])[-4:]:  # contexto curto da conversa, sem as citações antigas
            mensagens.append({"role": m["role"], "content": sem_citacoes(m["content"])})
        mensagens.append({"role": "user", "content": prompts.contexto(fontes.itens, pergunta)})

        uso, trilha, tentativas = {}, [], []
        resposta = None
        for tentativa in (1, 2):
            texto = self._rodar(mensagens, ferramentas, uso, trilha)
            problemas = ["limite de rodadas de ferramenta atingido"] if texto is None else \
                validar_resposta(texto, fontes.itens, [pergunta] + ferramentas.saidas)
            tentativas.append({"tentativa": tentativa, "resposta": texto, "problemas": problemas})
            if not problemas:
                resposta = texto
                break
            if texto is not None:
                mensagens.append({"role": "assistant", "content": texto})
            if any(p.startswith("números sem respaldo") for p in problemas):
                problemas = problemas + ["esses números parecem contas feitas de cabeça: obtenha-os chamando calcular_prazo "
                                         "(prazos) ou calcular_orcamento (valores) e use exatamente o resultado da ferramenta"]
            mensagens.append({"role": "user", "content":
                "VALIDAÇÃO AUTOMÁTICA REPROVOU a resposta: " + "; ".join(problemas) + ". Fontes disponíveis para citar: "
                + ", ".join(f"[{s}] {f['doc']} — {f['local']}" for s, f in fontes.itens.items()) + ". Reescreva usando apenas o que as fontes "
                "e as ferramentas sustentam, com citações [S#] válidas. Números só se vierem das fontes ou das ferramentas "
                "(use as ferramentas para qualquer conta). Se não houver sustentação, diga que não encontrou a informação."})

        validada = resposta is not None
        texto = resposta if validada else NAO_CONFIRMADO
        # Resultados de cálculo só entram na resposta quando ela foi validada (nada de conteúdo duvidoso).
        orcamento = self._ultimo(trilha, "calcular_orcamento") if validada else None
        prazo = self._ultimo(trilha, "calcular_prazo") if validada else None
        resposta = self._compor(texto, orcamento) if validada else texto
        citadas = extrair_citacoes(texto)
        # Linhas de tabela que alimentaram cálculos bem-sucedidos: listadas de forma determinística (não dependem do LLM).
        calculo = [] if not validada else list(dict.fromkeys(
            s for t in trilha if t["ferramenta"].startswith("calcular") and "erro" not in t["resultado"]
            for s in t["resultado"].get("fontes_das_linhas_de_tabela", []) if s not in citadas))
        avisos = [] if not validada else list(dict.fromkeys(
            a for t in trilha if t["ferramenta"].startswith("calcular") and "erro" not in t["resultado"]
            for a in t["resultado"].get("avisos_usuario", [])))

        def fonte(s: str) -> dict:
            f = fontes.itens[s]
            return {"id": s, "doc": f["doc"], "local": f["local"], "trecho": f["texto"][:1500]}

        return {
            "pergunta": pergunta,
            "resposta": resposta,
            "texto": texto,
            "orcamento": orcamento,
            "prazo": prazo,
            "premissas": (orcamento or {}).get("premissas", []),
            "avisos": avisos,
            "validada": validada,
            "fontes_citadas": [fonte(s) for s in citadas if s in fontes.itens],
            "fontes_calculo": [fonte(s) for s in calculo],
            "fontes_consultadas": [{"id": s, "doc": f["doc"], "local": f["local"]} for s, f in fontes.itens.items()],
            "ferramentas": trilha,
            "tentativas": tentativas,
            "uso": uso,
            "data_referencia": self.data_ref.isoformat(),
        }


def formatar_fontes(resultado: dict) -> str:
    linhas = [f"[{f['id']}] {f['doc']} — {f['local']}" for f in resultado["fontes_citadas"]]
    linhas += [f"[{f['id']}] {f['doc']} — {f['local']} (dado de tabela usado no cálculo)" for f in resultado["fontes_calculo"]]
    return "\n".join(linhas)


def criar_assistente() -> Assistente:
    from openai import OpenAI

    from .indice import EmbedderOpenAI, Indice

    cliente = OpenAI()
    k = int(settings.carregar_fontes().get("recuperacao", {}).get("top_k", 6))
    return Assistente(Indice(EmbedderOpenAI(cliente, settings.OPENAI_EMBEDDING_MODEL)), cliente, k=k)


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit('Uso: python -m cordilheira.chat "sua pergunta"')
    r = criar_assistente().responder(" ".join(sys.argv[1:]))
    print(r["resposta"])
    if r["fontes_citadas"] or r["fontes_calculo"]:
        print("\nFontes:\n" + formatar_fontes(r))
    print(f"\n(validada: {r['validada']} | tokens: {r['uso'].get('entrada', 0)} entrada, {r['uso'].get('saida', 0)} saída "
          f"| US$ {r['uso'].get('custo_usd', 0):.5f})")


if __name__ == "__main__":
    main()
