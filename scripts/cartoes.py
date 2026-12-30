"""Gera SVGs autocontidos a partir de totais agregados."""
import re
from xml.etree import ElementTree as xml

TEMAS = {
    # Fundo, borda, texto, texto secundário e destaque dos títulos do perfil.
    "claro": ("#ffffff", "#d1d9e0", "#1f2328", "#52606d", "#245B8A"),
    "escuro": ("#0d1117", "#30363d", "#f0f6fc", "#a5b1be", "#79B8FF"),
}
ICONES = {
    "grafico": "M2 14H16 M4 10V7 M9 10V2 M14 10V5",
    "codigo": "M5 4L1 9L5 14 M13 4L17 9L13 14 M11 2L7 16",
    "repositorios": "M3 14V4Q3 2 5 2H15V16H5A2 2 0 0 1 5 12H15 M6 5H11",
    "prs": "M4 6V16 M2 4a2 2 0 1 0 4 0a2 2 0 1 0 -4 0 M14 12V6Q14 4 12 4H9 M11 2L9 4L11 6 M12 14a2 2 0 1 0 4 0a2 2 0 1 0 -4 0",
    "issues": "M2 9a7 7 0 1 0 14 0a7 7 0 1 0 -14 0 M8 9a1 1 0 1 0 2 0a1 1 0 1 0 -2 0",
    "estrelas": "M9 1L11.6 6L17 7L13 11L14 16L9 13.5L4 16L5 11L1 7L6.4 6Z",
    "commits": "M1 9H5 M13 9H17 M5 9a4 4 0 1 0 8 0a4 4 0 1 0 -8 0",
}


def distribuicao(volumes, cores):
    itens = sorted(volumes.items(), key=lambda par: (-par[1], par[0]))
    if len(itens) > 8:
        itens = itens[:7] + [("Outras", sum(v for _, v in itens[7:]))]
    total = sum(volumes.values())
    if not total:
        return []
    # Distribui os centésimos restantes pelos maiores restos, sem arredondar os bytes.
    partes = [divmod(v * 10000, total) for _, v in itens]
    pontos = [q for q, _ in partes]
    ordem = sorted(range(len(itens)), key=lambda i: -partes[i][1])
    for i in ordem[:10000 - sum(pontos)]:
        pontos[i] += 1
    return [(nome, cores.get(nome, "#8294ab"), v / total, pontos[i])
            for i, (nome, v) in enumerate(itens)]


class Cartao:
    def __init__(self, tema, largura, titulo, icone, data):
        fundo, self.borda, self.cor, self.suave, self.azul = TEMAS[tema]
        self.svg = xml.Element("svg", xmlns="http://www.w3.org/2000/svg",
                               width=str(largura), height="195", role="img",
                               viewBox=f"0 0 {largura} 195", **{
                                   "font-family": "Segoe UI,Helvetica,Arial,sans-serif"})
        xml.SubElement(self.svg, "title").text = titulo
        self.descricao = xml.SubElement(self.svg, "desc")
        xml.SubElement(self.svg, "rect", x=".5", y=".5", rx="10",
                       width=str(largura - 1), height="194", fill=fundo, stroke=self.borda)
        self.icone(icone, 18, 16)
        self.texto(44, 31, titulo, 18, self.azul, "600")
        self.texto(largura - 17, 30, data, 11, self.suave, fim=True)

    def texto(self, x, y, valor, tamanho=13, cor=None, peso="400", fim=False):
        xml.SubElement(self.svg, "text", x=str(x), y=str(y), fill=cor or self.cor,
                       **{"font-size": str(tamanho), "font-weight": peso,
                          "text-anchor": "end" if fim else "start"}).text = str(valor)

    def icone(self, chave, x, y):
        xml.SubElement(self.svg, "path", transform=f"translate({x} {y})",
                       d=ICONES[chave], stroke=self.azul, fill="none",
                       **{"stroke-width": "1.6", "stroke-linecap": "round",
                          "stroke-linejoin": "round"})

    def resultado(self):
        xml.indent(self.svg)
        return xml.tostring(self.svg, encoding="unicode") + "\n"


def estatisticas(tema, dados):
    c = Cartao(tema, 450, "GitHub Stats", "grafico", dados["data"])
    totais = dados["totais"]
    esquerda = [("commits", "Commits únicos"), ("pessoais", "Minha autoria"),
                ("automaticos", "Automações"), ("demais", "Demais")]
    direita = [("repositorios", "Repositórios"), ("prs", "Pull requests"),
               ("issues", "Issues"), ("estrelas", "Estrelas")]
    c.descricao.text = ". ".join(f"{nome} {totais[k]}" for k, nome in esquerda + direita)
    xml.SubElement(c.svg, "path", d="M19 46H431 M229 60V176", stroke=c.borda)
    for coluna, linhas in enumerate((esquerda, direita)):
        for i, (chave, nome) in enumerate(linhas):
            y = 73 + 33 * i
            x = 248 if coluna else 18
            if coluna or i == 0:
                c.icone(chave, x, y - 14)
            else:
                xml.SubElement(c.svg, "path", d=f"M26 {y-11}v6h7",
                               stroke=c.suave, fill="none", **{"stroke-width": "1.4"})
            c.texto(x + 26, y, nome, 13, peso="600" if not coluna and not i else "400")
            numero = f"{totais[chave]:,}".replace(",", ".")
            c.texto(431 if coluna else 209, y, numero, 14 if len(numero) <= 8 else 11,
                    c.azul if chave == "pessoais" else c.cor, "600", True)
    return c.resultado()


def tecnologias(tema, dados):
    c = Cartao(tema, 320, "Technologies", "codigo", dados["data"])
    linhas = distribuicao(dados["volumes"], dados["cores"])
    if not linhas:
        c.texto(18, 109, "Sem código classificado pelo GitHub", 13, c.suave)
    recorte = xml.SubElement(c.svg, "clipPath", id="barra")
    xml.SubElement(recorte, "rect", x="18", y="48", width="284", height="10", rx="5")
    grupo = xml.SubElement(c.svg, "g", **{"clip-path": "url(#barra)"})
    abreviar = {"Visual Basic .NET": "VB.NET", "Visual Basic 6.0": "VB 6.0"}
    inicio, legenda = 18, []
    for i, (nome, cor, fracao, pontos) in enumerate(linhas):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", cor):
            raise ValueError("Cor inválida")
        largura = fracao * 284
        xml.SubElement(grupo, "rect", x=f"{inicio:.4f}", y="48",
                       width=f"{largura:.4f}", height="10", fill=cor)
        inicio += largura
        x, y = 18 + (i % 2) * 149, 85 + (i // 2) * 30
        xml.SubElement(c.svg, "circle", cx=str(x + 4), cy=str(y - 4), r="4.5",
                       fill=cor, stroke=c.suave, **{"stroke-width": ".5"})
        rotulo = abreviar.get(nome, nome)
        if len(rotulo) > 11:
            rotulo = rotulo[:10] + "…"
        percentual = f"{pontos // 100},{pontos % 100:02d}%"
        c.texto(x + 13, y, rotulo, 12 if len(rotulo) <= 10 else 10)
        c.texto(x + 135, y, percentual, 11.5, c.suave, "600", True)
        legenda.append(f"{nome} {percentual}")
    c.descricao.text = ", ".join(legenda)
    return c.resultado()


def gerar(dados):
    return {f"{nome}-{tema}.svg": funcao(tema, dados)
            for tema in TEMAS for nome, funcao in
            (("estatisticas", estatisticas), ("tecnologias", tecnologias))}
