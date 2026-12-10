---
name: editar-reels
description: "Edita reels, shorts y TikToks verticales (9:16) de una persona hablando a cámara como un editor profesional, de la toma al FINAL. Úsala SIEMPRE que pidan editar, montar o corregir un vídeo vertical o un reel: cortar silencios y falsos inicios (siempre el último intento), unir varias tomas, subtitular con palabra clave, poner motion graphics, textos o tarjetas animadas, zooms y movimientos de cámara suaves, texto detrás de la cabeza, música o efectos, masterizar a −14 LUFS o exportar para Instagram, TikTok o YouTube Shorts. También para preparar o comprobar el equipo (instala lo que falte), crear la carpeta de reels y de clientes, o crear el estilo de una marca desde sus referencias. Gratis, sin HyperFrames ni programas de pago."
---

# Editar reels con Claude Code (método Viegas Estudio)

Quien te habla puede ser principiante. **Háblale en español claro, sin jerga**; antes de cada paso di en una frase qué vas a
hacer. Nunca le pidas que escriba comandos: los lanzas tú con Bash. Trabajas **como un editor**: por pasadas, cada pasada deja
un archivo, y MIRAS el resultado (hojas de fotogramas con la herramienta `Read`) antes de seguir.

`{SKILL}` = la carpeta de este `SKILL.md` (normalmente `~/.claude/skills/editar-reels`, o `.claude/skills/editar-reels` dentro
de un proyecto). Los scripts están en `{SKILL}/scripts/`. Detalle técnico y formatos de archivo: `{SKILL}/docs/PIPELINE.md`.
Lecciones aprendidas: `{SKILL}/docs/lecciones.md`. Motion graphics: `{SKILL}/motion/`.

## 0 · Reglas de Claude Code (léelas antes de lanzar nada)
- **Esta skill lo hace todo sola** (cortes, subtítulos, motion graphics, montaje y sonido): no uses HyperFrames ni otras
  skills de vídeo aunque estén instaladas, ni programas de pago. Los reels NO se editan dentro de `{SKILL}`: cada reel vive en
  `Reels con Claude/Clientes/<cliente>/reels/<fecha · tema>/`.
- **Python**: en Windows escribe `python` (o `py`); en Mac y Linux, `python3`. Da igual cuál: los scripts se relanzan solos con
  el Python del kit (`~/.editar-reels/python`). Excepción: `instalar.py` y `crear_carpeta.py` funcionan con cualquier Python 3.
- **Windows**: el Bash de Claude Code es Git Bash. Rutas con espacios o «·» SIEMPRE entre comillas dobles; usa `/` en las
  rutas. Lanza los scripts desde la carpeta del reel con rutas relativas (`trabajo/keep.json`). Para ver el final de un
  archivo: `tail -n 40 trabajo/x.log`.
- **Escribe los archivos con la herramienta `Write`** (o `Edit` para cambiarlos), que guarda en UTF-8: nada de `echo` ni
  redirecciones para JSON o textos con tildes, «», ¿? y ✓. Comprueba cada JSON que escribas:
  `python -c "import json;json.load(open('trabajo/plan.json',encoding='utf-8'))"`.
- **Mirar imágenes es obligatorio**: abre cada hoja que te pida esta guía con **la herramienta `Read`** (ruta ABSOLUTA). Si no
  distingues un detalle, recorta y amplía con Python (PIL) y mira el recorte. Nunca des algo por bueno sin haberlo mirado.
- **«Escuchar»**: nadie oye el audio. Escuchar = comparar `words-raw.json` con `words-literal.json` en ese tramo y mirar la energía
  con `python "{SKILL}/scripts/analyze.py" --words trabajo/words-raw.json --audio trabajo/audio16k.wav --rms <ini>:<fin>`
  (voz ≥ −39 dB; silencio por debajo de −45). Si las dos transcripciones coinciden y la voz no se corta, cuenta como escuchado.
- **Órdenes largas** (Whisper, render, montaje: pueden pasar de 10 min): el Bash de Claude Code corta a los 2 min por defecto.
  Lánzalas con `timeout: 600000` si caben en 10 min, o con `run_in_background: true` si pueden tardar más, y **espera a que
  terminen** (te llega un aviso al acabar; lee su salida entonces). No las lances dos veces, no uses `sleep` ni bucles de
  espera, no las mates.
- **Códigos de salida**: 0 bien · **3 = una puerta ha parado** (lee su lista, corrige la causa y repite) · **4 = Chrome bloqueado
  por el sandbox** (ver abajo) · otro = error.
  **Nunca te saltes una puerta** (`--sin-verificar`, `--permitir`): arregla la causa. Si lo has comprobado y está bien, márcalo como
  dice el propio mensaje (`literal_ok`, `escucha_ok`, `empalmes_ok`…) y apúntalo en `proyecto.json → asumido`.
  No cambies los scripts de `{SKILL}` para «hacer pasar» una puerta: corrige la causa en el proyecto del reel.
- No leas el código de los scripts para usarlos: su uso está aquí y en su cabecera (`python script.py --help`).
- **Permisos**: trabaja dentro de la carpeta del cliente. Lo que escribe fuera (instalar en `~/.editar-reels`, descargar
  modelos) díselo antes a la persona.
- **Chrome y el sandbox**: los subtítulos, los gráficos y la música se dibujan con Chrome sin ventana. Si el sandbox de Bash de
  Claude Code está activado, Chrome no arranca (la orden sale con código 4 y «CHROME BLOQUEADO POR EL SANDBOX»). Entonces vuelve
  a lanzar **la misma orden** con `dangerouslyDisableSandbox: true`, explicando a la persona que es para «abrir Chrome sin ventana
  y dibujar los gráficos y la música del reel». Pasa con `montar.py` (vistazo y final), `musica.cjs` y la prueba de
  `instalar.py`. **Nunca escribas tu propio renderizador** (Pillow, etc.) ni rehagas a mano lo que hace un script: si algo no
  va, para y explica qué permiso falta.
- **Cada reel es una edición original**: no abras ni copies `plan.json`, `frases.txt`, capas, música ni efectos de OTRO reel (ni
  de este cliente ni de otro). Lo común está en `_kit/` y en la skill.
- La carpeta de trabajo de una orden tiene que existir ANTES de lanzarla: crea la carpeta del reel en una orden y trabaja dentro
  de ella en las siguientes (`cd "<carpeta del reel>"` y comprueba con `pwd`).
- Lo pesado (Python del kit, Whisper, Playwright, modelos) está en `~/.editar-reels`, no en la skill. Si falta: `instalar.py`.

## 1 · Preparar el equipo (la primera vez, o si algo falla)
```
python "{SKILL}/scripts/instalar.py" --json
```
- Escanea el equipo (sistema, procesador, tarjeta NVIDIA o Apple silicon, disco, Python, ffmpeg, Node, Chrome/Edge, Whisper,
  Playwright) y, si todo está, hace la **prueba final** (render de 2 s con subtítulo y zoom, transcripción y −14 LUFS).
- Si `listo` es `false`: **explica en lenguaje claro qué falta, para qué sirve y cuánto ocupa** (tabla en
  `{SKILL}/docs/que-se-instala.md`) y **pide un «sí»** antes de instalar. Si la persona ya lo pidió en su mensaje («instala lo que
  falte»), no vuelvas a preguntar. Después:
  `python "{SKILL}/scripts/instalar.py" --instalar` (añade `--con-recorte` solo si quiere texto detrás de la cabeza).
  Instalar necesita internet y escribir en `~/.editar-reels` (fuera de la carpeta del cliente). La prueba final abre Chrome:
  si sale con código 4, relánzala fuera del sandbox (ver reglas).
- Termina cuando diga **«✓ Equipo listo»**. Apunta el perfil y la resolución recomendada para la entrevista.
- En Linux, si falta algo del sistema (ffmpeg, Node), el informe dice el paquete: instálalo con el gestor de paquetes (pide permiso).
- En Mac sin Homebrew: dile que lo instale con el comando que da el informe (pide su contraseña) y vuelve a lanzar.

## 2 · La carpeta de reels y los clientes
Si no existe una carpeta «Reels con Claude», pregúntale dónde crearla (recomienda Documentos) y créala:
```
python "{SKILL}/scripts/crear_carpeta.py" --dest "<Documentos>/Reels con Claude"
python "{SKILL}/scripts/crear_carpeta.py" --dest "<…>/Reels con Claude" --cliente "Cliente A"      (otro cliente)
```
```
Reels con Claude/
  CLAUDE.md          reglas generales          _kit/   música, efectos y plantillas comunes
  Clientes/<cliente>/
    CLAUDE.md        resumen de la marca (Claude Code lo lee solo al abrir esta carpeta)
    marca/           Reglas-de-estilo.md, logos/, tipografias/, referencias/
    tomas/           los brutos (NUNCA se tocan)
    reels/AAAA-MM-DD · tema/   proyecto.json, trabajo/ (temporal), FINAL - tema.mp4, portada.png, textos.txt
```
**Regla**: se trabaja con Claude Code abierto en la carpeta del cliente (los `CLAUDE.md` del cliente y de la raíz se
cargan solos); cada cliente tiene su estilo y su `CLAUDE.md`; **nada de un
cliente se usa en otro**. Para crear el estilo de un cliente desde sus referencias: `{SKILL}/docs/estilo-cliente.md`.

## 3 · La entrevista (antes de cada reel, en UN solo mensaje)
Si la persona ya respondió algo (o dice «no me preguntes, decide tú»), no lo preguntes: usa lo que dijo y, para el resto, la
recomendación. Si hay que preguntar, **un solo mensaje** con opciones numeradas y la recomendada primero, por ejemplo:
```
Antes de editar, 7 preguntas rápidas (responde solo los números, p. ej. «1a 2a 3a…», o «lo recomendado»):
1. Toma: a) <la más reciente de tomas/> (recomendado) · b) <otra> · c) varias tomas en este orden: …
2. Calidad: a) 1080p 60 fps (recomendado, rápido) · b) 4K 60 fps (más lento)
3. Estilo: a) el de la marca (marca/Reglas-de-estilo.md) · b) estilo por defecto (oscuro, acento coral) · c) otro de los 8
4. Gráficos: a) equilibrado: subtítulos + 4-6 gráficos (recomendado) · b) pocos: subtítulos + 2-3 · c) muchos
5. Texto detrás de la cabeza: a) no (recomendado, más rápido) · b) sí (necesita el recorte instalado)
6. Música: a) lo-fi suave (recomendado) · b) synthwave · c) la mía (_kit/musica/…) · d) sin música
7. CTA final: a) «Comenta <PALABRA>» (recomendado; propón la palabra) · b) que te sigan · c) que lo guarden · d) sin CTA
```
Crea la carpeta del reel y su `proyecto.json` con las respuestas:
`python "{SKILL}/scripts/crear_carpeta.py" --dest "<raíz>" --cliente "<cliente>" --reel "<tema corto>"` (o créala tú dentro de
`reels/`). Guarda en `proyecto.json`: tomas, resolucion, estilo, graficos, detras, musica, red, cta {tipo, palabra}, asumido [].
Desde aquí, **trabaja dentro de la carpeta del reel** (`cd` a ella; todas las rutas, relativas: `trabajo\…`).

## 4 · Las pasadas
### Pasada 0 · Tomas (una o varias) y preparar
```
python "{SKILL}/scripts/tomas.py" unir --tomas "../../tomas/a.mp4" ["../../tomas/b.mov" …] --salida trabajo/toma.mp4 --res 1080
python "{SKILL}/scripts/prepare.py" --src trabajo/toma.mp4 --work trabajo --res 1080
```
- `tomas.py` pone cada toma en vertical (si es horizontal, recorta a la persona buscando su cara), a 60 fps, iguala el volumen
  entre tomas y las une en orden. `trabajo/tomas-mapa.json` dice qué segundo viene de qué toma (`tomas.py donde <s> --work trabajo`).
- Con 4K: `--res 4k` en las dos órdenes. Si avisa de «60 de nombre, 30 de movimiento», díselo a la persona.
- Si la persona sale tumbada: `--girar 90`. Comprueba el encuadre: `python "{SKILL}/scripts/hoja.py" --video trabajo/vertical.mp4
  --salida trabajo/hojas/encuadre.jpg --n 8` y **míralo**.

### Pasada 1 · Transcribir, escuchar y CORTAR (lo más importante)
```
python "{SKILL}/scripts/transcribe.py" --audio trabajo/audio16k.wav --out trabajo/words-raw.json --vocab "<marcas y nombres>"
python "{SKILL}/scripts/transcribe.py" --audio trabajo/audio16k.wav --out trabajo/words-literal.json --literal --vocab "<…>"
python "{SKILL}/scripts/escucha_literal.py" --work trabajo [--ventana 600 si hay varias tomas]
```
`escucha_literal.py` lista qué se quita y por qué y deja `trabajo/keep-propuesto.json`. Escribe `trabajo/keep.json` (formato:
`{"segments": [[ini, fin], …], "fixes": {"Códex": "Codex"}}`, segundos de `toma.mp4`) **de una vez** con estas normas:
1. **De cada frase repetida se queda SIEMPRE el ÚLTIMO intento completo**, aunque esté en otra toma. Un falso inicio («Ahora es-…
   ahora imagina») se quita entero; también los titubeos sueltos («a… Claude o… ChatGPT» → frase directa).
2. Fuera: la charla de antes de empezar y de después de acabar, los «eh», las respiraciones y las pausas > 0,3 s.
3. **Márgenes en cada empalme**: el tramo acaba 60-120 ms DESPUÉS del final real de la voz (ideal 90) y empieza 40-80 ms ANTES del
   arranque (ideal 60). Nunca a mitad de sílaba. Los bordes se miden con la energía (`analyze.py --rms`), no con Whisper (estira
   las palabras sobre los silencios).
4. Nada de tramos casi pegados (hueco < 0,1 s: únelos), ni tramos de menos de 0,3 s, ni un tramo hasta el último segundo exacto.
5. **Final de la toma**: si acaba a media frase, quita SOLO el trozo inacabado. Nunca quites frases enteras que se entienden.
   Si te quedas con varios segundos de voz menos que `keep-propuesto.json`, revisa qué has quitado y explícalo en `asumido`.
6. Marcas mal escritas por Whisper → `fixes` (`"Cloud": "Claude"`, `"Códex": "Codex"`).
```
python "{SKILL}/scripts/cut.py" --work trabajo --keep trabajo/keep.json
```
`cut.py` pasa solo tres controles y **para (código 3)** si algo falla: bordes en silencio, escucha literal limpia, re-escucha de lo
que se queda (repeticiones, «eh», palabras partidas, pausas > 0,8 s) y **cada empalme** (`verificar_empalmes.py`: ninguna palabra
cortada, ningún falso inicio). Corrige `keep.json` con su lista y repite. Deja `cut.mp4`, `preview.mp4` y `words.json` (lo que suena
de verdad, con los tiempos del vídeo cortado: **el reloj de todo lo que sigue**).
- Dos relojes: `literal_ok` lleva segundos de la TOMA; `escucha_ok` y `empalmes_ok`, segundos del vídeo CORTADO.
- Enseña la transcripción final y lo que has quitado (salvo «no me preguntes»).

### Pasada 2 · Recorte de la persona (solo con «texto detrás de la cabeza»)
`python "{SKILL}/scripts/matte.py" --src trabajo/cut.mp4 --out trabajo/matte.mp4` (necesita `instalar.py --con-recorte`).
Sin tarjeta gráfica es lento: avisa y ofrece seguir sin texto detrás.

### Pasada 3 · Subtítulos
1. Escribe `trabajo/frases.txt` (UTF-8): una frase por línea, trozos de 1-3 palabras separados con `|` y **una palabra clave
   por frase, SOLA en su trozo y entre asteriscos**: `Ya puedes | editar tus | *reels* | con Claude`. Mismas palabras y en el mismo
   orden que `words.json` (no cambies ni te saltes ninguna). Ningún trozo de menos de 3 letras («a», «el», «de» van pegados al de
   al lado: `le dedico a | *Claude*`). La puntuación pegada a la clave va dentro (`*calidad.*`). **¿? y ¡!** siempre que la voz
   pregunte o exclame. Números en cifras (lo hace `cut.py`). Ejemplo: `{SKILL}/ejemplo/frases.txt`.
2. `python "{SKILL}/scripts/captions.py" --words trabajo/words.json --phrases trabajo/frases.txt --out trabajo/captions.json`
   (para si algo no casa; corrige `frases.txt` y repite).
3. Diseño (lo hace el montaje): a la altura del pecho, nunca encima de la cara; la clave ~2× más grande, en el **color de acento
   de la marca** y con sombra; entradas suaves de 0,2-0,35 s, sin rebote; se esconden cuando un gráfico dice lo mismo.
   Detalle: `{SKILL}/motion/referencias/subtitulos.md`.

### Pasada 4 · Motion graphics, cámara y montaje
1. **Plan primero.** Lee `{SKILL}/motion/referencias/reels.md`, `curvas.md`, `estilo.md` y `camara-y-zooms.md`, y las reglas de la
   marca. Escribe `trabajo/plan.json` (formato completo en la cabecera de `scripts/montar.py` y en `docs/PIPELINE.md`):
   - **Un gráfico por idea, anclado a la PALABRA que lo dice** (`"palabra": "gratis"`, `"n": 2` = la 2.ª vez). Cantidad según
     «Gráficos» (equilibrado = 4-6 en 40 s). Tipos: `palabra-clave` (píldora con icono), `tarjeta` (logo o icono + título, a un
     lado), `titular` (1,2-1,8 s), `lista` (pasos que se marcan al decirlos), `cifra` (número que cuenta), `cta` («Comenta X»
     al final, con la palabra EXACTA de `proyecto.json → cta.palabra`), `texto-detras` (solo con `matte.mp4`).
   - **El primer segundo ya es gancho**: un gráfico o palabra grande en la primera frase.
   - Textos cortos y sacados de lo que se dice (`*palabra*` = color de acento). **Logos reales** de `marca/logos/` (nunca
     recreados); iconos: play, pausa, check, cruz, flecha, izquierda, derecha, abajo, arriba, mas, menos, punto, estrella.
   - `"camara": {"base": [1.0, 1.04], "golpes": "auto", "max": 1.12}`: zoom lento continuo + golpes SUAVES del 6-8 % en las
     palabras clave, con curva, anclados en la cara (que nunca sale de cuadro). Nunca más del 12 %. Nada de saltos ni rebotes.
   - `"estilo": {"tema": …, "acento": "#HEX", "clave": "#HEX"}` de las reglas de la marca · `"musica"` · `"efectos": "auto"`.
   - Pieza a medida (escena propia): créala en `graficos/escenas/` copiando un ejemplo de `{SKILL}/motion/ejemplos/escenas/`
     (guía: `{SKILL}/motion/GUIA-MOTION.md`) y añádela en `"escenas"`.
2. **Vistazo (20-40 s)**: `python "{SKILL}/scripts/montar.py" --work trabajo --vistazo` → **mira `trabajo/hojas/vistazo.jpg` con
   la herramienta `Read`** (rojo = la cara: nada encima; azul = arriba de los subtítulos; amarillo = zonas que tapa Instagram). Busca:
   textos cortados por el borde, cosas que se pisan, la cara tapada, subtítulos en dos líneas raras o mal escritos. Corrige
   `plan.json`/`frases.txt` y repite el vistazo. **Toma muy cerrada** (aviso «TOMA MUY CERRADA»: la cara llega casi a la altura de
   los subtítulos): no hay más sitio; que un gráfico corto baje un poco de la línea amarilla de abajo es aceptable, taparle la cara
   nunca. Usa menos gráficos y más cortos y no repitas el vistazo más de 2-3 veces por eso. Si `montar.py` para con una lista (palabra que no se dice, gráficos que se pisan,
   titular largo…), corrígelo.
3. **Montaje final**: `python "{SKILL}/scripts/montar.py" --work trabajo --final "FINAL - <tema>.mp4"` (5-15 min): renderiza los
   subtítulos y gráficos en capas transparentes con el motor de motion, aplica los zooms suaves, genera la música y los efectos
   (SynthFlow, sin derechos de autor), mezcla (voz con graves y compresor, música −24 dB con ducking, efectos 20-25 dB por debajo),
   masteriza a **−14 LUFS / pico < −1 dBTP** y pasa la **puerta final**. Si solo cambias cámara o sonido: añade `--sin-render`.

### Pasada 5 · Puerta final (no se entrega nada sin esto)
`montar.py --final` la lanza sola (`scripts/verificar_final.py`): 1080×1920 (o 4K) a 60 fps con todos sus fotogramas, duración,
sin negros ni congelados, −14 LUFS ±1 y pico ≤ −1 dBTP, lo que suena sin repeticiones ni «eh», subtítulos = voz (y a la vez),
cada gráfico visible de principio a fin y **ningún gráfico encima de la cara** (cada 0,1 s). Deja `trabajo/verificacion-final.md`.
- **«NO ESTÁ LISTO» → no lo entregues**: arregla la lista y vuelve a lanzar.
- Aunque diga «✓ LISTO», **mira con la herramienta `Read` `trabajo/hojas/final.jpg` y `trabajo/hojas/momentos.jpg`** y comprueba: la cara
  libre, nada cortado por los bordes, subtítulos bien escritos, CTA con su palabra exacta. Si ves algo, corrígelo y repite.

## 5 · Entregar
- En la carpeta del reel: `FINAL - <tema>.mp4`, `portada.png` (la saca `montar.py`) y escribe `textos.txt` (UTF-8): título,
  descripción con 3-5 hashtags y el CTA. Para varias redes: `python "{SKILL}/scripts/exportar.py" --final "FINAL - <tema>.mp4"`.
- Di dónde está todo, cuánto dura y qué decisiones tomaste (lo de `asumido`). Pídele que lo vea en el móvil, con y sin sonido.
- `trabajo/` ocupa bastante: se puede borrar cuando el reel esté publicado.
- **Nunca sobrescribas un FINAL ya enseñado**: las correcciones salen como `FINAL - <tema> v2.mp4`.

## 6 · Correcciones («en el segundo 12 el texto tapa…»)
- Cada nota es una regla para TODO el vídeo, no solo para ese momento. Rehaz solo lo que pide; el resto igual.
- Los segundos que da la persona son del FINAL (= vídeo cortado). Para saber de qué toma vienen: `tomas.py donde <s> --cortado`.
- Corte mal hecho: mira ese punto en la toma (`analyze.py --rms`) y en el reel; la nueva versión no vale si el audio de ese punto
  no ha cambiado. Cambiar `keep.json` mueve el reloj: vuelve a pasar `cut.py`, `captions.py` (frases.txt) y `montar.py`.
- Solo gráficos o cámara: cambia `plan.json` → vistazo → `montar.py --final "FINAL - <tema> v2.mp4"`.
- Apunta cada corrección en `marca/Reglas-de-estilo.md → Lecciones` (con la fecha): así el siguiente reel sale mejor.

## 7 · Si algo falla
- «Falta faster-whisper / Playwright / ffmpeg» → `instalar.py` (paso 1). Después de instalar ffmpeg o Node quizá haya que abrir
  una sesión nueva de Claude Code (para que el PATH vea los programas nuevos).
- `cut.py` para por un borde sobre la voz → mueve ese borde al silencio más cercano (mira `--rms`) y escribe el número exacto.
- La re-escucha inventa un «¡Gracias!» al final o junta dos palabras → corrige `words.json` (o `fixes`) y rehaz los subtítulos.
- El render de gráficos falla → lee los «error en la página» y comprueba el JSON de `plan.json`.
- Más casos y lecciones aprendidas: `{SKILL}/docs/lecciones.md`.
