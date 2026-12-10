"""Arranque común de los scripts: si este Python no es el del kit (~/.editar-reels/python), vuelve a lanzar el script con él.

Así da igual con qué «python» los llame la IA (el del sistema, py, python3…): siempre usan el entorno que preparó instalar.py,
con faster-whisper, numpy, pillow y opencv. Si el kit aún no está instalado, sigue con este Python (y el script avisará si
le falta algo).
"""
import os
import subprocess
import sys

for _s in (sys.stdout, sys.stderr):   # la consola de Windows no es UTF-8 por defecto (→, ×, ñ, ✓…)
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _python_kit():
    base = os.environ.get("REELS_KIT") or os.path.join(os.path.expanduser("~"), ".editar-reels")
    for r in (os.path.join(base, "python", "Scripts", "python.exe"), os.path.join(base, "python", "bin", "python3"),
              os.path.join(base, "python", "bin", "python")):
        if os.path.isfile(r):
            return r
    return None


_k = _python_kit()
if _k and not os.environ.get("REELS_DENTRO") and os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(os.path.abspath(_k)):
    _env = dict(os.environ, REELS_DENTRO="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        _r = subprocess.run([_k, os.path.abspath(sys.argv[0]), *sys.argv[1:]], env=_env)
        sys.exit(_r.returncode)
    except KeyboardInterrupt:
        sys.exit(130)
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
