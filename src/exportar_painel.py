"""Fase 7, etapa 1: reúne os resultados do motor (Python) em um só arquivo para o painel (JavaScript).

Um navegador não deixa uma página aberta direto do computador (endereço file://) ler outros arquivos.
Por isso, este script junta os JSON de outputs/ e as configurações em web/dados.js, na forma
    window.DADOS = {...};
e a página (web/index.html) carrega esse arquivo com uma tag <script>. Assim o painel abre com dois cliques,
sem servidor, e pode ser publicado sem o motor.

Antes de gravar, o código confere:
  - todos os arquivos existem?
  - as conferências da fronteira e do Black-Litterman deram OK?
  - o teste de "não olhar o futuro" dos dois backtests passou?
  - os pesos de cada carteira somam 100% e cobrem exatamente as ações do escopo?
  - o radar tem as mesmas ações do escopo?
Se algo falhar, mostra o problema e não grava. Se o radar estiver velho (mais dias que a janela dele),
só avisa: o painel mostra a data de cada resultado.

Lê: config/escopo.json, config/visoes.json e outputs/fronteira.json, backtest.json, backtest_bl.json,
black_litterman.json e radar.json. Grava: web/dados.js. Não usa IA.

Uso:
    python src/exportar_painel.py
"""
import json
import math
import os
from datetime import date, datetime

ENTRADAS = {
    "escopo": ("config/escopo.json", "Fase 0 (arquivo de configuração)"),
    "visoes": ("config/visoes.json", "Fase 5 (arquivo de configuração)"),
    "fronteira": ("outputs/fronteira.json", "python src/fronteira.py"),
    "black_litterman": ("outputs/black_litterman.json", "python src/black_litterman.py"),
    "backtest": ("outputs/backtest.json", "python src/backtest.py"),
    "backtest_bl": ("outputs/backtest_bl.json", "python src/backtest_bl.py"),
    "radar": ("outputs/radar.json", "python src/triagem_noticias.py"),
}
SAIDA = "web/dados.js"
TOLERANCIA_SOMA = 0.001   # os pesos vêm arredondados em 4 casas


def sem_nan(valor):
    """Troca NaN e infinito por None (null no JSON), para o JavaScript não receber números inválidos."""
    if isinstance(valor, float) and (math.isnan(valor) or math.isinf(valor)):
        return None
    if isinstance(valor, dict):
        return {k: sem_nan(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [sem_nan(v) for v in valor]
    return valor


def conferir(dados):
    """Devolve a lista de problemas (vazia = tudo certo)."""
    problemas = []
    acoes = {a["codigo"] for a in dados["escopo"]["acoes"]}
    for nome in ("fronteira", "black_litterman"):
        if dados[nome].get("conferencias") != "OK":
            problemas.append(f"{nome}: conferências com problema ({dados[nome].get('conferencias')})")
    for nome in ("backtest", "backtest_bl"):
        if dados[nome].get("teste_nao_olhar_futuro") != "OK":
            problemas.append(f"{nome}: o teste de não olhar o futuro não passou")
    carteiras = {f"fronteira / {k}": v["pesos"] for k, v in dados["fronteira"]["carteiras"].items()}
    carteiras.update({f"black_litterman / {k}": v for k, v in dados["black_litterman"]["carteiras"].items()})
    for nome, pesos in carteiras.items():
        if set(pesos) != acoes:
            problemas.append(f"{nome}: as ações não são as do escopo")
        elif abs(sum(pesos.values()) - 1) > TOLERANCIA_SOMA:
            problemas.append(f"{nome}: os pesos somam {sum(pesos.values()):.2%}")
    if set(dados["radar"]["acoes"]) != acoes:
        problemas.append("radar: as ações não são as do escopo (rode a triagem de novo)")
    return problemas


def main():
    faltando = [f"  {caminho}  ->  rode: {comando}" for caminho, comando in ENTRADAS.values()
                if not os.path.exists(caminho)]
    if faltando:
        raise SystemExit("Arquivos que faltam:\n" + "\n".join(faltando))

    dados, atualizado = {}, {}
    for nome, (caminho, _) in ENTRADAS.items():
        with open(caminho, encoding="utf-8") as arquivo:
            dados[nome] = json.load(arquivo)
        atualizado[nome] = datetime.fromtimestamp(os.path.getmtime(caminho)).strftime("%Y-%m-%d %H:%M")
        print(f"  {caminho:<30} atualizado em {atualizado[nome]}")

    problemas = conferir(dados)
    if problemas:
        raise SystemExit("\nConferência falhou; web/dados.js NÃO foi gravado:\n  " + "\n  ".join(problemas))

    idade_radar = (date.today() - date.fromisoformat(dados["radar"]["data"])).days
    if idade_radar > dados["radar"]["dias"]:
        print(f"\nAVISO: o radar tem {idade_radar} dias; rode a coleta e a triagem de novo para atualizá-lo.")

    pacote = sem_nan({**dados, "gerado_em": datetime.now().strftime("%Y-%m-%d %H:%M"), "atualizado_em": atualizado})
    os.makedirs("web", exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8") as arquivo:
        arquivo.write("// Gerado por src/exportar_painel.py. Não edite à mão: rode o script de novo.\n")
        arquivo.write("window.DADOS = " + json.dumps(pacote, ensure_ascii=False, separators=(",", ":")) + ";\n")
    tamanho = os.path.getsize(SAIDA) / 1024
    print(f"\nConferências: OK | Salvo: {SAIDA} ({tamanho:.0f} KB)")


if __name__ == "__main__":
    main()