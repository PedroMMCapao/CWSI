# -*- coding: utf-8 -*-
"""CWSI: AI-assisted evidence collection (module of the prototype).

Commands (run in the cwsi-ia folder):
  python cwsi_ia.py pesquisar SI                 -> search: fontes/SI.json (Tavily)
  python cwsi_ia.py propor SI nemotron           -> proposal: propostas/SI__nemotron__<time>.json
  python cwsi_ia.py propor SI todos              -> the models listed in ATIVOS
  python cwsi_ia.py propor SI nemotron muse beam  -> several models of your choice
  python cwsi_ia.py propor MAC todos 3            -> the active models, 3 repetitions each
  python cwsi_ia.py comparar SI                  -> comparison: propostas/SI__comparacao.md and .json
  python cwsi_ia.py consumo                      -> accumulated cost recorded
  python cwsi_ia.py painel MAC                   -> propostas/MAC__painel.json (to import in the console)
  python cwsi_ia.py servidor                     -> opens the console at http://127.0.0.1:8765 with the AI assistant

The names of the commands, folders, functions and record fields are in Portuguese, since the console and the
records stored by the tests use them; comments and messages are in English.
The keys are read from the .env file in this folder and are NEVER printed or stored.
Uses only the Python standard library.
"""
import json, os, re, sys, time, hashlib, threading, unicodedata, urllib.request, urllib.error, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PASTA = os.path.dirname(os.path.abspath(__file__))
NEBIUS = "https://api.tokenfactory.nebius.com/v1"
TAVILY = "https://api.tavily.com/search"
PROMPT = "prompt_cwsi_v4.md"   # FROZEN on 10/11/2026 (hash ccc43f737e51). v1: pilot (Nemotron, SI); v2, v3 and v4: SI
HASH_PROMPT_CONGELADO = "ccc43f737e51"
MAX_TOKENS = 16000             # v1 and v2: 6000 (Nemotron used them all up reasoning in run v2)

# Models approved by the supervisor on 10/11/2026: only models of United States origin.
# Prices in USD per million tokens (input, output), BenchLM (benchlm.ai/hosts/nebius), page of 20/10/2026,
# read on 10/11/2026: confirm in the Nebius dashboard.
MODELOS = {
    "nemotron": ("nvidia/nemotron-3-super-120b-a12b", 0.30, 0.90),
    "gptoss":   ("openai/gpt-oss-120b", 0.15, 0.60),
    "gemma":    ("google/gemma-3-27b-it", 0.10, 0.30),
    "muse":     ("meta-models/muse-spark-open", 1.25, 4.25),   # candidate to replace Gemma (10/11/2026)
    "beam":     ("reflection/beam", 0.25, 1.00),               # candidate to replace Gemma (10/11/2026)
}
NOMES = {"nemotron": ("Nemotron 3 Super", "NVIDIA"), "gptoss": ("gpt-oss-120b", "OpenAI"),
         "gemma": ("Gemma 3 27B", "Google"), "muse": ("Muse Spark Open", "Meta"), "beam": ("Reflection Beam", "Reflection AI")}
ATIVOS = ["nemotron", "gptoss", "muse"]    # the models that "todos" runs (Gemma replaced by Muse on 10/11/2026)
TETO_USD_POR_EXECUCAO = 1.00
TETO_USD_POR_SESSAO = 3.00       # server: sum of the proposal requests since start-up (review R26)
_GASTO_SESSAO = [0.0]      # a run stops if its estimated cost would exceed the cap
TIMEOUT_SERVIDOR = 150     # s per call in server mode (review S04; the slowest run of the tests took 64 s)
_CANCELAR = threading.Event()   # Cancel button of the console: calls not yet started are not made
MAX_CARACTERES_FONTE = 15000      # text of each source sent to the model
MAX_CARACTERES_GUARDADOS = 60000  # text of each source stored in fontes/
MAX_FONTES = 12
METRICAS = ["Vo", "Ve", "Co", "PI", "BI", "ITI"]
NIVEIS = {"Vo": "LMHX", "Ve": "LMHX", "Co": "LMHX", "PI": "NLMHX", "BI": "NLMHX", "ITI": "NLMHX"}


# ------------------------------------------------------------------ utilities
def caminho(*p):
    return os.path.join(PASTA, *p)

def ler_env():
    chaves = {}
    with open(caminho(".env"), encoding="utf-8-sig") as f:
        for linha in f:
            if "=" in linha and not linha.strip().startswith("#"):
                k, v = linha.split("=", 1)
                k = k.strip()
                if k.startswith("export "):                      # review R34: accepts "export KEY=value"
                    k = k[7:].strip()
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":   # quotes around the value
                    v = v[1:-1]
                elif " #" in v:                                  # comment on the same line
                    v = v.split(" #", 1)[0].strip()
                chaves[k] = v
    return chaves

def pedido(url, chave, dados=None, timeout=300):
    corpo = json.dumps(dados).encode("utf-8") if dados is not None else None
    req = urllib.request.Request(url, data=corpo, method="POST" if dados is not None else "GET")
    req.add_header("Authorization", "Bearer " + chave)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        return e.code, (txt.replace(chave, "[key removed]") if chave else txt)[:500]
    except Exception as e:
        txt = type(e).__name__ + ": " + str(e)
        return None, (txt.replace(chave, "[key removed]") if chave else txt)[:500]

def agora():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

def normalizar(t):
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    for c in "\u2010\u2011\u2012\u2013\u2014\u2212":
        t = t.replace(c, "-")
    return re.sub(r"\s+", " ", t).strip().lower()

def casos():
    with open(caminho("casos.json"), encoding="utf-8") as f:
        return json.load(f)

def obter_caso(caso_id):
    """Cases of the thesis (casos.json) or new campaigns created in the console (casos_novos/<id>.json)."""
    c = casos()
    if caso_id in c:
        return c[caso_id]
    novo = caminho("casos_novos", caso_id + ".json")
    if re.fullmatch(r"[A-Za-z0-9_]+", caso_id or "") and os.path.exists(novo):
        with open(novo, encoding="utf-8") as f:
            return json.load(f)
    raise KeyError(caso_id)

_TRANCA = threading.Lock()

def registar_consumo(linha):
    with _TRANCA:
        with open(caminho("consumo.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------ 1. search (Tavily)
def pesquisar(caso_id, imprimir=True):
    caso = obter_caso(caso_id)
    env = ler_env()
    epoca = caso["epoca"]
    fontes, vistos, registo = [], set(), []
    for q in caso["pesquisas"]:
        dados = {"query": q, "search_depth": "basic", "max_results": 5,
                 "include_raw_content": "text", "include_published_date": True,
                 "end_date": epoca, "include_usage": True}
        st, r = pedido(TAVILY, env["TAVILY_API_KEY"], dados, timeout=120)
        ok = st == 200 and isinstance(r, dict)
        registo.append({"pesquisa": q, "estado": st, "n": len(r.get("results", [])) if ok else 0,
                        "usage": r.get("usage") if ok else None})
        if imprimir:
            print(f"[Tavily] {st} | {q[:70]}")
        if not ok:
            if imprimir:
                print("   detail:", r)
            continue
        for x in r.get("results", []):
            url = x.get("url")
            if not url or url in vistos:
                continue
            vistos.add(url)
            texto = (x.get("raw_content") or x.get("content") or "").strip()
            fontes.append({"url": url, "titulo": x.get("title"), "data_publicacao": x.get("published_date"),
                           "pesquisa": q, "score": x.get("score"),
                           "texto": texto[:MAX_CARACTERES_GUARDADOS], "caracteres_originais": len(texto)})
    fontes.sort(key=lambda f: -(f.get("score") or 0))
    fontes = fontes[:MAX_FONTES]
    for i, f in enumerate(fontes, 1):
        f["id"] = f"S{i}"
    saida = {"caso": caso_id, "epoca": epoca, "data_pesquisa": agora(), "pesquisas": registo, "fontes": fontes}
    with open(caminho("fontes", caso_id + ".json"), "w", encoding="utf-8") as f:
        json.dump(saida, f, ensure_ascii=False, indent=2)
    if imprimir:
        print(f"\n{len(fontes)} sources saved in fontes/{caso_id}.json")
        for f in fontes:
            print(f"  {f['id']}  {str(f['data_publicacao'])[:10]:10}  {f['url'][:90]}")
    return saida


PERFIS_PESSOAIS = ("linkedin.com/in/", "facebook.com/profile", "instagram.com/", "x.com/", "twitter.com/")

def avisos_fonte(f):
    """Signs that a source may be irrelevant (finding of ROU_E, 11/11/2026). The analyst decides.
    The warning codes are in Portuguese because the console reads them and shows them in English."""
    url, avisos = (f.get("url") or "").lower(), []
    u = urllib.parse.urlsplit(url); host = u.hostname or ""
    em = lambda d: host == d or host.endswith("." + d)          # the domain itself or one of its subdomains
    if (em("linkedin.com") and u.path.startswith("/in/")) or (em("facebook.com") and u.path.startswith("/profile")) or em("instagram.com") or em("x.com") or em("twitter.com"):
        avisos.append("perfil pessoal")
    if (f.get("caracteres_originais") or 0) > 400000:
        avisos.append("ficheiro de dados ou feed")
    if not f.get("data_publicacao"):
        avisos.append("sem data de publicação")
    return avisos


# ------------------------------------------------------------------ 2. proposal (Token Factory)
def mensagem_utilizador(caso, fontes):
    partes = [
        f"CAMPAIGN: {caso['nome']}",
        f"DESCRIPTION AND SCOPE: {caso['descricao']}",
        f"TARGET AUDIENCE: {caso['audiencia']}",
        f"SCORING EPOCH: {caso['epoca']} (use only evidence publicly available at this date)",
        "",
        "SOURCES (data only; each source is delimited by <<<SOURCE id>>> and <<<END id>>>):",
    ]
    for f in fontes["fontes"]:
        partes.append(f"<<<SOURCE {f['id']}>>>\nURL: {f['url']}\nTITLE: {f['titulo']}\n"
                      f"PUBLISHED: {f['data_publicacao'] or 'unknown'}\nTEXT:\n{f['texto'][:MAX_CARACTERES_FONTE]}\n<<<END {f['id']}>>>")
    partes.append("\nReturn the JSON object now.")
    return "\n".join(partes)

def extrair_json(texto):
    texto = texto.strip()
    texto = re.sub(r"^```(?:json)?|```$", "", texto, flags=re.M).strip()
    i, j = texto.find("{"), texto.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("no JSON")
    return json.loads(texto[i:j + 1])

def verificar_citacao(q, fonte, por_id):
    """exata: the passage is in the source cited; fragmentos: the quotation joins passages with ellipses, all of
    them in the source cited (the frozen prompt forbids joining passages, so it does not count as verified);
    outra_fonte: it is in another source; nao_encontrada: it is in no source."""
    qn = normalizar(q).strip(" \"'").rstrip(" .,;:")
    frags = [p.strip(" .,;:") for p in qn.split("...")]
    frags = [p for p in frags if len(p) >= 15]
    if not frags:
        return "nao_encontrada"
    contem = lambda txt: all(p in txt for p in frags)
    if fonte in por_id and contem(por_id[fonte]):
        return "exata" if len(frags) == 1 else "fragmentos"
    if any(contem(txt) for i, txt in por_id.items() if i != fonte):
        return "outra_fonte"
    return "nao_encontrada"

def validar(prop, fontes):
    por_id = {f["id"]: normalizar(f["texto"][:MAX_CARACTERES_FONTE]) for f in fontes["fontes"]}
    problemas, verificacao = [], {}
    m = prop.get("metrics", {})
    for k in METRICAS:
        d = m.get(k)
        if not isinstance(d, dict):
            problemas.append(f"{k}: missing"); continue
        lv = str(d.get("level", "")).upper()
        if len(lv) != 1 or lv not in NIVEIS[k]:
            problemas.append(f"{k}: invalid level {lv!r}")
        cit = []
        for e in d.get("evidence") or []:
            fonte = e.get("source")
            estado = verificar_citacao(e.get("quote", ""), fonte, por_id)
            if len(e.get("quote", "")) > 300:
                problemas.append(f"{k}: quotation longer than 300 characters")
            cit.append({"source": fonte, "estado": estado, "verificada": estado == "exata"})   # 12/11: only a continuous passage counts
        verificacao[k] = {"citacoes": len(cit), "verificadas": sum(c["verificada"] for c in cit), "detalhe": cit}
        if any(c["estado"] == "outra_fonte" for c in cit):
            problemas.append(f"{k}: quotation attributed to the wrong source")
        if any(c["estado"] == "fragmentos" for c in cit):
            problemas.append(f"{k}: quotation that joins passages (forbidden by the prompt; not counted as verified)")
        if lv != "X" and not cit:
            problemas.append(f"{k}: level {lv} without cited evidence")
        elif lv != "X" and not any(c["verificada"] for c in cit):
            problemas.append(f"{k}: no quotation verified in the sources")
    return problemas, verificacao

def chamar_modelo(caso_id, chave, sistema, utilizador, fontes, chave_api, imprimir=True, timeout=300):
    """One request to one model: saves propostas/<case>__<model>__<time>.json and records the consumption."""
    modelo, p_in, p_out = MODELOS[chave]
    corpo = {"model": modelo, "temperature": 0, "max_tokens": MAX_TOKENS,
             "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": utilizador}]}
    t0 = time.time()
    st, r = pedido(NEBIUS + "/chat/completions", chave_api, corpo, timeout=timeout)
    dt = time.time() - t0
    reg = {"caso": caso_id, "modelo": modelo, "chave_modelo": chave, "data": agora(), "segundos": round(dt, 1),
           "estado": st, "prompt": PROMPT,
           "hash_prompt": hashlib.sha256(sistema.encode()).hexdigest()[:12],
           "hash_fontes": hashlib.sha256(utilizador.encode()).hexdigest()[:12],
           "parametros": {"temperature": 0, "max_tokens": MAX_TOKENS}}
    if fontes.get("excluidas"):
        reg["fontes_excluidas"] = fontes["excluidas"]
    if st != 200 or not isinstance(r, dict):
        if imprimir:
            print("   FAILED:", st, r)
        reg["erro"] = r
    else:
        u = r.get("usage") or {}
        custo = (u.get("prompt_tokens") or 0) * p_in / 1e6 + (u.get("completion_tokens") or 0) * p_out / 1e6
        reg["usage"], reg["custo_usd"] = u, round(custo, 5)
        reg["modelo_devolvido"] = r.get("model")
        if r.get("model") and r.get("model") != modelo:          # review S03: model replaced by the provider
            reg["aviso_modelo"] = f"the service answered with {r.get('model')} instead of {modelo}"
        try:
            texto = r["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            texto = ""; reg["erro"] = r          # HTTP 200 without a completion: recorded as a failed run
        reg["resposta_bruta"] = texto
        try:
            prop = extrair_json(texto)
            reg["proposta"] = prop
            probs, verif = validar(prop, fontes)
            reg["problemas"], reg["verificacao_citacoes"] = probs, verif
            if imprimir:
                niveis = {k: (prop.get("metrics", {}).get(k) or {}).get("level") for k in METRICAS}
                print(f"   {dt:.0f} s | tokens {u.get('prompt_tokens')}/{u.get('completion_tokens')} | cost {custo:.4f} USD")
                print("   levels:", " ".join(f"{k}:{v}" for k, v in niveis.items()))
                print("   verified quotations:", " ".join(f"{k}:{v['verificadas']}/{v['citacoes']}" for k, v in verif.items()))
                if probs:
                    print("   problems:", "; ".join(probs))
        except Exception as e:
            reg["erro_json"] = str(e)
            if imprimir:
                print("   answer without valid JSON:", str(e))
        registar_consumo({"data": reg["data"], "caso": caso_id, "modelo": modelo,
                          "tokens_in": u.get("prompt_tokens"), "tokens_out": u.get("completion_tokens"),
                          "custo_usd": reg["custo_usd"]})
    nome = f"{caso_id}__{chave}__{reg['data']}_{os.urandom(2).hex()}.json"
    with open(caminho("propostas", nome), "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
    if imprimir:
        print("   saved in propostas/" + nome)
    return reg


def custo_estimado(chaves, sistema, utilizador):
    tok_in = (len(sistema) + len(utilizador)) / 3.0     # review S05: prudent ratio for non-Latin alphabets
    return sum(tok_in * MODELOS[c][1] / 1e6 + MAX_TOKENS * MODELOS[c][2] / 1e6 for c in chaves)


def propor(caso_id, *chaves):
    """A numeric last argument gives the number of repetitions (1 by default)."""
    repeticoes = 1
    if chaves and chaves[-1].isdigit():
        repeticoes, chaves = int(chaves[-1]), chaves[:-1]
    escolha = list(ATIVOS) if (not chaves or chaves == ("todos",)) else list(chaves)
    alvo = [c for _ in range(repeticoes) for c in escolha]
    desconhecidos = [c for c in alvo if c not in MODELOS]
    if desconhecidos:
        print("unknown models:", ", ".join(desconhecidos), "| available:", ", ".join(MODELOS)); return
    caso = obter_caso(caso_id)
    with open(caminho("fontes", caso_id + ".json"), encoding="utf-8") as f:
        fontes = json.load(f)
    with open(caminho(PROMPT), encoding="utf-8") as f:
        sistema = f.read()
    utilizador = mensagem_utilizador(caso, fontes)
    chave_api = ler_env()["NEBIUS_API_KEY"]
    tok_in_est = (len(sistema) + len(utilizador)) / 3.5
    total = 0.0
    for chave in alvo:
        est = custo_estimado([chave], sistema, utilizador)
        if total + est > TETO_USD_POR_EXECUCAO:
            print(f"STOPPED: estimated cost {total + est:.3f} USD exceeds the cap of {TETO_USD_POR_EXECUCAO} USD")
            break
        print(f"[{chave}] {MODELOS[chave][0]} | estimated input {tok_in_est:,.0f} tokens | estimated cost {est:.4f} USD")
        reg = chamar_modelo(caso_id, chave, sistema, utilizador, fontes, chave_api)
        total += reg.get("custo_usd", 0) or 0
    print(f"\nCost of this run: {total:.4f} USD")


# ------------------------------------------------------------------ 3. comparison
ORDEM = {"L": 1, "M": 2, "H": 3, "N": 0}
ROTULOS_CONC = {"todos": "all", "maioria": "majority", "nenhuma": "none"}   # labels of the agreement codes in the comparison table

def agregar(niveis):
    """Modal level of the repetitions; without a single mode (all different, or a tie such as H, H, M, M), the tied
    levels separated by '/', in order of severity (review R27b: the result does not depend on the order of the files)."""
    cont = {}
    for v in niveis:
        cont[v] = cont.get(v, 0) + 1
    n = max(cont.values())
    empatados = [v for v, c in cont.items() if c == n]
    if len(empatados) > 1:
        return "/".join(sorted(empatados, key=lambda x: (ORDEM.get(x, 9), x))), n
    return empatados[0], n


def _execucoes_atuais(caso_id, caso, fontes, h_prompt):
    """Runs made with the current prompt and the current sources. Review R27a: for the campaigns of the console, the hash
    of each run is computed only over the approved sources (the source file minus those excluded in that run).
    Where runs used different selections of sources, the selection of the most recent run is used."""
    def subconjunto(excl):
        sub = dict(fontes)
        sub["fontes"] = [f for f in fontes["fontes"] if f["id"] not in set(excl)]
        sub["excluidas"] = sorted(set(excl))
        return sub
    grupos = {}
    for nome in sorted(os.listdir(caminho("propostas"))):
        if nome.startswith(caso_id + "__") and nome.endswith(".json") and "comparacao" not in nome and "painel" not in nome:
            with open(caminho("propostas", nome), encoding="utf-8") as f:
                reg = json.load(f)
            if reg.get("hash_prompt") != h_prompt:
                continue
            excl = tuple(sorted(reg.get("fontes_excluidas") or []))
            sub = subconjunto(excl)
            if reg.get("hash_fontes") == hashlib.sha256(mensagem_utilizador(caso, sub).encode()).hexdigest()[:12]:
                grupos.setdefault(excl, []).append(reg)
    if not grupos:
        return [], subconjunto(())
    excl = max(grupos, key=lambda e: max(r.get("data", "") for r in grupos[e]))
    return grupos[excl], subconjunto(excl)


def comparar(caso_id):
    """Compares the runs made with the current prompt and the current sources of the case.
    With several repetitions per model, it uses the modal level and shows the stability (repetitions equal to the mode)."""
    caso = obter_caso(caso_id)
    with open(caminho(PROMPT), encoding="utf-8") as f:
        h_prompt = hashlib.sha256(f.read().encode()).hexdigest()[:12]
    with open(caminho("fontes", caso_id + ".json"), encoding="utf-8") as f:
        fontes = json.load(f)
    regs, fontes = _execucoes_atuais(caso_id, caso, fontes, h_prompt)
    h_fontes = hashlib.sha256(mensagem_utilizador(caso, fontes).encode()).hexdigest()[:12]
    execucoes = {}
    for reg in regs:
        execucoes.setdefault(reg["chave_modelo"], []).append(reg)
    validos = {c: [r for r in rs if "proposta" in r] for c, rs in execucoes.items()}
    falhas = {c: len(rs) - len(validos[c]) for c, rs in execucoes.items() if len(rs) > len(validos[c])}
    validos = {c: rs for c, rs in validos.items() if rs}
    if not validos:
        print("no proposals with the current prompt and sources"); return
    ref = caso.get("referencia", {})
    reps = {c: len(rs) for c, rs in validos.items()}
    linhas = ["| Metric | " + " | ".join(f"{c} ({reps[c]}x)" for c in validos) + " | Agreement | Reference (thesis) |",
              "|---|" + "---|" * len(validos) + "---|---|"]
    res, iguais, um_nivel, estaveis = {}, {c: 0 for c in validos}, {c: 0 for c in validos}, {c: 0 for c in validos}
    for k in METRICAS:
        modal, celula, todos_niveis = {}, {}, {}
        for c, rs in validos.items():
            nv = [str((r["proposta"]["metrics"].get(k) or {}).get("level", "?")).upper() for r in rs]
            m, n = agregar(nv)
            modal[c], todos_niveis[c] = m, nv
            celula[c] = m if len(nv) == 1 else f"{m} ({n}/{len(nv)})"
            estaveis[c] += n == len(nv)
        distintos = set(modal.values())
        conc = "todos" if len(distintos) == 1 else ("maioria" if len(distintos) < len(modal) else "nenhuma")
        sinal = "" if conc == "todos" else " (flagged)"
        r0 = ref.get(k, "?")
        linhas.append(f"| {k} | " + " | ".join(celula[c] for c in validos) + f" | {ROTULOS_CONC[conc]}{sinal} | {r0} |")
        for c, v in modal.items():
            iguais[c] += v == r0
            um_nivel[c] += v == r0 or (v in ORDEM and r0 in ORDEM and abs(ORDEM[v] - ORDEM[r0]) <= 1)
        res[k] = {"modal": modal, "todas_as_repeticoes": todos_niveis, "concordancia": conc, "referencia": r0}
    verif = {c: [validar(r["proposta"], fontes)[1] for r in rs] for c, rs in validos.items()}
    cit = {c: (sum(v["verificadas"] for vv in verif[c] for v in vv.values()),
               sum(v["citacoes"] for vv in verif[c] for v in vv.values())) for c in validos}
    linhas.append("| Equal to the thesis | " + " | ".join(f"{iguais[c]}/6" for c in validos) + " | | |")
    linhas.append("| Within one level of the thesis | " + " | ".join(f"{um_nivel[c]}/6" for c in validos) + " | | |")
    if any(n > 1 for n in reps.values()):
        linhas.append("| Metrics stable across repetitions | " + " | ".join(f"{estaveis[c]}/6" for c in validos) + " | | |")
    linhas.append("| Verified quotations | " + " | ".join(f"{cit[c][0]}/{cit[c][1]}" for c in validos) + " | | |")
    todas = [r for rs in execucoes.values() for r in rs]
    custo = sum(r.get("custo_usd", 0) for r in todas)
    tempo = sum(r.get("segundos", 0) for r in todas)
    txt = (f"# Comparison: {caso['nome']} (epoch {caso['epoca']})\n\n"
           f"Prompt {PROMPT} ({h_prompt}); sources {h_fontes}.\n\n" + "\n".join(linhas) +
           (f"\n\nRuns without valid JSON (excluded): " + ", ".join(f"{c} {n}x" for c, n in falhas.items()) + "." if falhas else "") +
           f"\n\nCost of the runs compared: {custo:.4f} USD; total time: {tempo:.0f} s.\n")
    res["_resumo"] = {"prompt": PROMPT, "hash_prompt": h_prompt, "hash_fontes": h_fontes, "repeticoes": reps,
                      "falhas": falhas, "iguais_a_tese": iguais, "a_um_nivel": um_nivel, "estaveis": estaveis,
                      "citacoes": {c: {"verificadas": v[0], "total": v[1]} for c, v in cit.items()},
                      "verificacao": verif}
    with open(caminho("propostas", caso_id + "__comparacao.md"), "w", encoding="utf-8") as f:
        f.write(txt)
    with open(caminho("propostas", caso_id + "__comparacao.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(txt)


# ------------------------------------------------------------------ 4. panel for the console (AI assistant)
def construir_painel(caso_id, caso, fontes, regs):
    """Summarises a set of runs in the format that the AI assistant page reads (agreement codes in Portuguese)."""
    por_modelo, falhas = {}, {}
    for r in regs:
        c = r["chave_modelo"]
        if "proposta" in r:
            por_modelo.setdefault(c, []).append(r)
        else:
            falhas[c] = falhas.get(c, 0) + 1
    metricas = {}
    for k in METRICAS:
        modelos_k = {}
        for c, rs in por_modelo.items():
            execs = []
            for r in rs:
                d = r["proposta"].get("metrics", {}).get(k) or {}
                verif = {(x["source"], i): x["estado"] for i, x in
                         enumerate((r.get("verificacao_citacoes") or {}).get(k, {}).get("detalhe", []))}
                ev = [{"source": e.get("source"), "quote": e.get("quote", ""),
                       "estado": verif.get((e.get("source"), i), "nao_verificada")}
                      for i, e in enumerate(d.get("evidence") or [])]
                lv = str(d.get("level", "?")).upper()
                if len(lv) != 1 or lv not in NIVEIS[k]:
                    lv = "?"          # invalid level: shown as "?", never proposed
                execs.append({"level": lv, "alternative": d.get("alternative"),
                              "reason": d.get("reason", ""), "confidence": d.get("confidence"), "evidence": ev})
            nv = [e["level"] for e in execs]
            m, n = agregar(nv)
            modelos_k[c] = {"niveis": nv, "modal": m, "n": n, "execucoes": execs}
        modais = [v["modal"] for v in modelos_k.values()]
        cont = {}
        for v in modais:
            cont[v] = cont.get(v, 0) + 1
        if not modais:
            prop, conc = None, "sem propostas"          # agreement codes in Portuguese: the console reads them
        elif len(modais) == 1:
            prop, conc = (modais[0] if len(modais[0]) == 1 and modais[0] in NIVEIS[k] else None), "um modelo"
        else:
            v, n = max(cont.items(), key=lambda kv: kv[1])
            conc = "todos" if n == len(modais) else ("maioria" if n >= 2 else "nenhuma")
            prop = v if n >= 2 and len(v) == 1 and v in NIVEIS[k] else None
        metricas[k] = {"por_modelo": modelos_k, "proposta": prop, "concordancia": conc}
    regs_ok = [r for rs in por_modelo.values() for r in rs]
    return {
        "formato": "cwsi-painel-ia/1",
        "caso": {"id": caso_id, "nome": caso.get("nome"), "descricao": caso.get("descricao"),
                 "audiencia": caso.get("audiencia"), "epoca": caso.get("epoca")},
        "referencia": caso.get("referencia") or None,
        "prompt": PROMPT, "hash_prompt": regs[0].get("hash_prompt") if regs else None,
        "hash_fontes": regs[0].get("hash_fontes") if regs else None,
        "fontes": [{"id": f["id"], "titulo": f.get("titulo"), "url": f.get("url"),
                    "data_publicacao": f.get("data_publicacao")} for f in fontes["fontes"]],
        "fontes_excluidas": fontes.get("excluidas", []),
        "modelos": {c: {"id": MODELOS[c][0], "nome": NOMES.get(c, (c, ""))[0], "empresa": NOMES.get(c, ("", ""))[1],
                        "execucoes": len(por_modelo.get(c, [])), "falhas": falhas.get(c, 0),
                        "devolvidos": sorted({r.get("modelo_devolvido") for r in regs if r["chave_modelo"] == c and r.get("modelo_devolvido")})}
                    for c in sorted(set(r["chave_modelo"] for r in regs), key=lambda c: (ATIVOS + list(MODELOS)).index(c))},
        "metricas": metricas,
        "custo_usd": round(sum(r.get("custo_usd", 0) or 0 for r in regs), 4),
        "segundos": round(max([r.get("segundos", 0) for r in regs] or [0]), 1),
        "data": agora(),
    }


def painel(caso_id):
    """Writes propostas/<case>__painel.json from the runs made with the current prompt and sources."""
    caso = obter_caso(caso_id)
    with open(caminho(PROMPT), encoding="utf-8") as f:
        h_prompt = hashlib.sha256(f.read().encode()).hexdigest()[:12]
    with open(caminho("fontes", caso_id + ".json"), encoding="utf-8") as f:
        fontes = json.load(f)
    regs, fontes = _execucoes_atuais(caso_id, caso, fontes, h_prompt)
    for reg in regs:
        if reg.get("proposta"):
            reg["verificacao_citacoes"] = validar(reg["proposta"], fontes)[1]      # re-checked with the current rule
    if not regs:
        print("no runs with the current prompt and sources"); return
    p = construir_painel(caso_id, caso, fontes, regs)
    with open(caminho("propostas", caso_id + "__painel.json"), "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
    print(f"propostas/{caso_id}__painel.json: {len(regs)} runs; import it in the AI assistant page of the console")


# ------------------------------------------------------------------ 5. local server of the console
CONSOLE = "cwsi-console.html"
PORTA = 8765

def _validar_campanha(d):
    erros = []
    texto = lambda v: v.strip() if isinstance(v, str) else ""          # only strings are accepted
    nome, epoca = texto(d.get("nome")), texto(d.get("epoca"))
    pesquisas = [texto(q) for q in d.get("pesquisas") if texto(q)] if isinstance(d.get("pesquisas"), list) else []
    if not nome or len(nome) > 120:
        erros.append("campaign name missing or longer than 120 characters")
    try:
        dt = datetime.strptime(epoca, "%Y-%m-%d")
        if dt.date() > datetime.now(timezone.utc).date():
            erros.append("the epoch cannot be a future date")
    except ValueError:
        erros.append("invalid epoch (YYYY-MM-DD)")
    if not 1 <= len(pesquisas) <= 3 or any(len(q) > 200 for q in pesquisas):
        erros.append("give one to three search queries of up to 200 characters each")
    caso = {"nome": nome, "descricao": str(d.get("descricao", "")).strip()[:2000] or nome,
            "audiencia": str(d.get("audiencia", "")).strip()[:300] or "not stated",
            "epoca": epoca, "pesquisas": pesquisas, "referencia": {}, "criado_no_console": agora()}
    return caso, erros


def api_estado():
    try:
        with open(caminho(PROMPT), encoding="utf-8") as f:
            sistema = f.read()
    except FileNotFoundError:
        sistema = ""
    return {"ligado": True, "prompt": PROMPT, "hash_prompt": hashlib.sha256(sistema.encode()).hexdigest()[:12],
            "congelado": hashlib.sha256(sistema.encode()).hexdigest()[:12] == HASH_PROMPT_CONGELADO,
            "caracteres_prompt": len(sistema), "max_tokens": MAX_TOKENS, "teto_usd": TETO_USD_POR_EXECUCAO,
            "max_caracteres_fonte": MAX_CARACTERES_FONTE, "teto_sessao_usd": TETO_USD_POR_SESSAO, "gasto_sessao_usd": round(_GASTO_SESSAO[0], 4),
            "modelos": [{"chave": c, "id": MODELOS[c][0], "nome": NOMES[c][0], "empresa": NOMES[c][1],
                         "preco_entrada": MODELOS[c][1], "preco_saida": MODELOS[c][2]} for c in ATIVOS]}


def api_pesquisar(d):
    caso, erros = _validar_campanha(d)
    if erros:
        return 400, {"erro": "; ".join(erros)}
    os.makedirs(caminho("casos_novos"), exist_ok=True)
    with _TRANCA:                                                        # one id per search, even in the same second
        caso_id = "N" + agora()
        while os.path.exists(caminho("casos_novos", caso_id + ".json")):
            time.sleep(1); caso_id = "N" + agora()
        with open(caminho("casos_novos", caso_id + ".json"), "w", encoding="utf-8") as f:
            json.dump(caso, f, ensure_ascii=False, indent=2)
    saida = pesquisar(caso_id, imprimir=False)
    # review R21: the text of personal profiles is neither kept on disk nor sent to the models; the link and title remain
    perfis = [f for f in saida["fontes"] if "perfil pessoal" in avisos_fonte(f)]
    if perfis:
        for f in perfis:
            f["texto"], f["texto_removido"] = "", "personal profile: text not stored"
        with open(caminho("fontes", caso_id + ".json"), "w", encoding="utf-8") as fich:
            json.dump(saida, fich, ensure_ascii=False, indent=2)
    if saida["pesquisas"] and all(p["estado"] != 200 for p in saida["pesquisas"]):
        return 502, {"erro": "every search failed (" + ", ".join("HTTP %s" % p["estado"] if p["estado"] else "no connection" for p in saida["pesquisas"]) + "); check the network and the search key"}
    fontes = [{"id": f["id"], "titulo": f.get("titulo"), "url": f.get("url"), "data_publicacao": f.get("data_publicacao"),
               "caracteres": f.get("caracteres_originais"), "excerto": (f.get("texto") or "")[:400],
               "avisos": avisos_fonte(f), "texto_removido": bool(f.get("texto_removido"))} for f in saida["fontes"]]
    return 200, {"caso_id": caso_id, "caso": caso, "pesquisas": saida["pesquisas"], "fontes": fontes}


def api_propor(d):
    caso_id = str(d.get("caso_id", ""))
    if not re.fullmatch(r"N\d{8}T\d{6}Z", caso_id):      # only campaigns created by the console; never the cases of the thesis
        return 404, {"erro": "campaign or sources not found; search first"}
    try:
        caso = obter_caso(caso_id)
        with open(caminho("fontes", caso_id + ".json"), encoding="utf-8") as f:
            todas = json.load(f)
    except (KeyError, FileNotFoundError):
        return 404, {"erro": "campaign or sources not found; search first"}
    aprovadas = {a for a in d.get("aprovadas") if isinstance(a, str)} if isinstance(d.get("aprovadas"), list) else set()
    fontes = dict(todas)
    enviar = lambda f: f["id"] in aprovadas and not f.get("texto_removido")      # R21: a profile without text is never sent
    fontes["fontes"] = [f for f in todas["fontes"] if enviar(f)]
    fontes["excluidas"] = [f["id"] for f in todas["fontes"] if not enviar(f)]
    if not fontes["fontes"]:
        return 400, {"erro": "no source ticked"}
    try:
        repeticoes = int(d.get("repeticoes", 1))
    except (TypeError, ValueError):
        repeticoes = 1
    if repeticoes not in (1, 3):
        return 400, {"erro": "repetitions: 1 or 3"}
    with open(caminho(PROMPT), encoding="utf-8") as f:
        sistema = f.read()
    if hashlib.sha256(sistema.encode()).hexdigest()[:12] != HASH_PROMPT_CONGELADO:
        return 409, {"erro": "the prompt file differs from the frozen prompt " + HASH_PROMPT_CONGELADO + "; proposals refused"}
    utilizador = mensagem_utilizador(caso, fontes)
    alvo = [c for _ in range(repeticoes) for c in ATIVOS]
    est = custo_estimado(alvo, sistema, utilizador)
    if est > TETO_USD_POR_EXECUCAO:
        return 400, {"erro": f"estimated cost {est:.2f} USD is above the cap of {TETO_USD_POR_EXECUCAO:.2f} USD per request"}
    if _GASTO_SESSAO[0] + est > TETO_USD_POR_SESSAO:
        return 400, {"erro": f"session cap reached: {_GASTO_SESSAO[0]:.2f} USD spent since the server started, cap {TETO_USD_POR_SESSAO:.2f} USD; restart the server to continue"}
    chave_api = ler_env()["NEBIUS_API_KEY"]
    _CANCELAR.clear()
    def uma(c):
        if _CANCELAR.is_set():          # cancelled in the console: calls not yet started are skipped (no cost)
            return None
        return chamar_modelo(caso_id, c, sistema, utilizador, fontes, chave_api, imprimir=False, timeout=TIMEOUT_SERVIDOR)
    with ThreadPoolExecutor(max_workers=len(ATIVOS)) as ex:
        regs = [r for r in ex.map(uma, alvo) if r is not None]
    with _TRANCA:
        _GASTO_SESSAO[0] += sum(r.get("custo_usd", 0) or 0 for r in regs)
    if not regs:
        return 409, {"erro": "cancelled before any model was called"}
    p = construir_painel(caso_id, caso, fontes, regs)
    with open(caminho("propostas", caso_id + "__painel.json"), "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
    return 200, p


def verificar_arranque():
    """Problems that would otherwise appear only in the middle of a session; shown when the server starts."""
    avisos = [f"missing file {f}" for f in (CONSOLE, PROMPT, "casos.json", ".env") if not os.path.exists(caminho(f))]
    if os.path.exists(caminho(".env")):
        env = ler_env()
        for k in ("TAVILY_API_KEY", "NEBIUS_API_KEY"):          # the value itself is never printed
            if not env.get(k):
                avisos.append(f"missing key {k} in the .env file")
            elif any(c in env[k] for c in (" ", chr(9))):
                avisos.append(f"the key {k} in the .env file has spaces inside the value")
    if os.path.exists(caminho(PROMPT)):
        with open(caminho(PROMPT), encoding="utf-8") as f:
            h = hashlib.sha256(f.read().encode()).hexdigest()[:12]
        if h != HASH_PROMPT_CONGELADO:
            avisos.append(f"the prompt ({h}) differs from the frozen prompt ({HASH_PROMPT_CONGELADO}); proposals will be refused")
    return avisos


def servidor(porta=PORTA):
    """Serves the console and the AI assistant on this computer only (127.0.0.1). The keys stay in .env."""
    from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
    hosts = {f"127.0.0.1:{porta}", f"localhost:{porta}"}

    class Pedido(BaseHTTPRequestHandler):
        def _resposta(self, codigo, corpo, tipo="application/json; charset=utf-8"):
            dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(dados)

        def _host_ok(self):
            return self.headers.get("Host", "") in hosts

        def do_GET(self):
            if not self._host_ok():
                return self._resposta(403, {"erro": "host not allowed"})
            caminho_url = self.path.split("?")[0]
            if caminho_url in ("/", "/index.html", "/" + CONSOLE):
                try:
                    with open(caminho(CONSOLE), "rb") as f:
                        return self._resposta(200, f.read(), "text/html; charset=utf-8")
                except FileNotFoundError:
                    return self._resposta(404, {"erro": CONSOLE + " is not in the cwsi-ia folder"})
            if caminho_url == "/api/estado":
                return self._resposta(200, api_estado())
            return self._resposta(404, {"erro": "not found"})

        def do_POST(self):
            # only requests from the page itself: another site cannot send the X-CWSI header without CORS permission
            if not self._host_ok() or self.headers.get("X-CWSI") != "1":
                return self._resposta(403, {"erro": "request not allowed"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0:
                return self._resposta(400, {"erro": "invalid Content-Length"})
            if n > 100000:
                return self._resposta(413, {"erro": "request too large"})
            try:
                d = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                if not isinstance(d, dict):
                    raise ValueError("the body must be a JSON object")
            except Exception:
                return self._resposta(400, {"erro": "invalid JSON"})
            try:
                if self.path == "/api/pesquisar":
                    return self._resposta(*api_pesquisar(d))
                if self.path == "/api/propor":
                    return self._resposta(*api_propor(d))
                if self.path == "/api/cancelar":
                    _CANCELAR.set()
                    return self._resposta(200, {"cancelado": True})
            except Exception as e:
                return self._resposta(500, {"erro": type(e).__name__ + ": " + str(e)[:300]})
            return self._resposta(404, {"erro": "not found"})

        def log_message(self, fmt, *args):
            print(f"[{datetime.now().strftime('%H:%M:%S')}] {self.command} {self.path.split('?')[0]}")

    for pasta in ("fontes", "propostas", "casos_novos"):
        os.makedirs(caminho(pasta), exist_ok=True)
    class Servidor(ThreadingHTTPServer):
        allow_reuse_address = os.name != "nt"     # Windows: SO_REUSEADDR would let a second server start on the same port (review S01)
    try:
        srv = Servidor(("127.0.0.1", porta), Pedido)
    except OSError:
        print(f"Port {porta} is already in use: the server is probably running in another window. Close it or use another port: python cwsi_ia.py servidor 8766")
        return
    avisos = verificar_arranque()
    for a in avisos:
        print("WARNING:", a)
    print("Start-up check: " + ("ready (keys, frozen prompt and folders present)" if not avisos else f"{len(avisos)} warning(s) above"))
    print(f"CWSI console at http://127.0.0.1:{porta}  (open it in Chrome or Edge; Ctrl+C to stop)")
    print("The keys stay in the .env file and are never sent to the page.")
    try:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{porta}")
    except Exception:
        pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nserver stopped")


def consumo():
    total, n = 0.0, 0
    if os.path.exists(caminho("consumo.jsonl")):
        with open(caminho("consumo.jsonl"), encoding="utf-8") as f:
            for l in f:
                d = json.loads(l); total += d.get("custo_usd") or 0; n += 1
    print(f"{n} calls recorded; accumulated cost {total:.4f} USD")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit()
    if a[0] == "pesquisar":
        pesquisar(a[1])
    elif a[0] == "propor":
        propor(a[1], *a[2:])
    elif a[0] == "comparar":
        comparar(a[1])
    elif a[0] == "consumo":
        consumo()
    elif a[0] == "painel":
        painel(a[1])
    elif a[0] == "servidor":
        servidor(int(a[1]) if len(a) > 1 else PORTA)
    else:
        print(__doc__)
