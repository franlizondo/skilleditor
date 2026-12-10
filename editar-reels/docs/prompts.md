# Prompts listos para copiar (editar-reels)

Cópialos tal cual en Claude Code y cambia lo que va entre «comillas latinas». Funcionan en la CLI de Claude Code (Windows, Mac
y Linux), en la app de escritorio y en las extensiones de VS Code y JetBrains. En vez de «Usa la skill editar-reels…» también
puedes empezar el mensaje con `/editar-reels`.
Consejo: abre Claude Code **en la carpeta del cliente** (`Reels con Claude/Clientes/<cliente>`), salvo en los prompts 1-3.

---

## 1 · Instalar la skill
Desde una carpeta descargada o un zip:
> Instala la skill de Claude Code que hay en «C:\Users\yo\Downloads\editar-reels» (o en este zip: «…\editar-reels.zip»).
> Cópiala en mi carpeta de skills personales de Claude Code (en Windows `C:\Users\<mi usuario>\.claude\skills`, en Mac y
> Linux `~/.claude/skills`), de forma que quede `.claude/skills/editar-reels/SKILL.md` (sin una carpeta repetida dentro). No
> borres ninguna otra skill. Cuando termine, comprueba que el SKILL.md está en su sitio y dime si tengo que abrir una sesión nueva.

Desde el repositorio de GitHub (necesitas `git`):
> Clona el repositorio «franlizondo/skilleditor» en una carpeta temporal y copia su carpeta `editar-reels` en
> `~/.claude/skills/editar-reels` (en Windows `C:\Users\<mi usuario>\.claude\skills\editar-reels`). No borres ninguna otra skill.

## 2 · Comprobar el equipo e instalar lo que falte
> Usa la skill editar-reels y comprueba si mi ordenador tiene todo lo necesario para editar reels. Explícame en palabras
> sencillas qué falta, para qué sirve y cuánto ocupa, y espera mi «sí» antes de instalar nada. Al final haz la prueba y dime si
> el equipo está listo.

Versión directa (sin pedir permiso de nuevo):
> Usa la skill editar-reels: comprueba mi equipo e instala lo que falte (tienes mi permiso), sin el recorte de la persona.
> Termina con la prueba final y dime «Equipo listo» o qué falla.

Con texto detrás de la cabeza:
> Usa la skill editar-reels e instala también el recorte de la persona (PyTorch y el modelo RVM) para poder poner texto
> detrás de mi cabeza. Dime antes cuánto ocupa.

## 3 · Crear la carpeta de reels y un cliente nuevo
> Usa la skill editar-reels y créame la carpeta «Reels con Claude» en mis Documentos, con mi marca como primer cliente
> («Mi marca»). Explícame qué va en cada carpeta.

> Añade un cliente nuevo llamado «Cafetería Luna» a mi carpeta «Reels con Claude» con la skill editar-reels.

## 4 · Crear el estilo de un cliente desde sus referencias
(Antes deja 3-5 reels que le gusten en `marca/referencias/` y sus logos en `marca/logos/`.)
> Usa la skill editar-reels y crea el estilo de este cliente a partir de las referencias de `marca/referencias/`. Mira
> las hojas de fotogramas de cada vídeo, mide su ritmo, sus colores y sus animaciones y rellena `marca/Reglas-de-estilo.md` con
> valores concretos (HEX, tamaños, segundos), elige el tema del motor de motion que más se parezca y resume la marca en
> `CLAUDE.md`. Enséñame el resumen antes de dar el estilo por bueno.

Sin referencias:
> Usa la skill editar-reels y créame el estilo de esta marca desde cero: hazme las preguntas en un solo mensaje, con
> opciones y tu recomendación.

## 5 · Editar un reel de una toma
> Usa la skill editar-reels para editar el reel de la toma «tomas/mi-toma.mp4». Hazme antes las preguntas en un solo
> mensaje con tu recomendación. Corta todos los silencios, falsos inicios y repeticiones quedándote SIEMPRE con el último
> intento de cada frase, sin comerte ninguna palabra en los empalmes. Subtítulos de 1-3 palabras con una palabra clave por frase
> en el color de la marca, motion graphics anclados a lo que digo sin taparme la cara nunca, zooms suaves en las palabras clave,
> música suave y máster a −14 LUFS. Enséñame la hoja de vistazo antes del render final y entrega el FINAL con su portada.

Versión «decide tú» (sin preguntas):
> Usa la skill editar-reels para editar el reel de la toma «tomas/mi-toma.mp4». Calidad 1080p, el estilo de la marca,
> gráficos equilibrados, sin texto detrás de la cabeza, música lofi y CTA «Comenta GUÍA». No me preguntes nada: decide tú,
> mira tú las hojas de fotogramas y entrega el FINAL cuando la puerta final diga que está listo.

## 6 · Editar un reel con varias tomas
> Usa la skill editar-reels para editar un reel con estas tomas, en este orden: «tomas/toma1.mp4», «tomas/toma2.mp4» y
> «tomas/toma3.mp4». Únelas a 1080×1920 y 60 fps, iguala el volumen y el encuadre, y en los cortes quédate siempre con el ÚLTIMO
> intento de cada frase aunque esté en otra toma (compara las frases entre tomas). Ninguna palabra cortada en los empalmes. Luego
> sigue con subtítulos, gráficos, zooms suaves, música y máster como siempre.

## 7 · Solo cortes (sin gráficos)
> Usa la skill editar-reels solo para cortar la toma «tomas/mi-toma.mp4»: quita silencios, «eh», respiraciones, charla
> de antes de empezar y falsos inicios, quedándote siempre con el último intento de cada frase. Márgenes en cada empalme: que
> ninguna palabra se corte (sal 60-120 ms después de la voz y entra 40-80 ms antes). Enséñame la transcripción final y lo que
> has quitado, y entrégame `trabajo/cut.mp4` sin subtítulos ni música.

## 8 · Subtítulos
> Usa la skill editar-reels para ponerle subtítulos al reel de esta carpeta: trozos de 1-3 palabras, una palabra clave por
> frase sola, grande y en el color de la marca con sombra, a la altura del pecho y nunca encima de la cara. ¿? y ¡! cuando
> pregunte o exclame, números en cifras y marcas bien escritas. Entradas suaves, sin rebote. Enséñame las palabras clave antes
> de montar.

## 9 · Motion graphics
> Usa la skill editar-reels y prepárame el plan de motion graphics de este reel: un gráfico por idea, disparado en la palabra
> que lo dice (palabras clave con icono, tarjetas con los logos reales de `marca/logos/`, un titular de 1,5 s en el momento más
> fuerte, una lista que se marque al decir cada punto y el CTA «Comenta <PALABRA>» al final). Que el primer segundo ya sea
> gancho. Nada encima de mi cara. Enséñame el plan en una tabla (qué digo, segundo, qué aparece y por qué) y la hoja de vistazo
> antes del render.

Pieza a medida:
> Usa la skill editar-reels y crea una escena a medida para este reel: «una ventana de chat donde escribo el prompt y la IA
> responde con un ✓» cuando digo «se lo dices». Parte de un ejemplo del motor de motion, transparente, sin taparme la cara, y
> añádela al plan.

## 10 · Zooms y movimientos de cámara
> Usa la skill editar-reels y ajusta la cámara de este reel: zoom lento continuo de 1,00 a 1,04 y golpes suaves del 6-8 %
> (curva lenta-rápida-lenta, nada de saltos) en las palabras «gratis», «Claude» y «comenta», anclados en mi cara y sin pasar del
> 12 %. Enséñame la hoja de vistazo con el zoom de cada momento y vuelve a montar sin repetir el render de gráficos.

## 11 · Pedir correcciones con tiempos
> Correcciones del FINAL (los segundos son del vídeo FINAL):
> - 0:04 — la tarjeta de Claude me tapa la barbilla: bájala.
> - 0:12 — se come la palabra «gratis» en el corte: arréglalo.
> - 0:21 — el subtítulo dice «Cloud»: es «Claude».
> - 0:28 — quita el zoom, es demasiado.
> - Final — el CTA tiene que decir «Comenta REELS».
> Aplica cada nota a TODO el vídeo (no solo a ese momento), no toques lo demás, pasa otra vez la puerta final, mira las hojas y
> entrégalo como «FINAL - <tema> v2.mp4». Apunta las correcciones en las lecciones del estilo de este cliente.

## 12 · Exportar para varias redes
> Usa la skill editar-reels para exportar el FINAL de este reel para Instagram Reels, TikTok y YouTube Shorts, con los
> subtítulos en .srt, y escríbeme en `textos.txt` un título, una descripción corta con 3-5 hashtags y el CTA para cada red.

---

## Trucos para que salga mejor
- **Graba bien**: vertical (o horizontal con aire a los lados), cara bien iluminada, micrófono cerca, 60 fps. Si te equivocas,
  repite la frase entera: la skill se queda con el último intento.
- **Di el vocabulario**: «Las marcas que salen son Claude, Claude Code y Notion» evita que Whisper escriba «Cloud» o «Nocion».
- **Correcciones con segundo y nota concreta** («0:12 se corta “gratis”»), mejor que «el corte suena raro».
- Si tienes activado el sandbox de Bash de Claude Code y Claude pide permiso para lanzar una orden fuera de él (montaje,
  gráficos, música: abren Chrome sin ventana), acéptalo: Chrome no arranca dentro del sandbox.
- Las órdenes largas (Whisper, montaje) tardan varios minutos: Claude las deja en segundo plano y te avisa al terminar.
- Para no aprobar cada orden, puedes permitir en Claude Code `python`, `python3`, `node` y `ffmpeg` (con `/permissions`).
- Si Claude se queda parado en una puerta, dile: «Lee la lista del error, corrige la causa y vuelve a lanzar la orden».
