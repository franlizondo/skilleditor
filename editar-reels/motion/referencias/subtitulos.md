# Subtítulos que se leen (y no tapan)

Los dibuja `ejemplos/escenas/reel-montaje.html` a partir de `trabajo/captions.json` (lo que sale de `frases.txt`).

## Qué hace un buen subtítulo de reel
1. **Trozos de 1-3 palabras**, al ritmo de la voz: cada trozo dura hasta que empieza el siguiente (mínimo 0,4 s).
2. **Una palabra clave por frase**, SOLA en su trozo: ~2× más grande (124 px frente a 62 en 1080), en el **color de acento de
   la marca** (nunca blanco), con sombra paralela oscura (`0 6px 17px rgba(9,4,15,.8)`) y un brillo suave del mismo color.
   Cuando entra la clave, el trozo anterior de la misma frase se queda encima, pequeño: se lee «le dedico a / **Claude**».
3. **Posición**: a la altura del pecho (en 1080×1920, arriba de la caja en y≈1200-1340, según dónde acabe la barbilla con el
   zoom máximo). Nunca encima de la cara ni por debajo de y=1480 (lo tapan el usuario y el texto del post).
4. **Entradas suaves, sin rebote**: 0,2 s los trozos normales (suben 22 px y se enfocan), 0,34 s la clave (crece de 86 % a
   100 % con salidaQuint y se enfoca). Varían cada tres trozos (subir · deslizar · crecer) para que no sea monótono. Al final de
   cada frase, si hay pausa, se van con un fundido de 0,16 s.
5. **Se esconden** mientras un gráfico dice lo mismo: titular, lista, cifra, CTA, o cuando un gráfico baja hasta la caja de
   subtítulos.
6. Ortografía: ¿? y ¡! siempre, números en cifras, marcas bien escritas, ningún trozo de menos de 3 letras.

## Cambiar el aspecto
En `trabajo/plan.json`:
```json
"subtitulos": {"activos": true, "tam": 62, "tam_clave": 124, "y": 1260, "mayus_clave": false},
"estilo": {"tema": "viegas-oscuro", "acento": "#E78F72", "clave": "#E78F72", "fuente_titulo": "'Bricolage Grotesque'"}
```
- `tam` / `tam_clave`: tamaño en px (a 1080 de ancho). Más de 140 en la clave se sale con palabras largas.
- `y`: fija la altura de la caja (si no, la calcula `montar.py` debajo de la cara).
- `estilo.fuente_texto` / `fuente_titulo`: cualquier fuente de `motor/fuentes/` (o una de la marca con su `@font-face`).
- `activos: false`: sin subtítulos (por ejemplo si la red los pone sola).
