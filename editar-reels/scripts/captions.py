"""Pasada 3 · Subtítulos: trozos de 1-3 palabras escritos a mano, con una palabra clave por frase.

  python captions.py --words trabajo/words.json --phrases trabajo/frases.txt --out trabajo/captions.json

frases.txt: una frase por línea, trozos separados con | y la palabra clave entre asteriscos.
  Este reel está | siendo editado al | *100 %* | por Claude | Opus 5.5
  No tienes que | abrir ningún | *editor* | de vídeos
Las palabras deben coincidir, en orden, con words.json (sin contar mayúsculas ni puntuación).
Reglas: cada trozo dura hasta que empieza el siguiente (máx. +0,35 s de cola) y nunca menos de 0,4 s.
Blindaje 28-10-2026 (notas H09, H13 del reel de Higgsfield) — PARA (código 3) si:
  · un trozo tiene menos de 3 letras («y», «de», «ed»): pégalo al trozo de al lado (nada de letras sueltas);
  · una pregunta o exclamación de la voz (Whisper puso ? o !) no lleva ¿? / ¡! en frases.txt, o abre sin cerrar;
  · una marca está mal escrita («Cloud Code», «School» → Claude Code, Skool…);
  · una frase no tiene palabra clave o tiene más de una (avisa).
--permitir: avisa sin parar (solo a sabiendas).
30-10-2026: avisa si words.json trae números en letras (los números van en cifras: «2026», «2,5», «17$», «*100 %*»).
08-11-2026: «¿…?» y «¡…!» AUTOMÁTICOS: si un trozo acaba en «?» o «!» y su frase no abre con «¿» / «¡», se añade al primer trozo
  de esa frase (dentro de los asteriscos si es la clave: «*¿Sabes*»). No reescribe frases.txt: lo corrige en captions.json y lo dice.
  Después sigue la comprobación de siempre: ningún subtítulo con «?» sin «¿» (ni «!» sin «¡»).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, json, re
import comun  # consola UTF-8 en Windows

ap = argparse.ArgumentParser()
ap.add_argument("--words", required=True)
ap.add_argument("--phrases", required=True)
ap.add_argument("--out", default="captions.json")
ap.add_argument("--permitir", action="store_true")
a = ap.parse_args()

D = json.load(open(a.words, encoding="utf-8"))
W = D["words"]
# 30-10 números: en los subtítulos los números van en cifras. cut.py los pasa solo en los cortes nuevos; si words.json aún trae
# alguno en letras («Dos,», «dos mil veintiséis»), avisa (no para: frases.txt tiene que coincidir con words.json tal cual).
_nums = []
comun.numeros_a_cifras(W, _nums)
if _nums:
    comun.aviso(f"words.json trae {len(_nums)} números sin pasar a cifras: " + ", ".join(f"«{x}» → «{y}» ({s:.1f} s)" for x, y, s in _nums[:6])
                + (" …" if len(_nums) > 6 else "") + ". Los números van en cifras: pon \"numeros_auto\": true en keep.json, vuelve a pasar"
                " cut.py --words-only y rehaz frases.txt con las palabras nuevas (en un proyecto con notas del panel pendientes, no).")
PHRASES = [l.strip() for l in open(a.phrases, encoding="utf-8") if l.strip() and not l.startswith("#")]
# 08-11 noche (registros de Studio: 2-4 vueltas de captions.py por edición): la puntuación pegada FUERA de los asteriscos
# («*resultados*.», «*Claude Code*,») se mete dentro sola («*resultados.*»). Es lo que pedía el error; ahora no hace falta pedirlo.
_dentro = []
def _puntuacion_dentro(ph):
    def uno(ch):
        c = ch.strip()
        m = re.fullmatch(r"\*([^*]+)\*([.,;:!?…»\"')”]+)", c)
        if m:
            _dentro.append(c)
            return f"*{m.group(1)}{m.group(2)}*"
        return c
    return " | ".join(uno(c) for c in ph.split("|"))
PHRASES = [_puntuacion_dentro(x) for x in PHRASES]
if _dentro:
    print(f"(puntuación metida dentro de los asteriscos sola: {', '.join(_dentro[:6])})")


def abrir_signos(phrase):
    """08-11-2026: pone el «¿» / «¡» que falta al principio de la frase cuando un trozo acaba en «?» / «!».
    Frase = desde el primer trozo de la línea o desde el trozo que sigue a uno que acaba en . ? ! … Devuelve (línea, cambios)."""
    chunks = [c.strip() for c in phrase.split("|")]
    inicio, cambios = 0, []
    for k, ch in enumerate(chunks):
        fin = ch.strip("*").rstrip("»\"')” ")
        for abre, cierra in (("¿", "?"), ("¡", "!")):
            if fin.endswith(cierra) and abre not in " ".join(c.strip("*") for c in chunks[inicio:k + 1]):
                c0 = chunks[inicio]
                chunks[inicio] = ("*" + abre + c0[1:]) if c0.startswith("*") else (abre + c0)
                cambios.append(f"«{c0.strip('*')}» → «{chunks[inicio].strip('*')}» (la frase acaba en «{cierra}»)")
        if re.search(r"[.?!…]$", fin):
            inicio = k + 1
    return (" | ".join(chunks) if cambios else phrase), cambios


_signos = []
for _p, _ph in enumerate(PHRASES):
    PHRASES[_p], _c = abrir_signos(_ph)
    _signos += [f"frase {_p + 1}: {x}" for x in _c]
if _signos:
    print(f"¿/¡ añadidos solos ({len(_signos)}; ponlos también en frases.txt la próxima vez):")
    for x in _signos[:12]:
        print("  · " + x)
clean = lambda s: re.sub(r"[^\wáéíóúñü%.]", "", s.lower()).strip(".")

errores, avisos = [], []
INTERROG = ("qué", "cómo", "cuándo", "dónde", "cuál", "cuáles", "quién", "quiénes", "cuánto", "cuánta", "cuántos", "cuántas", "por qué")
for p, phrase in enumerate(PHRASES):
    txt = phrase.replace("|", " ").replace("*", "")
    n_k = phrase.count("*") // 2
    if n_k != 1:
        avisos.append(f"frase {p + 1} «{txt[:50]}»: {n_k} palabras clave (la norma es una por frase)")
    for chunk in [c.strip() for c in phrase.split("|")]:
        # 29-10 (prueba rayo 2): «en tu *video» pasaba sin ser clave y obligó a renderizar otra vez (~3 min)
        if "*" in chunk and not (chunk.startswith("*") and chunk.endswith("*") and len(chunk) > 2 and chunk.count("*") == 2):
            limpio = chunk.replace("*", "").split()
            sug = (" ".join(limpio[:-1]) + " | *" + limpio[-1] + "*") if len(limpio) > 1 else "*" + "".join(limpio) + "*"
            errores.append(f"frase {p + 1}: el trozo «{chunk}» tiene asteriscos sueltos: la palabra clave va SOLA en su trozo y entre"
                           f" dos asteriscos (p. ej. «{sug}»)")
        letras = re.sub(r"[^\wáéíóúñü]", "", chunk.strip("*"))
        if len(letras) < 3 and not re.search(r"\d", letras) and not (len(letras) == 2 and letras.isupper()):   # «IA» y «8» valen
            errores.append(f"frase {p + 1}: el trozo «{chunk.strip('*')}» tiene {len(letras)} letras: pégalo al trozo de al lado (nada de letras sueltas)")
    for abre, cierra in (("¿", "?"), ("¡", "!")):
        if txt.count(abre) != txt.count(cierra):
            errores.append(f"frase {p + 1} «{txt[:50]}»: hay {txt.count(abre)} «{abre}» y {txt.count(cierra)} «{cierra}»: abre y cierra")
    if txt.lower().lstrip("¿¡ ").startswith(INTERROG) and "?" not in txt:
        avisos.append(f"frase {p + 1} «{txt[:50]}» empieza como pregunta y no lleva ¿?: ¿lo es?")
    for mal, bien in comun.marcas_mal_escritas(txt):
        errores.append(f"frase {p + 1}: «{mal}» → se escribe «{bien}»")

def _grupo(i, toks):
    """Las palabras de words.json que forman este trozo. Primero palabra a palabra (lo de siempre); si no, por letras: words.json
    puede traer marcas de dos palabras en UNA («Claude Code,» tras el arreglo de «CloudCode») y frases.txt las escribe en dos
    (08-11 noche: «No coincide «*Claude Code,*» con ['Claude Code,', 'le']» paraba 2-3 veces por edición)."""
    grp = W[i:i + len(toks)]
    if [clean(x["w"]) for x in grp] == [clean(t) for t in toks]:
        return grp
    objetivo, acc, n = "".join(clean(t) for t in toks), "", 0
    while i + n < len(W) and len(acc) < len(objetivo):
        acc += clean(W[i + n]["w"]); n += 1
    return W[i:i + n] if n and acc == objetivo else None


def _tiempos(toks, grp):
    if len(grp) == len(toks):
        return [{"w": t, "t": x["start"]} for t, x in zip(toks, grp)]
    out, k, pos = [], 0, 0   # cada trozo de texto, con el inicio de la palabra de words.json donde cae su primera letra
    fin_de = []
    for x in grp:
        pos += len(clean(x["w"])); fin_de.append(pos)
    pos = 0
    for t in toks:
        while k < len(grp) - 1 and pos >= fin_de[k]:
            k += 1
        out.append({"w": t, "t": grp[k]["start"]}); pos += len(clean(t))
    return out


caps, i = [], 0
for p, phrase in enumerate(PHRASES):
    for chunk in [c.strip() for c in phrase.split("|")]:
        key = chunk.startswith("*")
        toks = chunk.strip("*").split()
        grp = _grupo(i, toks)
        if grp is None:
            grp = W[i:i + len(toks)]
            raise SystemExit(f"No coincide «{chunk}» con las palabras {[x['w'] for x in grp]} (posición {i}). Revisa frases.txt.")
        # la voz hizo pregunta o exclamación (Whisper puso ? o !) y el subtítulo no: se pierde el ¿? (nota H13)
        for t_, x_ in zip(toks, grp):
            for s_ in ("?", "!"):
                if x_["w"].rstrip("»\"'").endswith(s_) and not t_.rstrip("*»\"'").endswith(s_):
                    errores.append(f"«{chunk.strip('*')}»: la voz dice «{x_['w']}» ({'pregunta' if s_ == '?' else 'exclamación'}) y el subtítulo no lleva {'¿?' if s_ == '?' else '¡!'}")
        caps.append({"text": chunk.strip("*"), "key": key, "phrase": p, "start": grp[0]["start"], "end": grp[-1]["end"],
                     "words": _tiempos(toks, grp)})
        i += len(grp)
if i != len(W):
    raise SystemExit(f"Sobran palabras: frases.txt cubre {i} de {len(W)}.")

for x, y in zip(caps, caps[1:]):
    x["end"] = min(y["start"], x["end"] + 0.35)
caps[-1]["end"] = min(D["duration"], caps[-1]["end"] + 0.6)
for x, y in zip(caps, caps[1:]):
    if x["end"] - x["start"] < 0.4:
        x["end"] = x["start"] + 0.4
        if y["start"] < x["end"]:
            y["start"] = x["end"]
            for w in y["words"]:
                w["t"] = max(w["t"], y["start"])
for c in caps:
    c["start"], c["end"] = round(c["start"], 3), round(c["end"], 3)
for v in avisos:
    print("⚠ " + v)
if errores and not a.permitir:
    raise comun.Bloqueo(f"Los subtítulos tienen {len(errores)} fallos (corrige frases.txt)", errores[:15])
json.dump(caps, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for p in range(len(PHRASES)):
    print(f"{p + 1:2d}. " + " · ".join(("**" + c["text"].upper() + "**") if c["key"] else c["text"] for c in caps if c["phrase"] == p))
print(f"{len(caps)} subtítulos · mínimo {min(c['end'] - c['start'] for c in caps):.2f} s → {a.out}")
