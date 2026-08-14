// anibook desktop shell (Electron). Starts the Python backend, then opens a
// native window onto the React app it serves at /app/.
const { app, BrowserWindow, shell } = require('electron')
const { spawn } = require('child_process')
const path = require('path')
const http = require('http')

const PORT = process.env.ANIBOOK_PORT || '8765'
const ROOT = path.join(__dirname, '..')          // .../blah
let backend = null
let win = null

// This machine's GPU stack glitches (VA-API init fails; mpv corrupted too).
// The UI is lightweight, so render on the CPU for rock-solid stability.
app.disableHardwareAcceleration()

function startBackend() {
  backend = spawn('python3', [path.join(ROOT, 'anibook_web.py')], {
    env: { ...process.env, ANIBOOK_PORT: PORT, ANIBOOK_NO_BROWSER: '1' },
    stdio: 'ignore',
  })
  backend.on('exit', () => { backend = null })
}

function waitForServer(cb, tries = 60) {
  const ping = () => http.get(`http://127.0.0.1:${PORT}/api/status`, (r) => {
    r.resume(); cb()
  }).on('error', () => {
    if (--tries <= 0) return cb()
    setTimeout(ping, 250)
  })
  ping()
}

function createWindow() {
  win = new BrowserWindow({
    width: 1200, height: 800, minWidth: 940, minHeight: 620,
    backgroundColor: '#0a0b10',
    autoHideMenuBar: true,
    title: 'anibook',
    webPreferences: { contextIsolation: true },
  })
  win.loadURL(`http://127.0.0.1:${PORT}/app/`)
  // open external links (book reader, etc.) in the system browser, not in-app
  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })
  win.on('closed', () => { win = null })
}

app.whenReady().then(() => {
  startBackend()
  waitForServer(createWindow)
  app.on('activate', () => { if (!win) createWindow() })
})

function shutdown() { if (backend) try { backend.kill() } catch {} }
app.on('window-all-closed', () => { shutdown(); app.quit() })
app.on('quit', shutdown)
process.on('exit', shutdown)
