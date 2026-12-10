"""Pasada 1 · Transcripción palabra a palabra con Whisper (faster-whisper) → words-raw.json / words-literal.json

  python transcribe.py --audio trabajo/audio16k.wav --out trabajo/words-raw.json --vocab "Claude, Claude Code, reels"
  python transcribe.py --audio trabajo/audio16k.wav --out trabajo/words-literal.json --literal --vocab "…"   (ESCUCHA LITERAL)

--vocab: nombres propios y marcas del vídeo, separados por comas. Sin esto, Whisper escribe «Códex» o «rail».
--literal: segunda pasada OBLIGATORIA antes de cortar. Escribe TAMBIÉN los tropiezos, las palabras a medias y las muletillas
  («Ahora es-… ahora imagina», «vale, venga»). Corta el audio en golpes de voz (silencios ≥ 0,3 s) y transcribe cada uno
  SOLO: sin contexto, Whisper no puede pegar el falso inicio a la frase buena. La lee escucha_literal.py.
--cpu: sin tarjeta gráfica (más lento).
Salida: {"text", "words": [{w, start, end, p}]}. Las palabras conservan su puntuación (¿? ¡! incluidos).
Guarda una copia en <carpeta de salida>/.cache-whisper: si el audio no cambia, la segunda vez tarda 0 s.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, hashlib, json, os, shutil, sys, time
import comun

ap = argparse.ArgumentParser()
ap.add_argument("--audio", required=True)
ap.add_argument("--out", default="words-raw.json")
ap.add_argument("--lang", default="es")
ap.add_argument("--model", default="turbo")
ap.add_argument("--vocab", default="")
ap.add_argument("--literal", action="store_true", help="escribir también tropiezos, palabras a medias y muletillas (por trozos de voz)")
ap.add_argument("--cpu", action="store_true", help="no usar la tarjeta gráfica")
a = ap.parse_args()

# Solo ejemplos de habla con titubeos: si se le escribe una instrucción, Whisper la «oye» en los trozos casi en silencio
PROMPT_LITERAL = "Eh... este, o sea, eh, la, la skill. Bueno, eh, vamos, vamos a ver. Mmm, vale, así que, así que lo hago."
ECO = set(comun.norm_txt(x) for x in (PROMPT_LITERAL + " transcripción literal").split())
VERSION_LITERAL = "literal-por-trozos-v4"

# caché por la HUELLA del audio (no por su fecha): rehacer el proyecto no vuelve a transcribir
_h = hashlib.sha256()
with open(a.audio, "rb") as _fa:
    for _b in iter(lambda: _fa.read(1 << 20), b""):
        _h.update(_b)
clave = f"{_h.hexdigest()}:{a.model}:{a.lang}:{a.vocab}:{VERSION_LITERAL if a.literal else 'normal'}:fw"
cache_dir = os.path.join(os.path.dirname(os.path.abspath(a.out)), ".cache-whisper")
cache_f = os.path.join(cache_dir, f"{hashlib.sha256(clave.encode()).hexdigest()[:24]}.json")
if os.path.isfile(cache_f) and os.path.getsize(cache_f) > 50:
    shutil.copy2(cache_f, a.out)
    d_c = json.load(open(a.out, encoding="utf-8"))
    print(d_c.get("text", ""))
    print(f"(caché) {len(d_c.get('words', []))} palabras reutilizadas → {a.out}")
    sys.exit(0)


def trozos_de_voz(audio, sr=16000, hop=0.01, pausa=0.3, maximo=25.0):
    """Golpes de voz separados por silencios ≥ pausa (energía cada 10 ms). Cada trozo se transcribe SOLO."""
    import numpy as np
    n, w = int(sr * hop), int(sr * 0.03)
    nfr = max(1, (len(audio) - w) // n)
    idx = np.arange(nfr)[:, None] * n + np.arange(w)[None, :]
    db = 20 * np.log10(np.maximum(1e-6, np.sqrt((audio[idx] ** 2).mean(1))))
    suelo, voz = np.percentile(db, 10), np.percentile(db, 95)
    on = db > max(suelo + 10, voz - 26)
    tr, ini, hueco = [], None, 0
    for i, v in enumerate(on):
        if v:
            if ini is None:
                ini = i
            hueco = 0
        elif ini is not None:
            hueco += 1
            if hueco * hop >= pausa:
                tr.append([ini * hop, (i - hueco + 1) * hop]); ini = None; hueco = 0
    if ini is not None:
        tr.append([ini * hop, nfr * hop])
    out = []
    for t0, t1 in tr:
        if t1 - t0 < 0.12:
            continue
        while t1 - t0 > maximo:   # trozos largos: se parten (Whisper escucha 30 s de una vez)
            out.append([t0, t0 + maximo]); t0 += maximo
        out.append([t0, t1])
    return out


ALUCINA = ("gracias por ver", "subtítulos", "suscríbete", "suscribete", "amara.org", "gracias.", "corrupted")
t_ini = time.time()
M = comun.whisper(a.model, cpu=a.cpu)
audio = M.load_audio(a.audio)
if a.literal:
    tr = trozos_de_voz(audio)
    print(f"escucha literal: {len(tr)} trozos de voz · {M.dispositivo}", flush=True)
    words, textos = [], []
    for k, (t0, t1) in enumerate(tr):
        i0, i1 = max(0, int((t0 - 0.12) * 16000)), min(len(audio), int((t1 + 0.12) * 16000))
        largo = t1 - t0
        # en trozos muy cortos, sin texto de arranque: con tan poco audio se repite en bucle
        prompt = (a.vocab + " " + PROMPT_LITERAL).strip() if largo >= 1.0 else None
        r = M.transcribe(audio[i0:i1], language=a.lang, word_timestamps=True, condition_on_previous_text=False, temperature=0,
                         initial_prompt=prompt)
        for seg in r["segments"]:
            if seg.get("no_speech_prob", 0) > 0.6 and seg.get("avg_logprob", 0) < -1.0:
                continue
            txt = seg["text"].strip()
            if largo < 1.2 and txt.lower().lstrip("¡¿\"«( ").startswith(ALUCINA):
                continue
            ws = [w for w in seg.get("words", []) if w["word"].strip()]
            tk = [comun.norm_txt(x["word"]) for x in ws]
            if len(tk) >= 4 and sum(t in ECO for t in tk) / len(tk) > 0.8:
                continue   # eco del texto de arranque en un trozo casi sin voz: no se ha dicho
            if any(tk[j] == tk[j + 1] == tk[j + 2] == tk[j + 3] for j in range(len(tk) - 3)) or len(tk) > 8 * max(0.5, largo) + 4:
                print(f"  trozo {t0:.2f}–{t1:.2f} s: Whisper se ha ido en bucle; lo dejo sin texto (escucha_literal lo marca como voz sin escribir)")
                continue
            for w in ws:
                words.append({"w": w["word"].strip(), "start": round(i0 / 16000 + w["start"], 3), "end": round(i0 / 16000 + w["end"], 3),
                              "p": round(w.get("probability", 0), 3), "trozo": k})
            textos.append(txt)
    words.sort(key=lambda w: w["start"])
    texto = " / ".join(textos)
else:
    res = M.transcribe(audio, language=a.lang, word_timestamps=True, condition_on_previous_text=False, initial_prompt=a.vocab or None,
                       temperature=0)
    words = [{"w": w["word"].strip(), "start": round(w["start"], 3), "end": round(w["end"], 3), "p": round(w.get("probability", 0), 3)}
             for seg in res["segments"] for w in seg.get("words", []) if w["word"].strip()]
    texto = res["text"].strip()
out = {"text": texto, "words": words, "motor": f"{M.motor} · {M.dispositivo}"}
if a.literal:
    out.update(literal=True, modelo=a.model)
json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
try:
    os.makedirs(cache_dir, exist_ok=True)
    shutil.copy2(a.out, cache_f)
except Exception:
    pass
print(texto)
print(f"{len(words)} palabras · {M.motor} en {M.dispositivo} · {time.time() - t_ini:.1f} s{' · literal' if a.literal else ''} → {a.out}")
