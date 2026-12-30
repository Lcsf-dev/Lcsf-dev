"""Só grava os quatro cartões após o sucesso de toda a coleta e renderização."""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as xml

from cartoes import gerar
from coleta import coletar, exigir


def atualizar(pasta=Path("assets/analytics")):
    dados = coletar()
    dados["data"] = datetime.now(timezone.utc).strftime("%d/%m/%Y")
    cartoes = gerar(dados)
    exigir(len(cartoes) == 4)
    for svg in cartoes.values():
        xml.fromstring(svg)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, svg in cartoes.items():
        (pasta / nome).write_text(svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if not os.getenv("GH_TOKEN"):
        sys.exit("Configure o Secret ANALYTICS_TOKEN para coletar as estatísticas.")
    try:
        atualizar()
    except Exception:
        # Não exibir respostas, URLs, argumentos da CLI ou dados privados no log.
        sys.exit("Coleta ou geração incompleta. Publicação cancelada. Confira o acesso e os limites da API.")
