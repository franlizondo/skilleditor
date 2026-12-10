"""Escanea el equipo, instala lo que falta y hace la comprobación final. Solo usa la biblioteca estándar de Python, así que
funciona aunque no haya nada instalado.

  python instalar.py                  → mira el equipo y dice qué falta (no instala nada) · igual que --comprobar
  python instalar.py --json           → lo mismo en JSON (para la IA)
  python instalar.py --instalar       → instala lo que falte (pide permiso ANTES a la persona) y hace la prueba final
  python instalar.py --instalar --con-recorte   → además PyTorch + modelo de recorte (texto detrás de la cabeza, ~0,4-3 GB)
  python instalar.py --prueba         → solo la prueba final (render de 2 s con subtítulo y zoom, transcripción y LUFS)

Lo pesado va a la carpeta del kit (~/.editar-reels), nunca dentro de la skill:
  python/ (entorno de Python) · node/ (Playwright) · navegadores/ (Chromium, solo si no hay Chrome ni Edge) · modelos/ · kit.json
En Windows instala con winget; en Mac, con Homebrew. Tabla completa: docs/que-se-instala.md.
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.environ.get("REELS_KIT") or os.path.join(os.path.expanduser("~"), ".editar-reels")
OS = {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")
VENV = os.path.join(KIT, "python")
VENV_PY = os.path.join(VENV, "Scripts", "python.exe") if OS == "windows" else os.path.join(VENV, "bin", "python3")
NODE_DIR = os.path.join(KIT, "node")
NAV_DIR = os.path.join(KIT, "navegadores")
MOD_DIR = os.path.join(KIT, "modelos")
WHISPER = "large-v3-turbo"
WHISPER_DIR = os.path.join(MOD_DIR, f"whisper-{WHISPER}")
RVM = os.path.join(MOD_DIR, "rvm_resnet50_fp32.torchscript")
RVM_URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_resnet50_fp32.torchscript"
PIP_BASE = ["faster-whisper>=1.1", "numpy", "pillow", "opencv-python-headless<5"]

ap = argparse.ArgumentParser(description="Prepara el equipo para editar reels con Claude Code")
ap.add_argument("--json", action="store_true", help="salida en JSON")
ap.add_argument("--comprobar", action="store_true", help="solo mirar (no instala nada)")
ap.add_argument("--instalar", action="store_true", help="instalar lo que falte (con el permiso de la persona)")
ap.add_argument("--con-recorte", action="store_true", help="instalar también PyTorch y el modelo de recorte (texto detrás de la cabeza)")
ap.add_argument("--sin-aceleracion", action="store_true", help="no instalar la aceleración NVIDIA / Apple para Whisper")
ap.add_argument("--prueba", action="store_true", help="solo la prueba final")
ap.add_argument("--sin-prueba", action="store_true", help="no hacer la prueba final")
a = ap.parse_args()


def run(cmd, timeout=60, env=None, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd, encoding="utf-8", errors="replace",
                           shell=(OS == "windows" and os.path.basename(str(cmd[0])).lower() in ("npm", "npx", "npm.cmd", "npx.cmd")))
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as e:
        return -1, str(e)


def say(txt=""):
    if not a.json:
        print(txt, flush=True)


# ------------------------------------------------------------------------------------------------ rutas que winget/brew añaden
EXTRA_PATH = []
if OS == "windows":
    loc = os.environ.get("LOCALAPPDATA", "")
    EXTRA_PATH += [os.path.join(loc, "Microsoft", "WinGet", "Links"), r"C:\Program Files\nodejs", os.path.join(loc, "Programs", "Python", "Python312"),
                   os.path.join(loc, "Programs", "Python", "Python312", "Scripts")]
    pk = os.path.join(loc, "Microsoft", "WinGet", "Packages")
    if os.path.isdir(pk):
        for d in os.listdir(pk):
            if d.lower().startswith("gyan.ffmpeg"):
                for raiz, dirs, fich in os.walk(os.path.join(pk, d)):
                    if "ffmpeg.exe" in fich:
                        EXTRA_PATH.append(raiz)
                        break
elif OS == "mac":
    EXTRA_PATH += ["/opt/homebrew/bin", "/usr/local/bin"]
for d in EXTRA_PATH:
    if os.path.isdir(d) and d not in os.environ.get("PATH", ""):
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + d


def which(n):
    return shutil.which(n)


# ------------------------------------------------------------------------------------------------ escaneo
def escanear():
    eq = {"sistema": "", "arquitectura": platform.machine(), "cpu": "", "nucleos": os.cpu_count(), "grafica": "", "nvidia": False,
          "apple_silicon": False, "disco_libre_gb": 0, "ram_gb": None}
    if OS == "windows":
        rel = platform.release()
        try:
            if int(platform.version().split(".")[-1]) >= 22000:
                rel = "11"
        except Exception:
            pass
        eq["sistema"] = f"Windows {rel}"
        c, o = run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Select-Object -First 1).Name; "
                    "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB)"], timeout=30)
        if c == 0:
            lin = [x.strip() for x in o.splitlines() if x.strip()]
            eq["cpu"] = lin[0] if lin else ""
            if len(lin) > 1 and lin[1].isdigit():
                eq["ram_gb"] = int(lin[1])
    elif OS == "mac":
        eq["sistema"] = f"macOS {platform.mac_ver()[0]}"
        c, o = run(["sysctl", "-n", "machdep.cpu.brand_string"])
        eq["cpu"] = o if c == 0 else ""
        c, o = run(["sysctl", "-n", "hw.memsize"])
        if c == 0 and o.isdigit():
            eq["ram_gb"] = round(int(o) / 2 ** 30)
        eq["apple_silicon"] = platform.machine() == "arm64"
        if eq["apple_silicon"]:
            eq["grafica"] = f"Apple silicon ({eq['cpu']})"
    else:
        eq["sistema"] = f"{platform.system()} {platform.release()}"
    c, o = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"])
    if c == 0 and o:
        eq["grafica"] = o.splitlines()[0].strip()
        eq["nvidia"] = True
    if not eq["grafica"]:
        eq["grafica"] = "sin tarjeta NVIDIA (se usa el procesador)"
    try:
        eq["disco_libre_gb"] = round(shutil.disk_usage(os.path.expanduser("~")).free / 1e9)
    except Exception:
        pass
    return eq


def version_py(exe):
    c, o = run([exe, "-c", "import sys,platform;print('%d.%d.%d' % sys.version_info[:3]);print(platform.machine())"], timeout=30)
    if c != 0:
        return None
    v = o.splitlines()[0].strip()
    return tuple(int(x) for x in v.split("."))


def pythons():
    """Pythons del equipo: (ruta, versión, tiene_torch_cuda)."""
    cand = [sys.executable]
    if OS == "windows":
        c, o = run(["py", "-0p"])
        if c == 0:
            cand += [l.split()[-1] for l in o.splitlines() if l.strip().lower().endswith(".exe")]
    cand += [which(n) for n in ("python3.12", "python3.11", "python3.10", "python3.13", "python3", "python")]
    if OS == "mac":
        cand += ["/opt/homebrew/bin/python3.12", "/opt/homebrew/bin/python3.11", "/usr/local/bin/python3.12"]
    out, vistos = [], set()
    for p in cand:
        if not p or not os.path.isfile(p) or "WindowsApps" in p:
            continue
        k = os.path.normcase(os.path.realpath(p))
        if k in vistos or os.path.normcase(os.path.realpath(VENV_PY)) == k:
            continue
        vistos.add(k)
        v = version_py(p)
        if v:
            out.append({"ruta": p, "version": v})
    return out


def base_python(lista):
    """El mejor Python para crear el entorno del kit: 3.10-3.12 (3.13 si no hay otro). Si uno ya tiene PyTorch, ese (se reutiliza)."""
    buenos = [p for p in lista if (3, 10) <= p["version"][:2] <= (3, 13)]
    for p in buenos:
        c, o = run([p["ruta"], "-c", "import torch;print(torch.cuda.is_available())"], timeout=90)
        p["torch"] = c == 0
        p["torch_cuda"] = c == 0 and o.strip().endswith("True")
    orden = sorted(buenos, key=lambda p: (not p.get("torch_cuda"), not p.get("torch"), p["version"][:2] == (3, 13), -p["version"][1]))
    return orden[0] if orden else None


def paquetes_kit():
    if not os.path.isfile(VENV_PY):
        return {}
    code = ("import importlib.util as u, json\n"
            "def f(m):\n try: return bool(u.find_spec(m))\n except Exception: return False\n"   # nvidia.* falla si no existe «nvidia»
            "r={m: f(m) for m in ['faster_whisper','numpy','PIL','cv2','torch','mlx_whisper','nvidia.cudnn','nvidia.cublas']}\n"
            "try:\n import torch; r['torch_cuda']=torch.cuda.is_available()\nexcept Exception: r['torch_cuda']=False\n"
            "print(json.dumps(r))")
    c, o = run([VENV_PY, "-c", code], timeout=120)
    try:
        return json.loads(o.splitlines()[-1]) if c == 0 else {}
    except Exception:
        return {}


def chrome():
    loc = os.environ.get("LOCALAPPDATA") or ""
    for r in (os.environ.get("CHROME_PATH"), "C:/Program Files/Google/Chrome/Application/chrome.exe",
              "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe", os.path.join(loc, "Google/Chrome/Application/chrome.exe"),
              "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              "/Applications/Chromium.app/Contents/MacOS/Chromium", "/usr/bin/google-chrome", "/usr/bin/chromium"):
        if r and os.path.isfile(r):
            return r
    return None


def chromium_kit():
    if not os.path.isdir(NAV_DIR):
        return None
    for raiz, dirs, fich in os.walk(NAV_DIR):
        for f in fich:
            if f.lower() in ("chrome.exe", "chromium", "chrome", "headless_shell.exe", "headless_shell"):
                return os.path.join(raiz, f)
    return None


def estado():
    eq = escanear()
    items = []

    def add(id_, nombre, ok, detalle, obligatorio, tamano, para, como=""):
        items.append({"id": id_, "nombre": nombre, "ok": bool(ok), "detalle": detalle, "obligatorio": obligatorio, "tamano": tamano,
                      "para": para, "como": "" if ok else como})

    gestor = "winget" if OS == "windows" else "brew" if OS == "mac" else "apt"
    hay_gestor = bool(which(gestor))
    if OS in ("windows", "mac"):
        add("gestor", "winget" if OS == "windows" else "Homebrew", hay_gestor, which(gestor) or "no está", True, "—",
            "instalar ffmpeg, Node y Python",
            "viene con Windows 10/11 (App Installer de la Microsoft Store)" if OS == "windows" else
            'instálalo tú en la Terminal: /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')
    ff = which("ffmpeg")
    c, o = run(["ffmpeg", "-version"]) if ff else (1, "")
    add("ffmpeg", "ffmpeg", ff and c == 0 and which("ffprobe"), (o.splitlines()[0][:60] if c == 0 else "no está"), True, "~100 MB",
        "cortar, montar y medir el vídeo y el audio", "winget install Gyan.FFmpeg" if OS == "windows" else "brew install ffmpeg")
    nd = which("node")
    c, o = run(["node", "--version"]) if nd else (1, "")
    mayor = int(o.lstrip("v").split(".")[0]) if c == 0 and o.startswith("v") else 0
    add("node", "Node.js 18 o más", mayor >= 18, o if c == 0 else "no está", True, "~80 MB", "dibujar subtítulos, gráficos y música",
        "winget install OpenJS.NodeJS.LTS" if OS == "windows" else "brew install node")
    lista = pythons()
    base = base_python(lista)
    add("python", "Python 3.10-3.13", base is not None,
        f"{'.'.join(map(str, base['version']))} · {base['ruta']}" + (" (con PyTorch)" if base.get("torch") else "") if base else
        "no hay un Python 3.10-3.13" + (f" (hay {', '.join('.'.join(map(str, p['version'][:2])) for p in lista)})" if lista else ""),
        True, "~100 MB", "los scripts de la skill", "winget install Python.Python.3.12" if OS == "windows" else "brew install python@3.12")
    pk = paquetes_kit()
    add("entorno", "Entorno de Python del kit", os.path.isfile(VENV_PY), VENV_PY if os.path.isfile(VENV_PY) else "sin crear", True, "—",
        "que los paquetes de la skill no choquen con otros programas", "lo crea este instalador")
    falta_pip = [p for p, m in (("faster-whisper", "faster_whisper"), ("numpy", "numpy"), ("pillow", "PIL"), ("opencv-python-headless", "cv2"))
                 if not pk.get(m)]
    add("paquetes", "Paquetes de Python (faster-whisper, numpy, pillow, opencv)", pk and not falta_pip,
        "instalados" if pk and not falta_pip else ("faltan: " + ", ".join(falta_pip) if pk else "sin entorno"), True, "~350 MB",
        "transcribir, analizar la voz, detectar la cara y montar", "pip (lo hace este instalador)")
    if eq["nvidia"] and OS == "windows":
        acel = pk.get("torch_cuda") or (pk.get("nvidia.cudnn") and pk.get("nvidia.cublas"))
        add("aceleracion", "Aceleración NVIDIA para Whisper (cuBLAS + cuDNN)", acel, "lista" if acel else "no instalada", False, "~1,2 GB",
            "transcribir 5-10 veces más rápido con tu tarjeta", "pip install nvidia-cublas-cu12 nvidia-cudnn-cu12")
    if eq["apple_silicon"]:
        add("aceleracion", "Aceleración Apple (mlx-whisper)", pk.get("mlx_whisper"), "lista" if pk.get("mlx_whisper") else "no instalada",
            False, "~100 MB", "transcribir más rápido con la GPU del Mac", "pip install mlx-whisper")
    mod_ok = os.path.isfile(os.path.join(WHISPER_DIR, "model.bin"))
    add("whisper", f"Modelo de Whisper ({WHISPER})", mod_ok, WHISPER_DIR if mod_ok else "sin descargar", True, "~1,6 GB",
        "entender lo que dices, palabra a palabra", "lo descarga este instalador")
    pw = os.path.isdir(os.path.join(NODE_DIR, "node_modules", "playwright"))
    add("playwright", "Playwright (Chrome sin ventana)", pw, os.path.join(NODE_DIR, "node_modules", "playwright") if pw else "sin instalar",
        True, "~10 MB", "fotografiar los subtítulos y gráficos fotograma a fotograma", "npm install playwright (lo hace este instalador)")
    ch = chrome() or chromium_kit()
    add("navegador", "Chrome, Edge o Chromium", ch, ch or "no hay", True, "~170 MB (Chromium)", "Playwright dibuja con él",
        "npx playwright install chromium (lo hace este instalador)")
    tiene_torch = pk.get("torch")
    rvm_ok = os.path.isfile(RVM) and os.path.getsize(RVM) > 50e6
    add("recorte", "Recorte de la persona (PyTorch + modelo RVM)", tiene_torch and rvm_ok,
        ("listo" if tiene_torch and rvm_ok else ("falta PyTorch" if not tiene_torch else "falta el modelo RVM")), False,
        ("~3 GB" if eq["nvidia"] else "~0,4 GB") + " + 100 MB", "poner texto DETRÁS de tu cabeza (opcional)",
        "python instalar.py --instalar --con-recorte")
    add("disco", "Espacio libre", eq["disco_libre_gb"] >= 10, f"{eq['disco_libre_gb']} GB libres", True, "≥ 10 GB",
        "el kit (~2-5 GB) y los archivos de trabajo de cada reel (~1-3 GB)", "libera espacio")
    # recomendación
    if eq["nvidia"]:
        perfil, res, nota = "rápido", "1080", "Tarjeta NVIDIA: 1080p va muy rápido y 4K también va bien si lo eliges."
    elif eq["apple_silicon"]:
        perfil, res, nota = "medio", "1080", "Mac con Apple silicon: 1080p recomendado (4K tarda bastante más)."
    else:
        perfil, res, nota = "lento", "1080", "Sin tarjeta gráfica: usa 1080p. El recorte de la persona por procesador es lento: mejor sin texto detrás de la cabeza."
    oblig = [i for i in items if i["obligatorio"] and not i["ok"]]
    return {"equipo": eq, "items": items, "listo": not oblig, "faltan": [i["nombre"] for i in oblig],
            "opcional_falta": [i["nombre"] for i in items if not i["obligatorio"] and not i["ok"]],
            "perfil": perfil, "resolucion_recomendada": res, "nota": nota, "kit": KIT, "skill": SKILL, "python_kit": VENV_PY,
            "base_python": base}


def informe(e):
    eq = e["equipo"]
    say(f"\nEquipo: {eq['sistema']} · {eq['cpu'] or eq['arquitectura']} · {eq['nucleos']} hilos"
        + (f" · {eq['ram_gb']} GB de RAM" if eq.get("ram_gb") else "") + f" · {eq['grafica']} · {eq['disco_libre_gb']} GB libres")
    for i in e["items"]:
        marca = "✓" if i["ok"] else ("✗" if i["obligatorio"] else "○")
        say(f"  {marca} {i['nombre']:<55} {i['detalle']}")
        if not i["ok"]:
            say(f"      para: {i['para']} · {'OBLIGATORIO' if i['obligatorio'] else 'opcional'} · {i['tamano']}" + (f" · cómo: {i['como']}" if i['como'] else ""))
    say(f"\nPerfil {e['perfil'].upper()} · recomiendo {e['resolucion_recomendada']} · {e['nota']}")


# ------------------------------------------------------------------------------------------------ instalación
def paso(txt):
    say(f"\n▶ {txt}")


def instala_sistema(nombre, winget_id, brew):
    if OS == "windows":
        if not which("winget"):
            raise RuntimeError("no está winget (App Installer). Instálalo desde la Microsoft Store y vuelve a lanzar esto.")
        c, o = run(["winget", "install", "--id", winget_id, "-e", "--silent", "--accept-source-agreements", "--accept-package-agreements"],
                   timeout=1800)
        if c != 0 and "already installed" not in o.lower() and "ya está instalado" not in o.lower() and "no se encontró ninguna actualización" not in o.lower():
            raise RuntimeError(f"winget no pudo instalar {nombre}: {o[-300:]}")
    elif OS == "mac":
        if not which("brew"):
            raise RuntimeError('falta Homebrew. Instálalo tú en la Terminal con: /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')
        c, o = run(["brew", "install", *brew.split()], timeout=3600)
        if c != 0 and "already installed" not in o:
            raise RuntimeError(f"brew no pudo instalar {nombre}: {o[-300:]}")
    else:
        raise RuntimeError(f"instala {nombre} con el gestor de paquetes de tu Linux")
    # winget/brew no actualizan el PATH de esta sesión: se busca en sus carpetas
    for d in EXTRA_PATH + ([r"C:\Program Files\nodejs"] if OS == "windows" else []):
        if os.path.isdir(d) and d not in os.environ["PATH"]:
            os.environ["PATH"] += os.pathsep + d
    if OS == "windows":
        pk = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
        if os.path.isdir(pk):
            for d in os.listdir(pk):
                if d.lower().startswith("gyan.ffmpeg"):
                    for raiz, dirs, fich in os.walk(os.path.join(pk, d)):
                        if "ffmpeg.exe" in fich and raiz not in os.environ["PATH"]:
                            os.environ["PATH"] += os.pathsep + raiz


def pip(*args, timeout=3600):
    c, o = run([VENV_PY, "-m", "pip", "install", "--disable-pip-version-check", *args], timeout=timeout)
    if c != 0:
        raise RuntimeError(f"pip no pudo instalar {' '.join(args)}: {o[-400:]}")


def instalar(e):
    eq = e["equipo"]
    hechos, errores = [], []
    ok = {i["id"]: i["ok"] for i in e["items"]}

    def intenta(nombre, f):
        try:
            paso(nombre)
            t0 = time.time()
            f()
            hechos.append(nombre)
            say(f"  ✓ {nombre} ({time.time() - t0:.0f} s)")
        except Exception as ex:
            errores.append(f"{nombre}: {ex}")
            say(f"  ✗ {nombre}: {ex}")

    if not ok.get("ffmpeg"):
        intenta("ffmpeg", lambda: instala_sistema("ffmpeg", "Gyan.FFmpeg", "ffmpeg"))
    if not ok.get("node"):
        intenta("Node.js", lambda: instala_sistema("Node.js", "OpenJS.NodeJS.LTS", "node"))
    base = e.get("base_python")
    if not base and not os.path.isfile(VENV_PY):
        intenta("Python 3.12", lambda: instala_sistema("Python 3.12", "Python.Python.3.12", "python@3.12"))
        base = base_python(pythons())
    os.makedirs(KIT, exist_ok=True)
    if not os.path.isfile(VENV_PY):
        def crea_venv():
            if not base:
                raise RuntimeError("no encuentro un Python 3.10-3.13 después de instalarlo: cierra y abre la terminal y vuelve a lanzar esto")
            args = [base["ruta"], "-m", "venv"] + (["--system-site-packages"] if base.get("torch") else []) + [VENV]
            c, o = run(args, timeout=600)
            if c != 0:
                raise RuntimeError(o[-300:])
            run([VENV_PY, "-m", "pip", "install", "--disable-pip-version-check", "-U", "pip"], timeout=600)
        intenta("Entorno de Python del kit" + (" (reutiliza el PyTorch que ya tienes)" if base and base.get("torch") else ""), crea_venv)
    if os.path.isfile(VENV_PY):
        pk = paquetes_kit()
        falta = [p for p, m in (("faster-whisper>=1.1", "faster_whisper"), ("numpy", "numpy"), ("pillow", "PIL"),
                                ("opencv-python-headless<5", "cv2")) if not pk.get(m)]
        if falta:
            intenta("Paquetes de Python: " + ", ".join(falta), lambda: pip(*falta))
        if not a.sin_aceleracion:
            if eq["nvidia"] and OS == "windows" and not pk.get("torch_cuda") and not (pk.get("nvidia.cudnn") and pk.get("nvidia.cublas")):
                intenta("Aceleración NVIDIA para Whisper (cuBLAS + cuDNN, ~1,2 GB)", lambda: pip("nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*"))
            if eq["apple_silicon"] and not pk.get("mlx_whisper"):
                intenta("Aceleración Apple para Whisper (mlx-whisper)", lambda: pip("mlx-whisper"))
        if not os.path.isfile(os.path.join(WHISPER_DIR, "model.bin")):
            def baja_whisper():
                os.makedirs(MOD_DIR, exist_ok=True)
                code = ("import sys\nfrom faster_whisper.utils import download_model\n"
                        f"download_model({WHISPER!r}, output_dir={WHISPER_DIR!r})\nprint('ok')")
                c, o = run([VENV_PY, "-c", code], timeout=7200)
                if c != 0 or not os.path.isfile(os.path.join(WHISPER_DIR, "model.bin")):
                    raise RuntimeError(o[-400:])
            intenta(f"Modelo de Whisper {WHISPER} (~1,6 GB, tarda unos minutos)", baja_whisper)
    if not ok.get("playwright"):
        def pw():
            os.makedirs(NODE_DIR, exist_ok=True)
            pj = os.path.join(NODE_DIR, "package.json")
            if not os.path.isfile(pj):
                open(pj, "w", encoding="utf-8").write(json.dumps({"name": "editar-reels-kit", "private": True, "version": "1.0.0"}, indent=1))
            npm = which("npm") or which("npm.cmd") or "npm"
            c, o = run([npm, "install", "--no-audit", "--no-fund", "playwright@1"], timeout=1800, cwd=NODE_DIR)
            if c != 0:
                raise RuntimeError(o[-400:])
        intenta("Playwright (en la carpeta del kit)", pw)
    if not (chrome() or chromium_kit()):
        def chromium():
            npx = which("npx") or which("npx.cmd") or "npx"
            env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAV_DIR)
            c, o = run([npx, "playwright", "install", "chromium"], timeout=3600, env=env, cwd=NODE_DIR)
            if c != 0:
                raise RuntimeError(o[-400:])
        intenta("Chromium para Playwright (~170 MB)", chromium)
    if a.con_recorte and os.path.isfile(VENV_PY):
        pk = paquetes_kit()
        if not pk.get("torch"):
            if eq["nvidia"]:
                cmd = ["torch", "--index-url", "https://download.pytorch.org/whl/cu128"]
            elif OS == "windows":
                cmd = ["torch", "--index-url", "https://download.pytorch.org/whl/cpu"]
            else:
                cmd = ["torch"]
            intenta("PyTorch para el recorte" + (" con CUDA (~3 GB)" if eq["nvidia"] else " (~0,4 GB)"), lambda: pip(*cmd, timeout=7200))
        if not (os.path.isfile(RVM) and os.path.getsize(RVM) > 50e6):
            def rvm():
                os.makedirs(MOD_DIR, exist_ok=True)
                urllib.request.urlretrieve(RVM_URL, RVM + ".part")
                os.replace(RVM + ".part", RVM)
            intenta("Modelo de recorte RVM (~100 MB, licencia GPL-3.0)", rvm)
    guarda_kit()
    return hechos, errores


def guarda_kit():
    if not os.path.isdir(KIT):
        return
    rutas = sorted({os.path.dirname(p) for p in (which("ffmpeg"), which("ffprobe"), which("node")) if p})
    k = {"version": 1, "fecha": time.strftime("%Y-%m-%d %H:%M"), "skill": SKILL, "python": VENV_PY if os.path.isfile(VENV_PY) else None,
         "node_modules": os.path.join(NODE_DIR, "node_modules"), "chrome": chrome() or chromium_kit(),
         "whisper": WHISPER_DIR if os.path.isfile(os.path.join(WHISPER_DIR, "model.bin")) else None,
         "rvm": RVM if os.path.isfile(RVM) else None, "rutas": rutas, "ffmpeg": which("ffmpeg"), "node": which("node")}
    try:
        open(os.path.join(KIT, "kit.json"), "w", encoding="utf-8").write(json.dumps(k, ensure_ascii=False, indent=1))
    except Exception:
        pass


# ------------------------------------------------------------------------------------------------ prueba final
def prueba():
    if not os.path.isfile(VENV_PY):
        return {"ok": False, "fallos": ["no hay entorno de Python del kit: lanza instalar.py --instalar"]}
    script = os.path.join(SKILL, "scripts", "prueba_equipo.py")
    say("\n▶ Prueba final: render de 2 s con subtítulo y zoom, transcripción y volumen (−14 LUFS)…")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", REELS_DENTRO="1")
    c, o = run([VENV_PY, script, "--json"], timeout=1800, env=env)
    try:
        j = json.loads(o[o.index("{"):o.rindex("}") + 1])
    except Exception:
        j = {"ok": False, "fallos": [f"la prueba no terminó (código {c}): {o[-500:]}"]}
    for p in j.get("pasos", []):
        say(f"  {'✓' if p['ok'] else '✗'} {p['nombre']}: {p['detalle']}")
    return j


# ------------------------------------------------------------------------------------------------ main
if a.prueba:
    r = prueba()
    say("\n✓ Equipo listo" if r.get("ok") else "\n✗ La prueba ha fallado: " + "; ".join(r.get("fallos", [])))
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r.get("ok") else 1)

e = estado()
salida = {"modo": "instalar" if a.instalar else "comprobar", **{k: v for k, v in e.items() if k != "base_python"}}
if a.instalar:
    informe(e)
    hechos, errores = instalar(e)
    e = estado()
    salida.update({k: v for k, v in e.items() if k != "base_python"}, instalado=hechos, errores_instalacion=errores)
    informe(e)
else:
    informe(e)
if e["listo"] and not a.sin_prueba:
    guarda_kit()
    r = prueba()
    salida["prueba"] = r
    salida["listo"] = bool(r.get("ok"))
    if not r.get("ok"):
        salida["faltan"] = salida.get("faltan", []) + ["la prueba final: " + "; ".join(r.get("fallos", []))]
if a.json:
    print(json.dumps(salida, ensure_ascii=False, indent=1, default=str))
else:
    if salida["listo"]:
        say("\n✓ Equipo listo")
    else:
        say("\n✗ Aún falta: " + ", ".join(salida["faltan"]))
        if not a.instalar:
            say("  Para instalarlo (con tu permiso): python \"" + os.path.abspath(__file__) + "\" --instalar")
sys.exit(0 if salida["listo"] else 2)
