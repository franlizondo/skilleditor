# Lecciones aprendidas (valen para todos los reels)

Normas que salieron de editar muchos reels de verdad (Viegas Estudio, 2026). Mandan igual que `SKILL.md`.

## Cortes
- **Siempre el último intento.** Si una frase se empieza y se repite, se quita el primer intento entero, también dentro de un
  tramo ya cortado y en cada corrección. Nunca se deja «para no mover la línea de tiempo»: se quita y se rehace lo de después.
- **Con varias tomas**, el último intento puede estar en otra toma: `escucha_literal.py --ventana 600` compara frases entre tomas,
  y el intento bueno de una frase nunca se quita al quitar el intento viejo de otra.
- **Ninguna palabra cortada en un empalme**: el tramo acaba 60-120 ms después del final real de la voz y empieza 40-80 ms antes;
  nunca a mitad de sílaba. Los bordes se miden con la energía (`analyze.py --rms`), no con Whisper.
- Qué significa cada queja: «se come una palabra» = falta una palabra corta porque Whisper alargó la anterior → corta en el
  mínimo real de energía · «se oye la respiración» = el tramo empieza en la respiración → que entre 60 ms antes de la voz ·
  «falta el final de la palabra» = la cola se quitó como silencio → déjala.
- Titubeos sueltos («a… Claude o… ChatGPT»): fuera, que quede la frase directa.
- Una palabra que la escucha literal quitó y sí se dijo (Whisper oyó «skill» como «es que…»): compruébala y mantenla (`literal_ok`).
- La re-escucha a veces inventa un «¡Gracias!» al final o junta dos palabras: corrige `words.json`/`fixes`.
- Si la toma acaba a media frase, se quita solo lo inacabado; nunca frases enteras que se entienden.

## Subtítulos
- Una palabra clave por frase, sola en su trozo, ~2× más grande, en el color de la marca (nunca en blanco) y con sombra.
- ¿? y ¡! siempre; números en cifras («2026», «2,5», «17$», «100 %»); marcas bien escritas.
- Ningún trozo de menos de 3 letras («a», «el», «de» van pegados: `le dedico a | *Claude*`).
- Nunca encima de la cara; se esconden cuando un gráfico dice lo mismo, en un titular y en el CTA.
- La última frase se lee: si un gráfico grande entra en la última palabra, que entre 0,5 s después.

## Gráficos
- Un gráfico por idea, disparado en su palabra (0,1-0,15 s antes). El primer segundo ya es gancho.
- Logos reales siempre (nunca recreados). Logo negro sobre fondo oscuro: dentro de una pastilla blanca.
- Titulares de 1,2-1,8 s: entran, se leen y se van. Nada de píldoras apiladas.
- Las tarjetas empiezan por debajo de la barbilla también con el zoom máximo.
- Metáforas → escena; lo que «te llevas» se enseña con un ejemplo visual real, no solo con un título.
- Curvas variadas: entradas rápidas que frenan suave (salidaQuint), salidas al revés (entradaCubica), desenfoque de movimiento.

## Cámara
- La cámara nunca se para: zoom lento continuo (1,00 → 1,04).
- Golpes de zoom SUAVES (6-8 %, máx. 12 %) con curva lento-rápido-lento, anclados en la cara y en palabras clave. Nada de
  saltos, punch-ins secos ni rebotes de escala.
- Con varias tomas de encuadre distinto, el zoom se ancla en la cara de cada momento (lo hace `montar.py`).

## Sonido
- Voz sin reductor de ruido ni quitaclics (suena enlatada o crepita): corte a 40 Hz, +5 dB a 120 Hz, compresor suave.
- Música −24 dB bajo la voz, con ducking. Efectos suaves solo en momentos clave (gancho, cambios, CTA), 20-25 dB bajo la voz.
- Máster −14 LUFS, pico real < −1 dBTP.

## Privacidad (si sale una pantalla)
- Tapa solo lo privado: correos (antes de la «@»), claves y tokens, rutas `C:\Users\…`, historiales, listas de chats.
- Revisa fotogramas cada 2 s del FINAL (`hoja.py --desde … --cada 2`) antes de entregar.

## El agente (lo que hizo tropezar en las pruebas)
- Windows: Claude Code usa Git Bash. Rutas con espacios o «·» siempre entre comillas; escribe los archivos con la herramienta
  Write (UTF-8), no con `echo` ni redirecciones desde PowerShell.
- Órdenes largas (Whisper, render, montaje): más de 2 min → `timeout` alto (hasta 600000 ms) o en segundo plano, y esperar.
- Mirar las hojas con la herramienta `Read` (ruta absoluta) ES obligatorio; leer «✓ LISTO» no basta.
- «Escuchar» = comparar `words-raw.json` y `words-literal.json` y mirar `analyze.py --rms`. Si coinciden y la voz no se corta,
  márcalo (`escucha_ok`) y apúntalo en `asumido`. No te quedes parado por «no poder oír».
- Dos relojes: `literal_ok` en segundos de la toma; `escucha_ok`/`empalmes_ok` en segundos del vídeo cortado.
- Tramos casi pegados (hueco < 0,1 s): únelos.
- **Chrome no arranca dentro de un sandbox** (en las pruebas originales, el de Codex en Windows; en Claude Code, el sandbox de
  Bash si está activado): `montar.py`, la música y la prueba de `instalar.py` salen con código 4. Se relanza la MISMA orden fuera
  del sandbox con permiso de la persona. En las pruebas, cuando no había forma de pedir permiso, el agente escribió su propio dibujador con Pillow: no se hace (sale peor y
  se salta las puertas de la escena).
- No mires otros reels de la carpeta «para inspirarte»: cada reel es original y nada de un reel se copia en otro.
- La carpeta donde se lanza una orden tiene que existir antes (si no, Windows da «el nombre del directorio no es válido»).

## Encuadre
- **Toma muy cerrada** (una toma horizontal recortada a vertical deja la cara enorme, hasta y≈1400): no hay sitio bajo la barbilla.
  `montar.py` lo avisa, limita el zoom al 5 % y encoge un poco los gráficos; usa pocos y cortos y acepta que bajen algo de y=1480.
  Para el próximo reel, graba con más aire (plano medio, cámara un poco más lejos).
