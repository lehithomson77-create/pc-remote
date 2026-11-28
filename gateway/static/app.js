// PC Remote web UI: login, PC status / wake, remote screen (noVNC), shortcuts.
const $ = (id) => document.getElementById(id);
const inApp = !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.pcremote);

const KEY = { Esc: 0xff1b, Tab: 0xff09, Enter: 0xff0d, Backspace: 0xff08, Super: 0xffeb };

let rfb = null;
let keysyms = null;
let shortcuts = [];
let pollTimer = null;
let fitMode = true;

// ---------- helpers ----------
class AuthError extends Error {}

async function api(method, path, body) {
  const opts = { method, credentials: "same-origin", headers: {} };
  if (method === "POST") {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body || {});
  }
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (_) { /* empty */ }
  if (res.status === 401 && path !== "/api/login") throw new AuthError("Please log in");
  if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
  return data;
}

function show(section) {
  for (const id of ["login", "status", "remote"]) $(id).hidden = id !== section;
}

let toastTimer = null;
function toast(msg, isError = false) {
  const t = $("toast");
  t.textContent = msg;
  t.className = isError ? "error" : "";
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 3500);
}

// A bottom sheet with buttons. items: [{label, danger, run}]
function sheet(title, items) {
  $("sheet-title").textContent = title;
  const box = $("sheet-items");
  box.innerHTML = "";
  for (const item of items) {
    const b = document.createElement("button");
    b.textContent = item.label;
    if (item.danger) b.className = "danger";
    b.onclick = () => { closeSheet(); item.run(); };
    box.appendChild(b);
  }
  $("sheet").hidden = false;
}
function closeSheet() { $("sheet").hidden = true; }
$("sheet-cancel").onclick = closeSheet;
$("sheet").addEventListener("click", (e) => { if (e.target.id === "sheet") closeSheet(); });

function confirmSheet(title, label, run) {
  sheet(title, [{ label, danger: true, run }]);
}

function handleError(err) {
  if (err instanceof AuthError) { disconnect(); show("login"); return; }
  toast(err.message || String(err), true);
}

// ---------- login ----------
$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-error").textContent = "";
  const btn = e.target.querySelector("button");
  btn.disabled = true;
  try {
    await api("POST", "/api/login", { password: $("password").value });
    $("password").value = "";
    $("password").blur();
    await refresh();
  } catch (err) {
    $("login-error").textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

async function logout() {
  disconnect();
  try { await api("POST", "/api/logout"); } catch (_) { /* ignore */ }
  show("login");
}
$("logout-btn-status").onclick = logout;

// ---------- status / wake ----------
function setStatus(icon, title, text, { wake = false, retry = false } = {}) {
  $("status-icon").textContent = icon;
  $("status-title").textContent = title;
  $("status-text").textContent = text || "";
  const connectionLabel = $("connection-label");
  if (connectionLabel) {
    connectionLabel.textContent = wake ? "Offline" : retry ? "Needs attention" :
      (title.toLowerCase().includes("checking") || title.toLowerCase().includes("connecting") ? "Checking" : "Starting");
    const pill = connectionLabel.closest(".status-pill");
    if (pill) pill.classList.toggle("is-offline", wake || retry);
  }
  $("wake-btn").hidden = !wake;
  $("retry-btn").hidden = !retry;
  show("status");
}

async function refresh() {
  stopPolling();
  setStatus("⏳", "Checking your PC…");
  try {
    const s = await api("GET", "/api/status");
    shortcuts = s.shortcuts || [];
    if (s.pc_on) await connect();
    else setStatus("💤", "Your PC is off", "Tap below to turn it on.", { wake: true, retry: true });
  } catch (err) {
    if (err instanceof AuthError) { show("login"); return; }
    setStatus("⚠️", "Can't reach PC Remote", err.message, { retry: true });
  }
}
$("retry-btn").onclick = refresh;

$("wake-btn").onclick = async () => {
  try {
    await api("POST", "/api/wake");
  } catch (err) { handleError(err); return; }
  setStatus("⚡", "Turning on your PC…", "This usually takes under a minute.");
  const started = Date.now();
  pollTimer = setInterval(async () => {
    try {
      const s = await api("GET", "/api/status");
      if (s.pc_on) {
        stopPolling();
        shortcuts = s.shortcuts || [];
        // Give the VNC server a moment after Windows starts.
        setTimeout(connect, 3000);
      } else if (Date.now() - started > 180000) {
        stopPolling();
        setStatus("😕", "PC didn't turn on", "Check that Wake-on-LAN is set up (see the setup guide).",
          { wake: true, retry: true });
      }
    } catch (err) { stopPolling(); handleError(err); }
  }, 3000);
};

function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

// ---------- remote screen ----------
async function connect() {
  setStatus("🔌", "Connecting…");
  let RFB;
  try {
    RFB = (await import("./novnc/core/rfb.js")).default;
    keysyms = (await import("./novnc/core/input/keysymdef.js")).default;
  } catch (_) {
    setStatus("⚠️", "Screen viewer missing", "noVNC isn't installed on the Pi. Run install.sh again.", { retry: true });
    return;
  }
  let session;
  try { session = await api("GET", "/api/session"); } catch (err) { handleError(err); return; }

  disconnect();
  show("remote");
  const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/websockify`;
  rfb = new RFB($("screen"), url, { credentials: { password: session.vnc_password }, wsProtocols: ["binary"] });
  // Phones/tablets: use our on-screen keyboard button. Mouse devices (Chromebook, laptop):
  // clicking the screen sends the real keyboard straight to the PC, shortcuts like Ctrl+C included.
  rfb.focusOnClick = !window.matchMedia("(pointer: coarse)").matches;
  applyZoom();
  const mine = rfb;
  let everConnected = false;
  let failReason = "";
  rfb.addEventListener("connect", () => { everConnected = true; toast("Connected"); });
  rfb.addEventListener("disconnect", (e) => {
    if (rfb !== mine) return; // we disconnected on purpose
    rfb = null;
    if (document.hidden) return;
    if (!everConnected) {
      // Never got the screen: show why instead of retrying in a loop.
      setStatus("⚠️", "Couldn't show your PC's screen",
        failReason || "The PC's screen-sharing program refused the login. In TightVNC, make sure the legacy (classic) VNC password is turned on.", { retry: true });
      return;
    }
    if (!e.detail.clean) toast("Disconnected", true);
    refresh();
  });
  rfb.addEventListener("credentialsrequired", () => {
    disconnect();
    setStatus("🔑", "VNC password doesn't match",
      "The VNC password in the Pi settings must match the one in TightVNC on your PC.", { retry: true });
  });
  rfb.addEventListener("securityfailure", (e) => {
    failReason = `VNC login failed: ${e.detail.reason || "unknown reason"}. ` +
      "In TightVNC, turn on the legacy VNC password (or use a VNC server with classic VNC passwords).";
  });
}

function disconnect() {
  if (rfb) {
    const r = rfb;
    rfb = null;
    try { r.disconnect(); } catch (_) { /* ignore */ }
  }
}

function applyZoom() {
  if (!rfb) return;
  rfb.scaleViewport = fitMode;
  rfb.clipViewport = !fitMode;
  rfb.dragViewport = !fitMode;
  document.querySelector('[data-act="zoom"]').classList.toggle("on", !fitMode);
}

function sendKey(keysym) { if (rfb) rfb.sendKey(keysym); }

function sendCombo(...syms) {
  if (!rfb) return;
  for (const s of syms) rfb.sendKey(s, null, true);
  for (const s of [...syms].reverse()) rfb.sendKey(s, null, false);
}

// ---------- on-screen keyboard ----------
const kbd = $("kbd");
const SENTINEL = " ";
function resetKbd() { kbd.value = SENTINEL; kbd.setSelectionRange(1, 1); }

kbd.addEventListener("beforeinput", (e) => {
  e.preventDefault();
  if (!rfb) return;
  switch (e.inputType) {
    case "insertText":
    case "insertReplacementText":
      for (const ch of e.data || "") {
        const sym = keysyms.lookup(ch.codePointAt(0));
        if (sym) sendKey(sym);
      }
      break;
    case "insertLineBreak":
    case "insertParagraph":
      sendKey(KEY.Enter);
      break;
    case "deleteContentBackward":
      sendKey(KEY.Backspace);
      break;
  }
  resetKbd();
});
// Hardware keyboard keys that don't produce input events.
kbd.addEventListener("keydown", (e) => {
  if (!rfb) return;
  const map = { Escape: KEY.Esc, Tab: KEY.Tab, ArrowLeft: 0xff51, ArrowUp: 0xff52, ArrowRight: 0xff53, ArrowDown: 0xff54 };
  if (map[e.key]) { e.preventDefault(); sendKey(map[e.key]); }
});
// kbdWanted: the user opened the keyboard and hasn't closed it. Tapping a toolbar
// button may blur the hidden textarea, so we re-focus it after toolbar actions.
let kbdWanted = false;
let toolbarPress = false;
const kbdBtn = () => document.querySelector('[data-act="keyboard"]');

kbd.addEventListener("blur", () => {
  if (!toolbarPress) { kbdWanted = false; kbdBtn().classList.remove("on"); }
});

function openKeyboard() {
  kbdWanted = true;
  resetKbd();
  kbd.focus();
  kbdBtn().classList.add("on");
}

function toggleKeyboard() {
  if (kbdWanted) {
    kbdWanted = false;
    kbdBtn().classList.remove("on");
    kbd.blur();
  } else {
    openKeyboard();
  }
}

// ---------- shortcuts & menu ----------
async function runShortcut(s) {
  try {
    const r = await api("POST", "/api/shortcut", { id: s.id });
    toast(r.message || `${s.label}: done`);
  } catch (err) { handleError(err); }
}

function openShortcuts() {
  if (!shortcuts.length) { toast("No shortcuts set up"); return; }
  sheet("Shortcuts", shortcuts.map((s) => ({
    label: s.label,
    run: () => (s.confirm ? confirmSheet(`${s.label}?`, s.label, () => runShortcut(s)) : runShortcut(s)),
  })));
}

function openMenu() {
  const items = [
    { label: "Reconnect", run: () => { disconnect(); refresh(); } },
    { label: "Log out", run: logout },
  ];
  if (inApp) items.push({ label: "Change server address", run: () => window.webkit.messageHandlers.pcremote.postMessage("changeURL") });
  sheet("Settings", items);
}

$("toolbar").addEventListener("pointerdown", () => { toolbarPress = true; });
$("toolbar").addEventListener("click", (e) => {
  toolbarPress = false;
  const act = e.target.closest("button")?.dataset.act;
  if (!act) return;
  const keepKeyboard = kbdWanted && act !== "keyboard" && act !== "shortcuts" && act !== "menu";
  ({
    keyboard: toggleKeyboard,
    esc: () => sendKey(KEY.Esc),
    tab: () => sendKey(KEY.Tab),
    win: () => sendKey(KEY.Super),
    cad: () => rfb && rfb.sendCtrlAltDel(),
    zoom: () => { fitMode = !fitMode; applyZoom(); toast(fitMode ? "Fit to screen" : "Actual size — drag to move around"); },
    shortcuts: openShortcuts,
    menu: () => { kbdWanted = false; kbd.blur(); openMenu(); },
  })[act]?.();
  if (act === "shortcuts") { kbdWanted = false; kbd.blur(); kbdBtn().classList.remove("on"); }
  if (keepKeyboard && document.activeElement !== kbd) { resetKbd(); kbd.focus(); }
});
// On desktop, keep the toolbar from stealing keyboard focus.
$("toolbar").addEventListener("mousedown", (e) => { if (document.activeElement === kbd) e.preventDefault(); });

// Reconnect when coming back to the app (unless we're on the login screen).
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !rfb && $("login").hidden && !pollTimer) refresh();
});

// For the in-app "menu" button and a convenience combo export.
window.pcremote = { refresh, sendCombo };

refresh();
