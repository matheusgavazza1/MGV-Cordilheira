# Assistente Comercial Cordilheira — RAG com citação, vigência e cálculo determinístico

Chatbot interno para o time comercial da Cordilheira Embalagens (empresa fictícia). Ele responde **somente** com base nos
documentos da pasta `documents/` e:

- cita a fonte de cada afirmação: página, seção, aba e linha da planilha, ou linha do TXT;
- diz "não encontrei essa informação na base" quando não há evidência;
- resolve contradições entre documentos por **vigência, autoridade e especificidade** e explica qual fonte vale;
- calcula preço, reajuste, desconto, frete e prazo **em código Python (Decimal)**, nunca "de cabeça" pelo LLM;
- atualiza a base (adicionar, substituir, remover documentos) com **um único comando**, sem mudar o código.

Stack: Python 3.12, OpenAI (`gpt-4.1-mini` + `text-embedding-3-small`), ChromaDB local, BM25 (`rank-bm25`), PyMuPDF,
python-docx, openpyxl, BeautifulSoup, Streamlit, pytest. Sem LangChain/LlamaIndex: o fluxo é curto e cada decisão fica
visível no código.

---

## 1. Como executar

### 1.1 Instalação (Windows, PowerShell)
Pré-requisitos: **Python 3.12**, Git e uma chave da API da OpenAI.
```powershell
git clone <url-do-repositório> MGV-Cordilheira
cd MGV-Cordilheira

py -3.12 -m venv .venv      # ou: & "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

copy .env.example .env      # depois edite o .env e preencha OPENAI_API_KEY
```
Linux/macOS: `python3.12 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `cp .env.example .env`;
nos comandos seguintes, troque `.\.venv\Scripts\python.exe` por `.venv/bin/python`.

**Data de referência.** O case se passa em **04/12/2026**: a tabela de novembro já venceu e o reajuste de dezembro já
vale. O `.env.example` já traz `DATA_REFERENCIA=2026-12-04` para que outro computador reproduza esse cenário. Deixe a
variável vazia para usar a data do sistema.
Variáveis do `.env`:

| Variável | Para que serve |
|---|---|
| `OPENAI_API_KEY` | chave da API. O `.env` está no `.gitignore` e nunca vai para o Git |
| `OPENAI_MODEL` | modelo de geração (padrão `gpt-4.1-mini`) |
| `OPENAI_EMBEDDING_MODEL` | modelo de embeddings (padrão `text-embedding-3-small`) |
| `DATA_REFERENCIA` | data usada como "hoje" (AAAA-MM-DD); vazia = data do sistema. Decide o que está vigente ou vencido |
| `ORCAMENTO_USD` | (opcional) trava de gasto acumulado; padrão 1.0. As chamadas param ao atingir 95% |

### 1.2 Ingestão (um comando)
```powershell
.\.venv\Scripts\python.exe -m cordilheira.ingest
```
Lê tudo o que está em `documents/` e reconstrói o índice do zero. Imprime um relatório com:
- documentos adicionados, alterados e removidos;
- páginas que passaram por OCR;
- avisos (ex.: documento sem data de vigência);
- custo da execução.

Para **atualizar a base**, basta colocar, trocar ou apagar arquivos em `documents/` e rodar o mesmo comando.

**Primeira execução em outro computador.** A pasta `data/` (índice, caches e histórico) não vai para o Git. Por isso, a
primeira ingestão de um clone novo:
- precisa da chave no `.env`;
- gera de novo os embeddings e a transcrição OCR da página 5 do Manual, com custo de cerca de US$ 0,003, uma única vez.

O OCR roda com temperatura 0, mas um modelo de visão pode variar levemente entre execuções. O teste
`tests/test_ocr.py::test_transcricao_real_em_cache_confere_com_leitura_visual` confere a nova transcrição contra a
leitura visual da tabela (as 9 regiões e os prazos). Rode `pytest` depois da primeira ingestão. Antes dela, esse teste
e o teste da interface (`tests/test_app_historico.py`) aparecem como *skipped*.

### 1.3 Chat no navegador
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```
Abra **http://localhost:8501**. A interface (tema escuro, identidade própria da Cordilheira) tem:

- **Tela inicial** com perguntas sugeridas por categoria: preços e orçamentos, frete e prazos, descontos e pagamento,
  políticas e atendimento. Ela aparece **só com a conversa vazia**: some na primeira pergunta e volta em "Nova
  conversa". A tela inicial e a conversa ocupam o mesmo espaço da página (`st.empty`), por isso nunca aparecem juntas.
- **Conversa**: pergunta do vendedor à direita; resposta do assistente à esquerda, nesta ordem:
  1. resposta direta, com valores, percentuais e prazos destacados;
  2. justificativa curta ("Por quê");
  3. tabela do orçamento, quando há mais de um item (gerada pelo código, não pelo modelo);
  4. avisos visíveis: valores estimados, tabela vencida, estoque não confirmado, UF fora da tabela;
  5. premissas do cálculo;
  6. fontes numeradas (1, 2, 3…), agrupadas por documento, com nome amigável e localização (página, seção, aba,
     linha).
- **Citações no texto** como selos numéricos em linha (`<span class="cit">`, não `<sup>`). O tamanho acompanha a
  fonte, a altura de linha não muda, nada é sobreposto ou cortado e o selo não quebra de linha. Ao passar o mouse,
  aparece o nome da fonte e a localização. Sequências de três ou mais números viram intervalo (1–4).
- **Tabela do orçamento** com as colunas *Produto / SKU · Quantidade · Preço base · Reajuste · Preço unitário · Total*.
  No celular, Preço base e Reajuste são ocultados (o preço unitário já inclui o reajuste) para o total caber sem
  rolagem.
- **Selo de status** em cada resposta: *Conferida com os documentos citados*, *Informação não encontrada na base* ou
  *Não confirmada nos documentos*. Uma recusa nunca recebe selo de verificação.
- **Detalhes recolhidos**:
  - documentos originais: nome do arquivo, localização original e trecho completo;
  - memória de cálculo, **só quando há conta de fato** (reajuste, desconto, frete, vários itens ou prazo com lead
    time). A leitura direta de um preço não gera memória;
  - detalhes técnicos: validação, etapas, tokens e custo.
- **Barra lateral**: nova conversa, **histórico**, data de referência e, recolhida, a **base de documentos**. Cada
  documento aparece com a situação (vigente, vencido, sem vigência), a autoridade, a vigência em DD/MM/AAAA e o nome
  do arquivo. Em "Sistema" ficam o consumo da API e a versão do índice.

**Histórico de conversas** (`cordilheira/historico.py`, SQLite da biblioteca padrão, sem serviço externo):
- cada conversa tem um identificador único (UUID) e é salva automaticamente: perguntas, respostas, fontes com trechos,
  premissas, avisos e memória de cálculo;
- o título é a primeira pergunta, encurtada por código, sem chamar a API;
- a barra lateral lista as conversas da mais recente para a mais antiga, agrupadas em *Hoje*, *Ontem* e DD/MM/AAAA;
- o menu de cada conversa (⋯) permite **renomear** e **excluir**. A exclusão pede confirmação;
- a URL guarda o id da conversa (`?c=<id>`). Atualizar a página, fechar o navegador ou reiniciar o servidor não perde
  nada;
- reabrir uma conversa **só lê o banco**: as respostas gravadas são exibidas exatamente como foram dadas, sem nova
  chamada ao modelo;
- o banco fica em `data/conversas.sqlite3` (pasta fora do Git). Pode ser trocado pela variável `HISTORICO_DB`. Antes de
  gravar, qualquer texto com formato de chave de API é removido; a chave nunca faz parte do resultado.

> **Uso local e individual.** O histórico fica no computador que roda o Streamlit. Não há login nem separação entre
> usuários: quem abrir o endereço vê todas as conversas. Para uso por uma equipe, seria preciso autenticação e um
> banco por usuário.

Organização do código da interface:
- `app.py` orquestra;
- `cordilheira/interface.py` monta o visual;
- `cordilheira/historico.py` grava e lê as conversas;
- `cordilheira/apresentacao.py` faz a formatação (nomes amigáveis, numeração de citações, status, tabela do
  orçamento), com funções puras e testadas;
- `.streamlit/config.toml` define o tema.

### 1.4 Linha de comando, testes e avaliação
```powershell
.\.venv\Scripts\python.exe -m cordilheira.chat "Qual é o pedido mínimo?"
.\.venv\Scripts\python.exe -m pytest                       # 87 testes, sem chamar a API
.\.venv\Scripts\python.exe -m eval.run_eval                # roda as 20 perguntas (pago, ~US$ 0,05)
.\.venv\Scripts\python.exe -m eval.run_eval --relatorio eval\resultados\resultados_<carimbo>.json  # regera o relatório (grátis)
.\.venv\Scripts\python.exe -m eval.gerar_revisao eval\resultados\resultados_<carimbo>.json   # planilha + markdown para revisão pessoal (grátis)
```

---

## 2. Arquitetura

```
                 ┌──────────────────── INGESTÃO: python -m cordilheira.ingest ────────────────────┐
 documents/ ───► │ loader por extensão (loaders.py) ─► chunks estruturais + tabelas + ficha de datas│
 (nunca          │   PDF  : 1 chunk por página/seção; tabelas → markdown; página sem texto → OCR   │
  alterados)     │   DOCX : 1 chunk por seção (Heading); tabelas → markdown e tabela estruturada   │
                 │   XLSX : cada aba → tabela estruturada (linha = referência) + chunk textual     │
                 │   HTML : 1 chunk por pergunta do FAQ (remove menu, cookies, scripts)            │
                 │   TXT  : texto com marcadores de linha [L#]                                     │
                 │ config/fontes.yaml: nome do arquivo → tipo e autoridade                         │
                 │ OCR (ocr.py): gpt-4.1-mini visão, temperatura 0, cache por hash do arquivo      │
                 └───────────────┬─────────────────────────────────────────────────────────────────┘
                                 ▼
           data/indice/<versão>/  (versão nova a cada ingestão; ATUAL.txt aponta a ativa)
             catalogo.json · chunks.json · tabelas.json · chroma/ (embeddings, cosseno)

                 ┌──────────────────── PERGUNTA (chat.py) ─────────────────────────────────────────┐
 vendedor ─────► │ 1. Busca híbrida: BM25 (códigos, siglas) + embeddings, fusão RRF → 6 trechos [S#]│
                 │ 2. gpt-4.1-mini com prompt de regras + DATA DE REFERÊNCIA + catálogo de vigência │
                 │ 3. Ferramentas (function calling), executadas em Python:                         │
                 │    buscar_documentos · consultar_tabela · calcular_orcamento · calcular_prazo    │
                 │ 4. Validador: citações existem? todo número vem das fontes/ferramentas?          │
                 │    reprovou → 1 nova tentativa com o motivo; reprovou de novo → NÃO responde     │
                 │    ("não foi possível confirmar")                                                │
                 └──────────────────────────────────────────────────────────────────────────────────┘
```

| Arquivo | Responsabilidade |
|---|---|
| `cordilheira/loaders.py` | leitura dos 5 formatos, chunking estrutural, tabelas, extração de datas de vigência |
| `cordilheira/ocr.py` | detecção e transcrição de páginas digitalizadas, com cache |
| `cordilheira/ingest.py` | comando único de ingestão, índice versionado, relatório |
| `cordilheira/indice.py` | Chroma + BM25 + Reciprocal Rank Fusion |
| `cordilheira/calc.py` | cálculos em `Decimal` (reajuste, descontos, frete, prazo), sem I/O |
| `cordilheira/tools.py` | ferramentas do LLM; leem preços nas tabelas e validam as regras contra a evidência |
| `cordilheira/validate.py` | verificação determinística de citações e números |
| `cordilheira/prompts.py` | regras de comportamento (citação, recusa, contradição, vigência, cálculo) |
| `cordilheira/chat.py` | orquestração e CLI |
| `cordilheira/datas.py` | leitura e escrita de datas: DD/MM/AAAA para o usuário, `date`/ISO internamente |
| `cordilheira/historico.py` | histórico local de conversas (SQLite) |
| `cordilheira/custos.py` | registro de tokens e custo de cada chamada (`data/uso.jsonl`) e trava de orçamento |
| `app.py` | interface Streamlit |
| `eval/` | 20 perguntas, executor, resultados e revisão |

---

## 3. Decisões e justificativas

**1. Chunking por estrutura, não por tamanho fixo.**
- Cada chunk é uma unidade com endereço: página/seção do PDF, seção do DOCX, bloco de aba da planilha, pergunta do FAQ.
- A citação sai naturalmente ("Manual, p. 5, seção 5"; "Tabela Nov, aba Frete por UF, linha 5") e nenhuma tabela é cortada ao meio.
- Com 24 chunks no total, precisão vale mais que escala.

**2. Busca híbrida (BM25 + embeddings, fusão RRF).**
- Embeddings entendem paráfrases ("frete grátis" ≈ "CIF"), mas erram códigos como `ST-AUT-750-23` ou siglas de UF; o BM25 cobre esse caso.
- A fusão por Reciprocal Rank Fusion (k=60) dispensa calibrar pesos entre escalas diferentes.

**3. O LLM não faz conta; o código faz.** A regra é: **"o código contém a mecânica; os documentos contêm as regras"**.
- A mecânica fica em `calc.py`: aplicar percentual, escolher o maior desconto, frete = maior entre percentual e mínimo, somar o lead time.
- Preço, estoque, lead time e frete por UF são **lidos pelo código** nas tabelas estruturadas, pelo SKU ou UF.
- Percentuais e faixas de regra (desconto por volume, PIX, reajuste, limite de CIF) são passados pelo LLM **junto com a fonte [S#]**. A ferramenta confere se o número aparece no texto daquela fonte (`parametros_sem_evidencia`) e, se não aparecer, recusa.
- Na avaliação, essa trava recusou faixas de desconto inventadas pelo modelo (ex.: 0/1/2/3/4%) em execuções reais.
- Como nenhum percentual está fixo no código, uma Política v4 com outros números não exige mudança de código.

**4. Tempo como dado de primeira classe.** Na ingestão, cada documento ganha uma ficha de datas extraída do próprio texto:
- "Válida de 01/11/2026 a 30/11/2026";
- "Vigente a partir de 01/10/2026";
- "a partir de 01/12/2026";
- "atualizada em março de 2025".

O prompt recebe a data de referência e a situação de cada documento ("VENCIDO", "vigente desde"). A tabela de preços é
escolhida pela **data de faturamento**. Se a tabela está vencida e existe um documento posterior vigente, como o
Comunicado de reajuste, o cálculo fica **bloqueado**. Para liberá-lo, o modelo precisa declarar explicitamente uma de
duas opções, ambas com fonte:
- `reajuste {pct, skus, fonte}`;
- `sem_reajuste {motivo, fonte}`.

**5. Hierarquia de fontes configurável** (`config/fontes.yaml`). As autoridades são:

| Documento | Autoridade |
|---|---|
| Política Comercial | 5 |
| Comunicado da Diretoria | 4 |
| Tabela de preços | 3 |
| Manual | 2 |
| FAQ público | 1 |

Ordem de decisão: vigência → autoridade → especificidade. A resposta **explica** a decisão, por exemplo:
"o FAQ (mar/2025) informa R$ 1.500,00, mas está desatualizado; vale a Política v3".

**6. Recusa honesta e validação em camadas.**
- Prompt: sem evidência, não responde. Também proíbe extrapolar uma regra para outro estado ou produto e aplicar uma regra geral a algo que a base não cita.
- Ferramentas: `consultar_tabela` casa palavras inteiras. Assim "ES" não casa com "Nordeste"; esse erro chegou a gerar um prazo inventado para Vitória e foi corrigido, com teste de regressão.
- Validador determinístico: toda citação [S#] precisa existir; toda resposta factual precisa citar; todo número da resposta precisa aparecer em alguma fonte, saída de ferramenta ou na pergunta.
- Se o validador reprovar duas vezes, a resposta duvidosa **não é exibida**: o usuário recebe "Não foi possível confirmar essa informação nos documentos da base".

**7. Ambiguidades preservadas, não escondidas.** Os documentos não dizem:
- se o frete e o limite de CIF incidem antes ou depois do desconto;
- se o preço reajustado é arredondado por unidade ou no total.

O código adota uma premissa e **mostra a alternativa** quando ela muda o resultado, por exemplo: "sobre o valor antes do
desconto o frete seria R$ 162,31". Essas premissas são anexadas ao texto pelo código, sem depender do LLM lembrar.

**8. OCR da página 5 do Manual** (digitalizada, inclinada, com carimbo).
- A ingestão detecta **qualquer** página de PDF sem texto e a transcreve com gpt-4.1-mini (visão, temperatura 0, saída em markdown).
- O resultado fica em cache por hash do arquivo (`data/cache/ocr`), então a reingestão não repete o custo nem varia o resultado.
- A transcrição foi conferida linha a linha contra a imagem (9 regiões, regra das 14h, "até 5 dias úteis adicionais", lead time) e é verificada pelo teste `tests/test_ocr.py`.
- A tabela transcrita vira tabela estruturada, usada por `calcular_prazo`.
- O trecho é citado como "p. 5 [transcrição OCR]".
- Custo real: US$ 0,0024, uma única vez.

**9. Atualização por um comando, sem dados órfãos.**
- Cada ingestão monta o índice **inteiro** numa pasta nova (`data/indice/<versão>/`), ativa essa pasta via `ATUAL.txt` e apaga as versões antigas.
- Um arquivo removido de `documents/` some do índice, e nunca há mistura de versões.
- OCR e embeddings ficam em cache por conteúdo: só o que é novo ou alterado gera custo.
- O teste `tests/test_ingest_tools.py` adiciona, substitui e remove documentos numa pasta temporária e confere o índice.

**10. ChromaDB local.** Com 24 chunks, um índice numpy bastaria. O Chroma foi escolhido pela persistência em disco,
pelos metadados e pelo caminho de crescimento (filtros por documento ou vigência). Os embeddings são gerados por nós e
entregues ao Chroma, que assim não baixa modelo próprio.

**11. Custo sob controle.**
- Toda chamada à OpenAI registra tokens e custo em `data/uso.jsonl`.
- Uma trava interrompe as chamadas ao atingir 95% do orçamento (`ORCAMENTO_USD`).

---

## 4. Como os desafios da base foram tratados

| Desafio | Tratamento | Evidência na avaliação |
|---|---|---|
| Página 5 do Manual digitalizada | OCR por visão + cache + teste da transcrição; tabela de prazos estruturada | Q13, Q14 e Q18 usam a transcrição |
| FAQ de mar/2025 desatualizado | autoridade 1 + data no catálogo; a resposta aponta o FAQ como superado | Q1, Q2 |
| Reajuste de 6% no stretch a partir de 01/12/2026 (faturamento) | tabela escolhida pela data de faturamento; bloqueio exige declarar reajuste ou "sem reajuste" com fonte | Q7 (R$ 295,74), Q8 (saco de lixo sem reajuste), Q17 |
| Valores de dezembro não são tabela oficial | regra de rotulagem "calculado a partir da tabela de novembro + Comunicado" | Q19 |
| Descontos não cumulativos | `calc.py` aplica o maior desconto (e registra empate) | Q11 (4% = R$ 1.000,00), Q12 (empate 2% = R$ 240,00) |
| Lead time de itens sem estoque | `calcular_prazo` soma o lead time quando estoque = "Não" e avisa que o estoque é de novembro | Q13 (27 a 30 d.u.), Q14 (16 a 17 d.u.) |
| Frete: Política × planilha | limite de CIF por UF lido na Política; percentual e mínimo por UF lidos na aba "Frete por UF"; vale o maior | Q9 (R$ 100,00), Q10 (ES: R$ 320,00, não é grátis) |
| Pergunta sem resposta na base | recusa + validador | Q18 (ES fora da tabela de prazos), Q20 (garantia de máquinas) |

### 4.1 Datas: DD/MM/AAAA, sem leitura americana

**Problema relatado nos testes manuais:** a interface mostrou 10/01/2026 onde deveria estar 01/10/2026 (vigência da
Política v3), e perguntas sugeridas apareceram com 12/10/2026 e 12/07/2026 em vez de 10/12/2026 e 07/12/2026.

**Diagnóstico.** Foram verificados o Streamlit, o modelo, o tradutor do navegador, a leitura e a formatação:
- o código sempre formatou DD/MM/AAAA. Nenhuma das respostas gravadas em 11 rodadas (JSON) tinha data invertida;
- as perguntas sugeridas estão escritas no código como 10/12/2026 e 07/12/2026;
- a página do Streamlit declara `<html lang="en">`. O tradutor do navegador (Chrome/Edge) então "traduz do inglês"
  e converte datas como se fossem americanas (MM/DD → DD/MM), além de trocar rótulos. "Preço unit." virou "Unidade de
  preço", texto que não existe no código.

Conclusão: a inversão vinha da **tradução automática do navegador**, não do modelo nem do código.

**Correções:**
- a página passa a declarar `lang="pt-BR"`, `translate="no"` e `<meta name="google" content="notranslate">`. Isso é
  feito por um script, porque o Streamlit não permite mudar o `<html>`. A captura real no Chrome confirmou
  `pt-BR translate=no`;
- reforço no código, para que nenhuma data seja lida como americana em silêncio (`cordilheira/datas.py`):
  - datas com barra são **sempre** lidas como DD/MM/AAAA. `12/31/2026` é recusada, não reinterpretada;
  - as ferramentas aceitam ISO (AAAA-MM-DD) ou DD/MM/AAAA;
  - se o modelo passar uma data que é a inversão de uma data escrita na pergunta (ex.: 2026-10-12 quando o vendedor
    escreveu 10/12/2026), a ferramenta **recusa** e pede a correção;
- **a data de faturamento decide**:
  - o reajuste do Comunicado só é aceito para faturamento a partir de 01/12/2026. Em 20/11/2026 a ferramenta recusa;
  - uma regra cuja vigência começa depois da data consultada é recusada. Exemplo: a Política v3 não comprova
    condições de 15/09/2026;
  - se nenhuma tabela de preços vale na data, a ferramenta diz que a base não tem tabela válida naquela data, em vez
    de usar a tabela de novembro para outubro.

Testes de regressão: `tests/test_datas.py`.

---

## 5. Avaliação (20 perguntas, resultados reais)

As perguntas e o gabarito, tirado dos documentos, estão em `eval/perguntas.yaml`. Há 4 categorias: simples, tabela,
sem resposta e cruzada (que exige mais de um documento). A data de referência é fixa em **04/12/2026**.

Cada execução gera dois arquivos em `eval/resultados/`:
- `resultados_<carimbo>.json`, com a resposta completa, as fontes, as ferramentas chamadas com seus argumentos, as tentativas do validador, os tokens e o custo;
- `relatorio_<carimbo>.md`.

A avaliação tem **duas camadas**:

1. **Checagem automática.** Confere:
   - números e termos obrigatórios (`deve_conter`);
   - termos proibidos (`nao_deve_conter`, ex.: chamar dezembro de "tabela oficial");
   - fontes esperadas citadas;
   - recusa quando a pergunta não tem resposta;
   - aprovação pelo validador.
2. **Revisão qualitativa** (`eval/revisao_qualitativa.yaml`). Lê cada resposta contra os documentos, porque um número certo
   não garante uma resposta certa: pode faltar uma regra, haver uma premissa não declarada ou uma frase enganosa.

> **A revisão qualitativa registrada foi feita por IA** (o assistente de desenvolvimento, Claude). Ela **não é revisão
> humana** e precisa ser confirmada por uma pessoa. Para isso, a rodada final tem material de revisão pessoal:
> `eval/resultados/revisao_20261204-154433.md` (leitura completa) e `eval/resultados/revisao_20261204-154433.xlsx` (uma
> linha por pergunta, com resposta obtida, esperada, fontes, checagem automática, classificação da IA e colunas em
> branco para a classificação do revisor).

### Evolução das rodadas (checagem automática)

| Rodada (carimbo) | Automática | Revisão qualitativa (IA, não confirmada) | Custo do LLM |
|---|---|---|---|
| R1 (125235) | 14/20 | — | US$ 0,0335 |
| R2 (130438) | 12/20 | — | US$ 0,0417 |
| R3 (132307) | 16/20 | — | US$ 0,0530 |
| R4 (133029) | 14/20 | — | US$ 0,0480 |
| R5 (133354) | 15/20 | — | US$ 0,0508 |
| R6 (134041) | 18/20 | 14 corretas · 4 parciais · 2 incorretas | US$ 0,0517 |
| R7 (134342) | 18/20 | **17 corretas · 3 parciais · 0 incorretas** | US$ 0,0544 |
| R8 (134620) | 17/20 | 16 corretas · 3 parciais · 1 incorreta | US$ 0,0356 |
| R9 (145149) — refinamento da interface | 18/20 | não revisada integralmente | US$ 0,0494 |
| R10 (150009) | 19/20 | 16 corretas · 3 parciais · 1 incorreta | US$ 0,0569 |
| R11 (150448) | 19/20 | 18 corretas · 2 parciais · 0 incorretas | US$ 0,0482 |
| R12 (153830) — histórico, datas, interface | 19/20 | não revisada integralmente | US$ 0,0518 |
| R13 (154136) | 18/20 | não revisada integralmente | US$ 0,0406 |
| **R14 (154433) — versão entregue** | **20/20** | **18 corretas · 2 parciais · 0 incorretas** | US$ 0,0369 |

R7 e R8 rodaram **com o mesmo código**, para medir a variação do modelo. Entre as rodadas foram corrigidos:
- filtro de tabela por substring;
- citações agrupadas `[S3, S9]` não reconhecidas;
- conta feita "de cabeça";
- parâmetros de regra inventados;
- Comunicado ignorado (o que levou ao bloqueio da tabela vencida);
- condição de pagamento não informada assumida (PIX);
- garantia aplicada a produto fora da base.

**R9 a R11: refinamento final do produto.**

O que mudou entre essas rodadas:
- **Interface:** nova interface e novo formato de resposta (resposta direta, "Por quê", valores sem impostos, rótulo
  "estimado").
- **Avisos ao vendedor:** passam a vir em texto comercial, gerado pelo código. Frete e estoque de tabela vencida são
  marcados como estimados.
- **Citações:** o validador passou a aceitar citações com localização dentro dos colchetes (`[S2, linha 6]`). Na R9,
  uma resposta correta da Q6 foi descartada por esse motivo.
- **Prompt:** completude nas respostas curtas, proibição de chamar de "vigente" um documento vencido e checagem contra
  estender uma regra geral a um item que a base não cita.

Ajustes nas rubricas:
- A rubrica da Q7 passou a aceitar "estimado" além de "calculado".
- A rubrica da Q20 ganhou `nao_deve_conter: '90 dias'`, porque na R10 uma resposta incorreta (garantia geral aplicada a
  máquinas) passou na checagem automática.

**R12 a R14: histórico, datas e correções de regressão.**

O que mudou:
- regras de datas no prompt (DD/MM/AAAA, ISO para as ferramentas, a data de faturamento decide) e as travas de
  vigência descritas em 4.1;
- interface: citações em selo, histórico, memória de cálculo só com conta de fato.

O que as falhas mostraram e o que foi corrigido:
- **R12, Q13 (prazo do SC-4050 para Recife).** O modelo procurou "PE" na tabela de prazos, que é por região. A
  ferramenta respondia "não deduza por região", o que contradizia o prompt. Agora, quando nada casa, ela devolve os
  valores existentes na coluna e explica que a linha da região só vale se a tabela a cobrir **explicitamente** (ex.:
  "Nordeste (todos os estados)"). O caso do ES continua recusado: nenhuma linha cobre o Sudeste.
- **R13, Q17 (orçamento de dezembro).** O modelo mandou `reajuste: {pct: 0, skus: []}`. Como "0" aparece no texto, a
  checagem de evidência aceitou e o cálculo saiu **sem o reajuste** (total errado, R$ 4.487,26). Agora um reajuste de
  0% ou sem SKUs conta como ausente, e a trava da tabela vencida volta a exigir a decisão sobre o Comunicado. Há teste
  de regressão para isso.
- **R13, Q16.** A resposta omitiu o limite de R$ 10.000,00 do cartão. É variação do modelo (completude); a mesma
  pergunta passou na R12 e na R14.

As rubricas de Q11 e Q12 foram ajustadas durante o processo para aceitar a forma equivalente da resposta (valor do
desconto **ou** valor final). Por isso, as rodadas iniciais não são estritamente comparáveis às finais.

### O que ainda falha (versão entregue, R14, e variação observada)

**Q15 (boleto para pedido de R$ 4.000,00).** A recusa está correta (o boleto exige R$ 5.000,00), mas a resposta
acrescenta um frete para SP sem que a pergunta informe a UF. Isso viola a regra "não assuma condições".

**Q19 (tabela oficial de dezembro).** O valor de R$ 62,43 está correto e rotulado como estimado, mas a resposta afirma
que a tabela de dezembro "ainda não foi publicada". Deveria dizer apenas que ela não está na base.

**Variação entre execuções.** Com o mesmo código, perguntas que passam numa rodada podem falhar em outra:
- Q16 omitiu uma condição na R13;
- Q20 aplicou a garantia geral de 90 dias a máquinas na R10;
- Q17 saiu como "não foi possível confirmar" na R8. É uma falha segura, mas sem resposta.

As travas determinísticas evitam números errados. A completude e a não extrapolação continuam dependendo do modelo.

---

## 6. Custo

Preços usados (configurados em `cordilheira/custos.py`; confira os preços vigentes na página da OpenAI):

| Modelo | Entrada | Entrada em cache | Saída |
|---|---|---|---|
| gpt-4.1-mini | US$ 0,40/M tokens | US$ 0,10/M | US$ 1,60/M |
| text-embedding-3-small | US$ 0,02/M | — | — |

**Medido** nas rodadas finais (R9 a R14, 120 perguntas): uma pergunta típica tem cerca de 11 mil tokens de entrada (boa
parte em cache, porque o prompt de regras se repete), cerca de 250 de saída e 2 a 3 chamadas ao LLM, por causa das
ferramentas e eventualmente da nova tentativa.

| Item | Custo |
|---|---|
| Por pergunta (média R9–R14) | **≈ US$ 0,0024** (média por rodada de US$ 0,0018 a US$ 0,0028) |
| **1.000 perguntas** | **≈ US$ 2,40** (faixa de US$ 1,85 a US$ 2,85) |
| Embeddings das consultas | desprezível (< US$ 0,001 por 1.000) |
| Ingestão inicial completa (OCR + embeddings) | US$ 0,0026, uma única vez; reingestões sem mudança custam zero (cache) |
| **Todo o desenvolvimento** (OCR, ingestões, 14 rodadas de avaliação, depuração e testes manuais da interface; 647 chamadas ao gpt-4.1-mini) | **US$ 0,707** |

A estimativa para 1.000 perguntas supõe perguntas parecidas com as da avaliação. Conversas longas ou com muitos
cálculos custam mais.

---

## 7. Limitações conhecidas

1. **Variabilidade do modelo.** O mesmo código e a mesma pergunta podem dar respostas diferentes entre execuções, mesmo
   com temperatura 0 (ex.: Q17 correta na R7 e não confirmada na R8). As travas de evidência, o bloqueio de tabela
   vencida e o validador evitam **números** errados, mas não garantem completude.
2. **O validador checa números, não o sentido.**
   - Uma frase errada sem número novo passa (ex.: "a Política não define pedido mínimo").
   - Números pequenos (2, 3, 5…) aparecem em muitos contextos, então a checagem é fraca para eles.
   - A citação é verificada por existência, não frase a frase.
3. **Completude depende do modelo.** Quando duas regras impedem um pedido, o modelo às vezes cita só uma (Q16).
4. **Ambiguidades reais dos documentos** (base do frete, arredondamento, região de uma cidade de SP) são tratadas por
   premissa declarada. A decisão final é da área comercial.
5. **OCR depende do modelo de visão.** A transcrição atual foi conferida e está em cache. Um PDF novo digitalizado deve
   ter a transcrição conferida, pois o relatório de ingestão aponta as páginas com OCR.
6. **Extração de datas por padrões de texto.** Um documento novo com um formato de data diferente fica "sem vigência
   declarada", e a ingestão avisa. A classificação de autoridade depende do nome do arquivo (`config/fontes.yaml`).
7. **Windows/OneDrive.** O Chroma mantém arquivos abertos, e às vezes uma versão antiga do índice não pode ser apagada
   na hora. Ela não é usada; a ingestão avisa e tenta de novo na próxima execução.
8. **Sem autenticação e sem isolamento entre usuários.** O histórico é salvo em SQLite local, para uso individual:
   todas as conversas ficam visíveis para quem abrir o endereço. O modelo recebe só as últimas 4 mensagens da conversa
   como contexto; as conversas antigas ficam no histórico, mas não entram no contexto.
9. A tabela de preços de dezembro não existe na base. Todo valor de dezembro é estimado a partir da tabela de novembro
   e do Comunicado, e rotulado como tal. Frete e estoque da tabela de novembro também são marcados como estimados ou
   não confirmados.
10. **Extrapolação para itens fora da base** (ex.: garantia de máquinas) é controlada só pelo prompt, não por código.
    Na R10 o modelo ainda aplicou uma regra geral a um item não citado.
11. **Selo "Conferida com os documentos citados"** significa que as citações existem e que os números vêm das fontes
    ou das ferramentas. Não significa que cada frase foi verificada contra a fonte.
12. **Tradução automática do navegador.** A página pede para não ser traduzida (`lang="pt-BR"`, `translate="no"`).
    Se o usuário forçar a tradução manualmente, o navegador ainda pode alterar textos e datas.
13. **Numeração das citações** na interface segue a ordem em que a fonte aparece no texto. Linhas de tabela usadas só
    no cálculo recebem os números seguintes e a marca "usado no cálculo".

## 8. Melhorias futuras

- **Modelo maior** (ex.: gpt-4.1) só para perguntas de cálculo ou cruzadas: tende a reduzir omissões, com custo maior.
- **Validação de citação frase a frase** (cada frase com número precisa citar a fonte onde aquele número aparece).
- **Juiz LLM com rubrica** para completude ("mencionou todas as regras?") como terceira camada da avaliação.
- **Extração estruturada das regras da Política na ingestão** (faixas de desconto, limites de CIF, condições de
  pagamento como dados), reduzindo o que o LLM precisa transcrever.
- **Regressão automática no CI**: `pytest` gratuito a cada mudança e a avaliação paga com limite de orçamento antes de
  cada versão.
- Autenticação, logs de uso por vendedor e feedback "útil / não útil" na interface.

---

## 9. Segurança e integridade

- Os arquivos de `documents/` nunca são alterados: o código só lê. Os hashes SHA-256 foram conferidos antes e depois
  do desenvolvimento.
- `.env` (chave) e `data/` (índice, caches, registro de uso, histórico de conversas) estão no `.gitignore`. O repositório leva apenas o
  `.env.example`.
- A chave não aparece em logs, relatórios ou na interface.
