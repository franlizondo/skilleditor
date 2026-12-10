"""Pasada 1B · Cortar pausas y tomas falsas y recalcular words.json en la línea de tiempo nueva.

  python cut.py --work trabajo --keep trabajo/keep.json [--enc auto] [--words-only] [--fps 0]

keep.json (lo propone escucha_literal.py, lo afina afinar_cortes.py y lo aprueba el humano):
{
  "segments": [[2.70, 7.57], [8.14, 14.79]],     ← tramos que SE QUEDAN (segundos del original)
  "fixes": {"CloudCode": "Claude Code", ".5.": null},   ← correcciones de palabras (null = borrar esa palabra exacta)
  "escucha_ok": [12.4]                            ← (opcional) segundos del corte ya ESCUCHADOS y buenos
}
Blindaje 28-10-2026:
  · ANTES de renderizar pasa verificar_cortes.py (bordes en silencio + escucha literal + re-escucha de lo que se queda) y PARA
    (código 3) si algo falla. --sin-verificar solo a sabiendas (avisa en grande).
  · fps: los de vertical.mp4 (los decidió prepare.py; por defecto 60). Antes eran 30 fijos.
  · fixes: también con puntuación pegada y sin mayúsculas («Cloud,» → «Claude,»); las de borrar (null) solo la palabra exacta.
  · words.json: si la pasada normal de Whisper puso palabras de un tramo en el intento descartado («Yo he hecho» de «yo he hecho
    editor rush»), ese tramo se rellena con lo que oyó la escucha literal (si no, faltarían en los subtítulos).
  · Al final cuenta los fotogramas de cut.mp4 y preview.mp4: si no son los esperados, para.
Salida: cut.mp4 (máster), preview.mp4 (1080×1920 ligera), words.json (el reloj de todo el proyecto).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, difflib, hashlib, json, os, re, subprocess, sys
import comun
from comun import Bloqueo, add_enc_args, aviso, enc_mode, info_video, lee_json, norm_txt, probe, venc

ap = argparse.ArgumentParser()
ap.add_argument("--work", default="trabajo")
ap.add_argument("--keep", required=True)
ap.add_argument("--fps", type=int, default=0, help="0 = los de vertical.mp4 (recomendado)")
add_enc_args(ap)
ap.add_argument("--words-only", action="store_true")
ap.add_argument("--sin-verificar", action="store_true", help="NO pasar el control de cortes (solo a sabiendas)")
ap.add_argument("--sin-literal-en-words", action="store_true", help="no rellenar words.json con la escucha literal")
ap.add_argument("--guion", default=None, help="se pasa al control de cortes")
ap.add_argument("--primera", default=None, help="primera frase del guion (se pasa al control de cortes)")
a = ap.parse_args()
P = lambda f: os.path.join(a.work, f)

cfg = json.load(open(a.keep, encoding="utf-8"))
FPS = a.fps or (probe(P("vertical.mp4"))[2] if os.path.isfile(P("vertical.mp4")) else comun.fps_proyecto(a.work, 60))
snap = lambda t: round(t * FPS) / FPS
KEEP = [(snap(s), snap(e)) for s, e in cfg["segments"]]
FIX = cfg.get("fixes", {})
FIX_L = {k.lower(): v for k, v in FIX.items()}

# ------------------------------------------------------------------------------------------------ control de cortes (obligatorio)
if not a.words_only:
    if a.sin_verificar:
        aviso("SIN CONTROL DE CORTES (--sin-verificar): pueden colarse falsos inicios, «eh» o cortes a mitad de palabra. No lo entregues sin escucharlo.")
    else:
        huella = hashlib.sha256(json.dumps([cfg.get("segments"), cfg.get("escucha_ok", []), cfg.get("literal_ok", [])]).encode()).hexdigest()[:16]
        prev = lee_json(P("verificacion-cortes.json"), {}) or {}
        if prev.get("ok") and prev.get("huella") == huella:
            print("✓ control de cortes ya pasado con este keep (verificacion-cortes.json)")
        else:
            cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "verificar_cortes.py"), "--work", a.work, "--keep", a.keep]
            if a.guion:
                cmd += ["--guion", a.guion]
            if a.primera:
                cmd += ["--primera", a.primera]
            r = subprocess.run(cmd)
            if r.returncode != 0:
                raise Bloqueo("No corto: el control de cortes ha encontrado fallos (lista arriba y en trabajo/verificacion-cortes.md).",
                              ["Corrige keep.json (o, si lo has ESCUCHADO y está bien, añade el segundo a \"escucha_ok\") y vuelve a lanzar cut.py."])
            d = lee_json(P("verificacion-cortes.json"), {}) or {}
            d["huella"] = huella
            json.dump(d, open(P("verificacion-cortes.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


# marcas que Whisper escribe mal y se corrigen solas en words.json (diccionario de comun.py). "marcas_auto": false en keep.json lo apaga.
MARCA_AUTO = {}
if cfg.get("marcas_auto", True):
    for bien, malas in comun.MARCAS.items():
        for m_ in malas:
            if " " not in m_ and m_.lower() != bien.lower():
                MARCA_AUTO[m_.lower()] = bien
    MARCA_AUTO.update({"claudecode": "Claude Code", "cloudcode": "Claude Code"})


def corrige(txt):
    """fixes con puntuación pegada y sin mayúsculas. Devuelve None si la palabra se borra."""
    if txt in FIX:
        return FIX[txt]
    m = re.match(r"^([¿¡«\"(]*)(.*?)([.,;:!?…»\")]*)$", txt)
    pre, core, post = m.groups() if m else ("", txt, "")
    if core.lower() in MARCA_AUTO and core not in FIX:
        return pre + MARCA_AUTO[core.lower()] + post
    for clave in (core, core.lower()):
        if clave in FIX or clave in FIX_L:
            v = FIX.get(clave, FIX_L.get(clave))
            if v is None:   # borrar: solo la palabra exacta (con o sin su puntuación), nunca todas las «y» del reel
                return None if clave == core else txt
            return pre + v + post
    return txt


# Cada palabra va al tramo con el que más se solapa (nunca por el punto medio: se pierden palabras cortas).
raw = json.load(open(P("words-raw.json"), encoding="utf-8"))["words"]
lit = (lee_json(P("words-literal.json"), {}) or {}).get("words", [])
MUL = {"eh", "ehh", "ehm", "em", "emm", "mm", "mmm", "uh", "um", "ah", "aa", "eeh", "hmm"}


def asigna(lista, s, e):
    out = []
    for w in lista:
        o = min(w["end"], e) - max(w["start"], s)
        if o <= 0 or o < min(0.15, 0.5 * (w["end"] - w["start"])):
            continue
        out.append(w)
    return out


offs, t = [], 0.0
for s, e in KEEP:
    offs.append(t); t += e - s
words, rellenos = [], []
VER = lee_json(P("verificacion-cortes.json"), {}) or {}
OIDO = VER.get("palabras") if VER.get("ok") and [list(map(float, x)) for x in VER.get("segments", [])] == [list(map(float, x)) for x in cfg["segments"]] else None
if OIDO:
    # words.json = lo que SUENA tras los cortes (re-escucha de verificar_cortes.py), con los tiempos del vídeo cortado
    # (se pasan a la rejilla de fotogramas: los tramos se pegaron a 1/fps)
    escala = t / max(1e-6, sum(e - s for s, e in cfg["segments"]))
    for w in OIDO:
        if norm_txt(w["w"]) in MUL:
            continue
        txt = corrige(w["w"])
        if txt is not None:
            words.append({"w": txt, "start": round(w["start"] * escala, 3), "end": round(w["end"] * escala, 3)})
    print("words.json sale de lo que suena tras los cortes (re-escucha del control de cortes)")
for i, (s, e) in enumerate(KEEP if not OIDO else []):
    mias = [w for w in raw if max(range(len(KEEP)), key=lambda k: min(w["end"], KEEP[k][1]) - max(w["start"], KEEP[k][0])) == i]
    mias = asigna(mias, s, e)
    if lit and not a.sin_literal_en_words:
        li = [w for w in asigna(lit, s, e) if norm_txt(w["w"]) not in MUL and not w["w"].strip().endswith("-")]
        A = [norm_txt(w["w"]) for w in sorted(mias, key=lambda w: w["start"])]
        B = [norm_txt(w["w"]) for w in li]
        pare = lambda x, y: x == y or (len(x) >= 3 and len(y) >= 3 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.6)
        difs = []
        for op, i0, i1, j0, j1 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            if op == "replace" and i1 - i0 == j1 - j0 and all(pare(A[i0 + k], B[j0 + k]) for k in range(i1 - i0)):
                continue   # misma palabra escrita distinto («Hicksfield»/«Higgsfield»): vale la normal
            difs.append(f"«{' '.join(A[i0:i1])}» → «{' '.join(B[j0:j1])}»")
        # orden o palabras distintas: la pasada normal ha mezclado intentos («creas contenido para marcas Si quieres»)
        if li and difs:
            rellenos.append(f"tramo {i + 1} ({s:.2f}–{e:.2f} s): " + "; ".join(difs[:4]))
            mias = li
    for w in mias:
        txt = corrige(w["w"])
        if txt is None:
            continue
        words.append({"w": txt, "start": round(max(w["start"], s) - s + offs[i], 3), "end": round(min(w["end"], e) - s + offs[i], 3)})
words.sort(key=lambda w: w["start"])
# 30-10 números: en los subtítulos los números van SIEMPRE en cifras («Dos,» → «2,», «dos mil veintiséis» → «2026», «diecisiete
# dólares» → «17$», «por ciento» → «%» aparte). comun.numeros_a_cifras une cada número en UNA palabra (inicio de la primera, final
# de la última). Solo en cortes NUEVOS: si ya hay un words.json de antes (sin «numeros_en_cifras»), frases.txt y las notas del
# panel apuntan a sus palabras por posición (docs/modo-panel.md) y no se toca. "numeros_auto": true/false en keep.json manda siempre.
_previo = lee_json(P("words.json"), None)
_antiguo = isinstance(_previo, dict) and bool(_previo.get("words")) and "numeros_en_cifras" not in _previo
NUMEROS = cfg.get("numeros_auto", not _antiguo)
cambios_num = []
if NUMEROS:
    words = comun.numeros_a_cifras(words, cambios_num)
else:
    comun.numeros_a_cifras(words, cambios_num)
json.dump({"duration": round(t, 3), "fps": FPS, "segments": KEEP, "numeros_en_cifras": bool(NUMEROS), "words": words},
          open(P("words.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"duración → {t:.2f} s · {len(KEEP)} tramos · {len(words)} palabras · {FPS} fps")
if NUMEROS and cambios_num:
    print(f"números en cifras ({len(cambios_num)}): " + " · ".join(f"«{a_}» → «{d_}» ({s_:.1f} s)" for a_, d_, s_ in cambios_num[:12])
          + (" …" if len(cambios_num) > 12 else ""))
elif cambios_num:
    aviso(f"Dejo {len(cambios_num)} números sin pasar a cifras (" + ", ".join(f"«{a_}»" for a_, _, _ in cambios_num[:6]) + ") porque "
          + ("keep.json dice \"numeros_auto\": false" if "numeros_auto" in cfg else
             "este proyecto se cortó antes del 30-10 (frases.txt y las notas del panel van con esas palabras)")
          + ". Para pasarlos a cifras: \"numeros_auto\": true en keep.json, vuelve a pasar cut.py y rehaz frases.txt.")
for r_ in rellenos:
    print(f"  words.json: {r_} → uso lo que oyó la escucha literal")
print(" ".join(x["w"] for x in words))
malas = comun.marcas_mal_escritas(" ".join(x["w"] for x in words))
if malas:
    aviso("Marcas mal escritas en words.json (añádelas a «fixes» de keep.json): " + ", ".join(f"«{m}» → {b}" for m, b in malas))
if a.words_only:
    raise SystemExit

W, H, _ = probe(P("vertical.mp4"))
venc_hq = venc("hq", enc_mode(a), W, H, FPS)
venc_lq = venc("lq", enc_mode(a), 1080, 1920, FPS)


def build(out, tail, venc):
    parts, labels = [], ""
    for i, (s, e) in enumerate(KEEP):
        d = e - s
        parts.append(f"[0:v]trim={s}:{e},setpts=PTS-STARTPTS{tail}[v{i}]")
        parts.append(f"[1:a]atrim={s}:{e},asetpts=PTS-STARTPTS,afade=t=in:d=0.012,afade=t=out:st={d - 0.012:.3f}:d=0.012[a{i}]")
        labels += f"[v{i}][a{i}]"
    parts.append(f"{labels}concat=n={len(KEEP)}:v=1:a=1[v][a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", P("vertical.mp4"), "-i", P("audio48k.wav"), "-filter_complex", ";".join(parts),
                    "-map", "[v]", "-map", "[a]", *venc, "-r", str(FPS), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", P(out)], check=True)


def build_rapido(out, venc):
    """30-10 entrada: cada tramo se codifica en su propio ffmpeg (búsqueda exacta -ss + número fijo de fotogramas), varios a la vez,
    el audio aparte (los mismos atrim + fundidos de 12 ms) y al final se unen sin recodificar. En la 5080, toma 02 (7 tramos, 83 s
    a 1080p60): 61 s → ~10 s. La unión es exacta porque cada trozo empieza en fotograma clave y lleva sus fotogramas contados."""
    import tempfile, concurrent.futures as cf
    tmp = tempfile.mkdtemp(prefix="cut-", dir=a.work)
    try:
        def tramo(i):
            s, e = KEEP[i]
            n = round((e - s) * FPS)
            f = os.path.join(tmp, f"v{i:03d}.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, s - 0.25 / FPS):.6f}", "-i", P("vertical.mp4"), "-frames:v", str(n),
                            "-an", *venc, "-r", str(FPS), "-pix_fmt", "yuv420p", "-video_track_timescale", str(FPS * 1000), f], check=True)
            return f
        aud = os.path.join(tmp, "a.m4a")
        partes, labels = [], ""
        for i, (s, e) in enumerate(KEEP):
            partes.append(f"[0:a]atrim={s}:{e},asetpts=PTS-STARTPTS,afade=t=in:d=0.012,afade=t=out:st={e - s - 0.012:.3f}:d=0.012[a{i}]")
            labels += f"[a{i}]"
        partes.append(f"{labels}concat=n={len(KEEP)}:v=0:a=1[a]")
        with cf.ThreadPoolExecutor(max_workers=min(6, len(KEEP) + 1)) as ex:
            fa = ex.submit(subprocess.run, ["ffmpeg", "-v", "error", "-y", "-i", P("audio48k.wav"), "-filter_complex", ";".join(partes),
                                            "-map", "[a]", "-c:a", "aac", "-b:a", "256k", aud], check=True)
            vids = list(ex.map(tramo, range(len(KEEP))))
            fa.result()
        lista = os.path.join(tmp, "lista.txt")
        open(lista, "w", encoding="utf-8").write("".join(f"file '{os.path.basename(v)}'\n" for v in vids))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lista, "-i", aud, "-map", "0:v", "-map", "1:a",
                        "-c", "copy", "-movflags", "+faststart", P(out)], check=True)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def build_o_rapido(out, tail, venc):
    if not tail and os.environ.get("VIEGAS_CUT_CLASICO") != "1":
        try:
            return build_rapido(out, venc)
        except Exception as e:   # cualquier fallo: el camino de siempre
            print(f"(corte rápido no pudo: {e}; uso el de siempre)")
    build(out, tail, venc)


build_o_rapido("cut.mp4", "", venc_hq)
if (W, H) == (1080, 1920):   # 30-10 entrada: con la toma ya en 1080 la vista previa sería el mismo vídeo; se copia (antes 2.º render de ~20 s)
    import shutil
    shutil.copyfile(P("cut.mp4"), P("preview.mp4"))
else:
    build("preview.mp4", ",scale=1080:-2:flags=lanczos", venc_lq)
esperados = sum(round((e - s) * FPS) for s, e in KEEP)
for f in ("cut.mp4", "preview.mp4"):
    i = info_video(P(f))
    if abs(i["fps"] - FPS) > 0.01 or abs(i["fotogramas"] - esperados) > len(KEEP) + 1:
        raise Bloqueo(f"{f} no ha salido bien: {i['fotogramas']} fotogramas a {i['fps']:.2f} fps (esperaba {esperados} a {FPS})",
                      ["¿vertical.mp4 va a otros fps o se cortó? Vuelve a lanzar prepare.py y cut.py."])
print(f"ok → cut.mp4, preview.mp4 ({esperados} fotogramas a {FPS} fps), words.json")
# ningún empalme puede comerse una palabra (cola ≥ 60 ms tras la voz, arranque ≥ 40 ms antes) ni dejar un falso inicio
if not a.sin_verificar:
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "verificar_empalmes.py"), "--fuente", P("audio16k.wav"),
           "--edl", a.keep, "--palabras", P("words-raw.json"), "--salida", P("empalmes")]
    if cfg.get("empalmes_ok"):
        cmd += ["--ok", ",".join(str(x) for x in cfg["empalmes_ok"])]
    if cfg.get("falsos_ok"):
        cmd += ["--ok-falso", ",".join(str(x) for x in cfg["falsos_ok"])]
    print("\nRevisando cada empalme (ninguna palabra cortada)…", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    salida = [l for l in r.stdout.splitlines() if l.strip()]
    if r.returncode == comun.CODIGO_BLOQUEO:
        print("\n".join(salida[-25:]))
        raise Bloqueo("Hay empalmes con palabras cortadas o falsos inicios (lista arriba y en trabajo/empalmes/verificacion-empalmes.md)",
                      ["Mueve ese borde en keep.json al silencio real (analyze.py --rms ini:fin) y vuelve a lanzar cut.py.",
                       "Para una propuesta automática: verificar_empalmes.py … --reparar trabajo/keep-reparado.json (revísala antes de usarla).",
                       "Solo si lo has comprobado y está bien: \"empalmes_ok\": [segundo del vídeo cortado] en keep.json."])
    elif r.returncode != 0:
        aviso("no pude revisar los empalmes: " + (r.stderr or r.stdout)[-300:])
    else:
        print(next((l for l in salida if "Empalmes:" in l), "✓ empalmes revisados").replace("**", ""))
