# Qué se instala y para qué

`scripts/instalar.py` mira tu equipo y solo instala **lo que falta**, siempre después de que digas «sí». Lo pesado va a una
carpeta propia del kit (`~/.editar-reels`, en Windows `C:\Users\<tú>\.editar-reels`), nunca dentro de la skill ni de tus proyectos.
Para borrarlo todo un día: borra esa carpeta.

| # | Qué | Para qué sirve | Tamaño aprox. | ¿Obligatorio? | Cómo se instala |
|---|---|---|---|---|---|
| 1 | **ffmpeg** | cortar, unir, montar y medir el vídeo y el audio | ~100 MB | Sí | Windows: `winget` · Mac: `brew` |
| 2 | **Node.js** (18 o más) | dibujar los subtítulos, los gráficos y la música | ~80 MB | Sí | Windows: `winget` · Mac: `brew` |
| 3 | **Python 3.10-3.13** | los scripts de la skill | ~100 MB | Sí (si no tienes uno) | Windows: `winget` · Mac: `brew` |
| 4 | **Entorno de Python del kit** (`~/.editar-reels/python`) | que los paquetes de la skill no choquen con otros programas | ~20 MB | Sí | lo crea el instalador |
| 5 | **faster-whisper, numpy, pillow, opencv** | transcribir tu voz, analizar los silencios, encontrar tu cara y montar | ~350 MB | Sí | `pip` dentro del entorno |
| 6 | **Modelo de Whisper large-v3-turbo** | entender lo que dices palabra a palabra (en tu ordenador, sin enviar nada a internet) | ~1,6 GB | Sí | lo descarga el instalador |
| 7 | **Playwright** | un Chrome sin ventana que fotografía los subtítulos y gráficos fotograma a fotograma | ~10 MB | Sí | `npm` en `~/.editar-reels/node` |
| 8 | **Chromium** | el navegador de Playwright | ~170 MB | Solo si no tienes Chrome ni Edge | `npx playwright install chromium` |
| 9 | **Aceleración NVIDIA** (cuBLAS + cuDNN) | transcribir 5-10 veces más rápido con tu tarjeta | ~1,2 GB | Opcional (Windows con NVIDIA) | `pip` |
| 10 | **Aceleración Apple** (mlx-whisper) | transcribir más rápido con la GPU del Mac | ~100 MB | Opcional (Mac M1-M4) | `pip` |
| 11 | **PyTorch** | recortarte del fondo (texto detrás de la cabeza) | ~3 GB con NVIDIA · ~0,4 GB sin | Opcional (`--con-recorte`) | `pip` |
| 12 | **Modelo de recorte RVM** | lo mismo: la silueta de la persona fotograma a fotograma | ~100 MB | Opcional (`--con-recorte`) | descarga de su página oficial (GPL-3.0) |

**Espacio**: unos 2,5 GB lo obligatorio, hasta ~6 GB con todo lo opcional, más 1-3 GB de archivos de trabajo por reel
(la carpeta `trabajo/` de cada reel, que puedes borrar al publicar). Deja **10 GB libres**.

**Comprobación final** (la hace sola al terminar): un vídeo de 2 s con un subtítulo con palabra clave, una píldora animada y un
zoom suave del 8 % (120 fotogramas exactos), una transcripción de prueba y un máster de audio a −14 LUFS con pico real < −1 dBTP.
Si todo sale bien dice **«✓ Equipo listo»**; si no, dice qué falla en lenguaje claro.

| Orden | Qué hace |
|---|---|
| `python instalar.py` | mira el equipo y hace la prueba (no instala nada) |
| `python instalar.py --json` | lo mismo en JSON (lo usa Claude) |
| `python instalar.py --instalar` | instala lo que falte y hace la prueba |
| `python instalar.py --instalar --con-recorte` | además lo del texto detrás de la cabeza |
| `python instalar.py --prueba` | solo la prueba final |

En Mac, si no tienes **Homebrew**, el instalador te da el comando para instalarlo (pide tu contraseña del Mac, por eso lo
escribes tú en la Terminal). Después vuelve a pedirle a Claude que prepare el equipo.
