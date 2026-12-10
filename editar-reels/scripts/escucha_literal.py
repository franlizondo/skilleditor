"""Escucha literal ANTES de la v1 (blindaje 28-10-2026, idea de la auditoría del 27-10 y de la skill de YouTube).

Por qué: en el reel de Higgsfield la v1, v2, v3 y v5 salieron con charla de antes de grabar, falsos inicios («Ahora es-…
ahora imagina», «Yo he hecho editor, yo he hecho…») y respiraciones, y Diego los fue encontrando por rondas. Whisper normal
los esconde (pega el primer intento a la palabra siguiente). Este script los busca TODOS antes de cortar, con tres fuentes:
  1. el texto: Whisper normal (words-raw.json) + la pasada literal (words-literal.json, transcribe.py --literal):
     frases que se repiten → se queda el ÚLTIMO intento; palabras a medias; «eh», «mmm»; frases de reinicio («otra vez»…);
  2. la energía del audio: voz que Whisper no escribió, respiraciones entre frases, palabras estiradas sobre silencios;
  3. el guion, si lo hay (trabajo/guion.txt o --guion / --primera): lo de antes de la primera frase y después de la última, fuera.
     Sin guion: la charla del principio («vale, venga… ¿se oye?») seguida de una pausa, fuera.

  python escucha_literal.py --work trabajo [--guion guion.txt | --primera "Ya puedes crear"] [--ultima "te la envío"] [--proteger 0:4.2]
  → informe + trabajo/escucha-literal.json + trabajo/keep-propuesto.json (tramos que se quedan, bordes en silencio real)

  python escucha_literal.py --work trabajo --keep trabajo/keep.json      (COMPRUEBA un keep; cut.py lo lanza solo)
  → código 0 si está limpio · código 3 si deja charla, un intento descartado, un «eh» o voz que Whisper no escribió.
    En keep.json, "literal_ok": [segundos de la toma] da por buenos esos sitios (solo si lo has ESCUCHADO).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, difflib, json, math, os, re, sys, wave
from comun import Bloqueo, aviso, lee_json, norm_txt as norm

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--work", default="trabajo")
ap.add_argument("--words", default=None, help="por defecto trabajo/words-raw.json")
ap.add_argument("--literal", default=None, help="por defecto trabajo/words-literal.json")
ap.add_argument("--audio", default=None, help="por defecto trabajo/audio16k.wav")
ap.add_argument("--guion", default=None, help="texto del guion (.txt/.md)")
ap.add_argument("--primera", default=None, help="primera frase del guion (si no hay archivo)")
ap.add_argument("--ultima", default=None, help="última frase del guion")
ap.add_argument("--proteger", action="append", default=[], help="ini:fin (s de la toma) que no se tocan (repetible)")
ap.add_argument("--keep", default=None, help="comprobar este keep.json en vez de proponer uno")
ap.add_argument("--salida", default=None, help="por defecto trabajo/keep-propuesto.json")
ap.add_argument("--pausa", type=float, default=0.3, help="pausa (s) que separa trozos de voz")
ap.add_argument("--ventana", type=float, default=16.0, help="segundos en los que se busca otro intento de la misma frase")
ap.add_argument("--sin-literal", action="store_true", help="aceptar no tener words-literal.json (NO recomendado)")
ap.add_argument("--permitir", action="store_true", help="avisa pero no para (solo si lo has ESCUCHADO)")
a = ap.parse_args()
P = lambda f: os.path.join(a.work, f)

# ------------------------------------------------------------------------------------------------ datos
RAW = (lee_json(a.words or P("words-raw.json"), {}) or {}).get("words") or []
if not RAW:
    raise Bloqueo(f"No hay palabras en {a.words or P('words-raw.json')}", ["Lanza antes transcribe.py."])
LIT = (lee_json(a.literal or P("words-literal.json"), {}) or {}).get("words") or []
if not LIT and not a.sin_literal:
    raise Bloqueo("Falta la escucha literal (trabajo/words-literal.json)", [
        "Whisper normal esconde los falsos inicios. Lánzala antes de cortar:",
        'python transcribe.py --audio trabajo/audio16k.wav --out trabajo/words-literal.json --literal --vocab "…"'])
W = [dict(w) for w in (LIT or RAW)]   # se analiza lo LITERAL (escribe los tropiezos); lo normal sirve de cobertura
KEEPJ = lee_json(a.keep, {}) if a.keep else {}
OK = [float(x) for x in (KEEPJ or {}).get("literal_ok", [])]
if not a.guion and not a.primera and os.path.isfile(P("guion.txt")):
    a.guion = P("guion.txt")
PROT = []
for x in a.proteger:
    i, _, f = x.partition(":")
    PROT.append((float(i), float(f)))
protegido = lambda t0, t1: any(t0 < f and t1 > i for i, f in PROT)

# palabras de 1-2 letras que existen (lo demás de 1-2 letras es un trozo de palabra: «ed», «c», «es-»)
VALIDAS = set("a e o u y de el la lo le se me te tu mi su en es un ya no si ni al va ve ha he yo ok ia ai tv da di fe ti os oh uy".split())
MULETILLAS = {"eh", "ehh", "ehm", "em", "emm", "mm", "mmm", "uh", "um", "ah", "aa", "eeh", "mmh", "hmm"}
META = set("vale venga grabando grabo graba empiezo empezamos empieza listo lista ok okay accion bueno espera esperad ya tres dos uno vamos "
           "corta corten otra vez repito repite perdon perdona mierda joder aver oye se oye".split())
REINICIO = [tuple(x.split()) for x in ("vuelvo a empezar", "empiezo de nuevo", "empiezo otra vez", "otra vez", "de nuevo", "me equivoque",
                                       "me he equivocado", "lo repito", "repito", "me trabe", "me he trabado", "me lie", "me he liado",
                                       "tres dos uno", "ya esta grabando", "estoy grabando", "otra toma", "corta corta")]
for w in W:
    w["n"] = norm(w["w"])
    w["cortada"] = bool(re.search(r"[-—–]$", w["w"].strip())) or (0 < len(w["n"]) <= 2 and w["n"] not in VALIDAS and w["n"] not in MULETILLAS
                                                                   and not w["n"].isdigit()
                                                                   and any(c.isalpha() for c in w["n"]))   # 08-11: «%», «$», «€» no son palabras a medias («100 %» de la toma 9)

# ------------------------------------------------------------------------------------------------ audio: energía cada 10 ms
HOP = 0.01
ruta_audio = a.audio or P("audio16k.wav")
if not os.path.isfile(ruta_audio):
    raise Bloqueo(f"No encuentro {ruta_audio}", ["prepare.py lo crea en la carpeta de trabajo."])
with wave.open(ruta_audio) as wf:
    SR, n, ch, sw = wf.getframerate(), wf.getnframes(), wf.getnchannels(), wf.getsampwidth()
    raw = wf.readframes(n)
X = (np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768) if sw == 2 else np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2 ** 31
if ch > 1:
    X = X.reshape(-1, ch).mean(axis=1)
hop, win = int(SR * HOP), int(SR * 0.03)
nfr = max(0, (len(X) - win) // hop)
idx = np.arange(nfr)[:, None] * hop + np.arange(win)[None, :]
fr = X[idx]
DB = 20 * np.log10(np.maximum(1e-6, np.sqrt((fr ** 2).mean(axis=1))))
ZCR = (np.abs(np.diff(np.sign(fr), axis=1)) > 0).mean(axis=1)
del fr, idx
_real = DB[DB > -100] if (DB > -100).sum() > 100 else DB
SUELO, VOZ = float(np.percentile(_real, 10)), float(np.percentile(DB, 95))
U_BORDE = max(float(np.percentile(DB, 90)) - 16, SUELO + 13)   # 1 dB por debajo del límite de verificar_cortes.py
U_VOZ = max(SUELO + 12, VOZ - 22)                 # por encima: alguien habla
U_AIRE = SUELO + 6                                # entre U_AIRE y U_VOZ: respiración, roce, ruido
U_SIL = max(SUELO + 6, U_VOZ - 10)
db_en = lambda t: float(DB[min(len(DB) - 1, max(0, int(t / HOP)))])


def tramos(mask, unir=0.06, minimo=0.1):
    out, ini = [], None
    for i, v in enumerate(mask):
        if v and ini is None:
            ini = i
        elif not v and ini is not None:
            out.append([ini * HOP, i * HOP]); ini = None
    if ini is not None:
        out.append([ini * HOP, len(mask) * HOP])
    juntos = []
    for t in out:
        if juntos and t[0] - juntos[-1][1] < unir:
            juntos[-1][1] = t[1]
        else:
            juntos.append(t)
    return [t for t in juntos if t[1] - t[0] >= minimo]


def cubierto(t0, t1, margen=0.1):
    if t1 <= t0:
        return 1.0
    marcas = np.zeros(max(1, int(round((t1 - t0) / HOP))), bool)
    for w in RAW + LIT:
        i0, i1 = int((w["start"] - margen - t0) / HOP), int(math.ceil((w["end"] + margen - t0) / HOP))
        if i1 > 0 and i0 < len(marcas):
            marcas[max(0, i0):max(0, min(len(marcas), i1))] = True
    return float(marcas.mean())


def texto_literal(t0, t1):
    return " ".join(w["w"] for w in LIT if w["end"] > t0 - 0.05 and w["start"] < t1 + 0.05)


# ------------------------------------------------------------------------------------------------ 0 · palabras estiradas sobre silencios
def repara(lista):
    """Whisper alarga una palabra sobre el silencio de antes o de después: se lleva al golpe de voz de verdad."""
    n = 0
    for w in lista:
        if w["end"] - w["start"] < 0.45:
            continue
        sil = tramos([d < U_SIL for d in DB[int(w["start"] / HOP):int(w["end"] / HOP)]], unir=0.03, minimo=0.25)
        if not sil:
            continue
        sil = [[w["start"] + x0, w["start"] + x1] for x0, x1 in sil]
        if w["end"] - sil[-1][1] >= 0.08:
            w["start"] = round(sil[-1][1] - 0.02, 3); n += 1
        elif sil[0][0] - w["start"] >= 0.08:
            w["end"] = round(sil[0][0] + 0.02, 3); n += 1
    return n


reparadas = repara(W)

# ------------------------------------------------------------------------------------------------ 1 · frases (intentos)
frases = []
for i, w in enumerate(W):
    nueva = not frases or (w["start"] - W[i - 1]["end"] >= a.pausa) or re.search(r"[.?!…]$", W[i - 1]["w"].strip())
    if nueva:
        frases.append({"i0": i, "i1": i})
    else:
        frases[-1]["i1"] = i
for f in frases:
    f["ini"], f["fin"] = W[f["i0"]]["start"], W[f["i1"]]["end"]
    f["toks"] = [w["n"] for w in W[f["i0"]:f["i1"] + 1] if w["n"] and w["n"] not in MULETILLAS]
    f["texto"] = " ".join(w["w"] for w in W[f["i0"]:f["i1"] + 1])
    # «es…» / «Editor...» = frase suspendida (típico de un falso inicio): no cuenta como cerrada
    f["cerrada"] = bool(re.search(r"(?<!\.)[.?!]$", W[f["i1"]]["w"].strip())) and not W[f["i1"]]["w"].strip().endswith(("...", "…"))
    f["cortada"] = W[f["i1"]]["cortada"]

quitar = []   # {"ini", "fin", "tipo", "texto", "motivo"}
en_quitar = lambda t: any(q["ini"] - 0.01 <= t < q["fin"] for q in quitar)


def parecida(x, y):
    return x == y or (len(x) >= 3 and len(y) >= 3 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.66)


def sim_toks(A, B):
    """Parecido de dos listas de palabras, palabra a palabra y por letras («recoge scripts» ≈ «recoges clips»)."""
    k = min(len(A), len(B))
    return sum(parecida(A[i], B[i]) for i in range(k)) / k if k else 0.0


NUM_PAL = {"uno": 1, "un": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
           "primero": 1, "primera": 1, "segundo": 2, "segunda": 2, "tercero": 3, "tercera": 3, "cuarto": 4, "cuarta": 4, "quinto": 5,
           "quinta": 5, "sexto": 6, "septimo": 7, "octavo": 8, "noveno": 9, "decimo": 10}
MARCA_LISTA = {"numero", "punto", "paso", "top", "consejo", "truco", "regla", "error", "fase", "parte", "nivel", "puesto"}


def item_lista(toks):
    """30-10: número de ítem si la frase arranca como un punto de una lista («Número 3 · Google Veo», «Tres, la paleta…», «Paso
    dos…»). Dos frases con ítems DISTINTOS nunca son un intento repetido (en «TOP 5 IAs» se quitó entero «Número 3 · Google Veo»)."""
    for k, t in enumerate(toks[:3]):
        if t.isdigit():
            return int(t) if k == 0 or toks[k - 1] in MARCA_LISTA else None
        if t in NUM_PAL and (k == 0 or toks[k - 1] in MARCA_LISTA):
            return NUM_PAL[t]
        if t not in MARCA_LISTA:
            return None
    return None


def mismo_arranque(U, V):
    tu, tv = U["toks"], V["toks"]
    if not tu or not tv:
        return None
    iu, iv = item_lista(tu), item_lista(tv)
    if iu is not None and iv is not None and iu != iv:
        return None   # ítems distintos de una lista: contenido, no falso inicio
    k = min(len(tu), len(tv), 4)
    if len(tu) <= len(tv) and sim_toks(tu, tv[:len(tu)]) == 1.0 and not U["cerrada"]:
        return "se corta y se vuelve a empezar"
    if k >= 3 and max(difflib.SequenceMatcher(None, tu[:k], tv[:k]).ratio(), sim_toks(tu[:k], tv[:k])) >= 0.74:
        return "misma frase dicha otra vez"
    if len(tu) <= 3 and tu[0] == tv[0] and (U["cortada"] or not U["cerrada"]):
        return "falso inicio corto"
    return None


def frase_nueva_con_mismo_arranque(i, j):
    """08-11 noche (toma 9: se proponía quitar 15 s de contenido bueno): «Y lo mejor de todo es que pasa sola…» y, 18 s después,
    «Y lo mejor de todo es que si necesitas una corrección…» empiezan igual pero son DOS frases distintas (muletilla de discurso).
    Es una frase nueva, no un reintento, si la primera está COMPLETA (acaba en punto, no cortada) y es larga, y además lo que
    sigue al arranque es distinto, o entre las dos hay ≥ 2 frases completas de contenido. Entonces va a DUDAS (se escucha y se
    decide), nunca se quita sola. VIEGAS_ARRANQUE_ESTRICTO=1 vuelve a lo de antes."""
    if os.environ.get("VIEGAS_ARRANQUE_ESTRICTO") == "1":
        return None
    U, V = frases[i], frases[j]
    tu, tv = U["toks"], V["toks"]
    if not U["cerrada"] or U["cortada"] or len(tu) < 8:
        return None
    k = min(len(tu), len(tv), 4)
    cola_u, cola_v = tu[k:k + 6], tv[k:k + 6]
    distinta = len(cola_u) >= 3 and len(cola_v) >= 3 and difflib.SequenceMatcher(None, cola_u, cola_v).ratio() < 0.5
    medio = [frases[x] for x in range(i + 1, j) if frases[x]["cerrada"] and len(frases[x]["toks"]) >= 5]
    if distinta or len(medio) >= 2:
        return ("lo que sigue al arranque es distinto" if distinta else f"entre las dos hay {len(medio)} frases completas")
    return None


dudas_arranque = []
descartada = {}
for i, U in enumerate(frases):
    if protegido(U["ini"], U["fin"]):
        continue
    for j in range(i + 1, len(frases)):
        V = frases[j]
        if V["ini"] - U["fin"] > a.ventana:
            break
        m = mismo_arranque(U, V)
        if m:
            nueva = frase_nueva_con_mismo_arranque(i, j) if m == "misma frase dicha otra vez" else None
            if nueva:
                dudas_arranque.append({"ini": U["ini"], "fin": V["fin"], "texto": U["texto"],
                                       "motivo": f"empieza igual que la de {V['ini']:.2f} s («{V['texto'][:40]}») pero {nueva}: "
                                                 "¿frase nueva (se queda) o reintento (fuera)? Escúchalo"})
                break
            descartada[i] = (j, m)
            break
# los intentos que SE QUEDAN (el último de cada frase) nunca caen dentro de otro tramo que se quita. Pasa con varias tomas: la toma 2
# repite A y B; al quitar «B (toma 1) … B (toma 2)» no se puede llevar por delante la A buena de la toma 2 que está en medio.
finales = {j for (j, _m) in descartada.values()} - set(descartada)
for i, (j, motivo) in sorted(descartada.items()):   # cadenas 1 → 2 → 3: se queda el último; lo de en medio también sale
    U, V = frases[i], frases[j]
    entre = " ".join(frases[k]["texto"] for k in range(i + 1, j))
    trozos, ini = [], U["ini"]
    for k in range(i + 1, j):
        if k in finales:
            if frases[k]["ini"] > ini + 0.05:
                trozos.append((ini, frases[k]["ini"]))
            ini = frases[k + 1]["ini"] if k + 1 < len(frases) else frases[k]["fin"]
    if V["ini"] > ini + 0.05:
        trozos.append((ini, V["ini"]))
    for x0, x1 in trozos:
        quitar.append({"ini": x0, "fin": x1, "tipo": "intento-descartado", "texto": U["texto"],
                       "motivo": f"{motivo}; se queda el intento de {V['ini']:.2f} s («{V['texto'][:60]}»)" + (f"; entre medias: «{entre[:80]}»" if entre else "")})

# trozos cortos que SOLO oye la escucha literal: la pasada normal los pegó a la frase buena («Ahora es-» → «ahora imagina»)
if LIT and RAW:
    for k, U in enumerate(frases):
        if len(U["toks"]) > 3 or U["fin"] - U["ini"] > 1.0 or U["cerrada"] or protegido(U["ini"], U["fin"]) or en_quitar(U["ini"]):
            continue
        sig = frases[k + 1] if k + 1 < len(frases) else None
        if not sig or sig["ini"] - U["fin"] > 1.5:
            continue
        cerca = [norm(w["w"]) for w in RAW if w["end"] > U["ini"] - 0.3 and w["start"] < U["fin"] + 0.3]
        if not any(difflib.SequenceMatcher(None, t, c).ratio() >= 0.75 for t in U["toks"] for c in cerca if c):
            quitar.append({"ini": U["ini"], "fin": sig["ini"], "tipo": "intento-descartado", "texto": U["texto"],
                           "motivo": f"trozo suelto que la transcripción normal no escribió (falso inicio escondido); sigue «{sig['texto'][:50]}»"})

# frases de reinicio dichas en voz alta («otra vez», «vuelvo a empezar», «me he liado»): fuera el intento anterior y la frase
toks_all = [w["n"] for w in W]
for k, f in enumerate(frases):
    if protegido(f["ini"], f["fin"]) or en_quitar(f["ini"]):
        continue
    for m in REINICIO:
        L = len(m)
        if any(tuple(f["toks"][x:x + L]) == m for x in range(len(f["toks"]) - L + 1)) and len(f["toks"]) <= L + 3:
            ini = frases[k - 1]["ini"] if k > 0 and f["ini"] - frases[k - 1]["fin"] < 3.0 else f["ini"]
            fin = frases[k + 1]["ini"] if k + 1 < len(frases) else f["fin"] + 0.3
            quitar.append({"ini": ini, "fin": fin, "tipo": "reinicio", "texto": f["texto"],
                           "motivo": f"frase de reinicio «{' '.join(m)}»: fuera ella y el intento de antes"})
            break

# muletillas («eh», «mmm»): fuera (su hueco se cierra al proponer los tramos)
for w in W:
    if w["n"] in MULETILLAS and not protegido(w["start"], w["end"]) and not en_quitar(w["start"]):
        quitar.append({"ini": w["start"], "fin": w["end"], "tipo": "muletilla", "texto": w["w"], "motivo": "muletilla"})

# palabras a medias (sin otro intento detectado): «ed», «c», «es-»
for w in W:
    if w["cortada"] and not en_quitar(w["start"]) and not protegido(w["start"], w["end"]):
        quitar.append({"ini": w["start"], "fin": w["end"], "tipo": "palabra-a-medias", "texto": w["w"],
                       "motivo": "trozo de palabra (falso inicio o corte)"})

# repeticiones DENTRO de una frase: «yo he hecho editor, yo he hecho editor rush» → fuera el primer «yo he hecho editor»
for n_ in (6, 5, 4, 3, 2):
    for i in range(len(W) - 2 * n_ + 1):
        if not all(toks_all[i:i + n_]) or protegido(W[i]["start"], W[i + n_ - 1]["end"]) or en_quitar(W[i]["start"]):
            continue
        if len(set(toks_all[i:i + n_])) == 1:   # «x, x, x»: bucle de Whisper, no un intento
            continue
        for j in range(i + n_, min(len(W) - n_ + 1, i + n_ + 4)):
            if W[j]["start"] - W[i + n_ - 1]["end"] > 2.5:
                break
            if W[j]["start"] - W[i]["start"] < 0.15:
                continue
            if difflib.SequenceMatcher(None, toks_all[i:i + n_], toks_all[j:j + n_]).ratio() >= 0.8 and toks_all[i] == toks_all[j]:
                # enumeración, no reintento: «estilo de marca, estilo de composiciones» (coma antes y sigue distinto)
                antes = W[j - 1]["w"].strip()
                sigue_igual = i + n_ < len(W) and j + n_ < len(W) and parecida(toks_all[i + n_], toks_all[j + n_])
                if n_ <= 3 and antes.endswith(",") and not sigue_igual:
                    break
                if n_ == 2 and not (W[j]["start"] - W[j - 1]["end"] >= 0.2 or antes.endswith(("...", "…", "-")) or sigue_igual):
                    break
                quitar.append({"ini": W[i]["start"], "fin": W[j]["start"], "tipo": "intento-descartado",
                               "texto": " ".join(w["w"] for w in W[i:j]),
                               "motivo": f"repetido dentro de la frase; se queda el de {W[j]['start']:.2f} s («{' '.join(w['w'] for w in W[j:j + n_ + 2])}»)"})
                break

# una sola palabra larga repetida seguida con pausa («comenta… Comenta Claude»): fuera la primera
for i in range(len(W) - 1):
    x, y = W[i], W[i + 1]
    if x["n"] and x["n"] == y["n"] and len(x["n"]) >= 4 and y["start"] - x["end"] > 0.2 and not en_quitar(x["start"]) \
            and not protegido(x["start"], y["end"]) and not re.search(r"[.!?:;]$", x["w"].strip()):
        quitar.append({"ini": x["start"], "fin": y["start"], "tipo": "intento-descartado", "texto": x["w"],
                       "motivo": f"palabra dicha dos veces; se queda la de {y['start']:.2f} s"})

# DUDAS (no se quitan solas: escúchalas y decide): una palabra larga que se repite en menos de 3 s («composiciones visuales…,
# buenas composiciones») suele ser una reformulación que sobra (reel de carruseles, 22-10)
dudas = list(dudas_arranque)
for i, w in enumerate(W):
    if len(w["n"]) < 6 or en_quitar(w["start"]) or protegido(w["start"], w["end"]):
        continue
    for v in W[i + 1:i + 12]:
        if v["start"] - w["end"] > 3.0:
            break
        if v["n"] == w["n"] and not en_quitar(v["start"]):
            dudas.append({"ini": w["start"], "fin": v["end"], "texto": " ".join(x["w"] for x in W if w["start"] <= x["start"] <= v["start"]),
                          "motivo": f"«{w['w']}» dos veces en {v['start'] - w['start']:.1f} s: ¿reformulación que sobra?"})
            break

# palabras estiradas con varios golpes de voz (memoria de Diego: «una palabra de más de 0,8 s es sospechosa»)
estiradas = []
for w in W:
    if w["end"] - w["start"] > (0.8 if len(w["n"]) > 3 else 0.6):
        golpes = tramos([U_VOZ < d for d in DB[int(w["start"] / HOP):int(w["end"] / HOP)]], unir=0.12, minimo=0.08)
        if len(golpes) >= 2:
            estiradas.append({"ini": w["start"], "fin": w["end"], "texto": w["w"], "golpes": len(golpes), "literal": texto_literal(w["start"], w["end"])})

# ------------------------------------------------------------------------------------------------ 2 · voz sin escribir y respiraciones
islas, aires = [], []
for t0, t1 in tramos(DB > U_VOZ, unir=0.06, minimo=0.12):
    if cubierto(t0, t1) < 0.4 and not protegido(t0, t1):
        islas.append({"ini": round(t0, 2), "fin": round(t1, 2), "db": round(float(DB[int(t0 / HOP):int(t1 / HOP)].max()), 1),
                      "literal": texto_literal(t0, t1)})
for t0, t1 in tramos((DB > U_AIRE) & (DB <= U_VOZ), unir=0.04, minimo=0.15):
    if cubierto(t0, t1, margen=0.03) < 0.15 and not protegido(t0, t1):
        zc = float(ZCR[int(t0 / HOP):int(t1 / HOP)].mean())
        aires.append({"ini": round(t0, 2), "fin": round(t1, 2), "zcr": round(zc, 3), "tipo": "respiración" if zc > 0.08 else "ruido/roce"})


# ------------------------------------------------------------------------------------------------ 3 · guion: antes de la primera frase y después de la última
def frases_guion(ruta):
    t = open(ruta, encoding="utf-8").read()
    citas = re.findall(r"«([^»]+)»", t)
    trozos = citas if citas else [l for l in t.splitlines() if l.strip() and not l.strip().startswith("#")]
    out = []
    for c in trozos:
        out += [s.strip() for s in re.split(r"(?<=[.?!…])\s+", c) if len(norm(s)) > 2]
    return out


def busca(frase, desde=0, ultima=False, k=4):
    g = [norm(x) for x in frase.split() if norm(x)][:k]
    if not g:
        return None
    hits = [i for i in range(desde, len(toks_all) - len(g) + 1)
            if difflib.SequenceMatcher(None, toks_all[i], g[0]).ratio() >= 0.7
            and difflib.SequenceMatcher(None, toks_all[i:i + len(g)], g).ratio() >= 0.74]
    if not hits:
        return None
    return hits[-1] if ultima else hits


G = frases_guion(a.guion) if a.guion else []
primera = a.primera or (G[0] if G else None)
ultima = a.ultima or (G[-1] if G else None)
inicio_guion, fin_guion = None, None
if primera:
    hits = busca(primera) or []
    if not hits:
        aviso(f"No encuentro la primera frase del guion («{primera[:50]}»): mira el principio a mano.")
    else:
        segunda = busca(G[1]) if len(G) > 1 else None
        lim = segunda[0] if segunda else None
        validos = [i for i in hits if lim is None or i < lim] or hits
        inicio_guion = W[validos[-1]]["start"]   # el ÚLTIMO arranque de la primera frase antes de la segunda
        if inicio_guion > 0.3 and not protegido(0, inicio_guion):
            quitar.append({"ini": 0.0, "fin": inicio_guion, "tipo": "antes-del-guion",
                           "texto": " ".join(w["w"] for w in W if w["end"] <= inicio_guion + 0.01)[:120],
                           "motivo": f"todo lo anterior a «{primera[:40]}»"})
if ultima:
    i = busca(ultima, ultima=True)
    if i is None:
        aviso(f"No encuentro la última frase del guion («{ultima[:50]}»).")
    else:
        n_ = len([x for x in ultima.split() if norm(x)])
        j = min(len(W) - 1, i + n_ - 1)
        while j < len(W) - 1 and not re.search(r"[.?!…]$", W[j]["w"].strip()) and W[j + 1]["start"] - W[j]["end"] < 0.6:
            j += 1
        fin_guion = W[j]["end"]
        resto = [w for w in W if w["start"] >= fin_guion - 0.01]
        if resto:
            quitar.append({"ini": fin_guion, "fin": max(w["end"] for w in W) + 0.5, "tipo": "despues-del-guion",
                           "texto": " ".join(w["w"] for w in resto)[:120], "motivo": f"después de «{ultima[-40:]}»"})
if not primera:
    # sin guion: charla de arranque («vale, venga…», «¿se oye?») seguida de una pausa, en los primeros 20 s
    corte = None
    for k, f in enumerate(frases):
        if f["ini"] > 20:
            break
        meta = sum(1 for t in f["toks"] if t in META)
        hueco = (frases[k + 1]["ini"] - f["fin"]) if k + 1 < len(frases) else 0
        if f["toks"] and meta / len(f["toks"]) >= 0.5 and hueco >= 0.5:
            corte = frases[k + 1]["ini"]
    if corte:
        quitar.append({"ini": 0.0, "fin": corte, "tipo": "antes-del-guion", "texto": " ".join(w["w"] for w in W if w["end"] <= corte)[:120],
                       "motivo": "charla de antes de empezar (sin guion: compruébalo escuchando)"})
    if islas and W and islas[0]["fin"] < W[0]["start"] - 0.4:
        aviso(f"Hay voz antes de la primera palabra escrita ({islas[0]['ini']:.2f}–{islas[0]['fin']:.2f} s): ¿charla de antes de grabar?")
for w in W[-6:]:   # palabras «fantasma» al final (Whisper inventa «¡Gracias!» de 0,06 s sobre el silencio)
    # solo si en ese instante NO hay voz («les» de «¿Qué les parece?» dura 0,09 s y es real)
    if w["end"] - w["start"] < 0.09 and not en_quitar(w["start"]) and             float(DB[int(w["start"] / HOP):max(int(w["start"] / HOP) + 1, int(w["end"] / HOP))].max()) < U_VOZ:
        quitar.append({"ini": w["start"], "fin": w["end"], "tipo": "alucinacion", "texto": w["w"], "motivo": "palabra de menos de 0,1 s al final: Whisper la inventa"})
quitar.sort(key=lambda q: q["ini"])
# el intento bueno empieza donde empieza su VOZ: los tiempos de la pasada por trozos llegan tarde (hasta 0,3 s), y si no, el corte
# se come el arranque del intento bueno o deja un trozo del descartado
for q in quitar:
    if q["tipo"] in ("intento-descartado", "antes-del-guion", "reinicio"):
        t = q["fin"]
        # nunca antes del final de la última palabra del intento que se quita («…nada menos que…» se iría con el bueno)
        lim = max([q["ini"]] + [w["end"] for w in W if w["start"] >= q["ini"] - 0.01 and w["start"] < q["fin"] - 0.05])
        for _ in range(40):
            if t - HOP <= lim or db_en(t - HOP) <= U_SIL:
                break
            t -= HOP
        q["fin"] = round(t, 3)
PEQ =("palabra-a-medias", "alucinacion", "muletilla")


# ------------------------------------------------------------------------------------------------ 4 · propuesta de tramos
def quitado(t):
    return any(q["ini"] - 1e-3 <= t < q["fin"] - 1e-3 for q in quitar if q["tipo"] not in PEQ) or \
        any(q["ini"] - 0.02 <= t <= q["fin"] + 0.02 for q in quitar if q["tipo"] in PEQ)


def silencio_cerca(t, lado, lim):
    a0, a1 = t - 0.06, t + 0.06
    a0, a1 = (max(a0, lim), a1) if lado == "ini" else (a0, min(a1, lim))
    if a1 - a0 < HOP * 2:
        return t
    i0, i1 = max(0, int(a0 / HOP)), min(len(DB) - 1, int(a1 / HOP))   # 28-10: sin salirse del audio (último tramo pegado al final)
    if i1 < i0:
        return t
    return round((i0 + int(np.argmin(DB[i0:i1 + 1]))) * HOP, 3)


def energia_borde(t):
    i0, i1 = max(0, int((t - 0.0225) * SR)), int((t + 0.0225) * SR)
    seg = X[i0:i1]
    return 20 * math.log10(max(1e-6, float(np.sqrt(np.mean(seg ** 2))))) if len(seg) else -99.0


def extiende(t, lado, lim, maximo=1.0):
    paso, x = (-HOP if lado == "ini" else HOP), t
    for _ in range(int(maximo / HOP)):
        nx = x + paso
        if (lado == "ini" and nx <= lim) or (lado == "fin" and nx >= lim) or db_en(nx) <= U_VOZ:
            break
        x = nx
    return round(x, 3)


def afina(t, lado, lim):
    if energia_borde(t) <= U_BORDE:
        return t
    paso, x = (-0.01 if lado == "ini" else 0.01), t
    for _ in range(80):
        x += paso
        if (lado == "ini" and x <= lim) or (lado == "fin" and x >= lim):
            break
        if energia_borde(x) <= U_BORDE:
            return round(x + paso, 3)
    return t


vivas = [w for w in W if not quitado((w["start"] + w["end"]) / 2) and w["n"] not in MULETILLAS]
segs = []
for w in vivas:
    if segs and w["start"] - segs[-1]["fin"] < a.pausa and not any(segs[-1]["fin"] - 0.01 <= q["ini"] < w["start"] for q in quitar) \
            and not any(r["ini"] >= segs[-1]["fin"] - 0.02 and r["fin"] <= w["start"] + 0.02 and r["fin"] - r["ini"] >= 0.18 for r in aires):
        segs[-1]["fin"] = w["end"]
    else:
        segs.append({"ini": w["start"], "fin": w["end"]})
for p0, p1 in PROT:
    segs = [s for s in segs if s["fin"] <= p0 or s["ini"] >= p1] + [{"ini": p0, "fin": p1, "prot": True}]
segs.sort(key=lambda s: s["ini"])
keep = []
for k, s in enumerate(segs):
    if s.get("prot"):
        keep.append([round(s["ini"], 3), round(s["fin"], 3)]); continue
    prev_fin = keep[-1][1] if keep else 0.0
    sig_ini = segs[k + 1]["ini"] if k + 1 < len(segs) else s["fin"] + 1.0
    v_ini = extiende(s["ini"], "ini", prev_fin + 0.02)
    v_fin = extiende(s["fin"], "fin", sig_ini - 0.02)
    ini = silencio_cerca(max(prev_fin + 0.02, v_ini - 0.08), "ini", prev_fin + 0.02)
    fin = silencio_cerca(min(sig_ini - 0.02, v_fin + 0.12), "fin", sig_ini - 0.02)
    for q in quitar:
        if q["tipo"] in PEQ:
            continue
        if q["ini"] < ini < q["fin"]:
            ini = q["fin"]
        if q["ini"] < fin < q["fin"]:
            fin = q["ini"]
    ini = afina(ini, "ini", prev_fin + 0.02)
    fin = afina(fin, "fin", sig_ini - 0.02)
    # «afina» puede volver a meterse en lo que se quita (el «que…» final de un intento pegado al bueno): nunca
    for q in quitar:
        if q["tipo"] in PEQ:
            continue
        if q["ini"] < ini < q["fin"]:
            ini = silencio_cerca(q["fin"] + 0.05, "ini", q["fin"])
        if q["ini"] < fin < q["fin"]:
            fin = silencio_cerca(q["ini"] - 0.05, "fin", q["ini"])
    if fin - ini > 0.12:
        keep.append([round(ini, 3), round(fin, 3)])

informe = {"palabras": len(W), "literal": bool(LIT), "guion": {"primera": primera, "ultima": ultima, "inicio": inicio_guion, "fin": fin_guion},
           "quitar": quitar, "islas_sin_escribir": islas, "palabras_estiradas": estiradas, "respiraciones": aires, "proteger": PROT,
           "propuesta": keep, "niveles": {"suelo_db": round(SUELO, 1), "voz_db": round(VOZ, 1), "umbral_voz": round(U_VOZ, 1),
                                          "umbral_borde": round(U_BORDE, 1)}}

# ------------------------------------------------------------------------------------------------ 5 · informe
NOM = {"antes-del-guion": "ANTES DE EMPEZAR", "despues-del-guion": "DESPUÉS DEL FINAL", "intento-descartado": "INTENTO DESCARTADO",
       "palabra-a-medias": "PALABRA A MEDIAS", "alucinacion": "WHISPER INVENTA", "muletilla": "MULETILLA", "reinicio": "REINICIO"}
print(f"ESCUCHA LITERAL · {len(W)} palabras" + (" · con pasada literal" if LIT else " · SIN pasada literal")
      + (f" · {reparadas} palabras estiradas recolocadas" if reparadas else "") + f" · voz {VOZ:.0f} dB, suelo {SUELO:.0f} dB")
if primera:
    print(f"Guion: empieza en «{primera[:50]}»" + (f" → {inicio_guion:.2f} s" if inicio_guion is not None else " (no encontrada)")
          + (f" · acaba en «{ultima[-40:]}» → {fin_guion:.2f} s" if fin_guion is not None else ""))
print("\nQUÉ SE QUITA (se queda siempre el último intento):")
for q in quitar:
    print(f"  {q['ini']:7.2f}–{q['fin']:7.2f}  {NOM[q['tipo']]:<19} «{q['texto'][:70]}»" + ("" if q["tipo"] == "muletilla" else f"\n{'':28}{q['motivo']}"))
if not quitar:
    print("  (nada)")
print("\nVOZ QUE WHISPER NO ESCRIBIÓ (falsos inicios o muletillas escondidas: ESCÚCHALAS):")
for s in islas:
    print(f"  {s['ini']:7.2f}–{s['fin']:7.2f}  {s['db']:.0f} dB" + (f"  literal: «{s['literal']}»" if s["literal"] else ""))
if not islas:
    print("  (ninguna)")
if dudas:
    print("\nDUDAS (no se quitan solas: ESCÚCHALAS y decide; si sobra, quítalo de keep.json):")
    for s in dudas:
        print(f"  {s['ini']:7.2f}–{s['fin']:7.2f}  «{s['texto'][:70]}» · {s['motivo']}")
informe["dudas"] = dudas
if estiradas:
    print("\nPALABRAS ESTIRADAS CON VARIOS GOLPES DE VOZ (pueden esconder un falso inicio):")
    for s in estiradas:
        print(f"  {s['ini']:7.2f}–{s['fin']:7.2f}  «{s['texto']}» · {s['golpes']} golpes" + (f" · literal: «{s['literal']}»" if s["literal"] else ""))
largas = [r for r in aires if r["tipo"] == "respiración" and r["fin"] - r["ini"] >= 0.2]


def perdidas(segs):
    """Palabras que la pasada literal oye dentro de un tramo que se queda, pero que la normal (la que usan cut.py y los subtítulos)
    puso en otro sitio. Comparación aproximada (≥ 0,7 por letras): «sigue»/«sigues» no cuentan como perdidas."""
    out = []
    if not LIT or not RAW:
        return out
    for s0, s1 in segs:
        en = lambda L: [norm(w["w"]) for w in L if s0 <= (w["start"] + w["end"]) / 2 < s1 and len(norm(w["w"])) >= 2 and norm(w["w"]) not in MULETILLAS]
        crudas, falta = en(RAW), []
        for t in en(LIT):
            j = next((j for j, c in enumerate(crudas) if difflib.SequenceMatcher(None, t, c).ratio() >= 0.7), None)
            if j is None:
                falta.append(t)
            else:
                crudas.pop(j)
        if falta:
            out.append((round(s0, 2), round(s1, 2), " ".join(falta)))
    return out


_perd = perdidas((KEEPJ or {}).get("segments", []) if a.keep else keep)
informe["perdidas_subtitulos"] = _perd
if _perd:
    print("\nPALABRAS QUE SE PERDERÍAN EN LOS SUBTÍTULOS (la pasada normal las puso en otro intento: corrige words.json tras cortar)")
    for s0, s1, t in _perd:
        print(f"  {s0:7.2f}–{s1:7.2f}  falta «{t}»")
print(f"\nRESPIRACIONES entre frases: {len(largas)} (los tramos propuestos ya las dejan fuera)")

# ------------------------------------------------------------------------------------------------ 6 · comprobar un keep.json
if a.keep:
    K = (KEEPJ or {}).get("segments")
    if not K:
        raise Bloqueo(f"{a.keep} no tiene «segments».")
    perdonado = lambda t0, t1: any(t0 - 0.3 <= x <= t1 + 0.3 for x in OK)
    errores, avisos = [], []
    dentro = lambda t0, t1: sum(max(0.0, min(t1, e) - max(t0, s)) for s, e in K)

    def dentro_voz(t0, t1):
        """segundos con VOZ (no aire) de [t0, t1] que se quedan en keep: el aire de antes del intento bueno no cuenta."""
        tot = 0.0
        for s, e in K:
            x0, x1 = max(t0, s), min(t1, e)
            if x1 > x0:
                tot += float((DB[int(x0 / HOP):int(x1 / HOP)] > U_VOZ).sum()) * HOP
        return tot

    for q in quitar:
        if perdonado(q["ini"], q["fin"]):
            continue
        d = dentro_voz(q["ini"], q["fin"]) if q["tipo"] not in PEQ else dentro(q["ini"], q["fin"])
        if q["tipo"] in ("antes-del-guion", "despues-del-guion", "intento-descartado", "reinicio") and d > 0.15:
            errores.append(f"{q['ini']:.2f}–{q['fin']:.2f} s {NOM[q['tipo']]} «{q['texto'][:60]}» se queda ({d:.2f} s dentro)")
        elif q["tipo"] in PEQ and d > 0.5 * (q["fin"] - q["ini"]):
            errores.append(f"{q['ini']:.2f} s {NOM[q['tipo']]} «{q['texto']}» se queda")
    for s in islas:
        if not perdonado(s["ini"], s["fin"]) and dentro(s["ini"], s["fin"]) > 0.6 * (s["fin"] - s["ini"]) and s["fin"] - s["ini"] >= 0.15:
            errores.append(f"{s['ini']:.2f}–{s['fin']:.2f} s VOZ SIN ESCRIBIR dentro de un tramo" + (f" («{s['literal']}»)" if s["literal"] else "") + ": escúchala")
    for r in largas:
        if dentro(r["ini"], r["fin"]) >= 0.18:
            avisos.append(f"{r['ini']:.2f}–{r['fin']:.2f} s respiración dentro de un tramo: parte el tramo ahí")
    for i, (j, _) in descartada.items():
        V = frases[j]
        if j not in descartada and dentro(V["ini"], V["fin"]) < 0.5 * (V["fin"] - V["ini"]):
            avisos.append(f"el último intento de «{V['texto'][:50]}» ({V['ini']:.2f} s) NO está en keep: ¿falta?")
    for s in estiradas:
        if dentro(s["ini"], s["fin"]) > 0.3 and not perdonado(s["ini"], s["fin"]):
            avisos.append(f"«{s['texto']}» ({s['ini']:.2f}–{s['fin']:.2f} s) tiene {s['golpes']} golpes de voz: ¿falso inicio escondido?")
    informe["comprobacion"] = {"keep": a.keep, "errores": errores, "avisos": avisos}
    json.dump(informe, open(P("escucha-literal.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\nCOMPROBACIÓN DE {a.keep}:")
    for e in errores:
        print("  ✗ " + e)
    for v in avisos:
        print("  ⚠ " + v)
    if not errores and not avisos:
        print("  ✓ limpio: sin charla, sin intentos descartados, sin voz escondida")
    if errores and not a.permitir:
        raise Bloqueo(f"{len(errores)} problemas de escucha en {os.path.basename(a.keep)}", errores[:12] + [
            "Quita esos tramos (o parte de keep-propuesto.json). Si lo has ESCUCHADO y está bien: añade su segundo a \"literal_ok\" en keep.json."])
    raise SystemExit(0)

# words-raw.json con los tiempos reparados: si no, cut.py mete en un tramo una palabra estirada desde el intento anterior
# («editor rush donde donde recoge…» en los subtítulos). Copia de la original: words-raw.antes-escucha.json (solo la primera vez).
if not a.words:
    raw_rep = [dict(w) for w in RAW]
    n_rep = repara(raw_rep)
    if n_rep:
        orig = P("words-raw.antes-escucha.json")
        if not os.path.isfile(orig):
            import shutil
            shutil.copy2(P("words-raw.json"), orig)
        d = lee_json(P("words-raw.json"), {}) or {}
        d["words"], d["reparado_por_escucha"] = raw_rep, n_rep
        json.dump(d, open(P("words-raw.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"words-raw.json: {n_rep} palabras estiradas sobre silencios recolocadas (original en words-raw.antes-escucha.json)")
salida = a.salida or P("keep-propuesto.json")
json.dump({"segments": keep, "fixes": {}, "_nota": "propuesta de escucha_literal.py: revísala, añade los fixes y guárdala como keep.json"},
          open(salida, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(informe, open(P("escucha-literal.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
dur = sum(e - s for s, e in keep)
print(f"\n✓ {salida}: {len(keep)} tramos · {dur:.1f} s. Revísalo, escucha las islas de voz y guárdalo como keep.json.")
