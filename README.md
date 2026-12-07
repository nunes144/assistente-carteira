# Assistente de Carteira de Investimentos

Ferramenta em Python que monta e compara três carteiras de ações da B3:

- **menor risco** (mínima variância): a menor oscilação possível;
- **maior retorno**: o maior retorno esperado, respeitando um peso máximo por ação;
- **melhor risco/retorno** (máximo Sharpe): o maior retorno acima do CDI por unidade de risco.

As três são pontos da mesma curva, a **fronteira eficiente**. O projeto mostra as três, testa como
teriam se saído no passado (backtest fora da amostra) e deixa a escolha para o analista.

**Painel publicado:** https://nunes144.github.io/assistente-carteira/web/

> Projeto de estudo. Nada aqui é recomendação de investimento.

## Como o projeto é dividido

| Parte | Linguagem | O que faz |
|---|---|---|
| Motor (`src/`) | Python | baixa e confere os dados, calcula as carteiras, a fronteira e o backtest, e grava os resultados em JSON |
| Painel (`web/`) | JavaScript | página interativa que mostra as carteiras, o Black-Litterman, o backtest e o radar de notícias |

Cada linguagem faz o que faz melhor: Python, as contas (com as bibliotecas que o mercado usa); JavaScript,
a interface. As duas partes só conversam por arquivos de dados (os JSON de `outputs/`, reunidos em
`web/dados.js`), então cada uma pode ser testada sozinha.

## Regras do projeto

1. **A IA sugere, o código confere, o analista decide.** Os pesos vêm da otimização; as opiniões sobre
   cada ação vêm do analista, com evidências; a IA só lê notícias e aponta o que pode ter mudado.
2. **Só fonte oficial vira número.** Preços da B3, conferidos com uma segunda fonte.
3. **O backtest não pode olhar o futuro.** Em cada data, só se usam dados disponíveis até aquela data.

## Planejamento

| Fase | Conteúdo | Situação |
|---|---|---|
| 0 | Escopo: ações, período e regras (`config/escopo.json`) | feita |
| 1 | Dados: preços da B3 ajustados por proventos, retornos, CDI e Ibovespa | feita |
| 2 | Fronteira eficiente e as três carteiras | feita |
| 3 | Risco mais robusto (covariância de Ledoit-Wolf) | feita |
| 4 | Backtest das três carteiras contra o Ibovespa e os pesos iguais | feita |
| 5 | Black-Litterman: retornos esperados com as visões do analista | feita |
| 6 | Radar de notícias por ação, com triagem por IA conferida pelo código | feita |
| 7 | Painel da carteira (página em JavaScript), publicado no GitHub Pages | feita |

## Escopo (Fase 0)

12 ações grandes, de 11 setores diferentes, negociadas desde antes de 2014; período de 2014 a
novembro de 2026; sem venda a descoberto; no máximo 20% por ação; rebalanceamento mensal; risco estimado
com os últimos 252 dias úteis (um ano); custo de 0,1% por operação; comparação com o Ibovespa e com a
carteira de pesos iguais. Detalhes e justificativas em `config/escopo.json`.

**Limitação conhecida:** as ações foram escolhidas entre as grandes de hoje. Como elas sobreviveram e
cresceram, o backtest tende a parecer melhor do que seria na época (viés de sobrevivência).

## Dados (Fase 1)

```powershell
python src/baixar_dados.py        # preços e proventos (Yahoo), Ibovespa e CDI (Banco Central)
python src/conferir_b3.py         # compara o Yahoo com os arquivos oficiais da B3 (amostra de anos)
python src/investigar_b3.py 2015  # investiga os dias que não batem
python src/montar_precos.py       # monta os preços ajustados a partir da B3 (todos os anos)
python src/calcular_retornos.py   # retornos diários e retrato de cada ativo
```

| Dado | Fonte |
|---|---|
| Preço de fechamento e dias de pregão | **B3**, arquivos oficiais de cotações históricas (COTAHIST) |
| Ajuste por dividendos e desdobramentos | Yahoo Finance, conferido: o fator só muda em datas de provento |
| CDI | **Banco Central** (série 12) |
| Ibovespa | Yahoo Finance (conferido em datas de notícia, ex.: −13,88% em 26/10/2026) |

**Por que os preços vêm da B3 e não do Yahoo.** Comparando dia a dia, o fechamento do Yahoo bate com o
oficial em 99% a 100% dos dias de 2016 em diante, mas só em 96% (2014) e 91% (2015): nesses anos, o
Yahoo às vezes traz outro preço do dia (médio, mínimo ou máximo) no lugar do fechamento. Como o backtest
começa em 2015, os preços passaram a ser montados a partir da B3, usando do Yahoo só o ajuste por
dividendos. Os dias com variação acima de 25% foram conferidos: todos são eventos reais (março de 2020,
pandemia; 26/10/2026, dia seguinte ao 2º turno das eleições).

**Primeiro retrato (2014 a nov/2026):** o Ibovespa rendeu 10,5% ao ano com volatilidade de 23,6%, quase o
mesmo que o CDI (10,2% ao ano, praticamente sem risco). As ações sozinhas oscilam de 26% a 46% ao ano, e a
correlação média entre elas é 0,35: combiná-las reduz o risco, mas não o elimina. Essas estatísticas usam
o período inteiro e servem só como retrato; as carteiras do backtest usam apenas o passado de cada data.

## Carteiras e backtest (Fases 2 a 4)

```powershell
python src/fronteira.py           # fronteira eficiente e as três carteiras de hoje (último ano de dados)
python src/estabilidade.py        # covariância amostral x Ledoit-Wolf, mês a mês
python src/backtest.py            # backtest mensal desde 2015, só com o passado, com custos
```

**Notação.** w = pesos; mu = retorno esperado de cada ação (média do último ano x 252); S = matriz de
covariância (x 252); rf = CDI. Retorno da carteira = w . mu; volatilidade = raiz(w . S . w);
Sharpe = (retorno − rf) / volatilidade. Pesos entre 0% e 20%, somando 100%. Sem os limites, a carteira de
menor risco confere com a fórmula fechada w = S⁻¹1 / (1ᵀS⁻¹1).

**Fase 3.** Com 12 ações e um ano de dados, a covariância amostral já é estável e bem calibrada (volatilidade
prevista de 17,3% contra 17,0% realizada no mês seguinte); o Ledoit-Wolf encolheu pouco (d médio de 0,07) e
foi adotado como padrão por ser um pouco mais estável. A instabilidade das carteiras vem do retorno esperado
(mu): a de melhor risco/retorno troca cerca de 15% da carteira por mês, contra 5% da de menor risco.

**Fase 4: backtest de fev/2015 a nov/2026** (rebalanceamento mensal, custo de 0,1% por operação, teste
automático de que nenhum peso usa dados do futuro):

| Carteira | Retorno a.a. | Volatilidade | Sharpe | Pior queda | Giro a.a. |
|---|---|---|---|---|---|
| Menor risco | 15,2% | 19,4% | 0,33 | −38,8% | 77% |
| Maior retorno | 25,3% | 24,6% | 0,65 | −40,7% | 196% |
| Melhor risco/retorno | 19,5% | 22,4% | 0,47 | −40,5% | 194% |
| Pesos iguais | 21,5% | 23,5% | 0,53 | −43,5% | 40% |
| Ibovespa | 12,2% | 23,5% | 0,19 | −46,8% | — |
| CDI | 10,2% | 0,3% | — | 0,0% | — |

**O que o backtest ensina.**
- A carteira de melhor risco/retorno tinha Sharpe de 1,16 no papel (Fase 2, mesmos dados para escolher e
  medir) e entregou 0,47 fora da amostra, abaixo dos pesos iguais (0,53). Otimizar com retornos passados
  promete mais do que entrega.
- A de maior retorno foi a melhor: na prática, compra as ações que mais subiram no último ano ("momento"),
  um efeito conhecido. Mas é concentrada, gira quase 200% ao ano e paga 4,6% de custos.
- A de menor risco cumpriu o que promete: menor volatilidade e menor queda; em outubro de 2026 caiu 2,9%,
  contra 10,4% dos pesos iguais. Em março de 2020, porém, tudo caiu junto (cerca de −27% a −30%).
- Todas as carteiras bateram o Ibovespa, inclusive a de pesos iguais. Isso vem principalmente do viés de
  sobrevivência (ações escolhidas com o conhecimento de hoje); a comparação justa é contra os pesos iguais.
- Com 11,6 anos de dados, o erro de estimativa do Sharpe é de cerca de 0,3: as diferenças entre as
  carteiras não são estatisticamente significativas.

## Black-Litterman (Fase 5)

```powershell
python src/black_litterman.py     # carteira de hoje com o equilíbrio e as visões de config/visoes.json
python src/backtest_bl.py         # backtest com Black-Litterman e uma visão sistemática de momento
```

**A ideia.** Em vez da média do último ano, o retorno esperado parte de um equilíbrio: os retornos que fariam
a carteira de referência (pesos iguais) ser a melhor possível, pi = delta x S x w_ref. A aversão ao risco
(delta) é calibrada para que a referência renda 7,3% ao ano acima do CDI (prêmio de risco de 4,20% mais
risco-país de 3,10%, os mesmos dados de mercado do valuation da Embraer no projeto
[leitor-resultados](https://github.com/nunes144/leitor-resultados)). Sobre o equilíbrio entram as visões do
analista, cada uma com uma confiança; a fórmula de Black-Litterman combina os dois.

**A visão sobre a Embraer.** O valuation do primeiro projeto concluiu que o preço estava 16% acima do valor
esperado ("neutro, com viés negativo"). Ela virou uma visão de −8 pontos por ano em relação ao equilíbrio,
com confiança de 30%: o retorno esperado da Embraer cai de 3,0% para 0,6% acima do CDI e o peso dela na
carteira de melhor risco/retorno vai a zero (as outras ações ficam entre 8,7% e 9,6%). Na Fase 2, a média
do último ano mandava pôr o máximo (20%) em Embraer; agora a carteira reflete a análise do analista.

**Backtest (as visões de hoje não existiam no passado, então o teste usa uma visão de momento, calculada em
cada mês só com o passado; parâmetros fixados antes de rodar):**

| Carteira | Sharpe | Giro a.a. | Ações (média) |
|---|---|---|---|
| Melhor risco/retorno com a média histórica (Fase 4) | 0,47 | 194% | 6,3 |
| Pesos iguais | 0,53 | 40% | 12,0 |
| **Black-Litterman + momento** | **0,56** | **76%** | **11,9** |
| Maior retorno (Fase 4) | 0,65 | 196% | 5,0 |

**Conclusão.** O Black-Litterman resolve o problema da carteira de melhor risco/retorno: com o mesmo objetivo,
o Sharpe sobe de 0,47 para 0,56, o giro cai de 194% para 76% ao ano e a carteira passa de 6 para 12 ações.
Contra os pesos iguais, porém, o ganho é pequeno e está dentro da margem de erro; intensificar a visão de
momento (sensibilidade) não melhorou o resultado. Neste universo de 12 ações, nada bateu os pesos iguais de
forma convincente: o valor do Black-Litterman está em incorporar com disciplina as visões do analista sem
abrir mão da diversificação.

## Radar de notícias (Fase 6)

```powershell
python src/coletar_noticias.py    # títulos do Google News dos últimos 14 dias, por ação (config/radar.json)
$s = Read-Host "Cole sua chave" -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", $s).Password
python src/triagem_noticias.py    # a IA classifica, o código confere e monta os alertas
```

A chave da API fica só na sessão do terminal: não aparece na tela, não fica no código e não vai para o Git.

**Como funciona.**
1. **Coleta (sem IA).** Busca os títulos no Google News, com uma pausa entre as buscas e nova tentativa se o
   site bloquear. As buscas evitam nomes ambíguos ("Localiza" também é verbo; "Gerdau" aparece em
   patrocínios esportivos).
2. **Triagem (IA).** Para cada título, o Gemini diz qual ação ele afeta, a relevância para o retorno esperado
   (alta, média, baixa ou irrelevante), o efeito (positivo, negativo ou neutro) e o trecho do título que
   justifica a classificação. Dividendos e JCP de rotina são relevância baixa: já estão no preço.
3. **Conferência (código).** A ação existe no escopo? Os valores são válidos? O trecho citado está mesmo no
   título? Classificação que não passa fica registrada, mas não entra nos alertas.
4. **Fatos, não reportagens.** Reportagens da mesma ação, no mesmo dia e com o mesmo efeito contam como um
   fato só: quando 20 sites repetem o mesmo anúncio, ele vale uma vez.
5. **Alertas relativos.** O saldo de cada ação (alta = 2 pontos, média = 1; positivo soma, negativo subtrai)
   é comparado com o das outras (z, em desvios-padrão). Ação com visão: alerta "revisar" se as notícias vão
   contra a visão (z de 1 ou mais). Ação sem visão: alerta "considerar uma visão" se ela se destaca (z de 1,5
   ou mais). A IA nunca altera visões nem pesos.

**Primeira execução (07/12/2026, 446 títulos):** 58 de relevância alta, 62 média, 154 baixa e 172
irrelevantes; 2 classificações barradas pela conferência do trecho. Alertas: Banco do Brasil e Localiza
(z = −1,7). A Embraer ficou com z = 0,5: as notícias (entregas e certificações de um lado, tarifaço dos EUA
do outro) não contrariam a visão negativa.

**Decisão do analista: nenhuma visão nova.** No Banco do Brasil, o alerta foi inflado por um único fato (o
rebaixamento pela Moody's, noticiado ao longo de 4 dias), e a ação já tinha caído no dia. Na Localiza, o tema
é real (preços de carros novos em queda aumentam a depreciação da frota) e fica em acompanhamento.

**O que a fase ensinou.**
- **Repetição não é informação.** Na primeira versão, a RD Saúde teve saldo 63 com 32 reportagens de
  relevância alta; eram 3 fatos (um JCP, um plano de expansão e uma notícia sobre concorrência).
- **O noticiário de empresas é otimista.** Com saldos brutos, 10 das 12 ações geravam alerta; comparando as
  ações entre si, sobraram 2. É a mesma lógica das visões do Black-Litterman, também relativas.
- **A IA precisa de conferência e de paciência.** A conferência do trecho barra classificações sem base no
  título; a API às vezes responde "ocupada", e o código espera e tenta de novo (10, 30 e 60 segundos).

**Limitações.** A IA lê só o título; juntar repetições só no mesmo dia não resolve histórias que duram
vários dias (caso da Moody's); o saldo usa poucas notícias e oscila bastante. O radar aponta para onde
olhar; quem lê os fatos e decide é o analista.

## Painel (Fase 7)

```powershell
python src/exportar_painel.py     # confere os resultados e junta tudo em web/dados.js
start web\index.html              # abre o painel no navegador
```

**Como as duas partes conversam.** O navegador não deixa uma página aberta do computador ler outros arquivos.
Por isso, o exportador junta os resultados de `outputs/` e as configurações em `web/dados.js`, e a página
carrega esse arquivo. Antes de gravar, o exportador confere se as conferências de cada fase deram OK, se o
teste de não olhar o futuro passou e se os pesos de cada carteira somam 100%; se algo falhar, ele não grava.

**O que o painel mostra.**
- **Carteiras de hoje:** a fronteira eficiente com as 12 ações e as três carteiras, e os pesos de cada uma.
- **Black-Litterman:** a visão do analista com a justificativa, o retorno esperado de cada ação (histórico,
  equilíbrio e com visões) e as carteiras resultantes.
- **Backtest:** quanto R$ 1 teria virado desde 2015 em cada carteira (as linhas podem ser ligadas e
  desligadas), com Sharpe, pior queda, giro e o retorno de cada ano.
- **Radar:** saldo, z e alerta de cada ação; clicando, os fatos que entraram no saldo, com os links.
- **Conferências:** o resultado de cada teste e a data de cada arquivo.

**Decisões de projeto.**
- **O JavaScript não refaz contas.** Ele só formata e desenha; assim um número do painel nunca diverge do
  número do motor.
- **Texto de fora entra como texto.** Títulos de notícias e justificativas são inseridos como texto, nunca
  como HTML, para que um título malicioso não vire código na página.
- **O painel avisa quando um resultado está velho.** Se uma configuração (`escopo.json` ou `visoes.json`) foi
  alterada depois do último cálculo, aparece um aviso com o comando que precisa ser rodado.

**Publicação.** O painel está no GitHub Pages. O `web/dados.js` é uma foto dos resultados na data em que foi
gerado (a página mostra a data de cada um). Para atualizar: rodar os scripts, o exportador e fazer um novo
commit do `web/dados.js`.