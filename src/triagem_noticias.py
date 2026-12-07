"""Fase 6, etapa 2: a IA classifica as notícias e o código monta os alertas de revisão das visões.

Para cada notícia nova (data/radar/noticias_novas.json), a IA (Gemini) diz:
  - qual ação da carteira ela afeta de verdade (ou nenhuma: patrocínio, evento, cotação do dia etc.);
  - a relevância para o retorno esperado da ação: alta, media, baixa ou irrelevante;
  - o efeito: positivo, negativo ou neutro;
  - o TRECHO do título que justifica a classificação, copiado exatamente.
O código confere tudo: a ação existe no escopo? os valores são válidos? o trecho está mesmo no título?
Classificação que não passa na conferência fica registrada, mas não entra nos alertas.

Alertas. Para cada ação, soma os FATOS dos últimos N dias (alta = 2 pontos, media = 1; positivo soma,
negativo subtrai). Um fato é o conjunto das reportagens da mesma ação, no mesmo dia e com o mesmo efeito:
quando 20 sites repetem o mesmo anúncio, ele conta uma vez só (com a maior relevância entre elas).
Como o noticiário de empresas é quase sempre mais positivo que negativo (comunicados, expansão, prêmios),
o saldo bruto não basta: cada ação é comparada com as outras (z = quantos desvios-padrão
o saldo dela está acima ou abaixo da média das 12). É coerente com as visões do Black-Litterman, que também
são relativas ("acima ou abaixo do equilíbrio").
  - ação COM visão (config/visoes.json): se as notícias estão bem mais a favor (ou contra) do que as das
    outras ações, ao contrário do que diz a visão, alerta "revisar" (z de 1 ou mais no sentido oposto);
  - ação SEM visão: se a ação se destaca muito das outras (z de 1,5 ou mais), alerta "considerar uma visão".
A IA nunca altera as visões nem os pesos: quem decide é o analista.

Lê: config/escopo.json, config/radar.json, config/visoes.json, data/radar/noticias_novas.json.
Grava: data/radar/classificadas.json (histórico) e outputs/radar.md e outputs/radar.json (para o painel).

Uso (com a chave da API só na sessão, sem aparecer na tela):
    $s = Read-Host "Cole sua chave" -AsSecureString
    $env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", $s).Password
    python src/triagem_noticias.py
"""
import json
import os
import time
import unicodedata
from datetime import date, timedelta

MODELO = "gemini-3.5-flash-lite"
TAMANHO_LOTE = 25
PAUSA_ENTRE_LOTES = 2
ESPERAS_SE_OCUPADO = [10, 30, 60]   # segundos entre tentativas quando a IA responde "ocupada" (503) ou limite (429)
PONTOS = {"alta": 2, "media": 1, "baixa": 0, "irrelevante": 0}
Z_REVISAR = 1.0         # ação com visão: destaque no sentido contrário à visão que pede revisão
Z_CONSIDERAR = 1.5      # ação sem visão: destaque que sugere criar uma visão
RELEVANCIAS = set(PONTOS)
EFEITOS = {"positivo", "negativo", "neutro"}
PASTA = "data/radar"

INSTRUCOES = """Você é um analista de ações brasileiras. Para cada notícia (só o título e a fonte), diga se ela
afeta o RETORNO ESPERADO de alguma das ações da carteira: {acoes}.
Responda SOMENTE com uma lista JSON, um objeto por notícia, com os campos:
  "id": o id da notícia, exatamente como recebido;
  "acao": o código da ação afetada (uma só, a principal) ou null se não afeta nenhuma;
  "relevancia": "alta" (muda lucros, risco ou valor da empresa: resultados, contratos grandes, regulação,
     rebaixamento, guidance, fusões, processos relevantes), "media" (pode influenciar, mas é incerto),
     "baixa" (pouco efeito; inclui dividendos e JCP de rotina, que já estão no preço) ou "irrelevante"
     (patrocínio, evento, nota social, cotação do dia sem motivo, notícia de outra empresa ou de nome parecido);
  "efeito": "positivo", "negativo" ou "neutro", para o retorno esperado da ação;
  "trecho": as palavras do título que justificam a classificação, COPIADAS EXATAMENTE do título;
  "motivo": uma frase curta em português.
Não invente fatos além do título. Na dúvida, use relevância menor."""


def normalizar(texto):
    texto = unicodedata.normalize("NFKC", str(texto)).lower()
    return " ".join(texto.replace("“", '"').replace("”", '"').replace("’", "'").split())


def chamar_ia_com_espera(lote, acoes):
    """Chama a IA; se ela estiver ocupada (503) ou no limite (429), espera e tenta de novo."""
    for tentativa, espera in enumerate([0] + ESPERAS_SE_OCUPADO):
        if espera:
            print(f"    IA ocupada; esperando {espera} s (tentativa {tentativa + 1})...")
            time.sleep(espera)
        try:
            return chamar_ia(lote, acoes)
        except Exception as erro:
            ocupada = any(codigo in str(erro) for codigo in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
            if not ocupada or tentativa == len(ESPERAS_SE_OCUPADO):
                raise


def chamar_ia(lote, acoes):
    """Envia um lote de notícias ao Gemini e devolve a lista de classificações (sem conferir)."""
    from google import genai
    from google.genai import types
    cliente = genai.Client()
    texto = json.dumps([{"id": n["id"], "titulo": n["titulo"], "fonte": n["fonte"],
                         "acoes_da_busca": n["acoes"]} for n in lote], ensure_ascii=False)
    resposta = cliente.models.generate_content(
        model=MODELO, contents=texto,
        config=types.GenerateContentConfig(system_instruction=INSTRUCOES.format(acoes=", ".join(acoes)),
                                           response_mime_type="application/json", temperature=0))
    return json.loads(resposta.text)


def conferir(item, noticia, acoes):
    """Devolve a lista de problemas da classificação (vazia = conferida)."""
    problemas = []
    if item.get("acao") is not None and item.get("acao") not in acoes:
        problemas.append(f"ação desconhecida: {item.get('acao')}")
    if item.get("relevancia") not in RELEVANCIAS:
        problemas.append(f"relevância inválida: {item.get('relevancia')}")
    if item.get("efeito") not in EFEITOS:
        problemas.append(f"efeito inválido: {item.get('efeito')}")
    trecho = normalizar(item.get("trecho") or "")
    if item.get("acao") and item.get("relevancia") in ("alta", "media"):
        if not trecho or trecho not in normalizar(noticia["titulo"]):
            problemas.append("o trecho citado não está no título")
    return problemas


def alertas(classificadas, acoes, visoes, dias):
    """Saldo de fatos por ação, comparado com as outras ações (z), e alertas de revisão."""
    limite = (date.today() - timedelta(days=dias)).isoformat()
    sinal = {"positivo": 1, "negativo": -1}
    fatos, reportagens, saldos = {}, {}, {}
    for a in acoes:
        validas = [c for c in classificadas if c["acao"] == a and c["conferida"] and c["efeito"] in sinal
                   and (c["data"] or "") >= limite and c["relevancia"] in ("alta", "media")]
        grupos = {}
        for c in validas:
            grupos.setdefault((c["data"] or "", c["efeito"]), []).append(c)
        fatos[a] = []
        for itens in grupos.values():
            itens.sort(key=lambda c: -PONTOS[c["relevancia"]])
            fatos[a].append(dict(itens[0], repeticoes=len(itens) - 1))
        reportagens[a] = len(validas)
        saldos[a] = sum(PONTOS[f["relevancia"]] * sinal[f["efeito"]] for f in fatos[a])
    valores = list(saldos.values())
    media = sum(valores) / len(valores)
    desvio = (sum((v - media) ** 2 for v in valores) / (len(valores) - 1)) ** 0.5 or 1.0
    resumo = {}
    for a in acoes:
        z = (saldos[a] - media) / desvio
        visao = visoes.get(a)
        alerta = None
        if visao is not None:
            d = visao["diferenca_vs_equilibrio"]
            if (d < 0 and z >= Z_REVISAR) or (d > 0 and z <= -Z_REVISAR):
                alerta = "REVISAR: as notícias recentes vão contra a sua visão"
        elif abs(z) >= Z_CONSIDERAR:
            alerta = f"CONSIDERAR uma visão {'positiva' if z > 0 else 'negativa'}"
        resumo[a] = {"saldo": saldos[a], "z": round(z, 2), "fatos": len(fatos[a]), "reportagens": reportagens[a],
                     "visao": None if visao is None else visao["diferenca_vs_equilibrio"], "alerta": alerta,
                     "noticias": sorted(fatos[a], key=lambda c: (-PONTOS[c["relevancia"]], c["data"] or ""))[:8]}
    return resumo, media


def main():
    with open("config/escopo.json", encoding="utf-8") as arquivo:
        acoes = [a["codigo"] for a in json.load(arquivo)["acoes"]]
    with open("config/radar.json", encoding="utf-8") as arquivo:
        config = json.load(arquivo)
    with open("config/visoes.json", encoding="utf-8") as arquivo:
        visoes = {v["acao"]: v for v in json.load(arquivo)["visoes"] if v.get("ativa", True)}
    with open(f"{PASTA}/noticias_novas.json", encoding="utf-8") as arquivo:
        novas = json.load(arquivo)
    caminho_hist = f"{PASTA}/classificadas.json"
    historico = json.load(open(caminho_hist, encoding="utf-8")) if os.path.exists(caminho_hist) else []
    ja_classificadas = {c["id"] for c in historico}
    pendentes = [n for n in novas if n["id"] not in ja_classificadas]
    print(f"Notícias a classificar: {len(pendentes)} (em lotes de {TAMANHO_LOTE}, modelo {MODELO})")

    por_id = {n["id"]: n for n in pendentes}
    for inicio in range(0, len(pendentes), TAMANHO_LOTE):
        lote = pendentes[inicio: inicio + TAMANHO_LOTE]
        try:
            respostas = chamar_ia_com_espera(lote, acoes)
        except Exception as erro:
            print(f"  lote {inicio // TAMANHO_LOTE + 1}: erro na IA ({erro}); será tentado na próxima execução")
            continue
        recebidos = set()
        for item in respostas if isinstance(respostas, list) else []:
            noticia = por_id.get(item.get("id"))
            if noticia is None or item.get("id") in recebidos:
                continue
            recebidos.add(item["id"])
            problemas = conferir(item, noticia, acoes)
            historico.append({"id": noticia["id"], "data": noticia["data"], "titulo": noticia["titulo"],
                              "fonte": noticia["fonte"], "link": noticia["link"], "acao": item.get("acao"),
                              "relevancia": item.get("relevancia"), "efeito": item.get("efeito"),
                              "trecho": item.get("trecho"), "motivo": item.get("motivo"),
                              "conferida": not problemas, "problemas": problemas})
        faltaram = len(lote) - len(recebidos)
        print(f"  lote {inicio // TAMANHO_LOTE + 1}: {len(recebidos)} classificadas"
              + (f", {faltaram} sem resposta (ficam para a próxima)" if faltaram else ""))
        time.sleep(PAUSA_ENTRE_LOTES)

    with open(caminho_hist, "w", encoding="utf-8") as arquivo:
        json.dump(historico, arquivo, ensure_ascii=False, indent=2)

    deste = [c for c in historico if c["id"] in por_id]
    contagem = {r: sum(c["relevancia"] == r for c in deste) for r in ["alta", "media", "baixa", "irrelevante"]}
    falhas = [c for c in deste if not c["conferida"]]
    print(f"\nClassificação desta execução: {contagem} | não conferidas: {len(falhas)}")
    for c in falhas[:5]:
        print(f"  ! {c['titulo'][:70]} -> {'; '.join(c['problemas'])}")

    resumo, media = alertas(historico, acoes, visoes, config["dias"])
    pendentes_restantes = len([n for n in novas if n["id"] not in {c["id"] for c in historico}])
    linhas = [f"# Radar da carteira ({date.today().isoformat()}, últimos {config['dias']} dias)", "",
              "Saldo: soma dos fatos de relevância alta (2 pontos) e média (1), positivos menos negativos. "
              "Um fato = reportagens da mesma ação, no mesmo dia e com o mesmo efeito (repetições contam uma vez). "
              f"z: quantos desvios-padrão o saldo está acima ou abaixo da média das ações ({media:.1f}). "
              "Só entram classificações conferidas (trecho encontrado no título). A IA não altera visões nem pesos.", "",
              "| Ação | Saldo | z | Fatos | Reportagens | Visão atual | Alerta |", "|---|---|---|---|---|---|---|"]
    print(f"\nSaldo médio das ações: {media:.1f}" + (f" | ATENÇÃO: {pendentes_restantes} notícias ainda sem "
          "classificação; rode de novo para completar" if pendentes_restantes else ""))
    print(f"{'Ação':<7}{'Saldo':>6}{'z':>6}{'Fatos':>7}{'Reportagens':>13}  Visão     Alerta")
    for a, r in resumo.items():
        visao = "—" if r["visao"] is None else f"{r['visao']:+.0%} a.a."
        print(f"{a:<7}{r['saldo']:>6}{r['z']:>6.1f}{r['fatos']:>7}{r['reportagens']:>13}  {visao:<9} {r['alerta'] or ''}")
        linhas.append(f"| {a} | {r['saldo']} | {r['z']:.1f} | {r['fatos']} | {r['reportagens']} | {visao} | {r['alerta'] or ''} |")
    for a, r in resumo.items():
        if not r["noticias"]:
            continue
        linhas += ["", f"## {a}" + (f" — {r['alerta']}" if r["alerta"] else ""), ""]
        linhas += [f"- **{c['relevancia']}, {c['efeito']}** ({c['data']}, {c['fonte']}): [{c['titulo']}]({c['link']}) "
                   f"— trecho conferido: \"{c['trecho']}\". {c['motivo'] or ''}"
                   + (f" (+{c['repeticoes']} reportagens do mesmo fato)" if c["repeticoes"] else "")
                   for c in r["noticias"]]

    os.makedirs("outputs", exist_ok=True)
    with open("outputs/radar.md", "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(linhas))
    with open("outputs/radar.json", "w", encoding="utf-8") as arquivo:
        json.dump({"data": date.today().isoformat(), "dias": config["dias"], "acoes": resumo}, arquivo,
                  ensure_ascii=False, indent=2)
    print("\nSalvo: outputs/radar.md (no VS Code: Ctrl+Shift+V) e outputs/radar.json")


if __name__ == "__main__":
    main()