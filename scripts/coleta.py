"""Coleta em memória. A CLI trata a autenticação e segue a paginação REST."""
import json
import os
import re
import subprocess
from collections import Counter

DONO = "Lcsf-dev"
CAMPOS = """
  id name isPrivate isEmpty stargazerCount owner { login }
  issues { totalCount } pullRequests { totalCount }
"""
RAMOS = """
  refs(refPrefix:"refs/heads/", first:100, after:$ramo) {
    totalCount pageInfo { hasNextPage endCursor }
    nodes { target { oid } }
  }
"""
LINGUAGENS = """
  languages(first:100, after:$linguagem) {
    totalCount totalSize pageInfo { hasNextPage endCursor }
    edges { size node { name color } }
  }
"""
CONSULTA = """
query($pagina:String, $ramo:String, $linguagem:String) {
  viewer { login id
    repositories(first:50, affiliations:OWNER, ownerAffiliations:OWNER,
                 orderBy:{field:NAME, direction:ASC}, after:$pagina) {
      totalCount pageInfo { hasNextPage endCursor }
      nodes { """ + CAMPOS + RAMOS + LINGUAGENS + """ }
    }
  }
}
"""


def exigir(condicao):
    if not condicao:
        raise ValueError("Dados ausentes ou inconsistentes")


def api(*argumentos, corpo=None):
    ambiente = {k: v for k, v in os.environ.items()
                if k not in ("GH_DEBUG", "EMAILS_AUTORIA", "AUTORES_AUTOMATICOS")}
    resposta = subprocess.run(
        ["gh", "api", "--hostname", "github.com", *argumentos],
        input=json.dumps(corpo).encode() if corpo else None,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=300, env=ambiente, check=False,
    )
    exigir(resposta.returncode == 0)
    return json.loads(resposta.stdout)


def graphql(consulta, **variaveis):
    resposta = api("graphql", "--input", "-", corpo={
        "query": consulta, "variables": variaveis,
    })
    exigir(not resposta.get("errors"))
    return resposta["data"]


def proxima(conexao, cursores):
    pagina = conexao["pageInfo"]
    if not pagina["hasNextPage"]:
        return None
    cursor = pagina["endCursor"]
    exigir(cursor and cursor not in cursores)
    cursores.add(cursor)
    return cursor


def completar(repo, campo, variavel, trecho, lista):
    conexao = repo[campo]
    itens = list(conexao[lista])
    cursores = set()
    while cursor := proxima(conexao, cursores):
        consulta = ("query($id:ID!, $" + variavel + ":String) {"
                    " node(id:$id) { ... on Repository {" + trecho + "} } }")
        conexao = graphql(consulta, id=repo["id"], **{variavel: cursor})["node"][campo]
        exigir(conexao["totalCount"] == repo[campo]["totalCount"])
        itens.extend(conexao[lista])
    exigir(len(itens) == conexao["totalCount"])
    return itens


def inventario():
    pagina, cursores, repos, identidade = None, set(), {}, None
    while True:
        conta = graphql(CONSULTA, pagina=pagina)["viewer"]
        exigir(conta["login"].casefold() == DONO.casefold())
        conexao = conta["repositories"]
        atual = (conta["id"], conexao["totalCount"])
        exigir(identidade in (None, atual))
        identidade = atual
        for repo in conexao["nodes"]:
            exigir(repo["owner"]["login"].casefold() == DONO.casefold())
            exigir(repo["id"] not in repos)
            repos[repo["id"]] = repo
        pagina = proxima(conexao, cursores)
        if not pagina:
            break
    exigir(len(repos) == identidade[1] and repos)
    # Segunda listagem independente para detectar inventários parciais.
    paginas = api("user/repos?affiliation=owner&visibility=all&per_page=100",
                  "--paginate", "--slurp")
    visibilidade = {r["node_id"]: r["private"] for p in paginas for r in p}
    exigir(visibilidade == {k: r["isPrivate"] for k, r in repos.items()})
    # Este perfil tem projetos privados. Falhar se a credencial só enxergar públicos.
    exigir(any(visibilidade.values()))
    return identidade[0], list(repos.values())


def configuracao(chave):
    return set(re.findall(r"[^,;\s]+", os.getenv(chave, "").casefold()))


def classificar(commit, identidade, emails, automacoes):
    autor = commit["author"]
    login = autor["login"].casefold() if autor else ""
    dados = commit["commit"]["author"] or {}
    email = (dados.get("email") or "").strip().casefold()
    nome = (dados.get("name") or "").strip().casefold()
    if ((autor and autor["type"] == "Bot") or login.endswith("[bot]")
            or nome.endswith("[bot]") or "[bot]@" in email
            or login in automacoes or email in automacoes):
        return "automaticos"
    # A identidade vinculada tem prioridade sobre um e-mail declarado no Git.
    if (autor["node_id"] == identidade if autor else email in emails):
        return "pessoais"
    return "demais"


def commits(repo, ponta):
    exigir(re.fullmatch(r"[0-9a-f]{40,64}", ponta))
    exigir(re.fullmatch(r"[\w.-]+", repo["name"]))
    caminho = f"repos/{DONO}/{repo['name']}/commits?sha={ponta}&per_page=100"
    paginas = api(caminho, "--paginate", "--slurp")
    exigir(paginas and paginas[0][0]["sha"] == ponta)
    for pagina in paginas:
        exigir(isinstance(pagina, list) and pagina)
        yield from pagina


def coletar():
    identidade, repos = inventario()
    emails = configuracao("EMAILS_AUTORIA")
    automacoes = configuracao("AUTORES_AUTOMATICOS")
    totais = dict(repositorios=len(repos), pessoais=0, automaticos=0,
                  demais=0, estrelas=0, issues=0, prs=0)
    volumes, cores, vistos = Counter(), {}, set()
    for repo in repos:
        totais["estrelas"] += repo["stargazerCount"]
        totais["issues"] += repo["issues"]["totalCount"]
        totais["prs"] += repo["pullRequests"]["totalCount"]
        linguagens = completar(repo, "languages", "linguagem", LINGUAGENS, "edges")
        exigir(sum(item["size"] for item in linguagens) == repo["languages"]["totalSize"])
        for item in linguagens:
            nome = item["node"]["name"]
            exigir(item["size"] >= 0)
            if item["size"]:
                volumes[nome] += item["size"]
                cores[nome] = item["node"]["color"] or "#8294ab"
        ramos = completar(repo, "refs", "ramo", RAMOS, "nodes")
        exigir(ramos or repo["isEmpty"])
        for ramo in ramos:
            ponta = ramo["target"]["oid"]
            # Se a ponta já foi visitada, todo o seu histórico também foi lido.
            if ponta in vistos:
                continue
            for commit in commits(repo, ponta):
                sha = commit["sha"]
                exigir(re.fullmatch(r"[0-9a-f]{40,64}", sha))
                if sha not in vistos:
                    vistos.add(sha)
                    totais[classificar(commit, identidade, emails, automacoes)] += 1
    totais["commits"] = len(vistos)
    return dict(totais=totais, volumes=dict(volumes), cores=cores)
