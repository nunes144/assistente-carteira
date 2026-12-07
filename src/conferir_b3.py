"""Fase 1, etapa 2: confere os preços do Yahoo com a fonte oficial, os arquivos de cotações da B3.

A B3 publica, para cada ano, um arquivo com todos os negócios do ano (COTAHIST), com o preço de
fechamento oficial de cada ação, SEM ajuste por proventos. O Yahoo, por sua vez, entrega o fechamento
já ajustado por desdobramentos (mas não por dividendos). Para comparar os dois, o código desfaz os
desdobramentos: preço da B3 / (produto dos desdobramentos que vieram DEPOIS daquela data).

Se os preços baterem dia a dia, temos confiança de que o Yahoo traz os preços e os desdobramentos certos.
Confere uma amostra de anos (ANOS), para não baixar arquivos demais (cada um tem dezenas de MB).
O ano de 2025 entra de propósito: é quando a Embraer trocou EMBR3 por EMBJ3.

Lê: config/escopo.json, data/precos_fechamento.csv, data/proventos.csv (rode antes baixar_dados.py).
Baixa: data/b3/COTAHIST_AAAA.ZIP (só na primeira vez). Não usa IA.

Uso:
    python src/conferir_b3.py
"""
import io
import json
import os
import urllib.request
import zipfile

import pandas as pd

ANOS = [2015, 2020, 2025]
URL_B3 = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP"
PASTA_B3 = "data/b3"
TOLERANCIA = 0.005     # diferença de até 0,5% conta como "bate"
MERCADO_A_VISTA = "010"


def baixar_arquivo(ano):
    """Baixa o arquivo anual da B3 (se ainda não estiver em data/b3) e devolve o caminho."""
    os.makedirs(PASTA_B3, exist_ok=True)
    caminho = f"{PASTA_B3}/COTAHIST_A{ano}.ZIP"
    if not os.path.exists(caminho):
        print(f"  baixando {ano} da B3 (pode levar alguns minutos)...")
        pedido = urllib.request.Request(URL_B3.format(ano=ano), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(pedido, timeout=300) as resposta, open(caminho, "wb") as arquivo:
            arquivo.write(resposta.read())
    return caminho


def ler_cotacoes(caminho, codigos):
    """Lê o arquivo da B3 (texto de colunas fixas) e devolve o fechamento oficial dos códigos pedidos.

    Posições do layout oficial (contando do 1): tipo de registro 1-2 ("01" = cotação), data 3-10,
    código 13-24, tipo de mercado 25-27 ("010" = à vista), preço de fechamento 109-121 (2 casas decimais).
    """
    linhas = []
    with zipfile.ZipFile(caminho) as pacote:
        with pacote.open(pacote.namelist()[0]) as bruto:
            for linha in io.TextIOWrapper(bruto, encoding="latin-1"):
                if linha[0:2] != "01" or linha[24:27] != MERCADO_A_VISTA:
                    continue
                codigo = linha[12:24].strip()
                if codigo in codigos:
                    linhas.append({"data": pd.Timestamp(linha[2:10]), "codigo": codigo,
                                   "fechamento": int(linha[108:121]) / 100})
    if not linhas:
        return pd.DataFrame()
    return pd.DataFrame(linhas).pivot_table(index="data", columns="codigo", values="fechamento")


def fator_desdobramentos(proventos, acao, datas):
    """Para cada data, o produto dos desdobramentos da ação que aconteceram DEPOIS dela."""
    desdobramentos = proventos[(proventos["acao"] == acao) & (proventos["tipo"] == "desdobramento")]
    fator = pd.Series(1.0, index=datas)
    for _, linha in desdobramentos.iterrows():
        fator[datas < pd.Timestamp(linha["data"])] *= linha["valor"]
    return fator


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    yahoo = pd.read_csv("data/precos_fechamento.csv", index_col=0, parse_dates=True)
    proventos = pd.read_csv("data/proventos.csv")

    # código na B3 -> código atual (inclui os antigos, como EMBR3 -> EMBJ3)
    atual = {}
    for a in escopo["acoes"]:
        atual[a["codigo"]] = a["codigo"]
        for antigo in a["codigos_antigos"]:
            atual[antigo["codigo"]] = a["codigo"]

    resultados, problemas = [], 0
    for ano in ANOS:
        print(f"\nAno {ano}:")
        try:
            b3 = ler_cotacoes(baixar_arquivo(ano), set(atual))
        except Exception as erro:
            print(f"  não consegui baixar ou ler o arquivo da B3 de {ano}: {erro}")
            problemas += 1
            continue
        b3 = b3.T.groupby(lambda codigo: atual[codigo]).sum(min_count=1).T   # junta EMBR3 e EMBJ3
        print(f"  {'Ação':<7}{'Dias comparados':>16}{'Batem':>8}{'Maior diferença':>17}  Observação")
        for acao in [a["codigo"] for a in escopo["acoes"]]:
            if acao not in b3.columns:
                print(f"  {acao:<7}  sem dados na B3 neste ano")
                problemas += 1
                continue
            oficial = b3[acao].dropna()
            comum = oficial.index.intersection(yahoo[acao].dropna().index)
            ajustado_b3 = oficial[comum] / fator_desdobramentos(proventos, acao, comum)
            diferenca = (yahoo.loc[comum, acao] / ajustado_b3 - 1).abs()
            batem = int((diferenca <= TOLERANCIA).sum())
            so_b3 = len(oficial.index.difference(comum))
            obs = []
            if batem < len(comum):
                pior = diferenca.idxmax()
                obs.append(f"pior dia {pior.date()}")
                problemas += 1
            if so_b3:
                obs.append(f"{so_b3} dias só na B3")
            print(f"  {acao:<7}{len(comum):>16}{batem:>8}{diferenca.max():>16.2%}  {'; '.join(obs)}")
            resultados.append({"ano": ano, "acao": acao, "dias": len(comum), "batem": batem,
                               "maior_diferenca": float(diferenca.max())})

    if resultados:
        tabela = pd.DataFrame(resultados)
        os.makedirs("outputs", exist_ok=True)
        tabela.to_csv("outputs/conferencia_b3.csv", index=False)
        total, certos = tabela["dias"].sum(), tabela["batem"].sum()
        print(f"\nTotal: {certos} de {total} dias batem com a B3 ({certos / total:.2%}), "
              f"tolerância de {TOLERANCIA:.1%}. Pontos a conferir: {problemas}")
        print("Tabela salva em outputs/conferencia_b3.csv")


if __name__ == "__main__":
    main()