"""Pasada 4 · MONTAJE: junta subtítulos, gráficos, zooms suaves, efectos y música a partir de trabajo/plan.json (anclado a palabras).
Sin HyperFrames ni nada de pago: los subtítulos y gráficos se dibujan con el motor de motion (HTML + Chrome sin ventana), los zooms
con OpenCV (curva suave, la cara siempre dentro) y la mezcla con mix.py (máster a −14 LUFS, pico < −1 dBTP).

  python montar.py --work trabajo --vistazo                      → hoja trabajo/hojas/vistazo.jpg en ~20 s (MÍRALA antes del render)
  python montar.py --work trabajo                                → trabajo/reel-video.mp4 (imagen con la voz, sin máster)
  python montar.py --work trabajo --final "FINAL - tema.mp4"     → además música + efectos + máster + PUERTA FINAL + portada.png

Necesita en trabajo/: cut.mp4 y words.json (cut.py), captions.json (captions.py) y plan.json (lo escribes tú). Opcional: matte.mp4
(matte.py) para el texto detrás de la cabeza.

plan.json (todos los tiempos salen de las PALABRAS de words.json; «ini»/«fin» en segundos solo si hace falta):
{
  "estilo":     {"tema": "viegas-oscuro", "acento": "#E78F72", "clave": "#E78F72"},     ← color de la palabra clave = el de la marca
  "subtitulos": {"activos": true, "tam": 62, "tam_clave": 124},
  "camara":     {"base": [1.0, 1.04], "golpes": "auto", "max": 1.12},
                 golpes: "auto" (en las palabras clave, uno cada ~4 s) · [] (ninguno) · [{"palabra": "gratis", "escala": 1.08}]
  "graficos": [
    {"id": "g1", "tipo": "palabra-clave", "palabra": "Claude", "texto": "Edita con *Claude*", "icono": "play"},
    {"id": "g2", "tipo": "tarjeta", "palabra": "Code", "texto": "Claude Code", "sub": "en tu ordenador", "logo": "marca/logos/x.png"},
    {"id": "g3", "tipo": "titular", "palabra": "gratis", "texto": "*GRATIS*", "dura": 1.5},
    {"id": "g4", "tipo": "lista", "palabra": "corta", "texto": "Lo que hace", "items": [{"texto": "Corta", "palabra": "corta"}, …]},
    {"id": "g5", "tipo": "cifra", "palabra": "minutos", "valor": 5, "sufijo": " min", "texto": "y listo"},
    {"id": "g6", "tipo": "cta", "palabra": "comenta", "palabra_cta": "REELS", "texto": "Comenta *REELS*"},
    {"id": "g7", "tipo": "texto-detras", "palabra": "reels", "texto": "REELS"}                  ← solo con matte.mp4
  ],
  "musica": "lofi" | "synthwave" | "ruta/a/mi.mp3" | "no",
  "efectos": "auto" | "no",
  "escenas": [{"html": "graficos/escenas/mi-escena.html", "capa": "delante"}]               ← piezas a medida (opcional)
}
Cada gráfico: "palabra" (y "n": 2 = la 2.ª vez que se dice) o "ini"; dura "dura" s (por defecto según el tipo) o "hasta": "palabra".
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, json, os, queue, re, shutil, subprocess, sys, threading, time
import numpy as np
import comun
from comun import Bloqueo, aviso, info_video, lee_json, norm_txt

ap = argparse.ArgumentParser()
ap.add_argument("--work", default="trabajo")
ap.add_argument("--plan", default=None, help="por defecto trabajo/plan.json")
ap.add_argument("--vistazo", action="store_true", help="solo la hoja de vistazo (rápido, sin render)")
ap.add_argument("--final", default="", help="ruta del FINAL: sigue con música, efectos, máster y puerta final")
ap.add_argument("--sin-render", action="store_true", help="reutilizar las capas ya renderizadas (solo cambia cámara o sonido)")
ap.add_argument("--hilos", type=int, default=0, help="hilos de Chrome para el render (0 = automático)")
comun.add_enc_args(ap)
a = ap.parse_args()
P = lambda f: os.path.join(a.work, f)
PROY = os.path.dirname(os.path.abspath(a.work))
T0 = time.time()

for f in ("cut.mp4", "words.json", "captions.json"):
    if not os.path.isfile(P(f)):
        raise Bloqueo(f"Falta trabajo/{f}", ["cut.mp4 y words.json los deja cut.py; captions.json, captions.py (pasada 3)."])
plan_f = a.plan or P("plan.json")
PLAN = lee_json(plan_f, None)
if PLAN is None:
    raise Bloqueo(f"No puedo leer {plan_f}", ["Escríbelo en UTF-8 (con la herramienta Write o Python), con JSON válido. Formato en la cabecera de montar.py."])
WJ = lee_json(P("words.json"), {})
W = WJ.get("words", [])
CAPS = lee_json(P("captions.json"), [])
IV = info_video(P("cut.mp4"))
FPS = int(round(IV["fps"]))
NF = IV["fotogramas"]
DUR = NF / FPS
ANCHO, ALTO = IV["ancho"], IV["alto"]
ESC = ANCHO / 1080.0                                   # 1 en 1080p · 2 en 4K (los gráficos se diseñan en 1080×1920)
CAL = "final" if ANCHO >= 2000 else "hd"
print(f"montaje · {ANCHO}×{ALTO} · {FPS} fps · {DUR:.2f} s · {len(W)} palabras · {len(CAPS)} subtítulos", flush=True)

# ------------------------------------------------------------------------------------------------ palabras → segundos
NW = [norm_txt(w["w"]) for w in W]


def busca(palabra, n=1, desde=0.0):
    partes = [norm_txt(x) for x in str(palabra).split() if norm_txt(x)]
    if not partes:
        return None
    vistas = 0
    for i in range(len(W)):
        if W[i]["start"] < desde - 1e-6:
            continue
        if all(i + j < len(W) and NW[i + j].startswith(p) for j, p in enumerate(partes)):
            vistas += 1
            if vistas == n:
                return i
    return None


def parecidas(palabra):
    import difflib
    return difflib.get_close_matches(norm_txt(palabra), sorted(set(NW)), n=4, cutoff=0.5)


errores = []
DEF_DURA = {"palabra-clave": 1.8, "tarjeta": 2.2, "titular": 1.5, "lista": 0, "cifra": 2.0, "cta": 0, "texto-detras": 1.8}
OCULTA_SUBS = {"titular", "lista", "cifra", "cta"}


def t_de(g, clave_pal="palabra", clave_ini="ini"):
    if g.get(clave_ini) is not None:
        return float(g[clave_ini]), None
    if g.get(clave_pal):
        i = busca(g[clave_pal], int(g.get("n", 1)))
        if i is None:
            errores.append(f"«{g.get('id', '?')}»: la palabra «{g[clave_pal]}» no se dice en el vídeo cortado"
                           + (f" (¿quizá {', '.join(parecidas(g[clave_pal]))}?)" if parecidas(g[clave_pal]) else "") + ". Mira words.json")
            return None, None
        return float(W[i]["start"]), i
    errores.append(f"«{g.get('id', '?')}»: le falta «palabra» (o «ini» en segundos)")
    return None, None


G = []
for k, g in enumerate(PLAN.get("graficos", [])):
    g = dict(g)
    g.setdefault("id", f"g{k + 1}")
    tipo = g.get("tipo", "palabra-clave")
    if tipo not in DEF_DURA:
        errores.append(f"«{g['id']}»: tipo «{tipo}» desconocido (usa: {', '.join(DEF_DURA)}; o una escena propia en «escenas»)")
        continue
    t, i = t_de(g)
    if t is None:
        continue
    g["t0"] = round(max(0.0, t - float(g.get("adelanto", 0.12))), 3)          # entra 0,12 s antes de que se diga
    if tipo == "lista":
        for it in g.get("items", []):
            ti, _ = t_de(dict(it, id=f"{g['id']}·{it.get('texto', '')}")) if (it.get("palabra") or it.get("ini") is not None) else (None, None)
            if ti is not None:
                it["t"] = round(ti, 3)
        ult = max([it.get("t", g["t0"]) for it in g.get("items", [])] + [g["t0"]])
        fin = ult + 1.3
    elif tipo == "cta":
        fin = DUR - 0.05
    else:
        fin = g["t0"] + float(g.get("dura") or DEF_DURA[tipo])
    if g.get("hasta"):
        j = busca(g["hasta"], 1, desde=t)
        if j is None:
            errores.append(f"«{g['id']}»: «hasta» «{g['hasta']}» no se dice después de «{g.get('palabra')}»")
        else:
            fin = float(W[j]["end"]) + 0.1
    if g.get("fin") is not None:
        fin = float(g["fin"])
    if tipo == "titular":
        if not 1.2 <= fin - g["t0"] <= 1.8:
            aviso(f"titular «{g['id']}» de {fin - g['t0']:.2f} s: lo dejo en 1,5 s (los titulares duran 1,2-1,8 s)")
            fin = g["t0"] + 1.5
    g["t1"] = round(min(DUR - 0.05, fin), 3)
    if g["t1"] - g["t0"] < 0.6:
        errores.append(f"«{g['id']}» dura {g['t1'] - g['t0']:.2f} s: no da tiempo a leerlo (mínimo 0,6 s)")
    if tipo in OCULTA_SUBS and g.get("ocultar_subs") is None:
        g["ocultar_subs"] = True
    if g.get("logo"):
        g["logo_origen"] = g["logo"]
    if tipo == "texto-detras" and not os.path.isfile(P("matte.mp4")):
        aviso(f"«{g['id']}» es texto detrás de la cabeza y no hay trabajo/matte.mp4: lo quito (haz matte.py si lo quieres)")
        continue
    G.append(g)
# los de la misma capa no se pisan: el anterior se va antes de que entre el siguiente
for capa in ("delante", "detras"):
    gs = sorted([g for g in G if (g["tipo"] == "texto-detras") == (capa == "detras")], key=lambda g: g["t0"])
    for x, y in zip(gs, gs[1:]):
        if y["t0"] < x["t1"] + 0.3:
            nuevo = round(y["t0"] - 0.35, 3)
            if nuevo - x["t0"] < 0.8:
                errores.append(f"«{x['id']}» ({x['t0']:.2f} s) y «{y['id']}» ({y['t0']:.2f} s) van casi a la vez: separa sus palabras (una idea cada vez)")
            else:
                aviso(f"«{x['id']}» se acorta a {nuevo - x['t0']:.2f} s para que no se pise con «{y['id']}»")
                x["t1"] = nuevo
if errores:
    raise Bloqueo(f"El plan tiene {len(errores)} fallos (corrige trabajo/plan.json)", errores)

# ------------------------------------------------------------------------------------------------ la cara (para no taparla y para anclar el zoom)
def detecta_cara():
    """Caja de la cara cada 0,25 s (en píxeles del vídeo), con margen para el pelo y la barbilla. Guarda trabajo/cara.json."""
    cj = lee_json(P("cara.json"), {}) or {}
    huella = f"{NF}:{os.path.getsize(P('cut.mp4'))}"
    if cj.get("huella") == huella and cj.get("pista"):
        return cj
    import cv2
    cas = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    w_ = 360
    h_ = int(round(w_ * ALTO / ANCHO / 2)) * 2
    paso = max(1, int(round(FPS * 0.25)))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", P("cut.mp4"), "-map", "0:v:0", "-vf", f"select='not(mod(n\\,{paso}))',scale={w_}:{h_},format=gray",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True).stdout
    n = len(raw) // (w_ * h_)
    fr = np.frombuffer(raw[:n * w_ * h_], np.uint8).reshape(n, h_, w_)
    pista = []
    for k in range(n):
        caras = cas.detectMultiScale(fr[k], 1.1, 5, minSize=(w_ // 9, w_ // 9))
        if len(caras):
            x, y, cw, ch = max(caras, key=lambda c: c[2] * c[3])
            pista.append([k * paso / FPS, x / w_, y / h_, cw / w_, ch / h_])
        else:
            pista.append([k * paso / FPS, None, None, None, None])
    vistos = [p for p in pista if p[1] is not None]
    if len(vistos) < max(3, 0.3 * len(pista)):
        aviso("no encuentro bien la cara en el vídeo: uso una zona centrada arriba (revisa la hoja de vistazo)")
        base = [0.5 - 0.2, 0.17, 0.4, 0.22]
        pista = [[p[0], *base] for p in pista]
    else:
        # huecos: el valor del vecino más cercano; después, media móvil de ~1 s (la cámara no salta con la detección)
        idx = [i for i, p in enumerate(pista) if p[1] is not None]
        for i, p in enumerate(pista):
            if p[1] is None:
                j = min(idx, key=lambda q: abs(q - i))
                pista[i] = [p[0], *pista[j][1:]]
        arr = np.array([p[1:] for p in pista], float)
        med = np.median(arr, 0)
        lejos = np.abs(arr - med).max(1) > 0.25          # detecciones absurdas (otra cosa con forma de cara)
        arr[lejos] = med
        k_ = 5
        ker = np.ones(k_) / k_
        sm = np.stack([np.convolve(np.pad(arr[:, c], (k_ // 2, k_ // 2), mode="edge"), ker, mode="valid") for c in range(4)], 1)
        pista = [[pista[i][0], *map(float, sm[i])] for i in range(len(pista))]
    # margen: pelo arriba, barbilla abajo y un poco a los lados
    out = []
    for t, x, y, cw, ch in pista:
        mx, my = cw * 0.22, ch * 0.25
        out.append([round(t, 3), max(0.0, x - mx), max(0.0, y - my * 1.4), min(1.0, x + cw + mx), min(1.0, y + ch + my)])
    cj = {"huella": huella, "pista": out}
    json.dump(cj, open(P("cara.json"), "w", encoding="utf-8"), indent=0)
    return cj


CARA = detecta_cara()["pista"]
_ct = np.array([p[0] for p in CARA])
_cb = np.array([p[1:] for p in CARA])


def cara_en(t):
    """Caja de la cara (fracciones 0-1) en el segundo t del vídeo cortado (sin zoom)."""
    return np.array([np.interp(t, _ct, _cb[:, c]) for c in range(4)])


# ------------------------------------------------------------------------------------------------ la cámara: zoom suave y continuo
CAM = PLAN.get("camara", {}) or {}
Z0, Z1 = (CAM.get("base") or [1.0, 1.04])[:2]
ZMAX = min(1.15, float(CAM.get("max", 1.12)))
if ZMAX > 1.12:
    aviso(f"zoom máximo {ZMAX:.2f}: más del 12 % se nota mucho y se pierde calidad")


def suave(x):            # «Easy Ease» fuerte (curva Apple): lento-rápido-lento, sin rebote
    x = min(1.0, max(0.0, x))
    return x * x * x * (x * (6 * x - 15) + 10)


golpes = CAM.get("golpes", "auto")
if golpes == "auto":
    golpes, ult = [], -9.0
    claves = [c for c in CAPS if c.get("key")]
    for k, c in enumerate(claves):
        if c["start"] - ult >= 4.0 and c["start"] > 1.2 and c["start"] < DUR - 1.5:
            golpes.append({"ini": c["start"], "escala": 1.08 if len(golpes) % 2 == 0 else 1.06,
                           "dura": max(0.9, min(2.2, c["end"] - c["start"] + 0.8))})
            ult = c["start"]
G_Z = []
for gz in golpes or []:
    if gz.get("ini") is not None:
        t = float(gz["ini"])
    else:
        i = busca(gz.get("palabra", ""), int(gz.get("n", 1)))
        if i is None:
            raise Bloqueo(f"camara.golpes: la palabra «{gz.get('palabra')}» no se dice en el vídeo cortado")
        t = float(W[i]["start"])
    G_Z.append((t - float(gz.get("antes", 0.25)), float(gz.get("escala", 1.08)), float(gz.get("sube", 0.55)), float(gz.get("dura", 1.4)),
                float(gz.get("baja", 0.7))))
# cara muy grande (toma muy cerrada): el zoom la acercaría aún más y empujaría la barbilla hacia los subtítulos → zoom más corto
_alto_cara = float(np.median(_cb[:, 3] - _cb[:, 1]))
if _alto_cara > 0.45 and not CAM.get("forzar"):
    ZMAX = min(ZMAX, 1.05)
    G_Z = [(t0, min(e, 1.04), su, du, ba) for t0, e, su, du, ba in G_Z]
    aviso(f"la cara ocupa el {_alto_cara * 100:.0f} % de la altura: zoom limitado al 5 % para no empujar la barbilla sobre los subtítulos")
gancho = float(CAM.get("gancho", 1.05 if _alto_cara <= 0.45 else 1.03))        # el primer fotograma ya se mueve: entra un 5 % cerca y se asienta en 0,9 s


def zoom(t):
    z = Z0 + (Z1 - Z0) * (t / max(0.01, DUR))                       # la cámara nunca se para
    if gancho > 1.0:
        z *= 1 + (gancho - 1) * (1 - suave(t / 0.9))
    for t0, e, su, du, ba in G_Z:
        if t0 <= t <= t0 + su + du + ba:
            if t < t0 + su:
                f = suave((t - t0) / su)
            elif t < t0 + su + du:
                f = 1.0
            else:
                f = 1 - suave((t - t0 - su - du) / ba)
            z *= 1 + (e - 1) * f
    return min(ZMAX, z)


def camara(t):
    """(escala, ancla_x, ancla_y) en píxeles del vídeo: el zoom se ancla en la cara y nunca la saca de cuadro."""
    s = zoom(t)
    x0, y0, x1, y1 = cara_en(t)
    ax, ay = (x0 + x1) / 2 * ANCHO, (y0 + y1) / 2 * ALTO
    # la cabeza entera dentro (arriba con aire) aunque el zoom crezca
    top = ay - s * (ay - y0 * ALTO)
    if top < 0.01 * ALTO and ay > y0 * ALTO:
        s = max(1.0, min(s, (ay - 0.01 * ALTO) / (ay - y0 * ALTO)))
    return s, ax, ay


def cara_zoom(t):
    s, ax, ay = camara(t)
    x0, y0, x1, y1 = cara_en(t)
    X = lambda x: (ax + s * (x * ANCHO - ax)) / ANCHO
    Y = lambda y: (ay + s * (y * ALTO - ay)) / ALTO
    return [X(x0), Y(y0), X(x1), Y(y1)]


ts10 = np.arange(0, DUR, 0.1)
CZ = np.array([cara_zoom(t) for t in ts10])
# caja que hay que dejar libre (en 1080×1920): la cara con el zoom de cada momento (percentiles: un fallo suelto no estira la caja)
cx0, cy0 = np.percentile(CZ[:, 0], 5), np.percentile(CZ[:, 1], 5)
cx1, cy1 = np.percentile(CZ[:, 2], 95), np.percentile(CZ[:, 3], 95)
CAJA_CARA = {"x": round(cx0 * 1080), "y": round(cy0 * 1920), "w": round((cx1 - cx0) * 1080), "h": round((cy1 - cy0) * 1920)}
abajo_cara = CAJA_CARA["y"] + CAJA_CARA["h"]
SUB = dict(PLAN.get("subtitulos") or {})
SUB.setdefault("y", int(min(1340, max(1200, abajo_cara + 70))))
if abajo_cara > 1300:
    aviso(f"TOMA MUY CERRADA: la cara llega hasta y={abajo_cara} (de 1920) y queda poco sitio debajo. Los gráficos se encogen y pueden "
          "bajar un poco de y=1480 (zona del texto del post): es lo aceptable con este encuadre mientras no tapen la cara. Usa pocos "
          "gráficos y cortos (palabra-clave, titular), evita listas y tarjetas altas, y los subtítulos se esconden mientras se ven.")
print(f"cara libre: x {CAJA_CARA['x']}-{CAJA_CARA['x'] + CAJA_CARA['w']}, y {CAJA_CARA['y']}-{abajo_cara} · subtítulos en y={SUB['y']} · "
      f"zoom {Z0:.2f}→{Z1:.2f} + {len(G_Z)} golpes suaves (máx. {ZMAX:.2f})", flush=True)

# ------------------------------------------------------------------------------------------------ proyecto de gráficos (motor de motion)
GR = os.path.join(PROY, "graficos")
MOT = os.path.join(comun.SKILL, "motion")
os.makedirs(os.path.join(GR, "escenas"), exist_ok=True)
os.makedirs(os.path.join(GR, "recursos", "logos"), exist_ok=True)
os.makedirs(os.path.join(GR, "scripts"), exist_ok=True)
if not os.path.isfile(os.path.join(GR, "motor", "motor.js")) or os.path.getmtime(os.path.join(MOT, "motor", "motor.js")) > os.path.getmtime(os.path.join(GR, "motor", "motor.js")):
    shutil.copytree(os.path.join(MOT, "motor"), os.path.join(GR, "motor"), dirs_exist_ok=True)
shutil.copy2(os.path.join(MOT, "scripts", "render.mjs"), os.path.join(GR, "scripts", "render.mjs"))
shutil.copy2(os.path.join(MOT, "ejemplos", "escenas", "reel-montaje.html"), os.path.join(GR, "escenas", "reel-montaje.html"))
estilo = dict(PLAN.get("estilo") or {})
json.dump({"tema": estilo.get("tema") or "viegas-oscuro"}, open(os.path.join(GR, "estilo.json"), "w", encoding="utf-8"))
if estilo.get("tema") and not os.path.isfile(os.path.join(GR, "motor", "temas", estilo["tema"] + ".css")):
    raise Bloqueo(f"El tema «{estilo['tema']}» no existe", ["Temas: " + ", ".join(sorted(f[:-4] for f in os.listdir(os.path.join(GR, "motor", "temas")) if f.endswith(".css")))])
for g in G:   # logos: se copian dentro del proyecto de gráficos
    if g.get("logo_origen"):
        o = g["logo_origen"]
        o = o if os.path.isabs(o) else next((x for x in (os.path.join(PROY, o), os.path.join(os.getcwd(), o), os.path.join(PROY, "..", "..", o)) if os.path.isfile(x)), o)
        if not os.path.isfile(o):
            raise Bloqueo(f"«{g['id']}»: no encuentro el logo {g['logo_origen']}", ["Usa la ruta de un archivo que exista (marca/logos/…)."])
        dst = os.path.join(GR, "recursos", "logos", os.path.basename(o))
        shutil.copy2(o, dst)
        g["logo"] = "../recursos/logos/" + os.path.basename(o)
for g in G:
    if g.get("avatar") and os.path.isfile(os.path.join(PROY, g["avatar"])):
        shutil.copy2(os.path.join(PROY, g["avatar"]), os.path.join(GR, "recursos", "avatar" + os.path.splitext(g["avatar"])[1]))
        g["avatar"] = "../recursos/avatar" + os.path.splitext(g["avatar"])[1]
OCULTAR = [[g["t0"], g["t1"] + 0.3] for g in G if g.get("ocultar_subs")]
MJ = {"dur": round(DUR, 4), "estilo": estilo, "subtitulos": SUB, "frases": CAPS, "cara": CAJA_CARA, "ocultar_subs": OCULTAR,
      "graficos": [{k: v for k, v in g.items() if k != "logo_origen"} for g in G]}
json.dump(MJ, open(os.path.join(GR, "recursos", "montaje.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
# lo mismo que deja reel.py (para las escenas propias que usan motor/reel.js)
json.dump({"dur": round(DUR, 4), "fps": FPS}, open(os.path.join(GR, "recursos", "toma.json"), "w"))
json.dump([{"p": w["w"], "i": w["start"], "f": w["end"]} for w in W], open(os.path.join(GR, "recursos", "palabras.json"), "w", encoding="utf-8"),
          ensure_ascii=False)
json.dump(CAJA_CARA, open(os.path.join(GR, "recursos", "cara.json"), "w"))
ESCENAS = [{"nombre": "reel-montaje-delante", "archivo": "escenas/reel-montaje.html", "hash": "#delante", "capa": "delante"}]
if any(g["tipo"] == "texto-detras" for g in G):
    ESCENAS.append({"nombre": "reel-montaje-detras", "archivo": "escenas/reel-montaje.html", "hash": "#detras", "capa": "detras"})
for k, e in enumerate(PLAN.get("escenas", []) or []):
    h = e.get("html", "")
    ruta_h = os.path.join(PROY, h) if not os.path.isabs(h) else h
    if not os.path.isfile(ruta_h):
        raise Bloqueo(f"escenas[{k}]: no existe {h}", ["Las escenas propias van en graficos/escenas/ (rutas desde la carpeta del reel)."])
    if os.path.dirname(os.path.abspath(ruta_h)) != os.path.abspath(os.path.join(GR, "escenas")):
        shutil.copy2(ruta_h, os.path.join(GR, "escenas", os.path.basename(ruta_h)))
    ESCENAS.append({"nombre": os.path.splitext(os.path.basename(ruta_h))[0], "archivo": "escenas/" + os.path.basename(ruta_h), "hash": e.get("hash", ""),
                    "capa": e.get("capa", "delante")})
json.dump([{k: v for k, v in e.items() if k != "capa"} for e in ESCENAS], open(os.path.join(GR, "escenas.json"), "w", encoding="utf-8"), indent=1)
NODE = comun.node()
ENV = comun.entorno_node()


SANDBOX = ("Chrome sin ventana no puede abrirse aquí (suele ser el sandbox de Bash de Claude Code). Vuelve a lanzar ESTA MISMA orden de montar.py "
           "fuera del sandbox, pidiendo permiso a la persona (Bash con dangerouslyDisableSandbox). No escribas otro renderizador "
           "ni copies capas, música o efectos de otro reel.")


def render_mjs(*args, check=True):
    r = subprocess.run([NODE, os.path.join("scripts", "render.mjs"), *args], cwd=GR, env=ENV)
    if r.returncode == 4:
        print("\n✗ CHROME BLOQUEADO POR EL SANDBOX\n  · " + SANDBOX, flush=True)
        sys.exit(4)
    if check and r.returncode != 0:
        raise Bloqueo(f"El render de los gráficos ha fallado (render.mjs {args[0]})", ["Mira los «error en la página» de arriba. Si dice «Falta Playwright», prepara el equipo con instalar.py."])
    return r.returncode


# ------------------------------------------------------------------------------------------------ vistazo (rápido, antes del render)
def frame_zoom(img, t):
    import cv2
    s, ax, ay = camara(t)
    if abs(s - 1) < 1e-4:
        return img
    M = np.float32([[s, 0, (1 - s) * ax], [0, s, (1 - s) * ay]])
    return cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


if a.vistazo:
    from PIL import Image, ImageDraw, ImageFont
    import cv2
    try:
        LETRA = ImageFont.truetype("arial.ttf", 46)
    except Exception:
        try:
            LETRA = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 46)
        except Exception:
            LETRA = ImageFont.load_default()
    ts = [0.15]
    for g in G:
        ts += [g["t0"] + 0.4, (g["t0"] + g["t1"]) / 2]
    claves = [c for c in CAPS if c.get("key")]
    ts += [c["start"] + 0.2 for c in claves[:: max(1, len(claves) // 6)]][:6]
    ts += [t0 + su + 0.1 for t0, e, su, du, ba in G_Z][:4]
    ts = sorted({round(min(DUR - 0.05, max(0.0, t)), 2) for t in ts})[:24]
    dirf = P(os.path.join("vistazo"))
    shutil.rmtree(dirf, ignore_errors=True)
    render_mjs("fotos", "reel-montaje-delante", ",".join(str(t) for t in ts), os.path.abspath(os.path.join(dirf, "delante")))
    hay_detras = any(e["nombre"] == "reel-montaje-detras" for e in ESCENAS)
    if hay_detras:
        render_mjs("fotos", "reel-montaje-detras", ",".join(str(t) for t in ts), os.path.abspath(os.path.join(dirf, "detras")))
    tiles = []
    for k, t in enumerate(ts):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", P("cut.mp4"), "-frames:v", "1", "-vf", "scale=1080:1920",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) < 1080 * 1920 * 3:
            continue
        base = np.frombuffer(raw[:1080 * 1920 * 3], np.uint8).reshape(1920, 1080, 3).copy()
        s, ax, ay = camara(t)
        fd = os.path.join(dirf, "detras", f"f{k:03d}.png")
        if os.path.isfile(fd) and os.path.isfile(P("matte.mp4")):   # detrás de la persona: la capa solo se ve donde NO está el recorte
            rm = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", P("matte.mp4"), "-frames:v", "1", "-vf", "scale=1080:1920,format=gray",
                                 "-f", "rawvideo", "-"], capture_output=True).stdout
            if len(rm) >= 1080 * 1920:
                mt = np.frombuffer(rm[:1080 * 1920], np.uint8).reshape(1920, 1080).astype(np.float32) / 255
                det = np.asarray(Image.open(fd).convert("RGBA").resize((1080, 1920)), np.float32)
                al = det[..., 3:4] / 255 * (1 - mt[..., None])
                base = (base.astype(np.float32) * (1 - al) + det[..., :3] * al).astype(np.uint8)
        if abs(s - 1) > 1e-4:
            M = np.float32([[s, 0, (1 - s) * ax / ESC], [0, s, (1 - s) * ay / ESC]])
            base = cv2.warpAffine(base, M, (1080, 1920), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        im = Image.fromarray(base).convert("RGBA")
        fp = os.path.join(dirf, "delante", f"f{k:03d}.png")
        if os.path.isfile(fp):
            im = Image.alpha_composite(im, Image.open(fp).convert("RGBA").resize((1080, 1920)))
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = cara_zoom(t)
        d.rectangle([x0 * 1080, y0 * 1920, x1 * 1080, y1 * 1920], outline=(255, 60, 60, 255), width=4)   # la cara (no se tapa)
        d.line([0, SUB["y"], 1080, SUB["y"]], fill=(60, 200, 255, 200), width=3)                             # arriba de los subtítulos
        d.rectangle([0, 0, 1080, 260], outline=(255, 255, 0, 120), width=2)
        d.rectangle([0, 1480, 1080, 1920], outline=(255, 255, 0, 120), width=2)                              # zonas que tapa Instagram
        d.rectangle([0, 0, 470, 70], fill=(0, 0, 0, 255))
        d.text((12, 8), f"{t:6.2f} s · zoom {s:.2f}", fill=(255, 220, 120, 255), font=LETRA)
        tiles.append(im.convert("RGB").resize((360, 640)))
    cols = 6
    filas = (len(tiles) + cols - 1) // cols
    hoja = Image.new("RGB", (cols * 366 + 6, filas * 646 + 6), (18, 18, 22))
    for k, im in enumerate(tiles):
        hoja.paste(im, (6 + (k % cols) * 366, 6 + (k // cols) * 646))
    os.makedirs(P("hojas"), exist_ok=True)
    hoja.save(P(os.path.join("hojas", "vistazo.jpg")), quality=86)
    print(f"\n✓ vistazo en {time.time() - T0:.0f} s → {os.path.abspath(P(os.path.join('hojas', 'vistazo.jpg')))}")
    print("  MÍRALA con Read: rojo = la cara (nada encima), azul = arriba de los subtítulos, amarillo = zonas que tapa Instagram.")
    print("  Si todo está bien: python montar.py --work trabajo --final \"FINAL - <tema>.mp4\"")
    sys.exit(0)

# ------------------------------------------------------------------------------------------------ render de las capas
CAPAS = {"delante": [], "detras": []}
os.makedirs(P("capas"), exist_ok=True)
suf = "-1080p" if CAL == "hd" else ""
for e in ESCENAS:
    dst = P(os.path.join("capas", e["nombre"] + ".mov"))
    if not (a.sin_render and os.path.isfile(dst)):
        print(f"\n▶ render de la capa «{e['nombre']}» ({CAL}, 60 fps, transparente)…", flush=True)
        args = ["video", e["nombre"], "--calidad", CAL, "--fps", str(FPS), "--transparente", "--sin-comprobar"]
        if a.hilos:
            args += ["--hilos", str(a.hilos)]
        render_mjs(*args)
        src = os.path.join(GR, "resultados", f"{e['nombre']}{suf}.mov")
        if not os.path.isfile(src):
            raise Bloqueo(f"No encuentro la capa renderizada {src}")
        shutil.move(src, dst)
    ic = info_video(dst)
    if abs(ic["fotogramas"] - NF) > 1:
        raise Bloqueo(f"La capa {e['nombre']} tiene {ic['fotogramas']} fotogramas y el vídeo {NF}",
                      ["La escena tiene que durar lo mismo que el vídeo cortado (REEL.dur o recursos/toma.json). Vuelve a renderizar."])
    CAPAS[e["capa"]].append(dst)
render_mjs("cajas", "reel-montaje-delante", os.path.abspath(P(os.path.join("capas", "cajas.json"))), check=False)
CJ = {g["id"]: g.get("caja") for g in (lee_json(P(os.path.join("capas", "cajas.json")), {}) or {}).get("graficos", [])}

# ------------------------------------------------------------------------------------------------ composición: toma (+ detrás + recorte) → zoom → capas de delante
def componer(salida):
    import cv2
    mode = comun.enc_mode(a)
    detras = CAPAS["detras"]
    entrada = ["-i", P("cut.mp4")]
    if detras and os.path.isfile(P("matte.mp4")):
        comun.comprobar_capas(P("cut.mp4"), P("matte.mp4"), detras[0], None, fps=FPS)
        prot = comun.filtro_proteger(comun.perfil(a.work)["graficos"].get("proteger", "abajo:0.75"), ANCHO, ALTO)
        entrada += ["-i", P("matte.mp4"), "-i", detras[0]]
        fc = (f"[0:v]format=rgba,split[pl][pl2];[2:v]scale={ANCHO}:{ALTO},format=rgba{prot}[bh];[pl][bh]overlay=format=auto:shortest=1[pb];"
              f"[1:v]scale={ANCHO}:{ALTO},format=gray[m];[pl2][m]alphamerge[fg];[pb][fg]overlay=format=auto:shortest=1,format=bgr24[o]")
        lector = ["ffmpeg", "-v", "error", *entrada, "-filter_complex", fc, "-map", "[o]", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    else:
        lector = ["ffmpeg", "-v", "error", *entrada, "-map", "0:v:0", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    capas = CAPAS["delante"]
    ins, fc, ult = [], [], "[0:v]"
    for k, c in enumerate(capas):
        ins += ["-i", c]
        fc.append(f"[{k + 1}:v]scale={ANCHO}:{ALTO},format=yuva444p[c{k}];{ult}[c{k}]overlay=0:0:format=auto:eof_action=pass[v{k}]")
        ult = f"[v{k}]"
    fc.append(f"{ult}format=yuv420p[v]")
    escritor = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{ANCHO}x{ALTO}", "-framerate", str(FPS), "-i", "-",
                *ins, "-i", P("cut.mp4"), "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{len(capas) + 1}:a?",
                *comun.venc("hq", mode, ANCHO, ALTO, FPS), "-r", str(FPS), "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", salida]
    pl = subprocess.Popen(lector, stdout=subprocess.PIPE)
    pe = subprocess.Popen(escritor, stdin=subprocess.PIPE)
    tam = ANCHO * ALTO * 3
    qin, qout = queue.Queue(8), queue.Queue(8)

    def lee():
        while True:
            b = pl.stdout.read(tam)
            if len(b) < tam:
                qin.put(None); return
            qin.put(b)

    def escribe():
        while True:
            b = qout.get()
            if b is None:
                break
            pe.stdin.write(b)
        pe.stdin.close()

    h1, h2 = threading.Thread(target=lee, daemon=True), threading.Thread(target=escribe, daemon=True)
    h1.start(); h2.start()
    interp = cv2.INTER_LINEAR if ANCHO > 1500 else cv2.INTER_CUBIC
    k, t_ult = 0, time.time()
    while True:
        b = qin.get()
        if b is None:
            break
        s, ax, ay = camara(k / FPS)
        if abs(s - 1) > 1e-4:
            img = np.frombuffer(b, np.uint8).reshape(ALTO, ANCHO, 3)
            M = np.float32([[s, 0, (1 - s) * ax], [0, s, (1 - s) * ay]])
            b = cv2.warpAffine(img, M, (ANCHO, ALTO), flags=interp, borderMode=cv2.BORDER_REPLICATE).tobytes()
        qout.put(b)
        k += 1
        if time.time() - t_ult > 5:
            print(f"  montaje {100 * k / max(1, NF):.0f} %", flush=True); t_ult = time.time()
    qout.put(None)
    h2.join(); pl.wait(); pe.wait()
    if pe.returncode != 0:
        raise Bloqueo("ffmpeg no pudo montar el vídeo", ["Mira el error de arriba."])
    io_ = info_video(salida)
    if abs(io_["fotogramas"] - NF) > 1:
        raise Bloqueo(f"reel-video.mp4 ha salido con {io_['fotogramas']} fotogramas y el corte tiene {NF}")
    return io_


print("\n▶ montaje: toma + zoom suave + capas…", flush=True)
io_ = componer(P("reel-video.mp4"))
picos = [round(t0 + su + du / 2, 2) for t0, e, su, du, ba in G_Z]
MONT = {"duracion": round(DUR, 3), "fps": FPS, "ancho": ANCHO, "alto": ALTO,
        "capas": {k: [os.path.relpath(x, PROY) for x in v] for k, v in CAPAS.items()},
        "graficos": [{"id": g["id"], "tipo": g["tipo"], "ini": g["t0"], "fin": round(min(DUR, g["t1"]), 3), "capa": "detras" if g["tipo"] == "texto-detras" else "delante",
                      "texto": g.get("texto"), "caja": CJ.get(g["id"])} for g in G],
        "cara": [[round(float(t), 2), *[round(float(v), 4) for v in c]] for t, c in zip(ts10, CZ)],
        "zoom_picos": picos, "zoom": {"base": [Z0, Z1], "golpes": [[round(x[0], 2), x[1]] for x in G_Z], "max": ZMAX},
        "subtitulos_y": SUB["y"]}
json.dump(MONT, open(P("montaje.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"✓ trabajo/reel-video.mp4 · {io_['fotogramas']} fotogramas · {time.time() - T0:.0f} s")
if not a.final:
    print("Siguiente: mira trabajo/reel-video.mp4 (o hoja.py) y, si está bien, python montar.py --work trabajo --final \"FINAL - <tema>.mp4\" --sin-render")
    sys.exit(0)

# ------------------------------------------------------------------------------------------------ sonido: música, efectos y máster (mix.py + puerta final)
MUS = str(PLAN.get("musica", "lofi") or "no")
musica = None
if MUS.lower() in ("lofi", "lo-fi", "synthwave"):
    musica = P("musica.wav")
    if not os.path.isfile(musica) or lee_json(P("musica.json"), {}).get("clave") != f"{MUS}:{DUR:.1f}":
        print(f"\n▶ música {MUS} (SynthFlow)…", flush=True)
        r = subprocess.run([NODE, os.path.join(comun.SKILL, "scripts", "musica.cjs"), "music", "lofi" if MUS.lower().startswith("lo") else "synthwave",
                            str(int(DUR + 3)), musica], env=ENV)
        if r.returncode == 4:
            print("\n✗ CHROME BLOQUEADO POR EL SANDBOX\n  · " + SANDBOX, flush=True)
            sys.exit(4)
        if r.returncode != 0:
            raise Bloqueo("No pude generar la música", ["Mira el error de arriba (Playwright/Chrome). O pon \"musica\": \"no\" en plan.json."])
        json.dump({"clave": f"{MUS}:{DUR:.1f}"}, open(P("musica.json"), "w"))
elif MUS.lower() not in ("no", "sin", "ninguna", "none", ""):
    musica = MUS if os.path.isabs(MUS) else next((x for x in (os.path.join(PROY, MUS), os.path.join(PROY, "..", "..", MUS), MUS) if os.path.isfile(x)), None)
    if not musica:
        raise Bloqueo(f"No encuentro la música {MUS}")
sfx = ""
EFE = PLAN.get("efectos", "auto")
if EFE == "auto" or isinstance(EFE, list):
    if not os.path.isfile(P(os.path.join("sfx", "whoosh.wav"))):
        print("\n▶ efectos de sonido (SynthFlow)…", flush=True)
        if subprocess.run([NODE, os.path.join(comun.SKILL, "scripts", "musica.cjs"), "sfx", P("sfx")], env=ENV).returncode == 4:
            print("\n✗ CHROME BLOQUEADO POR EL SANDBOX\n  · " + SANDBOX, flush=True)
            sys.exit(4)
    if EFE == "auto":
        ev, ult = [], -9.0
        for g in sorted(G, key=lambda g: g["t0"]):
            tipo = {"tarjeta": ("whoosh", -24), "palabra-clave": ("whoosh", -26), "titular": ("impact", -24), "cifra": ("riser", -26),
                    "cta": ("uiclick", -22), "lista": ("uiclick", -26), "texto-detras": ("whoosh", -24)}.get(g["tipo"])
            if tipo and g["t0"] - ult >= 2.5 and len(ev) < max(3, int(DUR / 6)):
                ev.append({"file": f"sfx/{tipo[0]}.wav", "t": round(max(0.0, g["t0"] - 0.03), 3), "db": tipo[1], **({"max": 0.35} if tipo[0] == "uiclick" else {})})
                ult = g["t0"]
    else:
        ev = EFE
    ev = [e for e in ev if os.path.isfile(P(e["file"]))]
    json.dump(ev, open(P("sfx.json"), "w", encoding="utf-8"), indent=1)
    sfx = P("sfx.json") if ev else ""
final = a.final if os.path.isabs(a.final) else os.path.join(PROY, a.final)
if os.path.isfile(final) and os.path.isfile(final + ".entregado"):
    raise Bloqueo(f"{os.path.basename(final)} ya se entregó", ["Nunca sobrescribas un FINAL enseñado: usa «FINAL - tema v2.mp4»."])
cmd = [sys.executable, os.path.join(comun.SKILL, "scripts", "mix.py"), "--work", a.work, "--video", P("reel-video.mp4"), "--out", final]
if musica:
    cmd += ["--music", musica]
if sfx:
    cmd += ["--sfx", sfx]
print("\n▶ sonido y máster (mix.py) + puerta final…", flush=True)
r = subprocess.run(cmd)
# portada: el fotograma de la primera palabra clave (o del primer titular), con su texto grande
try:
    tp = next((g["t0"] + 0.6 for g in G if g["tipo"] == "titular"), None) or next((c["start"] + 0.25 for c in CAPS if c.get("key")), 0.5)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tp:.2f}", "-i", final, "-frames:v", "1", os.path.join(os.path.dirname(final), "portada.png")])
except Exception:
    pass
print(f"\nmontaje completo en {time.time() - T0:.0f} s")
if r.returncode != 0:
    sys.exit(r.returncode)
print(f"✓ {final}\n✓ {os.path.join(os.path.dirname(final), 'portada.png')}")
