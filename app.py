"""Interface web do assistente comercial.

    streamlit run app.py      ->  abre http://localhost:8501

A parte visual fica em cordilheira/interface.py; a formatação testável, em cordilheira/apresentacao.py;
o histórico de conversas (SQLite local em data/), em cordilheira/historico.py.

Fluxo de uma pergunta (duas execuções do script, para a tela nunca mostrar conteúdo antigo):
  1. o vendedor envia -> a pergunta é gravada no histórico, marcada como "pendente" e a tela é redesenhada
     já sem a apresentação inicial;
  2. a execução seguinte mostra a conversa, responde a pendente, grava a resposta completa e redesenha.
Reabrir uma conversa só lê o banco: respostas gravadas nunca são geradas de novo.
"""
from __future__ import annotations

import streamlit as st

from cordilheira import custos, historico, interface, settings

st.set_page_config(page_title="Assistente Comercial · Cordilheira Embalagens", page_icon=":material/landscape:",
                   layout="wide", initial_sidebar_state="auto")
interface.aplicar_estilo()


def versao_indice() -> str:
    ponteiro = settings.DADOS / "indice" / "ATUAL.txt"
    return ponteiro.read_text(encoding="utf-8").strip() if ponteiro.exists() else ""


@st.cache_resource(show_spinner="Carregando a base de conhecimento…")
def carregar_assistente(versao: str):
    from cordilheira.chat import criar_assistente

    return criar_assistente()


# --------------------------------------------------------------------------- estado da conversa

def abrir(cid: str | None) -> None:
    """Abre uma conversa gravada (ou uma conversa nova, se cid for None). Não chama a API."""
    st.session_state.conversa_id = cid
    st.session_state.mensagens = historico.carregar(cid) if cid else []
    st.session_state.pendente = None
    if cid:
        st.query_params["c"] = cid  # a URL identifica a conversa: atualizar a página a reabre
    else:
        st.query_params.clear()


def enviar(pergunta: str) -> None:
    pergunta = pergunta.strip()
    if not pergunta or st.session_state.pendente:
        return
    if not st.session_state.conversa_id:
        st.session_state.conversa_id = historico.criar(historico.titulo_curto(pergunta))
        st.query_params["c"] = st.session_state.conversa_id
    historico.adicionar(st.session_state.conversa_id, "user", pergunta)
    st.session_state.mensagens.append({"role": "user", "content": pergunta})
    st.session_state.pendente = pergunta


def renomear(cid: str) -> None:
    historico.renomear(cid, st.session_state.get(f"nome-{cid}", ""))


def pedir_exclusao(cid: str) -> None:
    st.session_state.excluir = cid


@st.dialog("Excluir conversa", dismissible=False)
def confirmar_exclusao(cid: str) -> None:
    st.markdown(f"Excluir **{historico.titulo(cid)}**? A conversa e todas as respostas gravadas serão apagadas "
                "deste computador. Esta ação não pode ser desfeita.")
    c1, c2 = st.columns(2)
    if c1.button("Excluir", type="primary", width="stretch", key="dlg-excluir"):
        historico.excluir(cid)
        if st.session_state.conversa_id == cid:
            abrir(None)
        st.session_state.excluir = None
        st.rerun()
    if c2.button("Cancelar", width="stretch", key="dlg-cancelar"):
        st.session_state.excluir = None
        st.rerun()


if "conversa_id" not in st.session_state:  # primeira execução da sessão (ou página atualizada)
    cid = st.query_params.get("c")
    abrir(cid if historico.existe(cid) else None)
st.session_state.setdefault("excluir", None)
cfg = settings.carregar_fontes()

# --------------------------------------------------------------------------- barra lateral

with st.sidebar:
    interface.marca_lateral()
    st.button("Nova conversa", icon=":material/add:", width="stretch", on_click=abrir, args=(None,), key="nova")

    versao = versao_indice()
    if not versao:
        st.error("A base de documentos ainda não foi criada. No terminal, rode `python -m cordilheira.ingest`.")
        st.stop()
    try:
        assistente = carregar_assistente(versao)
    except Exception as e:  # ex.: chave ausente
        st.error(f"Não foi possível iniciar o assistente: {e}")
        st.stop()

    interface.historico_lateral(historico.agrupar_por_data(historico.listar()), st.session_state.conversa_id,
                                abrir, renomear, pedir_exclusao)

    data_ref = st.date_input("Data de referência", value=settings.data_referencia(), format="DD/MM/YYYY",
                             help="Data considerada como hoje: define quais documentos, preços e reajustes estão vigentes.")
    assistente.data_ref = data_ref

    with st.expander("Base de documentos", icon=":material/folder_open:"):
        interface.lista_documentos(assistente.indice.catalogo, cfg, data_ref)
    with st.expander("Sistema", icon=":material/settings:"):
        gasto, limite = custos.gasto_total(), custos.limite_usd()
        st.progress(min(gasto / limite, 1.0), text=f"Consumo da API: US$ {gasto:.4f} de US$ {limite:.2f}")
        st.markdown(f'<div class="side-note">Versão do índice: <code>{versao}</code><br><br>Para incluir, substituir ou remover '
                    'documentos, altere a pasta <code>documents/</code> e rode <code>python -m cordilheira.ingest</code>. '
                    'A interface carrega a base nova automaticamente.<br><br>O histórico de conversas fica só neste '
                    'computador (<code>data/conversas.sqlite3</code>).</div>', unsafe_allow_html=True)

if st.session_state.excluir:
    if historico.existe(st.session_state.excluir):
        confirmar_exclusao(st.session_state.excluir)
    else:
        st.session_state.excluir = None

# --------------------------------------------------------------------------- conversa

nova = st.chat_input("Pergunte sobre preços, frete, prazos, descontos ou políticas…",
                     disabled=bool(st.session_state.pendente))
if nova:
    enviar(nova)
    st.rerun()  # redesenha já sem a apresentação inicial, antes de começar a responder

catalogo = assistente.indice.catalogo
area = st.empty()  # um único espaço: a tela inicial e a conversa nunca aparecem juntas
with area.container():
    if not st.session_state.mensagens:
        interface.boas_vindas(enviar)  # sugestão = pergunta enviada
    for i, m in enumerate(st.session_state.mensagens):
        if m["role"] == "user":
            interface.mensagem_usuario(m["content"])
        elif m.get("resultado"):
            interface.mensagem_assistente(m["resultado"], catalogo, cfg, chave=f"{st.session_state.conversa_id}-{i}")

    pendente = st.session_state.pendente
    if pendente:
        with st.spinner("Consultando os documentos e conferindo a resposta…"):
            anteriores = [{"role": m["role"], "content": m["content"]} for m in st.session_state.mensagens[:-1]]
            try:
                r = assistente.responder(pendente, anteriores)
            except custos.OrcamentoExcedido:
                st.session_state.pendente = None
                st.error("O limite de consumo da API configurado para este ambiente foi atingido. Avise o responsável técnico.")
                st.stop()
            except Exception as e:  # falha de rede/API: a pergunta fica gravada e o vendedor pode reenviar
                st.session_state.pendente = None
                st.error(f"Não foi possível responder agora ({type(e).__name__}). Tente enviar a pergunta novamente.")
                st.stop()
        historico.adicionar(st.session_state.conversa_id, "assistant", r["resposta"], r)
        st.session_state.mensagens.append({"role": "assistant", "content": r["resposta"], "resultado": r})
        st.session_state.pendente = None
        st.rerun()
