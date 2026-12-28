(function () {
  "use strict";

  var state = { tabs: [], tabId: null, status: "", q: "" };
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

  function currentTab() {
    return state.tabs.find(function (tab) { return tab.db_id === state.tabId; }) || state.tabs[0] || null;
  }

  function setSaved() {
    var el = $("fu-save");
    var now = new Date();
    var hh = String(now.getHours()).padStart(2, "0");
    var mm = String(now.getMinutes()).padStart(2, "0");
    var ss = String(now.getSeconds()).padStart(2, "0");
    el.hidden = false;
    el.textContent = "Sparad " + hh + ":" + mm + ":" + ss;
  }

  function matches(task) {
    if (state.status && task.status !== state.status) return false;
    var q = state.q.trim().toLowerCase();
    if (!q) return true;
    return [task.id, task.owner, task.comment].join(" ").toLowerCase().indexOf(q) !== -1;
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
    state.tabs.forEach(function (tab) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fu-tab" + (tab.db_id === state.tabId ? " is-on" : "");
      btn.appendChild(document.createTextNode(tab.title + " "));
      var count = document.createElement("span");
      count.className = "fu-tab__done";
      count.textContent = tab.done + "/" + tab.total + " klara";
      btn.appendChild(count);
      btn.addEventListener("click", function () {
        state.tabId = tab.db_id;
        render();
      });
      wrap.appendChild(btn);
    });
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
        $("fu-save").hidden = false;
        $("fu-save").textContent = err.message;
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

  function renderCards() {
    var tab = currentTab();
    var wrap = $("fu-cards");
    var empty = $("fu-empty");
    wrap.innerHTML = "";
    if (!tab) {
      empty.hidden = false;
      $("fu-report-wrap").hidden = true;
      return;
    }
    empty.hidden = true;
    tab.tasks.filter(matches).forEach(function (task) {
      var card = document.createElement("article");
      card.className = "fu-card " + statusClass(task.status);
      card.dataset.taskId = String(task.db_id);

      var head = document.createElement("div");
      head.className = "fu-card__head";
      var code = document.createElement("p");
      code.className = "fu-code";
      code.textContent = task.id;
      head.appendChild(code);
      card.appendChild(head);

      var cat = document.createElement("input");
      cat.value = task.category || "";
      cat.dataset.key = task.db_id + ":category";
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
      owner.addEventListener("focus", function () { focusedKey = owner.dataset.key; });
      owner.addEventListener("blur", function () { focusedKey = ""; });
      owner.addEventListener("input", function () {
        task.owner = owner.value;
        scheduleSave(task, { owner: owner.value });
      });
      card.appendChild(field("Ansvarig", owner));

      var comment = document.createElement("textarea");
      comment.rows = 4;
      comment.value = task.comment || "";
      comment.dataset.key = task.db_id + ":comment";
      comment.addEventListener("focus", function () { focusedKey = comment.dataset.key; });
      comment.addEventListener("blur", function () { focusedKey = ""; });
      comment.addEventListener("input", function () {
        task.comment = comment.value;
        scheduleSave(task, { comment: comment.value });
      });
      card.appendChild(field("Kommentar", comment));
      wrap.appendChild(card);
    });
  }

  function renderReport() {
    var tab = currentTab();
    var wrap = $("fu-report-wrap");
    if (!tab) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    var lines = ['Här kommer status på "' + tab.title + '":'];
    tab.tasks.forEach(function (task) {
      lines.push(task.id + ". " + task.status + " [" + (task.owner || "") + "] – " + String(task.comment || "").replace(/\s+/g, " ").trim());
    });
    $("fu-report").textContent = lines.join("\n");
  }

  function render() {
    if (!state.tabId && state.tabs[0]) state.tabId = state.tabs[0].db_id;
    renderTabs();
    renderCards();
    renderReport();
  }

  function mergeState(payload) {
    var keepFocus = focusedKey;
    var active = document.activeElement;
    var activeKey = active && active.dataset ? active.dataset.key : "";
    state.tabs = payload.tabs || [];
    if (!state.tabs.some(function (tab) { return tab.db_id === state.tabId; })) {
      state.tabId = state.tabs[0] ? state.tabs[0].db_id : null;
    }
    if (keepFocus || activeKey) {
      renderTabs();
      renderReport();
      var tab = currentTab();
      if (!tab) return;
      tab.tasks.forEach(function (task) {
        ["category", "description", "owner", "comment"].forEach(function (name) {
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
      $("fu-empty").hidden = false;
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
      state.tabId = data.tab.db_id;
      return loadState();
    }).then(setSaved);
  });

  $("fu-new-task").addEventListener("click", function () {
    var tab = currentTab();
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
        var cat = document.createElement("input");
        cat.placeholder = "Kategori";
        cat.value = task.category || "";
        cat.addEventListener("input", function () { previewTasks[idx].category = cat.value; });
        var desc = document.createElement("textarea");
        desc.rows = 4;
        desc.value = task.description || "";
        desc.addEventListener("input", function () { previewTasks[idx].description = desc.value; });
        box.appendChild(id);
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

  $("fu-copy-report").addEventListener("click", function () {
    var text = $("fu-report").textContent || "";
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text);
    }
  });

  loadState();
  setInterval(loadState, 5000);
})();
