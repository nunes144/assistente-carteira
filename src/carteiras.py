"""As três carteiras, calculadas a partir de uma janela de retornos (usado pelo backtest e pelas fases seguintes).

Recebe só a janela de dados que pode ser usada (o passado até a data da decisão) e devolve os pesos de:
menor risco, maior retorno, melhor risco/retorno e pesos iguais. A estimativa de risco segue o escopo
(estimador_covariancia: "ledoit_wolf" ou "amostral"). Não usa IA.
"""
import numpy as np
from sklearn.covariance import LedoitWolf

from fronteira import DIAS_UTEIS_ANO, otimizar

PARTIDAS_ALEATORIAS = 5
NOMES = ["menor_risco", "maior_retorno", "melhor_risco_retorno", "pesos_iguais"]


def estimar(janela, acoes, estimador):
    """mu, S e rf anualizados. S amostral ou de Ledoit-Wolf, conforme o escopo."""
    mu = janela[acoes].mean().values * DIAS_UTEIS_ANO
    if estimador == "ledoit_wolf":
        S = LedoitWolf().fit(janela[acoes].values).covariance_ * DIAS_UTEIS_ANO
    elif estimador == "amostral":
        S = janela[acoes].cov().values * DIAS_UTEIS_ANO
    else:
        raise SystemExit(f"estimador_covariancia desconhecido: {estimador}")
    rf = janela["CDI"].mean() * DIAS_UTEIS_ANO
    return mu, S, rf


def calcular(janela, acoes, regras, semente=0):
    """Pesos das quatro carteiras (dicionário nome -> vetor de pesos na ordem de 'acoes')."""
    n, limites = len(acoes), (regras["peso_minimo"], regras["peso_maximo"])
    mu, S, rf = estimar(janela, acoes, regras.get("estimador_covariancia", "amostral"))
    rng = np.random.default_rng(semente)
    partidas = [np.full(n, 1 / n)] + [rng.dirichlet(np.ones(n)) for _ in range(PARTIDAS_ALEATORIAS)]
    return {
        "menor_risco": otimizar(lambda w: w @ S @ w, n, limites),
        "maior_retorno": otimizar(lambda w: -(w @ mu), n, limites, partidas=partidas),
        "melhor_risco_retorno": otimizar(lambda w: -(w @ mu - rf) / np.sqrt(w @ S @ w), n, limites,
                                         partidas=partidas),
        "pesos_iguais": np.full(n, 1 / n),
    }