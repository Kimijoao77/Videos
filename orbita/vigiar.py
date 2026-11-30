"""Vigia do repositório do Órbita (Alediov/orbita-testes, público), pedido do João em 30/11/2026: "caso ele coloque
mais coisas no GitHub, eu quero que você me avise e adicione também no aplicativo".

Monta orbita/manifesto.json com TUDO o que existe no repositório: cada ramo (com o último commit) e cada arquivo de
cada ramo (caminho, tamanho e sha), e os fluxos do Actions. O app Testes 2 do Nexus lê este manifesto para mostrar
todos os arquivos na aba "Tudo" (e abrir qualquer um). Comparando com a rodada anterior, anota em orbita/novidades.json
o que apareceu de novo (ramo, arquivo ou fluxo) e o que sumiu; o Nexus avisa em "Precisa de você" e marca como novo.
Só leitura de um repositório público, com o GITHUB_TOKEN deste fluxo.
"""
import json, os, subprocess, sys, time
from datetime import datetime, timezone

REPO = "Alediov/orbita-testes"
AQUI = os.path.dirname(os.path.abspath(__file__))
MAN = os.path.join(AQUI, "manifesto.json")
NOV = os.path.join(AQUI, "novidades.json")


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
    return {"v": 1, "repo": REPO, "agora": int(time.time() * 1000), "ramos": ramos, "fluxos": fluxos}


CODIGO = (".py", ".yml", ".yaml", ".js", ".mjs", ".sh", ".java", ".kt", ".lua", ".html", ".css")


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
    vf = {f["arquivo"] for f in velho.get("fluxos", [])}
    for f in novo["fluxos"]:
        if f["arquivo"] not in vf:
            ev.append({"em": agora, "tipo": "fluxo_novo", "caminho": f["arquivo"], "importante": True, "texto": f"Fluxo novo: {f['nome']}"})
    return ev


def main():
    velho = json.load(open(MAN)) if os.path.exists(MAN) else None
    novo = montar()
    ev = comparar(velho, novo)
    nov = json.load(open(NOV)) if os.path.exists(NOV) else {"v": 1, "eventos": []}
    if ev:
        nov["eventos"] = (ev + nov["eventos"])[:300]
    nov["agora"] = novo["agora"]
    json.dump(novo, open(MAN, "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump(nov, open(NOV, "w"), ensure_ascii=False, indent=1)
    n = sum(len(r["arquivos"]) for r in novo["ramos"])
    print(f"{len(novo['ramos'])} ramos, {n} arquivos, {len(novo['fluxos'])} fluxos; {len(ev)} novidade(s)")
    for e in ev[:40]:
        print(" -", e["texto"])


if __name__ == "__main__":
    main()
