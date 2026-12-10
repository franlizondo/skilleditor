"""Comprobación OBLIGATORIA de empalmes (norma de Diego, 01-11-2026, vídeo «Claude 2.0 - las novedades»).
«Hay palabras que se cortan cuando voy hablando»: ninguna versión se da por buena sin pasar esto con 0 fallos.

  python verificar_empalmes.py --fuente <voz de la toma .wav/.mp4> --edl <edl.json | keep.json> [--palabras <palabras.json>]
                               [--montaje <audio montado .wav>] [--salida <carpeta>] [--ok 29.0,105.3] [--reparar <edl-nuevo.json>]

Qué mira en CADA empalme (final de una pieza → arranque de la siguiente):
  1. TOMA ORIGINAL (palabras con tiempos + energía de la voz):
     · borde DENTRO de una palabra (no se corta nunca a mitad de sílaba)                          → CORTADA
     · cola: entre el final real de la última palabra que se queda y el corte ≥ 60 ms (ideal 90)   → COLA CORTA
     · arranque: entre el corte y el inicio real de la primera palabra ≥ 40 ms (ideal 60)          → ARRANQUE COMIDO
     · voz pegada al borde: los 25 ms de dentro del corte siguen con voz                           → VOZ EN EL BORDE
  2. MONTAJE (faster-whisper con tiempos por palabra en una ventana de ±3 s alrededor del empalme) comparado con lo que
     DEBERÍA sonar según la toma: palabra que falta (PERDIDA), que se oye a medias (TRUNCADA: «con» por «contenido»)
     o que se cuela de un intento descartado (DE MÁS), solo a menos de 1 s del empalme (lo lejano es ruido de Whisper).
  3. CLIC: salto brusco de la onda justo en el empalme.
  4. FALSOS INICIOS en TODO el montaje (norma de Diego, 02-11-2026): frase o palabra empezada sin terminar y repetida
     después («tenemos la bar, tenemos el comando», «la bar… la barra»), también DENTRO de una pieza. Se quita siempre el
     primer intento y se queda el último completo, aunque eso mueva la línea de tiempo (luego se resincronizan los gráficos).
Código de salida: 0 = 0 fallos · 3 = hay fallos (NO se da la versión por buena) · 1 = error de uso.
--ok: segundos del MONTAJE ya escuchados por una persona/agente y aceptados (±0,25 s).
--reparar: escribe un EDL corregido. Por defecto (EDL con «piezas») SOLO EL AUDIO: audio_ini / audio_fin por pieza, el audio
entra antes o sale después que la imagen y se solapa con la vecina en el silencio (corte J/L) → no se mueve ni un fotograma ni
un gráfico; el montador de audio tiene que respetar esos campos. --mover-imagen: mueve ini/fin (y la imagen) en su lugar; (borde al final real de la palabra + cola, arranque con margen; compensa la duración en el
silencio de la pieza vecina para que no se mueva nada de lo que va detrás) → vuelve a montar y vuelve a pasar esto.
"""
import _arranque  # noqa: F401  (usa el Python del kit)
import argparse, difflib, json, os, re, subprocess, sys, tempfile, unicodedata
import numpy as np
import comun
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

COLA_MIN, COLA_IDEAL = 0.060, 0.090      # tras el final de la palabra
ARR_MIN, ARR_IDEAL = 0.040, 0.060        # antes del arranque (consonante)
FUNDIDO = 0.012                          # fundido de cada lado del empalme (sin cambiar duraciones)
VENT = 3.0                               # ventana de escucha a cada lado
CERCA = 1.0                              # solo cuenta lo que pasa a menos de 1 s del empalme
SR = 16000

ap = argparse.ArgumentParser()
ap.add_argument('--fuente', required=True)
ap.add_argument('--edl', required=True)
ap.add_argument('--palabras', default=None)
ap.add_argument('--montaje', default=None)
ap.add_argument('--salida', default=None)
ap.add_argument('--ok', default='')
ap.add_argument('--modelo', default='turbo')
ap.add_argument('--idioma', default='es')
ap.add_argument('--prompt', default='Claude, Claude Code, Anthropic, ChatGPT, Codex, skills, reels, YouTube, TikTok, Instagram.')
ap.add_argument('--reparar', default=None)
ap.add_argument('--ok-falso', default='', help='segundos de falsos inicios ESCUCHADOS que no lo son (repetición a propósito); --ok no los tapa')
ap.add_argument('--sin-falsos', action='store_true', help='no buscar falsos inicios (NO vale para entregar)')
ap.add_argument('--mover-imagen', action='store_true', help='reparar moviendo también la imagen (cambia duraciones); por defecto solo el audio (corte J/L)')
ap.add_argument('--sin-montaje', action='store_true', help='solo la toma (rápido, sin Whisper); NO vale para dar la versión por buena')
a = ap.parse_args()

SAL = a.salida or os.path.join(os.path.dirname(os.path.abspath(a.edl)), 'empalmes')
os.makedirs(SAL, exist_ok=True)
OK = [float(x) for x in a.ok.replace(';', ',').split(',') if x.strip()]


def leer_audio(ruta):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', ruta, '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def guardar_wav(ruta, y):
    import wave
    with wave.open(ruta, 'wb') as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(SR)
        o.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())


def norm(s):
    s = unicodedata.normalize('NFD', s.lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9ñ]+', '', s)


def mmss(t):
    return f'{int(t // 60)}:{t % 60:05.2f}'


# ------------------------------------------------------------------ EDL (YouTube: piezas ini/fin · Reels: segments [s, e])
E = json.load(open(a.edl, encoding='utf-8'))
if 'piezas' in E:
    PZ = [dict(p) for p in E['piezas']]
else:
    PZ = [{'ini': float(s), 'fin': float(e)} for s, e in E.get('segments', [])]
if len(PZ) < 1:
    sys.exit('El EDL no tiene piezas.')
tomas = {p.get('toma', 't01') for p in PZ}
if len(tomas) > 1:
    print('⚠ Varias tomas en el EDL: este script compara con UNA toma (--fuente). Pásalo por toma.')

X = leer_audio(a.fuente)
DUR = len(X) / SR
HOP, WIN = int(SR * 0.005), int(SR * 0.02)
nfr = max(1, (len(X) - WIN) // HOP)
idx = np.arange(nfr)[:, None] * HOP + np.arange(WIN)[None, :]
DB = 20 * np.log10(np.maximum(1e-6, np.sqrt((X[idx] ** 2).mean(1))))
SUELO = float(np.percentile(DB, 10))
VOZ = max(float(np.percentile(DB, 90)) - 18, SUELO + 12)      # umbral «hay voz»
print(f'ruido de fondo {SUELO:.0f} dB · voz desde {VOZ - 6:.0f} dB')


def db(t0, t1):
    s = X[max(0, int(t0 * SR)):max(0, int(t1 * SR))]
    return 20 * np.log10(max(1e-6, float(np.sqrt(np.mean(s ** 2))))) if len(s) else -99.0


def fr(t):
    return int(np.clip(round((t - 0.01) / 0.005), 0, nfr - 1))


def hay_voz(i):
    return DB[int(np.clip(i, 0, nfr - 1))] >= VOZ - 6


def ultima_voz(t, rango=0.35):
    """último instante con voz ANTES de t (final real de la palabra que se queda). None si no hay voz en `rango`."""
    i = fr(t)
    for k in range(int(rango / 0.005)):
        if hay_voz(i - k):
            return (i - k) * 0.005 + 0.02
    return None


def primera_voz(t, rango=0.35):
    """primer instante con voz DESPUÉS de t (arranque real, consonante incluida). None si no hay voz en `rango`."""
    i = fr(t)
    for k in range(int(rango / 0.005)):
        if hay_voz(i + k):
            return (i + k) * 0.005
    return None


def silencio_despues(t, rango=0.4, n=4):
    """primer tramo de n×5 ms sin voz a partir de t (fin de la palabra que el corte parte)."""
    i, c = fr(t), 0
    for k in range(int(rango / 0.005)):
        c = c + 1 if not hay_voz(i + k) else 0
        if c >= n:
            return (i + k - n + 1) * 0.005 + 0.01
    return None


def silencio_antes(t, rango=0.4, n=4):
    i, c = fr(t), 0
    for k in range(int(rango / 0.005)):
        c = c + 1 if not hay_voz(i - k) else 0
        if c >= n:
            return (i - k + n - 1) * 0.005 + 0.01
    return None


def minimo_entre(t0, t1):
    i0, i1 = fr(t0), fr(t1)
    return (i0 + int(np.argmin(DB[i0:i1 + 1]))) * 0.005 + 0.01 if i1 > i0 else t0


# ------------------------------------------------------------------ Whisper
_M = None


def modelo():
    """El Whisper común de la skill (faster-whisper en la tarjeta NVIDIA si se puede; si no, el procesador)."""
    return comun.whisper(a.modelo)


def transcribir(y, literal=False):
    pr = 'Transcripción literal, con repeticiones, palabras cortadas y titubeos: eh, la, la bar-, tenemos… tenemos.' if literal else a.prompt
    r = modelo().transcribe(y, language=a.idioma, word_timestamps=True, initial_prompt=pr,
                            condition_on_previous_text=False, temperature=0, beam_size=1 if literal else 5)
    return [{'w': w['word'].strip(), 'start': float(w['start']), 'end': float(w['end'])} for s in r['segments'] for w in (s.get('words') or [])]


def cargar_palabras():
    if a.palabras and os.path.exists(a.palabras):
        d = json.load(open(a.palabras, encoding='utf-8'))
        L = d.get('palabras') or d.get('words') or [w for s in d.get('segments', []) for w in s.get('words', [])]
        return [{'w': w.get('w') or w.get('word') or w.get('palabra', ''), 'start': float(w.get('start', w.get('ini', 0))),
                 'end': float(w.get('end', w.get('fin', 0)))} for w in L]
    cache = os.path.join(SAL, 'fuente-palabras.json')
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(a.fuente):
        return json.load(open(cache, encoding='utf-8'))
    print('Transcribiendo la toma original (faster-whisper)…')
    W = transcribir(X); json.dump(W, open(cache, 'w', encoding='utf-8'), ensure_ascii=False)
    return W


W = cargar_palabras()
W = [w for w in W if w['end'] > w['start'] and norm(w['w'])]


def palabra_en(t, m=0.02, lado=0):
    """palabra partida por el corte: dentro de sus tiempos de Whisper Y con voz real en el borde (Whisper estira las palabras
    sobre las pausas; sin la energía daría falsos «cortada» en silencio)."""
    if db(t - 0.015, t + 0.015) < VOZ:
        return None
    # lado que SE QUEDA (−1 = antes del corte en una salida, +1 = después en una entrada): si ahí solo queda la cola débil
    # de una palabra (≤ 3 dB sobre el umbral de voz), el corte no parte nada audible
    if lado and db(*((t - 0.025, t) if lado < 0 else (t, t + 0.025))) < VOZ + 3:
        return None
    # en un valle claro entre dos palabras (≥ 8 dB por debajo de la voz de cada lado a ±60 ms) no está partiendo nada
    i = fr(t); izq, der = DB[max(0, i - 14):max(1, i - 3)], DB[i + 3:i + 14]
    if len(izq) and len(der) and abs(t - minimo_entre(t - 0.03, t + 0.03)) < 0.015 and             min(izq.max(), der.max()) - DB[i] >= 8:
        return None
    for w in W:
        if w['start'] + m < t < w['end'] - m:
            return w
    return None


# ------------------------------------------------------------------ montaje (mismo criterio que montar_audio: fundido 12 ms por lado)
def t_montaje(piezas):
    T, acc = [], 0.0
    for p in piezas:
        T.append(acc); acc += p['fin'] - p['ini']
    return T, acc


def AI(p):
    return float(p.get('audio_ini', p['ini']))


def AF(p):
    return float(p.get('audio_fin', p['fin']))


def montar(piezas):
    """voz montada: cada pieza en su sitio de la imagen (t0); si tiene audio_ini/audio_fin, su audio empieza antes o acaba después
    que la imagen y se SOLAPA con la vecina en el hueco de silencio (corte J/L): la imagen y los gráficos no se mueven."""
    T0, total = t_montaje(piezas)
    Y = np.zeros(int(round(total * SR)) + SR, np.float32)
    f = int(FUNDIDO * SR); r = np.linspace(0, 1, f, dtype=np.float32)
    for p, t in zip(piezas, T0):
        a0, a1 = AI(p), AF(p)
        s = X[int(round(a0 * SR)):int(round(a1 * SR))].copy()
        if len(s) > 2 * f:
            s[:f] *= r; s[-f:] *= r[::-1]
        if p.get('fade_fin'):
            k = min(len(s), int(p['fade_fin'] * SR)); s[-k:] *= np.linspace(1, 0, k, dtype=np.float32)
        i = int(round((t - (p['ini'] - a0)) * SR))
        if i < 0:
            s, i = s[-i:], 0
        Y[i:i + len(s)] += s[:len(Y) - i]
    return Y[:int(round(total * SR))]


def dentro_pieza(x, p):
    """la palabra suena en la pieza: casi entera dentro, o lo que queda fuera es silencio (Whisper estira las palabras sobre las pausas)."""
    a0, a1 = AI(p), AF(p)
    if x['end'] <= a0 + 0.05 or x['start'] >= a1 - 0.05:
        return False
    if x['start'] >= a0 - 0.02 and x['end'] <= a1 + 0.02:
        return True
    fuera = []
    if x['start'] < a0:
        fuera.append((x['start'], a0))
    if x['end'] > a1:
        fuera.append((a1, x['end']))
    return all(DB[fr(u):fr(v) + 1].max(initial=-99) < VOZ for u, v in fuera if v - u > 0.01)


def comparar(piezas, T0, T, m0, m1, H, extra=()):
    """(código, texto, es_aviso) de lo que se oye en el montaje frente a lo que dice la toma, a menos de CERCA s del empalme."""
    esp, laxo = [], set()
    for j, p in enumerate(piezas):
        if T0[j] > m1 or T0[j] + p['fin'] - p['ini'] < m0:
            continue
        for x in W:
            if x['start'] < AF(p) and x['end'] > AI(p):
                laxo.add(norm(x['w']))
            if dentro_pieza(x, p):
                tm = T0[j] + (x['start'] - p['ini'])
                if m0 + 0.3 <= tm <= m1 - 0.3:
                    esp.append({'w': x['w'], 'start': tm, 'end': tm + x['end'] - x['start']})
    laxo |= set(extra)
    out = []
    ne, nh = [norm(x['w']) for x in esp], [norm(x['w']) for x in H]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ne, nh, autojunk=False).get_opcodes():
        if op == 'equal':
            continue
        cerca_e = [x for x in esp[i1:i2] if abs(x['start'] - T) < CERCA or abs(x['end'] - T) < CERCA]
        cerca_h = [x for x in H[j1:j2] if abs(x['start'] - T) < CERCA or abs(x['end'] - T) < CERCA]
        if not cerca_e and not cerca_h:
            continue
        es, hs = ' '.join(x['w'] for x in esp[i1:i2]), ' '.join(x['w'] for x in H[j1:j2])
        e_, h_ = ''.join(ne[i1:i2]), ''.join(nh[j1:j2])
        if e_ == h_:
            continue
        if op == 'delete':
            out.append(('PERDIDA', f'no se oye «{es}»', False))
        elif op == 'insert':
            if all(n in laxo for n in nh[j1:j2] if n):
                continue                                   # está en la toma dentro de esas piezas: tiempos de Whisper, no sobra
            out.append(('DE MÁS', f'se oye «{hs}» que no debería estar', False))
        else:
            r = difflib.SequenceMatcher(None, e_, h_).ratio()
            if all(n in laxo for n in nh[j1:j2] if n) and len(h_) >= len(e_):
                continue
            if h_ and (e_.startswith(h_) or (len(h_) < len(e_) and r > 0.6)):
                out.append(('TRUNCADA', f'se oye «{hs}» en vez de «{es}»', False))
            elif r < 0.5:
                out.append(('DIFERENTE', f'Whisper oye «{hs}» donde la toma dice «{es}» (¿transcripción?): escúchalo', True))
    return out


# ------------------------------------------------------------------ revisión
def revisar(piezas, escuchar=True):
    T0, total = t_montaje(piezas)
    Y = leer_audio(a.montaje) if (a.montaje and piezas is PZ) else montar(piezas)
    if a.montaje and piezas is PZ and abs(len(Y) / SR - total) > 0.5:
        print(f'⚠ el montaje dura {len(Y) / SR:.2f} s y el EDL {total:.2f} s: uso el montaje reconstruido desde el EDL')
        Y = montar(piezas)
    fallos, avisos, filas = [], [], []
    for k in range(len(piezas) - 1):
        A, B = piezas[k], piezas[k + 1]
        T = T0[k + 1]
        if any(abs(T - o) < 0.25 for o in OK):
            filas.append({'k': k, 't': T, 'estado': 'ok (escuchado)'}); continue
        if abs(A['fin'] - B['ini']) < 1e-3 and 'audio_fin' not in A:
            continue                                   # pieza partida sin tirar nada: no es un empalme de verdad
        prob = []
        Af, Bi = AF(A), AI(B)
        # 1 · toma original — salida de A
        w = palabra_en(AF(A), lado=-1)
        if w:
            prob.append(('CORTADA', f'«{w["w"]}» partida al salir ({w["start"]:.2f}-{w["end"]:.2f}, corte {AF(A):.3f})'))
        if not w:
            uv = ultima_voz(AF(A))
            sig = primera_voz(AF(A), 0.12)
            pegada = sig is not None and uv is not None and sig - uv < COLA_MIN + 0.02 and abs(AF(A) - minimo_entre(uv - 0.01, sig + 0.01)) < 0.015
            if uv is not None and AF(A) - uv < COLA_MIN and pegada:
                avisos.append((T, f'salida pegada a la palabra siguiente de la toma (sin pausa, corte en el punto más bajo, '
                                  f'{(AF(A) - uv) * 1000:.0f} ms de cola{", fundido " + str(int(A.get("fade_fin", 0) * 1000)) + " ms" if A.get("fade_fin") else ""}): ESCÚCHALO'))
            elif uv is not None and AF(A) - uv < COLA_MIN:
                prob.append(('COLA CORTA', f'la voz acaba en {uv:.3f} y el corte en {AF(A):.3f} ({(AF(A) - uv) * 1000:.0f} ms, mín. {COLA_MIN * 1000:.0f})'))
        if False:
            prob.append(('VOZ EN EL BORDE', f'voz a {db(AF(A) - 0.025, AF(A)):.0f} dB en los últimos 25 ms (salida)'))
        # 1 · toma original — entrada de B
        w2 = palabra_en(AI(B), lado=1)
        if w2:
            prob.append(('CORTADA', f'«{w2["w"]}» partida al entrar ({w2["start"]:.2f}-{w2["end"]:.2f}, corte {AI(B):.3f})'))
        if not w2:
            pv = primera_voz(AI(B))
            ant = ultima_voz(AI(B), 0.12)
            pegada = ant is not None and pv is not None and pv - ant < ARR_MIN + 0.02 and abs(AI(B) - minimo_entre(ant - 0.01, pv + 0.01)) < 0.015
            if pv is not None and pv - AI(B) < ARR_MIN - 0.002 and pegada:
                avisos.append((T, f'entrada pegada a lo anterior de la toma (sin pausa, corte en el punto más bajo, {(pv - AI(B)) * 1000:.0f} ms): ESCÚCHALO'))
            elif pv is not None and pv - AI(B) < ARR_MIN - 0.002:
                prob.append(('ARRANQUE COMIDO', f'la voz arranca en {pv:.3f} y el corte en {AI(B):.3f} ({(pv - AI(B)) * 1000:.0f} ms, mín. {ARR_MIN * 1000:.0f})'))
        if False:
            prob.append(('VOZ EN EL BORDE', f'voz a {db(AI(B), AI(B) + 0.025):.0f} dB en los primeros 25 ms (entrada)'))
        # 3 · clic
        i = int(T * SR)
        if 0 < i < len(Y) - 1:
            d = np.abs(np.diff(Y[max(0, i - 1600):i + 1600]))
            pico, base = float(d[1600 - 48:1600 + 48].max()), float(np.median(d) + 1e-5)
            if pico > 0.08 and pico / base > 25:
                prob.append(('CLIC', f'salto de onda {pico:.2f} ({pico / base:.0f}× lo normal)'))
        # 2 · escucha del montaje
        oido = ''
        if escuchar:
            # dos escuchas con la ventana desplazada (Whisper se salta palabras al principio de una ventana):
            # solo cuenta lo que falla en LAS DOS
            # referencia completa: la toma transcrita de nuevo alrededor de cada borde (palabras.json puede tener huecos);
            # solo valen las palabras que caen DENTRO de lo que se queda
            extra = set()
            for u, v, lo, hi in ((Af - 3, Af + 0.8, A['ini'], Af), (Bi - 0.8, Bi + 3, Bi, B['fin'])):
                u = max(0, u)
                for h in transcribir(X[int(u * SR):int(v * SR)]):
                    if h['start'] + u >= lo - 0.05 and h['end'] + u <= hi + 0.1:
                        extra.add(norm(h['w']))
            res, oidos = [], []
            for d0, d1 in ((VENT + 1, VENT), (VENT, VENT + 1)):
                m0, m1 = max(0, T - d0), min(len(Y) / SR, T + d1)
                H = transcribir(Y[int(m0 * SR):int(m1 * SR)])
                for h in H:
                    h['start'] += m0; h['end'] += m0
                res.append(comparar(piezas, T0, T, m0, m1, H, extra)); oidos.append(H)
            claves = [{(c, norm(t)) for c, t, _ in r} for r in res]
            for c, t, av in res[0]:
                if (c, norm(t)) in claves[1]:
                    (avisos.append((T, t)) if av else prob.append((c, t)))
            oido = ' '.join(h['w'] for h in oidos[0] if abs(h['start'] - T) < 1.5)
        fila = {'k': k, 't': round(T, 3), 'min': mmss(T), 'sale': round(AF(A), 3), 'entra': round(AI(B), 3),
                'estado': 'FALLO' if prob else 'bien', 'problemas': [f'{c}: {d}' for c, d in prob], 'oido': oido}
        filas.append(fila)
        if prob:
            fallos.append(fila)
    return filas, fallos, avisos


# ------------------------------------------------------------------ reparación
def reparar(piezas, solo_audio=False):
    P = [dict(p) for p in piezas]
    cambios = []
    for k in range(len(P) - 1):
        A, B = P[k], P[k + 1]
        if abs(A['fin'] - B['ini']) < 1e-3:
            continue
        # salida de A: final real de la voz + cola (60-120 ms), sin llegar al arranque de lo siguiente de la toma
        f = A['fin']
        if hay_voz(fr(f)) or (ultima_voz(f) is not None and f - ultima_voz(f) < COLA_MIN):
            fin_voz = silencio_despues(f - 0.01, 0.08) if hay_voz(fr(f)) else ultima_voz(f)   # nunca más de 80 ms: no meter la palabra siguiente
            if fin_voz is None:                               # palabras pegadas: punto más bajo + fundido largo
                nuevo = minimo_entre(f - 0.03, f + 0.08); A['fade_fin'] = 0.03
            else:
                sig = primera_voz(fin_voz + 0.02, 0.6)
                nuevo = fin_voz + COLA_IDEAL if sig is None else min(fin_voz + COLA_IDEAL, sig - 0.025)
                if nuevo < fin_voz + COLA_MIN:
                    nuevo = minimo_entre(fin_voz, sig if sig else fin_voz + 0.1); A['fade_fin'] = 0.025
            if abs(nuevo - f) > 0.003:
                cambios.append(f'pieza {k}: salida {f:.3f} → {nuevo:.3f}'); A['fin'] = round(nuevo, 6)
        # entrada de B: arranque real − 40-80 ms, sin coger la cola de lo anterior de la toma
        g = B['ini']
        if hay_voz(fr(g)) or (primera_voz(g) is not None and primera_voz(g) - g < ARR_MIN):
            ini_voz = silencio_antes(g + 0.01, 0.08) if hay_voz(fr(g)) else primera_voz(g)
            if ini_voz is None:
                nuevo = minimo_entre(g - 0.08, g + 0.03)
            else:
                ant = ultima_voz(ini_voz - 0.02, 0.6)
                nuevo = ini_voz - ARR_IDEAL if ant is None else max(ini_voz - ARR_IDEAL, ant + 0.025)
                if nuevo > ini_voz - ARR_MIN:
                    nuevo = minimo_entre(ant if ant else ini_voz - 0.1, ini_voz)
            if abs(nuevo - g) > 0.003:
                cambios.append(f'pieza {k + 1}: entrada {g:.3f} → {nuevo:.3f}'); B['ini'] = round(nuevo, 6)
    if solo_audio:
        # la imagen no se toca: los bordes nuevos pasan a audio_ini / audio_fin (máx. 150 ms de cola y 100 ms de arranque extra)
        for p, q in zip(piezas, P):
            ni, nf = q['ini'], q['fin']
            q['ini'], q['fin'] = p['ini'], p['fin']
            if abs(ni - p['ini']) > 1e-4:
                q['audio_ini'] = round(max(ni, p['ini'] - 0.10), 6)
            if abs(nf - p['fin']) > 1e-4:
                q['audio_fin'] = round(min(nf, p['fin'] + 0.15), 6)
        reparar.deriva = (0, [], 0)
        acc = 0.0
        for q in P:
            q['t0'] = round(acc, 6); acc += q['fin'] - q['ini']; q['t1'] = round(acc, 6)
        return P, cambios, acc
    # compensar la duración con el silencio SOBRANTE (más allá de los márgenes ideales) de esta pieza y de las siguientes,
    # para que lo de detrás (gráficos, diapositivas, sonidos) no se mueva. Se informa del desfase máximo y de cuánto dura.
    tocados = {(i, lado) for i, q in enumerate(P) for lado in ('ini', 'fin')
               if abs(q[lado] - piezas[i][lado]) > 1e-4}
    D, maxD, tramo, deriva = 0.0, 0.0, None, []
    T0 = t_montaje(piezas)[0]
    for k, (p, q) in enumerate(zip(piezas, P)):
        D += (q['fin'] - q['ini']) - (p['fin'] - p['ini'])
        for lado in ('fin', 'ini'):
            if abs(D) < 0.002:
                break
            if (k, lado) in tocados and not (k + 1 < len(P) and abs(P[k]['fin'] - P[k + 1]['ini']) < 1e-3 and lado == 'fin'):
                pass
            if lado == 'ini':
                pv = primera_voz(q['ini'], 4)
                hueco = (pv - ARR_IDEAL - 0.01 - q['ini']) if pv is not None else 0
                if D > 0 and hueco > 0.004:
                    t = min(D, hueco); q['ini'] = round(q['ini'] + t, 6); D -= t
                elif D < 0:                      # la pieza encogió: abrir más silencio delante si en la toma lo hay
                    av = ultima_voz(q['ini'], 4)
                    sitio = (q['ini'] - av - 0.15) if av is not None else 0.5
                    if sitio > 0.004:
                        t = min(-D, sitio); q['ini'] = round(q['ini'] - t, 6); D += t
            else:
                uv = ultima_voz(q['fin'], 4)
                hueco = (q['fin'] - uv - COLA_IDEAL - 0.01) if uv is not None else 0
                if D > 0 and hueco > 0.004:
                    t = min(D, hueco); q['fin'] = round(q['fin'] - t, 6); D -= t
                elif D < 0:
                    sv = primera_voz(q['fin'], 4)
                    sitio = (sv - q['fin'] - 0.15) if sv is not None else 0.5
                    if sitio > 0.004:
                        t = min(-D, sitio); q['fin'] = round(q['fin'] + t, 6); D += t
        if abs(D) >= 0.002:
            if tramo is None:
                tramo = [T0[k], T0[k]]
            tramo[1] = T0[k + 1] if k + 1 < len(T0) else T0[k] + p['fin'] - p['ini']
            maxD = max(maxD, abs(D))
        elif tramo:
            deriva.append((tramo[0], tramo[1])); tramo = None
    if tramo:
        deriva.append(tuple(tramo))
    for q in P:
        q['_resto'] = 0
    P[-1]['_resto'] = round(D, 4)
    reparar.deriva = (maxD, deriva, D)
    acc = 0.0
    for q in P:
        q['t0'] = round(acc, 6); acc += q['fin'] - q['ini']; q['t1'] = round(acc, 6)
    return P, cambios, acc


# ------------------------------------------------------------------ falsos inicios (norma de Diego, 02-11-2026)
FUNC = {'y', 'que', 'de', 'la', 'el', 'a', 'en', 'lo', 'los', 'las', 'un', 'una', 'es', 'se', 'no', 'con', 'por', 'te', 'me', 'o',
        'si', 'mas', 'al', 'del', 'mi', 'mis', 'tu', 'tus', 'su', 'para', 'pero', 'como'}


ENUMERACIONES = []   # 08-11 noche: repeticiones que parecen enumeración (van a «Para escuchar»)


def falsos_inicios(Y):
    """Escucha literal del montaje ENTERO (ventanas de 20 s que se solapan) y busca frases empezadas y repetidas:
    «tenemos la bar, tenemos el comando» (n-grama repetido a menos de 3 s cuyo primer intento se queda incompleto) o
    «la bar… la barra» (palabra cortada que es el principio de otra que llega después). Se queda SIEMPRE el último intento."""
    dur, H, t = len(Y) / SR, [], 0.0
    while t < dur:
        for h in transcribir(Y[int(t * SR):int(min(dur, t + 20) * SR)], literal=True):
            a0 = h['start'] + t
            if (t == 0 or a0 >= t + 2) and (a0 < t + 18 or t + 20 >= dur):
                H.append({'w': h['w'], 'start': a0, 'end': h['end'] + t})
        t += 16
    H.sort(key=lambda h: h['start'])
    W2 = []
    for h in H:
        if not W2 or h['start'] - W2[-1]['start'] > 0.05:
            W2.append(h)
    N = [norm(h['w']) for h in W2]
    out, usados = [], set()
    for i in range(len(W2)):
        for j in range(i + 1, min(len(W2), i + 6)):
            if W2[j]['start'] - W2[i]['start'] > 3 or i in usados:
                break
            k = 0
            while j + k < len(N) and i + k < j and N[i + k] == N[j + k]:
                k += 1
            primero = N[i:j]                                  # el primer intento (de i hasta que vuelve a empezar)
            corta = [n for n in primero[max(k, 1):] if len(n) >= 3 and n not in FUNC
                     and any(m != n and m.startswith(n) for m in N[j:j + 6])]
            repite = k >= 1 and any(n not in FUNC for n in N[i:i + k])
            ult = W2[j - 1]
            corte_voz = (W2[j]['start'] - ult['end'] >= 0.15) or ult['w'].rstrip().endswith((',', '…', '...', '-'))
            abandona = 2 <= len(primero) <= 4 and primero[-1] not in FUNC and corte_voz
            zona = N[max(0, i - 4):j + 6]                           # «Claude, Claude, Claude…»: Whisper alucinando, no voz
            bucle = len(set(zona)) <= 3 or any(zona[q] == zona[q + 1] == zona[q + 2] for q in range(len(zona) - 2))
            # 08-11 noche: ENUMERACIÓN, no falso inicio («quitar los silencios, quitar falsas tomas»): el primer intento acaba
            # en coma con una palabra completa (≥ 5 letras), no hay ninguna palabra a medias y lo que sigue a la repetición es
            # distinto. Va a «Para escuchar», no a fallos («tenemos la bar, tenemos…» sigue siendo fallo: «bar» es corta).
            enumera = (abandona and not corta and ult['w'].rstrip().endswith(',') and len(primero) >= 3 and len(primero[-1]) >= 5
                       and j + k < len(N) and i + k < j and N[i + k] != N[j + k] and os.environ.get('VIEGAS_ENUMERACION_ESTRICTA') != '1')
            if repite and enumera and not bucle:
                usados.update(range(i, j))
                ENUMERACIONES.append((W2[i]['start'], f'«{" ".join(h["w"] for h in W2[i:j])}» se repite al empezar: parece una enumeración '
                                                      'a propósito (coma y palabra completa); escúchalo'))
                continue
            if repite and (corta or abandona) and not bucle:
                usados.update(range(i, j))
                txt = ' '.join(h['w'] for h in W2[max(0, i - 2):min(len(W2), j + k + 3)])
                out.append((W2[i]['start'], f'FALSO INICIO: «{" ".join(h["w"] for h in W2[i:j])}» y vuelve a empezar → quita el primer intento (…{txt}…)'))
    return out


# ------------------------------------------------------------------ main
filas, fallos, avisos = revisar(PZ, escuchar=not a.sin_montaje)
if not a.sin_montaje and not a.sin_falsos:
    T0_, _ = t_montaje(PZ)
    Ym = leer_audio(a.montaje) if a.montaje else montar(PZ)
    for t_, d_ in falsos_inicios(Ym):
        if any(abs(t_ - float(o)) < 1.0 for o in a.ok_falso.replace(';', ',').split(',') if o.strip()):
            continue
        fallos.append({'k': -1, 't': round(t_, 3), 'min': mmss(t_), 'sale': 0, 'entra': 0, 'estado': 'FALLO', 'problemas': [d_], 'oido': ''})
    avisos += ENUMERACIONES
n_emp = sum(1 for k in range(len(PZ) - 1) if abs(PZ[k]['fin'] - PZ[k + 1]['ini']) >= 1e-3)
L = [f'# Verificación de empalmes · {os.path.basename(a.edl)}', '',
     f'- Empalmes: **{n_emp}** · fallos: **{len(fallos)}** · avisos para escuchar: {len(avisos)}',
     f'- Márgenes: cola ≥ {COLA_MIN * 1000:.0f} ms (ideal {COLA_IDEAL * 1000:.0f}) · arranque ≥ {ARR_MIN * 1000:.0f} ms (ideal {ARR_IDEAL * 1000:.0f}) · '
     f'fundido {FUNDIDO * 1000:.0f} ms por lado' + (' · SIN escucha del montaje (no vale para entregar)' if a.sin_montaje else ''), '']
if fallos:
    L += ['## Fallos (minuto del montaje)', '']
    for f in fallos:
        L.append(f'- **{f["min"]}** ' + (f'(empalme {f["k"]}, toma {f["sale"]:.2f} → {f["entra"]:.2f})' if f['k'] >= 0 else '(dentro de una pieza)') + ': ' + ' · '.join(f['problemas']))
        if f.get('oido'):
            L.append(f'  - se oye: «{f["oido"]}»')
if avisos:
    L += ['', '## Para escuchar', ''] + [f'- {mmss(t)}: {d}' for t, d in avisos]
if a.reparar:
    P2, cambios, dur2 = reparar(PZ, solo_audio=('piezas' in E and not a.mover_imagen))
    E2 = dict(E)
    if 'piezas' in E:
        E2['piezas'] = P2; E2['duracion'] = round(dur2, 6)
    else:
        E2['segments'] = [[q['ini'], q['fin']] for q in P2]
    json.dump(E2, open(a.reparar, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    maxD, deriva, Dfin = getattr(reparar, 'deriva', (0, [], 0))
    for q in P2:
        q.pop('_resto', None)
    L += ['', f'## Reparación → {a.reparar}', '', f'- {len(cambios)} bordes movidos · duración {dur2:.3f} s (antes {t_montaje(PZ)[1]:.3f} s)']
    L += [f'- {c}' for c in cambios]
    L.append(f'- Compensado en el silencio sobrante: desfase máximo {maxD * 1000:.0f} ms, al final {Dfin * 1000:+.0f} ms')
    if deriva:
        L.append('- Tramos del montaje que quedan desplazados hasta compensar: ' + ', '.join(f'{mmss(x)}-{mmss(y)}' for x, y in deriva))
open(os.path.join(SAL, 'verificacion-empalmes.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
json.dump({'empalmes': n_emp, 'fallos': fallos, 'avisos': [{'t': t, 'd': d} for t, d in avisos], 'filas': filas},
          open(os.path.join(SAL, 'verificacion-empalmes.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('\n'.join(L))
print(f'\n→ {os.path.join(SAL, "verificacion-empalmes.md")}')
sys.exit(3 if fallos else 0)
