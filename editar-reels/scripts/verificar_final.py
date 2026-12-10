"""PUERTA FINAL: nada se entrega sin pasar por aquí. mix.py la lanza sola al terminar.

  python verificar_final.py --video "FINAL - tema.mp4" --work trabajo [--sin-transcribir] [--cpu]
  python verificar_final.py --solo-plan --work trabajo        (comprueba trabajo/plan.json ANTES de montar)

Comprueba y PARA (código 3) con una lista corta si algo falla:
  1. Formato: vertical 9:16, a los fps del proyecto (60), con audio, fotogramas = duración × fps.
  2. Duración: la del corte (words.json) ±0,3 s (o la de montaje.json si el CTA alarga el final).
  3. Pantallas negras y tramos congelados de más de 1 s.
  4. Sonido: −14 LUFS ±1 y pico real ≤ −1 dBTP.
  5. Lo que suena (Whisper): sin frases repetidas ni «eh»; los subtítulos dicen lo mismo que la voz y a la vez; marcas bien escritas.
  6. Gráficos (trabajo/montaje.json, lo deja montar.py): titulares de 1,2-1,8 s, sin píldoras apiladas, cada uno visible
     de principio a fin en su capa.
  7. Capas: fotogramas completos y a los fps del proyecto.
  8. La cara: cada 0,1 s, ningún gráfico de la capa de delante la tapa (si algo tapa, que tape la pantalla entera).
  9. Hojas de fotogramas para MIRARLAS antes de entregar: trabajo/hojas/final.jpg y trabajo/hojas/momentos.jpg.
Deja trabajo/verificacion-final.json y .md.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, difflib, json, os, re, subprocess, sys
import numpy as np
import comun
from comun import Bloqueo, aviso, info_video, lee_json, norm_txt as norm

ap = argparse.ArgumentParser()
ap.add_argument("--video", default=None, help="el FINAL (obligatorio salvo con --solo-plan)")
ap.add_argument("--solo-plan", action="store_true", help="comprobar solo trabajo/plan.json, ANTES de construir los gráficos")
ap.add_argument("--work", default="trabajo")
ap.add_argument("--plan", default=None)
ap.add_argument("--front", default=None)
ap.add_argument("--behind", default=None)
ap.add_argument("--matte", default=None)
ap.add_argument("--zooms", default=None)
ap.add_argument("--fps", type=float, default=None, help="fps esperados (por defecto: perfil → video.json → 60)")
ap.add_argument("--lufs", type=float, default=None)
ap.add_argument("--sin-transcribir", action="store_true", help="no escuchar el vídeo (NO para la entrega)")
ap.add_argument("--cpu", action="store_true")
ap.add_argument("--modelo", default="turbo")
a = ap.parse_args()
P = lambda f: os.path.join(a.work, f)
PERF = comun.perfil(a.work)
PLAN_USR = lee_json(a.plan or P("plan.json"), {}) or {}
MONT = lee_json(P("montaje.json"), {}) or {}                     # lo deja montar.py: gráficos con sus segundos, capas y la cara
plan = MONT if MONT.get("graficos") is not None and not a.solo_plan else PLAN_USR
for _k in ("negro_ok", "quieto_ok"):
    plan.setdefault(_k, PLAN_USR.get(_k, []))
capas = plan.get("capas", {}) if isinstance(plan.get("capas"), dict) else {}
base = os.path.dirname(os.path.abspath(a.work))
ruta = lambda r: None if not r else (r if os.path.isabs(r) or os.path.exists(r) else os.path.join(base, r))
front, behind = ruta(a.front), ruta(a.behind)
matte = ruta(a.matte) or (P("matte.mp4") if os.path.isfile(P("matte.mp4")) else None)
zooms = ruta(a.zooms) or (P("zooms.json") if os.path.isfile(P("zooms.json")) else None)
errores, avisos, datos = [], [], {}
fallo = errores.append
TIT = PERF.get("titulares") or {"min": 1.2, "max": 1.8}


def revisa_plan(duracion):
    if not plan.get("graficos"):
        avisos.append("plan.json sin «graficos»: no puedo comprobar los gráficos")
    for g in plan.get("graficos", []):
        if g.get("ini") is None or g.get("fin") is None:
            continue   # anclado a una palabra: los segundos los pone montar.py (se comprueban en montaje.json)
        gid, ini, fin = g.get("id", "?"), float(g.get("ini", 0)), float(g.get("fin", 0))
        if fin <= ini or (duracion and fin > duracion + 0.05):
            fallo(f"gráfico «{gid}» con tiempos imposibles ({ini:.2f}–{fin:.2f} s, el vídeo dura {duracion or 0:.2f})")
        if g.get("tipo") == "titular" and not (TIT["min"] - 0.02 <= fin - ini <= TIT["max"] + 0.02):
            fallo(f"titular «{gid}» dura {fin - ini:.2f} s (tiene que durar {TIT['min']}-{TIT['max']} s: entra, se lee y se va)")
        if g.get("tipo") in ("pildora-marca", "marca") and ini < 3.0 and not g.get("pedido") and not PERF.get("marca_en_gancho"):
            fallo(f"«{gid}»: píldora/marca en el gancho ({ini:.2f} s) sin que se haya pedido")
        if g.get("tipo") == "palabra-detras" and fin - ini < float((PERF.get("detras_cabeza") or {}).get("min_s", 1.2)):
            fallo(f"palabra detrás de la cabeza «{gid}» dura {fin - ini:.2f} s (mínimo 1,2 s: si no, no se lee)")
    pild = sorted((float(g["ini"]), float(g["fin"]), g.get("id")) for g in plan.get("graficos", [])
                  if str(g.get("tipo", "")).startswith("pildora") and g.get("ini") is not None and g.get("fin") is not None)
    for (a0, a1, n0), (b0, b1, n1) in zip(pild, pild[1:]):
        if b0 < a1 - 0.05:
            fallo(f"píldoras apiladas: «{n0}» y «{n1}» a la vez ({b0:.2f} s). Una idea cada vez (o un flujo de nodos)")


if a.solo_plan:
    _W = lee_json(P("words.json"), {}) or {}
    revisa_plan(float(plan.get("duracion") or _W.get("duration") or 0))
    for v in avisos:
        print("  ⚠ " + v)
    if errores:
        raise Bloqueo(f"El plan de gráficos tiene {len(errores)} fallos (corrige trabajo/plan.json antes de construir)", errores)
    print(f"✓ plan de gráficos correcto ({len(plan.get('graficos', []))} gráficos)")
    raise SystemExit(0)
if not a.video:
    raise Bloqueo("Falta --video (el FINAL que hay que comprobar)")

# ------------------------------------------------------------------------------------------------ 1 · formato
iv = info_video(a.video)
# 30-10 velocidad 2: las dos pasadas de ffmpeg sobre el vídeo entero (negros/congelados y sonoridad) arrancan YA, a la vez,
# y se recogen en su apartado. Mismas comprobaciones, mismo vídeo entero; antes iban una detrás de otra (~18 s en la 5080).
_PROC = {
    "negros": subprocess.Popen(["ffmpeg", "-hide_banner", "-i", a.video, "-vf", "scale=270:-2,blackdetect=d=0.1:pic_th=0.97:pix_th=0.08,"
                                "freezedetect=n=-60dB:d=1.0", "-an", "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace"),
    "sonido": subprocess.Popen(["ffmpeg", "-hide_banner", "-i", a.video, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],   # -vn: sin descodificar la imagen
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace"),
}
import threading as _th
_SAL = {}
for _k, _pr in _PROC.items():   # se lee su salida en un hilo (si no, la tubería se llena y ffmpeg se para)
    _h = _th.Thread(target=lambda k=_k, pr=_pr: _SAL.__setitem__(k, pr.communicate()[1]), daemon=True)
    _h.start()
    _PROC[_k] = (_pr, _h)


def _salida(k):
    _PROC[k][1].join()
    return _SAL.get(k, "")
datos["video"] = iv
v_json = lee_json(P("video.json"), {}) or {}
FPS = a.fps or float(PERF.get("fps") if str(PERF.get("fps", "")).replace(".", "").isdigit() else 0) or float(v_json.get("fps") or 60)
if abs(iv["fps"] - FPS) > 0.01:
    fallo(f"va a {iv['fps']:.2f} fps y tiene que ir a {FPS:g} de punta a punta")
if iv["ancho"] * 16 != iv["alto"] * 9:
    fallo(f"no es vertical 9:16 ({iv['ancho']}×{iv['alto']})")
if not iv["audio"]:
    fallo("no tiene sonido")
esp = round(iv["duracion"] * iv["fps"])
if iv["fotogramas"] and abs(iv["fotogramas"] - esp) > max(2, iv["fps"] * 0.1):
    fallo(f"tiene {iv['fotogramas']} fotogramas y por su duración ({iv['duracion']:.2f} s) deberían ser {esp}")
if v_json.get("cadencia") is not None and v_json["cadencia"] < 0.3:
    avisos.append("la cámara se grabó a 30 de movimiento dentro de 60 (cada fotograma repetido): revisar la app de grabación")

# ------------------------------------------------------------------------------------------------ 2 · duración
W = lee_json(P("words.json"), {}) or {}
if plan.get("duracion"):
    if abs(iv["duracion"] - float(plan["duracion"])) > 0.3:
        fallo(f"dura {iv['duracion']:.2f} s y el plan dice {float(plan['duracion']):.2f} s")
elif W.get("duration"):
    d_c = float(W["duration"])
    if iv["duracion"] < d_c - 0.3:
        fallo(f"dura {iv['duracion']:.2f} s y el corte {d_c:.2f} s: se ha perdido el final de la voz")
    elif iv["duracion"] > d_c + 4.0:
        fallo(f"dura {iv['duracion']:.2f} s y el corte {d_c:.2f} s: sobran {iv['duracion'] - d_c:.1f} s (¿una capa más larga?)")
    elif iv["duracion"] > d_c + 0.3:
        avisos.append(f"dura {iv['duracion'] - d_c:.1f} s más que la voz (¿cierre del CTA?). Pon «duracion» en plan.json para comprobarlo exacto")


# ------------------------------------------------------------------------------------------------ 3 · negros y congelados
def dentro(t0, t1, lista):
    return any(t0 >= x - 0.1 and t1 <= y + 0.1 for x, y in lista)


r = _salida("negros")
negros = [(float(x), float(y)) for x, y in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r)]
starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", r)]
ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", r)] + [iv["duracion"]] * 3
quietos = list(zip(starts, ends))
datos.update(negros=negros, congelados=quietos)
for x, y in negros:
    if not dentro(x, y, plan.get("negro_ok", [])):
        fallo(f"pantalla negra de {x:.2f} a {y:.2f} s")
for x, y in quietos:
    if not dentro(x, y, plan.get("quieto_ok", [])):
        fallo(f"imagen congelada de {x:.2f} a {min(y, iv['duracion']):.2f} s ({min(y, iv['duracion']) - x:.1f} s sin cambiar ni un píxel)")

# ------------------------------------------------------------------------------------------------ 4 · sonido
OBJ = a.lufs if a.lufs is not None else float((PERF.get("audio") or {}).get("lufs", -14))
PICO = float((PERF.get("audio") or {}).get("pico_db", -1.0))
r = _salida("sonido")
try:
    I = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1]); TP = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)[-1])
    datos["sonido"] = {"lufs": I, "pico": TP}
    if abs(I - OBJ) > 1.0:
        fallo(f"sonoridad {I:.1f} LUFS (tiene que ser {OBJ:g} ±1): vuelve a pasar mix.py")
    if TP > PICO + 0.05:
        fallo(f"pico real {TP:.1f} dB (máximo {PICO:g} dB)")
except IndexError:
    fallo("no puedo medir el sonido")

# ------------------------------------------------------------------------------------------------ 5 · lo que suena y los subtítulos
CAPS = lee_json(P("captions.json"), None)
extra_marcas = PERF.get("marcas") or {}
textos = [c["text"] for c in CAPS] if isinstance(CAPS, list) else [w["w"] for w in W.get("words", [])]
for mal, bien in comun.marcas_mal_escritas(" ".join(textos), extra_marcas):
    fallo(f"subtítulos: «{mal}» → se escribe «{bien}»")
if isinstance(CAPS, list):
    # 30-10 velocidad 2 (hueco que vio checks.py en una v1 con LISTO): números en LETRAS en los subtítulos («dos mil» → «2000»)
    _camb = []
    comun.numeros_a_cifras([{"w": x["w"], "start": x.get("t", c["start"]), "end": x.get("t", c["end"])}
                            for c in CAPS for x in (c.get("words") or [{"w": t} for t in c["text"].split()])], _camb)
    for antes, despues, seg in _camb[:10]:
        fallo(f"subtítulo con un número en letras «{antes}» en {float(seg):.2f} s → va en cifras «{despues}»")
    # 30-10 velocidad 2: subtítulos de más de 2 líneas, medidos en el navegador (checks_cajas.mjs, lo deja expres.py vistazo)
    _cj = lee_json(P("checks-cajas.json"), None)
    if isinstance(_cj, dict):
        _malas = sorted({round(float(m.get("t", 0)), 2) for m in _cj.get("muestras", []) for c in m.get("cajas", [])
                         if c.get("rol") in ("subtitulo", "keyword") and c.get("visible", True) and int(c.get("lineas") or 0) > 2})
        if _malas:
            fallo("subtítulos de más de 2 líneas en " + ", ".join(f"{t:.2f} s" for t in _malas[:8]) + " (máximo 2: parte la frase en frases.txt)")
    for c in CAPS:
        letras = re.sub(r"[^\wáéíóúñü]", "", c["text"])
        if len(letras) < 3 and not re.search(r"\d", letras) and not letras.isupper():
            fallo(f"subtítulo con letras sueltas «{c['text']}» en {c['start']:.2f} s")
        if c["end"] > iv["duracion"] + 0.05:
            fallo(f"el subtítulo «{c['text']}» acaba en {c['end']:.2f} s, después del final")
if not a.sin_transcribir:
    _WM = comun.whisper(a.modelo, cpu=a.cpu)
    dev = _WM.dispositivo
    audio = _WM.load_audio(a.video)
    vocab = ", ".join(list(comun.MARCAS) + list(extra_marcas))
    # 30-10 velocidad 2: en una ronda solo visual el sonido es EXACTAMENTE el mismo → se reutiliza la escucha anterior (misma
    # huella del audio descodificado, del modelo y del vocabulario). Ahorra cargar Whisper y escuchar (~12 s). Si cambia
    # una sola muestra, se escucha entera otra vez.
    import hashlib as _hl
    _clave = _hl.sha256(audio.tobytes()).hexdigest() + "|" + a.modelo + "|" + vocab + "|v1"
    _cache_oido = P("puerta-oido.json")
    _M = {}

    def _modelo():
        if "M" not in _M:
            _M["M"] = _WM
        return _M["M"]
    res = None
    try:
        _c = json.load(open(_cache_oido, encoding="utf-8"))
        if _c.get("clave") == _clave:
            res = _c["res"]
            print("  (el sonido no ha cambiado: reutilizo la escucha de la puerta anterior)")
    except Exception:
        pass
    if res is None:
        res = _modelo().transcribe(audio, language="es", word_timestamps=True, condition_on_previous_text=False, temperature=0,
                                   initial_prompt="Eh... este, o sea, eh, la, la skill. " + vocab)
        try:
            json.dump({"clave": _clave, "res": {"segments": [{"words": [{k: w.get(k) for k in ("word", "start", "end", "probability")}
                                                                       for w in sg.get("words", [])]} for sg in res["segments"]]}},
                      open(_cache_oido, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
    oido = [{"w": w["word"].strip(), "t": w["start"], "e": w.get("end", w["start"]), "p": w.get("probability", 0)}
            for s in res["segments"] for w in s.get("words", []) if w["word"].strip()]
    datos["oido"] = " ".join(w["w"] for w in oido)
    T = [norm(w["w"]) for w in oido]
    MUL = {"eh", "ehh", "ehm", "em", "emm", "mm", "mmm", "uh", "um", "eeh"}
    for k, x in enumerate(T):
        if x in MUL:
            fallo(f"se oye «{oido[k]['w']}» en {oido[k]['t']:.2f} s")
    i = 0
    while i < len(T):
        hit = next((L for L in range(8, 0, -1) if i + 2 * L <= len(T) and T[i:i + L] == T[i + L:i + 2 * L] and all(T[i:i + L])
                    and not (L == 1 and (len(T[i]) < 3 or T[i] in ("muy", "no", "si")))), 0)
        if hit:
            # se confirma escuchando ese trozo SOLO (Whisper a veces duplica una palabra al escuchar el vídeo entero)
            t0 = max(0.0, oido[i]["t"] - 1.0)
            loc = _modelo().transcribe(audio[int(t0 * 16000):int((oido[i]["t"] + 2.0) * 16000)], language="es", word_timestamps=False,
                               condition_on_previous_text=False, temperature=0)["text"]
            lt, rep = [norm(x) for x in loc.split() if norm(x)], T[i:i + hit]
            if any(lt[k:k + hit] == rep and lt[k + hit:k + 2 * hit] == rep for k in range(len(lt))):
                fallo(f"se oye «{' '.join(w['w'] for w in oido[i:i + hit])}» dos veces seguidas en {oido[i]['t']:.2f} s (falso inicio que se quedó)")
            else:
                avisos.append(f"{oido[i]['t']:.2f} s: la escucha entera oye «{' '.join(w['w'] for w in oido[i:i + hit])}» dos veces y el trozo solo, una: escúchalo")
            i += hit
        else:
            i += 1
    # subtítulos frente a lo que suena: mismas palabras y a la vez
    if isinstance(CAPS, list):
        # 30-10 números: los subtítulos van en cifras («2026») y Whisper a veces oye «dos mil veintiséis». Los dos lados pasan por la
        # misma regla (comun.numeros_a_cifras) antes de compararlos: así «2026» no sale como «no se oye», tampoco en proyectos antiguos
        # con los números en letras. (Las repeticiones y los «eh» de arriba se buscan en lo que se oye tal cual.)
        cn = comun.numeros_a_cifras([{"w": x["w"], "start": x["t"], "end": x["t"]} for c in CAPS for x in c.get("words", [])])
        cw = [(norm(x["w"]), x["start"]) for x in cn]
        oido = [{"w": x["w"], "t": x["start"]} for x in comun.numeros_a_cifras([{"w": w["w"], "start": w["t"], "end": w["e"]} for w in oido])]
        T = [norm(w["w"]) for w in oido]
        C_ = [x for x, _ in cw]
        # equivalencias de marca para comparar («Cloud» que oye Whisper = «Claude» del subtítulo)
        eq = {norm(m): norm(b) for b, ms in {**comun.MARCAS, **extra_marcas}.items() for m in ms if " " not in m}
        T2 = [eq.get(x, x) for x in T]
        C2 = [eq.get(x, x) for x in C_]
        sm = difflib.SequenceMatcher(None, C2, T2, autojunk=False)
        faltan, sobran, difs = [], [], []
        for op, i0, i1, j0, j1 in sm.get_opcodes():
            if op == "equal":
                difs += [cw[i0 + k][1] - oido[j0 + k]["t"] for k in range(i1 - i0)]
            if op in ("delete", "replace"):
                faltan += [(C_[k], cw[k][1]) for k in range(i0, i1) if len(C_[k]) >= 3
                           and not any(difflib.SequenceMatcher(None, C2[k], y).ratio() >= 0.6 for y in T2[j0:j1])]
            if op in ("insert", "replace"):
                sobran += [(T[k], oido[k]["t"]) for k in range(j0, j1) if len(T[k]) >= 4
                           and not any(difflib.SequenceMatcher(None, T2[k], y).ratio() >= 0.6 for y in C2[i0:i1])]
        datos["subtitulos"] = {"coinciden": len(difs), "palabras": len(C_), "desfase_medio": round(float(np.median(difs)), 3) if difs else None}
        if len(C_) and len(difs) / len(C_) < 0.85:
            fallo(f"los subtítulos solo coinciden con lo que suena en {len(difs)} de {len(C_)} palabras")
        for x, t in faltan[:6]:
            avisos.append(f"subtítulo «{x}» ({t:.2f} s) que no se oye: ¿palabra cortada o subtítulo de otro corte?")
        if len(faltan) > max(3, 0.05 * len(C_)):
            fallo(f"{len(faltan)} palabras de los subtítulos no se oyen (¿subtítulos de otro corte?)")
        for x, t in sobran[:6]:
            avisos.append(f"suena «{x}» ({t:.2f} s) y no está en los subtítulos")
        if difs:
            med = float(np.median(difs))
            lejos = sum(1 for d in difs if abs(d - med) > 0.5)
            if abs(med) > 0.25:
                fallo(f"subtítulos desincronizados: van {med:+.2f} s respecto a la voz")
            if lejos > 0.1 * len(difs):
                fallo(f"{lejos} palabras de los subtítulos van a más de 0,5 s de su voz")

# ------------------------------------------------------------------------------------------------ 6 · plan de gráficos
if plan:
    revisa_plan(iv["duracion"])


def alfas(ruta_capa, fps_m=10, ancho=135):
    """alfa de la capa cada 1/fps_m s, en pequeño (numpy [n, alto, ancho] 0-255)."""
    alto = int(ancho * 16 / 9) // 2 * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", ruta_capa, "-vf", f"fps={fps_m},scale={ancho}:{alto},format=rgba,alphaextract",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    n = len(raw) // (ancho * alto)
    return np.frombuffer(raw[:n * ancho * alto], np.uint8).reshape(n, alto, ancho)


# ------------------------------------------------------------------------------------------------ 7 · capas
A = {}
grupos_capas = {"delante": [ruta(x) for x in (MONT.get("capas") or {}).get("delante", [])] + ([front] if front else []),
                "detras": [ruta(x) for x in (MONT.get("capas") or {}).get("detras", [])] + ([behind] if behind else [])}
for nombre, lista in grupos_capas.items():
    for rc in lista:
        if not rc:
            continue
        if not os.path.isfile(rc):
            fallo(f"no existe la capa {nombre}: {rc}")
            continue
        ic = info_video(rc)
        if abs(ic["fps"] - FPS) > 0.01:
            fallo(f"la capa {os.path.basename(rc)} va a {ic['fps']:.2f} fps (proyecto {FPS:g})")
        if ic["fotogramas"] < round(iv["duracion"] * ic["fps"]) - 2:
            fallo(f"la capa {os.path.basename(rc)} tiene {ic['fotogramas']} fotogramas y el vídeo necesita {round(iv['duracion'] * ic['fps'])}: "
                  "está cortada (algo se congela). Vuelve a lanzar montar.py")
        al = alfas(rc)
        A[nombre] = al if nombre not in A else np.maximum(A[nombre][:len(al)], al[:len(A[nombre])])
for g in plan.get("graficos", []):
    capa = {"front": "delante", "behind": "detras"}.get(g.get("capa"), g.get("capa"))
    if capa not in A or g.get("ini") is None:
        continue
    al = A[capa]
    x0, y0, x1, y1 = g.get("caja") or [0, 0, 1, 1]   # zona del gráfico en fracciones (la mide montar.py)
    h, w = al.shape[1:]
    faltan = []
    for t in np.arange(float(g["ini"]) + 0.2, float(g["fin"]) - 0.2, 0.1):
        k = int(round(t * 10))
        if k >= len(al):
            faltan.append(t); continue
        if (al[k, int(y0 * h):max(int(y0 * h) + 1, int(y1 * h)), int(x0 * w):max(int(x0 * w) + 1, int(x1 * w))] > 30).mean() < 0.0005:
            faltan.append(t)
    if len(faltan) > 1:
        fallo(f"el gráfico «{g.get('id')}» no se ve en {len(faltan)} instantes entre {faltan[0]:.1f} y {faltan[-1]:.1f} s (desaparece o se cortó la capa)")

# ------------------------------------------------------------------------------------------------ 8 · la cara
CARA = MONT.get("cara") or []          # [[t, x0, y0, x1, y1] en fracciones del vídeo final, ya con el zoom], cada 0,1 s
if "delante" in A and CARA:
    al = A["delante"]
    h, w = al.shape[1:]
    tapadas = []
    for t, x0, y0, x1, y1 in CARA:
        k = int(round(t * 10))
        if k >= len(al):
            continue
        fr = al[k] > 128
        X0, X1, Y0, Y1 = int(max(0, x0) * w), int(min(1, x1) * w), int(max(0, y0) * h), int(min(1, y1) * h)
        if X1 <= X0 or Y1 <= Y0:
            continue
        tapa = fr[Y0:Y1, X0:X1].mean()
        if tapa > 0.04 and fr.mean() < 0.85:   # si tapa, que tape la pantalla entera (escena completa)
            tapadas.append((t, tapa))
    datos["cara_tapada"] = tapadas
    if tapadas:
        grupos = []
        for t, c in tapadas:
            if grupos and t - grupos[-1][1] <= 0.15:
                grupos[-1][1] = t; grupos[-1][2] = max(grupos[-1][2], c)
            else:
                grupos.append([t, t, c])
        for t0, t1, c in grupos[:8]:
            fallo(f"un gráfico TAPA LA CARA un {c * 100:.0f} % de {t0:.1f} a {t1:.1f} s (ni un fotograma: muévelo debajo de la barbilla "
                  "o que tape la pantalla entera)")
elif "delante" in A:
    avisos.append("no sé dónde está la cara (falta trabajo/montaje.json → cara): mira la hoja de momentos")

# ------------------------------------------------------------------------------------------------ 9 · hojas para mirar
try:
    import hoja as _hoja
    os.makedirs(P("hojas"), exist_ok=True)
    d_ = iv["duracion"]
    _hoja.hoja(a.video, [d_ * (i + 0.5) / 16 for i in range(16)], P(os.path.join("hojas", "final.jpg")), cols=8)
    mom = []
    for g in plan.get("graficos", []):
        if g.get("ini") is not None:
            mom += [float(g["ini"]) + 0.35, (float(g["ini"]) + float(g["fin"])) / 2]
    mom += [float(x) for x in MONT.get("zoom_picos", [])]
    mom = sorted({round(min(d_ - 0.05, max(0.0, x)), 2) for x in mom})
    if len(mom) > 24:
        mom = [mom[int(i * len(mom) / 24)] for i in range(24)]
    if mom:
        _hoja.hoja(a.video, mom, P(os.path.join("hojas", "momentos.jpg")), cols=8)
    datos["hojas"] = [P(os.path.join("hojas", "final.jpg"))] + ([P(os.path.join("hojas", "momentos.jpg"))] if mom else [])
except Exception as e:   # las hojas ayudan a mirar; si fallan, no tapan el resultado de la puerta
    avisos.append(f"no pude hacer las hojas de fotogramas ({type(e).__name__}: {e}); usa hoja.py")

# ------------------------------------------------------------------------------------------------ informe
res = {"video": a.video, "listo": not errores, "errores": errores, "avisos": avisos, "datos": {k: v for k, v in datos.items() if k != "video"}}
json.dump(res, open(P("verificacion-final.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
md = [f"# Puerta final · {os.path.basename(a.video)} · {'✓ LISTO' if not errores else f'✗ NO ESTÁ LISTO ({len(errores)} fallos)'}", ""]
md += [f"- ✗ {e}" for e in errores] + [f"- ⚠ {v}" for v in avisos]
open(P("verificacion-final.md"), "w", encoding="utf-8").write("\n".join(md))
s_ = datos.get("sonido", {})
print(f"{os.path.basename(a.video)}: {iv['ancho']}×{iv['alto']} · {iv['fps']:g} fps · {iv['duracion']:.2f} s · {iv['fotogramas']} fotogramas"
      + (f" · {s_.get('lufs')} LUFS, pico {s_.get('pico')} dB" if s_ else ""))
for v in avisos:
    print("  ⚠ " + v)
for _h in datos.get("hojas", []):
    print(f"  hoja de fotogramas: {os.path.abspath(_h)}")
if errores:
    raise Bloqueo(f"NO ESTÁ LISTO: {len(errores)} fallos (detalle en trabajo/verificacion-final.md)", errores[:20])
print("✓ LISTO PARA ENTREGAR: formato, duración, sin negros ni congelados, sonido, voz limpia, subtítulos, gráficos y cara comprobados")
for _h in datos.get("hojas", []):
    print(f"  MIRA esta hoja antes de entregar (con la herramienta Read): {os.path.abspath(_h)}")
