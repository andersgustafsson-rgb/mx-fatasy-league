(function () {
  "use strict";

  var state = { tabs: [], archivedTabs: [], tabId: null, view: "active", status: "", q: "", loaded: false };
  var deleteTabId = null;
  var saveTimers = {};
  var pendingPatch = {};
  var focusedKey = "";
  var previewTasks = [];

  function $(id) { return document.getElementById(id); }

  function api(path, opts) {
    opts = opts || {};
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    opts.credentials = "same-origin";
    return fetch(path, opts).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) throw new Error((data && data.error) || "Något gick fel");
        return data;
      });
    });
  }

  function visibleTabs() {
    return state.view === "archived" ? state.archivedTabs : state.tabs;
  }

  function currentTab() {
    var tabs = visibleTabs();
    return tabs.find(function (tab) { return tab.db_id === state.tabId; }) || tabs[0] || null;
  }

  function pointLabel(count) {
    return count === 1 ? "1 punkt" : count + " punkter";
  }

  function viewingArchived() {
    return state.view === "archived";
  }

  function setSaveMessage(message, isError) {
    var el = $("fu-save");
    var text = $("fu-save-text");
    el.hidden = false;
    el.classList.toggle("is-error", !!isError);
    if (text) text.textContent = message;
    else el.textContent = message;
  }

  function setSaved() {
    var now = new Date();
    var hh = String(now.getHours()).padStart(2, "0");
    var mm = String(now.getMinutes()).padStart(2, "0");
    var ss = String(now.getSeconds()).padStart(2, "0");
    setSaveMessage("Sparad " + hh + ":" + mm + ":" + ss, false);
  }

  function setButtonLabel(btn, text) {
    var label = btn.querySelector(".fu-btn__label");
    if (label) label.textContent = text;
    else btn.textContent = text;
  }

  function matches(task) {
    if (state.status && task.status !== state.status) return false;
    var q = state.q.trim().toLowerCase();
    if (!q) return true;
    return [
      task.id,
      task.orderNumber,
      task.date,
      task.category,
      task.description,
      task.owner,
      task.comment
    ].join(" ").toLowerCase().indexOf(q) !== -1;
  }

  function statusClass(status) {
    if (status === "Klar") return "is-done";
    if (status === "Pågår") return "is-doing";
    if (status === "Väntar") return "is-waiting";
    return "is-todo";
  }

  function paintStatus(card, status) {
    var cls = statusClass(status);
    card.classList.remove("is-done", "is-doing", "is-waiting", "is-todo");
    card.classList.add(cls);
    var select = card.querySelector("select");
    if (select) {
      select.classList.remove("is-done", "is-doing", "is-waiting", "is-todo");
      select.classList.add(cls);
    }
  }

  function renderTabs() {
    var wrap = $("fu-tabs");
    wrap.innerHTML = "";
    visibleTabs().forEach(function (tab) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fu-tab" + (tab.db_id === state.tabId ? " is-on" : "");
      btn.appendChild(document.createTextNode(tab.title));
      var count = document.createElement("span");
      count.className = "fu-tab__count";
      if (tab.total > 0 && tab.done === tab.total) count.classList.add("is-complete");
      count.textContent = tab.done + "/" + tab.total + " klara";
      btn.appendChild(count);
      btn.addEventListener("click", function () {
        state.tabId = tab.db_id;
        render();
      });
      wrap.appendChild(btn);
    });
  }

  function renderTabActions() {
    var tab = currentTab();
    var actions = $("fu-tab-actions");
    var note = $("fu-archive-note");
    var archivedCount = state.archivedTabs.length;
    actions.hidden = false;
    $("fu-archive-tab").hidden = viewingArchived() || !tab;
    $("fu-restore-tab").hidden = !viewingArchived() || !tab;
    $("fu-delete-tab").hidden = !tab;
    setButtonLabel(
      $("fu-toggle-archive"),
      viewingArchived()
        ? "Visa aktiva flikar"
        : (archivedCount ? "Arkiverade (" + archivedCount + ")" : "Arkiverade")
    );
    note.hidden = !viewingArchived() || !tab;
    $("fu-new-task").disabled = viewingArchived() || !tab;
  }

  function field(label, el) {
    var lab = document.createElement("label");
    lab.appendChild(document.createTextNode(label));
    lab.appendChild(el);
    return lab;
  }

  function scheduleSave(task, patch) {
    var key = String(task.db_id);
    pendingPatch[key] = Object.assign(pendingPatch[key] || {}, patch);
    clearTimeout(saveTimers[key]);
    saveTimers[key] = setTimeout(function () {
      var body = pendingPatch[key] || {};
      pendingPatch[key] = {};
      api("/uppfoljning/api/tasks/" + task.db_id, {
        method: "PATCH",
        body: JSON.stringify(body),
      }).then(function (data) {
        applyTask(data.task, data.tab);
        setSaved();
      }).catch(function (err) {
        setSaveMessage(err.message, true);
      });
    }, 350);
  }

  function applyTask(task, tabSummary) {
    var tab = state.tabs.find(function (item) { return item.db_id === (tabSummary && tabSummary.db_id); });
    if (!tab) return;
    tab.done = tabSummary.done;
    tab.total = tabSummary.total;
    tab.title = tabSummary.title;
    var idx = tab.tasks.findIndex(function (item) { return item.db_id === task.db_id; });
    if (idx >= 0) tab.tasks[idx] = task;
    else tab.tasks.push(task);
    renderTabs();
    renderReport();
  }

  function growComment(el) {
    el.style.height = "auto";
    el.style.height = Math.max(el.scrollHeight, 54) + "px";
  }

  function renderCards() {
    var tab = currentTab();
    var wrap = $("fu-cards");
    var empty = $("fu-empty");
    wrap.innerHTML = "";
    if (!state.loaded) {
      empty.hidden = false;
      empty.classList.add("is-loading");
      empty.textContent = "Laddar listor…";
      $("fu-report-wrap").hidden = true;
      return;
    }
    empty.classList.remove("is-loading");
    if (!tab) {
      empty.hidden = false;
      empty.textContent = viewingArchived()
        ? "Inga arkiverade flikar."
        : "Inga flikar ännu. Klistra in en lista eller skapa en flik.";
      $("fu-report-wrap").hidden = true;
      return;
    }
    empty.hidden = true;
    var readonly = viewingArchived();
    tab.tasks.filter(matches).forEach(function (task) {
      var card = document.createElement("article");
      card.className = "fu-card " + statusClass(task.status) + (readonly ? " is-readonly" : "");
      card.dataset.taskId = String(task.db_id);

      var head = document.createElement("div");
      head.className = "fu-card__head";
      var code = document.createElement("p");
      code.className = "fu-code";
      code.textContent = task.id;
      head.appendChild(code);
      card.appendChild(head);

      var order = document.createElement("input");
      order.className = "fu-order";
      order.value = task.orderNumber || "";
      order.dataset.key = task.db_id + ":orderNumber";
      order.disabled = readonly;
      order.addEventListener("focus", function () { focusedKey = order.dataset.key; });
      order.addEventListener("blur", function () { focusedKey = ""; });
      order.addEventListener("input", function () {
        task.orderNumber = order.value;
        scheduleSave(task, { orderNumber: order.value });
      });
      card.appendChild(field("Ordernummer", order));

      var date = document.createElement("input");
      date.value = task.date || "";
      date.placeholder = "2026-02-15";
      date.dataset.key = task.db_id + ":date";
      date.disabled = readonly;
      date.addEventListener("focus", function () { focusedKey = date.dataset.key; });
      date.addEventListener("blur", function () { focusedKey = ""; });
      date.addEventListener("input", function () {
        task.date = date.value;
        scheduleSave(task, { date: date.value });
      });
      card.appendChild(field("Datum", date));

      var cat = document.createElement("input");
      cat.value = task.category || "";
      cat.dataset.key = task.db_id + ":category";
      cat.disabled = readonly;
      cat.addEventListener("focus", function () { focusedKey = cat.dataset.key; });
      cat.addEventListener("blur", function () { focusedKey = ""; });
      cat.addEventListener("input", function () {
        task.category = cat.value;
        scheduleSave(task, { category: cat.value });
      });
      card.appendChild(field("Kategori", cat));

      var desc = document.createElement("textarea");
      desc.rows = 4;
      desc.value = task.description || "";
      desc.dataset.key = task.db_id + ":description";
      desc.disabled = readonly;
      desc.addEventListener("focus", function () { focusedKey = desc.dataset.key; });
      desc.addEventListener("blur", function () { focusedKey = ""; });
      desc.addEventListener("input", function () {
        task.description = desc.value;
        scheduleSave(task, { description: desc.value });
      });
      card.appendChild(field("Beskrivning", desc));

      var status = document.createElement("select");
      ["Ej påbörjad", "Pågår", "Väntar", "Klar"].forEach(function (name) {
        var opt = document.createElement("option");
        opt.value = name;
        opt.textContent = name;
        if (task.status === name) opt.selected = true;
        status.appendChild(opt);
      });
      status.dataset.key = task.db_id + ":status";
      status.disabled = readonly;
      status.classList.add(statusClass(task.status));
      status.addEventListener("focus", function () { focusedKey = status.dataset.key; });
      status.addEventListener("blur", function () { focusedKey = ""; });
      status.addEventListener("change", function () {
        task.status = status.value;
        paintStatus(card, status.value);
        scheduleSave(task, { status: status.value });
      });
      card.appendChild(field("Status", status));

      var owner = document.createElement("input");
      owner.value = task.owner || "";
      owner.dataset.key = task.db_id + ":owner";
      owner.disabled = readonly;
      owner.addEventListener("focus", function () { focusedKey = owner.dataset.key; });
      owner.addEventListener("blur", function () { focusedKey = ""; });
      owner.addEventListener("input", function () {
        task.owner = owner.value;
        scheduleSave(task, { owner: owner.value });
      });
      card.appendChild(field("Ansvarig", owner));

      var comment = document.createElement("textarea");
      comment.className = "fu-comment";
      comment.rows = 2;
      comment.value = task.comment || "";
      comment.dataset.key = task.db_id + ":comment";
      comment.disabled = readonly;
      comment.addEventListener("focus", function () { focusedKey = comment.dataset.key; });
      comment.addEventListener("blur", function () { focusedKey = ""; });
      comment.addEventListener("input", function () {
        task.comment = comment.value;
        growComment(comment);
        scheduleSave(task, { comment: comment.value });
      });
      requestAnimationFrame(function () { growComment(comment); });
      card.appendChild(field("Kommentar", comment));
      wrap.appendChild(card);
    });
  }

  var REPORT_STATUS_GROUPS = [
    { status: "Väntar", heading: "Väntar på beslut" },
    { status: "Pågår", heading: "Pågår" },
    { status: "Ej påbörjad", heading: "Ej påbörjad" },
    { status: "Klar", heading: "Klar" }
  ];

  function collapseWs(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function taskIdSortKey(code, index) {
    var text = String(code || "").trim();
    var match = text.match(/^([A-Za-zÅÄÖåäö]+)(\d+)(.*)$/);
    if (match) {
      return {
        bucket: 0,
        letters: match[1].toUpperCase(),
        num: parseInt(match[2], 10),
        rest: match[3],
        index: index
      };
    }
    return { bucket: 1, letters: text.toUpperCase(), num: 0, rest: "", index: index };
  }

  function compareTaskIds(a, b) {
    if (a.bucket !== b.bucket) return a.bucket - b.bucket;
    if (a.letters < b.letters) return -1;
    if (a.letters > b.letters) return 1;
    if (a.num !== b.num) return a.num - b.num;
    if (a.rest < b.rest) return -1;
    if (a.rest > b.rest) return 1;
    return a.index - b.index;
  }

  function formatReportLine(task) {
    var id = collapseWs(task.id);
    var order = collapseWs(task.orderNumber);
    var owner = collapseWs(task.owner);
    var comment = collapseWs(task.comment);
    var line = id;
    if (order) line += " · order " + order;
    if (comment) {
      if (owner) line += " [" + owner + "]";
      line += " – " + comment;
    } else if (owner) {
      line += " [" + owner + "]";
    }
    return line;
  }

  function renderReport() {
    var tab = currentTab();
    var wrap = $("fu-report-wrap");
    if (!tab) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    var tasks = tab.tasks || [];
    var done = typeof tab.done === "number" ? tab.done : tasks.filter(function (task) {
      return task.status === "Klar";
    }).length;
    var total = typeof tab.total === "number" ? tab.total : tasks.length;
    var lines = ['Här kommer status på "' + tab.title + '" (' + done + "/" + total + " klara):"];
    var groups = {};
    REPORT_STATUS_GROUPS.forEach(function (group) {
      groups[group.status] = [];
    });
    tasks.forEach(function (task, index) {
      var status = task.status;
      if (!groups[status]) status = "Ej påbörjad";
      groups[status].push({ task: task, key: taskIdSortKey(task.id, index) });
    });
    var blocks = [];
    REPORT_STATUS_GROUPS.forEach(function (group) {
      var items = groups[group.status];
      if (!items.length) return;
      items.sort(function (a, b) { return compareTaskIds(a.key, b.key); });
      var block = [group.heading + " (" + items.length + "):"];
      items.forEach(function (item) {
        block.push(formatReportLine(item.task));
      });
      blocks.push(block.join("\n"));
    });
    if (blocks.length) {
      lines.push("");
      lines.push(blocks.join("\n\n"));
    }
    $("fu-report").textContent = lines.join("\n");
  }

  function render() {
    var tabs = visibleTabs();
    if (!tabs.some(function (tab) { return tab.db_id === state.tabId; })) {
      state.tabId = tabs[0] ? tabs[0].db_id : null;
    }
    renderTabs();
    renderTabActions();
    renderCards();
    renderReport();
  }

  function mergeState(payload) {
    var keepFocus = focusedKey;
    var active = document.activeElement;
    var activeKey = active && active.dataset ? active.dataset.key : "";
    state.loaded = true;
    state.tabs = payload.tabs || [];
    state.archivedTabs = payload.archived_tabs || [];
    var tabs = visibleTabs();
    if (!tabs.some(function (tab) { return tab.db_id === state.tabId; })) {
      state.tabId = tabs[0] ? tabs[0].db_id : null;
    }
    if ((keepFocus || activeKey) && !viewingArchived()) {
      renderTabs();
      renderTabActions();
      renderReport();
      var tab = currentTab();
      if (!tab) return;
      tab.tasks.forEach(function (task) {
        ["orderNumber", "date", "category", "description", "owner", "comment"].forEach(function (name) {
          var key = task.db_id + ":" + name;
          if (key === keepFocus || key === activeKey) return;
          var el = document.querySelector('[data-key="' + key + '"]');
          if (el && el.value !== (task[name] || "")) el.value = task[name] || "";
        });
      });
      return;
    }
    render();
  }

  function loadState() {
    return api("/uppfoljning/api/state").then(function (data) {
      mergeState(data);
    }).catch(function (err) {
      state.loaded = true;
      $("fu-empty").hidden = false;
      $("fu-empty").classList.remove("is-loading");
      $("fu-empty").textContent = err.message;
    });
  }

  $("fu-status-filters").addEventListener("click", function (ev) {
    var btn = ev.target.closest("[data-status]");
    if (!btn) return;
    state.status = btn.getAttribute("data-status") || "";
    Array.prototype.forEach.call($("fu-status-filters").children, function (el) {
      el.classList.toggle("is-on", el === btn);
    });
    renderCards();
  });

  $("fu-search").addEventListener("input", function () {
    state.q = $("fu-search").value || "";
    renderCards();
  });

  $("fu-new-tab").addEventListener("click", function () {
    var title = window.prompt("Namn på ny flik", "");
    if (title === null) return;
    api("/uppfoljning/api/tabs", {
      method: "POST",
      body: JSON.stringify({ title: title }),
    }).then(function (data) {
      state.view = "active";
      state.tabId = data.tab.db_id;
      return loadState();
    }).then(setSaved);
  });

  $("fu-new-task").addEventListener("click", function () {
    var tab = currentTab();
    if (viewingArchived()) {
      window.alert("Återställ fliken innan du lägger till punkter.");
      return;
    }
    if (!tab) {
      window.alert("Skapa en flik först.");
      return;
    }
    api("/uppfoljning/api/tabs/" + tab.db_id + "/tasks", {
      method: "POST",
      body: JSON.stringify({ description: "" }),
    }).then(function () { return loadState(); }).then(setSaved);
  });

  $("fu-paste").addEventListener("click", function () {
    previewTasks = [];
    $("fu-paste-text").value = "";
    $("fu-preview").hidden = true;
    $("fu-paste-dialog").showModal();
  });
  $("fu-paste-cancel").addEventListener("click", function () {
    $("fu-paste-dialog").close();
  });
  $("fu-paste-preview").addEventListener("click", function () {
    api("/uppfoljning/api/parse", {
      method: "POST",
      body: JSON.stringify({ text: $("fu-paste-text").value }),
    }).then(function (data) {
      previewTasks = data.tasks || [];
      $("fu-preview-title").value = data.title || "";
      var list = $("fu-preview-list");
      list.innerHTML = "";
      previewTasks.forEach(function (task, idx) {
        var box = document.createElement("div");
        box.className = "fu-preview-item";
        var id = document.createElement("input");
        id.value = task.id;
        id.addEventListener("input", function () { previewTasks[idx].id = id.value; });
        var order = document.createElement("input");
        order.className = "fu-order";
        order.placeholder = "Ordernummer";
        order.value = task.orderNumber || "";
        order.addEventListener("input", function () { previewTasks[idx].orderNumber = order.value; });
        var date = document.createElement("input");
        date.placeholder = "Datum";
        date.value = task.date || "";
        date.addEventListener("input", function () { previewTasks[idx].date = date.value; });
        var cat = document.createElement("input");
        cat.placeholder = "Kategori";
        cat.value = task.category || "";
        cat.addEventListener("input", function () { previewTasks[idx].category = cat.value; });
        var desc = document.createElement("textarea");
        desc.rows = 4;
        desc.value = task.description || "";
        desc.addEventListener("input", function () { previewTasks[idx].description = desc.value; });
        box.appendChild(id);
        box.appendChild(order);
        box.appendChild(date);
        box.appendChild(cat);
        box.appendChild(desc);
        list.appendChild(box);
      });
      $("fu-preview").hidden = previewTasks.length === 0;
      if (!previewTasks.length) window.alert("Hittade inga punkter.");
    });
  });
  $("fu-paste-save").addEventListener("click", function () {
    api("/uppfoljning/api/import-list", {
      method: "POST",
      body: JSON.stringify({
        title: $("fu-preview-title").value,
        tasks: previewTasks,
      }),
    }).then(function (data) {
      $("fu-paste-dialog").close();
      state.view = "active";
      state.tabId = data.tab.db_id;
      return loadState();
    }).then(setSaved);
  });

  $("fu-export").addEventListener("click", function () {
    api("/uppfoljning/api/export").then(function (data) {
      var blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "uppfoljning-backup.json";
      a.click();
      URL.revokeObjectURL(a.href);
    });
  });

  $("fu-import-json").addEventListener("change", function () {
    var file = $("fu-import-json").files && $("fu-import-json").files[0];
    if (!file) return;
    file.text().then(function (text) {
      return api("/uppfoljning/api/import-json", { method: "POST", body: text });
    }).then(function () {
      $("fu-import-json").value = "";
      return loadState();
    }).then(setSaved).catch(function (err) {
      window.alert(err.message);
    });
  });

  $("fu-toggle-archive").addEventListener("click", function () {
    state.view = viewingArchived() ? "active" : "archived";
    state.tabId = null;
    render();
  });

  $("fu-archive-tab").addEventListener("click", function () {
    var tab = currentTab();
    if (!tab || viewingArchived()) return;
    api("/uppfoljning/api/tabs/" + tab.db_id, {
      method: "PATCH",
      body: JSON.stringify({ archived: true }),
    }).then(function () {
      state.tabId = null;
      return loadState();
    }).then(setSaved).catch(function (err) {
      window.alert(err.message);
    });
  });

  $("fu-restore-tab").addEventListener("click", function () {
    var tab = currentTab();
    if (!tab || !viewingArchived()) return;
    api("/uppfoljning/api/tabs/" + tab.db_id, {
      method: "PATCH",
      body: JSON.stringify({ archived: false }),
    }).then(function (data) {
      state.view = "active";
      state.tabId = data.tab.db_id;
      return loadState();
    }).then(setSaved).catch(function (err) {
      window.alert(err.message);
    });
  });

  $("fu-delete-tab").addEventListener("click", function () {
    var tab = currentTab();
    if (!tab) return;
    deleteTabId = tab.db_id;
    $("fu-delete-text").textContent =
      'Radera fliken "' + tab.title + '"? ' + pointLabel(tab.total) +
      " försvinner. Det går inte att ångra.";
    $("fu-delete-dialog").showModal();
  });
  $("fu-delete-cancel").addEventListener("click", function () {
    deleteTabId = null;
    $("fu-delete-dialog").close();
  });
  $("fu-delete-confirm").addEventListener("click", function () {
    if (!deleteTabId) return;
    var tabId = deleteTabId;
    deleteTabId = null;
    $("fu-delete-dialog").close();
    api("/uppfoljning/api/tabs/" + tabId, { method: "DELETE" }).then(function () {
      if (state.tabId === tabId) state.tabId = null;
      return loadState();
    }).then(setSaved).catch(function (err) {
      window.alert(err.message);
    });
  });

  $("fu-copy-report").addEventListener("click", function () {
    var text = $("fu-report").textContent || "";
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text);
    }
  });

  renderCards();
  loadState();
  setInterval(loadState, 5000);
})();
