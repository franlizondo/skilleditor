"""CORTES FINOS: silencios y falsos inicios, ajustados a la onda de sonido real (no a los tiempos de Whisper).

Whisper estira las palabras sobre los silencios, así que un corte hecho con sus tiempos deja aire o se come sílabas.
Aquí cada tramo se ajusta con la energía del audio (cada 10 ms):
  1. Detección de voz: energía RMS en dB con umbral adaptativo (ruido de fondo medido + 14 dB).
  2. Cada tramo que propone la IA (o el de pausas) se recorta a donde EMPIEZA y TERMINA la voz de verdad, con 100 ms de
     aire antes y 150 ms después (las consonantes finales y la respiración natural no se cortan).
  3. Dentro de un tramo, toda pausa de voz > 0,32 s se quita (se deja 0,12 s, ritmo de Reel); en YouTube > 0,45 s → 0,18 s.
  4. Muletillas sueltas («eh», «em», «mmm», «este…») entre pausas se quitan.
  5. Falsos inicios: si las primeras 2-4 palabras de una frase se repiten en los 8 s siguientes, se queda SIEMPRE el último
     intento (norma de Diego) y se borra todo lo anterior.
  6. Ningún tramo < 0,25 s; tramos separados < 40 ms se unen. Cada corte se hace en un cruce por cero (sin chasquidos).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import json, re, subprocess, sys, unicodedata
for _s in (sys.stdout, sys.stderr):   # consola de Windows en UTF-8 (→, ·)
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import numpy as np

MULETILLAS = {"eh", "em", "emm", "mm", "mmm", "ehh", "este", "eeh", "ehm", "uh", "um", "ah"}
AMBIGUAS = {"este"}
COMUNES = {"para", "que", "de", "la", "el", "en", "y", "a", "lo", "los", "las", "un", "una", "es", "se", "no", "con", "por", "del", "al", "tu", "te", "me", "mi", "esto", "eso", "como", "pero", "si", "ya", "muy", "mas", "todo", "estos", "estas"}  # palabras normales que solo son muletilla si van sueltas, entre pausas («y este es un video» NO)


def norm(s):
    """minúsculas, sin signos ni tildes («vídeo» == «video»), para comparar intentos."""
    s = unicodedata.normalize("NFD", s.lower())
    s = unicodedata.normalize("NFC", "".join(c for c in s if unicodedata.category(c) != "Mn" or c == "̃"))
    return re.sub(r"[^a-z0-9ñü]", "", s.replace("ü", "u"))


def energia(wav, sr=16000, paso=0.01):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    n = int(sr * paso); m = len(x) // n
    rms = np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1) + 1e-10)
    db = 20 * np.log10(rms + 1e-9)
    return db, x, sr, paso


def es_voz(db):
    suelo = np.percentile(db, 12)
    umbral = max(suelo + 14, -52)
    bajo = max(suelo + 6, -58)
    # histéresis: la voz arranca por encima de «umbral», pero se mantiene mientras siga por encima de «bajo»
    # (las sílabas finales y las palabras dichas más flojo caen 10-15 dB y no se pueden cortar)
    alto, v = db > umbral, db > bajo
    from scipy.ndimage import label
    lab, n = label(v)
    buenas = np.unique(lab[alto & v]); buenas = buenas[buenas > 0]
    v = np.isin(lab, buenas)
    # cerrar huecos de < 60 ms (entre sílabas) y quitar ruidos de < 50 ms
    from itertools import groupby
    out = v.copy(); i = 0
    for val, g in groupby(v):
        L = len(list(g))
        if not val and L < 6 and 0 < i: out[i:i + L] = True
        if val and L < 5: out[i:i + L] = False
        i += L
    return out


def tramos_de_voz(v, paso, t0, t1, pausa_max, pausa_deja):
    """Divide [t0,t1] en trozos de voz real, quitando pausas largas."""
    a, b = int(t0 / paso), min(len(v), int(t1 / paso) + 1)
    trozos, ini, ultimo = [], None, None
    for i in range(a, b):
        if v[i]:
            if ini is None: ini = i
            elif ultimo is not None and (i - ultimo - 1) * paso > pausa_max:
                trozos.append([ini * paso, (ultimo + 1) * paso]); ini = i
            ultimo = i
    if ini is not None: trozos.append([ini * paso, (ultimo + 1) * paso])
    out = []
    for s, e in trozos:
        s, e = max(t0, s - 0.10), min(t1, e + 0.15)
        if out and s - out[-1][1] < pausa_deja: out[-1][1] = e
        else: out.append([s, e])
    return out


def cruce_cero(x, sr, t):
    i = int(t * sr); w = x[max(0, i - 80):i + 80]
    if len(w) < 2: return t
    z = np.where(np.diff(np.sign(w)) != 0)[0]
    return (max(0, i - 80) + z[np.argmin(abs(z - 80))]) / sr if len(z) else t


def falsos_inicios(words, tramos):
    """Quita intentos anteriores de una frase que se repite enseguida (se queda el último)."""
    W = [w for w in words if any(a - 0.05 <= (w["start"] + w["end"]) / 2 <= b + 0.05 for a, b in tramos)]
    quitar = []
    for i in range(len(W)):
        for k in (4, 3, 2):
            if i + k > len(W): continue
            pat = [norm(w["w"]) for w in W[i:i + k]]
            if not all(pat) or sum(len(p) for p in pat) < 6: continue
            if all(p in COMUNES for p in pat): continue          # «para que», «de la»… no son un reintento
            for j in range(i + k, len(W)):
                if W[j]["start"] - W[i]["start"] > 8: break
                if j - i > (6 if k == 2 else 12): break          # en medio hay una frase entera: no es un falso inicio
                if [norm(w["w"]) for w in W[j:j + k]] == pat:
                    d = 0   # retroceder: el corte acaba donde EMPIEZA el último intento (no se come su primera palabra)
                    while i - d - 1 >= 0 and j - d - 1 > i - d - 1 + k - 1 and norm(W[i - d - 1]["w"]) == norm(W[j - d - 1]["w"]): d += 1
                    quitar.append((W[i - d]["start"] - 0.05, W[j - d]["start"] - 0.08)); break
            else: continue
            break
    # 27-10: una sola palabra repetida seguida («comenta… Comenta Claude»): se queda la última
    for i in range(len(W) - 1):
        a_, b_ = norm(W[i]["w"]), norm(W[i + 1]["w"])
        if a_ and a_ == b_ and len(a_) >= 4 and a_ not in COMUNES and W[i + 1]["start"] - W[i]["start"] < 8                 and not re.search(r"[.!?:;]$", W[i]["w"].strip())                 and (W[i]["w"].strip().endswith(("…", "...")) or W[i + 1]["start"] - W[i]["end"] > 0.25):   # no «Claude. Claude además»
            quitar.append((W[i]["start"] - 0.05, W[i + 1]["start"] - 0.08))
    for q0, q1 in quitar:
        nuevo = []
        for a, b in tramos:
            if b <= q0 or a >= q1: nuevo.append([a, b]); continue
            if a < q0: nuevo.append([a, q0])
            if b > q1: nuevo.append([q1, b])
        tramos = nuevo
    return tramos, quitar


def repeticiones_largas(words, tramos, k=6):
    """Tomas repetidas enteras (o párrafos): si una secuencia de >= 6 palabras se repite MÁS ADELANTE, a cualquier
    distancia, se borra desde el primer intento hasta el inicio del último (norma: siempre el último intento).
    El parecido se alarga hacia atrás («Qué tal amigos, este vídeo está siendo…» entero) para que el arranque del
    primer intento no se quede pegado delante del último. Si el intento borrado tiene una frase (>= 4 palabras) que el
    resto NO dice en ningún sitio, esa frase se conserva (no se pierden frases que solo están en un intento)."""
    W = [w for w in words if any(a - 0.05 <= (w["start"] + w["end"]) / 2 <= b + 0.05 for a, b in tramos)]
    N = [norm(w["w"]) for w in W]
    rangos, i, tope = [], 0, 0
    while i + k <= len(W):
        pat = N[i:i + k]
        if all(pat) and sum(len(p) for p in pat) >= 20:
            ultimo = None
            for j in range(i + k, len(W) - k + 1):
                if N[j:j + k] == pat: ultimo = j
            if ultimo is not None:
                d = 0
                while i - d - 1 >= tope and N[i - d - 1] and N[i - d - 1] == N[ultimo - d - 1]: d += 1
                rangos.append((i - d, ultimo - d)); i = tope = ultimo; continue
        i += 1
    borrado = set(x for r0, r1 in rangos for x in range(r0, r1))
    vivas = [N[x] for x in range(len(W)) if x not in borrado]
    bigr = set(zip(vivas, vivas[1:]))
    quitar = []
    for r0, r1 in rangos:
        # frases del intento borrado que no se dicen en ninguna otra parte: se salvan
        salvar, x = [], r0
        while x < r1:
            y = x
            while y < r1 and (N[y], N[y + 1] if y + 1 < len(N) else "") not in bigr: y += 1
            if y - x >= 4: salvar.append((x, y))
            x = y + 1
        ini = r0
        for s0, s1 in salvar:
            if s0 > ini: quitar.append((W[ini]["start"] - 0.05, W[s0]["start"] - 0.08))
            ini = s1
        if r1 > ini: quitar.append((W[ini]["start"] - 0.05, W[r1]["start"] - 0.08))
    for q0, q1 in quitar:
        nuevo = []
        for a, b in tramos:
            if b <= q0 or a >= q1: nuevo.append([a, b]); continue
            if a < q0: nuevo.append([a, q0])
            if b > q1: nuevo.append([q1, b])
        tramos = nuevo
    return tramos, quitar


def muletillas(words, tramos):
    for n, w in enumerate(words):
        if norm(w["w"]) in AMBIGUAS:
            antes = w["start"] - words[n - 1]["end"] if n else 9
            despues = words[n + 1]["start"] - w["end"] if n + 1 < len(words) else 9
            if antes < 0.15 or despues < 0.15: continue
        if norm(w["w"]) in MULETILLAS:
            q0, q1 = w["start"] - 0.02, w["end"] + 0.02
            nuevo = []
            for a, b in tramos:
                if b <= q0 or a >= q1: nuevo.append([a, b]); continue
                if a < q0: nuevo.append([a, q0])
                if b > q1: nuevo.append([q1, b])
            tramos = nuevo
    return tramos


def afinar(wav, words, tramos, formato="vertical"):
    db, x, sr, paso = energia(wav)
    v = es_voz(db)
    pmax, pdeja = (0.32, 0.12) if formato == "vertical" else (0.45, 0.18)
    tramos, rep = repeticiones_largas(words, tramos)
    tramos, fi = falsos_inicios(words, tramos)
    fi = fi + rep
    tramos = muletillas(words, tramos)
    out = []
    for a, b in tramos:
        trozos = tramos_de_voz(v, paso, a, b, pmax, pdeja)
        # red de seguridad: ninguna palabra de Whisper dentro del tramo se queda fuera entera por la energía
        for w in words:
            m = (w["start"] + w["end"]) / 2
            if not (a <= m <= b) or any(s <= m <= e for s, e in trozos) or w["end"] - w["start"] > 0.8: continue
            trozos.append([max(a, w["start"] - 0.05), min(b, w["end"] + 0.10)])
        # y ningún trozo acaba antes que su última palabra (la sílaba final suele ir 10 dB más baja: «Insta-gram»)
        for t in trozos:
            for w in words:
                if t[0] <= (w["start"] + w["end"]) / 2 <= t[1] and w["end"] - w["start"] <= 0.8:
                    t[1] = max(t[1], min(b, w["end"] + 0.08))
        out.extend(trozos)
    juntos = []
    for a, b in sorted(out):
        if juntos and a <= juntos[-1][1] + 0.01: juntos[-1][1] = max(juntos[-1][1], b)
        else: juntos.append([a, b])
    mitades = [(w["start"] + w["end"]) / 2 for w in words]
    final = []
    for a, b in juntos:
        a, b = cruce_cero(x, sr, a), cruce_cero(x, sr, b)
        if b - a < 0.25 and not any(a <= m <= b for m in mitades): continue
        if final and a - final[-1][1] < 0.04: final[-1][1] = b
        else: final.append([round(a, 3), round(b, 3)])
    return final, {"falsos_inicios": len(fi), "antes": round(sum(b - a for a, b in tramos), 2), "despues": round(sum(b - a for a, b in final), 2)}


if __name__ == "__main__":
    # Modo skill: python afinar_cortes.py --keep trabajo/keep.json --audio trabajo/audio16k.wav --words trabajo/words-raw.json [--formato horizontal]
    # reescribe keep.json («segments») afinado y guarda el original en keep.antes-de-afinar.json
    if "--keep" in sys.argv:
        g = lambda k, d=None: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
        kf = g("--keep"); K = json.load(open(kf, encoding="utf-8"))
        W = json.load(open(g("--words"), encoding="utf-8"))["words"]
        f, info = afinar(g("--audio"), W, K["segments"], g("--formato", "vertical"))
        json.dump(K, open(kf.replace(".json", ".antes-de-afinar.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        K["segments"] = f; json.dump(K, open(kf, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"afinado: {info['antes']} s → {info['despues']} s · {info['falsos_inicios']} falsos inicios fuera · {len(f)} tramos")
        sys.exit(0)
    wav, words_f, tramos_f = sys.argv[1:4]
    W = json.load(open(words_f, encoding="utf-8"))["words"]
    T = json.load(open(tramos_f, encoding="utf-8"))
    T = T.get("tramos", T)
    f, info = afinar(wav, W, T, sys.argv[4] if len(sys.argv) > 4 else "vertical")
    print(json.dumps({"tramos": f, **info}, ensure_ascii=False))
