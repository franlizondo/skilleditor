"""Crea la carpeta de reels (una vez), añade clientes y crea la carpeta de cada reel. Nunca borra ni sobrescribe nada.

  python crear_carpeta.py --dest "C:/Users/yo/Documents/Reels con Claude"                      → la carpeta + el cliente «Mi marca»
  python crear_carpeta.py --dest "…/Reels con Claude" --cliente "Cliente A"                    → añade un cliente
  python crear_carpeta.py --dest "…/Reels con Claude" --cliente "Mi marca" --reel "claude gratis" → reels/AAAA-MM-DD · claude gratis/

Reels con Claude/
  CLAUDE.md                reglas generales (Claude Code lo lee solo)
  _kit/                    música, efectos y plantillas comunes
  Clientes/
    Mi marca/              tus propios reels  ← abre Claude Code AQUÍ (en la carpeta del cliente)
      CLAUDE.md            resumen de la marca de este cliente (Claude Code lo lee al abrir esta carpeta)
      marca/               Reglas-de-estilo.md, logos/, tipografias/, referencias/
      tomas/               los vídeos grabados (nunca se tocan)
      reels/AAAA-MM-DD · tema/   proyecto.json, trabajo/ (se puede borrar), FINAL - tema.mp4, portada.png, textos.txt
"""
import argparse
import datetime
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RAIZ_AGENTS = """# Reels con Claude · reglas generales

Esta carpeta es para editar reels verticales con la skill **editar-reels**.

- **Abre Claude Code en la carpeta de UN cliente** (`Clientes/<cliente>/`), no aquí: cada cliente tiene su estilo y su `CLAUDE.md`.
- Para editar, usa siempre la skill `editar-reels` (lee su `SKILL.md`).
- Nada de un cliente se usa en otro: ni logos, ni tipografías, ni colores, ni textos, ni reels de ejemplo.
- Las tomas (`tomas/`) nunca se modifican: se trabaja con copias dentro de `reels/<reel>/trabajo/`.
- Nunca se sobrescribe un FINAL ya entregado: las correcciones salen como `FINAL - tema v2.mp4`, `v3`…
- `_kit/` tiene la música, los efectos y las plantillas que valen para todos los clientes.
"""

CLIENTE_AGENTS = """# {cliente} · resumen de la marca (Claude Code lo lee al abrir esta carpeta)

Estás en la carpeta del cliente **{cliente}**. Para editar sus reels usa la skill **editar-reels** y estas normas:

1. Antes de editar, lee `marca/Reglas-de-estilo.md` entero: colores, tipografías, ritmo, subtítulos y gráficos salen de ahí.
2. Usa solo lo de esta carpeta (`marca/logos/`, `marca/tipografias/`, `marca/referencias/`). Nada de otros clientes.
3. Las tomas están en `tomas/` y nunca se tocan. Cada reel va en `reels/AAAA-MM-DD · tema/`.
4. Normas generales: `../../CLAUDE.md` (Claude Code también lo carga solo).

## Resumen de la marca (rellénalo o pídele a Claude que lo rellene desde las referencias)
- Quién habla y de qué: PENDIENTE
- Color de acento (palabra clave de los subtítulos): PENDIENTE (p. ej. #E78F72)
- Tema del motor de motion: viegas-oscuro (o claro-minimal, editorial, neon, pastel, corporativo, brutalista, lujo)
- Tipografías: PENDIENTE (si no hay, Inter / Bricolage Grotesque / Figtree, que vienen con la skill)
- Música por defecto: lofi (o synthwave, la suya en `../../_kit/musica/`, o sin música)
- CTA habitual: PENDIENTE (p. ej. «Comenta GUÍA»)
- Palabras y marcas que se escriben de una forma concreta: PENDIENTE
"""

REGLAS = """# Reglas de estilo · {cliente}

Claude sigue estas reglas en cada reel de este cliente. Cada valor, medible (HEX, px, segundos, dB).
Créalas con el prompt «Crea el estilo de este cliente desde sus referencias» (docs/prompts.md de la skill) o rellénalas a mano.

## 1 · Colores
- Acento (palabra clave, iconos): PENDIENTE  ·  Texto: #FFFFFF  ·  Fondo de tarjetas: PENDIENTE
- Tema del motor de motion: viegas-oscuro

## 2 · Tipografías
- Subtítulos: PENDIENTE (incluidas: Inter, Inter Tight, Bricolage Grotesque, Figtree, Sora, Fraunces, Syne, Nunito…)
- Titulares: PENDIENTE

## 3 · Subtítulos
- Trozos de 1-3 palabras; una palabra clave por frase, sola, grande (~2× el resto) y en el color de acento, con sombra.
- A la altura del pecho, nunca encima de la cara. Entradas suaves (0,2-0,35 s), sin rebote.
- ¿? y ¡! siempre; números en cifras; ningún trozo de menos de 3 letras.

## 4 · Ritmo y cortes
- Sin silencios de más de 0,3 s; de cada frase repetida, siempre el ÚLTIMO intento.
- Cortes por minuto de las referencias: PENDIENTE

## 5 · Gráficos (motion graphics)
- Cantidad por defecto: equilibrado (4-6 en 40 s) · Piezas preferidas: PENDIENTE (palabra-clave, tarjeta, titular, lista, cifra, cta)
- Un gráfico por idea, disparado en su palabra; nada encima de la cara; logos reales (marca/logos/).

## 6 · Cámara
- Zoom continuo 1,00 → 1,04 y golpes suaves del 6-8 % en las palabras clave (máx. 12 %), con curva, anclados en la cara.

## 7 · Sonido
- Música: lofi a −24 dB de la voz · efectos suaves solo en momentos clave · máster −14 LUFS, pico < −1 dBTP.

## 8 · CTA
- PENDIENTE (p. ej. «Comenta *GUÍA* y te la envío», caja de comentario animada al final)

## Lecciones (cada corrección que pida el cliente, con su fecha)
- (vacío)
"""

LEEME = {
    "_kit": "Cosas comunes a todos los clientes: música, efectos y plantillas.\n",
    "_kit/musica": "Tu música (mp3/wav) para usar en cualquier reel: «usa la música de _kit/musica/xxx.mp3».\n",
    "_kit/efectos": "Tus efectos de sonido (wav). Si no pones ninguno, la skill los genera con SynthFlow.\n",
    "_kit/plantillas": "Escenas HTML de motion graphics que quieras reutilizar (copias de las de la skill, adaptadas).\n",
}
CLIENTE_LEEME = {
    "marca": "La marca de este cliente: Reglas-de-estilo.md, logos/, tipografias/ y referencias/.\n",
    "marca/logos": "Logos oficiales (mejor .svg o .png con fondo transparente). Nunca se recrean a mano.\n",
    "marca/tipografias": "Fuentes de la marca (.ttf, .otf, .woff2) con licencia para usarlas.\n",
    "marca/referencias": "3-5 reels o capturas que le gustan al cliente: de aquí sale su estilo.\n",
    "tomas": "Los vídeos grabados, tal cual salen de la cámara o del móvil. Nunca se modifican.\n",
    "reels": "Un proyecto por reel: AAAA-MM-DD · tema/. Dentro: proyecto.json, trabajo/ (se puede borrar al publicar), el FINAL, portada.png y textos.txt.\n",
}


def escribe(ruta, texto):
    if not os.path.exists(ruta):
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(texto)
        return True
    return False


def limpio(nombre):
    n = re.sub(r'[<>:"/\\|?*]+', " ", nombre).strip().rstrip(".")
    return re.sub(r"\s+", " ", n) or "sin nombre"


def crea_cliente(dest, cliente):
    c = os.path.join(dest, "Clientes", limpio(cliente))
    for sub, txt in CLIENTE_LEEME.items():
        d = os.path.join(c, *sub.split("/"))
        os.makedirs(d, exist_ok=True)
        escribe(os.path.join(d, "LEEME.txt"), txt)
    escribe(os.path.join(c, "CLAUDE.md"), CLIENTE_AGENTS.format(cliente=cliente))
    escribe(os.path.join(c, "marca", "Reglas-de-estilo.md"), REGLAS.format(cliente=cliente))
    return c


ap = argparse.ArgumentParser()
ap.add_argument("--dest", required=True, help="la carpeta «Reels con Claude» (se crea si no existe)")
ap.add_argument("--cliente", default=None, help="añade (o usa) este cliente")
ap.add_argument("--reel", default=None, help="crea la carpeta de un reel nuevo para --cliente (tema corto)")
ap.add_argument("--fecha", default=None, help="AAAA-MM-DD (por defecto, hoy)")
a = ap.parse_args()

dest = os.path.abspath(a.dest)
os.makedirs(os.path.join(dest, "Clientes"), exist_ok=True)
escribe(os.path.join(dest, "CLAUDE.md"), RAIZ_AGENTS)
for sub, txt in LEEME.items():
    d = os.path.join(dest, *sub.split("/"))
    os.makedirs(d, exist_ok=True)
    escribe(os.path.join(d, "LEEME.txt"), txt)
nuevo = not os.listdir(os.path.join(dest, "Clientes"))
if nuevo:
    crea_cliente(dest, "Mi marca")          # la primera vez, siempre tu propia marca
cliente = a.cliente or ("Mi marca" if nuevo or not a.reel else None)
cdir = crea_cliente(dest, cliente) if cliente else None
print(f"✓ carpeta lista → {dest}")
for c in sorted(os.listdir(os.path.join(dest, "Clientes"))):
    print(f"   Clientes/{c}/")
if a.reel:
    if not cdir:
        raise SystemExit("Para crear un reel di de qué cliente: --cliente \"Mi marca\"")
    fecha = a.fecha or datetime.date.today().isoformat()
    r = os.path.join(cdir, "reels", f"{fecha} · {limpio(a.reel)}")
    os.makedirs(os.path.join(r, "trabajo"), exist_ok=True)
    pj = os.path.join(r, "proyecto.json")
    escribe(pj, json.dumps({"cliente": cliente, "tema": a.reel, "fecha": fecha, "tomas": [], "resolucion": "1080", "graficos": "equilibrado",
                            "detras": False, "musica": "lofi", "red": "instagram", "cta": {"tipo": "comenta", "palabra": ""},
                            "asumido": []}, ensure_ascii=False, indent=1))
    print(f"✓ reel nuevo → {r}")
if cdir:
    print(f"\nAbre Claude Code en la carpeta del cliente: {cdir}")
    print("Deja las tomas en tomas/ y las referencias, logos y fuentes en marca/.")
