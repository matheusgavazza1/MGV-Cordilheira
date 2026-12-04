"""Leitura dos documentos, uma função por extensão.

Cada documento vira:
- chunks: trechos de texto com a localização exata (página, seção, aba/linhas, pergunta, linhas do arquivo),
  que serão indexados para busca;
- tabelas: dados estruturados (linhas como dicionários, com referência de origem), usados pelas
  ferramentas de cálculo, de forma que o LLM não precise copiar números;
- datas: datas de emissão e vigência encontradas no próprio texto;
- pendencias: problemas que impedem a leitura completa (ex.: página sem texto aguardando OCR).

Os arquivos são somente lidos; nada é gravado aqui.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Callable

# Função de OCR injetável: recebe (caminho_pdf, numero_pagina) e devolve o texto, ou None.
FuncaoOCR = Callable[[Path, int], "str | None"]


@dataclass
class Chunk:
    id: str
    doc: str
    local: str
    texto: str
    meta: dict = field(default_factory=dict)


@dataclass
class Tabela:
    doc: str
    nome: str
    local: str
    colunas: list[str]
    linhas: list[dict]  # cada linha: {coluna: valor, "_ref": "aba Preços, linha 6"}
    notas: list[str] = field(default_factory=list)


@dataclass
class Documento:
    nome: str
    sha256: str
    chunks: list[Chunk]
    tabelas: list[Tabela]
    datas: dict
    pendencias: list[str]


# --------------------------------------------------------------------------- utilitários

def sha256_arquivo(caminho: Path) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def numero_br(valor: Decimal, casas: int | None = None) -> str:
    """Formata Decimal no padrão brasileiro: 1.234,5 / com casas fixas: 1.234,50."""
    if casas is not None:
        valor = valor.quantize(Decimal(1).scaleb(-casas))
        txt = f"{valor:,.{casas}f}"
    else:
        txt = f"{valor.normalize():,f}"
    return txt.replace(",", "§").replace(".", ",").replace("§", ".")


def _markdown(linhas: list[list[str]]) -> str:
    if not linhas:
        return ""
    cab, *corpo = linhas
    saida = ["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab)]
    saida += ["| " + " | ".join(l) + " |" for l in corpo]
    return "\n".join(saida)


def tabelas_markdown(texto: str, doc: str, local: str) -> list[Tabela]:
    """Converte tabelas em markdown (ex.: saída do OCR) em Tabelas estruturadas."""
    tabelas, bloco = [], []
    for linha in texto.splitlines() + [""]:
        if linha.strip().startswith("|"):
            bloco.append(linha.strip())
            continue
        if len(bloco) >= 2:
            celulas = [[c.strip() for c in l.strip("|").split("|")] for l in bloco]
            celulas = [c for c in celulas if not all(re.fullmatch(r":?-{2,}:?", x) for x in c if x)]
            cab, corpo = celulas[0], celulas[1:]
            n = len(tabelas) + 1
            tabelas.append(Tabela(
                doc=doc, nome=f"{local}, tabela {n}", local=local, colunas=cab,
                linhas=[{**dict(zip(cab, l)), "_ref": f"{local}, tabela {n}, linha {i}"}
                        for i, l in enumerate(corpo, start=1)],
            ))
        bloco = []
    return tabelas


MESES = {m: i for i, m in enumerate(
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(), start=1)}


def _iso(dmy: str) -> str:
    d, m, a = dmy.split("/")
    return f"{a}-{m}-{d}"


def extrair_datas(texto: str) -> dict:
    """Datas de emissão e vigência citadas no próprio documento (com o trecho que as comprova)."""
    t = " ".join(texto.split())
    datas: dict = {}
    evid: list[str] = []
    if m := re.search(r"v[áa]lid[ao]s? de (\d{2}/\d{2}/\d{4}) a (\d{2}/\d{2}/\d{4})", t, re.I):
        datas["vigencia_inicio"], datas["vigencia_fim"] = _iso(m[1]), _iso(m[2])
        evid.append(m[0])
    if m := re.search(r"vigente a partir de (\d{2}/\d{2}/\d{4})", t, re.I):
        datas["vigencia_inicio"] = _iso(m[1])
        evid.append(m[0])
    elif "vigencia_inicio" not in datas and (m := re.search(r"a partir de (\d{2}/\d{2}/\d{4})", t, re.I)):
        datas["vigencia_inicio"] = _iso(m[1])
        evid.append(m[0])
    if m := re.search(r"\bData:\s*(\d{2}/\d{2}/\d{4})", t):
        datas["data_documento"] = _iso(m[1])
        evid.append(m[0])
    elif m := re.search(r"(?:atualizad[ao] em|revis[ãa]o \d+,)\s+([a-zç]+) de (\d{4})", t, re.I):
        if m[1].lower() in MESES:
            datas["data_documento"] = f"{m[2]}-{MESES[m[1].lower()]:02d}"
            evid.append(m[0])
    if m := re.search(r"Substitui [^.]{3,80}\.", t):
        datas["substitui"] = m[0]
    if evid:
        datas["evidencia"] = evid
    return datas


# --------------------------------------------------------------------------- PDF

RE_SECAO = re.compile(r"^#*\s*(\d{1,2}\.\s+[A-ZÀ-Ú][^|]{2,60})$")


def _sem_digitos(linha: str) -> str:
    return re.sub(r"\d+", "#", linha.strip().lower())


def _linhas_repetidas(paginas: list[str]) -> set[str]:
    """Cabeçalhos/rodapés: linhas curtas que se repetem em pelo menos metade das páginas."""
    contagem: dict[str, int] = {}
    for p in paginas:
        for l in {_sem_digitos(x) for x in p.splitlines() if x.strip() and not x.lstrip().startswith("|")}:
            contagem[l] = contagem.get(l, 0) + 1
    minimo = max(2, len(paginas) // 2)
    return {l for l, n in contagem.items() if n >= minimo and len(l) <= 90}


def _texto_pagina(pagina) -> str:
    """Texto da página na ordem de leitura, com as tabelas convertidas em markdown
    (assim cada linha da tabela continua uma linha, em vez de uma célula por linha)."""
    import pymupdf

    tabelas = pagina.find_tables().tables
    areas = [pymupdf.Rect(t.bbox) for t in tabelas]
    itens = []
    for t in tabelas:
        linhas = [[(c or "").replace("\n", " ").strip() for c in r] for r in t.extract()]
        itens.append((t.bbox[1], _markdown(linhas)))
    for x0, y0, x1, y1, texto, _, tipo in pagina.get_text("blocks"):
        centro = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if tipo == 0 and not any(centro in a for a in areas):
            itens.append((y0, texto.strip()))
    return "\n".join(t for _, t in sorted(itens, key=lambda i: i[0]))


def carregar_pdf(caminho: Path, ocr: FuncaoOCR | None = None) -> tuple[list[Chunk], list[Tabela], list[str]]:
    import pymupdf

    nome = caminho.name
    with pymupdf.open(caminho) as pdf:
        paginas = [_texto_pagina(p) for p in pdf]
    repetidas = _linhas_repetidas(paginas)
    chunks, tabelas, pendencias = [], [], []
    secao_atual = ""
    for num, bruto in enumerate(paginas, start=1):
        origem = "texto"
        texto = bruto
        if len(bruto.strip()) < 30:  # página digitalizada: sem camada de texto
            texto = ocr(caminho, num) if ocr else None
            if not texto:
                pendencias.append(f"p. {num}: página sem camada de texto (imagem); OCR pendente, conteúdo NÃO indexado")
                continue
            origem = "ocr"
            tabelas += tabelas_markdown(texto, nome, f"p. {num}")
        linhas = [l.strip() for l in texto.splitlines() if l.strip() and _sem_digitos(l) not in repetidas]
        secoes = [m[1].strip() for l in linhas if (m := RE_SECAO.match(l)) and not l.rstrip()[-1].isdigit()]
        if len(secoes) > 3:  # muitos títulos numa página só = sumário/índice, não conteúdo
            rotulo = "capa e índice"
        else:
            if secoes:
                secao_atual = secoes[-1]
            rotulo = "; ".join(secoes) if secoes else secao_atual
        local = f"p. {num}" + (f" (seção {rotulo})" if rotulo else "")
        if origem == "ocr":
            local += " [transcrição OCR]"
        chunks.append(Chunk(id=f"{nome}::p{num}", doc=nome, local=local, texto="\n".join(linhas),
                            meta={"pagina": num, "origem": origem}))
    return chunks, tabelas, pendencias


# --------------------------------------------------------------------------- DOCX

def carregar_docx(caminho: Path) -> tuple[list[Chunk], list[Tabela], list[str]]:
    from docx import Document as Docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    nome = caminho.name
    d = Docx(str(caminho))
    chunks, tabelas = [], []
    secao, partes = "Cabeçalho", []

    def fechar():
        if partes:
            chunks.append(Chunk(id=f"{nome}::{len(chunks)}", doc=nome, local=f"seção {secao}",
                                texto="\n".join(partes), meta={"secao": secao}))

    for el in d.element.body.iterchildren():
        if el.tag.endswith("}p"):
            p = Paragraph(el, d)
            texto = p.text.strip()
            if not texto:
                continue
            estilo = (p.style.name if p.style is not None else "").lower()
            if estilo.startswith(("heading", "título")):
                fechar()
                secao, partes = texto, []
                continue
            partes.append(("- " if "list" in estilo else "") + texto)
        elif el.tag.endswith("}tbl"):
            linhas = [[c.text.strip() for c in r.cells] for r in Table(el, d).rows]
            if not linhas:
                continue
            partes.append(_markdown(linhas))
            n = sum(1 for t in tabelas if t.local == f"seção {secao}") + 1
            ref = f"seção {secao}, tabela {n}"
            tabelas.append(Tabela(doc=nome, nome=ref, local=f"seção {secao}", colunas=linhas[0],
                                  linhas=[{**dict(zip(linhas[0], l)), "_ref": f"{ref}, linha {i}"}
                                          for i, l in enumerate(linhas[1:], start=1)]))
    fechar()
    return chunks, tabelas, []


# --------------------------------------------------------------------------- XLSX

def _valor_celula(celula) -> tuple[object, str]:
    """(valor estruturado, texto exibido). Números viram Decimal sem ruído de ponto flutuante."""
    v = celula.value
    if v is None:
        return None, "(vazio)"
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v, str(v).strip()
    d = Decimal(str(round(v, 10)))
    d = d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize()
    fmt = celula.number_format or ""
    if "%" in fmt:  # guardado em pontos percentuais (0,025 -> 2,5), como em calc.py
        pontos = (d * 100).normalize()
        return pontos, numero_br(pontos) + "%"
    if "0.00" in fmt:
        return d, numero_br(d, 2)
    return d, numero_br(d)


def carregar_xlsx(caminho: Path, linhas_por_chunk: int = 40) -> tuple[list[Chunk], list[Tabela], list[str]]:
    import openpyxl

    nome = caminho.name
    wb = openpyxl.load_workbook(caminho, data_only=True)
    chunks, tabelas, pendencias = [], [], []
    for ws in wb.worksheets:
        linhas = [(r[0].row, [_valor_celula(c) for c in r]) for r in ws.iter_rows()]
        linhas = [(n, cel) for n, cel in linhas if any(v is not None for v, _ in cel)]
        if not linhas:
            continue
        # Cabeçalho = primeira linha com o maior número de células de texto preenchidas.
        def n_textos(cel):
            return sum(isinstance(v, str) for v, _ in cel)
        maior = max(n_textos(cel) for _, cel in linhas)
        idx_cab = next(i for i, (_, cel) in enumerate(linhas) if n_textos(cel) == maior)
        if maior < 2:
            pendencias.append(f"aba {ws.title}: cabeçalho de tabela não identificado")
            continue
        n_cab, cel_cab = linhas[idx_cab]
        cols = [(j, v) for j, (v, _) in enumerate(cel_cab) if v is not None]
        titulos = [" ".join(t for v, t in cel if v is not None) for _, cel in linhas[:idx_cab]]
        dados, notas = [], []
        for n, cel in linhas[idx_cab + 1:]:
            preenchidas = [t for v, t in cel if v is not None]
            if len(preenchidas) >= 2:
                dados.append((n, cel))
            else:
                notas.append(f"linha {n}: {preenchidas[0]}")
        tabelas.append(Tabela(
            doc=nome, nome=ws.title, local=f"aba {ws.title}", colunas=[c for _, c in cols],
            linhas=[{**{c: cel[j][0] if j < len(cel) else None for j, c in cols}, "_ref": f"aba {ws.title}, linha {n}"}
                    for n, cel in dados],
            notas=notas,
        ))
        # Texto para busca: título e notas repetidos em cada bloco, para o contexto (vigência) nunca se perder.
        for b in range(0, max(len(dados), 1), linhas_por_chunk):
            bloco = dados[b:b + linhas_por_chunk]
            md = _markdown([["Linha"] + [c for _, c in cols]] +
                           [[str(n)] + [cel[j][1] if j < len(cel) else "(vazio)" for j, _ in cols] for n, cel in bloco])
            partes = [f"Planilha {nome}, aba {ws.title}"] + titulos + [md] + (["Observações:"] + notas if notas else [])
            primeira, ultima = (bloco[0][0], bloco[-1][0]) if bloco else (n_cab, n_cab)
            chunks.append(Chunk(id=f"{nome}::{ws.title}::{b}", doc=nome,
                                local=f"aba {ws.title}, linhas {primeira}-{ultima}",
                                texto="\n".join(partes), meta={"aba": ws.title}))
    return chunks, tabelas, pendencias


# --------------------------------------------------------------------------- HTML

def carregar_html(caminho: Path) -> tuple[list[Chunk], list[Tabela], list[str]]:
    from bs4 import BeautifulSoup

    nome = caminho.name
    soup = BeautifulSoup(caminho.read_text(encoding="utf-8"), "html.parser")
    rodape = " ".join(f.get_text(" ", strip=True) for f in soup.find_all("footer"))
    # Remove ruído de navegação: menu, scripts, estilos e banners de cookies.
    for el in soup.find_all(["nav", "script", "style", "footer"]):
        el.decompose()
    for el in soup.find_all(class_=re.compile("cookie", re.I)):
        el.decompose()
    titulo = soup.title.get_text(strip=True) if soup.title else nome
    chunks = []
    for i, h in enumerate(soup.find_all(["h2", "h3"]), start=1):
        resposta = []
        for irmao in h.find_next_siblings():
            if irmao.name in ("h1", "h2", "h3"):
                break
            resposta.append(irmao.get_text(" ", strip=True))
        pergunta = h.get_text(" ", strip=True)
        texto = f"{titulo}\nPergunta: {pergunta}\nResposta: {' '.join(resposta)}"
        if rodape:
            texto += f"\n(Rodapé da página: {rodape})"
        chunks.append(Chunk(id=f"{nome}::q{i}", doc=nome, local=f"pergunta {i}: \"{pergunta}\"",
                            texto=texto, meta={"pergunta": i}))
    if not chunks:  # HTML sem perguntas em h2/h3: página inteira como um trecho
        corpo = soup.get_text("\n", strip=True)
        chunks.append(Chunk(id=f"{nome}::pagina", doc=nome, local="página inteira",
                            texto=corpo + (f"\n(Rodapé: {rodape})" if rodape else "")))
    return chunks, [], []


# --------------------------------------------------------------------------- TXT

def carregar_txt(caminho: Path, linhas_por_chunk: int = 60) -> tuple[list[Chunk], list[Tabela], list[str]]:
    nome = caminho.name
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    chunks = []
    for b in range(0, len(linhas), linhas_por_chunk):
        bloco = list(enumerate(linhas[b:b + linhas_por_chunk], start=b + 1))
        texto = "\n".join(f"[L{n}] {l}" for n, l in bloco if l.strip())
        if texto:
            chunks.append(Chunk(id=f"{nome}::L{bloco[0][0]}", doc=nome,
                                local=f"linhas {bloco[0][0]}-{bloco[-1][0]}", texto=texto))
    return chunks, [], []


# --------------------------------------------------------------------------- despacho

LEITORES = {".pdf": carregar_pdf, ".docx": carregar_docx, ".xlsx": carregar_xlsx,
            ".html": carregar_html, ".htm": carregar_html, ".txt": carregar_txt}


def carregar(caminho: Path, ocr: FuncaoOCR | None = None) -> Documento | None:
    """Lê um arquivo. Devolve None se a extensão não for suportada."""
    caminho = Path(caminho)
    leitor = LEITORES.get(caminho.suffix.lower())
    if leitor is None:
        return None
    chunks, tabelas, pendencias = leitor(caminho, ocr) if leitor is carregar_pdf else leitor(caminho)
    texto_total = "\n".join(c.texto for c in chunks)
    return Documento(nome=caminho.name, sha256=sha256_arquivo(caminho), chunks=chunks, tabelas=tabelas,
                     datas=extrair_datas(texto_total), pendencias=pendencias)
