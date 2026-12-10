"""Pasada 5 · Sonido: voz limpia + efectos en sus eventos + música con ducking + máster a −14 LUFS (montar.py --final lo lanza solo).

  python mix.py --work trabajo --sfx trabajo/sfx.json --music trabajo/musica.wav --video trabajo/reel-video.mp4 --out trabajo/reel-final.mp4

sfx.json (lo escribe Claude a partir del plan de gráficos; dB respecto al pico del archivo):
[
  {"file": "sfx/impact.wav",  "t": 0.00, "db": -16},     ← golpe del gancho
  {"file": "sfx/whoosh.wav",  "t": 2.26, "db": -21},     ← entra una tarjeta (20-40 ms antes del visual)
  {"file": "sfx/uiclick.wav", "t": 3.20, "db": -22, "max": 0.3}
]
Regla: los efectos van 20-25 dB por debajo de la voz, suaves y SOLO en los momentos clave. Que acompañen, que no tapen.
Blindaje 28-10-2026 (valores de Diego, memoria voz-sin-reductor-con-graves y nota H24):
  · Voz SIN reductor de ruido (suena enlatada) ni quitaclics: una sola cadena (comun.VOZ_CADENA, 08-11-2026, la misma que el
    máster de editar-youtube-claude): corte a 40 Hz, +5 dB de graves a 120 Hz y compresor suave. Va SOLO en la voz y ANTES de
    mezclar; sobre la mezcla, solo loudnorm en dos pasadas (−14 LUFS / −1,5 dBTP). --vozfx cambia la cadena (afftdn y
    adeclick paran).
  · Música lo-fi a −24 dB de la voz (LUFS) y 3 dB más abajo mientras se habla (--music-under / --duck, o el perfil).
  · Para (código 3) si un efecto suena más fuerte que la voz; avisa si hay demasiados efectos.
  · Con --video y --out, al terminar pasa SOLA la puerta final (verificar_final.py) y, si falla, sale con código 3 (--sin-verificar).
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, json, os, re, subprocess
import comun  # consola UTF-8 en Windows
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--work", default="trabajo")
ap.add_argument("--sfx", default="")
ap.add_argument("--music", default="")
ap.add_argument("--music-under", type=float, default=None, help="dB de la música por debajo de la voz (por defecto el perfil, o 24)")
ap.add_argument("--duck", type=float, default=None, help="dB extra bajo la voz mientras se habla (por defecto 3)")
ap.add_argument("--sin-verificar", action="store_true", help="no pasar la puerta final al terminar (no recomendado)")
ap.add_argument("--verificar-args", default="", help="argumentos extra para verificar_final.py, con = (p. ej. --verificar-args=\"--plan trabajo/plan.json\")")
ap.add_argument("--video", default="", help="vídeo final sin audio masterizado: si se indica, se crea --out con el máster")
ap.add_argument("--out", default="")
ap.add_argument("--lufs", type=float, default=-14)
ap.add_argument("--tp", type=float, default=-1.5)
ap.add_argument("--vozfx", default=comun.VOZ_CADENA,
                help="cadena de ffmpeg para la voz (solo la voz, antes de mezclar). Por defecto: corte a 40 Hz,"
                     " +5 dB de graves a 120 Hz y compresor suave; sin afftdn ni adeclick")
a = ap.parse_args()
comun.comprobar_cadena_voz(a.vozfx)   # 08-11: afftdn / adeclick paran
_perf = (comun.perfil(a.work) or {}).get("audio", {})
if a.music_under is None:
    a.music_under = abs(float(_perf.get("musica_db", -24)))
if a.duck is None:
    a.duck = float(_perf.get("duck_db", 3))
print(f"voz: {a.vozfx.split(',acompressor')[0]} · música {-a.music_under:g} dB bajo la voz (ducking {a.duck:g} dB)")
P = lambda f: os.path.join(a.work, f)
SR = 48000
words = json.load(open(P("words.json"), encoding="utf-8"))
KEEP, DUR = words["segments"], words["duration"]
if a.video and os.path.isfile(a.video):   # 28-10: con un CTA más largo que la voz, el máster llega al final del vídeo
    try:   # (antes «-shortest» cortaba la cola del CTA y había que alargar words.json a mano y mezclar otra vez)
        _dv = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.video],
                                   capture_output=True, text=True).stdout.strip() or 0)
        if _dv > DUR + 0.001:
            print(f"(el vídeo dura {_dv:.2f} s y la voz {DUR:.2f} s: la música y el máster llegan hasta el final del vídeo)")
            DUR = _dv
    except Exception:
        pass


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True)


def load(path, maxdur=None):
    cmd = ["ffmpeg", "-v", "error", "-i", path] + (["-t", str(maxdur)] if maxdur else []) + ["-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).reshape(-1, 2).copy()


def lufs(x):
    x.astype(np.float32).tofile(P("_tmp.f32"))
    r = run(["ffmpeg", "-hide_banner", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", P("_tmp.f32"), "-af", "ebur128", "-f", "null", "-"]).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])


# 1 · Voz: desde el WAV original con los mismos tramos, limpia
parts, labels = [], ""
for i, (s, e) in enumerate(KEEP):
    parts.append(f"[0:a]atrim={s}:{e},asetpts=PTS-STARTPTS,afade=t=in:d=0.012,afade=t=out:st={e - s - 0.012:.3f}:d=0.012[a{i}]")
    labels += f"[a{i}]"
parts.append(f"{labels}concat=n={len(KEEP)}:v=0:a=1,{a.vozfx},aformat=channel_layouts=stereo[v]")
run(["ffmpeg", "-v", "error", "-y", "-i", P("audio48k.wav"), "-filter_complex", ";".join(parts), "-map", "[v]", "-ar", str(SR), "-c:a", "pcm_f32le", P("voz.wav")])
voz = load(P("voz.wav"))
n = int(DUR * SR) + SR
mix = np.zeros((n, 2), np.float32); mix[:min(n, len(voz))] = voz[:n]

# 2 · Efectos (suaves y solo en los momentos clave: se comprueba que ninguno suene más que la voz)
pico_voz = 20 * np.log10(max(1e-6, float(np.abs(voz).max())))
fuertes = []
if a.sfx:
    _evs = json.load(open(a.sfx, encoding="utf-8"))
    if len(_evs) > max(4, DUR / 3):
        comun.aviso(f"{len(_evs)} efectos en {DUR:.0f} s: demasiados. La norma es suaves y solo en los momentos clave (gancho, CTA, cambios de escena).")
    for ev in _evs:
        s = load(ev["file"] if os.path.isabs(ev["file"]) else os.path.join(os.path.dirname(a.sfx), ev["file"]), ev.get("max"))
        if ev.get("max"):
            f = int(0.04 * SR); s[-f:] *= np.linspace(1, 0, f)[:, None]
        i = int(round(ev["t"] * SR)); j = min(n, i + len(s))
        _pk = 20 * np.log10(max(1e-6, float(np.abs(s[:j - i]).max()) * 10 ** (ev["db"] / 20))) if j > i else -99
        if _pk > pico_voz - 3:
            fuertes.append(f"{os.path.basename(ev['file'])} en {ev['t']:.2f} s: pico {_pk:.1f} dB y la voz {pico_voz:.1f} dB (baja su «db» al menos {_pk - pico_voz + 8:.0f} dB)")
        mix[i:j] += s[:j - i] * (10 ** (ev["db"] / 20))
    print(f"efectos: {len(_evs)}")
if fuertes:
    raise comun.Bloqueo("Hay efectos que suenan tan fuertes como la voz (tienen que ir 20-25 dB por debajo)", fuertes)

# 3 · Música con ducking bajo la voz
if a.music:
    mus = load(a.music)[:n]; mus = np.pad(mus, ((0, n - len(mus)), (0, 0)))
    win = int(0.02 * SR)
    env = np.sqrt(np.convolve(voz[:, 0] ** 2, np.ones(win) / win, mode="same"))
    act = np.zeros(n, np.float32); act[:len(env)] = (env > 10 ** (-38 / 20))
    at, rl = np.exp(-1 / (0.04 * SR)), np.exp(-1 / (0.45 * SR))
    duck = np.empty_like(act); g = 0.0
    for k in range(n):
        c = at if act[k] > g else rl
        g = c * g + (1 - c) * act[k]; duck[k] = g
    base = lufs(voz) - a.music_under - lufs(mus)
    t = np.arange(n) / SR
    gain = 10 ** (base / 20) * 10 ** (-a.duck * duck / 20) * np.clip(t / 0.6, 0, 1) * np.clip((DUR - t) / 1.5, 0, 1)
    mix += mus * gain[:, None]
    print(f"música: {base:+.1f} dB de base · ducking {a.duck} dB")

# 4 · Máster (loudnorm en dos pasadas)
mix[:int(DUR * SR)].astype(np.float32).tofile(P("_mezcla.f32"))
run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", P("_mezcla.f32"), "-c:a", "pcm_f32le", P("mezcla.wav")])
I_m, TP_m = comun.masterizar(P("mezcla.wav"), P("master.wav"), a.lufs, a.tp)
print(f"máster de audio: {I_m} LUFS · pico real {TP_m} dBTP")
for f in ("_tmp.f32", "_mezcla.f32"):
    if os.path.exists(P(f)): os.remove(P(f))

final = P("master.wav")
if a.video and a.out:
    run(["ffmpeg", "-v", "error", "-y", "-i", a.video, "-i", P("master.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
         "-shortest", "-movflags", "+faststart", a.out])
    final = a.out
r = run(["ffmpeg", "-hide_banner", "-i", final, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr   # 30-10 velocidad 2: -vn (sin descodificar la imagen)
lufs = re.findall(r'I:\s+(-?[\d.]+) LUFS', r)[-1]
peak = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r)[-1]
print(f"máster: {lufs} LUFS · pico {peak} dBTP → {final}")
if a.video and a.out and not a.sin_verificar:
    import shlex, sys
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "verificar_final.py"), "--video", a.out, "--work", a.work,
           *shlex.split(a.verificar_args.replace("\\", "/") if os.name == "nt" else a.verificar_args)]   # 28-10: shlex se comía las «\» de Windows
    print("\nPuerta final (verificar_final.py)…")
    r = subprocess.run(cmd)
    if r.returncode != 0:
        print(f"\n✗ {os.path.basename(a.out)} NO está listo: arregla la lista de arriba antes de entregarlo.")
        raise SystemExit(comun.CODIGO_BLOQUEO)
