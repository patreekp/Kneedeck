/* Configuration page (DESIGN.md §3.6). Forms are generated from the field schemas sent by the server. ES5. */
(function () {
  "use strict";
  var t = KD.t, esc = KD.esc, $ = KD.$;
  var KINDS = ["navdata", "plans", "charts", "weather", "tiles", "terrain", "sim"];
  var state = null;

  function load(cb) {
    KD.api("GET", "/api/config", null, function (err, data) {
      if (err) { $("#main").innerHTML = '<p class="badge error">' + esc(KD.errText(err)) + "</p>"; return; }
      state = data;
      KD.api("GET", "/api/sync", null, function (e2, sy) {
        state.sync = e2 ? null : sy;
        KD.api("GET", "/api/tour/autoexport", null, function (e3, ax) {
          state.tourExport = e3 ? null : ax;
          KD.api("GET", "/api/live", null, function (e4, lv) {
            state.live = e4 ? null : lv;
            if (e4) return afterLoad();
            KD.api("GET", "/api/live/flights", null, function (e5, fl) { state.liveFlights = e5 ? [] : fl; afterLoad(); });
          });
        });
      });
    });
    function afterLoad() {
      KD.api("GET", "/api/checklists", null, function (e6, cls) {
        state.checklists = e6 ? null : cls;
        KD.api("GET", "/api/aircraft", null, function (e7, ac) { state.aircraft = e7 ? null : ac; afterLoad2(); });
      });
    }
    function afterLoad2() {
      var data = state;
      KD.applyTheme(data.general.values.theme);
      KD.loadLang(data.general.values.language, function () { render(); cb && cb(); });
    }
  }

  /* ---------- field rendering ---------- */
  function fieldInput(f, value, idPrefix, secretInfo) {
    var id = idPrefix + f.key, v = value == null ? "" : value;
    if (f.type === "bool") {
      return '<label class="sw"><input type="checkbox" id="' + id + '"' + (v ? " checked" : "") + "><span></span></label>";
    }
    if (f.type === "select") {
      var h = '<select id="' + id + '">';
      for (var i = 0; i < f.options.length; i++) {
        var o = f.options[i];
        h += '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(v) ? " selected" : "") + ">" + esc(t(o[1])) + "</option>";
      }
      return h + "</select>";
    }
    if (f.type === "secret") {
      var info = secretInfo || {};
      var ph = info.locked ? t("cfg.secret.locked") : info.set ? t("cfg.secret.set") : t("cfg.secret.unset");
      return '<input type="password" autocomplete="new-password" id="' + id + '" placeholder="' + esc(ph) + '"' +
        (info.locked ? " disabled" : "") + ">";
    }
    var type = f.type === "int" || f.type === "float" ? "number" : f.type === "url" ? "url" : "text";
    return '<input type="' + type + '" id="' + id + '" value="' + esc(v) + '"' +
      (f.type === "float" ? ' step="any"' : "") + (f.type === "path" ? ' class="mono"' : "") + ">";
  }

  function fieldRows(fields, values, idPrefix, secrets) {
    if (!fields.length) return '<p class="empty">' + esc(t("cfg.no_settings")) + "</p>";
    var h = "";
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i];
      h += '<div class="form-row"><label for="' + idPrefix + f.key + '">' + esc(t(f.label || f.key)) +
        (f.help ? '<span class="help">' + esc(t(f.help)) + "</span>" : "") + '</label><div class="ctl">' +
        fieldInput(f, values[f.key], idPrefix, secrets && secrets[f.key]) + "</div></div>";
    }
    return h;
  }

  function readFields(fields, idPrefix) {
    var out = {}, secrets = {};
    for (var i = 0; i < fields.length; i++) {
      var f = fields[i], el = document.getElementById(idPrefix + f.key);
      if (!el) continue;
      if (f.type === "secret") { if (el.value !== "") secrets[f.key] = el.value; continue; }
      out[f.key] = f.type === "bool" ? el.checked : el.value;
    }
    return { values: out, secrets: secrets };
  }

  /* ---------- sections ---------- */
  function secGeneral() {
    var g = state.general;
    return '<section id="general"><h2>' + esc(t("cfg.sec.general")) + '</h2><p class="lead">' + esc(t("cfg.sec.general.lead")) +
      '</p><div class="card" id="gen-form">' + fieldRows(g.fields, g.values, "g-") + "</div></section>";
  }

  function secServer() {
    var s = state.server, urls = "";
    for (var i = 0; i < s.addresses.length; i++) {
      var u = "http://" + s.addresses[i] + ":" + s.port + "/";
      urls += '<div class="addr"><img class="qr" alt="QR" src="/api/config/qr.svg?text=' + encodeURIComponent(u) + '">' +
        '<div><div class="mono" style="font-size:20px"><a href="' + esc(u) + '">' + esc(u) + "</a></div>" +
        '<div class="mut" style="font-size:13px">' + esc(t("cfg.server.qr")) + "</div></div></div>";
    }
    return '<section id="server"><h2>' + esc(t("cfg.sec.server")) + '</h2><p class="lead">' + esc(t("cfg.sec.server.lead")) +
      '</p><div class="card">' + (urls || '<p class="empty">' + esc(t("cfg.server.noaddr")) + "</p>") +
      '<p class="mut" style="font-size:14px">' + esc(t("cfg.server.docker")) + "</p>" +
      '<div class="form-row"><label>' + esc(t("cfg.server.data")) + '</label><div class="ctl mono">' + esc(s.data_dir) +
      "</div></div></div></section>";
  }

  function healthBadge(p) {
    if (p.phase) return '<span class="badge">' + esc(t("cfg.coming", { phase: p.phase })) + "</span>";
    if (!p.enabled) return '<span class="badge">' + esc(t("cfg.off")) + "</span>";
    if (!p.health) return "";
    var msg = p.health.message ? t(p.health.message, p.health.params) : "";
    return '<span class="badge ' + esc(p.health.status) + '" title="' + esc(msg) + '">' +
      esc(t("cfg.health." + p.health.status)) + (msg ? ": " + esc(msg) : "") + "</span>";
  }

  function provCard(kind, p, i, n) {
    var pre = "p-" + kind + "-" + p.id + "-";
    var caps = "";
    for (var c = 0; c < p.capabilities.length; c++) caps += '<span class="badge">' + esc(t("cap." + p.capabilities[c])) + "</span>";
    return '<div class="card prov' + (p.enabled ? "" : " off") + '" data-kind="' + kind + '" data-id="' + esc(p.id) + '">' +
      '<div class="prov-head"><label class="sw"><input type="checkbox" class="en"' + (p.enabled ? " checked" : "") +
      (p.phase ? " disabled" : "") + '><span></span></label><span class="name">' + esc(t(p.name)) + "</span>&nbsp; " + healthBadge(p) +
      '<span class="ord"><button class="btn sm up"' + (i === 0 ? " disabled" : "") + ' title="' + esc(t("cfg.priority.up")) + '">▲</button>' +
      '<button class="btn sm down"' + (i === n - 1 ? " disabled" : "") + ' title="' + esc(t("cfg.priority.down")) + '">▼</button></span></div>' +
      (p.description ? '<p class="desc">' + esc(t(p.description)) + "</p>" : "") +
      (caps ? '<div class="caps">' + caps + "</div>" : "") +
      actionsHtml(p) +
      '<div class="prov-body">' + fieldRows(p.fields, p.options, pre, p.secrets) + "</div></div>";
  }

  // buttons such as "Download" (work also while the source is off) + state of the last run
  function actionsHtml(p) {
    if (!p.actions || !p.actions.length) return "";
    var task = p.task, busy = task && task.running, h = '<div class="prov-actions">';
    for (var i = 0; i < p.actions.length; i++) {
      h += '<button class="btn sm act" data-action="' + esc(p.actions[i][0]) + '"' + (busy ? " disabled" : "") + ">" +
        esc(t(p.actions[i][1])) + "</button> ";
    }
    if (task) {
      var cls = busy ? "" : task.error ? "error" : "ok";
      var txt = task.message ? t(task.message, task.params) : "";
      var msg = busy ? (txt || t("cfg.task.running")) : (task.error || txt || t("cfg.task.done"));
      h += '<span class="badge ' + cls + '">' + esc(msg) + "</span>";
    }
    return h + "</div>";
  }

  var polling = {};
  function runAction(kind, id, action) {
    KD.api("POST", "/api/config/providers/" + kind + "/" + id + "/actions/" + action, {}, function (err) {
      if (err) return KD.toast(KD.errText(err), true);
      poll(kind);
    });
  }
  function poll(kind) {
    if (polling[kind]) return;
    polling[kind] = true;
    (function tick() {
      KD.api("GET", "/api/config/providers/" + kind, null, function (err, data) {
        if (err) { polling[kind] = false; return; }
        var running = false;
        for (var i = 0; i < data.length; i++) if (data[i].task && data[i].task.running) running = true;
        var box = document.getElementById("kind-" + kind);
        // refresh only the action rows and health badges, so that what the user is typing is kept
        for (var j = 0; j < data.length; j++) {
          var card = box && box.querySelector('.prov[data-id="' + data[j].id + '"]');
          if (!card) continue;
          var old = card.querySelector(".prov-actions");
          if (old) { var tmp = document.createElement("div"); tmp.innerHTML = actionsHtml(data[j]); old.parentNode.replaceChild(tmp.firstChild, old); }
          var badge = card.querySelector(".prov-head .badge");
          if (badge) { var tb = document.createElement("span"); tb.innerHTML = healthBadge(data[j]); if (tb.firstChild) badge.parentNode.replaceChild(tb.firstChild, badge); }
        }
        state.providers[kind] = mergeTasks(state.providers[kind], data);
        bindActions();
        if (running) setTimeout(tick, 1000); else polling[kind] = false;
      });
    })();
  }
  function mergeTasks(list, fresh) {
    for (var i = 0; i < list.length; i++) for (var j = 0; j < fresh.length; j++) {
      if (list[i].id === fresh[j].id) { list[i].task = fresh[j].task; list[i].health = fresh[j].health; }
    }
    return list;
  }
  function bindActions() {
    var acts = document.querySelectorAll(".prov .act");
    for (var a = 0; a < acts.length; a++) acts[a].onclick = function () {
      var card = this.parentNode.parentNode;
      runAction(card.getAttribute("data-kind"), card.getAttribute("data-id"), this.getAttribute("data-action"));
    };
  }

  function secProviders() {
    var h = '<section id="sources"><h2>' + esc(t("cfg.sec.sources")) + '</h2><p class="lead">' + esc(t("cfg.sec.sources.lead")) + "</p>";
    for (var k = 0; k < KINDS.length; k++) {
      var kind = KINDS[k], list = state.providers[kind] || [];
      h += '<div class="kind" id="kind-' + kind + '"><h3 class="mut" style="margin:18px 0 8px">' + esc(t("kind." + kind)) + "</h3>";
      if (!list.length) h += '<div class="card empty">' + esc(t("cfg.no_providers")) + "</div>";
      for (var i = 0; i < list.length; i++) h += provCard(kind, list[i], i, list.length);
      if (list.length) h += '<div class="actions"><button class="btn pri save-kind" data-kind="' + kind + '">' + esc(t("common.save")) + "</button></div>";
      h += "</div>";
    }
    return h + "</section>";
  }

  function secModules() {
    var h = '<section id="modules"><h2>' + esc(t("cfg.sec.modules")) + '</h2><p class="lead">' + esc(t("cfg.sec.modules.lead")) + '</p><div class="card">';
    for (var i = 0; i < state.modules.length; i++) {
      var m = state.modules[i];
      var note = m.core ? t("cfg.mod.core") : m.phase ? t("cfg.coming", { phase: m.phase }) : "";
      h += '<div class="mod"><label class="sw"><input type="checkbox" class="mod-en" data-id="' + esc(m.id) + '"' +
        (m.enabled ? " checked" : "") + (m.core || m.phase ? " disabled" : "") + '><span></span></label><div class="txt">' +
        esc(t(m.name)) + (note ? ' <span class="badge">' + esc(note) + "</span>" : "") + "<small>" + esc(t(m.description)) + "</small></div></div>";
      if (m.id === "live" && m.enabled) h += '<div class="mod-opts">' + liveHtml() + "</div>";
      if (m.fields && m.fields.length && m.enabled) {
        h += '<div class="mod-opts" data-id="' + esc(m.id) + '">' + fieldRows(m.fields, m.options, "m-" + m.id + "-") +
          (m.id === "tour" ? tourExportHtml() : "") +
          '<div class="actions"><button class="btn pri mod-save" data-id="' + esc(m.id) + '">' + esc(t("common.save")) + "</button></div></div>";
      }
    }
    return h + "</div></section>";
  }

  function liveHtml() {
    var lv = state.live || {}, s = lv.state, r = lv.replay || {}, fl = state.liveFlights || [];
    var now = s ? '<span class="badge ok">' + esc(s.src) + " · " + esc(s.lat.toFixed(3) + ", " + s.lon.toFixed(3)) + " · " +
      esc(Math.round(s.alt || 0) + " ft · " + Math.round(s.gs || 0) + " kt") + "</span>" : '<span class="badge">' + esc(t("cfg.live.none")) + "</span>";
    var opts = "";
    for (var i = 0; i < fl.length; i++) opts += '<option value="' + fl[i].id + '">' + esc(fl[i].date + " " + fl[i].dep + " → " + fl[i].arr) + "</option>";
    return '<div class="form-row"><label>' + esc(t("cfg.live.now")) + '</label><div class="ctl">' + now + "</div></div>" +
      '<div class="form-row"><label>' + esc(t("cfg.live.replay")) + '<span class="help">' + esc(t("cfg.live.replay.help")) + '</span></label><div class="ctl">' +
      (fl.length ? '<select id="lv-flight">' + opts + '</select> <select id="lv-speed"><option value="1">×1</option><option value="10" selected>×10</option><option value="30">×30</option><option value="60">×60</option></select> ' +
        '<button class="btn sm pri" id="lv-start">▶</button> <button class="btn sm" id="lv-stop">■</button>' +
        (r.running ? ' <span class="badge warning">' + esc(t("cfg.live.replaying", {at: r.at, n: r.points})) + "</span>" : "")
        : '<span class="mut">' + esc(t("cfg.live.no_logbook")) + "</span>") + "</div></div>";
  }

  function tourExportHtml() {
    var x = state.tourExport || {}, line;
    if (x.off || !x.at) line = '<span class="badge">' + esc(t("cfg.tour.export.off")) + "</span>";
    else if (x.error) line = '<span class="badge error">' + esc(x.error) + "</span>";
    else line = '<span class="badge ok">' + esc(t("cfg.tour.export.at", {at: new Date(x.at).toLocaleString(state.general.values.language)})) +
      '</span><br><span class="mut mono" style="font-size:13px">' + (x.files || []).map(esc).join("<br>") + "</span>";
    return '<div class="form-row"><label>' + esc(t("cfg.tour.export")) + '</label><div class="ctl">' + line +
      ' <button class="btn sm" id="tour-export-now">' + esc(t("cfg.tour.export.now")) + "</button></div></div>";
  }

  /* ---------- sync: files from the sim PC ---------- */
  function ago(ts) {
    var m = Math.round((Date.now() / 1000 - ts) / 60);
    return m < 1 ? t("cfg.sync.now") : m < 60 ? t("cfg.sync.min", {n: m}) : t("cfg.sync.hours", {n: Math.floor(m / 60)});
  }
  function mb(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
  function secSync() {
    var sy = state.sync || {files: [], agent: null}, a = sy.agent;
    var agent = a ? '<span class="badge ' + (Date.now() / 1000 - a.seen < 60 ? "ok" : "warning") + '">' +
        esc(t("cfg.sync.agent_seen", {host: a.host || "?", ago: ago(a.seen)})) + "</span>" +
        (a.message ? ' <span class="badge error">' + esc(a.message) + "</span>" : "")
      : '<span class="badge">' + esc(t("cfg.sync.no_agent")) + "</span>";
    var rows = "";
    for (var i = 0; i < sy.files.length; i++) {
      var f = sy.files[i];
      rows += '<div class="form-row"><label class="mono" style="font-size:14px">' + esc(f.name) + '</label><div class="ctl">' +
        esc(mb(f.size)) + " · " + esc(t("cfg.sync.modified")) + " " + esc(new Date(f.mtime * 1000).toLocaleString(state.general.values.language)) +
        (f.received ? " · " + esc(t("cfg.sync.received")) + " " + esc(ago(f.received)) : "") +
        ' <button class="btn sm sync-del" data-name="' + esc(f.name) + '">✕</button></div></div>';
    }
    return '<section id="sync"><h2>' + esc(t("cfg.sec.sync")) + '</h2><p class="lead">' + esc(t("cfg.sec.sync.lead")) + "</p>" +
      '<div class="card"><h3>' + esc(t("cfg.sync.agent")) + "</h3><p>" + agent + "</p>" +
      '<p class="mut" style="font-size:14px">' + esc(t("cfg.sync.agent.help")) + "</p>" +
      '<div class="actions" style="text-align:left"><button class="btn pri" id="sync-now">' + esc(t("cfg.sync.now_btn")) + "</button></div></div>" +
      '<div class="card"><h3>' + esc(t("cfg.sync.files")) + "</h3>" + (rows || '<p class="empty">' + esc(t("cfg.sync.no_files")) + "</p>") + "</div>" +
      '<div class="card"><h3>' + esc(t("cfg.sync.upload")) + '</h3><p class="mut" style="font-size:14px">' + esc(t("cfg.sync.upload.help")) + "</p>" +
      '<input type="file" id="sync-file" multiple accept=".sqlite,.lnmpln,.pln"> <span id="sync-progress" class="mut"></span></div>' +
      '<div class="card"><h3>' + esc(t("cfg.sync.shared")) + '</h3><p class="mut" style="font-size:14px">' + esc(t("cfg.sync.shared.help")) + "</p></div>" +
      "</section>";
  }

  // raw upload with progress (an LNM database is ~1 GB); asks the PIN on 401
  function uploadOne(file, done) {
    var name = /\.sqlite$/i.test(file.name) ? file.name : "plans/" + file.name;
    var x = new XMLHttpRequest();
    x.open("PUT", "/api/sync/file?name=" + encodeURIComponent(name) + "&mtime=" + Math.round((file.lastModified || Date.now()) / 1000));
    var pin = sessionStorage.getItem("kd.pin");
    if (pin) x.setRequestHeader("X-Kneedeck-Pin", pin);
    x.upload.onprogress = function (e) {
      if (e.lengthComputable) $("#sync-progress").textContent = file.name + " " + Math.round(100 * e.loaded / e.total) + "%";
    };
    x.onload = function () {
      if (x.status === 401) return KD.askPin(function (ok) { if (ok) uploadOne(file, done); else done(t("cfg.pin.wrong")); });
      var err = null;
      if (x.status !== 200) { try { err = JSON.parse(x.responseText).detail; } catch (e) { err = "HTTP " + x.status; } }
      done(err);
    };
    x.onerror = function () { done(t("common.offline")); };
    x.send(file);
  }

  /* ---------- content: checklists (P7a) ---------- */
  function secContent() {
    var h = '<section id="content"><h2>' + esc(t("cfg.sec.content")) + '</h2><p class="lead">' + esc(t("cfg.sec.content.lead")) + '</p><div class="card"><h3>' + esc(t("cfg.ck.title")) + "</h3>";
    var cls = state.checklists;
    if (!cls) return h + '<p class="empty">' + esc(t("cfg.ck.off")) + "</p></div>" + acCard() + "</section>";
    for (var i = 0; i < cls.length; i++) {
      var c = cls[i], id = ' data-id="' + esc(c.id) + '" data-name="' + esc(c.aircraft) + '"';
      h += '<div class="form-row"><label>' + esc(c.aircraft) + ' <span class="help mono">' + esc(c.id) + (c.source_name ? " · " + esc(c.source_name) : "") + "</span></label>" +
        '<div class="ctl" style="text-align:right">' + (c.example ? '<span class="badge">' + esc(t("cfg.ck.example")) + "</span> " : "") +
        (c.example ? "" : '<button class="btn sm pri ck-edit"' + id + ">" + esc(t("cfg.ck.edit")) + "</button> ") +
        '<a class="btn sm" href="/api/pack?checklist=' + encodeURIComponent(c.id) + '" download title="' + esc(t("cfg.pack.export")) + '">⤓</a> ' +
        '<button class="btn sm ck-dup"' + id + ">" + esc(t("cfg.ck.dup")) + "</button> " +
        (c.example ? "" : '<button class="btn sm danger ck-del"' + id + ">✕</button>") + "</div></div>";
    }
    if (!cls.length) h += '<p class="empty">' + esc(t("cfg.ck.none")) + "</p>";
    return h + '<div class="actions"><button class="btn" id="ck-import">' + esc(t("cfg.ck.import")) + '</button> <button class="btn pri" id="ck-new">+ ' +
      esc(t("cfg.ck.new")) + "</button></div></div>" + acCard() + "</section>";
  }

  /* ---------- aircraft profiles (P7c) ---------- */
  function acCard() {
    var ac = state.aircraft, h = '<div class="card" id="ac-card"><h3>' + esc(t("cfg.ac.title")) + '</h3><p class="mut" style="font-size:14px;margin-top:0">' +
      esc(t("cfg.ac.lead")) + "</p>";
    if (!ac) return h + '<p class="empty">' + esc(t("common.error")) + "</p></div>";
    for (var i = 0; i < ac.profiles.length; i++) {
      var p = ac.profiles[i], id = ' data-id="' + esc(p.id) + '" data-name="' + esc(p.name) + '"';
      var info = [p.match ? "🔎 " + p.match : "", p.tas ? p.tas + " kt" : "", p.ff ? p.ff + " " + p.fuel_unit + "/h" : "",
                  p.reg || ""].filter(function (x) { return x; }).join(" · ");
      h += '<div class="form-row"><label>' + esc(p.name) + ' <span class="help">' + esc(info) + "</span></label>" +
        '<div class="ctl" style="text-align:right">' + (p.example ? '<span class="badge">' + esc(t("cfg.ck.example")) + "</span> " : "") +
        (p.example ? "" : '<button class="btn sm pri ac-edit"' + id + ">" + esc(t("cfg.ck.edit")) + "</button> ") +
        '<a class="btn sm" href="/api/pack?profile=' + encodeURIComponent(p.id) + '" download title="' + esc(t("cfg.pack.export.ac")) + '">⤓</a> ' +
        '<button class="btn sm ac-dup"' + id + ">" + esc(t("cfg.ck.dup")) + "</button> " +
        (p.example ? "" : '<button class="btn sm danger ac-del"' + id + ">✕</button>") + "</div></div>";
    }
    return h + '<p class="mut" style="font-size:13px">' + esc(t("cfg.pack.help")) + '</p><div class="actions"><input type="file" id="pack-file" accept=".json,application/json" style="display:none">' +
      '<button class="btn" id="pack-import">' + esc(t("cfg.pack.import")) + '</button> <button class="btn pri" id="ac-new">+ ' + esc(t("cfg.ac.new")) + "</button></div></div>";
  }

  // the checklist field is a choice among the checklists
  function acFields() {
    var out = [], fs = state.aircraft.fields;
    for (var i = 0; i < fs.length; i++) {
      var f = fs[i];
      if (f.key === "checklist") {
        var opts = [["", "—"]], cls = state.checklists || [];
        for (var j = 0; j < cls.length; j++) opts.push([cls[j].id, cls[j].aircraft]);
        f = { key: f.key, type: "select", label: f.label, help: f.help, options: opts };
      }
      out.push(f);
    }
    return out;
  }

  function acEdit(id) {
    var prof = null, ps = state.aircraft.profiles;
    for (var i = 0; i < ps.length; i++) if (ps[i].id === id) prof = ps[i];
    if (!prof) return;
    var fields = acFields(), m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = '<div class="card" style="max-width:720px;max-height:92vh;overflow-y:auto"><h3>' + esc(prof.name) + "</h3>" +
      fieldRows(fields, prof, "ac-") + '<div class="actions"><button class="btn" id="ac-no">' + esc(t("common.cancel")) +
      '</button> <button class="btn pri" id="ac-ok">' + esc(t("common.save")) + "</button></div></div>";
    document.body.appendChild(m);
    $("#ac-no", m).onclick = function () { document.body.removeChild(m); };
    $("#ac-ok", m).onclick = function () {
      KD.api("PUT", "/api/aircraft/" + id, readFields(fields, "ac-").values, function (err) {
        if (err) return KD.toast(KD.errText(err), true);
        document.body.removeChild(m);
        KD.toast(t("common.saved"));
        reloadContent();
      });
    };
  }

  function bindAircraft() {
    var pi = $("#pack-import"), pf = $("#pack-file");
    if (pi) pi.onclick = function () { pf.value = ""; pf.click(); };
    if (pf) pf.onchange = function () {
      var f = this.files[0];
      if (!f) return;
      var rd = new FileReader();
      rd.onload = function () {
        var pack;
        try { pack = JSON.parse(rd.result); } catch (e) { return KD.toast(t("cfg.pack.bad"), true); }
        KD.api("POST", "/api/pack", pack, function (err, r) {
          if (err) return KD.toast(KD.errText(err), true);
          KD.toast(t("cfg.pack.done", { what: [r.profile, r.checklist].filter(function (x) { return x; }).join(" + ") }));
          reloadContent();
        });
      };
      rd.readAsText(f);
    };
    var nb = $("#ac-new");
    if (nb) nb.onclick = function () {
      KD.dialog(t("cfg.ac.new"), { input: "", text: t("cfg.ck.name") }, function (name) { acCreate({ name: name }); });
    };
    var b = document.querySelectorAll(".ac-edit");
    for (var i = 0; i < b.length; i++) b[i].onclick = function () { acEdit(this.getAttribute("data-id")); };
    b = document.querySelectorAll(".ac-dup");
    for (i = 0; i < b.length; i++) b[i].onclick = function () {
      var id = this.getAttribute("data-id");
      KD.dialog(t("cfg.ck.dup"), { input: this.getAttribute("data-name").replace(/ \(example\)$/, "") + " " + t("cfg.ck.copy"), text: t("cfg.ck.name") },
        function (name) { acCreate({ name: name, copy_of: id }); });
    };
    b = document.querySelectorAll(".ac-del");
    for (i = 0; i < b.length; i++) b[i].onclick = function () {
      var id = this.getAttribute("data-id");
      KD.dialog(t("cfg.ac.del"), { text: this.getAttribute("data-name"), danger: true, ok: t("cfg.cked.del") }, function () {
        KD.api("DELETE", "/api/aircraft/" + id, null, function (err) {
          if (err) return KD.toast(KD.errText(err), true);
          reloadContent();
        });
      });
    };
  }

  function acCreate(body) {
    KD.api("POST", "/api/aircraft", body, function (err, r) {
      if (err) return KD.toast(KD.errText(err), true);
      reloadContent(function () { acEdit(r.id); });
    });
  }

  function reloadContent(after) {
    KD.api("GET", "/api/checklists", null, function (err, cls) {
      state.checklists = err ? null : cls;
      var sec = $("#content"), tmp = document.createElement("div");
      KD.api("GET", "/api/aircraft", null, function (e2, ac) {
        if (!e2) state.aircraft = ac;
        tmp.innerHTML = secContent();
        sec.parentNode.replaceChild(tmp.firstChild, sec);
        bindContent();
        if (typeof after === "function") after();
      });
    });
  }

  function newChecklist(body) {
    KD.api("POST", "/api/checklists", body, function (err, r) {
      if (err) return KD.toast(KD.errText(err), true);
      reloadContent();
      KD.editChecklist(r.id, reloadContent);
    });
  }

  // PDF -> draft checklist (P7b): file, aircraft name, first page; then the editor opens on the draft
  function importDialog() {
    var m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = '<div class="card" style="max-width:480px"><h3>' + esc(t("cfg.ck.import")) + '</h3><p class="mut" style="font-size:14px;margin-top:0">' +
      esc(t("cfg.ck.import.help")) + '</p><input type="file" id="imp-file" accept=".pdf,application/pdf" style="margin-bottom:10px">' +
      '<div class="form-row"><label for="imp-name">' + esc(t("cfg.ck.name")) + '</label><div class="ctl"><input type="text" id="imp-name" style="width:100%"></div></div>' +
      '<div class="form-row"><label for="imp-page">' + esc(t("cfg.ck.import.page")) + '<span class="help">' + esc(t("cfg.ck.import.page.help")) +
      '</span></label><div class="ctl"><input type="number" id="imp-page" value="1" min="1" style="width:90px"></div></div>' +
      '<p class="mut" id="imp-msg" style="min-height:1.4em"></p><div style="text-align:right"><button class="btn" id="imp-no">' + esc(t("common.cancel")) +
      '</button> <button class="btn pri" id="imp-ok">' + esc(t("cfg.ck.import.go")) + "</button></div></div>";
    document.body.appendChild(m);
    var busy = false;
    $("#imp-file", m).onchange = function () {
      var f = this.files[0], nm = $("#imp-name", m);
      if (f && !nm.value) nm.value = f.name.replace(/\.pdf$/i, "").replace(/_+/g, " ");
    };
    $("#imp-no", m).onclick = function () { if (!busy) document.body.removeChild(m); };
    $("#imp-ok", m).onclick = function () {
      var f = $("#imp-file", m).files[0], name = $("#imp-name", m).value.replace(/^\s+|\s+$/g, ""), msg = $("#imp-msg", m);
      msg.className = "mut";
      if (!f || !name || busy) { msg.textContent = t("cfg.ck.import.need"); return; }
      busy = true;
      $("#imp-ok", m).disabled = true;
      var url = "/api/checklists/import?aircraft=" + encodeURIComponent(name) + "&filename=" + encodeURIComponent(f.name) +
        "&first_page=" + (parseInt($("#imp-page", m).value, 10) || 1);
      KD.putFile(url, f, function (pc) { msg.textContent = pc < 100 ? pc + "%" : t("cfg.ck.import.reading"); }, function (err, r) {
        busy = false;
        $("#imp-ok", m).disabled = false;
        if (err) { msg.textContent = err; msg.className = "badge error"; return; }
        document.body.removeChild(m);
        reloadContent();
        KD.editChecklist(r.id, reloadContent, r);
      }, "POST");
    };
  }

  function bindContent() {
    bindAircraft();
    var ib = $("#ck-import");
    if (ib) ib.onclick = importDialog;
    var nb = $("#ck-new");
    if (nb) nb.onclick = function () {
      KD.dialog(t("cfg.ck.new"), { input: "", text: t("cfg.ck.name") }, function (name) { newChecklist({ aircraft: name }); });
    };
    var b = document.querySelectorAll(".ck-edit");
    for (var i = 0; i < b.length; i++) b[i].onclick = function () { KD.editChecklist(this.getAttribute("data-id"), reloadContent); };
    b = document.querySelectorAll(".ck-dup");
    for (i = 0; i < b.length; i++) b[i].onclick = function () {
      var id = this.getAttribute("data-id");
      KD.dialog(t("cfg.ck.dup"), { input: this.getAttribute("data-name") + " " + t("cfg.ck.copy"), text: t("cfg.ck.name") },
        function (name) { newChecklist({ aircraft: name, copy_of: id }); });
    };
    b = document.querySelectorAll(".ck-del");
    for (i = 0; i < b.length; i++) b[i].onclick = function () {
      var id = this.getAttribute("data-id");
      KD.dialog(t("cfg.ck.del"), { text: this.getAttribute("data-name") + " — " + t("cfg.ck.del.text"), danger: true, ok: t("cfg.cked.del") }, function () {
        KD.api("DELETE", "/api/checklist/" + id, null, function (err) {
          if (err) return KD.toast(KD.errText(err), true);
          reloadContent();
        });
      });
    };
  }

  function secSecurity() {
    var s = state.security;
    var h = '<section id="security"><h2>' + esc(t("cfg.sec.security")) + '</h2><p class="lead">' + esc(t("cfg.sec.security.lead")) + '</p><div class="card">';
    if (s.pin_locked) return h + '<p class="mut">' + esc(t("cfg.pin.locked")) + "</p></div></section>";
    h += '<p><span class="badge ' + (s.pin_set ? "ok" : "") + '">' + esc(t(s.pin_set ? "cfg.pin.on" : "cfg.pin.off")) + "</span></p>";
    if (s.pin_set) h += '<div class="form-row"><label for="pin-cur">' + esc(t("cfg.pin.current")) + '</label><div class="ctl"><input type="password" inputmode="numeric" id="pin-cur"></div></div>';
    h += '<div class="form-row"><label for="pin-new">' + esc(t("cfg.pin.new")) + '<span class="help">' + esc(t("cfg.pin.rule")) +
      '</span></label><div class="ctl"><input type="password" inputmode="numeric" id="pin-new"></div></div><div class="actions">' +
      (s.pin_set ? '<button class="btn danger" id="pin-del">' + esc(t("cfg.pin.remove")) + "</button> " : "") +
      '<button class="btn pri" id="pin-save">' + esc(t("cfg.pin.save")) + "</button></div>";
    return h + "</div></section>";
  }

  var SECTIONS = [["general", "cfg.sec.general"], ["server", "cfg.sec.server"], ["sources", "cfg.sec.sources"], ["sync", "cfg.sec.sync"],
                  ["modules", "cfg.sec.modules"], ["content", "cfg.sec.content"], ["security", "cfg.sec.security"]];

  function render() {
    document.title = "Kneedeck · " + t("cfg.title");
    var nodes = document.querySelectorAll("[data-t]");
    for (var n = 0; n < nodes.length; n++) nodes[n].textContent = t(nodes[n].getAttribute("data-t"));
    var nav = "";
    for (var i = 0; i < SECTIONS.length; i++) nav += '<a href="#' + SECTIONS[i][0] + '">' + esc(t(SECTIONS[i][1])) + "</a>";
    $("#side").innerHTML = nav;
    $("#main").innerHTML = secGeneral() + secServer() + secProviders() + secSync() + secModules() + secContent() + secSecurity();
    bind();
  }

  /* ---------- actions ---------- */
  function bind() {
    // General: save on every change
    var g = state.general.fields;
    for (var i = 0; i < g.length; i++) {
      document.getElementById("g-" + g[i].key).onchange = function () {
        var vals = readFields(g, "g-").values;
        KD.api("PUT", "/api/config/general", vals, function (err, data) {
          if (err) return KD.toast(KD.errText(err), true);
          var relang = data.language !== state.general.values.language || data.theme !== state.general.values.theme;
          state.general.values = data;
          KD.toast(t("common.saved"));
          if (relang) load();
        });
      };
    }

    // Providers: enable switch shows/hides the body; arrows reorder; Save per kind
    var cards = document.querySelectorAll(".prov");
    for (var c = 0; c < cards.length; c++) (function (card) {
      $(".en", card).onchange = function () { card.className = "card prov" + (this.checked ? "" : " off"); };
      $(".up", card).onclick = function () { move(card, -1); };
      $(".down", card).onclick = function () { move(card, 1); };
    })(cards[c]);
    bindActions();
    for (var k = 0; k < KINDS.length; k++) {   // resume following an action started before a reload
      var lst = state.providers[KINDS[k]] || [];
      for (var q = 0; q < lst.length; q++) if (lst[q].task && lst[q].task.running) poll(KINDS[k]);
    }
    var saves = document.querySelectorAll(".save-kind");
    for (var s = 0; s < saves.length; s++) saves[s].onclick = function () { saveKind(this.getAttribute("data-kind")); };

    // Modules
    var mods = document.querySelectorAll(".mod-en");
    for (var m = 0; m < mods.length; m++) mods[m].onchange = function () {
      var box = this;
      KD.api("PUT", "/api/config/modules/" + box.getAttribute("data-id"), { enabled: box.checked }, function (err, data) {
        if (err) { box.checked = !box.checked; return KD.toast(KD.errText(err), true); }
        state.modules = data;
        if (box.getAttribute("data-id") === "live" || box.getAttribute("data-id") === "checklists") return load();
        render();
        location.hash = "modules";
        KD.toast(t("common.saved"));
      });
    };

    var msaves = document.querySelectorAll(".mod-save");
    for (var ms = 0; ms < msaves.length; ms++) msaves[ms].onclick = function () {
      var id = this.getAttribute("data-id"), mod = null;
      for (var q = 0; q < state.modules.length; q++) if (state.modules[q].id === id) mod = state.modules[q];
      KD.api("PUT", "/api/config/modules/" + id + "/options", readFields(mod.fields, "m-" + id + "-").values, function (err, data) {
        if (err) return KD.toast(KD.errText(err), true);
        state.modules = data;
        KD.toast(t("common.saved"));
        setTimeout(load, 1500);    // the export runs in the background: show its result
      });
    };
    var lvs = $("#lv-start"), lvx = $("#lv-stop");
    if (lvs) lvs.onclick = function () {
      KD.api("POST", "/api/live/replay", {flight: +$("#lv-flight").value, speed: +$("#lv-speed").value}, function (err) {
        if (err) return KD.toast(KD.errText(err), true);
        KD.toast(t("cfg.live.started"));
        setTimeout(load, 1500);
      });
    };
    if (lvx) lvx.onclick = function () {
      KD.api("DELETE", "/api/live/replay", null, function (err) { if (err) return KD.toast(KD.errText(err), true); load(); });
    };
    var ten = $("#tour-export-now");
    if (ten) ten.onclick = function () {
      KD.api("POST", "/api/tour/autoexport", {}, function (err, data) {
        if (err) return KD.toast(KD.errText(err), true);
        state.tourExport = data;
        render();
        location.hash = "modules";
        KD.toast(data.error ? data.error : t(data.off ? "cfg.tour.export.off" : "cfg.tour.export.done"), !!data.error);
      });
    };

    // Sync
    var sn = $("#sync-now");
    if (sn) sn.onclick = function () {
      KD.api("POST", "/api/sync/request", {}, function (err) {
        if (err) return KD.toast(KD.errText(err), true);
        KD.toast(t(state.sync && state.sync.agent ? "cfg.sync.requested" : "cfg.sync.requested_noagent"));
      });
    };
    var dels = document.querySelectorAll(".sync-del");
    for (var di = 0; di < dels.length; di++) dels[di].onclick = function () {
      var n = this.getAttribute("data-name");
      KD.api("DELETE", "/api/sync/file?name=" + encodeURIComponent(n), null, function (err) {
        if (err) return KD.toast(KD.errText(err), true);
        load();
      });
    };
    var sf = $("#sync-file");
    if (sf) sf.onchange = function () {
      var files = Array.prototype.slice.call(this.files), errors = [];
      (function next() {
        var f = files.shift();
        if (!f) {
          $("#sync-progress").textContent = "";
          if (errors.length) KD.toast(errors.join(" · "), true); else KD.toast(t("cfg.sync.uploaded"));
          return load();
        }
        uploadOne(f, function (err) { if (err) errors.push(f.name + ": " + err); next(); });
      })();
    };

    bindContent();

    // PIN
    var ps = $("#pin-save"), pd = $("#pin-del");
    if (ps) ps.onclick = function () { setPin($("#pin-new").value); };
    if (pd) pd.onclick = function () { setPin(""); };
  }

  function move(card, dir) {
    var kind = card.getAttribute("data-kind"), list = state.providers[kind], id = card.getAttribute("data-id");
    collect(kind);   // keep what was typed
    for (var i = 0; i < list.length; i++) if (list[i].id === id) break;
    var j = i + dir;
    if (j < 0 || j >= list.length) return;
    var tmp = list[i]; list[i] = list[j]; list[j] = tmp;
    var box = document.getElementById("kind-" + kind), html = '<h3 class="mut" style="margin:18px 0 8px">' + esc(t("kind." + kind)) + "</h3>";
    for (var k = 0; k < list.length; k++) html += provCard(kind, list[k], k, list.length);
    html += '<div class="actions"><button class="btn pri save-kind" data-kind="' + kind + '">' + esc(t("common.save")) + "</button></div>";
    box.innerHTML = html;
    bind();
    KD.toast(t("cfg.priority.unsaved"));
  }

  // read the DOM of one kind back into state (order, enabled, options, typed secrets)
  function collect(kind) {
    var list = state.providers[kind], entries = [];
    for (var i = 0; i < list.length; i++) {
      var p = list[i], card = document.querySelector('.prov[data-kind="' + kind + '"][data-id="' + p.id + '"]');
      var r = readFields(p.fields, "p-" + kind + "-" + p.id + "-");
      p.enabled = card ? $(".en", card).checked : p.enabled;
      p.options = r.values;
      p._secrets = r.secrets;
      entries.push({ id: p.id, enabled: p.enabled, options: r.values, secrets: r.secrets });
    }
    return entries;
  }

  function saveKind(kind) {
    KD.api("PUT", "/api/config/providers/" + kind, collect(kind), function (err, data) {
      if (err) return KD.toast(KD.errText(err), true);
      state.providers[kind] = data;
      render();
      location.hash = "kind-" + kind;
      KD.toast(t("common.saved"));
    });
  }

  function setPin(newPin) {
    var cur = $("#pin-cur");
    KD.api("PUT", "/api/config/pin", { current: cur ? cur.value : "", "new": newPin }, function (err, data) {
      if (err) return KD.toast(KD.errText(err), true);
      KD.forgetPin();
      state.security.pin_set = data.pin_set;
      render();
      KD.toast(t(data.pin_set ? "cfg.pin.on" : "cfg.pin.off"));
    });
  }

  // highlight the section in view
  window.onscroll = function () {
    var links = document.querySelectorAll("#side a"), cur = 0;
    for (var i = 0; i < SECTIONS.length; i++) {
      var el = document.getElementById(SECTIONS[i][0]);
      if (el && el.getBoundingClientRect().top < 120) cur = i;
    }
    for (var j = 0; j < links.length; j++) links[j].className = j === cur ? "on" : "";
  };

  KD.api("GET", "/api/health", null, function (err, h) { if (!err) $("#ver").textContent = "v" + h.version; });
  load();
})();
