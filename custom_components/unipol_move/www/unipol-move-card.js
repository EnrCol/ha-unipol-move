/*
 * Unipol Move - Storico pedaggi
 * Card per Home Assistant registrata automaticamente dall'integrazione.
 *
 *   type: custom:unipol-move-card
 *   title: Pedaggi                 (facoltativo)
 *   targa: AB123CD                 (facoltativo: solo i movimenti di questa targa)
 *   righe: 15                      (facoltativo: movimenti mostrati per mese aperto)
 *   categoria: parcheggi           (facoltativo: solo "parcheggi" o solo "pedaggi")
 *   entity: sensor.unipol_move_storico_movimenti   (facoltativo)
 *
 * Fatture, con rendiconto PDF dei transiti di ognuna:
 *   type: custom:unipol-move-card
 *   vista: fatture
 *   documenti: tutti              (fatture | rendiconti | tutti, facoltativo)
 *   entity: sensor.unipol_move_storico_fatture     (facoltativo)
 */
const UM_DEFAULT_ENTITY = "sensor.unipol_move_storico_movimenti";
const UM_INVOICE_ENTITY = "sensor.unipol_move_storico_fatture";
const UM_MONTHS = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio",
  "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"];
const UM_ICONS = { pedaggio: "mdi:highway", parcheggio: "mdi:parking", area_c: "mdi:alpha-c-box-outline",
  traghetto: "mdi:ferry", altro: "mdi:cash" };
const UM_PARKING = ["parcheggio", "area_c", "traghetto"];

class UnipolMoveCard extends HTMLElement {
  setConfig(config) {
    const inv = String(config.vista || "").toLowerCase() === "fatture";
    this._key = undefined;
    this._config = { entity: inv ? UM_INVOICE_ENTITY : UM_DEFAULT_ENTITY, righe: 15, ...config };
    this._invoices = inv;
    this._open = null;
    this._busy = new Set();
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    this._hass = hass;
    const st = hass.states[this._config.entity];
    const key = st ? st.last_updated : "missing";
    if (key === this._key) return;
    this._key = key;
    this._render();
  }

  getCardSize() { return 6; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }
  static getStubConfig() { return { entity: UM_DEFAULT_ENTITY }; }

  _eur(v) {
    if (v === null || v === undefined || isNaN(Number(v))) return "—";
    return Number(v).toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
  }

  _esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }

  _when(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleDateString("it-IT", { day: "2-digit", month: "2-digit" }) + " " +
      d.toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
  }

  _movements() {
    const st = this._hass && this._hass.states[this._config.entity];
    let list = (st && st.attributes.lista) || [];
    if (this._config.targa) {
      const t = String(this._config.targa).toUpperCase().replace(/\s/g, "");
      list = list.filter((m) => String(m.targa || "").toUpperCase().replace(/\s/g, "") === t);
    }
    const cat = this._category();
    if (cat) list = list.filter((m) => UM_PARKING.includes(m.categoria) === (cat === "parcheggi"));
    return list;
  }

  _category() {
    const c = String(this._config.categoria || "").toLowerCase();
    return c.startsWith("parchegg") || c.startsWith("sost") ? "parcheggi" : c.startsWith("pedagg") ? "pedaggi" : "";
  }

  _groups(list) {
    const groups = new Map();
    for (const m of list) {
      const k = (m.data || "").slice(0, 7) || "senza data";
      if (!groups.has(k)) groups.set(k, { key: k, items: [], total: 0 });
      const g = groups.get(k);
      g.items.push(m);
      g.total += Number(m.importo) || 0;
    }
    return [...groups.values()];
  }

  _label(key) {
    const [y, m] = key.split("-");
    return m ? `${UM_MONTHS[Number(m) - 1]} ${y}` : key;
  }

  _date(s) {
    if (!s) return "—";
    const [y, m, d] = String(s).slice(0, 10).split("-");
    return d && m && y ? `${d}/${m}/${y}` : s;
  }

  // ---------- vista fatture ----------
  _renderInvoices() {
    const st = this._hass.states[this._config.entity];
    const title = this._esc(this._config.title || "Fatture Unipol Move");
    let body;
    if (!st) {
      body = `<div class="empty">Entità ${this._esc(this._config.entity)} non trovata (serve Unipol Move 0.3.0 o successiva)</div>`;
    } else {
      const list = (st.attributes.fatture || []).filter(f => this._config.documenti !== "rendiconti" || (f.movimenti ?? f.transiti));
      const pend = st.attributes.da_addebitare || {};
      const years = new Map();
      for (const f of list) {
        const y = String(f.anno || "Altro");
        if (!years.has(y)) years.set(y, []);
        years.get(y).push(f);
      }
      if (this._open === null) this._open = new Set(years.size ? [[...years.keys()][0]] : []);
      const pending = this._config.documenti !== "fatture" && pend.transiti
        ? `<div class="inv pending">
            <div class="info">
              <div class="headline">Prossimo addebito · ${this._eur(pend.importo)}</div>
              <div class="sub">${pend.transiti} ${pend.transiti === 1 ? "movimento" : "movimenti"} dal ${this._date(pend.dal)} al ${this._date(pend.al)} · non ancora fatturati</div>
            </div>
            <div class="actions"><button data-num="da_addebitare" data-dl="0">Rendiconto PDF</button></div>
          </div>` : "";
      const groups = [...years.entries()].map(([y, fs]) => {
        const tot = fs.reduce((a, f) => a + (Number(f.importo) || 0), 0);
        const fixed = fs.reduce((a, f) => a + (Number(f.costi_fissi) || 0), 0);
        const known = fs.some((f) => f.costi_fissi !== null && f.costi_fissi !== undefined);
        const open = this._open.has(y) ? "open" : "";
        const reports = this._config.documenti === "rendiconti";
        return `<details data-year="${this._esc(y)}" ${open}>
          <summary>${this._esc(y)} · ${fs.length} ${reports ? (fs.length === 1 ? "rendiconto" : "rendiconti") : (fs.length === 1 ? "fattura" : "fatture")}${reports ? "" : ` · ${this._eur(tot)}${known ? `<span class="fixed">di cui costi fissi ${this._eur(fixed)}</span>` : ""}`}</summary>
          ${fs.map((f) => this._invoice(f)).join("")}
        </details>`;
      }).join("");
      body = pending + (groups || `<div class="empty">${this._config.documenti === "rendiconti" ? "Nessun rendiconto disponibile" : "Nessuna fattura disponibile"}</div>`);
    }
    this.shadowRoot.innerHTML = `<ha-card header="${title}"><div class="list">${body}</div>
      <div class="note">Totali dalle fatture ufficiali; costi fissi = totale − pedaggi − parcheggi. La fattura originale e il rendiconto dei transiti sono documenti distinti.</div></ha-card>${this._style()}`;
    this.shadowRoot.querySelectorAll("details").forEach((el) =>
      el.addEventListener("toggle", () => {
        el.open ? this._open.add(el.dataset.year) : this._open.delete(el.dataset.year);
      }));
    this.shadowRoot.querySelectorAll("button[data-num]").forEach((btn) =>
      btn.addEventListener("click", () => this._pdf(btn.dataset.num, btn.dataset.dl === "1", btn, btn.dataset.doc === "fattura")));
  }

  _invoice(f) {
    const split = f.pedaggi !== null && f.pedaggi !== undefined
      ? `Pedaggi ${this._eur(f.pedaggi)}${Number(f.parcheggi) ? ` + parcheggi ${this._eur(f.parcheggi)}` : ""} + costi fissi ${this._eur(f.costi_fissi)}${f.transiti ? ` · ${f.transiti} ${f.transiti === 1 ? "transito" : "transiti"}` : ""}${f.soste ? ` · ${f.soste} ${f.soste === 1 ? "sosta" : "soste"}` : ""}`
      : "Dettaglio pedaggi non disponibile (oltre 12 mesi)";
    const state = f.stato ? ` · <span class="${/ADDEBITAT|PAGAT/i.test(f.stato) ? "ok" : "due"}">${this._esc(String(f.stato).toLowerCase())}</span>` : "";
    const plates = (f.targhe || []).length ? " · " + f.targhe.map((t) => this._esc(t)).join(", ") : "";
    const num = this._esc(f.numero);
    const original = this._config.documenti !== "rendiconti" && f.pdf_disponibile
      ? `<button data-num="${num}" data-dl="0" data-doc="fattura">Apri PDF</button><button data-num="${num}" data-dl="1" data-doc="fattura">Scarica PDF</button>`
      : "";
    const buttons = this._config.documenti !== "fatture" && (f.movimenti ?? f.transiti)
      ? `<button data-num="${num}" data-dl="0">Apri rendiconto</button><button data-num="${num}" data-dl="1">Scarica rendiconto</button>`
      : "";
    return `
      <div class="inv">
        <div class="info">
          <div class="headline">${this._esc(f.periodo || this._date(f.data))} · ${this._eur(f.importo)}</div>
          <div class="sub">Fattura n. ${num}${state}${plates}</div>
          ${f.scadenza ? `<div class="sub">Scadenza: ${this._esc(this._date(f.scadenza))}</div>` : ""}
          <div class="sub">${split}</div>
        </div>
        <div class="actions">${original ? `<div class="action-pair">${original}</div>` : ""}${buttons ? `<div class="action-pair">${buttons}</div>` : ""}</div>
      </div>`;
  }

  async _pdf(numero, download, btn, original = false) {
    const key = `${numero}:${download}:${original}`;
    if (this._busy.has(key)) return;
    this._busy.add(key);
    const label = btn.textContent;
    const entity = this._config.entity;
    const path = original
      ? `/api/unipol_move/fattura/${encodeURIComponent(entity)}/${encodeURIComponent(numero)}`
      : `/api/unipol_move/rendiconto/${encodeURIComponent(numero)}`;
    const filename = `UnipolMove_${original ? "Fattura" : "Rendiconto"}_${String(numero).replace(/[^a-zA-Z0-9_-]/g, "_")}.pdf`;
    btn.textContent = "Attendere…";
    btn.disabled = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 90000);
    try {
      if (download) {
        try {
          await this._downloadSigned(path, filename, entity);
          return;
        } catch (_error) {
          // Older clients may not support signed paths. Use authenticated blob download.
        }
      }
      const resp = await this._hass.fetchWithAuth(path + (download ? "?download=1" : ""), {cache:"no-store", signal:controller.signal});
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      if ((resp.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase() !== "application/pdf") throw new Error("Risposta non PDF");
      const blob = await resp.blob();
      if (blob.size < 5 || new TextDecoder("ascii").decode(await blob.slice(0,5).arrayBuffer()) !== "%PDF-") throw new Error("Contenuto PDF non valido");
      if (entity !== this._config.entity || !this.isConnected) return;
      if (download) {
        const url = URL.createObjectURL(blob);
        try { this._clickDownload(url, filename); } finally { setTimeout(() => URL.revokeObjectURL(url), 120000); }
      } else {
        await this._viewPdfWithPdfJs(blob, `${original ? "Fattura" : "Rendiconto"} UnipolMove ${numero}`);
      }
    } catch (err) {
      this.dispatchEvent(new CustomEvent("hass-notification", {
        detail: { message: `PDF non disponibile: ${controller.signal.aborted ? "Timeout" : err.message || "Errore"}` }, bubbles: true, composed: true }));
    } finally {
      clearTimeout(timeout);
      btn.textContent = label;
      btn.disabled = false;
      this._busy.delete(key);
    }
  }

  _clickDownload(url, filename) {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.rel = "noreferrer";
    a.referrerPolicy = "no-referrer";
    a.style.display = "none";
    document.body.appendChild(a);
    try { a.click(); } finally { a.remove(); }
  }

  async _downloadSigned(path, filename, entity) {
    let timer;
    let result;
    try {
      result = await Promise.race([
        this._hass.callWS({type:"auth/sign_path", path:path + "?download=1", expires:120}),
        new Promise((_, reject) => {timer = setTimeout(() => reject(new Error("Timeout firma URL")), 15000);})
      ]);
    } finally { clearTimeout(timer); }
    if (!result || typeof result.path !== "string" || !result.path.startsWith("/")) throw new Error("Firma non valida");
    const url = new URL(result.path, window.location.origin);
    if (url.origin !== window.location.origin || url.pathname !== path || url.searchParams.get("download") !== "1" || !url.searchParams.get("authSig")) throw new Error("Firma non valida");
    if (entity !== this._config.entity || !this.isConnected) throw new Error("Card cambiata");
    this._clickDownload(url.pathname + url.search, filename);
  }

  async _loadPdfJs() {
    // Bundled PDF.js: no external CDN or third-party requests.
    if (!UnipolMoveCard._pdfJsPromise) {
      UnipolMoveCard._pdfJsPromise = import(
        "/unipol_move/pdfjs/pdf.min.mjs?v=4.10.38"
      ).then((pdfjs) => {
        pdfjs.GlobalWorkerOptions.workerSrc =
          "/unipol_move/pdfjs/pdf.worker.min.mjs?v=4.10.38";
        return pdfjs;
      }).catch((error) => {
        UnipolMoveCard._pdfJsPromise = null;
        throw error;
      });
    }
    return UnipolMoveCard._pdfJsPromise;
  }

  async _viewPdfWithPdfJs(pdfBlob, title) {
    // Native dialog stays in the same Android WebView; no external browser,
    // no blob: navigation and no publicly accessible file URL.
    if (this._pdfViewerDialog && this._pdfViewerDialog.open) {
      this._pdfViewerDialog.close();
    }
    const host = document.createElement("div");
    const root = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = [
      "dialog{box-sizing:border-box;width:min(96vw,950px);height:min(94dvh,1050px);",
      "max-width:96vw;max-height:94vh;padding:0;border:1px solid var(--divider-color);",
      "border-radius:12px;background:var(--card-background-color,#fff);",
      "color:var(--primary-text-color,#222);box-shadow:0 12px 42px #0005}",
      "dialog::backdrop{background:#0009}",
      ".panel{height:100%;display:flex;flex-direction:column;min-height:0}",
      ".top{display:flex;align-items:center;justify-content:space-between;",
      "gap:12px;padding:11px 14px;border-bottom:1px solid var(--divider-color)}",
      ".heading{font-weight:600;font-size:1em;overflow-wrap:anywhere}",
      ".controls{display:flex;align-items:center;justify-content:center;gap:8px;",
      "padding:9px;border-bottom:1px solid var(--divider-color);flex-wrap:wrap}",
      "button{border:1px solid var(--divider-color);border-radius:8px;",
      "background:var(--secondary-background-color,#f5f5f5);",
      "color:var(--primary-text-color,#222);font:inherit;min-width:38px;",
      "min-height:40px;padding:6px 12px;cursor:pointer}",
      "button:disabled{opacity:.45;cursor:wait}",
      ".scroll{flex:1;min-height:0;overflow:auto;background:#7773;text-align:center;",
      "padding:10px;box-sizing:border-box}",
      "canvas{display:block;margin:0 auto;max-width:none;background:white;box-shadow:0 2px 8px #0003}",
      ".status{padding:7px 12px;font-size:.85em;color:var(--secondary-text-color)}",
      "@media(max-width:480px){.top{padding:7px 10px}.controls{gap:5px;padding:6px}",
      "button{padding:5px 9px;min-width:35px}.scroll{padding:4px}}"
    ].join("");
    const dialog = document.createElement("dialog");
    const panel = document.createElement("div");
    panel.className = "panel";
    const top = document.createElement("div");
    top.className = "top";
    const heading = document.createElement("div");
    heading.className = "heading";
    heading.textContent = title;
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Chiudi";
    close.addEventListener("click", () => dialog.close());
    top.append(heading, close);

    const controls = document.createElement("div");
    controls.className = "controls";
    const makeButton = (text, handler) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = text;
      button.addEventListener("click", handler);
      return button;
    };
    const prev = makeButton("‹", () => { if (pageNumber > 1 && !busy) { pageNumber--; void render(); } });
    const indicator = document.createElement("span");
    indicator.textContent = "—";
    const next = makeButton("›", () => {
      if (pdfDocument && pageNumber < pdfDocument.numPages && !busy) {
        pageNumber++;
        void render();
      }
    });
    const minus = makeButton("−", () => {
      if (!busy && zoom > 0.6) { zoom = Math.max(0.6, zoom - 0.2); void render(); }
    });
    const plus = makeButton("+", () => {
      if (!busy && zoom < 2.4) { zoom = Math.min(2.4, zoom + 0.2); void render(); }
    });
    controls.append(prev, indicator, next, minus, plus);

    const scroll = document.createElement("div");
    scroll.className = "scroll";
    const canvas = document.createElement("canvas");
    scroll.appendChild(canvas);
    const status = document.createElement("div");
    status.className = "status";
    status.setAttribute("role", "status");
    status.textContent = "Caricamento visualizzatore PDF…";
    panel.append(top, controls, scroll, status);
    dialog.appendChild(panel);
    root.append(style, dialog);
    document.body.appendChild(host);
    this._pdfViewerDialog = dialog;

    let pdfDocument = null;
    let loadingTask = null;
    let pageNumber = 1;
    let zoom = 1;
    let busy = false;
    let closed = false;
    let renderTask = null;

    const render = async () => {
      if (closed || busy || !pdfDocument) return;
      busy = true;
      prev.disabled = next.disabled = minus.disabled = plus.disabled = true;
      status.textContent = "Rendering pagina…";
      try {
        const page = await pdfDocument.getPage(pageNumber);
        if (closed) return;
        const base = page.getViewport({ scale: 1 });
        const fit = Math.min(1.8, Math.max(0.4, (scroll.clientWidth - 18) / base.width));
        const viewport = page.getViewport({ scale: fit * zoom });
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.ceil(viewport.width * ratio);
        canvas.height = Math.ceil(viewport.height * ratio);
        canvas.style.width = viewport.width + "px";
        canvas.style.height = viewport.height + "px";
        const context = canvas.getContext("2d", { alpha: false });
        if (!context) throw new Error("Canvas non disponibile");
        renderTask = page.render({
          canvasContext: context,
          viewport,
          transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0]
        });
        await renderTask.promise;
        if (!closed) {
          indicator.textContent = pageNumber + " / " + pdfDocument.numPages;
          status.textContent = "Zoom " + Math.round(zoom * 100) + "%";
          scroll.scrollTop = 0;
        }
      } catch (error) {
        if (!closed) status.textContent = "Errore di rendering. Usa Scarica PDF.";
      } finally {
        busy = false;
        if (!closed) {
          prev.disabled = pageNumber <= 1;
          next.disabled = !pdfDocument || pageNumber >= pdfDocument.numPages;
          minus.disabled = zoom <= 0.6;
          plus.disabled = zoom >= 2.4;
        }
      }
    };

    dialog.addEventListener("close", () => {
      closed = true;
      if (renderTask) renderTask.cancel();
      if (loadingTask) void loadingTask.destroy().catch(() => {});
      host.remove();
      if (this._pdfViewerDialog === dialog) this._pdfViewerDialog = null;
    }, { once: true });
    dialog.showModal();

    try {
      const pdfjs = await this._loadPdfJs();
      if (closed) return;
      status.textContent = "Caricamento fattura…";
      loadingTask = pdfjs.getDocument({ data: new Uint8Array(await pdfBlob.arrayBuffer()), isEvalSupported: false, enableXfa: false });
      pdfDocument = await loadingTask.promise;
      if (closed) return;
      await render();
    } catch (_error) {
      if (!closed) {
        status.textContent =
          "PDF.js non disponibile o documento non leggibile. Chiudi e usa Scarica PDF.";
        status.style.color = "var(--error-color,#c33)";
      }
    }
  }


  // ---------- vista movimenti ----------
  _render() {
    if (!this.shadowRoot || !this._hass) return;
    if (this._invoices) return this._renderInvoices();
    const st = this._hass.states[this._config.entity];
    const what = this._category() === "parcheggi" ? "Parcheggi" : "Pedaggi";
    const title = this._esc(this._config.title || (this._config.targa ? `${what} ${this._config.targa}` : `${what} Unipol Move`));
    if (!st) {
      this.shadowRoot.innerHTML = `<ha-card header="${title}"><div class="empty">Entità ${this._esc(this._config.entity)} non trovata</div></ha-card>${this._style()}`;
      return;
    }
    const groups = this._groups(this._movements());
    if (this._open === null && groups.length) this._open = new Set([groups[0].key]);
    const pending = this._movements().filter((m) => m.da_addebitare);
    const pendingTot = pending.reduce((a, m) => a + (Number(m.importo) || 0), 0);

    const rows = groups.map((g) => {
      const open = this._open.has(g.key);
      const items = open ? g.items.slice(0, Number(this._config.righe) || 15).map((m) => `
        <div class="mov">
          <div class="when">${this._when(m.data)}</div>
          <div class="route"><ha-icon class="cat" icon="${UM_ICONS[m.categoria] || UM_ICONS.pedaggio}"></ha-icon>${this._esc(m.tratta || "—")}${m.targa && !this._config.targa ? `<span class="plate">${this._esc(m.targa)}</span>` : ""}${m.da_addebitare ? '<span class="pend">da addebitare</span>' : ""}</div>
          <div class="amt">${this._eur(m.importo)}</div>
        </div>`).join("") : "";
      const more = open && g.items.length > (Number(this._config.righe) || 15)
        ? `<div class="more">+ altri ${g.items.length - (Number(this._config.righe) || 15)} movimenti</div>` : "";
      return `
        <div class="month">
          <button class="head" data-key="${this._esc(g.key)}">
            <ha-icon icon="${open ? "mdi:chevron-down" : "mdi:chevron-right"}"></ha-icon>
            <span class="name">${this._label(g.key)}</span>
            <span class="count">${g.items.length}</span>
            <span class="tot">${this._eur(g.total)}</span>
          </button>
          ${items}${more}
        </div>`;
    }).join("");

    this.shadowRoot.innerHTML = `
      <ha-card header="${title}">
        ${st.attributes.dati_non_aggiornati ? `<div class="banner stale">Unipol Move non risponde: dati del ${this._when(st.attributes.aggiornato_al)}</div>` : ""}
        ${pending.length ? `<div class="banner">Da addebitare: <b>${this._eur(pendingTot)}</b> (${pending.length})</div>` : ""}
        <div class="list">${rows || '<div class="empty">Nessun movimento negli ultimi 12 mesi</div>'}</div>
      </ha-card>${this._style()}`;
    this.shadowRoot.querySelectorAll("button.head").forEach((b) =>
      b.addEventListener("click", () => {
        const k = b.dataset.key;
        this._open.has(k) ? this._open.delete(k) : this._open.add(k);
        this._render();
      }));
  }

  _style() {
    return `<style>
      .list { padding: 0 8px 12px; }
      .empty { padding: 16px; color: var(--secondary-text-color); }
      .banner { margin: 0 16px 8px; padding: 8px 12px; border-radius: 8px;
        background: rgba(255,166,0,.12); border-left: 3px solid #ffa600; font-size: 14px; }
      .banner.stale { background: rgba(219,68,55,.12); border-left-color: #db4437; }
      .head { display: flex; align-items: center; gap: 8px; width: 100%; padding: 10px 8px;
        background: none; border: none; border-bottom: 1px solid var(--divider-color);
        color: var(--primary-text-color); font: inherit; cursor: pointer; text-align: left; }
      .head .name { flex: 1; font-weight: 600; }
      .head .count { font-size: 12px; color: var(--secondary-text-color); background: var(--secondary-background-color);
        padding: 1px 8px; border-radius: 10px; }
      .head .tot { font-weight: 700; min-width: 80px; text-align: right; }
      .mov { display: grid; grid-template-columns: 92px 1fr auto; gap: 8px; padding: 8px 8px 8px 40px;
        border-bottom: 1px solid var(--divider-color); font-size: 14px; align-items: center; }
      .when { color: var(--secondary-text-color); font-size: 12px; }
      .route { overflow: hidden; text-overflow: ellipsis; }
      .cat { --mdc-icon-size: 16px; margin-right: 6px; vertical-align: -2px; color: var(--secondary-text-color); }
      .amt { font-weight: 600; text-align: right; white-space: nowrap; }
      .plate, .pend { display: inline-block; margin-left: 6px; font-size: 11px; padding: 0 6px; border-radius: 4px; }
      .plate { border: 1px solid var(--divider-color); font-family: monospace; }
      .pend { background: rgba(255,166,0,.18); color: #e08e00; }
      .more { padding: 6px 8px 6px 40px; font-size: 12px; color: var(--secondary-text-color); }
      details { border-top: 1px solid var(--divider-color); padding: 10px 8px; }
      details:first-of-type { border-top: none; }
      summary { cursor: pointer; font-weight: 600; list-style: none; }
      summary::-webkit-details-marker { display: none; }
      summary::before { content: "▸"; display: inline-block; width: 1.1em; transition: transform .15s; }
      details[open] summary::before { transform: rotate(90deg); }
      .inv { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px;
        padding: 12px 0; border-bottom: 1px solid var(--divider-color); }
      .inv:last-child { border-bottom: none; }
      .inv.pending { margin: 0 8px 8px; padding: 10px 12px; border: none; border-radius: 8px;
        background: rgba(255,166,0,.12); border-left: 3px solid #ffa600; }
      .info { flex: 1 1 240px; min-width: 0; overflow-wrap: anywhere; }
      .headline { font-weight: 500; }
      .sub { font-size: .85em; color: var(--secondary-text-color); margin-top: 2px; }
      .actions { display: flex; flex-direction: column; align-items: flex-end;
        flex: 0 1 auto; min-width: 0; max-width: 100%; gap: 8px; margin-left: auto; }
      .actions:empty { display: none; }
      .action-pair { display: flex; justify-content: flex-end; flex-wrap: wrap;
        max-width: 100%; gap: 8px; }
      .actions button { box-sizing: border-box; min-width: 0; max-width: 100%;
        min-height: 38px; padding: 9px 12px; border-radius: 8px; color: white;
        font-size: 16px; line-height: 20px; font-weight: 400;
        white-space: normal; overflow-wrap: anywhere; }
      button { background: var(--primary-color); color: var(--text-primary-color, #fff); border: none;
        border-radius: 6px; padding: 8px 12px; font: inherit; font-size: .9em; cursor: pointer; }
      button:hover { filter: brightness(1.1); }
      button:disabled { opacity: .6; cursor: wait; }
      .fixed { font-weight: 400; font-size: .85em; color: var(--secondary-text-color); margin-left: 8px; }
      .ok { color: var(--success-color, #43a047); }
      .due { color: var(--warning-color, #ffa600); font-weight: 600; }
      .note { padding: 0 16px 12px; font-size: 12px; color: var(--secondary-text-color); }
    </style>`;
  }
}

if (!customElements.get("unipol-move-card")) {
  customElements.define("unipol-move-card", UnipolMoveCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "unipol-move-card",
    name: "Unipol Move - Storico pedaggi",
    description: "Pedaggi e parcheggi per mese (filtro per targa o categoria) oppure fatture con PDF (vista: fatture)",
  });
}
