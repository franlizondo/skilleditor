# Pipeline técnico · editar-reels

Referencia de las pasadas y de los archivos que deja cada una. Todo se lanza desde la carpeta del reel
(`Clientes/<cliente>/reels/AAAA-MM-DD · tema/`) con rutas relativas. `{SKILL}` = la carpeta de la skill.

## Las pasadas
| Pasada | Orden | Deja |
|---|---|---|
| 0 · Tomas | `tomas.py unir --tomas … --salida trabajo/toma.mp4 --res 1080` | `toma.mp4` (vertical, 60 fps, volumen igualado), `tomas-mapa.json` |
| 0 · Preparar | `prepare.py --src trabajo/toma.mp4 --work trabajo --res 1080` | `vertical.mp4`, `audio16k.wav`, `audio48k.wav`, `video.json` |
| 1 · Transcribir | `transcribe.py … --out trabajo/words-raw.json` y `… --literal --out trabajo/words-literal.json` | lo que se dice, palabra a palabra |
| 1 · Escucha literal | `escucha_literal.py --work trabajo [--ventana 600]` | `keep-propuesto.json`, `escucha-literal.json` |
| 1 · Cortar | `cut.py --work trabajo --keep trabajo/keep.json` | `cut.mp4`, `preview.mp4`, `words.json`, `verificacion-cortes.md`, `empalmes/` |
| 2 · Recorte (opcional) | `matte.py --src trabajo/cut.mp4 --out trabajo/matte.mp4` | `matte.mp4` (la persona en blanco) |
| 3 · Subtítulos | `captions.py --words trabajo/words.json --phrases trabajo/frases.txt --out trabajo/captions.json` | `captions.json` |
| 4 · Vistazo | `montar.py --work trabajo --vistazo` | `hojas/vistazo.jpg` (MIRARLA) |
| 4-5 · Montaje + sonido + puerta | `montar.py --work trabajo --final "FINAL - tema.mp4"` | el FINAL, `portada.png`, `capas/`, `reel-video.mp4`, `montaje.json`, `verificacion-final.md`, `hojas/final.jpg`, `hojas/momentos.jpg` |
| Exportar | `exportar.py --final "FINAL - tema.mp4"` | `exportar/` (una copia por red + `.srt`) |
| Ayudas | `analyze.py --rms ini:fin` · `hoja.py` · `tomas.py donde <s>` · `verificar_empalmes.py` · `verificar_final.py` | |

## Formatos de los archivos que escribes tú

### `trabajo/keep.json` (segundos de `toma.mp4`)
```json
{
  "segments": [[0.08, 12.46], [12.60, 34.36]],
  "fixes": {"Códex": "Codex", "Cloud": "Claude"},
  "literal_ok": [],          // segundos de la TOMA ya comprobados (escucha literal)
  "escucha_ok": [],          // segundos del vídeo CORTADO ya comprobados (re-escucha)
  "empalmes_ok": [],         // segundos del vídeo CORTADO (empalme comprobado)
  "falsos_ok": []            // segundos del vídeo CORTADO (repetición a propósito, no falso inicio)
}
```

### `trabajo/frases.txt` (UTF-8)
```
Así puedes | crear | *anuncios* | para tus clientes,
aunque no te | envíen recursos | de buena | *calidad.*
Y luego | le dedico a | *Claude*
```
Una frase por línea · trozos de 1-3 palabras con `|` · una clave por frase, sola en su trozo, entre asteriscos · ningún trozo
de menos de 3 letras · mismas palabras y orden que `words.json` · ¿? ¡! siempre.

### `trabajo/plan.json`
```json
{
  "estilo": {"tema": "viegas-oscuro", "acento": "#E78F72", "clave": "#E78F72"},
  "subtitulos": {"activos": true, "tam": 62, "tam_clave": 124},
  "camara": {"base": [1.0, 1.04], "golpes": "auto", "max": 1.12},
  "graficos": [
    {"id": "gancho", "tipo": "palabra-clave", "palabra": "anuncios", "texto": "Anuncios *con IA*", "icono": "estrella"},
    {"id": "foto", "tipo": "tarjeta", "palabra": "foto", "texto": "Foto movida", "sub": "y sin buena luz", "icono": "cruz", "lado": "izquierda"},
    {"id": "ayer", "tipo": "titular", "palabra": "ayer", "texto": "*PARA AYER*", "sub": "y lo quieren", "dura": 1.5},
    {"id": "lista", "tipo": "lista", "palabra": "producto", "texto": "La IA genera",
     "items": [{"texto": "El *producto*", "palabra": "producto"}, {"texto": "El *vapor*", "palabra": "vapor"}]},
    {"id": "cifra", "tipo": "cifra", "palabra": "minutos", "valor": 5, "sufijo": " min", "texto": "y listo"},
    {"id": "logo", "tipo": "tarjeta", "palabra": "Claude", "texto": "Claude", "sub": "monta el anuncio", "logo": "../../marca/logos/claude.svg"},
    {"id": "cta", "tipo": "cta", "palabra": "comenta", "palabra_cta": "REELS", "texto": "Comenta *REELS* y te lo envío"},
    {"id": "detras", "tipo": "texto-detras", "palabra": "gimnasio", "texto": "GYM"}
  ],
  "musica": "lofi",
  "efectos": "auto",
  "escenas": []
}
```
| Campo de un gráfico | Qué es |
|---|---|
| `palabra` (+ `n`) | la palabra (o palabras) que lo dispara; entra 0,12 s antes de que se diga. `n: 2` = la segunda vez |
| `ini` / `fin` | en segundos del vídeo cortado (solo si no hay palabra) |
| `dura` / `hasta` | cuánto dura (s) o hasta qué palabra. Por defecto: palabra-clave 1,8 · tarjeta 2,2 · titular 1,5 (1,2-1,8) · cifra 2 · lista hasta 1,3 s después del último punto · cta hasta el final |
| `texto` / `sub` | el texto (`*x*` = color de acento) y la línea pequeña |
| `icono` / `logo` | icono dibujado (play, pausa, check, cruz, flecha, izquierda, derecha, abajo, arriba, mas, menos, punto, estrella) o ruta a un logo real |
| `lado` | tarjetas: `izquierda` / `derecha` (si no, alternan) |
| `ocultar_subs` | esconde los subtítulos mientras se ve (por defecto sí en titular, lista, cifra y cta) |
| `y` | fijar la altura (px en 1080×1920) si hace falta |

Cámara: `golpes` = `"auto"` (en las palabras clave de los subtítulos, uno cada ~4 s, 6-8 %), `[]` (solo el zoom lento) o una
lista `[{"palabra": "gratis", "escala": 1.08, "sube": 0.55, "dura": 1.4, "baja": 0.7}]`. `gancho`: 1.05 (el primer segundo entra
un 5 % más cerca y se asienta). `max` ≤ 1.12.

Escenas propias: `"escenas": [{"html": "graficos/escenas/mi-escena.html", "capa": "delante"}]`. La escena dura lo que el vídeo
cortado (`REEL.dur` de `motor/reel.js`), tiene fondo transparente y no tapa la cara (`REEL.cara`, `REEL.zonaLibre(alto)`).

## Lo que deja `montar.py`
- `graficos/` (proyecto del motor de motion: `escenas/`, `motor/`, `recursos/montaje.json`, `resultados/`).
- `trabajo/capas/*.mov` (ProRes 4444 con transparencia, 60 fps, mismos fotogramas que `cut.mp4`).
- `trabajo/cara.json` (dónde está la cara cada 0,25 s), `trabajo/montaje.json` (gráficos con sus segundos, capas, la cara con
  el zoom de cada momento: lo lee la puerta final).
- `trabajo/reel-video.mp4` (imagen + voz sin masterizar), `musica.wav`, `sfx/`, `sfx.json`, `master.wav`.

## Normas que comprueban los scripts (no se saltan)
- 60 fps de punta a punta; fotogramas contados en cada paso.
- Cortes: bordes en silencio (energía), último intento de cada frase, sin «eh», sin pausas > 0,8 s, ninguna palabra cortada en
  un empalme (cola ≥ 60 ms, arranque ≥ 40 ms), ningún falso inicio.
- Subtítulos: sin letras sueltas, ¿? ¡!, marcas bien escritas, números en cifras, iguales a lo que suena (±0,25 s).
- Gráficos: anclados a palabras que se dicen, sin pisarse, titulares 1,2-1,8 s, visibles de principio a fin, nunca encima de la cara.
- Audio: voz con corte a 40 Hz, +5 dB a 120 Hz y compresor suave (sin reductor de ruido ni quitaclics), música −24 dB con
  ducking, efectos 20-25 dB bajo la voz, máster −14 LUFS ±1 y pico real ≤ −1 dBTP.
