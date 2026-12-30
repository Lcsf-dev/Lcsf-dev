import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as xml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import atualizar
import cartoes
import coleta


def pagina(itens, chave="nodes", total=None, cursor=None):
    return {chave: itens, "totalCount": total if total is not None else len(itens),
            "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}}


def repositorio(numero, privado=False, pontas=()):
    return {
        "id": str(numero), "name": f"projeto-{numero}", "isPrivate": privado,
        "owner": {"login": coleta.DONO}, "isEmpty": not pontas,
        "stargazerCount": 1, "issues": {"totalCount": 2}, "pullRequests": {"totalCount": 3},
        "refs": pagina([{"target": {"oid": p * 40}} for p in pontas]),
        "languages": dict(pagina([], "edges"), totalSize=0),
    }


def commit(letra, identificador="eu", tipo="User", email=""):
    autor = {"login": identificador, "type": tipo, "node_id": identificador}
    return {"sha": letra * 40, "author": autor if identificador else None,
            "commit": {"author": {"email": email, "name": "Pessoa"}, "message": "sigiloso"}}


class TesteAnalytics(unittest.TestCase):
    def setUp(self):
        ambiente = patch.dict(os.environ, {"EMAILS_AUTORIA": "", "AUTORES_AUTOMATICOS": ""})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_inventario_101_repositorios(self):
        repos = [repositorio(i, i == 100) for i in range(101)]
        def resposta(inicio, fim, cursor):
            return {"viewer": {"id": "eu", "login": coleta.DONO,
                               "repositories": pagina(repos[inicio:fim], total=101, cursor=cursor)}}
        rest = [{"node_id": r["id"], "private": r["isPrivate"]} for r in repos]
        with patch("coleta.graphql", side_effect=[resposta(0, 50, "a"), resposta(50, 100, "b"),
                                                   resposta(100, 101, None)]), \
             patch("coleta.api", return_value=[rest[:100], rest[100:]]) as chamada:
            identidade, lista = coleta.inventario()
            self.assertEqual((identidade, lista), ("eu", repos))
            self.assertIn("--paginate", chamada.call_args.args)

    def test_paginacao_branches_e_linguagens(self):
        for chave, campo, var, trecho in [("nodes", "refs", "ramo", coleta.RAMOS),
                                            ("edges", "languages", "linguagem", coleta.LINGUAGENS)]:
            repo = {"id": "x", campo: pagina(list(range(100)), chave, 101, "cursor")}
            with patch("coleta.graphql", return_value={"node": {campo: pagina([100], chave, 101)}}) as api:
                self.assertEqual(coleta.completar(repo, campo, var, trecho, chave), list(range(101)))
                self.assertEqual(api.call_args.kwargs[var], "cursor")

    def test_101_commits(self):
        itens = [{"sha": f"{i:040x}"} for i in range(101)]
        with patch("coleta.api", return_value=[itens[:100], itens[100:]]) as chamada:
            self.assertEqual(list(coleta.commits(repositorio(1), itens[0]["sha"])), itens)
            self.assertIn("--paginate", chamada.call_args.args)
            self.assertIn("--slurp", chamada.call_args.args)

    def test_branches_privado_colaborador_bot_e_privacidade(self):
        repos = [repositorio(1, pontas="ab"), repositorio(2, True, "c")]
        for repo in repos:
            repo["languages"] = dict(pagina([{"size": 4, "node": {"name": "Lua", "color": None}}],
                                             "edges"), totalSize=4)
        historicos = [[commit("a"), commit("d")], [commit("b", "outro"), commit("d")],
                      [commit("c", "robo", "Bot"), commit("a")]]
        with patch("coleta.inventario", return_value=("eu", repos)), \
             patch("coleta.commits", side_effect=historicos):
            dados = coleta.coletar()
        self.assertEqual(dados["totais"], dict(repositorios=2, pessoais=2, demais=1,
                                               automaticos=1, commits=4, issues=4, prs=6, estrelas=2))
        self.assertEqual(dados["volumes"], {"Lua": 8})
        saida = json.dumps(dados) + str(cartoes.gerar(dict(dados, data="")))
        for detalhe in ("projeto-2", "sigiloso", "c" * 40, "outro", "robo"):
            self.assertNotIn(detalhe, saida)

    def test_email_e_automacoes(self):
        email = "eu@example.invalid"
        def classe(item):
            return coleta.classificar(item, "eu", {email}, {"servico"})
        self.assertEqual(classe(commit("a", None, email=email.upper())), "pessoais")
        self.assertEqual(classe(commit("b", "outro", email=email)), "demais")
        self.assertEqual(classe(commit("c", "github-actions[bot]")), "automaticos")
        self.assertEqual(classe(commit("d", "servico")), "automaticos")
        self.assertEqual(classe(commit("e", "eu", tipo="Bot")), "automaticos")

    def test_vazio_e_temas(self):
        with patch("coleta.inventario", return_value=("eu", [repositorio(1)])), \
             patch("coleta.commits") as historico:
            dados = coleta.coletar()
            historico.assert_not_called()
        self.assertEqual(dados["totais"]["commits"], 0)
        arquivos = cartoes.gerar(dict(dados, data=""))
        self.assertEqual(len(arquivos), 4)
        for nome, svg in arquivos.items():
            raiz = xml.fromstring(svg)
            self.assertEqual(raiz.get("height"), "195")
            self.assertEqual(raiz.get("width"), "450" if "estatisticas" in nome else "320")
            self.assertNotIn("NaN", svg)
            self.assertNotIn("href=", svg)

    def test_percentuais_e_agrupamento(self):
        for n in (1, 3, 8, 16):
            partes = cartoes.distribuicao({str(i): i + 1 for i in range(n)}, {})
            self.assertEqual(sum(p[3] for p in partes), 10000)
            self.assertAlmostEqual(sum(p[2] for p in partes), 1)
            self.assertEqual(len(partes), min(n, 8))
            if n > 8:
                self.assertEqual(partes[-1][0], "Outras")

    def test_falha_na_segunda_branch_preserva_arquivos(self):
        with TemporaryDirectory() as pasta, \
             patch("coleta.inventario", return_value=("eu", [repositorio(1, True, "ab")])), \
             patch("coleta.commits", side_effect=[[commit("a")], TimeoutError()]):
            anterior = Path(pasta) / "estatisticas-claro.svg"
            anterior.write_text("anterior")
            with self.assertRaises(TimeoutError):
                atualizar.atualizar(Path(pasta))
            self.assertEqual(list(Path(pasta).iterdir()), [anterior])
            self.assertEqual(anterior.read_text(), "anterior")

    def test_credencial_sem_acesso_privado(self):
        with patch("coleta.graphql", return_value={"viewer": {
                "id": "eu", "login": coleta.DONO, "repositories": pagina([repositorio(1)])}}), \
             patch("coleta.api", return_value=[[{"node_id": "1", "private": False}]]):
            with self.assertRaises(ValueError):
                coleta.inventario()

    def test_erro_parcial_ou_acesso_incompleto(self):
        with patch("coleta.api", return_value={"data": {}, "errors": [{"type": "FORBIDDEN"}]}):
            with self.assertRaises(ValueError):
                coleta.graphql("consulta")
        with patch("coleta.graphql", return_value={"viewer": {
                "id": "eu", "login": coleta.DONO, "repositories": pagina([repositorio(1, True)])}}), \
             patch("coleta.api", return_value=[[]]):
            with self.assertRaises(ValueError):
                coleta.inventario()


if __name__ == "__main__":
    unittest.main()
