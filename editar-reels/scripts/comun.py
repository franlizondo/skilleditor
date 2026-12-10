"""Utilidades compartidas de editar-reels: codificador de vídeo, carpeta del kit, Whisper (faster-whisper) y comprobaciones.

  NVIDIA (Windows / Linux) → h264_nvenc + CUDA       (rápido)
  Mac con Apple Silicon    → h264_videotoolbox + MPS (medio)
  Sin tarjeta gráfica      → libx264 + CPU           (lento, pero funciona)
"""
import functools, platform, subprocess, sys

for _s in (sys.stdout, sys.stderr):   # la consola de Windows no es UTF-8 por defecto (→, ×, ñ…)
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


@functools.lru_cache(None)
def encoder_ok(name):
    """Prueba de verdad el codificador (estar compilado en ffmpeg no basta: NVENC necesita la tarjeta)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=0.2", "-c:v", name, "-f", "null", "-"],
                       capture_output=True)
    return r.returncode == 0


def pick_encoder(mode="auto"):
    """mode: auto | nvenc | videotoolbox | cpu"""
    if mode in ("nvenc", "videotoolbox", "cpu"):
        return mode
    if encoder_ok("h264_nvenc"):
        return "nvenc"
    if platform.system() == "Darwin" and encoder_ok("h264_videotoolbox"):
        return "videotoolbox"
    return "cpu"


def venc(kind="hq", mode="auto", w=2160, h=3840, fps=30):
    """Argumentos de vídeo para ffmpeg. kind: hq (máster de trabajo) | lq (vista previa ligera)."""
    enc = pick_encoder(mode)
    if enc == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p6" if kind == "hq" else "p5", "-rc", "vbr", "-cq", "17" if kind == "hq" else "28", "-b:v", "0"]
    if enc == "videotoolbox":
        bpp = 0.25 if kind == "hq" else 0.06   # bits por píxel: ~62 Mb/s en 4K30 para el máster
        return ["-c:v", "h264_videotoolbox", "-b:v", f"{int(w * h * fps * bpp / 1e6)}M", "-allow_sw", "1"]
    return ["-c:v", "libx264", "-preset", "medium" if kind == "hq" else "veryfast", "-crf", "16" if kind == "hq" else "26"]


def add_enc_args(ap):
    ap.add_argument("--enc", default="auto", choices=["auto", "nvenc", "videotoolbox", "cpu"], help="codificador de vídeo (auto lo detecta)")
    ap.add_argument("--gpu", action="store_true", help="equivale a --enc nvenc (se mantiene por compatibilidad)")


def enc_mode(a):
    return "nvenc" if getattr(a, "gpu", False) else a.enc


def torch_device(allow_mps=True):
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if allow_mps and getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


# 08-11-2026 · UNA sola cadena de voz: la del máster de editar-youtube-claude/scripts/exportar.py (graves +5 dB a 120 Hz y
# compresor suave) más el corte a 40 Hz. Va SOLO en la pista de voz y ANTES de mezclar (mix.py, componer_escenas.py); al final,
# sobre la mezcla, solo loudnorm en dos pasadas a −14 LUFS / −1,5 dBTP. PROHIBIDOS afftdn y otros reductores (la voz suena
# enlatada, Diego 03-11) y adeclick (Diego 07-11: confunde consonantes y teclas con clics y mete crepitado).
VOZ_CADENA = ("highpass=f=40,bass=g=5:f=120:w=0.6,"
              "acompressor=threshold=-20dB:ratio=2.5:attack=15:release=200:makeup=1.5")
VOZ_PROHIBIDOS = ("afftdn", "adeclick", "anlmdn", "arnndn")


def comprobar_cadena_voz(cadena):
    """Para (código 3) si una cadena de voz trae un reductor de ruido o un quitaclics. Devuelve la cadena si está bien."""
    malos = [f for f in VOZ_PROHIBIDOS if f in (cadena or "")]
    if malos:
        raise Bloqueo("La cadena de voz trae filtros prohibidos",
                      [f"«{m}»: fuera (la voz va sin reductor de ruido ni quitaclics; usa la cadena por defecto)" for m in malos])
    return cadena


def probe(path):
    """(ancho, alto, fps) del primer stream de vídeo."""
    import json
    st = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", path],
                                   capture_output=True, text=True, check=True).stdout)["streams"][0]
    n, d = st["r_frame_rate"].split("/")
    return st["width"], st["height"], round(float(n) / float(d or 1))


# ------------------------------------------------------------------------------------------------------------------
# Blindaje 28-10-2026: utilidades para que los fallos PAREN con un mensaje claro en vez de colarse en el reel.
# ------------------------------------------------------------------------------------------------------------------
import json as _json, os as _os, re as _re, unicodedata as _ud

CODIGO_BLOQUEO = 3   # código de salida de «hay un fallo, no sigas» (lo usan cut.py, verificar_*.py, montar…)


class Bloqueo(SystemExit):
    """Error que para el script con código 3 y una lista corta en español."""
    def __init__(self, titulo, puntos=()):
        lineas = [f"\n✗ {titulo}"] + [f"  · {p}" for p in puntos]
        print("\n".join(lineas), file=sys.stderr, flush=True)
        super().__init__(CODIGO_BLOQUEO)


def aviso(txt):
    print(f"⚠ {txt}", flush=True)


def lee_json(ruta, defecto=None):
    try:
        with open(ruta, encoding="utf-8") as f:
            return _json.load(f)
    except Exception:
        return defecto


def norm_txt(s):
    """minúsculas, sin tildes ni signos («Vídeo,» → «video»). Para comparar palabras."""
    s = _ud.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if _ud.category(c) != "Mn")
    return _re.sub(r"[^\w%]", "", s)


def info_video(ruta, contar=True):
    """fps (float), fotogramas (int, contados de verdad si la cabecera no los trae), ancho, alto, duración, códec, pix_fmt, audio."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames,pix_fmt:format=duration",
                        "-of", "json", ruta], capture_output=True, text=True)
    if r.returncode != 0:
        raise Bloqueo(f"No puedo leer {ruta}", [r.stderr.strip()[:200] or "¿existe el archivo?"])
    d = _json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    a = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    dur = float(d.get("format", {}).get("duration") or 0)
    if v is None:
        return {"fps": 0, "fotogramas": 0, "ancho": 0, "alto": 0, "duracion": dur, "codec": "", "pix_fmt": "", "audio": a}
    n, _, den = (v.get("r_frame_rate") or "0/1").partition("/")
    fps = float(n) / float(den or 1) if float(den or 1) else 0.0
    nb = int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit() else 0
    if contar and nb <= 0:   # MOV/MKV/WebM no siempre lo traen: contar paquetes (rápido, no decodifica)
        c = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets",
                            "-of", "csv=p=0", ruta], capture_output=True, text=True).stdout.strip().split(",")[0]
        nb = int(c) if c.isdigit() else 0
    return {"fps": fps, "fotogramas": nb, "ancho": int(v.get("width") or 0), "alto": int(v.get("height") or 0), "duracion": dur,
            "codec": v.get("codec_name", ""), "pix_fmt": v.get("pix_fmt", ""), "audio": a}


def exige_fps(ruta, fps, nombre=None, tolerancia=0.01):
    """Para si el vídeo no va exactamente a esos fps."""
    i = info_video(ruta, contar=False)
    if abs(i["fps"] - fps) > tolerancia:
        raise Bloqueo(f"{nombre or _os.path.basename(ruta)} va a {i['fps']:.3f} fps y el proyecto a {fps:g}",
                      ["Todo el proyecto va a los mismos fps (por defecto 60). Vuelve a sacar ese archivo a esos fps; nunca lo mezcles con fps=."])
    return i


def fps_proyecto(work, defecto=60):
    """fps del proyecto: trabajo/video.json → words.json → vertical.mp4 → defecto."""
    v = lee_json(_os.path.join(work, "video.json"), {}) or {}
    if v.get("fps"):
        return int(round(float(v["fps"])))
    w = lee_json(_os.path.join(work, "words.json"), {}) or {}
    if w.get("fps"):
        return int(round(float(w["fps"])))
    p = _os.path.join(work, "vertical.mp4")
    if _os.path.isfile(p):
        return int(round(info_video(p, contar=False)["fps"]))
    return defecto


# Diccionario de marcas: forma correcta → variantes que escribe Whisper. Lo usan los subtítulos, las comprobaciones y la puerta final.
MARCAS = {
    "Claude": ["cloud", "clod", "clode", "claud", "clau", "cloude", "glaude"],
    "Claude Code": ["cloudcode", "cloud code", "clod code", "claudecode", "claude cod", "cloud cod"],
    "Skool": ["school", "skul", "escul", "scool"],
    "invideo": ["in video", "invidio", "in-video", "invídeo", "in vídeo"],
    "ChatGPT": ["chat gpt", "chatgpt", "chat gpt.", "chachi pt", "chat g p t", "chatgepete", "chat jpt"],
    "GitHub": ["github", "git hub", "guithub", "gitjab"],
    "Codex": ["códex", "codes", "kodex"],
    "OpenAI": ["open ai", "openai", "open eye"],
    "Instagram": ["insta gram"],
    "TikTok": ["tik tok", "tiktok"],
    "Gemini": ["gémini"],
}


def marcas_mal_escritas(texto, extra=None):
    """Lista de (encontrado, correcto) para marcas mal escritas en un texto (subtítulos, rótulos)."""
    tabla = dict(MARCAS)
    for k, v in (extra or {}).items():
        tabla.setdefault(k, []).extend(v)
    out, low = [], " " + _re.sub(r"\s+", " ", str(texto).lower()) + " "
    for bien, malas in tabla.items():
        for m in malas:
            m = m.lower()
            if m == bien.lower():
                continue
            if _re.search(r"(?<![\wáéíóúñ])" + _re.escape(m) + r"(?![\wáéíóúñ])", low):
                # «Claude Code» escrito bien contiene «claude»: solo es fallo si no es la forma buena
                out.append((m, bien))
    # mayúsculas: «claude code» → «Claude Code» (la marca va como se escribe)
    for bien in tabla:
        for hit in _re.finditer(r"(?<![\wáéíóúñ])" + _re.escape(bien.lower()) + r"(?![\wáéíóúñ])", str(texto).lower()):
            orig = str(texto)[hit.start():hit.end()]
            if orig != bien and orig.upper() != bien.upper() or (orig != bien and orig != orig.upper()):
                out.append((orig, bien))
    return sorted(set(out))


# Valores por defecto de la skill (los puede cambiar trabajo/perfil.json o «marcas» de proyecto.json)
PERFIL_BASICO = {
    "id": "basico", "fps": 60,
    "subtitulos": {"min_letras": 3, "clave": "sola", "centrados": True},
    "titulares": {"min": 1.2, "max": 1.8},
    "marca_en_gancho": False,
    "audio": {"musica": "lofi", "musica_db": -24, "duck_db": 3, "lufs": -14, "pico_db": -1.0},
    "graficos": {"cara": "nunca", "proteger": "abajo:0.75"},
    "marcas": {},
}


def perfil(work=None, ruta=None):
    """Perfil del reel: los valores por defecto + trabajo/perfil.json (si existe) + «marcas» de proyecto.json."""
    out = _json.loads(_json.dumps(PERFIL_BASICO))
    if ruta is None and work:
        ruta = _os.path.join(work, "perfil.json")
    extra = lee_json(ruta, {}) if ruta and _os.path.isfile(ruta) else {}
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    if work:
        pj = lee_json(_os.path.join(_os.path.dirname(_os.path.abspath(work)), "proyecto.json"), {}) or {}
        for bien, malas in (pj.get("marcas") or {}).items():
            out["marcas"].setdefault(bien, []).extend(malas if isinstance(malas, list) else [malas])
    return out


def lee_gris(ruta, desde, n, ancho=135):
    """n fotogramas seguidos en gris pequeño desde el segundo «desde» (numpy uint8 [n, alto, ancho]).
    28-10-2026: por NÚMERO de fotograma (como los empareja el montaje), sin saltar por tiempo con «-ss»: la toma cortada (con
    audio) y el mate (sin audio) caían en fotogramas distintos y la sincronía daba un falso «desfasado −1»."""
    import numpy as np
    alto = int(round(ancho * 16 / 9 / 2)) * 2
    n0 = max(0, int(round(desde * (info_video(ruta, contar=False)["fps"] or 30))))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", ruta, "-map", "0:v:0", "-an", "-vf",
                          f"select=gte(n\\,{n0}),scale={ancho}:{alto},format=gray", "-fps_mode", "passthrough", "-frames:v", str(n),
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    k = len(raw) // (ancho * alto)
    return np.frombuffer(raw[:k * ancho * alto], np.uint8).reshape(k, alto, ancho)


def sincronia_mate(plate, matte, desde=None, n=240):
    """Compara el movimiento de la toma con el del mate (diferencias entre fotogramas seguidos, dentro de la silueta).
    Devuelve (desfase en fotogramas, fuerza de la señal). Desfase 0 = el recorte va clavado a la toma."""
    import numpy as np
    dur = info_video(plate, contar=False)["duracion"]
    desde = max(0.0, dur / 2 - 2) if desde is None else desde
    P_, M_ = lee_gris(plate, desde, n).astype(np.float32), lee_gris(matte, desde, n).astype(np.float32)
    k = min(len(P_), len(M_))
    if k < 30:
        return None, 0.0, 0.0
    P_, M_ = P_[:k], M_[:k]
    zona = (M_.mean(0) > 20)                                     # donde alguna vez hay persona
    sp = np.abs(np.diff(P_, axis=0))[:, zona].mean(1)            # movimiento de la toma
    sm = np.abs(np.diff(M_, axis=0))[:, zona].mean(1)            # movimiento del mate
    sp, sm = sp - sp.mean(), sm - sm.mean()
    if sp.std() < 1e-3 or sm.std() < 1e-3:
        return None, 0.0, 0.0
    mejor, corr = None, {}
    for L in range(-6, 7):
        a_, b_ = (sp[max(0, -L):len(sp) - max(0, L)], sm[max(0, L):len(sm) - max(0, -L)])
        c = float(np.corrcoef(a_, b_)[0, 1]) if len(a_) > 10 else -1
        corr[L] = c
        if mejor is None or c > corr[mejor] + 1e-6:
            mejor = L
    # con la cámara a «30 de movimiento» los desfases ±1 empatan con 0: cuenta como clavado si 0 está a la par del mejor
    if corr.get(0, -1) >= corr[mejor] - 0.02:
        mejor = 0
    return mejor, round(corr[mejor], 3), round(corr.get(0, -1), 3)


def comprobar_capas(plate, matte=None, behind=None, front=None, fps=None, sincronia=True):
    """Para (Bloqueo) si alguna capa no cuadra con la toma: fps, fotogramas, alfa o recorte desincronizado. Devuelve el informe."""
    ip = info_video(plate)
    fps = fps or ip["fps"]
    errores, informe = [], {"plate": ip}
    dur_p = ip["fotogramas"] / max(1e-6, ip["fps"])
    if abs(ip["fps"] - fps) > 0.01:
        aviso(f"{_os.path.basename(plate)} va a {ip['fps']:.2f} fps y el montaje a {fps:g}: se repiten fotogramas (proyecto antiguo). "
              "Los reels nuevos van a 60 de punta a punta (prepare.py).")
    for nombre, ruta, alfa in (("mate", matte, False), ("capa detrás", behind, True), ("capa delante", front, True)):
        if not ruta:
            continue
        if not _os.path.isfile(ruta):
            errores.append(f"falta la {nombre}: {ruta}")
            continue
        i = info_video(ruta)
        informe[nombre] = i
        objetivo = ip["fps"] if nombre == "mate" else fps          # el mate, a los fps de la toma; las capas, a los del montaje
        esperados = round(dur_p * objetivo)
        if abs(i["fps"] - objetivo) > 0.01:
            errores.append(f"{nombre} ({_os.path.basename(ruta)}) va a {i['fps']:.2f} fps y debería ir a {objetivo:g}: sácala a {objetivo:g} (nunca la mezcles con fps=)")
        elif i["fotogramas"] < esperados - 1:
            errores.append(f"{nombre} ({_os.path.basename(ruta)}) tiene {i['fotogramas']} fotogramas y harían falta {esperados}: está cortada (se congelaría)")
        elif nombre == "mate" and i["fotogramas"] > esperados + 1:
            errores.append(f"el mate tiene {i['fotogramas']} fotogramas y la toma {esperados}: es de otro corte")
        elif i["fotogramas"] > esperados + objetivo:
            aviso(f"{nombre} dura {i['fotogramas'] - esperados} fotogramas más que la toma (se recorta)")
        if alfa:
            if not any(x in i["pix_fmt"] for x in ("yuva", "rgba", "argb", "bgra", "abgr", "gbrap", "ya")):
                errores.append(f"{nombre} ({_os.path.basename(ruta)}) no tiene transparencia ({i['codec']} {i['pix_fmt']}): taparía todo el vídeo")
            if i["codec"] == "qtrle":
                # 30-10 velocidad 2: las capas internas del reel van en qtrle a propósito (expres.py render: la mitad de CPU). Solo el
                # montaje las lee; lo que va a Viegas Editor (subtítulos transparentes, capas para el alumno) sigue en ProRes 4444.
                pass
            j = lee_json(ruta + ".json", {}) or {}
            if j.get("fotogramas") and abs(j["fotogramas"] - i["fotogramas"]) > 0:
                errores.append(f"{nombre}: el render dijo {j['fotogramas']} fotogramas y el archivo tiene {i['fotogramas']} (render a medias)")
    if errores:
        raise Bloqueo("Las capas no cuadran con la toma: no monto nada", errores)
    if matte and sincronia:
        L, c, c0 = sincronia_mate(plate, matte)
        informe["sincronia_mate"] = {"desfase": L, "correlacion": c, "correlacion_en_0": c0}
        if L is None:
            aviso("No puedo medir la sincronía del recorte (casi no hay movimiento en el tramo): mira la hoja de fotogramas.")
        elif L != 0 and c >= 0.2 and c - c0 >= 0.05:
            raise Bloqueo(f"El recorte va desfasado {L:+d} fotogramas respecto a la toma (correlación {c})",
                          ["El texto detrás de la cabeza se vería mal. Vuelve a sacar el mate de ESTE cut.mp4 (matte.py) a sus mismos fps."])
        else:
            print(f"✓ recorte sincronizado con la toma (desfase {L}, correlación {c})")
    return informe


def filtro_proteger(spec, ancho, alto):
    """Zonas donde la capa «detrás» NO se pinta (se ve la toma original: micro, mesa, cuerpo de abajo).
    spec: «abajo:0.75» (todo por debajo del 75 % de la altura) · «x,y,w,h» en fracciones 0-1 o px · varias separadas por «;» · «ninguna»."""
    if not spec or spec.strip().lower() in ("ninguna", "no", "0"):
        return ""
    cajas = []
    for z in spec.split(";"):
        z = z.strip()
        if z.startswith("abajo:"):
            f = float(z.split(":")[1])
            cajas.append((0, int(alto * f), ancho, alto - int(alto * f)))
        elif z:
            v = [float(x) for x in z.split(",")]
            if all(x <= 1.0 for x in v):
                v = [v[0] * ancho, v[1] * alto, v[2] * ancho, v[3] * alto]
            cajas.append(tuple(int(x) for x in v))
    return "".join(f",drawbox=x={x}:y={y}:w={w}:h={h}:color=black@0.0:t=fill:replace=1" for x, y, w, h in cajas)


# ------------------------------------------------------------------------------------------------------------------
# 30-10-2026 · NÚMEROS EN CIFRAS. Whisper escribe a veces «Dos, las tipografías», «dos mil veintiséis», «2 .5», «diecisiete
# dólares» o «cincuenta por ciento». En los reels de Diego los números van SIEMPRE en cifras: «2,», «2026», «2,5», «17$», «50» + «%».
# cut.py la pasa a words.json en los cortes NUEVOS ("numeros_auto": false en keep.json la apaga); verificar_final.py la pasa a lo
# que oye y a los subtítulos antes de compararlos; captions.py avisa si quedan números en letras. Pruebas: probar_numeros.py.
# ------------------------------------------------------------------------------------------------------------------
_NUM_UNI = {"uno": 1, "un": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9}
_NUM_ESP = {"diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17,
            "dieciocho": 18, "diecinueve": 19, "veintiun": 21, "veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23,
            "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_NUM_DEC = {"veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}
_NUM_CEN = {"cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300, "trescientas": 300,
            "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500, "seiscientos": 600, "seiscientas": 600,
            "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800, "novecientos": 900, "novecientas": 900}
_NUM_PALABRA = set(_NUM_UNI) | set(_NUM_ESP) | set(_NUM_DEC) | set(_NUM_CEN) | {"cero", "mil", "millon", "millones"}
# «un/una/uno» sueltos NO son número («una vez», «uno de los»), salvo detrás de estas palabras («paso uno», «top uno»)
_NUM_TRAS_UNO = {"numero", "num", "paso", "top", "nivel", "fase", "parte", "capitulo", "version", "modulo", "leccion", "episodio",
                 "temporada", "dia", "puesto"}
_NUM_MESES = {"enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "setiembre", "octubre",
              "noviembre", "diciembre"}
# delante de una versión el decimal va con punto («Opus 5.5», «Kling 4.0»)
_NUM_PRODUCTOS = {"opus", "sonnet", "haiku", "claude", "gpt", "chatgpt", "gemini", "kling", "veo", "sora", "seedance", "wan", "flux",
                  "midjourney", "hailuo", "runway", "gen", "nano", "banana", "grok", "llama", "deepseek", "qwen", "mistral", "ios",
                  "android", "iphone", "windows", "macos", "python", "node", "version", "v", "codex", "cursor", "firefly", "suno",
                  "udio", "elevenlabs", "pika", "luma", "minimax", "seedream", "imagen", "dalle"}
_NUM_MONEDA = {"euros": "€", "euro": "€", "€": "€", "dolares": "$", "dolar": "$", "$": "$"}
_NUM_HORA_ANTES = {("a", "las"), ("a", "la"), ("son", "las"), ("es", "la"), ("desde", "las"), ("hasta", "las"), ("sobre", "las"),
                   ("hacia", "las"), ("eran", "las"), ("era", "la")}
_NUM_MIL_HECHAS = {"veces", "gracias", "amores", "vueltas", "maneras", "formas", "cosas", "historias", "razones"}


def _num_tok(w):
    """(delante, núcleo, detrás, núcleo normalizado) de una palabra: «¿Dos,» → («¿», «Dos», «,», «dos»)."""
    m = _re.match(r"^([¿¡«\"'(\[]*)(.*?)([.,;:!?…»\"')\]]*)$", str(w.get("w", "")), _re.S)
    pre, core, post = m.groups()
    n = _ud.normalize("NFD", core.lower())
    return pre, core, post, "".join(c for c in n if _ud.category(c) != "Mn")


def _num_fmt(v):
    """2026 → «2026» · 10000 → «10.000» (las de 4 cifras sin punto, como los años)."""
    return str(v) if v < 10000 else f"{v:,}".replace(",", ".")


def _num_inicio_frase(T, i):
    return i == 0 or any(c in T[i - 1][2] for c in ".!?:;…")


def _num_entero(T, i, solo_grupo=False):
    """Lee un entero desde T[i]: en letras («dos mil veintiséis») o cifras seguidas de mil/millones («2 mil»).
    solo_grupo: sin «mil» ni «millones» (la parte decimal). Devuelve dict(valor, j, letras, millon, en_millon) con j = primera
    palabra que NO entra, o None."""
    millones = miles = None
    grupo, estado, j, letras, mejor, en_millon = 0, "ini", i, 0, None, None
    while j < len(T):
        pre, core, post, n = T[j]
        if j > i and pre:                       # «¿», «"»… delante: empieza otra cosa
            break
        if j == i and _re.fullmatch(r"\d+", n):
            grupo, estado = int(n), "cifra"     # cifras: solo se unen con mil/millones
        elif j == i and n == "cero":
            estado = "cero"; letras += 1        # «cero coma cinco», «de cero a cien» (nada más detrás)
        elif n in _NUM_CEN and estado == "ini":
            grupo += _NUM_CEN[n]; estado = "cien" if n == "cien" else "cen"; letras += 1
        elif n in _NUM_DEC and estado in ("ini", "cen"):
            grupo += _NUM_DEC[n]; estado = "dec"; letras += 1
        elif (n in _NUM_ESP or n in _NUM_UNI) and estado in ("ini", "cen"):
            grupo += _NUM_ESP.get(n) or _NUM_UNI[n]; estado = "fin"; letras += 1
        elif n == "y" and estado == "dec" and not post and j + 1 < len(T) and T[j + 1][3] in _NUM_UNI and not T[j + 1][0]:
            j += 1                              # «treinta y cinco» (la «y» solo une decena con unidad)
            grupo += _NUM_UNI[T[j][3]]; estado = "fin"; letras += 2; post = T[j][2]
        elif n == "mil" and not solo_grupo and miles is None and estado != "cero" and (estado != "cifra" or grupo < 1000):
            miles = grupo if estado != "ini" else 1
            grupo, estado = 0, "ini"; letras += 1
        elif (n in ("millon", "millones") and not solo_grupo and millones is None and (grupo or miles)
              and (estado != "cifra" or grupo < 1000)):
            millones = (miles or 0) * 1000 + grupo
            miles, grupo, estado, en_millon = None, 0, "ini", j; letras += 1
        else:
            break
        valor = (millones or 0) * 10 ** 6 + (miles or 0) * 1000 + grupo
        mejor = {"valor": valor, "j": j + 1, "letras": letras, "millon": millones is not None, "en_millon": en_millon}
        if post:                                # «Dos,» → el número acaba aquí
            break
        j += 1
    return mejor


def _num_fraccion(T, j):
    """Tras «coma»/«punto»: «cinco» → «5», «cero cinco» → «05», «catorce» → «14», «5» → «5». Devuelve (texto, j) o None."""
    txt = ""
    while j < len(T) and T[j][3] == "cero" and not T[j][0]:
        txt += "0"; j += 1
        if T[j - 1][2]:
            return txt, j
    if j < len(T) and not T[j][0]:
        if _re.fullmatch(r"\d+", T[j][3]):
            return txt + T[j][3], j + 1
        e = _num_entero(T, j, solo_grupo=True)
        if e and e["valor"] < 1000 and e["letras"] and T[j][3] != "cero":
            return txt + str(e["valor"]), e["j"]
    return (txt, j) if txt else None


def _num_es_version(T, i, frac, hay_cantidad):
    """«Opus 5.5», «Kling 4.0», «Seedance 2 .5»: el decimal va con punto. «2,5 millones» o «2,5 %» son cantidades."""
    if hay_cantidad:
        return False
    if frac == "0":
        return True
    if i == 0 or T[i - 1][2]:
        return False
    p = T[i - 1]
    return p[3] in _NUM_PRODUCTOS or (p[1][:1].isupper() and not _num_inicio_frase(T, i - 1))


def _num_es_hora(T, i, j):
    prev = tuple(T[k][3] for k in range(max(0, i - 2), i))
    if len(prev) == 2 and prev in _NUM_HORA_ANTES and not T[i - 2][2] and not T[i - 1][2]:
        return True
    nx = [T[k][3] for k in range(j, min(len(T), j + 3))]
    return (nx[:2] in (["y", "media"], ["y", "cuarto"], ["menos", "cuarto"], ["en", "punto"]) or nx[:1] in (["am"], ["pm"])
            or (nx[:2] == ["de", "la"] and nx[2:3] in (["manana"], ["tarde"], ["noche"], ["madrugada"])))


def _num_sufijo(T, j, millon):
    """Lo que va pegado detrás del número: «por ciento» → palabra «%» · «euros» → «€» · «dólares» → «$» (y «de euros» tras millones).
    Devuelve (tipo, símbolo, j_fin) o None."""
    if j < len(T) and not T[j][0]:
        n = T[j][3]
        if n == "por" and not T[j][2] and j + 1 < len(T) and T[j + 1][3] in ("ciento", "cien") and not T[j + 1][0]:
            return "%", "%", j + 2
        if n in _NUM_MONEDA:
            return "moneda", _NUM_MONEDA[n], j + 1
        if millon and n == "de" and not T[j][2] and j + 1 < len(T) and T[j + 1][3] in _NUM_MONEDA and not T[j + 1][0]:
            return "moneda", _NUM_MONEDA[T[j + 1][3]], j + 2
    return None


def _num_palabra(base, w, start, end):
    x = dict(base)
    x.update(w=w, start=round(start, 3), end=round(end, 3))
    return x


def _num_lee(W, T, i):
    """Intenta convertir el número que empieza en W[i]. Devuelve (palabras nuevas, j) o None si no hay nada que cambiar."""
    pre, core, post, n = T[i]
    s_ = lambda k: float(W[k].get("start", 0))
    e_ = lambda k: float(W[k].get("end", W[k].get("start", 0)))
    # «100%» pegado → «100» + «%» (el % va siempre como palabra aparte, igual que «por ciento»)
    m = _re.fullmatch(r"(\d+(?:[.,]\d+)?)%", core)
    if m:
        corte = s_(i) + 0.65 * (e_(i) - s_(i))
        return [_num_palabra(W[i], pre + m.group(1).replace(".", ","), s_(i), corte), _num_palabra(W[i], "%" + post, corte, e_(i))], i + 1
    if n not in _NUM_PALABRA and not _re.fullmatch(r"\d+(?:[.,]\d+)?", n):
        return None
    # ---- 1 · la parte entera (y, si hay, la decimal)
    frac, sep_hablado = None, None
    dec_cifras = _re.fullmatch(r"(\d+)[.,](\d+)", n)
    if dec_cifras:
        if _re.fullmatch(r"\d{1,3}(\.\d{3})+", n):   # «1.000», «10.000»: ya son miles bien escritos
            return None
        ent = {"valor": int(dec_cifras.group(1)), "j": i + 1, "letras": 0, "millon": False, "en_millon": None}
        frac, sep_hablado = dec_cifras.group(2), "cifra"
    else:
        ent = _num_entero(T, i)
        if ent is None:
            return None
    j = ent["j"]
    if frac is None and not T[j - 1][2] and not ent["millon"] and j < len(T) and not T[j][0]:
        mm = _re.fullmatch(r"\.(\d+)", T[j][1])
        if mm and ent["letras"] == 0:                  # «2» + «.5» (Whisper parte los decimales)
            frac, sep_hablado, j = mm.group(1), "cifra", j + 1
        elif T[j][3] in ("coma", "punto") and not T[j][2]:
            f_ = _num_fraccion(T, j + 1)
            if f_ and (T[j][3] == "coma" or _num_es_version(T, i, f_[0], False)):
                frac, sep_hablado, j = f_[0], T[j][3], f_[1]
    # «uno coma cinco millones» → «1,5» + «M»
    millon_tras_decimal = None
    if frac is not None and not T[j - 1][2] and j < len(T) and T[j][3] in ("millon", "millones") and not T[j][0]:
        millon_tras_decimal = j
        j += 1
    es_millon = ent["millon"] or millon_tras_decimal is not None
    suf = None if T[j - 1][2] else _num_sufijo(T, j, es_millon)
    # ---- 2 · ¿se convierte? (horas, frases hechas, «un/una/uno» sueltos)
    solo = j - i == 1 and frac is None
    if _num_es_hora(T, i, j) and (ent["letras"] or frac is not None):
        return None
    if solo and ent["letras"] and suf is None:
        nxt = [T[k][3] for k in range(j, min(len(T), j + 3))]
        prev = [T[k][3] for k in range(max(0, i - 3), i)]
        if n in ("cero", "ciento"):                       # «desde cero»; «ciento» suelto no es nada
            if not (n == "cero" and nxt[:1] in (["a"], ["o"], ["y"]) and len(nxt) > 1 and (nxt[1] in _NUM_PALABRA or nxt[1].isdigit())):
                return None
        if n in ("un", "una", "uno"):
            ok = bool(prev) and prev[-1] in _NUM_TRAS_UNO and not T[i - 1][2]                       # «paso uno», «top uno»
            ok = ok or (n == "uno" and _num_inicio_frase(T, i) and post[:1] in (":", ",", ".", ";"))   # «Uno: un rol. Dos: …»
            ok = ok or (n == "uno" and nxt[:1] == ["dos"])                                             # «uno, dos, tres»
            ok = ok or (not post and nxt[:1] == ["de"] and len(nxt) > 1 and nxt[1] in _NUM_MESES)    # «uno de mayo»
            ok = ok or (not post and nxt[:2] == ["de", "cada"])                                      # «uno de cada tres»
            ok = ok or (not post and nxt[:1] in (["o"], ["u"], ["y"], ["a"]) and len(nxt) > 1
                        and (nxt[1] in _NUM_PALABRA - {"un", "una", "uno"} or nxt[1].isdigit()))     # «una o dos veces»
            if not ok:
                return None
        if n == "dos" and ((prev[-1:] in (["los"], ["las"]) and not T[i - 1][2]) or nxt[:2] == ["por", "tres"]):
            return None                                   # «los dos», «en un dos por tres»
        if n == "tres" and (prev[-2:] == ["dos", "por"] or prev[-3:] == ["a", "la", "de"]):
            return None                                   # «… dos por tres», «a la de tres»
        if n == "mil" and ((nxt[:1] and nxt[0] in _NUM_MIL_HECHAS) or nxt[:2] in (["y", "una"], ["y", "un"], ["por", "hora"])):
            return None                                   # «mil veces», «las mil y una»
        if n == "cuatro" and nxt[:1] == ["gatos"]:
            return None
    if solo and not ent["letras"] and suf is None:        # cifras sueltas («2026», «17»): ya están bien
        return None
    # ---- 3 · el texto en cifras
    v = ent["valor"]
    sep = "." if frac is not None and _num_es_version(T, i, frac, es_millon or suf is not None) else ","
    if frac is not None:
        num, con_m = f"{v}{sep}{frac}", millon_tras_decimal is not None
    elif ent["millon"] and v % 10 ** 4 == 0:
        num, con_m = f"{v / 10 ** 6:.2f}".rstrip("0").rstrip(".").replace(".", ","), True
    else:
        num, con_m = _num_fmt(v), False
    # tiempos: el número, de su primera a su última palabra; la «M» y el «%», con los suyos
    k_m = millon_tras_decimal if millon_tras_decimal is not None else ent["en_millon"]
    fin = suf[2] if suf else j
    cola = T[fin - 1][2]                                  # «.», «,», «?»… de la última palabra
    es_pct = bool(suf) and suf[0] == "%"
    simbolo = suf[1] if suf and suf[0] == "moneda" else ""
    salida = []
    if con_m:
        salida.append(_num_palabra(W[i], pre + num, s_(i), e_(k_m - 1)))
        salida.append(_num_palabra(W[k_m], "M" + simbolo + ("" if es_pct else cola), s_(k_m), e_(j - 1) if es_pct else e_(fin - 1)))
    else:
        salida.append(_num_palabra(W[i], pre + num + simbolo + ("" if es_pct else cola), s_(i), e_(j - 1) if es_pct else e_(fin - 1)))
    if es_pct:
        salida.append(_num_palabra(W[j], "%" + cola, s_(j), e_(fin - 1)))
    if fin == i + 1 and len(salida) == 1 and salida[0]["w"] == W[i].get("w"):
        return None                                       # «Opus 5.5», «2,5»: ya estaba bien
    return salida, fin


def numeros_a_cifras(words, cambios=None):
    """Pasa a cifras los números de una lista de palabras {w, start, end} (words.json, lo que oye Whisper, los subtítulos).
    Une cada número en UNA palabra con el inicio de la primera y el final de la última:
      «dos mil veintiséis» → «2026» · «Dos,» → «2,» · «treinta y cinco» → «35» · «dos coma cinco» / «2 .5» / «2.5» → «2,5»
      «uno coma cinco millones» → «1,5» + «M» · «cincuenta por ciento» → «50» + «%» (palabra aparte) · «diecisiete dólares» → «17$»
      «mil euros» → «1000€» · «Uno: un rol.» → «1: un rol.» (lista) · «número uno», «paso uno», «top uno» → «1».
    Se quedan como están: «un/una/uno» sueltos («una vez», «uno de los»), ordinales («primero», «tercer», «segundo»), frases
    hechas («desde cero», «en un dos por tres», «mil veces», «los dos»), «tres y cinco» → «3 y 5», versiones con punto
    («Opus 5.5», «Kling 4.0») y horas («a las cinco y media»). Conserva ¿¡ delante y .,?! detrás.
    Devuelve una lista NUEVA (no toca la de entrada). Si se pasa «cambios» (lista), añade (antes, después, segundo) por cada cambio."""
    W = list(words)
    T = [_num_tok(w) for w in W]
    out, i = [], 0
    while i < len(W):
        r = _num_lee(W, T, i)
        if r is None:
            out.append(W[i])
            i += 1
            continue
        nuevas, j = r
        if cambios is not None:
            cambios.append((" ".join(str(W[k].get("w", "")) for k in range(i, j)), " ".join(x["w"] for x in nuevas),
                            round(float(W[i].get("start", 0)), 2)))
        out.extend(nuevas)
        i = j
    return out


# ------------------------------------------------------------------------------------------------------------------
# Carpeta del kit (lo que instala instalar.py, fuera de la skill): ~/.editar-reels
#   python/   entorno de Python con faster-whisper, numpy, pillow, opencv (y PyTorch si se eligió el recorte)
#   node/     Playwright (para los gráficos, los subtítulos y la música)
#   modelos/  whisper-<modelo>/ (Whisper descargado) y rvm_resnet50_fp32.torchscript (recorte, opcional)
#   kit.json  qué hay instalado y dónde
# ------------------------------------------------------------------------------------------------------------------
SKILL = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))


def kit_dir():
    return _os.environ.get("REELS_KIT") or _os.path.join(_os.path.expanduser("~"), ".editar-reels")


def kit():
    return lee_json(_os.path.join(kit_dir(), "kit.json"), {}) or {}


def modelo_rvm():
    for r in (kit().get("rvm"), _os.path.join(kit_dir(), "modelos", "rvm_resnet50_fp32.torchscript"),
              _os.path.join(SKILL, "models", "rvm_resnet50_fp32.torchscript")):
        if r and _os.path.isfile(r):
            return r
    return None


WHISPER_NOMBRES = {"turbo": "large-v3-turbo", "large": "large-v3", "large-v3-turbo": "large-v3-turbo"}
_WH = {}


def _dlls_cuda():
    """CTranslate2 (faster-whisper) necesita cublas y cudnn en Windows: valen los que traen PyTorch o los paquetes nvidia-*."""
    import importlib.util
    for paq in ("torch", "nvidia.cublas", "nvidia.cudnn", "nvidia.cuda_runtime"):
        try:
            sp = importlib.util.find_spec(paq)
        except Exception:
            sp = None
        for raiz in (getattr(sp, "submodule_search_locations", None) or []):
            for sub in ("lib", "bin"):
                d = _os.path.join(raiz, sub)
                if _os.path.isdir(d):
                    if hasattr(_os, "add_dll_directory"):
                        try:
                            _os.add_dll_directory(d)
                        except Exception:
                            pass
                    _os.environ["PATH"] = d + _os.pathsep + _os.environ.get("PATH", "")


def ruta_modelo_whisper(nombre="turbo"):
    """La carpeta del modelo ya descargado por instalar.py (funciona sin internet) o, si no está, su nombre (se descarga solo)."""
    n = WHISPER_NOMBRES.get(nombre, nombre)
    for d in (_os.path.join(kit_dir(), "modelos", f"whisper-{n}"), _os.path.join(kit_dir(), "modelos", f"whisper-{nombre}")):
        if _os.path.isfile(_os.path.join(d, "model.bin")):
            return d
    return n


class _Whisper:
    """Whisper con faster-whisper (en la tarjeta NVIDIA si se puede; si no, en el procesador) o mlx-whisper en un Mac con Apple silicon.
    .transcribe(audio, language, word_timestamps, condition_on_previous_text, initial_prompt, temperature, beam_size)
    devuelve {"text", "segments": [{"text", "no_speech_prob", "avg_logprob", "words": [{"word", "start", "end", "probability"}]}]}."""

    def __init__(self, nombre="turbo", cpu=False):
        import numpy as np
        self.nombre, self.motor, self.dispositivo, self.m = nombre, None, "cpu", None
        if sys.platform == "darwin" and platform.machine() == "arm64" and not cpu and _os.environ.get("REELS_MLX", "1") != "0":
            try:
                import mlx_whisper  # noqa: F401
                self.motor, self.dispositivo = "mlx", "mac"
                self.repo = {"small": "mlx-community/whisper-small-mlx", "medium": "mlx-community/whisper-medium-mlx"}.get(
                    nombre, "mlx-community/whisper-large-v3-turbo")
                return
            except Exception:
                pass
        from faster_whisper import WhisperModel
        ruta = ruta_modelo_whisper(nombre)
        if not cpu and sys.platform != "darwin" and _os.environ.get("REELS_WHISPER_CPU") != "1":
            _dlls_cuda()
            try:
                m = WhisperModel(ruta, device="cuda", compute_type="float16")
                list(m.transcribe(np.zeros(16000, np.float32), language="es")[0])   # prueba de verdad (si falta cudnn, falla aquí)
                self.m, self.dispositivo = m, "cuda"
            except Exception as e:
                if "CUDA" not in str(e) and "cuda" not in str(e) and "dll" not in str(e).lower():
                    print(f"(Whisper no puede usar la tarjeta gráfica ({type(e).__name__}); va por el procesador, más lento)", flush=True)
        if self.m is None:
            self.m = WhisperModel(ruta, device="cpu", compute_type="int8", cpu_threads=_os.cpu_count() or 4)
        self.motor = "faster-whisper"

    @staticmethod
    def load_audio(ruta):
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", ruta, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0

    def transcribe(self, audio, language="es", word_timestamps=True, condition_on_previous_text=False, initial_prompt=None,
                   temperature=0, beam_size=None, **_):
        import numpy as np
        if isinstance(audio, str):
            audio = self.load_audio(audio)
        audio = np.asarray(audio, dtype=np.float32)
        if self.motor == "mlx":
            import mlx_whisper
            return mlx_whisper.transcribe(audio, path_or_hf_repo=self.repo, language=language, word_timestamps=word_timestamps,
                                          condition_on_previous_text=condition_on_previous_text, initial_prompt=initial_prompt,
                                          temperature=temperature)
        segs, _info = self.m.transcribe(audio, language=language, word_timestamps=word_timestamps,
                                        beam_size=beam_size or (5 if self.dispositivo == "cuda" else 2),
                                        condition_on_previous_text=condition_on_previous_text, initial_prompt=initial_prompt,
                                        temperature=temperature, vad_filter=False)
        out = [{"text": sg.text, "no_speech_prob": sg.no_speech_prob, "avg_logprob": sg.avg_logprob,
                "words": [{"word": w.word, "start": w.start, "end": w.end, "probability": w.probability} for w in (sg.words or [])]}
               for sg in segs]
        return {"text": "".join(x["text"] for x in out), "segments": out}


def whisper(nombre="turbo", cpu=False):
    """El mismo modelo para todos los scripts (se carga una vez por proceso)."""
    clave = (nombre, cpu)
    if clave not in _WH:
        try:
            _WH[clave] = _Whisper(nombre, cpu)
        except ImportError:
            raise Bloqueo("Falta faster-whisper (la transcripción)", ['Prepara el equipo: python "<skill>/scripts/instalar.py" --instalar'])
    return _WH[clave]


def chrome():
    """Chrome o Edge del sistema (Playwright los usa si están; si no, su propio Chromium)."""
    loc = _os.environ.get("LOCALAPPDATA") or ""
    for r in (_os.environ.get("CHROME_PATH"), kit().get("chrome"),
              "C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
              _os.path.join(loc, "Google/Chrome/Application/chrome.exe"),
              "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              "/Applications/Chromium.app/Contents/MacOS/Chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if r and _os.path.isfile(r):
            return r
    return None


def entorno_node():
    """Variables para lanzar node con el Playwright del kit."""
    env = dict(_os.environ)
    nm = _os.path.join(kit_dir(), "node", "node_modules")
    env["NODE_PATH"] = nm + (_os.pathsep + env["NODE_PATH"] if env.get("NODE_PATH") else "")
    env["REELS_KIT"] = kit_dir()
    nav = _os.path.join(kit_dir(), "navegadores")
    if _os.path.isdir(nav):
        env["PLAYWRIGHT_BROWSERS_PATH"] = nav
    return env


def node():
    """Ruta de node (el del sistema)."""
    import shutil as _sh
    return _sh.which("node") or kit().get("node") or "node"


def medir_lufs(ruta):
    """(LUFS integrados, pico real en dBTP) de un audio o vídeo."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", ruta, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace").stderr
    I = _re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
    TP = _re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)
    return (float(I[-1]) if I else None), (float(TP[-1]) if TP else None)


def masterizar(entrada, salida, lufs=-14.0, tp=-1.5):
    """Máster a «lufs» con pico real ≤ tp: loudnorm en dos pasadas (lineal) y, si con eso no llega (voz con picos), un limitador
    suave y otra vuelta. Devuelve (LUFS, pico) medidos en la salida."""
    m = subprocess.run(["ffmpeg", "-hide_banner", "-i", entrada, "-af", f"loudnorm=I={lufs}:TP={tp}:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    j = _json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    af = (f"loudnorm=I={lufs}:TP={tp}:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
          f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true,aresample=48000")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", entrada, "-af", af, "-c:a", "pcm_s24le", salida], check=True)
    I, TP = medir_lufs(salida)
    lim = 10 ** ((tp - 0.6) / 20)
    for _ in range(3):
        if I is None or (abs(I - lufs) <= 0.4 and TP is not None and TP <= tp + 0.3):
            break
        g = lufs - I
        tmp = salida + ".tmp.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", salida, "-af",
                        f"volume={g:.2f}dB,alimiter=limit={lim:.4f}:attack=4:release=60:level=false,aresample=48000", "-c:a", "pcm_s24le", tmp], check=True)
        _os.replace(tmp, salida)
        I, TP = medir_lufs(salida)
    return I, TP
