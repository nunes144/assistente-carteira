"""Fase 1, etapa 1: baixa os preços das ações, o Ibovespa e o CDI.

Fontes:
  - Preços e proventos: Yahoo Finance (pacote yfinance). NÃO é fonte oficial: por isso a próxima etapa
    (conferir_b3.py) compara os preços com os arquivos oficiais da B3.
  - CDI: Banco Central do Brasil, Sistema Gerenciador de Séries Temporais (série 12), fonte oficial.

Grava em data/ (que não vai para o GitHub):
  precos_fechamento.csv  preço de fechamento do dia, como foi negociado (é o que a B3 publica)
  precos_ajustados.csv   preço ajustado por dividendos e desdobramentos (é o que mede o ganho do acionista)
  proventos.csv          dividendos e desdobramentos de cada ação, por data
  ibovespa.csv           pontos do Ibovespa
  cdi.csv                taxa do CDI por dia (em fração: 0.0004 = 0,04% ao dia)

E confere: se cada ação tem dados no período inteiro, quantos dias faltam e se há variações absurdas.
Não usa IA.

Uso:
    python src/baixar_dados.py
"""
import json
import urllib.request
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

CAMINHO_ESCOPO = "config/escopo.json"
PASTA = "data"
IBOVESPA = "^BVSP"
URL_CDI = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados"
           "?formato=json&dataInicial={inicio}&dataFinal={fim}")
VARIACAO_SUSPEITA = 0.25      # alta ou queda de mais de 25% num dia merece conferência
TOLERANCIA_INICIO_DIAS = 10   # a ação tem de ter dados até 10 dias depois do início do período


def carregar_escopo():
    with open(CAMINHO_ESCOPO, encoding="utf-8") as arquivo:
        return json.load(arquivo)


def baixar_precos(codigos, inicio, fim):
    """Baixa do Yahoo os preços de fechamento, os ajustados e os proventos. Devolve 4 tabelas."""
    tickers = [c + ".SA" for c in codigos] + [IBOVESPA]
    fim_exclusivo = (date.fromisoformat(fim) + timedelta(days=1)).isoformat()
    bruto = yf.download(tickers, start=inicio, end=fim_exclusivo, auto_adjust=False,
                        actions=True, progress=False, multi_level_index=True)
    if bruto is None or bruto.empty:
        raise SystemExit("O Yahoo não devolveu dados. Confira a internet e tente de novo.")
    nomes = {t: t.replace(".SA", "") for t in tickers}
    tabela = lambda campo: bruto[campo].rename(columns=nomes)
    fechamento, ajustado = tabela("Close"), tabela("Adj Close")
    ibovespa = fechamento.pop(IBOVESPA).dropna().rename("ibovespa")
    ajustado = ajustado.drop(columns=IBOVESPA)

    proventos = []
    for campo, tipo in (("Dividends", "dividendo"), ("Stock Splits", "desdobramento")):
        if campo in bruto.columns.get_level_values(0):
            serie = tabela(campo).drop(columns=IBOVESPA, errors="ignore").stack()
            serie = serie[serie != 0]
            proventos += [{"data": d.date().isoformat(), "acao": a, "tipo": tipo, "valor": float(v)}
                          for (d, a), v in serie.items()]
    return fechamento, ajustado, ibovespa, pd.DataFrame(proventos, columns=["data", "acao", "tipo", "valor"])


def baixar_cdi(inicio, fim):
    """Baixa o CDI do Banco Central, um ano por vez (a API limita o tamanho de cada consulta)."""
    partes = []
    for ano in range(date.fromisoformat(inicio).year, date.fromisoformat(fim).year + 1):
        de = max(date.fromisoformat(inicio), date(ano, 1, 1))
        ate = min(date.fromisoformat(fim), date(ano, 12, 31))
        url = URL_CDI.format(inicio=de.strftime("%d/%m/%Y"), fim=ate.strftime("%d/%m/%Y"))
        with urllib.request.urlopen(url, timeout=30) as resposta:
            dados = json.load(resposta)
        partes += [{"data": pd.to_datetime(d["data"], dayfirst=True), "cdi": float(d["valor"]) / 100}
                   for d in dados]
    return pd.DataFrame(partes).set_index("data")["cdi"]


def conferir(fechamento, ajustado, ibovespa, cdi, inicio):
    """Mostra a cobertura de cada ação e as variações suspeitas. Devolve o número de problemas."""
    problemas = 0
    dias_bolsa = ibovespa.index
    limite_inicio = pd.Timestamp(inicio) + pd.Timedelta(days=TOLERANCIA_INICIO_DIAS)
    print(f"\nDias de pregão (pelo Ibovespa): {len(dias_bolsa)}, de {dias_bolsa[0].date()} a {dias_bolsa[-1].date()}")
    print(f"\n{'Ação':<7}{'Primeiro dia':>14}{'Último dia':>13}{'Dias sem preço':>16}{'Variações > 25%':>17}")
    for acao in fechamento.columns:
        serie = fechamento[acao].reindex(dias_bolsa)
        validos = serie.dropna()
        if validos.empty:
            print(f"{acao:<7}  SEM DADOS")
            problemas += 1
            continue
        faltando = int(serie.loc[validos.index[0]:].isna().sum())
        variacao = ajustado[acao].dropna().pct_change().abs()
        suspeitas = variacao[variacao > VARIACAO_SUSPEITA]
        aviso = ""
        if validos.index[0] > limite_inicio:
            aviso, problemas = "  <- começa tarde", problemas + 1
        if len(suspeitas):
            aviso += "  <- conferir: " + ", ".join(f"{d.date()} ({v:.0%})" for d, v in suspeitas.items())
            problemas += 1
        print(f"{acao:<7}{str(validos.index[0].date()):>14}{str(validos.index[-1].date()):>13}"
              f"{faltando:>16}{len(suspeitas):>17}{aviso}")
    sem_cdi = dias_bolsa.difference(cdi.index)
    print(f"\nCDI: {len(cdi)} dias, de {cdi.index[0].date()} a {cdi.index[-1].date()}; "
          f"dias de pregão sem CDI: {len(sem_cdi)}")
    if len(sem_cdi) > 5:
        problemas += 1
    return problemas


def main():
    escopo = carregar_escopo()
    codigos = [a["codigo"] for a in escopo["acoes"]]
    inicio, fim = escopo["periodo"]["inicio_dados"], escopo["periodo"]["fim"]

    print(f"Baixando {len(codigos)} ações e o Ibovespa (Yahoo Finance), de {inicio} a {fim}...")
    fechamento, ajustado, ibovespa, proventos = baixar_precos(codigos, inicio, fim)
    print("Baixando o CDI (Banco Central)...")
    cdi = baixar_cdi(inicio, fim)

    fechamento.to_csv(f"{PASTA}/precos_fechamento.csv", index_label="data")
    ajustado.to_csv(f"{PASTA}/precos_ajustados.csv", index_label="data")
    ibovespa.to_csv(f"{PASTA}/ibovespa.csv", index_label="data")
    proventos.to_csv(f"{PASTA}/proventos.csv", index=False)
    cdi.to_csv(f"{PASTA}/cdi.csv", index_label="data")
    print(f"Proventos encontrados: {(proventos['tipo'] == 'dividendo').sum()} dividendos, "
          f"{(proventos['tipo'] == 'desdobramento').sum()} desdobramentos")

    problemas = conferir(fechamento, ajustado, ibovespa, cdi, inicio)
    print(f"\nArquivos salvos em {PASTA}/. Pontos a conferir: {problemas}")


if __name__ == "__main__":
    main()