# editar-reels · Viegas Estudio (adaptada a Claude Code)

Una skill gratuita para que **Claude Code** edite tus reels verticales como un editor profesional: corta silencios y falsos
inicios (siempre se queda con tu último intento), une varias tomas, pone subtítulos con palabra clave, motion graphics que no te
tapan la cara, zooms suaves, música y efectos, y deja el audio a −14 LUFS, el volumen que piden Instagram, TikTok y YouTube
Shorts. Todo en tu ordenador, sin programas de pago.

Es la adaptación a Claude Code de la skill `editar-reels-codex` de Viegas Estudio (pensada en origen para Codex). El método, los
scripts y el motor de motion son los mismos; cambian las instrucciones para el agente y la carpeta del kit.

## Lo que necesitas
- **Claude Code** (CLI, app de escritorio o extensión de VS Code / JetBrains) con una cuenta de Claude Pro, Max, Team o API.
- Un ordenador **Windows 10/11, Mac** (mejor con Apple silicon) **o Linux**, con **10 GB libres**.
- En Windows, Claude Code necesita **Git for Windows** (usa su Git Bash para lanzar las órdenes).
- Con tarjeta NVIDIA va muy rápido; en un Mac o sin tarjeta gráfica también funciona (1080p recomendado).

## 1 · Instalar la skill
Copia la carpeta `editar-reels` en tu carpeta de skills personales de Claude Code:

- Windows: `C:\Users\<tu usuario>\.claude\skills\editar-reels\`
- Mac y Linux: `~/.claude/skills/editar-reels/`

Tiene que quedar `.claude/skills/editar-reels/SKILL.md`. La carpeta `.claude` está oculta: en Windows, Vista → Mostrar →
Elementos ocultos; en Mac, Cmd+Mayús+punto.

O pídeselo a Claude Code:
> Clona el repositorio «franlizondo/skilleditor» en una carpeta temporal y copia su carpeta `editar-reels` en
> `~/.claude/skills/editar-reels`. No borres ninguna otra skill.

Si Claude Code ya estaba abierto, abre una sesión nueva para que la cargue. La puedes llamar con `/editar-reels` o simplemente
pidiendo que edite un reel.

## 2 · Preparar el equipo (una sola vez)
> Usa la skill editar-reels y comprueba si mi ordenador tiene todo lo necesario. Explícame qué falta y espera mi «sí»
> antes de instalar.

Claude mira tu equipo, te dice qué falta (ffmpeg, Node, Python, Whisper, Playwright…), lo instala con tu permiso en
`~/.editar-reels` y hace una prueba de 2 segundos. Termina con **«✓ Equipo listo»**. Qué se instala y cuánto ocupa:
`docs/que-se-instala.md`.

## 3 · Tu carpeta de reels
> Usa la skill editar-reels y créame la carpeta «Reels con Claude» en Documentos.

```
Reels con Claude/
  CLAUDE.md            reglas generales (Claude Code lo carga solo)
  _kit/                música, efectos y plantillas comunes
  Clientes/
    Mi marca/          ← abre Claude Code AQUÍ
      CLAUDE.md        resumen de tu marca (Claude Code lo carga solo)
      marca/           Reglas-de-estilo.md, logos/, tipografias/, referencias/
      tomas/           tus vídeos grabados (nunca se tocan)
      reels/           un proyecto por reel, con el FINAL, la portada y los textos
    Cliente A/ …       igual, con su propio estilo
```
Cada cliente tiene su estilo; nada de un cliente se usa en otro. Abre Claude Code **en la carpeta del cliente** con el que trabajas.

## 4 · Editar
Deja tu vídeo en `tomas/` y escribe:
> /editar-reels edita el reel de la toma «tomas/mi-toma.mp4».

Claude te hace unas preguntas en un solo mensaje (calidad, estilo, gráficos, música, CTA), corta, subtitula, te enseña una hoja
de vistazo y entrega `FINAL - <tema>.mp4` con su portada. Tienes **todos los prompts** (varias tomas, solo cortes, subtítulos,
motion graphics, zooms, correcciones, exportar, estilo de un cliente) en `docs/prompts.md`.

**Permisos**: Claude Code te pedirá permiso para lanzar `python`, `node` y `ffmpeg`. Para no aprobar cada orden, permítelos con
`/permissions`. Si tienes activado el **sandbox de Bash**, Chrome sin ventana (subtítulos, gráficos y música) no arranca dentro:
Claude te pedirá lanzar esas órdenes fuera del sandbox. Acéptalo.

**Órdenes largas**: transcribir y montar pueden tardar varios minutos. Claude las deja en segundo plano y sigue cuando terminan.

## Qué incluye
- `SKILL.md` (lo que sigue Claude).
- `scripts/`: instalar y comprobar el equipo, carpetas y clientes, unir tomas, preparar, transcribir, escucha literal, cortes
  con control de empalmes, recorte de la persona, subtítulos, montaje con zooms suaves, música y efectos (SynthFlow), máster,
  puerta final, hojas de fotogramas y exportación.
- `motion/`: el motor de motion graphics (2D y 3D con three.js, 8 estilos, ejemplos y guías de curvas, estilo, cámara y subtítulos).
- `docs/`: prompts, qué se instala, pipeline técnico, cómo crear el estilo de un cliente y lecciones aprendidas.
- `ejemplo/`: archivos de un reel real (cortes, frases, plan de gráficos) para ver cómo se escriben.

Licencias: `LICENCIAS.md`. Skill gratuita de Viegas Estudio: úsala en tus vídeos y en los de tus clientes; no la revendas.
