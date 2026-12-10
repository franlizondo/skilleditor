// musica.cjs · editar-reels · SynthFlow sin ventana: genera la MÚSICA de fondo o los EFECTOS en WAV, sin descargar nada.
//
//   node musica.cjs music lofi 40 "trabajo/musica.wav"     (géneros: lofi | synthwave · duración en segundos)
//   node musica.cjs sfx "trabajo/sfx"                       (whoosh, impact, riser, uiclick, glitch, braaam)
//
// Usa el Playwright del kit (~/.editar-reels/node, lo instala scripts/instalar.py) y Chrome, Edge o el Chromium del kit.
// La música es original (la compone SynthFlow con números al azar), así que no tiene derechos de autor de nadie.
const fs = require("fs");
const os = require("os");
const path = require("path");
const { createRequire } = require("module");

const KIT = process.env.REELS_KIT || path.join(os.homedir(), ".editar-reels");
if (!process.env.PLAYWRIGHT_BROWSERS_PATH && fs.existsSync(path.join(KIT, "navegadores"))) process.env.PLAYWRIGHT_BROWSERS_PATH = path.join(KIT, "navegadores");
let chromium = null;
for (const base of [path.join(KIT, "node", "package.json"), path.join(process.cwd(), "package.json")]) {
  try { ({ chromium } = createRequire(base)("playwright")); break; } catch (e) {}
}
if (!chromium) { console.error("Falta Playwright. Prepara el equipo: python \"<skill>/scripts/instalar.py\" --instalar"); process.exit(1); }
const STUDIO = path.resolve(__dirname, "..", "synthflow", "synthflow.html");
const chrome = [
  process.env.CHROME_PATH,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
  process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "Google/Chrome/Application/chrome.exe"),
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
  "/usr/bin/google-chrome", "/usr/bin/chromium",
].filter(Boolean).find((p) => fs.existsSync(p));

const [mode = "music", ...rest] = process.argv.slice(2);

(async () => {
  let browser;
  try { browser = await chromium.launch({ executablePath: chrome, args: ["--autoplay-policy=no-user-gesture-required"] }); }
  catch (e) {
    const m = String((e && e.message) || e);
    if ((e && e.code === "EPERM") || /EPERM|platform_channel|Acceso denegado|Access is denied|crashpad|browser has been closed|exitCode=/i.test(m)) {
      console.error("\n✗ CHROME BLOQUEADO POR EL SANDBOX: Chrome sin ventana no puede abrirse aquí (suele ser el sandbox de Bash de Claude Code). Vuelve a lanzar ESTA MISMA orden fuera del sandbox pidiendo permiso a la persona (Bash con dangerouslyDisableSandbox; motivo: abrir Chrome sin ventana para dibujar los gráficos y la música). No escribas otro renderizador ni copies archivos de otro reel."); process.exit(4);
    }
    throw e;
  }
  const page = await browser.newPage();
  page.on("pageerror", (e) => console.error("Error en SynthFlow:", e.message));
  await page.goto("file:///" + STUDIO.replace(/\\/g, "/"), { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1500);
  await page.evaluate(() => {
    window.__toB64 = async (blob) => {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      let s = "";
      for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
      return btoa(s);
    };
  });
  if (mode === "music") {
    const [genre = "lofi", secs = "40", out = "musica.wav"] = rest;
    const b64 = await page.evaluate(async ([genre, secs]) => {
      selectGenre(genre);
      const buf = await renderProceduralTrackOffline(Number(secs), 48000);
      return window.__toB64(encodeAudioBufferToWAV(buf, 16, false, true));
    }, [genre, secs]);
    fs.mkdirSync(path.dirname(path.resolve(out)), { recursive: true });
    fs.writeFileSync(path.resolve(out), Buffer.from(b64, "base64"));
    console.log(`✓ música ${genre} · ${secs} s → ${path.resolve(out)}`);
  } else if (mode === "sfx") {
    const dir = path.resolve(rest[0] || "sfx");
    fs.mkdirSync(dir, { recursive: true });
    for (const type of ["whoosh", "impact", "riser", "uiclick", "glitch", "braaam"]) {
      // el estudio entrega el WAV con downloadBlob: se intercepta para no descargar nada
      const b64 = await page.evaluate(async (type) => {
        let captured = null;
        const original = window.downloadBlob;
        window.downloadBlob = (blob) => { captured = blob; };
        try { await downloadSingleSFX(type); } finally { window.downloadBlob = original; }
        return captured ? window.__toB64(captured) : null;
      }, type);
      if (!b64) { console.error("No se pudo generar", type); continue; }
      fs.writeFileSync(path.join(dir, type + ".wav"), Buffer.from(b64, "base64"));
      console.log("✓ efecto →", path.join(dir, type + ".wav"));
    }
  } else {
    console.error("Modo desconocido. Usa: music | sfx");
    process.exitCode = 1;
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
