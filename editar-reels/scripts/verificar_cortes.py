"""Control de los cortes ANTES de renderizar (blindaje 28-10-2026). cut.py lo lanza solo; también se puede lanzar a mano.

  python verificar_cortes.py --work trabajo --keep trabajo/keep.json [--modelo turbo] [--cpu] [--rapido]

Tres controles; si alguno falla, PARA (código 3) con una lista corta:
  1. BORDES: ningún corte cae sobre la voz ni dentro de una palabra (energía del audio en cada borde). Dice el segundo y la palabra.
  2. ESCUCHA LITERAL del keep (escucha_literal.py --keep): no queda charla de antes de empezar, ningún intento descartado
     (se queda siempre el ÚLTIMO), ningún «eh» ni voz que Whisper no escribió.
  3. LO QUE SUENA: junta el audio que se queda (igual que el corte final), lo vuelve a transcribir en modo literal (entero y cada
     empalme por separado) y lo compara con lo previsto. Para si oye: una frase o palabra repetida, un «eh», una frase de reinicio,
     una palabra partida o comida en un empalme, o una pausa de más de 0,8 s.
     --rapido: solo 1 y 2 (sin Whisper). No lo uses antes de la v1.
Si algo está bien después de ESCUCHARLO: en keep.json, "escucha_ok": [segundos del vídeo CORTADO] (o "literal_ok": [segundos de
la toma] para el control 2). Deja trabajo/verificacion-cortes.md y .json.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, difflib, json, os, re, subprocess, sys, wave
import numpy as np
import comun
from comun import Bloqueo, aviso, lee_json, norm_txt as norm

ap = argparse.ArgumentParser()
ap.add_argument("--work", default="trabajo")
ap.add_argument("--keep", default=None)
ap.add_argument("--modelo", default="turbo")
ap.add_argument("--cpu", action="store_true")
ap.add_argument("--rapido", action="store_true", help="solo bordes y escucha literal (sin volver a transcribir)")
ap.add_argument("--guion", default=None)
ap.add_argument("--primera", default=None)
ap.add_argument("--pausa-max", type=float, default=0.8)
ap.add_argument("--permitir", action="store_true", help="avisar sin parar (solo si lo has ESCUCHADO)")
a = ap.parse_args()
P = lambda f: os.path.join(a.work, f)
kf = a.keep or P("keep.json")
K = lee_json(kf, {}) or {}
SEG = [(float(s), float(e)) for s, e in K.get("segments", [])]
if not SEG:
    raise Bloqueo(f"{kf} no tiene «segments».")
OKC = [float(x) for x in K.get("escucha_ok", [])]
errores, avisos = [], []

# ------------------------------------------------------------------------------------------------ audio
with wave.open(P("audio16k.wav")) as wf:
    SR, nfr_, ch = wf.getframerate(), wf.getnframes(), wf.getnchannels()
    X = np.frombuffer(wf.readframes(nfr_), dtype=np.int16).astype(np.float32) / 32768
if ch > 1:
    X = X.reshape(-1, ch).mean(1)
HOP, WIN = int(SR * 0.01), int(SR * 0.03)
n = max(0, (len(X) - WIN) // HOP)
DB = 20 * np.log10(np.maximum(1e-6, np.sqrt((X[np.arange(n)[:, None] * HOP + np.arange(WIN)[None, :]] ** 2).mean(1))))
SUELO = float(np.percentile(DB[DB > -100] if (DB > -100).sum() > 100 else DB, 10))
# voz en el borde: 15 dB bajo la voz fuerte, pero nunca a menos de 14 dB del ruido de fondo (móvil con ruido: 28-10, IMG_4386)
U_BORDE = max(float(np.percentile(DB, 90)) - 15, SUELO + 14)
DUR = len(X) / SR


def e_borde(t):
    i0, i1 = max(0, int((t - 0.0225) * SR)), int((t + 0.0225) * SR)
    s = X[i0:i1]
    return 20 * np.log10(max(1e-6, float(np.sqrt(np.mean(s ** 2))))) if len(s) else -99.0


if not os.path.isfile(P("words-literal.json")) and os.path.isfile(P("words-raw.json")):
    # sin escucha literal: se lanza aquí mismo (antes se paraba pidiendo el paso)
    _v = ", ".join(sorted({w["w"].strip(".,¿?¡!") for w in (lee_json(P("words-raw.json"), {}) or {}).get("words", []) if w["w"][:1].isupper()}))[:300]
    print("Falta la escucha literal (words-literal.json): la hago ahora…")
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "transcribe.py"), "--audio", P("audio16k.wav"),
                    "--out", P("words-literal.json"), "--literal", "--vocab", _v] + (["--cpu"] if a.cpu else []), check=False)
RAW = (lee_json(P("words-raw.json"), {}) or {}).get("words", [])
LIT = (lee_json(P("words-literal.json"), {}) or {}).get("words", [])

# ------------------------------------------------------------------------------------------------ 1 · bordes
for k, (s, e) in enumerate(SEG):
    if e <= s:
        errores.append(f"tramo {k + 1} al revés o vacío ({s:.2f}–{e:.2f} s)")
        continue
    for t, lado in ((s, "inicio"), (e, "final")):
        if t <= 0.05 or t >= DUR - 0.05:
            continue
        en = e_borde(t)
        dentro = [w for w in RAW + LIT if w["start"] + 0.04 < t < w["end"] - 0.04]
        # una palabra que Whisper estira sobre un silencio no cuenta: solo si en el borde hay voz de verdad
        if en > U_BORDE:
            pal = dentro[0]["w"] if dentro else ""
            errores.append(f"corte sobre la voz en {t:.2f} s ({lado} del tramo {k + 1}){f', dentro de «{pal}»' if pal else ''}: "
                           f"{en:.0f} dB (voz ≥ {U_BORDE:.0f}). Muévelo al silencio más cercano")
        elif dentro and en > SUELO + 14:
            avisos.append(f"borde en {t:.2f} s dentro de «{dentro[0]['w']}» con algo de voz ({en:.0f} dB): escúchalo")

# ------------------------------------------------------------------------------------------------ 2 · escucha literal del keep
cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "escucha_literal.py"), "--work", a.work, "--keep", kf]
if a.guion:
    cmd += ["--guion", a.guion]
if a.primera:
    cmd += ["--primera", a.primera]
r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
if r.returncode == comun.CODIGO_BLOQUEO:
    for l in r.stdout.splitlines():
        if l.strip().startswith("✗"):
            errores.append("escucha literal: " + l.strip()[2:])
    if not any(e.startswith("escucha literal") for e in errores):
        errores.append("escucha literal: " + (r.stderr.strip().splitlines() or ["falló"])[-1])
elif r.returncode != 0:
    errores.append("la escucha literal no ha podido terminar: " + (r.stderr.strip().splitlines() or ["?"])[-1])
else:
    for l in r.stdout.splitlines():
        if l.strip().startswith("⚠"):
            avisos.append("escucha literal: " + l.strip()[2:])

# ------------------------------------------------------------------------------------------------ 3 · volver a escuchar lo que se queda
oido, empalmes = [], []
if not a.rapido:
    trozos, offs, t = [], [], 0.0
    f = int(0.012 * SR)
    for s, e in SEG:
        x = X[int(s * SR):int(e * SR)].copy()
        if len(x) > 2 * f:
            x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
        offs.append(t); t += len(x) / SR
        trozos.append(x)
    kept = np.concatenate(trozos) if trozos else np.zeros(1, np.float32)
    os.makedirs(P("verificacion"), exist_ok=True)
    with wave.open(P(os.path.join("verificacion", "audio-que-se-queda16k.wav")), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(kept, -1, 1) * 32767).astype(np.int16).tobytes())
    juntas = offs[1:]
    a_toma = lambda tc: next((SEG[i][0] + tc - offs[i] for i in range(len(SEG)) if offs[i] - 1e-6 <= tc <= offs[i] + SEG[i][1] - SEG[i][0] + 1e-6), None)

    M = comun.whisper(a.modelo, cpu=a.cpu)
    dev = M.dispositivo
    PROMPT = "Eh... este, o sea, eh, la, la skill. Bueno, eh, vamos, vamos a ver. Mmm, vale, así que, así que lo hago."

    def oir(x):
        r = M.transcribe(x.astype(np.float32), language="es", word_timestamps=True, condition_on_previous_text=False, temperature=0,
                         initial_prompt=PROMPT)
        out = []
        for sg in r["segments"]:
            if sg.get("no_speech_prob", 0) > 0.6 and sg.get("avg_logprob", 0) < -1.0:
                continue
            out += [{"w": w["word"].strip(), "start": w["start"], "end": w["end"], "p": w.get("probability", 0)} for w in sg.get("words", []) if w["word"].strip()]
        return out

    def voz(t0, t1):
        s = kept[max(0, int(t0 * SR)):max(int(t1 * SR), int(t0 * SR) + 320)]
        if len(s) < 320:
            return -99
        fr = s[:len(s) // 320 * 320].reshape(-1, 320)
        return float(20 * np.log10(np.sqrt((fr ** 2).mean(1)).max() + 1e-9))

    print(f"Vuelvo a escuchar {len(kept) / SR:.1f} s de audio que se queda ({len(SEG)} tramos, {len(juntas)} empalmes) · Whisper {a.modelo} · {dev}")
    oido = [w for w in oir(kept) if voz(w["start"], w["end"]) > SUELO + 8]
    ECO = set(norm(x) for x in PROMPT.split())
    MUL = {"eh", "ehh", "ehm", "em", "emm", "mm", "mmm", "uh", "um", "ah", "aa", "eeh", "hmm"}
    REPE_OK = {"no", "si", "muy", "ja", "je", "bla", "pum", "tic", "toc"}
    REINICIO = [tuple(x.split()) for x in ("vuelvo a empezar", "empiezo de nuevo", "me equivoque", "me he equivocado", "lo repito",
                                           "me trabe", "me lie", "me he liado", "tres dos uno", "otra toma", "estoy grabando")]
    perd = lambda tc: any(abs(tc - x) <= 0.6 for x in OKC)

    def fallo(tc, txt):
        if perd(tc):
            return
        src = a_toma(tc)
        errores.append(f"{tc:.2f} s del corte (toma {src:.2f} s): {txt}" if src is not None else f"{tc:.2f} s del corte: {txt}")

    T = [norm(w["w"]) for w in oido]
    # cada empalme se escucha también SOLO (±1 s): sirve para confirmar o descartar lo que oye la pasada entera
    TRJ = {tj: oir(kept[int(max(0.0, tj - 1.0) * SR):int(min(len(kept) / SR, tj + 1.0) * SR)]) for tj in juntas}

    def confirmado(t, toks):
        """Una repetición junto a un empalme solo cuenta si la escucha del empalme SOLO también la oye (Whisper a veces duplica)."""
        tj = next((x for x in juntas if abs(t - x) < 1.2), None)
        if tj is None:
            return True
        o = [norm(w["w"]) for w in TRJ[tj]]
        L = len(toks)
        return any(o[k:k + L] == toks and o[k + L:k + 2 * L] == toks for k in range(len(o)))

    # 3a · repeticiones seguidas (una palabra o una frase de hasta 8 palabras dicha dos veces)
    i = 0
    while i < len(T):
        hit = 0
        for L in range(8, 0, -1):
            if i + 2 * L <= len(T) and T[i:i + L] == T[i + L:i + 2 * L] and all(T[i:i + L]) and len("".join(T[i:i + L])) >= 2:
                if L == 1 and T[i] in REPE_OK:
                    continue
                hit = L
                break
        if hit and not confirmado(oido[i]["start"], T[i:i + hit]):
            avisos.append(f"{oido[i]['start']:.2f} s del corte: la escucha entera oye «{' '.join(w['w'] for w in oido[i:i + hit])}» dos veces, "
                          "pero el empalme escuchado solo, una: escúchalo")
            i += hit
        elif hit:
            fallo(oido[i]["start"], f"se oye «{' '.join(w['w'] for w in oido[i:i + hit])}» dos veces seguidas: quita el primer intento")
            i += hit
        else:
            i += 1
    # 3b · reintentos con algo en medio («para pasar al modo… para pasar al modo Code»): 3+ palabras iguales a menos de 5 palabras
    for L in (5, 4, 3):
        for i in range(len(T) - L):
            if not all(T[i:i + L]) or sum(len(x) for x in T[i:i + L]) < 8:
                continue
            for j in range(i + L + 1, min(len(T) - L + 1, i + L + 6)):
                if T[j:j + L] == T[i:i + L] and oido[j]["start"] - oido[i]["start"] < 8:
                    if re.search(r"(?<!\.)[.?!]$", oido[i + L - 1]["w"].strip()):
                        break   # la primera vez cerró frase («lo va a agregar. … sí que va a agregar»): se repite a propósito
                    if oido[j - 1]["w"].strip().endswith(",") and j + L < len(T) and i + L < len(T) and T[i + L] != T[j + L]:
                        break   # enumeración («estilo de marca, estilo de composiciones»)
                    fallo(oido[i]["start"], f"«{' '.join(w['w'] for w in oido[i:i + L])}» se repite enseguida: ¿falso inicio que se quedó?")
                    break
    # 3c · muletillas y frases de reinicio
    for k, w in enumerate(oido):
        if T[k] in MUL:
            fallo(w["start"], f"se oye una muletilla «{w['w']}»")
        if w["w"].strip().endswith("-"):
            fallo(w["start"], f"palabra a medias «{w['w']}»")
    for k in range(len(T)):
        for m in REINICIO:
            if tuple(T[k:k + len(m)]) == m:
                fallo(oido[k]["start"], f"se oye «{' '.join(m)}»: ¿intento fallido que se quedó?")
    # 3d · cada empalme escuchado por separado: palabra partida, comida o rara justo en el corte
    previstas = [w for w in (LIT or RAW) if any(s <= (w["start"] + w["end"]) / 2 <= e for s, e in SEG) and norm(w["w"]) not in MUL]
    prev_toks = [norm(w["w"]) for w in previstas]
    parecida = lambda x, ys: any(x == y or (len(x) >= 3 and len(y) >= 3 and (difflib.SequenceMatcher(None, x, y).ratio() >= 0.6 or x.startswith(y) or y.startswith(x))) for y in ys)
    for tj in juntas:
        a0, a1 = max(0.0, tj - 1.0), min(len(kept) / SR, tj + 1.0)
        tr = TRJ[tj]
        cerca_oido = [norm(w["w"]) for w in oido if abs((w["start"] + w["end"]) / 2 - tj) < 1.5]
        src = a_toma(tj - 0.01)
        cerca_prev = [norm(w["w"]) for w in previstas if src is not None and abs((w["start"] + w["end"]) / 2 - src) < 2.0] + \
                     [norm(w["w"]) for w in previstas if a_toma(tj + 0.01) is not None and abs((w["start"] + w["end"]) / 2 - a_toma(tj + 0.01)) < 2.0]
        raras = []
        for w in tr:
            m = (w["start"] + w["end"]) / 2 + a0
            x = norm(w["w"])
            if abs(m - tj) > 0.35 or not x or x in ECO and w["p"] < 0.5:
                continue
            if x in MUL or w["w"].endswith("-") or (w["p"] < 0.3 and not parecida(x, cerca_prev + cerca_oido)):
                raras.append(w)
        empalmes.append({"t": round(tj, 2), "oido": " ".join(w["w"] for w in tr)})
        if raras:
            fallo(tj, f"en el empalme suena «{' '.join(w['w'] for w in raras)}» (p={min(w['p'] for w in raras):.2f}): ¿palabra partida o muletilla? Escúchalo")
    # 3e · palabras previstas que no se oyen (comidas por un corte) y palabras que suenan junto a un corte sin estar previstas
    for op, i0, i1, j0, j1 in difflib.SequenceMatcher(None, prev_toks, T, autojunk=False).get_opcodes():
        if op in ("insert", "replace"):
            for k in range(j0, j1):
                x, w = T[k], oido[k]
                tj = next((t for t in juntas if abs((w["start"] + w["end"]) / 2 - t) < 0.5), None)
                if tj is None or len(x) < 3 or x in ECO:
                    continue
                cerca = [norm(v["w"]) for v in previstas for lado in (-0.01, 0.01)
                         if a_toma(tj + lado) is not None and abs((v["start"] + v["end"]) / 2 - a_toma(tj + lado)) < 2.5]
                if parecida(x, cerca):
                    continue
                if any(norm(v["w"]) == x for v in TRJ[tj]):   # el empalme escuchado solo también lo oye
                    fallo(tj, f"junto al corte suena «{w['w']}», que no estaba en lo previsto: ¿resto de un intento o de una palabra? Escúchalo")
        if op not in ("delete", "replace"):
            continue
        for k in range(i0, i1):
            x = prev_toks[k]
            if len(x) < 3 or parecida(x, T[max(0, j0 - 2):j1 + 2]):
                continue
            w = previstas[k]
            m = (w["start"] + w["end"]) / 2
            seg = next((q for q, (s, e) in enumerate(SEG) if s <= m <= e), None)
            if seg is None:
                continue
            s, e = SEG[seg]
            cerca_borde = min(m - s, e - m) < 0.6
            tc = offs[seg] + m - s
            if cerca_borde:
                fallo(tc, f"no se oye «{w['w']}» junto a un corte: ¿se la come el corte? (toma {m:.2f} s)")
            else:
                avisos.append(f"{tc:.2f} s: no se oye «{w['w']}» (toma {m:.2f} s): puede ser Whisper; escúchalo")
    # 3g · golpes de voz cortos escuchados SOLOS (Whisper esconde «Ahora es-… Ahora imagina» también en el audio cortado):
    #      un golpe corto seguido de otro que empieza igual = falso inicio que se quedó
    hop = int(SR * 0.01)
    nk = max(0, (len(kept) - 480) // hop)
    dbk = 20 * np.log10(np.maximum(1e-6, np.sqrt((kept[np.arange(nk)[:, None] * hop + np.arange(480)[None, :]] ** 2).mean(1)))) if nk else np.zeros(0)
    if len(dbk):
        on = dbk > max(SUELO + 10, float(np.percentile(dbk, 95)) - 26)
        golpes, ini, hueco = [], None, 0
        for k, v in enumerate(on):
            if v:
                ini = k if ini is None else ini; hueco = 0
            elif ini is not None:
                hueco += 1
                if hueco >= 9:   # 90 ms sin voz separan dos golpes
                    golpes.append((ini * 0.01, (k - hueco + 1) * 0.01)); ini = None; hueco = 0
        if ini is not None:
            golpes.append((ini * 0.01, nk * 0.01))
        for (g0, g1), (h0, h1) in zip(golpes, golpes[1:]):
            if g1 - g0 > 1.6 or h0 - g1 > 0.8 or g1 - g0 < 0.15:
                continue
            WA = oir(kept[max(0, int((g0 - 0.08) * SR)):int((g1 + 0.08) * SR)])
            if not WA:
                continue
            cerrada = WA[-1]["w"].strip().endswith((".", "?", "!")) and not WA[-1]["w"].strip().endswith(("...", "…"))
            A = [x for x in (norm(w["w"]) for w in WA) if x]
            if cerrada or not A or len(A) > 3:
                continue   # «para tus carruseles.» es una frase entera, no un arranque
            B = [x for x in (norm(w["w"]) for w in oir(kept[max(0, int((h0 - 0.08) * SR)):int((min(h1, h0 + 2.5) + 0.08) * SR)])) if x]
            mismo = bool(B) and A[0] == B[0] and (len(A[0]) >= 3 or A[:2] == B[:2]) and (len(A) < 3 or A[:2] == B[:2])
            if mismo:
                fallo(g0, f"golpe de voz «{' '.join(A)}» y enseguida «{' '.join(B[:4])}…»: falso inicio que se quedó (se queda el último)")
    # 3f · pausas largas dentro del audio que se queda
    for k in range(len(oido) - 1):
        g0, g1 = oido[k]["end"], oido[k + 1]["start"]
        if g1 - g0 > a.pausa_max and voz(g0 + 0.05, g1 - 0.05) < SUELO + 14:
            fallo(g0, f"{g1 - g0:.2f} s de silencio entre «{oido[k]['w']}» y «{oido[k + 1]['w']}»: quítalo (afinar_cortes.py)")
    if oido and oido[0]["start"] > 0.6:
        fallo(0.0, f"el reel empieza con {oido[0]['start']:.2f} s sin voz")

# ------------------------------------------------------------------------------------------------ informe
res = {"keep": kf, "errores": errores, "avisos": avisos, "oido": " ".join(w["w"] for w in oido), "empalmes": empalmes, "ok": not errores,
       "segments": [list(x) for x in SEG],
       # lo que SUENA tras los cortes, con tiempos del vídeo cortado: cut.py lo usa para words.json (subtítulos exactos)
       "palabras": [{"w": w["w"], "start": round(w["start"], 3), "end": round(w["end"], 3), "p": round(w.get("p", 0), 3)} for w in oido]}
json.dump(res, open(P("verificacion-cortes.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
md = [f"# Control de cortes · {'✓ LIMPIO' if not errores else f'✗ {len(errores)} fallos'}", ""] + [f"- ✗ {e}" for e in errores] + \
     [f"- ⚠ {v}" for v in avisos] + (["", "## Lo que suena tras los cortes", "", res["oido"]] if oido else [])
open(P("verificacion-cortes.md"), "w", encoding="utf-8").write("\n".join(md))
for v in avisos:
    print("  ⚠ " + v)
if oido:
    print("\nLO QUE SUENA:\n  " + res["oido"])
if errores and not a.permitir:
    raise Bloqueo(f"Los cortes NO están limpios ({len(errores)} fallos). Detalle en trabajo/verificacion-cortes.md", errores[:15])
print(f"\n✓ Cortes limpios: {len(SEG)} tramos, bordes en silencio, escucha literal sin restos" + ("" if a.rapido else ", re-escuchado sin repeticiones ni palabras partidas"))
