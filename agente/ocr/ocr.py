#!/usr/bin/env python3
"""OCR dos livros em PDF do plano de estudos do João (3/12/2026: "E o OCR dos livros? Pode fazer mesmo que demore e
gaste"), com o Claude lendo a imagem de cada página pela API de lotes (Message Batches: metade do preço, resposta em
até 24 h). Usa o crédito da API que vence em 8/12, com a mesma trava de gasto do agente (agente/gasto/, teto US$ 95).

Os livros e o resultado ficam no repositório PRIVADO Engfy (estudos/livros/<id>/ocr/NNNN.md). Este repositório é
público: aqui só ficam o código e o gasto (agente/gasto/), e o log mostra só contagens e custo, nunca o texto.

  python3 agente/ocr/ocr.py enviar <pasta do Engfy> [--teto 40] [--so fme-1,fme-1-solucoes] [--max 3835]
  python3 agente/ocr/ocr.py buscar <pasta do Engfy>     (baixa os lotes que terminaram e grava as páginas)
"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

API = "https://api.anthropic.com/v1/messages/batches"
MODELO = os.environ.get("OCR_MODELO", "claude-sonnet-5-5")
# preço do lote (metade do normal), US$ por milhão de tokens
PRECO = {"claude-sonnet-5-5": (1.0, 5.0), "claude-opus-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.05, 0.25)}
POR_LOTE = 700            # páginas por lote (cada lote tem de ficar abaixo de 256 MB)
VIDEOS = Path(__file__).resolve().parents[2]
GASTO = VIDEOS / "agente" / "gasto"
TETO_GERAL = float(os.environ.get("TETO_USD", 95))
ORDEM = ["fme-1", "fme-1-solucoes", "fme-2", "fme-2-solucoes", "fme-3", "fme-3-solucoes", "fme-4", "fme-4-solucoes",
         "fme-5", "fme-5-solucoes", "fme-6", "fme-6-solucoes", "fme-7", "fme-7-solucoes", "fme-8", "fme-8-solucoes",
         "fme-9", "fme-9-solucoes", "fme-10", "fme-10-solucoes", "fme-11", "fme-11-solucoes"]

PEDIDO = """Transcreva esta página de um livro brasileiro de matemática (coleção Fundamentos de Matemática Elementar) \
para Markdown, para um estudante usar no app de estudos dele.

Regras:
- Copie o texto exatamente como está, em português, sem resumir, sem corrigir e sem acrescentar nada.
- Fórmulas e símbolos em LaTeX: $...$ no meio do texto e $$...$$ quando a fórmula fica sozinha na linha. Frações com \
\\frac{}{}, raízes com \\sqrt{}, expoentes e índices com ^ e _, sistemas e chaves com \\begin{cases}, matrizes com \
\\begin{pmatrix} ou \\begin{vmatrix}, conjuntos com \\mathbb{R}, \\in, \\cup etc.
- Mantenha títulos (## para seção, ### para subtítulo), a numeração de exercícios (1., 2., …) e de itens (a), b), …), \
"Exemplos", "Solução", "Demonstração", tabelas (em Markdown) e o que estiver em destaque (**negrito**).
- Exercícios em colunas: um item por linha, na ordem a), b), c)…
- Figura ou gráfico: [figura: o que ela mostra, com os rótulos, pontos e valores que aparecem nela].
- Não copie o cabeçalho nem o rodapé da página (nome do capítulo no topo, número da página, "Fundamentos de \
Matemática Elementar").
- Página em branco ou só com imagem decorativa: responda apenas [página sem texto].

Abaixo vai o texto que um programa conseguiu tirar do PDF: use só como ajuda para conferir números e palavras (ele erra \
frações, expoentes e a ordem das colunas). Vale o que está na imagem.

Responda só com a transcrição."""


def chave():
    k = os.environ.get("ANTHROPIC_API_KEY", "")
    if not k:
        sys.exit("falta ANTHROPIC_API_KEY")
    return k


def api(url, dados=None, metodo=None):
    req = urllib.request.Request(url, data=json.dumps(dados).encode() if dados is not None else None, method=metodo or ("POST" if dados is not None else "GET"),
                                 headers={"x-api-key": chave(), "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.read()


def gasto_total():
    t = 0.0
    for f in GASTO.glob("*.json"):
        try:
            t += float(json.loads(f.read_text()).get("usd", 0))
        except Exception:  # noqa: BLE001
            pass
    return t


def registrar(usd, resultado, extra=None):
    agora = datetime.now(timezone.utc)
    nome = agora.strftime("%Y-%m-%dT%H-%M-%S-") + f"{agora.microsecond // 1000:03d}Z-ocr.json"
    (GASTO / nome).write_text(json.dumps({"quando": agora.isoformat(timespec="milliseconds").replace("+00:00", "Z"), "tarefa": "ocr-livros",
                                          "modelo": MODELO, "usd": round(usd, 4), "resultado": resultado, **(extra or {})}) + "\n")


def pagina_jpeg(pdf, local):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-f", str(local), "-l", str(local), "-r", "150", "-png", str(pdf), f"{tmp}/p"], check=True, capture_output=True)
        im = Image.open(next(Path(tmp).glob("p*.png"))).convert("L")
        if im.width > 1150:
            im = im.resize((1150, round(im.height * 1150 / im.width)))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=82, optimize=True)
        return b.getvalue()


def pendentes(engfy, so=None):
    """(livro, página) ainda sem OCR e que não estão num lote em andamento, na ordem de leitura."""
    estado = carregar_estado(engfy)
    em_lote = {cid for l in estado["lotes"] if l["situacao"] != "gravado" for cid in l["paginas"]}
    for lid in ORDEM:
        if so and lid not in so:
            continue
        pasta = engfy / "estudos" / "livros" / lid
        ind = json.loads((pasta / "indice.json").read_text())
        for parte in ind["partes"]:
            for n in range(parte["de"], parte["ate"] + 1):
                cid = f"{lid}-{n:04d}"
                if cid in em_lote or (pasta / "ocr" / f"{n:04d}.md").exists():
                    continue
                yield lid, n, pasta / parte["arquivo"], n - parte["de"] + 1


def carregar_estado(engfy):
    f = engfy / "estudos" / "ocr-lotes.json"
    return json.loads(f.read_text()) if f.exists() else {"lotes": []}


def salvar_estado(engfy, estado):
    (engfy / "estudos" / "ocr-lotes.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1) + "\n")


def enviar(engfy, teto, so=None, maximo=10**9):
    ja = gasto_total()
    # estimativa conservadora por página: ~3,2 mil tokens de entrada (imagem + texto de ajuda) e ~1,3 mil de saída
    pin, pout = PRECO[MODELO]
    por_pagina = (3200 * pin + 1300 * pout) / 1e6
    lista = list(pendentes(engfy, so))[:maximo]
    cabe = int(max(0.0, min(teto, TETO_GERAL - 10 - ja)) / por_pagina)   # deixa US$ 10 para o Lince e o buscador
    print(f"gasto até agora: US$ {ja:.2f}; páginas pendentes: {len(lista)}; cabem no teto desta rodada: {cabe} (~US$ {por_pagina:.4f} por página)")
    lista = lista[:cabe]
    if not lista:
        return
    estado = carregar_estado(engfy)
    for i in range(0, len(lista), POR_LOTE):
        grupo, pedidos = lista[i:i + POR_LOTE], []
        for lid, n, pdf, local in grupo:
            txt_f = engfy / "estudos" / "livros" / lid / "paginas" / f"{n:04d}.txt"
            ajuda = txt_f.read_text(encoding="utf-8")[:6000] if txt_f.exists() else ""
            img = base64.b64encode(pagina_jpeg(pdf, local)).decode()
            pedidos.append({"custom_id": f"{lid}-{n:04d}", "params": {"model": MODELO, "max_tokens": 4096, "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img}},
                {"type": "text", "text": PEDIDO + "\n\n--- texto do PDF ---\n" + ajuda}]}]}})
        r = json.loads(api(API, {"requests": pedidos}))
        estado["lotes"].append({"id": r["id"], "criado": r.get("created_at"), "modelo": MODELO, "situacao": "enviado", "paginas": [p["custom_id"] for p in pedidos]})
        salvar_estado(engfy, estado)
        print(f"lote {len(estado['lotes'])}: {len(pedidos)} páginas enviadas")


def buscar(engfy):
    estado = carregar_estado(engfy)
    pin, pout = PRECO.get(MODELO, PRECO["claude-sonnet-5-5"])
    gravadas = erros = 0
    custo = 0.0
    for lote in estado["lotes"]:
        if lote["situacao"] == "gravado":
            continue
        info = json.loads(api(f"{API}/{lote['id']}"))
        if info.get("processing_status") != "ended":
            c = info.get("request_counts", {})
            print(f"lote {lote['id'][-6:]}: ainda processando ({c.get('succeeded', 0)} prontas, {c.get('processing', 0)} na fila)")
            continue
        pin, pout = PRECO.get(lote.get("modelo", MODELO), PRECO["claude-sonnet-5-5"])
        falhas = []
        for linha in api(info["results_url"]).decode().splitlines():
            if not linha.strip():
                continue
            r = json.loads(linha)
            cid, res = r["custom_id"], r["result"]
            lid, n = cid.rsplit("-", 1)
            if res.get("type") != "succeeded":
                falhas.append(cid)
                erros += 1
                continue
            msg = res["message"]
            u = msg.get("usage", {})
            custo += (u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout) / 1e6
            texto = "".join(b.get("text", "") for b in msg.get("content", []) if b.get("type") == "text").strip()
            pasta = engfy / "estudos" / "livros" / lid / "ocr"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"{n}.md").write_text(texto + "\n", encoding="utf-8")
            gravadas += 1
        lote["situacao"], lote["gravado"], lote["falhas"] = "gravado", datetime.now(timezone.utc).isoformat(timespec="seconds"), falhas
    salvar_estado(engfy, estado)
    if gravadas or erros:
        registrar(custo, "ok" if not erros else f"{erros} páginas falharam", {"paginas": gravadas})
    feitos = {}
    for lid in ORDEM:
        p = engfy / "estudos" / "livros" / lid / "ocr"
        feitos[lid] = len(list(p.glob("*.md"))) if p.exists() else 0
    resumo = {"atualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "modelo": MODELO, "paginas_por_livro": feitos,
              "total": sum(feitos.values())}
    (engfy / "estudos" / "ocr-resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1) + "\n")
    andando = sum(1 for l in estado["lotes"] if l["situacao"] != "gravado")
    print(f"gravadas agora: {gravadas}; falhas: {erros}; custo: US$ {custo:.2f}; páginas com OCR no total: {resumo['total']}; lotes em andamento: {andando}")
    return andando


if __name__ == "__main__":
    a = sys.argv[1:]
    engfy = Path(a[1]).resolve()
    if a[0] == "enviar":
        teto = float(a[a.index("--teto") + 1]) if "--teto" in a else 40.0
        so = a[a.index("--so") + 1].split(",") if "--so" in a else None
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 10**9
        enviar(engfy, teto, so, mx)
    elif a[0] == "buscar":
        buscar(engfy)
