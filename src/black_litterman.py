"""Fase 5a: Black-Litterman. Um retorno esperado que parte do equilíbrio e só se afasta onde há uma visão.

O problema (Fases 2 a 4): usar a média do último ano como retorno esperado (mu) gera carteiras instáveis
e que prometem mais do que entregam. O Black-Litterman troca esse mu por outro, em dois passos:

1. Equilíbrio (o "ponto neutro"): pi = delta x S x w_ref
   Pergunta ao contrário: "que retornos fariam a carteira de referência ser a melhor possível?".
   w_ref = carteira de referência (aqui, pesos iguais: o universo é só de 12 ações, e o backtest mostrou que
   ela é difícil de bater); S = covariância; delta = aversão ao risco (quanto retorno a mais se exige por
   unidade de variância), calibrada para que a carteira de referência renda o prêmio de risco escolhido:
   delta = prêmio / variância da referência. pi é o retorno ACIMA do CDI.

2. Visões do analista (config/visoes.json): "a ação X vai render d por ano acima/abaixo do equilíbrio",
   com uma confiança c entre 0 e 1. A fórmula combina equilíbrio e visões, ponderando pela confiança:
     mu_BL = [ (tau S)^-1 + P' Omega^-1 P ]^-1 [ (tau S)^-1 pi + P' Omega^-1 Q ]
   P diz qual ação cada visão envolve; Q o retorno que a visão espera; Omega a incerteza de cada visão
   (Omega = (1/c - 1) x P tau S P': confiança 1 -> incerteza zero; confiança perto de 0 -> visão ignorada);
   tau = o quanto se desconfia do próprio equilíbrio (valor usual: 0,05).
   Uma visão sobre uma ação também mexe nas ações correlacionadas com ela, via S.

Conferências: sem visões, mu_BL = pi; sem limites de peso, a carteira de melhor risco/retorno com pi tem de
ser exatamente a carteira de referência; com visões, o retorno da ação fica entre o equilíbrio e a visão.

Lê: config/escopo.json, config/visoes.json e data/retornos.csv (último ano). Grava: outputs/black_litterman.json.
Não usa IA.

Uso:
    python src/black_litterman.py
"""
import json
import os

import numpy as np
import pandas as pd

from carteiras import estimar
from fronteira import otimizar

CONFIANCA_MAXIMA = 0.999   # confiança 1 daria incerteza zero (divisão por zero); limita perto de 1


def equilibrio(S, w_ref, premio):
    """Retornos de equilíbrio (acima do CDI): pi = delta x S x w_ref, com delta = prêmio / variância da referência.
    Assim, a carteira de referência rende exatamente o prêmio escolhido (w_ref . pi = prêmio)."""
    delta = premio / (w_ref @ S @ w_ref)
    return delta * S @ w_ref, delta


def combinar(pi, S, visoes, acoes, tau):
    """Retorno esperado de Black-Litterman (acima do CDI). Sem visões, devolve pi."""
    if not visoes:
        return pi.copy()
    n, k = len(acoes), len(visoes)
    P, Q, omega = np.zeros((k, n)), np.zeros(k), np.zeros(k)
    for i, v in enumerate(visoes):
        j = acoes.index(v["acao"])
        P[i, j] = 1.0
        Q[i] = pi[j] + v["diferenca_vs_equilibrio"]
        c = min(max(v["confianca"], 1e-6), CONFIANCA_MAXIMA)
        omega[i] = (1 / c - 1) * (P[i] @ (tau * S) @ P[i])
    tS_inv = np.linalg.inv(tau * S)
    Om_inv = np.diag(1 / omega)
    return np.linalg.solve(tS_inv + P.T @ Om_inv @ P, tS_inv @ pi + P.T @ Om_inv @ Q)


def max_sharpe(mu_excesso, S, n, limites):
    """Carteira de melhor risco/retorno para um retorno esperado acima do CDI."""
    rng = np.random.default_rng(0)
    partidas = [np.full(n, 1 / n)] + [rng.dirichlet(np.ones(n)) for _ in range(5)]
    return otimizar(lambda w: -(w @ mu_excesso) / np.sqrt(w @ S @ w), n, limites, partidas=partidas)


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        escopo = json.load(arquivo)
    with open("config/visoes.json", encoding="utf-8") as arquivo:
        config_visoes = json.load(arquivo)
    regras, parametros = escopo["regras"], config_visoes["parametros"]
    acoes = [a["codigo"] for a in escopo["acoes"]]
    n, limites = len(acoes), (regras["peso_minimo"], regras["peso_maximo"])
    visoes = [v for v in config_visoes["visoes"] if v.get("ativa", True)]
    for v in visoes:
        if v["acao"] not in acoes:
            raise SystemExit(f"Visão sobre {v['acao']}, que não está no escopo.")

    retornos = pd.read_csv("data/retornos.csv", index_col=0, parse_dates=True)
    janela = retornos.iloc[-regras["janela_estimativa_dias_uteis"]:]
    mu_hist, S, rf = estimar(janela, acoes, regras.get("estimador_covariancia", "amostral"))
    if parametros["carteira_de_referencia"] != "pesos_iguais":
        raise SystemExit("Por enquanto, só a carteira de referência 'pesos_iguais' está implementada.")
    w_ref = np.full(n, 1 / n)
    pi, delta = equilibrio(S, w_ref, parametros["premio_de_risco_referencia"])
    mu_bl = combinar(pi, S, visoes, acoes, parametros["tau"])

    carteiras = {
        "Histórico (Fase 2)": max_sharpe(mu_hist - rf, S, n, limites),
        "BL sem visões": max_sharpe(pi, S, n, limites),
        "BL com visões": max_sharpe(mu_bl, S, n, limites),
    }

    # Conferências
    problemas = []
    if abs(w_ref @ pi - parametros["premio_de_risco_referencia"]) > 1e-12:
        problemas.append("a carteira de referência deveria render exatamente o prêmio escolhido")
    if np.abs(combinar(pi, S, [], acoes, parametros["tau"]) - pi).max() > 1e-12:
        problemas.append("sem visões, o retorno de BL deveria ser igual ao de equilíbrio")
    w_livre = np.linalg.solve(S, pi)
    w_livre = w_livre / w_livre.sum()
    if np.abs(w_livre - w_ref).max() > 1e-8:
        problemas.append("sem limites, a melhor risco/retorno com pi deveria ser a carteira de referência")
    for v in visoes:
        j = acoes.index(v["acao"])
        alvo = pi[j] + v["diferenca_vs_equilibrio"]
        if not (min(pi[j], alvo) - 1e-9 <= mu_bl[j] <= max(pi[j], alvo) + 1e-9):
            problemas.append(f"{v['acao']}: retorno de BL fora do intervalo entre equilíbrio e visão")

    inicio, fim = janela.index[0].date(), janela.index[-1].date()
    print(f"Janela: {inicio} a {fim} | CDI {rf:.2%} a.a. | referência: pesos iguais, prêmio "
          f"{parametros['premio_de_risco_referencia']:.1%} a.a. | delta calculado {delta:.2f} | tau {parametros['tau']}")
    print(f"Visões ativas: {len(visoes)}" + "".join(
        f"\n  {v['acao']}: {v['diferenca_vs_equilibrio']:+.1%} a.a. vs equilíbrio, confiança {v['confianca']:.0%}"
        for v in visoes))

    tabela = pd.DataFrame({"Histórico (último ano)": mu_hist - rf, "Equilíbrio (pi)": pi,
                           "Black-Litterman": mu_bl}, index=acoes)
    print("\nRetorno esperado ACIMA do CDI, por ano:")
    print((tabela * 100).round(1).to_string())

    pesos = pd.DataFrame(carteiras, index=acoes)
    print("\nCarteira de melhor risco/retorno, pesos (%), com cada retorno esperado:")
    print((pesos * 100).round(1).replace(0.0, "-").to_string())
    giro = lambda a, b: np.abs(carteiras[a] - carteiras[b]).sum() / 2
    print(f"\nDiferença entre 'BL com visões' e 'BL sem visões': {giro('BL com visões', 'BL sem visões'):.1%} "
          f"da carteira | entre 'Histórico' e 'BL sem visões': {giro('Histórico (Fase 2)', 'BL sem visões'):.1%}")
    print("Conferências: " + ("OK" if not problemas else "PROBLEMAS: " + "; ".join(problemas)))

    os.makedirs("outputs", exist_ok=True)
    saida = {"janela": {"inicio": str(inicio), "fim": str(fim)}, "rf": rf, "parametros": parametros, "delta": delta,
             "visoes": visoes,
             "retornos_esperados_acima_cdi": {c: dict(zip(acoes, tabela[c].round(4))) for c in tabela.columns},
             "carteiras": {c: dict(zip(acoes, pesos[c].round(4))) for c in pesos.columns},
             "conferencias": problemas or "OK"}
    with open("outputs/black_litterman.json", "w", encoding="utf-8") as arquivo:
        json.dump(saida, arquivo, ensure_ascii=False, indent=2, default=float)
    print("Salvo: outputs/black_litterman.json")


if __name__ == "__main__":
    main()