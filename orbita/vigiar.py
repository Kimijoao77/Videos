"""Vigia do repositório do Órbita (Alediov/orbita-testes, público), pedido do João em 30/11/2026: "caso ele coloque
mais coisas no GitHub, eu quero que você me avise e adicione também no aplicativo".

Monta orbita/manifesto.json com TUDO o que existe no repositório: cada ramo (com o último commit) e cada arquivo de
cada ramo (caminho, tamanho e sha), e os fluxos do Actions. O app Testes 2 do Nexus lê este manifesto para mostrar
todos os arquivos na aba "Tudo" (e abrir qualquer um). Comparando com a rodada anterior, anota em orbita/novidades.json
o que apareceu de novo (ramo, arquivo ou fluxo) e o que sumiu; o Nexus avisa em "Precisa de você" e marca como novo.
Só leitura de um repositório público, com o GITHUB_TOKEN deste fluxo.
"""
import json, os, re, subprocess, sys, time, urllib.request
from datetime import datetime, timezone

REPO = "Alediov/orbita-testes"
AQUI = os.path.dirname(os.path.abspath(__file__))
MAN = os.path.join(AQUI, "manifesto.json")
NOV = os.path.join(AQUI, "novidades.json")
SIN = os.path.join(AQUI, "apostas-sinais.json")

# 30/11/2026, pedido do João: "caso ele começar a fazer aposta de verdade, você me avisa". Hoje o Órbita só aposta no
# papel. A cada rodada, os arquivos do main ligados a apostas (e os fluxos, o CLAUDE.md e o README) que mudaram são
# lidos de novo, e cada linha que fala em aposta com dinheiro de verdade, conta ou chave de casa de apostas vira um
# "sinal". Uma linha de sinal que não existia antes vira novidade importante (o Nexus avisa em "Precisa de você").
VIGIAR = re.compile(r"^(\.github/workflows/.*\.ya?ml|CLAUDE\.md|README\.md|docs/.*|tools/papel/(apostas|intervalo|cartoes|concurso|odds|theodds|af|sonda|vigia|falso_apostas)[^/]*\.py|config/.*\.json)$")
SINAL = re.compile(r"(aposta\w* (de verdade|real|reais)|dinheiro de verdade|conta (real|de verdade)|saldo (real|de verdade)|"
                   r"placeOrders|place_?bet|colocar a aposta|fazer a aposta|apostar de verdade|"
                   r"(betfair|betano|pinnacle|bet365|stake|sportingbet)\w*[_ ](login|senha|password|session|token|key|api_key|cert)|"
                   r"(BETFAIR|BETANO|PINNACLE|BET365|STAKE|SPORTINGBET)_[A-Z_]+)", re.I)
NEGA = re.compile(r"\b(nenhum\w*|sem|n[ãa]o|nunca|jamais)\b|no papel|de mentira|fict[ií]ci", re.I)


def ler_raw(ramo, caminho):
    url = f"https://raw.githubusercontent.com/{REPO}/{ramo}/{urllib.request.quote(caminho)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def versoes():
    """1/12/2026: um teste novo pode entrar como versão nova dentro de um arquivo que já existe (ex.: um robô a mais
    em robos.json). Lista as versões de cada teste do ramo papel para avisar quando aparece ou some uma."""
    out = {}
    try:
        ind = json.loads(ler_raw("papel", "indice.json"))
    except Exception as e:
        print(f"não li o indice.json: {e}")
        return None
    for fid, f in (ind.get("formas") or {}).items():
        try:
            d = json.loads(ler_raw("papel", f.get("arquivo") or f"{fid}.json"))
            out[fid] = {"nome": d.get("nome") or f.get("nome") or fid,
                        "versoes": {v["id"]: v.get("nome", v["id"]) for v in d.get("versoes", []) if isinstance(v, dict) and v.get("id")}}
        except Exception as e:
            print(f"não li {fid}: {e}")
    return out


def comparar_versoes(velho, novo, agora):
    ev = []
    if not velho or not novo:
        return ev
    for fid, f in novo.items():
        if fid not in velho:
            ev.append({"em": agora, "tipo": "teste_novo", "ramo": "papel", "caminho": f"{fid}.json", "importante": True,
                       "texto": f"Teste novo no Órbita: {f['nome']} ({len(f['versoes'])} versões)"})
            continue
        antes = velho[fid]["versoes"]
        for vid, nome in f["versoes"].items():
            if vid not in antes:
                ev.append({"em": agora, "tipo": "versao_nova", "ramo": "papel", "caminho": f"{fid}.json", "importante": True,
                           "texto": f"Versão nova em {f['nome']}: {nome}"})
        saiu = [antes[v] for v in antes if v not in f["versoes"]]
        if saiu:
            ev.append({"em": agora, "tipo": "versao_saiu", "ramo": "papel", "caminho": f"{fid}.json", "importante": False,
                       "texto": f"Saíram de {f['nome']}: {', '.join(saiu[:8])}"})
    return ev


def sinais(novo, velho):
    """Linhas novas que falam em aposta de verdade (ou em chave/conta de casa de apostas) nos arquivos do main."""
    guardado = json.load(open(SIN)) if os.path.exists(SIN) else {"arquivos": {}}
    primeira = not guardado["arquivos"]
    vmain = {a["p"]: a["sha"] for r in (velho or {}).get("ramos", []) if r["nome"] == "main" for a in r["arquivos"]}
    main = next((r for r in novo["ramos"] if r["nome"] == "main"), None)
    ev = []
    if not main:
        return ev
    for a in main["arquivos"]:
        if not VIGIAR.match(a["p"]):
            continue
        g = guardado["arquivos"].get(a["p"])
        if g and g.get("sha") == a["sha"]:
            continue
        try:
            texto = ler_raw("main", a["p"])
        except Exception as e:
            print(f"não li {a['p']}: {e}")
            continue
        linhas = sorted({l.strip()[:300] for l in texto.splitlines() if SINAL.search(l)})
        antes = set((g or {}).get("linhas", []))
        if not primeira and a["p"] in {x["p"] for x in main["arquivos"]}:
            for l in linhas:
                if l not in antes and not NEGA.search(l):
                    ev.append({"em": novo["agora"], "tipo": "aposta_de_verdade", "ramo": "main", "caminho": a["p"], "importante": True,
                               "texto": f"⚠️ Possível aposta de verdade em {a['p']}: {l[:200]}"})
        guardado["arquivos"][a["p"]] = {"sha": a["sha"], "linhas": linhas}
    msg = main.get("msg", "")
    if not primeira and re.search(r"aposta", msg, re.I) and re.search(r"verdade|\breal\b|dinheiro", msg, re.I) and not NEGA.search(msg) \
            and msg != guardado.get("ultimaMsg"):
        ev.append({"em": novo["agora"], "tipo": "aposta_de_verdade", "ramo": "main", "importante": True, "texto": f"⚠️ Commit do Órbita fala em aposta de verdade: {msg}"})
    guardado["ultimaMsg"] = msg
    json.dump(guardado, open(SIN, "w"), ensure_ascii=False, indent=1)
    return ev


def api(caminho):
    for tentativa in range(3):
        r = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", caminho], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout or "null")
        time.sleep(3 * (tentativa + 1))
    raise RuntimeError(f"falhou: {caminho}: {r.stderr.strip()[:200]}")


def paginado(caminho):
    out, p = [], 1
    while True:
        lote = api(f"{caminho}{'&' if '?' in caminho else '?'}per_page=100&page={p}")
        itens = lote if isinstance(lote, list) else lote.get("workflows", [])
        out += itens
        if len(itens) < 100:
            return out
        p += 1


def montar():
    ramos = []
    for b in paginado(f"repos/{REPO}/branches"):
        sha = b["commit"]["sha"]
        c = api(f"repos/{REPO}/commits/{sha}")
        arv = api(f"repos/{REPO}/git/trees/{sha}?recursive=1")
        arquivos = [{"p": x["path"], "s": x.get("size", 0), "sha": x["sha"]} for x in arv.get("tree", []) if x["type"] == "blob"]
        ramos.append({"nome": b["name"], "sha": sha, "data": c["commit"]["committer"]["date"],
                      "msg": c["commit"]["message"].split("\n")[0][:200], "cortado": bool(arv.get("truncated")),
                      "arquivos": sorted(arquivos, key=lambda a: a["p"])})
    fluxos = [{"nome": w["name"], "arquivo": w["path"], "estado": w["state"]} for w in paginado(f"repos/{REPO}/actions/workflows")]
    ordem = {"main": 0, "papel": 1, "mercado": 2, "intervalo": 3}
    ramos.sort(key=lambda r: (ordem.get(r["nome"], 9), r["nome"]))
    # 30/11/2026: os outros repositórios públicos do amigo (ele disse que ia passar o app para Rust; um repositório
    # novo aparece aqui e vira novidade)
    dono = REPO.split("/")[0]
    try:
        repos = [{"nome": r["name"], "linguagem": r.get("language"), "descricao": r.get("description") or "", "criado": r["created_at"],
                  "atualizado": r["pushed_at"], "url": r["html_url"], "fork": r.get("fork", False)} for r in paginado(f"users/{dono}/repos?sort=pushed")]
    except Exception as e:
        print(f"não listei os repositórios de {dono}: {e}")
        repos = None
    return {"v": 1, "repo": REPO, "agora": int(time.time() * 1000), "ramos": ramos, "fluxos": fluxos, "repos": repos}


CODIGO = (".py", ".yml", ".yaml", ".js", ".mjs", ".sh", ".java", ".kt", ".lua", ".html", ".css", ".rs", ".toml", ".ts", ".go")


def importante(ramo, caminho, pastas_velhas):
    """Novidade que merece aviso: código novo, um resultado novo na raiz de um ramo de saída (um teste novo), um
    documento novo no main ou uma pasta que não existia. Dados do dia a dia (um JSON por dia, um por vídeo) não."""
    pasta = caminho.rsplit("/", 1)[0] if "/" in caminho else ""
    if caminho.endswith(CODIGO):
        return True
    if ramo != "main" and not pasta:
        return True
    if ramo == "main" and caminho.endswith(".md"):
        return True
    return pasta not in pastas_velhas


def comparar(velho, novo):
    if not velho:
        return []
    ev, agora = [], novo["agora"]
    vr = {r["nome"]: r for r in velho.get("ramos", [])}
    nr = {r["nome"]: r for r in novo["ramos"]}
    for n, r in nr.items():
        if n not in vr:
            ev.append({"em": agora, "tipo": "ramo_novo", "ramo": n, "importante": True, "texto": f"Ramo novo \"{n}\" com {len(r['arquivos'])} arquivos"})
            continue
        va = {a["p"] for a in vr[n]["arquivos"]}
        pastas = {p.rsplit("/", 1)[0] if "/" in p else "" for p in va}
        for a in r["arquivos"]:
            if a["p"] not in va:
                ev.append({"em": agora, "tipo": "arquivo_novo", "ramo": n, "caminho": a["p"], "importante": importante(n, a["p"], pastas),
                           "texto": f"Arquivo novo em {n}: {a['p']}"})
        na = {a["p"] for a in r["arquivos"]}
        for p in sorted(va - na):
            ev.append({"em": agora, "tipo": "arquivo_saiu", "ramo": n, "caminho": p, "importante": False, "texto": f"Saiu de {n}: {p}"})
    for n in vr:
        if n not in nr:
            ev.append({"em": agora, "tipo": "ramo_saiu", "ramo": n, "importante": True, "texto": f"O ramo \"{n}\" foi apagado"})
    if novo.get("repos") is not None and velho.get("repos") is not None:
        vrep = {r["nome"] for r in velho["repos"]}
        for r in novo["repos"]:
            if r["nome"] not in vrep:
                ev.append({"em": agora, "tipo": "repo_novo", "importante": True, "caminho": r["url"],
                           "texto": f"Repositório novo do {REPO.split('/')[0]}: {r['nome']}" + (f" ({r['linguagem']})" if r.get("linguagem") else "") + (f": {r['descricao']}" if r.get("descricao") else "")})
    vf = {f["arquivo"] for f in velho.get("fluxos", [])}
    for f in novo["fluxos"]:
        if f["arquivo"] not in vf:
            ev.append({"em": agora, "tipo": "fluxo_novo", "caminho": f["arquivo"], "importante": True, "texto": f"Fluxo novo: {f['nome']}"})
    return ev


def main():
    velho = json.load(open(MAN)) if os.path.exists(MAN) else None
    novo = montar()
    novo["testes"] = versoes()
    if novo["testes"] is None and velho:
        novo["testes"] = velho.get("testes")
    ev = comparar(velho, novo) + sinais(novo, velho) + comparar_versoes((velho or {}).get("testes"), novo["testes"], novo["agora"])
    nov = json.load(open(NOV)) if os.path.exists(NOV) else {"v": 1, "eventos": []}
    if ev:
        nov["eventos"] = (ev + nov["eventos"])[:300]
    nov["agora"] = novo["agora"]
    json.dump(novo, open(MAN, "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump(nov, open(NOV, "w"), ensure_ascii=False, indent=1)
    n = sum(len(r["arquivos"]) for r in novo["ramos"])
    print(f"{len(novo['ramos'])} ramos, {n} arquivos, {len(novo['fluxos'])} fluxos; {len(ev)} novidade(s)")
    print("testes: " + ", ".join(f"{k} {len(v['versoes'])}" for k, v in (novo.get("testes") or {}).items()))
    for r in novo.get("repos") or []:
        print(f"repo {r['nome']} | {r['linguagem']} | criado {r['criado'][:10]} | último push {r['atualizado'][:16]} | {r['descricao'][:80]}")
    for e in ev[:40]:
        print(" -", e["texto"])


if __name__ == "__main__":
    main()
