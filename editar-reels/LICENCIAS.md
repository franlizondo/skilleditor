# Licencias de lo que trae (y de lo que descarga) la skill

Esta carpeta es la adaptación a Claude Code de la skill gratuita `editar-reels-codex` de **Viegas Estudio**. La autoría y las
condiciones de abajo son las del original; la adaptación solo cambia las instrucciones para el agente y la carpeta del kit.

## Dentro del zip
| Qué | Licencia | Dónde |
|---|---|---|
| Scripts, escenas, motor de motion, plantillas, guías y SynthFlow | © Viegas Estudio. Uso libre en tus vídeos y en los de tus clientes; no se revende ni se redistribuye como producto propio | `scripts/`, `motion/`, `synthflow/`, `docs/` |
| three.js r170 y sus addons | MIT | `motion/motor/vendor/LICENSE-three.txt` |
| Fuentes: Inter, Inter Tight, Bricolage Grotesque, Figtree, Sora, Fraunces, Syne, Nunito, Archivo Black, Cormorant Garamond, JetBrains Mono, Instrument Serif | SIL Open Font License 1.1 | `motion/motor/fuentes/licencias/` |
| Logos de marcas (Claude, YouTube, Instagram, TikTok, Gmail) | marcas de sus dueños: solo para referirse a ellas | `motion/motor/logos/LICENCIAS.txt` |
| Vídeos de muestra de las tarjetas (`motion/ejemplos/escenas/vid/`) | generados con ffmpeg, libres | — |
| Música y efectos que genera SynthFlow | originales (se componen al momento): puedes usarlos sin pagar derechos | — |

No incluye fuentes de Apple (SF Pro, SF Compact…) ni fuentes de pago. Si quieres otra, usa una con licencia libre (Google Fonts)
o una de la marca de tu cliente con su licencia.

## Lo que descarga `scripts/instalar.py` (fuera del zip, en `~/.editar-reels`)
| Qué | Licencia |
|---|---|
| ffmpeg (Gyan / Homebrew) | LGPL / GPL según la compilación |
| Node.js | MIT |
| Python | PSF |
| faster-whisper · CTranslate2 | MIT |
| Modelo Whisper large-v3-turbo (OpenAI, convertido por Systran) | MIT |
| numpy · pillow · OpenCV | BSD · HPND (MIT-CMU) · Apache 2.0 |
| Playwright · Chromium | Apache 2.0 · BSD |
| cuBLAS / cuDNN de NVIDIA (opcional) | licencia de NVIDIA (uso gratuito) |
| mlx-whisper (opcional, Mac) | MIT |
| PyTorch (opcional) | BSD |
| Modelo RobustVideoMatting `rvm_resnet50_fp32.torchscript` (opcional) | **GPL-3.0**: se descarga aparte, de su página oficial, y no va dentro de la skill |
