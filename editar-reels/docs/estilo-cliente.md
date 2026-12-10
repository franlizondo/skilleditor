# Crear el estilo de un cliente (desde sus referencias o desde cero)

Cada cliente tiene su estilo en `Clientes/<cliente>/marca/Reglas-de-estilo.md` y un resumen en `Clientes/<cliente>/CLAUDE.md`.
Claude los lee antes de cada reel. **Nada de un cliente se usa en otro.**

## Desde referencias (recomendado)
1. La persona deja en `marca/referencias/` 3-5 reels que le gusten (mp4) o capturas, y en `marca/logos/` sus logos.
2. Para cada vídeo de referencia, saca una hoja de fotogramas y **mírala con la herramienta `Read`**:
   `python "{SKILL}/scripts/hoja.py" --video "marca/referencias/ref1.mp4" --salida "marca/referencias/hojas/ref1.jpg" --n 16`
3. Mide el ritmo, la paleta y el movimiento con el analizador del motor de motion (opcional, más fino):
   `python "{SKILL}/motion/scripts/referencia.py" "marca/referencias/ref1.mp4"` → lee su `analisis.md` (curvas, cortes por
   minuto, cámara quieta %, colores dominantes).
4. Rellena `marca/Reglas-de-estilo.md` (la plantilla ya está creada) **con valores medibles**:
   - colores en HEX (acento = color de la palabra clave), tema del motor (`viegas-oscuro`, `claro-minimal`, `editorial`, `neon`,
     `pastel`, `corporativo`, `brutalista`, `lujo`: muestra en `{SKILL}/motion/muestras/estilos-8-temas-flujo-nodos.jpg`);
   - tipografías (las incluidas: Inter, Inter Tight, Bricolage Grotesque, Figtree, Sora, Fraunces, Syne, Nunito, Archivo Black,
     Cormorant Garamond, JetBrains Mono, Instrument Serif; o las de `marca/tipografias/`, siempre con licencia);
   - subtítulos (tamaño, mayúsculas o no, dónde), cantidad de gráficos y piezas preferidas, cámara (zoom base y golpes), música
     (lofi/synthwave/la suya, dB), CTA habitual.
5. Resume lo esencial en `CLAUDE.md` del cliente (sección «Resumen de la marca»): 6-8 líneas.
6. Enséñale a la persona el resumen y una hoja de ejemplo (puedes hacer un reel de prueba corto) y pide su OK.

## Desde cero (sin referencias)
Pregunta en UN mensaje: a qué se dedica y a quién habla · 1-2 colores de marca (o «elige tú») · serio / cercano / divertido ·
mucho o poco movimiento · música · CTA habitual. Propón un tema del motor que encaje y rellena las reglas igual.

## Cómo pasan las reglas al reel
En cada reel, `trabajo/plan.json → estilo` lleva el tema y los colores de las reglas (`"tema"`, `"acento"`, `"clave"`), la
cantidad y el tipo de gráficos salen de la sección 5, la cámara de la 6 y la música de la 7. Cada corrección que pida el
cliente se apunta en «Lecciones» con su fecha: el siguiente reel ya la cumple.
