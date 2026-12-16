(function () {
  const $ = (id) => document.getElementById(id);

  function readInput() {
    return {
      length_cm: parseFloat($("len").value),
      width_cm: parseFloat($("wid").value),
      height_cm: parseFloat($("hei").value),
      weight_kg: parseFloat($("weight").value),
      colli_count: parseInt($("colli").value, 10) || 1,
      recipient: $("recipient").value,
      delivery_mode: $("delivery").value,
      destination: $("destination").value,
      is_pallet: $("pallet").checked,
    };
  }

  function statusClass(status) {
    if (status === "ok") return "frv-card--ok";
    if (status === "exceeds") return "frv-card--bad";
    return "frv-card--check";
  }

  function statusTextClass(status) {
    if (status === "ok") return "frv-status--ok";
    if (status === "exceeds") return "frv-status--bad";
    return "frv-status--check";
  }

  function renderMetrics(dim) {
    const el = $("calc-metrics");
    el.hidden = false;
    el.innerHTML =
      `Längsta sida: <strong>${dim.longest_cm}</strong> cm · ` +
      `Omkrets: <strong>${dim.girth_cm}</strong> cm (2×(b+h)) · ` +
      `Längd+omkrets: <strong>${dim.length_plus_girth_cm}</strong> cm · ` +
      `Volym: ${dim.volume_m3} m³ · Volymvikt: ${dim.volumetric_kg} kg`;
  }

  function groupServices(list) {
    const groups = { parcel: [], freight: [] };
    list.forEach((s) => groups[s.category]?.push(s));
    return groups;
  }

  function renderCard(s, opts = {}) {
    const suggested = s.suggested && s.suggested_note
      ? `<p class="text-sm mb-2 px-2 py-1.5 rounded" style="background: color-mix(in srgb, var(--km-accent-2) 15%, transparent); color: var(--km-text)">${escapeHtml(s.suggested_note)}</p>`
      : "";
    const switchBtn =
      opts.withSwitch && s.switch_delivery_mode
        ? `<button type="button" class="frv-btn frv-btn--primary text-xs mt-2" data-alt-mode="${escapeHtml(s.switch_delivery_mode)}">Byt till ${escapeHtml(s.switch_delivery_mode === "home" ? "Hemleverans" : "Företagsleverans")} och räkna om</button>`
        : "";
    const reasons = (s.reasons || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("");
    const warns = (s.warnings || []).map((w) => `<li class="opacity-80">${escapeHtml(w)}</li>`).join("");
    return `<article class="frv-card ${statusClass(s.status)} mb-2">
      ${suggested}
      <div class="flex flex-wrap justify-between gap-2 items-start">
        <div>
          <div class="text-xs uppercase tracking-wide" style="color:var(--km-muted)">${escapeHtml(s.carrier)} · ${escapeHtml(s.delivery_label)}</div>
          <div class="font-semibold text-base">${escapeHtml(s.name)}</div>
        </div>
        <span class="frv-status ${statusTextClass(s.status)}">${escapeHtml(s.status_label)}</span>
      </div>
      ${switchBtn}
      ${reasons ? `<ul class="mt-2 text-sm list-disc ms-4" style="color:var(--km-bad)">${reasons}</ul>` : ""}
      ${warns ? `<ul class="mt-2 text-sm list-disc ms-4" style="color:var(--km-warn)">${warns}</ul>` : ""}
      <p class="text-xs mt-2" style="color:var(--km-muted)">Verifierad ${escapeHtml(s.verified || "—")}</p>
    </article>`;
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function bindDeliverySwitchButtons(root) {
    (root || document).querySelectorAll("[data-alt-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("delivery").value = btn.getAttribute("data-alt-mode");
        evaluate();
      });
    });
  }

  function renderAlternatives(data) {
    const box = $("alternatives");
    if (!box) return;
    const notice = data?.ombud_notice;
    const alt = data?.alternatives;
    if (!notice && (!alt || !alt.needed || !(alt.options || []).length)) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    box.hidden = false;
    let html = "";
    if (notice) {
      const recs = (notice.recommendations || [])
        .map((r) => escapeHtml(r.label))
        .join(" · ");
      html += `<div class="frv-card frv-card--bad p-4 mb-3" style="border-width:2px">
        <p class="font-bold text-base mb-2" style="color:var(--km-bad)">${escapeHtml(notice.title)}</p>
        <p class="text-sm mb-2">${escapeHtml(notice.message)}</p>
        ${recs ? `<p class="text-sm font-semibold mt-3 mb-1">Boka i stället</p><p class="text-sm mb-2">${recs}</p>` : ""}
        <p class="text-sm mb-3" style="color:var(--km-muted)">${escapeHtml(notice.hint || "")}</p>
        <div class="flex flex-wrap gap-2">`;
      (notice.delivery_options || []).forEach((opt) => {
        html += `<button type="button" class="frv-btn frv-btn--primary text-xs" data-alt-mode="${escapeHtml(opt.delivery_mode)}">Byt till ${escapeHtml(opt.delivery_label)}</button>`;
      });
      html += `</div></div>`;
    }
    if (alt?.needed && (alt.options || []).length) {
      html += `<div class="frv-card frv-card--check p-4 mb-3">
        <p class="text-sm font-semibold mb-2">Förslag i stället</p>
        <p class="text-sm mb-3" style="color:var(--km-muted)">${escapeHtml(alt.prompt)}</p>`;
      alt.options.forEach((opt) => {
        const names = (opt.services || [])
          .map((s) => `${s.carrier} ${s.name} (${s.status_label || s.status})`)
          .join(" · ");
        const canSwitch = opt.delivery_mode !== "freight";
        html += `<div class="mb-2 pb-2 border-b border-slate-700/40 last:border-0">
          <div class="font-medium">${escapeHtml(opt.delivery_label)}</div>
          <p class="text-sm mt-1">${escapeHtml(names)}</p>
          ${canSwitch ? `<button type="button" class="frv-btn frv-btn--primary text-xs mt-2" data-alt-mode="${escapeHtml(opt.delivery_mode)}">Välj ${escapeHtml(opt.delivery_label)} och räkna om</button>` : ""}
        </div>`;
      });
      html += "</div>";
    }
    box.innerHTML = html;
    bindDeliverySwitchButtons(box);
  }

  let lastResult = null;

  async function evaluate() {
    $("form-error").hidden = true;
    const payload = readInput();
    const res = await fetch("/api/fraktsatt/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!data.ok) {
      $("form-error").textContent = data.error || "Kunde inte beräkna";
      $("form-error").hidden = false;
      return;
    }
    lastResult = data;
    renderMetrics(data.dimensions);
    renderAlternatives(data);
    $("results-empty").hidden = true;
    const box = $("results");
    const groups = groupServices(data.services);
    const suggested = (data.suggested_freight || []).filter((s) => s.status === "ok" || s.status === "check_rules");
    let html = "";

    if (suggested.length) {
      html += `<p class="frv-group-title" style="color:var(--km-ok)">Godkänd — boka så här</p>`;
      html += `<p class="text-sm mb-2" style="color:var(--km-muted)">Du valde ${data.input?.delivery_mode === "ombud" ? "ombud" : "annat"} men måtten passar t.ex. gods/annat leveranssätt.</p>`;
      html += suggested.map((s) => renderCard(s, { withSwitch: true })).join("");
    } else if (data.alternatives?.needed && (data.alternatives.options || []).length) {
      html += `<p class="frv-group-title" style="color:var(--km-ok)">Godkänd — byt leveranssätt</p>`;
      data.alternatives.options.forEach((opt) => {
        const okSvcs = (opt.services || []).filter((s) => s.status === "ok" || s.status === "check_rules");
        if (!okSvcs.length) return;
        const names = okSvcs.map((s) => `${s.carrier} ${s.name}`).join(" · ");
        html += `<article class="frv-card frv-card--ok mb-2 p-3">
          <div class="font-semibold">${escapeHtml(opt.delivery_label)}</div>
          <p class="text-sm mt-1">${escapeHtml(names)}</p>
          <button type="button" class="frv-btn frv-btn--primary text-xs mt-2" data-alt-mode="${escapeHtml(opt.delivery_mode)}">Välj ${escapeHtml(opt.delivery_label)} och räkna om</button>
        </article>`;
      });
    }

    const ombudAllFail =
      data.input?.delivery_mode === "ombud"
      && groups.parcel.length
      && groups.parcel.every((s) => s.status === "exceeds");
    if (ombudAllFail && suggested.length) {
      html += `<p class="text-sm mb-3 mt-2 px-2 py-1.5 rounded" style="color:var(--km-muted); background:#1a1010; border:1px solid color-mix(in srgb, var(--km-bad) 35%, var(--km-line))">Ombuds-paket duger inte — rött nedan är därför.</p>`;
    }
    if (groups.parcel.length) {
      const parcelTitle =
        data.input?.delivery_mode === "ombud" ? "Paket (ombud)" : "Paket";
      html += `<p class="frv-group-title">${parcelTitle}</p>`;
      html += groups.parcel.map(renderCard).join("");
    }
    if (groups.freight.length) {
      html += `<p class="frv-group-title">Gods (valt leveranssätt)</p>`;
      html += groups.freight.map((s) => renderCard(s)).join("");
    }
    box.innerHTML = html;
    bindDeliverySwitchButtons(box);
    const firstOk = data.services.find((s) => s.status === "ok")
      || suggested.find((s) => s.status === "ok")
      || (data.alternatives?.options || []).flatMap((o) => o.services || []).find((s) => s.status === "ok");
    $("btn-copy").disabled = !firstOk;
  }

  function reset() {
    ["len", "wid", "hei", "weight"].forEach((id) => { $(id).value = ""; });
    $("colli").value = "1";
    $("recipient").value = "business";
    $("delivery").value = "ombud";
    $("destination").value = "se";
    $("pallet").checked = false;
    $("results").innerHTML = "";
    const altBox = $("alternatives");
    if (altBox) { altBox.hidden = true; altBox.innerHTML = ""; }
    $("results-empty").hidden = false;
    $("calc-metrics").hidden = true;
    $("btn-copy").disabled = true;
    lastResult = null;
    $("form-error").hidden = true;
  }

  async function copySummary() {
    if (!lastResult) return;
    const d = lastResult.dimensions;
    const ok =
      lastResult.services.find((s) => s.status === "ok")
      || (lastResult.suggested_freight || []).find((s) => s.status === "ok");
    const lines = [
      `Mått (L×B×H): ${$("len").value}×${$("wid").value}×${$("hei").value} cm`,
      `Längsta: ${d.longest_cm} cm, L+omkrets: ${d.length_plus_girth_cm} cm`,
      `Vikt: ${$("weight").value} kg × ${$("colli").value} kolli`,
      ok ? `Rekommenderad tjänst: ${ok.carrier} ${ok.name}` : "",
    ].filter(Boolean);
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      $("btn-copy").textContent = "Kopierat!";
      setTimeout(() => { $("btn-copy").textContent = "Kopiera"; }, 1500);
    } catch (_) {
      alert(lines.join("\n"));
    }
  }

  $("btn-eval").addEventListener("click", () => evaluate().catch(() => {
    $("form-error").textContent = "Nätverksfel";
    $("form-error").hidden = false;
  }));
  $("btn-reset").addEventListener("click", reset);
  $("btn-copy").addEventListener("click", copySummary);
})();