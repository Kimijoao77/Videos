#!/usr/bin/env python3
"""Tradução para o português dos livros abertos da OpenStax/OpenIntro do plano de estudos do João (4/12/2026, pedido
dele: "todos esses livros que a gente adicionou da OpenStax eu quero poder ler no aplicativo … traduzir tudo para
português"). As licenças desses livros (CC BY e CC BY-NC-SA) permitem a tradução para uso próprio, com o crédito.

Usa a API de lotes (Message Batches: metade do preço, resposta em até 24 h) e o crédito da API que vence em 8/12, com a
trava de gasto de agente/gasto/ (teto geral US$ 95). Livros do rodízio do plano: Sonnet 5.5 (melhor tradução); Estante
extra: Haiku 5.5 (bem mais barato).

Os livros e a tradução ficam no repositório PRIVADO Engfy (estudos/livros/<id>/secoes/*.md -> pt/*.md). Este
repositório é público: aqui só ficam o código e o gasto, e o log mostra só contagens e custo, nunca o texto.

  python3 agente/traduzir/traduzir.py enviar <pasta do Engfy> [--teto 60] [--so fisica,quimica]
  python3 agente/traduzir/traduzir.py buscar <pasta do Engfy>
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.anthropic.com/v1/messages/batches"
PRECO = {"claude-sonnet-5-5": (1.0, 5.0), "claude-opus-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.05, 0.25)}   # lote, US$/milhão
VIDEOS = Path(__file__).resolve().parents[2]
GASTO = VIDEOS / "agente" / "gasto"
PAGOS = VIDEOS / "agente" / "traduzir" / "pagos.json"   # lotes cujo custo já está em agente/gasto (para não contar duas vezes)
TETO_GERAL = float(os.environ.get("TETO_USD", 95))
PLANO = ["fisica", "quimica", "biologia", "estatistica", "financas", "calculo-1", "calculo-2", "calculo-3"]
EXTRAS = ["astronomia", "fisica-universitaria-1", "fisica-universitaria-2", "fisica-universitaria-3", "fisica-ap", "fisica-escolar",
          "quimica-atomos", "quimica-organica", "biologia-conceitos", "biologia-ap", "microbiologia", "anatomia",
          "estatistica-introdutoria", "estatistica-negocios", "estatistica-escolar",
          "economia", "contabilidade", "ciencia-dados", "python", "marketing"]   # 4/12: os 5 pedidos depois
MODELO = {**{l: "claude-sonnet-5-5" for l in PLANO}, **{l: "claude-haiku-5-5" for l in EXTRAS}}
if os.environ.get("TRAD_MODELO"):   # refazer seções com outro modelo (ex.: as que o Haiku traduziu mal)
    MODELO = {l: os.environ["TRAD_MODELO"] for l in MODELO}
PEDACO = 28000        # caracteres por pedido (seção grande vai em pedaços, cortada nos subtítulos)
POR_LOTE = 2000

SISTEMA = """Você é tradutor técnico de livros didáticos universitários, do inglês para o português do Brasil.

Traduza o trecho de livro (Markdown) que o usuário mandar. Regras:
- Tradução completa e fiel: não resuma, não pule nada, não acrescente explicações nem comentários.
- Português do Brasil natural, com a terminologia usada nos livros didáticos brasileiros da área (ex.: "velocidade", \
"aceleração", "quantidade de matéria", "desvio padrão", "derivada", "célula", "taxa de juros").
- Mantenha toda a estrutura Markdown: títulos (##, ###), listas, negrito/itálico (**…**, _…_), citações (>), tabelas \
(| … |) e linhas que começam com 4 espaços (fórmulas).
- Linhas de figura "[figura: URL | legenda]": deixe "[figura: " e a URL exatamente iguais e traduza só a legenda depois \
do "|". Créditos de imagem ("credit: …") viram "crédito: …" com os nomes como estão.
- Fórmulas, números, unidades, símbolos, nomes de variáveis e de funções ficam como estão (use vírgula decimal só no \
texto corrido, não nas fórmulas).
- Código de programa (linhas que começam com 4 espaços, em Python, SQL etc.) fica exatamente igual; só os comentários depois de "#" podem ser traduzidos. Nomes de funções, bibliotecas e comandos ficam no original.
- Os marcadores "EXERCÍCIO:" e "RESPOSTA:" no começo da linha ficam exatamente assim. "### Objetivos" e \
"### Exercícios do livro" ficam assim.
- Nomes de pessoas, de lugares e títulos de obras ficam no original (pode explicar entre parênteses só se for \
indispensável).
- Responda só com o Markdown traduzido."""


def chave():
    k = os.environ.get("ANTHROPIC_API_KEY", "")
    if not k:
        sys.exit("falta ANTHROPIC_API_KEY")
    return k


def api(url, dados=None):
    req = urllib.request.Request(url, data=json.dumps(dados).encode() if dados is not None else None, method="POST" if dados is not None else "GET",
                                 headers={"x-api-key": chave(), "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return r.read()


def gasto_total():
    t = 0.0
    for f in GASTO.glob("*.json"):
        for linha in f.read_text().splitlines():
            try:
                t += float(json.loads(linha).get("usd", 0)) if linha.strip() else 0
            except Exception:  # noqa: BLE001
                pass
    return t


def registrar(usd, resultado, extra=None):
    agora = datetime.now(timezone.utc)
    nome = agora.strftime("%Y-%m-%dT%H-%M-%S-") + f"{agora.microsecond // 1000:03d}Z-traduzir.json"
    (GASTO / nome).write_text(json.dumps({"quando": agora.isoformat(timespec="milliseconds").replace("+00:00", "Z"), "tarefa": "traduzir-livros",
                                          "modelo": "sonnet/haiku", "usd": round(usd, 4), "resultado": resultado, **(extra or {})}) + "\n")


def pedacos(txt):
    """Corta uma seção grande nos subtítulos (###); bloco ainda grande é cortado entre parágrafos."""
    if len(txt) <= PEDACO:
        return [txt]
    blocos = re.split(r"(?m)^(?=### )", txt)
    finos = []
    for b in blocos:
        if len(b) <= PEDACO:
            finos.append(b)
            continue
        atual = ""
        for p in re.split(r"(?<=\n\n)", b):
            if atual and len(atual) + len(p) > PEDACO:
                finos.append(atual)
                atual = ""
            atual += p
        if atual:
            finos.append(atual)
    out, atual = [], ""
    for b in finos:
        if atual and len(atual) + len(b) > PEDACO:
            out.append(atual)
            atual = ""
        atual += b
    if atual:
        out.append(atual)
    return out


def estado_de(engfy):
    f = engfy / "estudos" / "traducao-lotes.json"
    return json.loads(f.read_text()) if f.exists() else {"lotes": []}


def salvar_estado(engfy, estado):
    (engfy / "estudos" / "traducao-lotes.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1) + "\n")


def pendentes(engfy, so=None):
    estado = estado_de(engfy)
    em_lote = {cid for l in estado["lotes"] if l["situacao"] != "gravado" for cid in l["pedidos"]}
    for lid in PLANO + EXTRAS:
        if so and lid not in so:
            continue
        pasta = engfy / "estudos" / "livros" / lid
        if not (pasta / "indice.json").exists():
            continue
        ind = json.loads((pasta / "indice.json").read_text())
        if not (pasta / "pt" / "titulos.json").exists() and f"{lid}__titulos" not in em_lote:
            caps = {str(c["n"]): c["titulo"] for c in ind.get("capitulos", [])}
            secs = {s["n"]: s["titulo"] for c in ind.get("capitulos", []) for s in c["secoes"]}
            yield lid, f"{lid}__titulos", json.dumps({"titulo": ind.get("titulo", ""), "capitulos": caps, "secoes": secs}, ensure_ascii=False), True
        for c in ind.get("capitulos", []):
            for s in c["secoes"]:
                nome = Path(s["arquivo"]).stem
                if (pasta / "pt" / f"{nome}.md").exists():
                    continue
                txt = (pasta / s["arquivo"]).read_text(encoding="utf-8")
                partes = pedacos(txt)
                for k, p in enumerate(partes, 1):
                    cid = f"{lid}__{nome}__{k}of{len(partes)}"
                    if cid not in em_lote and not (pasta / "pt" / "_partes" / f"{nome}.{k}of{len(partes)}.md").exists():
                        yield lid, cid, p, False


def custo_estimado(lid, texto, titulos):
    pin, pout = PRECO[MODELO[lid]]
    tin = len(texto) / 3.6 + (500 if titulos else 450)
    tout = len(texto) / 3.2
    return (tin * pin + tout * pout) / 1e6


def enviar(engfy, teto, so=None):
    ja = gasto_total()
    livre = max(0.0, min(teto, TETO_GERAL - 8 - ja))   # deixa US$ 8 para o Lince e o buscador
    lista, total = [], 0.0
    todos = list(pendentes(engfy, so))
    for item in todos:
        c = custo_estimado(item[0], item[2], item[3])
        if total + c > livre:
            break
        lista.append(item)
        total += c
    print(f"gasto até agora: US$ {ja:.2f}; pedidos pendentes: {len(todos)}; vão agora: {len(lista)} (estimativa US$ {total:.2f})")
    if not lista:
        return
    estado = estado_de(engfy)
    for i in range(0, len(lista), POR_LOTE):
        grupo, pedidos = lista[i:i + POR_LOTE], []
        for lid, cid, texto, titulos in grupo:
            if titulos:
                msg = ("Traduza para o português do Brasil os valores deste JSON (título do livro, de cada capítulo e de cada "
                       "seção), mantendo as chaves. Responda só com o JSON.\n\n" + texto)
                params = {"model": MODELO[lid], "max_tokens": 32000, "messages": [{"role": "user", "content": msg}]}
            else:
                params = {"model": MODELO[lid], "max_tokens": 32000, "system": SISTEMA, "messages": [{"role": "user", "content": texto}]}
            pedidos.append({"custom_id": cid, "params": params})
        r = json.loads(api(API, {"requests": pedidos}))
        estado["lotes"].append({"id": r["id"], "criado": r.get("created_at"), "situacao": "enviado", "pedidos": [p["custom_id"] for p in pedidos]})
        salvar_estado(engfy, estado)
        print(f"lote {len(estado['lotes'])}: {len(pedidos)} pedidos enviados")
    resumo(engfy, estado)


EN = {"the", "and", "of", "is", "are", "which", "with", "this", "that", "you", "be", "will", "for", "what", "how", "to", "in", "an"}


def linhas_em_ingles(txt):
    """Linhas de texto que ficaram em inglês numa seção traduzida (fora código e figuras)."""
    out = []
    for l in txt.splitlines():
        s = l.lstrip("> ")
        if l.startswith("    ") or l.startswith(">     ") or s.startswith("[figura") or len(s) < 50:
            continue
        w = re.findall(r"[A-Za-zÀ-ú']+", s)
        if len(w) >= 8 and sum(1 for x in w if x.lower() in EN) / len(w) > 0.12:
            out.append(l)
    return out


REVISAR = """Algumas linhas deste trecho de livro didático ficaram em inglês numa tradução para o português do Brasil. \
Traduza cada linha do JSON abaixo, na mesma ordem, com as mesmas regras: mantenha no começo da linha os marcadores que \
houver ("> ", "- ", "EXERCÍCIO: ", "RESPOSTA: ", "(a) ", "| …"), mantenha fórmulas, números, unidades e símbolos, e \
deixe igual o que não deve ser traduzido (referência bibliográfica, título de obra ou de artigo, nome próprio, link). \
Responda só com um JSON: uma lista de textos, um por linha, sem acrescentar nem tirar linhas.

"""


def revisar(engfy, teto, so=None):
    """Manda de novo, linha por linha, o que ficou em inglês nas seções já traduzidas (Sonnet)."""
    estado = estado_de(engfy)
    pin, pout = PRECO["claude-sonnet-5-5"]
    pedidos, linhas, total = [], {}, 0.0
    for lid in PLANO + EXTRAS:
        if so and lid not in so:
            continue
        for pt in sorted((engfy / "estudos" / "livros" / lid / "pt").glob("*.md")):
            ls = linhas_em_ingles(pt.read_text(encoding="utf-8"))
            if not ls:
                continue
            cid = f"{lid}__{pt.stem}__rev"
            corpo = json.dumps(ls, ensure_ascii=False)
            c = ((len(corpo) / 3.6 + 300) * pin + (len(corpo) / 3.2) * pout) / 1e6
            if total + c > teto:
                break
            total += c
            linhas[cid] = ls
            pedidos.append({"custom_id": cid, "params": {"model": "claude-sonnet-5-5", "max_tokens": 32000,
                                                         "messages": [{"role": "user", "content": REVISAR + corpo}]}})
    print(f"revisão: {len(pedidos)} seções com linhas em inglês ({sum(len(v) for v in linhas.values())} linhas), estimativa US$ {total:.2f}")
    if not pedidos:
        return
    r = json.loads(api(API, {"requests": pedidos}))
    estado["lotes"].append({"id": r["id"], "criado": r.get("created_at"), "situacao": "enviado", "tipo": "revisao",
                            "pedidos": [p["custom_id"] for p in pedidos], "linhas": linhas})
    salvar_estado(engfy, estado)
    resumo(engfy, estado)


QUIZ = """Você escreve perguntas de revisão para um estudante brasileiro de Engenharia Agrícola que acabou de ler a seção \
de livro abaixo (já em português). Faça 5 perguntas sobre o conteúdo DESTA seção (ideias, definições, fórmulas e \
exemplos dela), do fácil ao mais exigente: 3 de múltipla escolha e 2 de verdadeiro ou falso.

Regras:
- Múltipla escolha: "opcoes" com 4 alternativas de tamanho parecido, uma só correta ("correta" é o índice 0 a 3), \
distratores plausíveis (erros comuns), sem "todas as anteriores".
- Verdadeiro ou falso: "afirmacao" clara, sem pegadinha de uma palavra; "correta" true ou false (misture os dois).
- "explicacao": 1 a 3 frases dizendo por que a resposta certa está certa, com base no texto.
- Não pergunte sobre figuras, números de exercícios, nomes de seções ou créditos. Contas simples podem entrar, \
conferidas.
- Responda só com JSON: {"questoes": [{"tipo": "multipla", "enunciado": "...", "opcoes": ["...","...","...","..."], \
"correta": 0, "explicacao": "...", "dificuldade": 1}, {"tipo": "vf", "afirmacao": "...", "correta": true, \
"explicacao": "...", "dificuldade": 2}, ...]}

SEÇÃO:
"""


def quiz(engfy, teto, sonnet_ate=8.0, so=None):
    """Perguntas de revisão de cada seção traduzida (pt/NN-MM.md -> quiz/NN-MM.json). As primeiras seções de cada
    livro do plano vão pelo Sonnet até sonnet_ate dólares; o resto (e a Estante extra) pelo Haiku."""
    estado = estado_de(engfy)
    em_lote = {c for l in estado["lotes"] if l["situacao"] != "gravado" for c in l["pedidos"]}
    filas = {}
    for lid in PLANO + EXTRAS:
        if so and lid not in so:
            continue
        pasta = engfy / "estudos" / "livros" / lid
        if not (pasta / "pt").exists():
            continue
        itens = []
        for pt in sorted((pasta / "pt").glob("*.md")):
            cid = f"{lid}__{pt.stem}__quiz"
            if (pasta / "quiz" / f"{pt.stem}.json").exists() or cid in em_lote:
                continue
            txt = pt.read_text(encoding="utf-8")
            if len(txt) < 400:
                continue
            itens.append((cid, txt[:24000]))
        filas[lid] = itens
    # intercala os livros do plano (1ª seção de cada, depois a 2ª…), para o Sonnet cobrir o começo de todos
    ordem = []
    plano = [l for l in PLANO if filas.get(l)]
    k = 0
    while any(k < len(filas[l]) for l in plano):
        for l in plano:
            if k < len(filas[l]):
                ordem.append((l, *filas[l][k]))
        k += 1
    for l in EXTRAS:
        ordem += [(l, *x) for x in filas.get(l, [])]
    pedidos, total, gasto_sonnet = [], 0.0, 0.0
    for lid, cid, txt in ordem:
        tin, tout = (len(txt) + len(QUIZ)) / 3.4, 1500
        cs = (tin * PRECO["claude-sonnet-5-5"][0] + tout * PRECO["claude-sonnet-5-5"][1]) / 1e6
        ch = (tin * PRECO["claude-haiku-5-5"][0] + tout * PRECO["claude-haiku-5-5"][1]) / 1e6
        modelo = "claude-sonnet-5-5" if lid in PLANO and gasto_sonnet + cs <= sonnet_ate else "claude-haiku-5-5"
        c = cs if modelo == "claude-sonnet-5-5" else ch
        if total + c > teto:
            break
        if modelo == "claude-sonnet-5-5":
            gasto_sonnet += cs
        total += c
        pedidos.append({"custom_id": cid, "params": {"model": modelo, "max_tokens": 6000, "messages": [{"role": "user", "content": QUIZ + txt}]}})
    print(f"perguntas: {len(pedidos)} seções (Sonnet ~US$ {gasto_sonnet:.2f}), estimativa total US$ {total:.2f}")
    for i in range(0, len(pedidos), POR_LOTE):
        grupo = pedidos[i:i + POR_LOTE]
        r = json.loads(api(API, {"requests": grupo}))
        estado["lotes"].append({"id": r["id"], "criado": r.get("created_at"), "situacao": "enviado", "tipo": "quiz", "pedidos": [p["custom_id"] for p in grupo]})
        salvar_estado(engfy, estado)
        print(f"lote de perguntas: {len(grupo)} pedidos")


def validar_quiz(texto):
    m = re.search(r"\{.*\}", texto, re.S)
    qs = json.loads(m.group(0)).get("questoes", [])
    boas = []
    for q in qs:
        if q.get("tipo") == "multipla" and isinstance(q.get("enunciado"), str) and isinstance(q.get("opcoes"), list) and len(q["opcoes"]) == 4 \
                and all(isinstance(o, str) and o.strip() for o in q["opcoes"]) and isinstance(q.get("correta"), int) and 0 <= q["correta"] <= 3:
            boas.append({k: q[k] for k in ("tipo", "enunciado", "opcoes", "correta", "explicacao", "dificuldade") if k in q})
        elif q.get("tipo") == "vf" and isinstance(q.get("afirmacao"), str) and isinstance(q.get("correta"), bool):
            boas.append({k: q[k] for k in ("tipo", "afirmacao", "correta", "explicacao", "dificuldade") if k in q})
    return boas


def juntar(engfy, lid):
    """Seção com todos os pedaços prontos vira pt/<NN-MM>.md."""
    tmp = engfy / "estudos" / "livros" / lid / "pt" / "_partes"
    if not tmp.exists():
        return
    por = {}
    for f in tmp.glob("*.md"):
        nome, k = f.stem.rsplit(".", 1)
        n, de = k.split("of")
        por.setdefault((nome, int(de)), {})[int(n)] = f
    for (nome, de), fs in por.items():
        if len(fs) == de:
            txt = "\n\n".join(fs[i].read_text(encoding="utf-8").strip() for i in range(1, de + 1))
            (tmp.parent / f"{nome}.md").write_text(txt + "\n", encoding="utf-8")
            for f in fs.values():
                f.unlink()
    if not any(tmp.iterdir()):
        tmp.rmdir()


def custo_traducao():
    t = 0.0
    for f in GASTO.glob("*traduzir.json"):
        for linha in f.read_text().splitlines():
            try:
                t += float(json.loads(linha).get("usd", 0)) if linha.strip() else 0
            except Exception:  # noqa: BLE001
                pass
    return round(t, 2)


def resumo(engfy, estado=None):
    """Resumo para o app Livros (aba Traduções, o idioma de cada livro na Estante e o Progresso)."""
    estado = estado or estado_de(engfy)
    arq = engfy / "estudos" / "traducao-resumo.json"
    antes = json.loads(arq.read_text()).get("livros", {}) if arq.exists() else {}
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out, geral = {}, {}
    for lid in PLANO + EXTRAS:
        pasta = engfy / "estudos" / "livros" / lid
        if not (pasta / "indice.json").exists():
            continue
        ind = json.loads((pasta / "indice.json").read_text())
        total = sum(len(c["secoes"]) for c in ind.get("capitulos", []))
        feitas = len(list((pasta / "pt").glob("*.md"))) if (pasta / "pt").exists() else 0
        pt = {"secoes": feitas, "total": total, "modelo": MODELO[lid]}
        if (pasta / "pt" / "titulos.json").exists():
            pt["titulos"] = "pt/titulos.json"
        if ind.get("pt") != pt:
            ind["pt"] = pt
            (pasta / "indice.json").write_text(json.dumps(ind, ensure_ascii=False, indent=1), encoding="utf-8")
        out[lid] = f"{feitas}/{total}"
        lotes = [l for l in estado["lotes"] if any(c.startswith(lid + "__") for c in l["pedidos"])]
        a = antes.get(lid, {})
        g = {"secoes": feitas, "total": total, "titulo": ind.get("titulo", lid), "modelo": MODELO[lid], "palavras": ind.get("palavras"),
             "comecou": a.get("comecou") or min((l.get("criado") or "" for l in lotes), default=None) or None}
        if lotes:   # quanto do lote deste livro a API já devolveu (só as contagens do lote todo)
            g["pedidos"] = sum(1 for l in lotes for c in l["pedidos"] if c.startswith(lid + "__"))
        if feitas >= total and total:
            g["terminou"] = a.get("terminou") or max((l.get("gravado") or agora for l in lotes), default=agora)
        geral[lid] = g
    lotes = [{"criado": l.get("criado"), "situacao": l["situacao"], "pedidos": len(l["pedidos"]), "prontos": l.get("prontos", len(l["pedidos"]) if l["situacao"] == "gravado" else 0),
              "falhas": len(l.get("falhas", [])), "verificado": l.get("verificado"), "gravado": l.get("gravado")} for l in estado["lotes"]]
    arq.write_text(json.dumps({"atualizado": agora, "custo_usd": custo_traducao(), "lotes": lotes, "livros": geral}, ensure_ascii=False, indent=1) + "\n")
    return out


def buscar(engfy):
    estado = estado_de(engfy)
    pagos = set(json.loads(PAGOS.read_text())) if PAGOS.exists() else set()
    novos_pagos = set()
    gravados = erros = cortados = 0
    custo = 0.0
    for lote in estado["lotes"]:
        if lote["situacao"] == "gravado":
            continue
        info = json.loads(api(f"{API}/{lote['id']}"))
        if info.get("processing_status") != "ended":
            c = info.get("request_counts", {})
            print(f"lote {lote['id'][-6:]}: processando ({c.get('succeeded', 0)} prontos, {c.get('processing', 0)} na fila)")
            lote["prontos"], lote["fila"] = c.get("succeeded", 0) + c.get("errored", 0), c.get("processing", 0)
            lote["verificado"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            continue
        falhas = []
        ja_pago = lote["id"] in pagos
        novos_pagos.add(lote["id"])
        for linha in api(info["results_url"]).decode().splitlines():
            if not linha.strip():
                continue
            r = json.loads(linha)
            cid, res = r["custom_id"], r["result"]
            if res.get("type") != "succeeded":
                falhas.append(cid)
                erros += 1
                continue
            msg = res["message"]
            u = msg.get("usage", {})
            lid = cid.split("__")[0]
            pin, pout = next((v for k, v in PRECO.items() if str(msg.get("model", "")).startswith(k)), PRECO[MODELO[lid]])
            if not ja_pago:
                custo += (u.get("input_tokens", 0) * pin + u.get("output_tokens", 0) * pout) / 1e6
            if msg.get("stop_reason") == "max_tokens":
                falhas.append(cid)
                cortados += 1
                continue
            texto = "".join(b.get("text", "") for b in msg.get("content", []) if b.get("type") == "text").strip()
            pasta = engfy / "estudos" / "livros" / lid / "pt"
            if cid.endswith("__quiz"):
                _, nome, _ = cid.split("__")
                try:
                    boas = validar_quiz(texto)
                    assert len(boas) >= 2
                except Exception:  # noqa: BLE001
                    falhas.append(cid)
                    erros += 1
                    continue
                for k, q in enumerate(boas, 1):
                    q["id"] = f"rv-{lid}-{nome}-{k}"
                destino = engfy / "estudos" / "livros" / lid / "quiz"
                destino.mkdir(parents=True, exist_ok=True)
                (destino / f"{nome}.json").write_text(json.dumps({"secao": nome, "modelo": msg.get("model", ""), "questoes": boas},
                                                                 ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                gravados += 1
                continue
            if cid.endswith("__rev"):
                _, nome, _ = cid.split("__")
                m = re.search(r"\[.*\]", texto, re.S)
                try:
                    novas = json.loads(m.group(0))
                    velhas = lote["linhas"][cid]
                    assert len(novas) == len(velhas)
                except Exception:  # noqa: BLE001
                    falhas.append(cid)
                    erros += 1
                    continue
                arq = pasta / f"{nome}.md"
                txt = arq.read_text(encoding="utf-8").split("\n")
                troca = dict(zip(velhas, novas))
                arq.write_text("\n".join(troca.get(l, l) for l in txt), encoding="utf-8")
                gravados += 1
                continue
            if cid.endswith("__titulos"):
                m = re.search(r"\{.*\}", texto, re.S)
                try:
                    json.loads(m.group(0))
                except Exception:  # noqa: BLE001
                    falhas.append(cid)
                    erros += 1
                    continue
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / "titulos.json").write_text(m.group(0) + "\n", encoding="utf-8")
            else:
                _, nome, k = cid.split("__")
                (pasta / "_partes").mkdir(parents=True, exist_ok=True)
                (pasta / "_partes" / f"{nome}.{k}.md").write_text(texto + "\n", encoding="utf-8")
            gravados += 1
        lote["situacao"], lote["gravado"], lote["falhas"] = "gravado", datetime.now(timezone.utc).isoformat(timespec="seconds"), falhas
        lote["prontos"], lote["fila"] = len(lote["pedidos"]) - len(falhas), 0
    for lid in PLANO + EXTRAS:
        juntar(engfy, lid)
    salvar_estado(engfy, estado)
    if custo > 0:
        registrar(custo, "ok" if not (erros or cortados) else f"{erros} falharam, {cortados} cortados", {"pedidos": gravados})
    if novos_pagos - pagos:
        PAGOS.write_text(json.dumps(sorted(pagos | novos_pagos), indent=1) + "\n")
    feitos = resumo(engfy, estado)
    andando = sum(1 for l in estado["lotes"] if l["situacao"] != "gravado")
    print(f"gravados agora: {gravados}; falhas: {erros}; cortados: {cortados}; custo: US$ {custo:.2f}; lotes em andamento: {andando}")
    print("seções traduzidas: " + ", ".join(f"{k} {v}" for k, v in feitos.items()))
    return andando


if __name__ == "__main__":
    a = sys.argv[1:]
    engfy = Path(a[1]).resolve()
    if a[0] == "enviar":
        teto = float(a[a.index("--teto") + 1]) if "--teto" in a else 60.0
        so = a[a.index("--so") + 1].split(",") if "--so" in a else None
        enviar(engfy, teto, so)
    elif a[0] == "buscar":
        buscar(engfy)
    elif a[0] == "quiz":
        teto = float(a[a.index("--teto") + 1]) if "--teto" in a else 10.0
        sa = float(a[a.index("--sonnet") + 1]) if "--sonnet" in a else 8.0
        so = a[a.index("--so") + 1].split(",") if "--so" in a else None
        quiz(engfy, teto, sa, so)
    elif a[0] == "revisar":
        teto = float(a[a.index("--teto") + 1]) if "--teto" in a else 15.0
        so = a[a.index("--so") + 1].split(",") if "--so" in a else None
        revisar(engfy, teto, so)
    elif a[0] == "resumo":
        print(resumo(engfy))
    elif a[0] == "estimar":
        tot = {}
        for lid, cid, texto, tit in pendentes(engfy):
            m = MODELO[lid]
            n, c = tot.get(m, (0, 0.0))
            tot[m] = (n + 1, c + custo_estimado(lid, texto, tit))
        print({m: (n, round(c, 2)) for m, (n, c) in tot.items()}, "gasto até agora", round(gasto_total(), 2))
