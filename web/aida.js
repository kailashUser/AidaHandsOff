/* AIDA HandsOff - shared helpers: side nav, API calls, formatting */
const AIDA = {
  esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  },
  usd(v, dp = 2) {
    return v == null ? "–" : Number(v).toLocaleString("en-US", { minimumFractionDigits: dp, maximumFractionDigits: dp });
  },
  num(v) { return v == null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 }); },
  when(iso) { if (!iso) return ""; const d = new Date(iso); return d.toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }); },
  async api(url, opts = {}) {
    const r = await fetch(url, opts);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || r.statusText);
    return j;
  },
  post(url, body) { return AIDA.api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }); },
  who() { try { return localStorage.getItem("aida-who") || ""; } catch (e) { return ""; } },
  setWho(v) { try { localStorage.setItem("aida-who", v); } catch (e) {} },
  statusPill(s) {
    const m = { READY: "p-amber", APPROVED: "p-green", REJECTED: "p-grey", FAILED: "p-red", RECEIVED: "p-cyan",
      CLAIMED: "p-violet", ACKNOWLEDGED: "p-cyan", AGREED: "p-green", RECOVERED: "p-green", DISPUTED: "p-red", CLOSED: "p-grey" };
    const label = s === "READY" ? "Waiting approval" : s.charAt(0) + s.slice(1).toLowerCase();
    return `<span class="pill ${m[s] || "p-grey"}">${AIDA.esc(label)}</span>`;
  },
  nav(active) {
    const links = [
      ["index.html", "Home", "home", '<rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>'],
      ["commission.html", "Commission check", "commission", '<path d="M4 7h16M4 12h10M4 17h7"/><path d="m15 16 2 2 4-4"/>'],
      ["crew.html", "Crew jobs", "crew", '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6"/>'],
      ["tracking.html", "Shipment tracking", "tracking", '<path d="M3 7h11v9H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>'],
    ];
    const html = links.map(([href, label, key, icon, soon]) =>
      `<a href="${href}" class="${key === active ? "on" : ""}"${soon ? ' aria-disabled="true"' : ""}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">${icon}</svg>
        ${label}${soon ? `<span class="soon">${soon}</span>` : ""}</a>`).join("");
    document.getElementById("nav").innerHTML = `
      <div class="brand"><div class="logo"><span>A</span></div><div><b>AIDA</b><small>HandsOff</small></div></div>
      <div class="navlinks">${html}</div>
      <div class="side-foot" id="aistate"></div>`;
    AIDA.api("/api/status").then((s) => {
      const ai = s.ai;
      document.getElementById("aistate").innerHTML = ai.configured
        ? `<span class="dot" style="background:var(--green)"></span>Claude connected<br><span class="mono">${AIDA.esc(ai.model)}</span>`
        : `<span class="dot" style="background:var(--amber)"></span>Claude not connected<br>Excel files and drafts still work.`;
    }).catch(() => {});
  },
};
