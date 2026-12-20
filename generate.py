#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Douce Envie : génération IA des « Comment la vivre ? » et des nouvelles cartes.

Usage :
  python generate.py scenes [--max N]   # écrit 2 mises en scène par carte (fr+en+de+it+es)
  python generate.py cards  [--n N]     # ajoute N nouvelles cartes, puis leurs mises en scène
Clé : variable d'environnement ANTHROPIC_API_KEY (secret GitHub). FAKE=1 = test sans API.
"""
import json, os, sys, time, random, re, urllib.request, urllib.error, datetime

MODEL = os.environ.get("MODEL", "claude-sonnet-5-5")
LANGS = ["fr", "en", "de", "it", "es"]
ROOT = os.path.dirname(os.path.abspath(__file__))
P_BASE = os.path.join(ROOT, "cards_base.json")
P_SCENES = os.path.join(ROOT, "data", "scenes.json")
P_EXTRA = os.path.join(ROOT, "data", "extra_cards.json")
BATCH = 3

SYSTEM = """Tu es l'auteur(e) de « Douce Envie », une appli de couple adulte, sensuelle et élégante.
Ton : envoûtant, suggestif, plein de sous-entendus et de sensations (lumière, peau, souffle, voix, rythme, attente).
INTERDIT : tout vocabulaire explicite ou anatomique cru, toute description d'acte sexuel, toute vulgarité.
On suggère, on ne montre jamais. Toujours dans le respect du consentement : chacun peut dire « stop » ou « doucement ».
Jamais de mineurs, de contrainte, d'alcool excessif, de danger, d'illégalité. Tutoiement ou impératif doux (« vous »).
Pas de mot « joueur ». Réponds UNIQUEMENT par du JSON valide, sans texte autour ni balises de code.
Dans les textes, n'utilise JAMAIS le guillemet droit \" : emploie « » ou des apostrophes. Pas de retour à la ligne dans une chaîne."""

DECK_TONE = {
 "douceur": "tendresse et sensualité lente (bougies, peau, massage, câlins).",
 "complices": "complicité plus audacieuse : jeu de séduction, rôles, attente, mais toujours suggéré.",
 "aventure": "surprise et nouveauté : lieu, rituel, escapade, jeu d'attente, toujours suggéré.",
 "dialogue": "PAROLE et écoute : protocole de conversation intime en étapes (questions, tour de parole, mot pour stop), pas une scène physique.",
}
BAD = re.compile(r"\b(sexe|bite|queue|chatte|vagin|p[eé]nis|sperme|baiser fort|sodom|fellation|cunni|porn)\w*", re.I)

def log(*a): print(*a, flush=True)

def call(prompt, max_tokens=16000):
    if os.environ.get("FAKE"):
        return FAKE(prompt)
    key = os.environ["ANTHROPIC_API_KEY"]
    body = json.dumps({"model": MODEL, "max_tokens": max_tokens, "system": SYSTEM,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    for attempt in range(5):
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", body, {
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                data = json.load(r)
            txt = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
            a, b = txt.find("{"), txt.rfind("}")
            try:
                return json.loads(txt[a:b + 1])
            except json.JSONDecodeError as e:
                log("  JSON invalide:", e, "| stop_reason:", data.get("stop_reason"), "| len:", len(txt))
                log("  debut:", txt[:200].replace("\n", " "))
                log("  fin:", txt[-200:].replace("\n", " "))
                raise
        except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, KeyError) as e:
            log("  retry", attempt + 1, type(e).__name__, getattr(e, "code", ""))
            time.sleep((20 if getattr(e, 'code', 0) in (429, 529) else 3) * (attempt + 1))
    raise SystemExit("API en échec après 5 essais")

def FAKE(prompt):
    if "CARTES_NOUVELLES" in prompt:
        n = int(re.search(r"N=(\d+)", prompt).group(1))
        return {"cards": [{"deck": "douceur", **{l: f"carte test {i} {l}" for l in LANGS}} for i in range(n)]}
    if "TRADUIS" in prompt:
        ids = re.findall(r'"(\d+)": \[', prompt)
        langs = re.findall(r'"(en|de|it|es)": \[\.\.\.\]', prompt)
    else:
        ids = re.findall(r"^#(\d+) ", prompt, re.M)
        langs = LANGS
    sc = lambda l: [{"title": f"Titre {l}", "mood": "ambiance", "steps": ["a", "b", "c"], "opener": "…"}] * 2
    return {"scenes": {i: {l: sc(l) for l in langs} for i in ids}}

def load(p, default):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default

def save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)

def all_cards():
    cards = {str(c["index"]): c for c in load(P_BASE, [])}
    for c in load(P_EXTRA, {"cards": []})["cards"]:
        cards[str(c["index"])] = c
    return cards

def ok_scene(s):
    if not isinstance(s, dict) or not all(k in s for k in ("title", "mood", "steps", "opener")): return False
    if not isinstance(s["steps"], list) or not 3 <= len(s["steps"]) <= 4: return False
    return not BAD.search(json.dumps(s, ensure_ascii=False))

def ok_entry(e, langs):
    return all(l in e and isinstance(e[l], list) and len(e[l]) == 2 and all(ok_scene(x) for x in e[l]) for l in langs)

def gen_scenes(batch):
    lines = "\n".join(f"#{c['index']} [{c['deck']}] {c['fr']}" for c in batch)
    tones = "\n".join(f"- {k} : {v}" for k, v in DECK_TONE.items())
    p = f"""Pour chaque carte ci-dessous, écris « Comment la vivre ? » : DEUX mises en scène différentes (ambiances contrastées).
Chaque mise en scène = {{"title": titre court et séduisant, "mood": 1-2 phrases d'ambiance (lumière, sons, odeurs),
"steps": 3 à 4 étapes courtes (préparer, dire, rythme, geste), "opener": une phrase à murmurer pour lancer}}.
Ton selon le pack :
{tones}
Cartes :
{lines}
Réponds en JSON : {{"scenes": {{"<index>": {{"fr": [scène1, scène2]}}}}}}"""
    d = call(p)["scenes"]
    out = {}
    for c in batch:
        e = d.get(str(c["index"]))
        if e and ok_entry(e, ["fr"]): out[str(c["index"])] = e
    return out

def _tr(fr_entries, langs):
    names = {"en": "anglais (en)", "de": "allemand (de)", "it": "italien (it)", "es": "espagnol (es)"}
    p = "TRADUIS en " + " et ".join(names[l] for l in langs) + ", de façon naturelle et sensuelle, " \
        "en gardant exactement la même structure (title, mood, steps, opener) et le même nombre d'étapes.\n" \
        "Texte : " + json.dumps({k: v["fr"] for k, v in fr_entries.items()}, ensure_ascii=False) + \
        "\nRéponds en JSON : {\"scenes\": {\"<index>\": {" + ", ".join(f'"{l}": [...]' for l in langs) + "}}}"
    return call(p)["scenes"]

def translate(fr_entries):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as ex:
        fa, fb = ex.submit(_tr, fr_entries, ["en", "de"]), ex.submit(_tr, fr_entries, ["it", "es"])
        a, b = fa.result(), fb.result()
    out = {}
    for k, v in fr_entries.items():
        t = {**(a.get(k) or {}), **(b.get(k) or {})}
        if t and ok_entry(t, LANGS[1:]): out[k] = {**v, **t}
    return out

def run_scenes(limit):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    cards, sc = all_cards(), load(P_SCENES, {"version": 1, "scenes": {}})
    todo = [c for k, c in sorted(cards.items(), key=lambda x: int(x[0])) if k not in sc["scenes"]][:limit]
    log(f"{len(todo)} cartes sans mise en scène")
    lock, done = threading.Lock(), [0]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]

    def work(n_b):
        n, b = n_b
        try:
            fr = gen_scenes(b)
            full = translate(fr) if fr else {}
        except Exception as e:
            log(f"  lot {n}: ECHEC {type(e).__name__}"); return
        with lock:
            sc["scenes"].update(full)
            sc["updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            save(P_SCENES, sc)
            done[0] += len(full)
            log(f"  lot {n}/{len(batches)}: {len(full)}/{len(b)} ok (total {done[0]})")

    with ThreadPoolExecutor(max_workers=int(os.environ.get("WORKERS", "8"))) as ex:
        list(ex.map(work, enumerate(batches, 1)))

def run_cards(n):
    cards = all_cards()
    ex = load(P_EXTRA, {"version": 1, "cards": []})
    sample = random.sample(list(cards.values()), min(80, len(cards)))
    sample_txt = "\n".join(f"- [{c['deck']}] {c['fr']}" for c in sample)
    tones = "\n".join(f"- {k} : {v}" for k, v in DECK_TONE.items())
    p = f"""CARTES_NOUVELLES N={n}. Invente {n} NOUVELLES cartes d'envies pour un couple adulte (une idée, une phrase courte), jamais redondantes avec la liste.
CHAQUE carte doit parler de DÉSIR et d'INTIMITÉ entre deux corps : toucher, déshabillage, peau nue, baisers, souffle, regards qui brûlent, caresses, attente, abandon, lâcher prise. Une carte doit donner envie, faire monter la température et faire rougir un peu.
INTERDIT : activités banales ou domestiques sans charge érotique (se coiffer, thé, danser pieds nus, regarder les étoiles, rendez-vous sage). Si une idée pourrait se faire entre amis ou en famille, elle est refusée.
Reste suggestif : on évoque, on ne décrit jamais l'acte ni l'anatomie crue.
Ton par pack :
{tones}
Niveau de chaleur : douceur = sensuel et tendre (massage lent, peau, baisers longs) ; complices = franchement coquin et audacieux (contrôle, rôles, yeux bandés, déshabillage, défi) ; aventure = surprise érotique (lieu inattendu, scénario, jeu d'attente) ; dialogue = dire à l'autre ce qui nous excite, nos fantasmes, nos envies précises, avec mot pour stop.
Varie les packs. Format JSON : {{"cards": [{{"deck": "...", "fr": "...", "en": "...", "de": "...", "it": "...", "es": "..."}}]}}
Exemples existants (ton à égaler ou dépasser en intensité) :
{sample_txt}"""
    new = [c for c in call(p, 6000)["cards"] if c.get("deck") in DECK_TONE and all(c.get(l) for l in LANGS)
           and not any(BAD.search(c[l]) for l in LANGS) and c["fr"] not in {x["fr"] for x in cards.values()}]
    nxt = max([1000] + [c["index"] + 1 for c in ex["cards"]])
    for c in new:
        ex["cards"].append({"index": nxt, **{k: c[k] for k in ["deck"] + LANGS}}); nxt += 1
    ex["version"] = ex.get("version", 1) + 1
    ex["updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save(P_EXTRA, ex)
    log(f"{len(new)} nouvelles cartes")

if __name__ == "__main__":
    a = sys.argv[1:]
    mode = a[0] if a else "scenes"
    num = lambda f, d: int(a[a.index(f) + 1]) if f in a else d
    if mode == "cards":
        run_cards(num("--n", 8)); run_scenes(100)
    else:
        run_scenes(num("--max", 60))
