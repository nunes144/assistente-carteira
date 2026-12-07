# Assistente de Carteira de Investimentos

Ferramenta em Python que monta e compara três carteiras de ações da B3:

- **menor risco** (mínima variância): a menor oscilação possível;
- **maior retorno**: o maior retorno esperado, respeitando um peso máximo por ação;
- **melhor risco/retorno** (máximo Sharpe): o maior retorno acima do CDI por unidade de risco.

As três são pontos da mesma curva, a **fronteira eficiente**. O projeto mostra as três, testa como
teriam se saído no passado (backtest fora da amostra) e deixa a escolha para o analista.

> Projeto de estudo. Nada aqui é recomendação de investimento.

## Como o projeto é dividido

| Parte | Linguagem | O que faz |
|---|---|---|
| Motor (`src/`) | Python | baixa e confere os dados, calcula as carteiras, a fronteira e o backtest, e grava os resultados em JSON |
| Painel (`web/`) | JavaScript | página interativa que lê esses JSON e mostra a fronteira, as três carteiras e o backtest |

Cada linguagem faz o que faz melhor: Python, as contas (com as bibliotecas que o mercado usa); JavaScript,
a interface. As duas partes só conversam por arquivos JSON, então cada uma pode ser testada sozinha.

## Regras do projeto

1. **A IA sugere, o código confere, o analista decide.** Os pesos vêm da otimização; as opiniões sobre
   cada ação vêm do analista, com evidências; a IA só lê notícias e aponta o que pode ter mudado.
2. **Só fonte oficial vira número.** Preços da B3, conferidos com uma segunda fonte.
3. **O backtest não pode olhar o futuro.** Em cada data, só se usam dados disponíveis até aquela data.

## Planejamento

| Fase | Conteúdo | Situação |
|---|---|---|
| 0 | Escopo: ações, período e regras (`config/escopo.json`) | feita |
| 1 | Dados: preços da B3 ajustados por proventos, retornos, CDI e Ibovespa | |
| 2 | Fronteira eficiente e as três carteiras | |
| 3 | Risco mais robusto (covariância de Ledoit-Wolf) | |
| 4 | Backtest das três carteiras contra o Ibovespa e os pesos iguais | |
| 5 | Black-Litterman: retornos esperados com as visões do analista | |
| 6 | Radar de notícias por ação | |
| 7 | Painel da carteira (página em JavaScript) | |

## Escopo (Fase 0)

12 ações grandes, de 11 setores diferentes, negociadas desde antes de 2014; período de 2014 a
novembro de 2026; sem venda a descoberto; no máximo 20% por ação; rebalanceamento mensal; risco estimado
com os últimos 252 dias úteis (um ano); custo de 0,1% por operação; comparação com o Ibovespa e com a
carteira de pesos iguais. Detalhes e justificativas em `config/escopo.json`.

**Limitação conhecida:** as ações foram escolhidas entre as grandes de hoje. Como elas sobreviveram e
cresceram, o backtest tende a parecer melhor do que seria na época (viés de sobrevivência).