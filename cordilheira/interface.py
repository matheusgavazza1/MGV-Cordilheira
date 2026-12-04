"""Camada visual do Streamlit: identidade, estilo e renderização das mensagens.

Toda a lógica de formatação (nomes amigáveis, citações, status, orçamento) fica em apresentacao.py, que é testada;
aqui só se monta o HTML/markdown. Textos vindos do LLM ou dos documentos são sempre escapados.
"""
from __future__ import annotations

from datetime import date
from html import escape

import streamlit as st

from . import apresentacao as ap
from .prompts import data_br

# --------------------------------------------------------------------------- identidade

def logo(tamanho: int = 28) -> str:
    """Símbolo da Cordilheira: duas montanhas geométricas sobrepostas (azul-petróleo e grafite claro)."""
    return (f'<svg class="logo" width="{tamanho}" height="{tamanho}" viewBox="0 0 40 40" aria-hidden="true">'
            '<path d="M3 33 L16 10 L29 33 Z" fill="#2A9AA1"/>'
            '<path d="M14.5 33 L25.5 15.5 L37 33 Z" fill="#DDE3E7"/>'
            '<path d="M14.5 33 L21.1 22.5 L25.6 30 Z" fill="#1E767C"/>'
            '<path d="M12.3 17.5 L16 10 L19.7 17.5 L17.6 16.1 L16 17.9 L14.4 16.1 Z" fill="#0E1114" opacity=".28"/>'
            '</svg>')


def _icone(nome: str) -> str:
    """Ícones de linha, monocromáticos (herdam a cor do texto)."""
    caminhos = {
        "ok": '<path d="M20 6 9 17l-5-5"/>',
        "vazio": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/><path d="M8.5 8.5l5 5m0-5-5 5"/>',
        "alerta": '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4"/><path d="M12 17.5v.01"/>',
        "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8v.01"/>',
        "doc": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    }
    return ('<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{caminhos[nome]}</svg>')


CSS = """
<style>
:root{--bg:#0E1114;--s1:#14181C;--s2:#1A1F24;--s3:#20262C;--line:#252B31;--line2:#2F363D;--tx:#E6E9EC;--mu:#B3BBC3;
--fa:#8E98A2;--pe:#2A9AA1;--pe2:#6CC7CB;--peb:rgba(42,154,161,.13);--wa:#D4A85E;--wab:rgba(212,168,94,.07);}
html,body,.stApp{font-family:Inter,'Segoe UI',system-ui,-apple-system,Roboto,sans-serif;}
.block-container{max-width:940px;padding-top:2.4rem;padding-bottom:7rem;}
header[data-testid="stHeader"]{background:transparent;}
[data-testid="stDecoration"],[data-testid="stAppDeployButton"],#MainMenu,footer{display:none!important;}
.stMarkdown p,.stMarkdown li{line-height:1.62;}
.stMarkdown strong{color:#F3F5F7;font-weight:600;}
/* ---------- marca ---------- */
.brand{display:flex;align-items:center;gap:.7rem;margin:.2rem 0 1.3rem;}
.brand-t{font-size:.78rem;font-weight:700;letter-spacing:.2em;color:var(--tx);line-height:1.2;}
.brand-s{font-size:.78rem;color:var(--mu);letter-spacing:.02em;}
/* ---------- tela inicial ---------- */
.hero{display:flex;align-items:center;gap:1.1rem;margin:.6rem 0 .3rem;}
.hero-k{font-size:.72rem;font-weight:700;letter-spacing:.22em;color:var(--pe2);margin-bottom:.15rem;}
.hero h1{font-size:1.85rem;font-weight:650;letter-spacing:-.01em;margin:0;padding:0;color:var(--tx);}
.hero-p{color:var(--mu);font-size:.95rem;margin:.75rem 0 1.4rem;max-width:640px;line-height:1.6;}
.sec{font-size:.7rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--fa);margin:.2rem 0 .55rem;}
div[class*="st-key-cat-"]{background:var(--s1);border:1px solid var(--line);border-radius:12px;padding:.95rem .8rem .7rem;gap:.15rem;}
.cat-t{display:flex;align-items:center;gap:.5rem;font-size:.86rem;font-weight:600;color:var(--tx);margin:0 0 .35rem .35rem;}
.cat-t .ic{color:var(--pe2);}
div[class*="st-key-cat-"] button{justify-content:flex-start;background:transparent;border:1px solid transparent;
  padding:.45rem .6rem;min-height:0;color:#C9D0D6;}
div[class*="st-key-cat-"] button:hover{background:var(--s2);border-color:var(--line2);color:var(--tx);}
div[class*="st-key-cat-"] button div,div[class*="st-key-cat-"] button p{text-align:left;justify-content:flex-start;font-size:.88rem;}
/* ---------- mensagens ---------- */
.msg-user{display:flex;justify-content:flex-end;margin:1rem 0 .25rem;}
.msg-user>div{max-width:min(78%,640px);background:#1A292C;border:1px solid #24393C;color:var(--tx);padding:.65rem 1rem;
  border-radius:14px 14px 4px 14px;font-size:.95rem;line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere;}
div[class*="st-key-resp-"]{background:var(--s1);border:1px solid var(--line);border-radius:4px 14px 14px 14px;
  padding:.9rem 1.2rem .85rem;gap:.5rem;}
.resp-head{display:flex;align-items:center;justify-content:space-between;gap:.75rem;flex-wrap:wrap;margin-bottom:.35rem;}
.resp-who{font-size:.72rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--fa);}
.pill{display:inline-flex;align-items:center;gap:.35rem;font-size:.74rem;font-weight:500;padding:.18rem .6rem;
  border-radius:999px;border:1px solid var(--line2);color:var(--mu);white-space:nowrap;}
.pill.verificada{color:var(--pe2);border-color:rgba(42,154,161,.35);background:var(--peb);}
.pill.nao_confirmada{color:var(--wa);border-color:rgba(212,168,94,.35);background:var(--wab);}
.ic{width:15px;height:15px;flex:none;}
.pill .ic{width:13px;height:13px;}
div[class*="st-key-resp-"] .stMarkdown{font-size:.96rem;}
div[class*="st-key-resp-"] .stMarkdown p{margin-bottom:.5rem;}
div[class*="st-key-resp-"] .stMarkdown ul{padding-left:1.15rem;margin:.2rem 0 .4rem;}
div[class*="st-key-resp-"] .stMarkdown li{margin:.15rem 0;}
.hl{color:#86D5D8;font-weight:600;white-space:nowrap;}
.cits{white-space:nowrap;margin-left:.22em;cursor:help;}
.cit{display:inline-block;box-sizing:border-box;min-width:1.4em;padding:0 .32em;font-size:.72em;line-height:1.4;
  font-weight:600;font-variant-numeric:tabular-nums;text-align:center;border-radius:4px;background:var(--peb);
  color:var(--pe2);border:1px solid rgba(42,154,161,.28);vertical-align:.1em;}
.cit+.cit{margin-left:.16em;}
/* ---------- tabela do orçamento ---------- */
.tbl{overflow-x:auto;border:1px solid var(--line);border-radius:10px;}
table.orc{width:100%;border-collapse:collapse;font-size:.86rem;margin:0;}
table.orc th{font-size:.68rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--fa);
  text-align:left;padding:.55rem .75rem;background:var(--s2);border-bottom:1px solid var(--line);white-space:nowrap;}
table.orc td{padding:.5rem .75rem;border-bottom:1px solid var(--line);color:#D5DADF;}
table.orc .n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;}
table.orc tfoot td{color:var(--mu);border-bottom:none;border-left:none;border-right:none;padding:.35rem .75rem;}
table.orc tfoot td:last-child{border-left:1px solid var(--line);}
table.orc tfoot tr:first-child td{padding-top:.6rem;border-top:1px solid var(--line2);}
table.orc tfoot tr.tot td{color:var(--tx);font-weight:650;font-size:.95rem;padding:.55rem .75rem .65rem;}
table.orc tfoot tr.tot td.n{color:#86D5D8;}
table.orc td.sku{font-family:'Cascadia Mono',Consolas,monospace;font-size:.82rem;white-space:nowrap;}
.note{font-size:.8rem;color:var(--fa);margin-top:.45rem;}
/* ---------- avisos e premissas ---------- */
.notice{border:1px solid var(--line);border-left:3px solid var(--wa);background:var(--wab);border-radius:8px;
  padding:.6rem .85rem;font-size:.86rem;color:#D9DEE2;margin-top:.35rem;}
.notice.premissa{border-left-color:var(--pe);background:rgba(42,154,161,.05);}
.notice-t{display:flex;align-items:center;gap:.45rem;font-size:.72rem;font-weight:700;letter-spacing:.1em;
  text-transform:uppercase;color:var(--wa);margin-bottom:.3rem;}
.notice.premissa .notice-t{color:var(--pe2);}
.notice ul{margin:0;padding-left:1.05rem;}.notice li{margin:.18rem 0;line-height:1.5;}
.notice-f{font-size:.76rem;color:var(--fa);margin-top:.35rem;}
/* ---------- fontes ---------- */
.refs{border-top:1px solid var(--line);padding-top:.7rem;}
.ref-doc{display:flex;gap:.6rem;padding:.3rem 0;align-items:flex-start;}
.ref-doc>.ic{color:var(--fa);margin-top:.15rem;}
.ref-name{font-size:.84rem;font-weight:600;color:#D5DADF;}
.ref-locs{display:flex;flex-wrap:wrap;gap:.3rem .9rem;margin-top:.15rem;}
.ref-loc{font-size:.8rem;color:var(--mu);overflow-wrap:anywhere;}
.ref-loc b{display:inline-block;min-width:1.2em;padding:0 .28em;margin-right:.35em;font-size:.68rem;border-radius:4px;
  background:var(--peb);color:var(--pe2);text-align:center;font-weight:600;}
.ref-loc i{font-style:normal;color:var(--fa);font-size:.74rem;margin-left:.3em;}
.orig{font-size:.82rem;margin:.1rem 0 .55rem;}
.orig-h{display:flex;gap:.5rem;align-items:baseline;flex-wrap:wrap;color:#D5DADF;}
.orig-h b{color:var(--pe2);font-weight:600;}
.orig code{font-size:.78rem;color:#C9D0D6;background:var(--s2);padding:.05rem .35rem;border-radius:4px;overflow-wrap:anywhere;}
.orig details{margin-top:.2rem;}.orig summary{cursor:pointer;color:var(--fa);font-size:.76rem;}
.trecho{white-space:pre-wrap;font-size:.78rem;line-height:1.5;color:var(--mu);background:var(--bg);
  border:1px solid var(--line);border-radius:8px;padding:.6rem .75rem;margin-top:.35rem;max-height:260px;overflow:auto;}
/* ---------- memória e detalhes ---------- */
ol.memo{margin:.1rem 0 .2rem;padding-left:1.2rem;font-size:.84rem;color:#D0D6DB;}
ol.memo li{margin:.22rem 0;line-height:1.5;font-variant-numeric:tabular-nums;}
.kv{display:grid;grid-template-columns:minmax(140px,max-content) 1fr;gap:.3rem 1.2rem;font-size:.82rem;}
.kv dt{color:var(--fa);}.kv dd{margin:0;color:#D0D6DB;overflow-wrap:anywhere;}
div[class*="st-key-resp-"] [data-testid="stExpander"] details{border:1px solid var(--line);border-radius:10px;background:transparent;}
div[class*="st-key-resp-"] [data-testid="stExpander"] summary{padding:.45rem .8rem;}
div[class*="st-key-resp-"] [data-testid="stExpander"] summary p{font-size:.82rem;color:var(--mu);}
div[class*="st-key-resp-"] [data-testid="stExpanderDetails"]{padding:.3rem .9rem .8rem;}
/* ---------- barra lateral ---------- */
section[data-testid="stSidebar"] .block-container{padding-top:1.6rem;}
.docs{display:flex;flex-direction:column;gap:.45rem;}
.doc{border:1px solid var(--line);border-radius:10px;padding:.55rem .7rem;background:var(--s1);}
.doc-name{font-size:.85rem;font-weight:600;color:var(--tx);line-height:1.35;}
.doc-name span{font-weight:400;color:var(--fa);margin-left:.3rem;white-space:nowrap;}
.doc-meta{display:flex;align-items:center;gap:.5rem;font-size:.72rem;color:var(--fa);margin-top:.3rem;}
.doc-file{font-family:'Cascadia Mono',Consolas,monospace;font-size:.68rem;color:var(--fa);margin-top:.25rem;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.doc-pend{font-size:.74rem;color:var(--wa);margin-top:.25rem;}
.doc-vig{font-size:.74rem;color:var(--mu);margin-top:.25rem;}
.hist-g{font-size:.68rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--fa);margin:.7rem 0 .15rem .2rem;}
.hist-vazio{font-size:.8rem;color:var(--fa);margin:.2rem 0 .4rem .2rem;}
section[data-testid="stSidebar"] div[class*="st-key-hist-"] button{justify-content:flex-start;min-height:0;padding:.32rem .55rem;
  border:1px solid transparent;background:transparent;color:#C9D0D6;}
section[data-testid="stSidebar"] div[class*="st-key-hist-"] button:hover{background:var(--s2);border-color:var(--line2);color:var(--tx);}
section[data-testid="stSidebar"] div[class*="st-key-histatual-"] button{background:var(--s2);border-color:var(--line2);color:var(--tx);}
section[data-testid="stSidebar"] div[class*="st-key-hist"] button p{font-size:.84rem;text-align:left;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis;}
section[data-testid="stSidebar"] div[class*="st-key-hist"] button div{justify-content:flex-start;overflow:hidden;}
section[data-testid="stSidebar"] [data-testid="stPopover"] button{min-height:0;padding:.32rem .35rem;border-color:transparent;
  background:transparent;}
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"]{gap:.2rem;align-items:center;}
[data-testid="InputInstructions"]{display:none;}
.st-key-idioma{position:absolute;width:1px;height:1px;overflow:hidden;opacity:0;pointer-events:none;}
.chip{font-size:.66rem;font-weight:600;padding:.1rem .45rem;border-radius:999px;white-space:nowrap;border:1px solid var(--line2);color:var(--mu);}
.chip.vigente{color:var(--pe2);border-color:rgba(42,154,161,.35);background:var(--peb);}
.chip.vencido{color:var(--wa);border-color:rgba(212,168,94,.35);background:var(--wab);}
.side-note{font-size:.76rem;color:var(--fa);line-height:1.5;}
.side-note code{font-size:.72rem;overflow-wrap:anywhere;}
/* ---------- campo de digitação ---------- */
[data-testid="stBottomBlockContainer"]{max-width:940px;padding-bottom:1.4rem;}
[data-testid="stChatInput"]{background:var(--s1)!important;border:1px solid var(--line2)!important;border-radius:14px!important;
  box-shadow:0 10px 30px rgba(0,0,0,.35);}
[data-testid="stChatInput"]:focus-within{border-color:var(--pe)!important;box-shadow:0 0 0 3px rgba(42,154,161,.16);}
[data-testid="stChatInput"] textarea{font-size:.95rem!important;}
[data-testid="stChatInputSubmitButton"]{border-radius:10px!important;}
@media (max-width:640px){
  .block-container{padding-top:1.4rem;}
  .msg-user>div{max-width:92%;}
  div[class*="st-key-resp-"]{padding:.85rem .9rem;}
  .hero h1{font-size:1.45rem;}
  .kv{grid-template-columns:1fr;}
  /* tabela do orçamento no celular: produto, quantidade, preço unitário e total cabem sem rolagem */
  table.orc .mo{display:none;}
  table.orc{font-size:.74rem;}
  table.orc th{font-size:.6rem;letter-spacing:.03em;padding:.5rem .45rem;white-space:normal;}
  table.orc td,table.orc tfoot td,table.orc tfoot tr.tot td{padding-left:.45rem;padding-right:.45rem;}
  table.orc td.sku{font-size:.74rem;}
}
.st-key-histlista [data-testid="stVerticalBlock"]{gap:.1rem;}
</style>
"""


_IDIOMA = """<script>
// O index do Streamlit declara lang="en": o tradutor do navegador então "traduz" a página do inglês e converte
// datas como se fossem americanas (01/10/2026 vira 10/01/2026). Declaramos pt-BR e pedimos para não traduzir.
const d = window.parent.document, h = d.documentElement;
h.lang = "pt-BR"; h.setAttribute("translate", "no"); h.classList.add("notranslate");
if (!d.querySelector('meta[name="google"]')) {
  const m = d.createElement("meta"); m.name = "google"; m.content = "notranslate"; d.head.appendChild(m);
}
</script>"""


def aplicar_estilo() -> None:
    st.html(CSS)
    with st.container(key="idioma"):  # iframe invisível (CSS .st-key-idioma): só executa o script acima
        st.iframe(_IDIOMA, height=1)


def _md(html: str) -> None:
    st.markdown(html, unsafe_allow_html=True)


# --------------------------------------------------------------------------- barra lateral

def marca_lateral() -> None:
    _md(f'<div class="brand">{logo(30)}<div><div class="brand-t">CORDILHEIRA</div>'
        '<div class="brand-s">Assistente Comercial</div></div></div>')


def lista_documentos(catalogo: list[dict], cfg: dict, ref: date) -> None:
    partes = ['<div class="docs">']
    for d in sorted(catalogo, key=lambda d: -d["autoridade"]):
        cod, rot = ap.situacao_curta(d, ref)
        pend = "".join(f'<div class="doc-pend">{escape(p)}</div>' for p in d.get("pendencias", []))
        nome = ap.nome_amigavel(d["nome"], catalogo, cfg).partition(" · ")[0]
        partes.append(f'<div class="doc"><div class="doc-name">{escape(nome)}</div>'
                      f'<div class="doc-meta"><span class="chip {cod}">{rot}</span>Autoridade {d["autoridade"]} de 5</div>'
                      f'<div class="doc-vig">{escape(ap.vigencia_texto(d))}</div>'
                      f'<div class="doc-file" title="{escape(d["nome"])}">{escape(d["nome"])}</div>{pend}</div>')
    partes.append("</div>")
    _md("".join(partes))


def historico_lateral(grupos: list[tuple[str, list[dict]]], atual: str | None, abrir, renomear, excluir) -> None:
    """Conversas gravadas, agrupadas por data (Hoje, Ontem, DD/MM/AAAA), da mais recente para a mais antiga."""
    _md('<div class="sec" style="margin-top:1rem">Histórico</div>')
    if not grupos:
        _md('<div class="hist-vazio">As conversas aparecem aqui e ficam salvas neste computador.</div>')
        return
    with st.container(height=300 if sum(len(c) for _, c in grupos) > 8 else "content", border=False, key="histlista"):
        for rotulo, conversas in grupos:
            _md(f'<div class="hist-g">{escape(rotulo)}</div>')
            for c in conversas:
                cid = c["id"]
                col1, col2 = st.columns([0.84, 0.16], vertical_alignment="center")
                prefixo = "histatual" if cid == atual else "hist"
                col1.button(c["titulo"], key=f"{prefixo}-{cid}", on_click=abrir, args=(cid,), width="stretch",
                            help=c["titulo"])
                with col2.popover("", icon=":material/more_horiz:", help="Renomear ou excluir"):
                    st.text_input("Nome da conversa", value=c["titulo"], key=f"nome-{cid}", max_chars=120)
                    st.button("Salvar nome", key=f"ren-{cid}", on_click=renomear, args=(cid,), width="stretch",
                              icon=":material/edit:")
                    st.button("Excluir conversa", key=f"del-{cid}", on_click=excluir, args=(cid,), width="stretch",
                              icon=":material/delete:")


# --------------------------------------------------------------------------- tela inicial

CATEGORIAS = [
    ("Preços e orçamentos", '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.2"/>', [
        "Qual o preço do ST-AUT-750-23 para um pedido faturado em 10/12/2026?",
        "Monte o orçamento: 50 rolos de ST-500-30 e 10 caixas de FT-48-45, entrega em Curitiba (PR), faturamento em "
        "07/12/2026, pagamento via PIX.",
        "Qual o preço do saco de lixo 200 L preto para faturamento em dezembro de 2026?"]),
    ("Frete e prazos de entrega", '<path d="M3 6h11v10H3z"/><path d="M14 9h4l3 3v4h-7"/><circle cx="7" cy="17.5" r="1.6"/><circle cx="17" cy="17.5" r="1.6"/>', [
        "Um cliente do Espírito Santo vai fazer um pedido de R$ 8.000,00. O frete é grátis?",
        "Qual o prazo de entrega da sacola 40x50 (SC-4050) para um cliente em Recife (PE)?"]),
    ("Descontos e pagamento", '<path d="M19 5 5 19"/><circle cx="7" cy="7" r="2.2"/><circle cx="17" cy="17" r="2.2"/>', [
        "Um pedido de R$ 25.000,00 será pago via PIX. Qual desconto devo aplicar?",
        "Um cliente novo quer pagar o primeiro pedido, de R$ 12.000,00, no cartão de crédito em 3x. É possível?"]),
    ("Políticas e atendimento", '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/><path d="m9 12 2 2 4-4"/>', [
        "Qual é o pedido mínimo?",
        "Qual o prazo para o cliente devolver um produto por arrependimento?"]),
]


def boas_vindas(ao_escolher) -> None:
    _md(f'<div class="hero">{logo(46)}<div><div class="hero-k">CORDILHEIRA EMBALAGENS</div>'
        '<h1>Assistente Comercial</h1></div></div>'
        '<div class="hero-p">Consulte preços, frete, prazos, descontos e políticas. Cada resposta é baseada '
        'exclusivamente nos documentos oficiais da empresa e indica a fonte de cada informação.</div>'
        '<div class="sec">Perguntas sugeridas</div>')
    colunas = st.columns(2, gap="small")
    for i, (titulo, icone, perguntas) in enumerate(CATEGORIAS):
        with colunas[i % 2], st.container(key=f"cat-{i}"):
            _md(f'<div class="cat-t"><svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
                f'stroke-linecap="round" stroke-linejoin="round">{icone}</svg>{titulo}</div>')
            for j, p in enumerate(perguntas):
                st.button(p.replace("R$ ", "R$ "), key=f"sug-{i}-{j}", on_click=ao_escolher, args=(p,), width="stretch")


# --------------------------------------------------------------------------- mensagens

def mensagem_usuario(texto: str) -> None:
    _md(f'<div class="msg-user"><div>{escape(texto)}</div></div>')


_ROTULO_FERRAMENTA = {"buscar_documentos": "busca nos documentos", "consultar_tabela": "consulta a tabela",
                      "calcular_orcamento": "cálculo de orçamento", "calcular_prazo": "cálculo de prazo"}


def _tabela_orcamento(orc: dict) -> str:
    linhas = "".join(
        f'<tr><td class="sku">{escape(i["sku"])}</td><td class="n">{escape(str(i["quantidade"]))}</td>'
        f'<td class="n mo">{escape(i["preco_base"])}</td><td class="n mo">{escape(i["reajuste"] if i["reajuste"] != "nenhum" else "—")}</td>'
        f'<td class="n">{escape(i["preco_unitario"])}</td><td class="n">{escape(i["total"])}</td></tr>' for i in orc.get("itens", []))
    resumo = ap.resumo_orcamento(orc)
    rodape = "".join(f'<tr class="{"tot" if k == "Total" else ""}"><td colspan="2">{escape(k)}</td>'
                     f'<td class="mo"></td><td class="mo"></td><td></td><td class="n">{escape(v)}</td></tr>'
                     for k, v in resumo)
    # colunas "mo" (preço base e reajuste) somem no celular; o preço unitário já traz o reajuste
    cab = "".join(f'<th class="{"" if k == 0 else "n"}{" mo" if k in (2, 3) else ""}">{escape(c)}</th>'
                  for k, c in enumerate(ap.CABECALHO_ORCAMENTO))
    return (f'<div class="tbl"><table class="orc"><thead><tr>{cab}</tr></thead>'
            f'<tbody>{linhas}</tbody><tfoot>{rodape}</tfoot></table></div>')


def _nota_impostos(orc: dict, numero_de: dict, texto_ja_diz: bool = False) -> str:
    imp = (orc or {}).get("valores_sem_impostos")
    if not imp or texto_ja_diz:
        return ""
    n = numero_de.get(imp.get("fonte"))
    selo = f'<span class="cits"><span class="cit">{n}</span></span>' if n else ""
    return f'<div class="note">Valores sem impostos, conforme a base{selo}.</div>'


def mensagem_assistente(r: dict, catalogo: list[dict], cfg: dict, chave: str) -> None:
    texto = r.get("texto") or r["resposta"]
    status, rotulo = ap.status_resposta(r)
    icone = {"verificada": "ok", "sem_evidencia": "vazio", "nao_confirmada": "alerta"}[status]
    rotulos = {f["id"]: ap.nome_amigavel(f["doc"], catalogo, cfg).partition(" · ")[0] + " · " + ap.local_amigavel(f["local"])
               for f in r.get("fontes_citadas", [])}
    corpo, numeros = ap.formatar_resposta(texto, list(rotulos), rotulos)
    grupos = ap.referencias(r, numeros, catalogo, cfg) if status != "nao_confirmada" else []
    numero_de = {it["id"]: it["n"] for g in grupos for it in g["itens"]}
    orc, prazo = r.get("orcamento"), r.get("prazo")
    ja_diz = "sem impostos" in texto.lower()  # evita repetir a observação que o texto já traz

    with st.container(key=f"resp-{chave}"):
        _md(f'<div class="resp-head"><span class="resp-who">Assistente Cordilheira</span>'
            f'<span class="pill {status}">{_icone(icone)}{rotulo}</span></div>')
        _md(corpo)

        if orc and len(orc.get("itens", [])) > 1:  # orçamento com vários itens: tabela visível
            _md('<div class="sec">Orçamento</div>' + _tabela_orcamento(orc) + _nota_impostos(orc, numero_de, ja_diz))
        elif orc and orc.get("valores_sem_impostos") and not ja_diz:
            _md(_nota_impostos(orc, numero_de))

        avisos = [ap.amigavel_em_texto(a, catalogo, cfg) for a in r.get("avisos", [])]
        if avisos:
            _md(f'<div class="notice"><div class="notice-t">{_icone("alerta")}Atenção</div><ul>'
                + "".join(f"<li>{escape(a)}</li>" for a in avisos) + "</ul></div>")
        if r.get("premissas"):
            _md(f'<div class="notice premissa"><div class="notice-t">{_icone("info")}Premissas do cálculo</div><ul>'
                + "".join(f"<li>{escape(ap.amigavel_em_texto(p, catalogo, cfg))}</li>" for p in r["premissas"])
                + '</ul><div class="notice-f">Os documentos não definem estes pontos; confirme com a área comercial se necessário.</div></div>')

        if grupos:
            titulo = "Documentos consultados" if status == "sem_evidencia" else "Fontes"
            html = [f'<div class="refs"><div class="sec">{titulo}</div>']
            for g in grupos:
                locs = "".join(f'<span class="ref-loc"><b>{it["n"]}</b>{escape(it["local"])}'
                               + ('<i>usado no cálculo</i>' if it["calculo"] else "") + "</span>" for it in g["itens"])
                html.append(f'<div class="ref-doc">{_icone("doc")}<div><div class="ref-name">{escape(g["nome"])}</div>'
                            f'<div class="ref-locs">{locs}</div></div></div>')
            _md("".join(html) + "</div>")
            with st.expander("Documentos originais e trechos", icon=":material/description:"):
                html = []
                for g, it in sorted(((g, it) for g in grupos for it in g["itens"]), key=lambda x: x[1]["n"]):
                    trecho = (f'<details><summary>Ver trecho</summary><div class="trecho">{escape(it["trecho"])}</div></details>'
                              if it["trecho"] else "")
                    html.append(f'<div class="orig"><div class="orig-h"><b>{it["n"]}</b><code>{escape(g["doc"])}</code>'
                                f'<span>{escape(it["local_original"])}</span></div>{trecho}</div>')
                _md("".join(html))

        calc_orc, calc_prazo = ap.calculo_efetivo(orc), ap.prazo_efetivo(prazo)
        if calc_orc or calc_prazo:  # só quando houve conta de fato (não para leitura direta de um valor)
            with st.expander("Memória de cálculo", icon=":material/calculate:"):
                html = []
                if calc_orc:
                    if len(orc.get("itens", [])) == 1:
                        html.append(_tabela_orcamento(orc))
                    elif not orc.get("itens"):
                        html.append('<dl class="kv">' + "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>"
                                                                for k, v in ap.resumo_orcamento(orc)) + "</dl>")
                    passos = list(orc.get("memoria_de_calculo", []))
                    if orc.get("tabela_de_precos_usada"):
                        passos.insert(0, f"Preços-base: {ap.amigavel_em_texto(orc['tabela_de_precos_usada'], catalogo, cfg)}; "
                                         f"faturamento em {data_br(orc.get('data_faturamento'))}")
                    if passos:
                        html.append('<ol class="memo">' + "".join(f"<li>{escape(p)}</li>" for p in passos) + "</ol>")
                if calc_prazo:
                    html.append('<ol class="memo"><li>Prazo de entrega: ' + escape(str(prazo.get("memoria_de_calculo", "")))
                                + f', contado a partir do {escape(prazo.get("conta_a_partir_de", "faturamento"))}</li></ol>')
                _md("".join(html))

        with st.expander("Detalhes técnicos", icon=":material/tune:"):
            uso = r.get("uso", {})
            tent = r.get("tentativas", [])
            if r.get("validada"):
                verif = f"aprovada na {len(tent)}ª tentativa" if tent else "aprovada"
            else:
                verif = f"reprovada em {len(tent)} tentativas; conteúdo não exibido"
            problemas = "; ".join(p for t in tent for p in t.get("problemas", []))
            ferramentas = ", ".join(dict.fromkeys(_ROTULO_FERRAMENTA.get(t["ferramenta"], t["ferramenta"])
                                                  for t in r.get("ferramentas", []))) or "nenhuma"
            itens = [("Validação automática", verif)]
            if problemas:
                itens.append(("Problemas detectados", problemas))
            itens += [("Etapas executadas", ferramentas),
                      ("Data de referência", data_br(r.get("data_referencia"))),
                      ("Chamadas ao modelo", str(uso.get("chamadas", 0))),
                      ("Tokens", f"{uso.get('entrada', 0):,} entrada ({uso.get('entrada_cache', 0):,} em cache) · "
                                 f"{uso.get('saida', 0):,} saída".replace(",", ".")),
                      ("Custo estimado", f"US$ {uso.get('custo_usd', 0):.4f}")]
            _md('<dl class="kv">' + "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in itens) + "</dl>")
