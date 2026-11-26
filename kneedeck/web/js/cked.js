/* Checklist editor of the configuration page (P7a). Full-screen overlay over /config; the model is the
   checklist JSON (format in kneedeck/modules/checklists/store.py). ES5 only (old Android WebViews). */
(function () {
  "use strict";
  var t = KD.t, esc = KD.esc, $ = KD.$;
  var KINDS = ["item", "info", "sub", "note", "warn", "text", "row"];
  var ed = null;          // {id, doc, dirty, open: {"ci.si": true}, onClose}

  /* ---- small dialogs (no window.confirm/prompt: the Android app's WebView does not show them) */
  KD.dialog = function (title, opts, done) {
    var m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = '<div class="card"><h3>' + esc(title) + "</h3>" +
      (opts.text ? '<p style="margin:0 0 10px">' + esc(opts.text) + "</p>" : "") +
      (opts.input != null ? '<input type="text" id="dlg-in" style="width:100%" value="' + esc(opts.input) + '">' : "") +
      '<div style="text-align:right;margin-top:12px"><button class="btn" id="dlg-no">' + esc(t("common.cancel")) +
      '</button> <button class="btn ' + (opts.danger ? "danger" : "pri") + '" id="dlg-ok">' + esc(opts.ok || t("common.ok")) + "</button></div></div>";
    document.body.appendChild(m);
    var inp = $("#dlg-in", m);
    if (inp) { inp.focus(); inp.select(); }
    function close(ok) {
      var v = inp ? inp.value.replace(/^\s+|\s+$/g, "") : true;
      if (ok && inp && !v) return;
      document.body.removeChild(m);
      if (ok) done(v);
    }
    $("#dlg-ok", m).onclick = function () { close(true); };
    $("#dlg-no", m).onclick = function () { close(false); };
    if (inp) inp.onkeydown = function (e) { if (e.keyCode === 13) close(true); };
  };

  /* raw PUT of a file with the PIN (asked again on 401) */
  KD.putFile = function (url, file, onProgress, done, method) {
    var x = new XMLHttpRequest();
    x.open(method || "PUT", url);
    var pin = sessionStorage.getItem("kd.pin");
    if (pin) x.setRequestHeader("X-Kneedeck-Pin", pin);
    x.upload.onprogress = function (e) { if (e.lengthComputable && onProgress) onProgress(Math.round(100 * e.loaded / e.total)); };
    x.onload = function () {
      if (x.status === 401) return KD.askPin(function (ok) { if (ok) KD.putFile(url, file, onProgress, done, method); else done(t("cfg.pin.wrong")); });
      var err = null, data = null;
      try { data = JSON.parse(x.responseText); } catch (e) { data = null; }
      if (x.status !== 200) err = (data && data.detail) || "HTTP " + x.status;
      done(err, data);
    };
    x.onerror = function () { done(t("common.offline")); };
    x.send(file);
  };

  /* ---- model helpers */
  function list(level, ci, si) {
    var d = ed.doc;
    return level === "c" ? d.chapters : level === "s" ? d.chapters[ci].sections : d.chapters[ci].sections[si].items;
  }
  function newItem(k) {
    k = k || "item";
    if (k === "row") return { k: "row", cells: ["", ""] };
    if (k === "item" || k === "info") return { k: k, t: "", v: "", ind: 0, imp: false };
    return { k: k, t: "" };
  }
  function convert(it, k) {     // keep the text when the kind changes
    var text = it.k === "row" ? it.cells[0] || "" : it.t || "";
    var val = it.k === "row" ? it.cells.slice(1).join(" ") : it.v || "";
    var n = newItem(k);
    if (k === "row") n.cells = [text, val];
    else { n.t = text; if ("v" in n) { n.v = val; n.ind = it.ind || 0; n.imp = !!it.imp; } }
    return n;
  }
  function touch() {
    ed.dirty = true;
    var d = $("#ed-dirty");
    if (d) d.textContent = t("cfg.cked.unsaved");
  }
  function count(s) { var n = 0; for (var i = 0; i < s.items.length; i++) if (s.items[i].k === "item") n++; return n; }

  /* ---- rendering */
  function sel(opts, cur, attrs) {
    var h = "<select " + attrs + ">";
    for (var i = 0; i < opts.length; i++) h += '<option value="' + opts[i] + '"' + (opts[i] === cur ? " selected" : "") + ">" + esc(t("cfg.cked.k." + opts[i])) + "</option>";
    return h + "</select>";
  }
  function arrows(level, n, i, extra) {
    var a = ' data-l="' + level + '"' + extra;
    return '<span class="ed-ord"><button class="btn sm" data-act="up"' + a + (i === 0 ? " disabled" : "") + ' title="' + esc(t("cfg.cked.up")) + '">▲</button>' +
      '<button class="btn sm" data-act="down"' + a + (i === n - 1 ? " disabled" : "") + ' title="' + esc(t("cfg.cked.down")) + '">▼</button>' +
      '<button class="btn sm danger" data-act="del"' + a + ' title="' + esc(t("cfg.cked.del")) + '">✕</button></span>';
  }
  function itemRow(it, ci, si, ii, n) {
    var p = ' data-c="' + ci + '" data-s="' + si + '" data-i="' + ii + '"';
    var h = '<div class="ed-it k-' + it.k + (it.ind ? " ind" : "") + '">' + sel(KINDS, it.k, 'data-f="k"' + p);
    if (it.k === "row") {
      h += '<input type="text" class="grow" data-f="cells"' + p + ' value="' + esc(it.cells.join(" | ")) + '" placeholder="' + esc(t("cfg.cked.cells")) + '">';
    } else {
      h += '<input type="text" class="grow" data-f="t"' + p + ' value="' + esc(it.t) + '" placeholder="' + esc(t(it.k === "item" || it.k === "info" ? "cfg.cked.challenge" : "cfg.cked.text")) + '">';
      if (it.k === "item" || it.k === "info") {
        h += '<input type="text" class="val" data-f="v"' + p + ' value="' + esc(it.v) + '" placeholder="' + esc(t("cfg.cked.response")) + '">' +
          '<label class="chk" title="' + esc(t("cfg.cked.ind")) + '"><input type="checkbox" data-f="ind"' + p + (it.ind ? " checked" : "") + ">⇥</label>" +
          '<label class="chk" title="' + esc(t("cfg.cked.imp")) + '"><input type="checkbox" data-f="imp"' + p + (it.imp ? " checked" : "") + ">!</label>";
      }
    }
    return h + '<button class="btn sm" data-act="ins"' + p + ' title="' + esc(t("cfg.cked.ins")) + '">+</button>' + arrows("i", n, ii, p) + "</div>";
  }
  function sectionHtml(s, ci, si, n) {
    var key = ci + "." + si, open = !!ed.open[key], p = ' data-c="' + ci + '" data-s="' + si + '"';
    var h = '<div class="ed-sec"><div class="ed-head"><button class="btn sm tog" data-act="tog"' + p + ">" + (open ? "▾" : "▸") + "</button>" +
      '<input type="text" class="grow" data-f="stitle"' + p + ' value="' + esc(s.title) + '" placeholder="' + esc(t("cfg.cked.section")) + '">' +
      '<span class="mut cnt">' + esc(t("cfg.cked.lines", { n: s.items.length, k: count(s) })) + "</span>" + arrows("s", n, si, p) + "</div>";
    if (open) {
      h += '<div class="ed-items">';
      for (var i = 0; i < s.items.length; i++) h += itemRow(s.items[i], ci, si, i, s.items.length);
      h += '<button class="btn sm" data-act="add-i"' + p + ">+ " + esc(t("cfg.cked.add_line")) + "</button></div>";
    }
    return h + "</div>";
  }
  function render() {
    var d = ed.doc, box = $("#cked");
    var y = box ? box.querySelector(".cked-body").scrollTop : 0;
    var bar = '<button class="btn" id="ed-close" title="' + esc(t("cfg.cked.close")) + '">←</button>' +
      '<b class="ttl">' + esc(d.aircraft) + '</b><span class="mut" id="ed-dirty">' + (ed.dirty ? esc(t("cfg.cked.unsaved")) : "") + "</span>" +
      '<span style="flex:1"></span>' + (d.source ? '<button class="btn' + (ed.pdf ? " on" : "") + '" id="ed-pdfview" title="' + esc(t("cfg.cked.pdf_side")) + '">PDF ◧</button>' : "") +
      '<button class="btn" id="ed-openall">' + esc(t("cfg.cked.open_all")) + "</button>" +
      '<button class="btn pri" id="ed-save">' + esc(t("common.save")) + "</button>";
    var h = '<div class="cked-in">' + (ed.draft ? '<div class="card draft">' + esc(t("cfg.cked.draft", ed.draft)) + "</div>" : "");
    h += '<div class="card"><div class="form-row"><label>' + esc(t("cfg.cked.aircraft")) + '</label><div class="ctl"><input type="text" style="width:100%" data-f="aircraft" value="' + esc(d.aircraft) + '"></div></div>' +
      '<div class="form-row"><label>' + esc(t("cfg.cked.note")) + '<span class="help">' + esc(t("cfg.cked.note.help")) + '</span></label><div class="ctl"><textarea rows="2" data-f="note">' + esc(d.note || "") + "</textarea></div></div>" +
      '<div class="form-row"><label>' + esc(t("cfg.cked.pdf")) + '<span class="help">' + esc(t("cfg.cked.pdf.help")) + '</span></label><div class="ctl">' +
      (d.source ? '<a href="/api/checklist/' + esc(ed.id) + '/source" target="_blank">' + esc(d.source) + '</a> <button class="btn sm danger" id="ed-pdf-del">✕</button><br>' : "") +
      '<input type="file" id="ed-pdf" accept=".pdf,application/pdf"> <span class="mut" id="ed-pdf-prog"></span></div></div></div>';
    for (var ci = 0; ci < d.chapters.length; ci++) {
      var c = d.chapters[ci], p = ' data-c="' + ci + '"';
      h += '<div class="card ed-ch"><div class="ed-head"><input type="text" class="grow big" data-f="ctitle"' + p + ' value="' + esc(c.title) + '" placeholder="' + esc(t("cfg.cked.chapter")) + '">' +
        '<label class="chk" title="' + esc(t("cfg.cked.info.help")) + '"><input type="checkbox" data-f="cinfo"' + p + (c.info ? " checked" : "") + "> " + esc(t("cfg.cked.info")) + "</label>" +
        arrows("c", d.chapters.length, ci, p) + "</div>";
      for (var si = 0; si < c.sections.length; si++) h += sectionHtml(c.sections[si], ci, si, c.sections.length);
      h += '<button class="btn sm" data-act="add-s"' + p + ">+ " + esc(t("cfg.cked.add_section")) + "</button></div>";
    }
    h += '<button class="btn" data-act="add-c">+ ' + esc(t("cfg.cked.add_chapter")) + "</button>" +
      '<p class="mut" style="font-size:13px;margin-top:16px">' + esc(t("cfg.cked.help")) + "</p></div>";
    if (!box) {     // skeleton made once: the PDF frame is not reloaded at every change
      box = document.createElement("div");
      box.id = "cked";
      box.innerHTML = '<div class="cked-bar"></div><div class="cked-main"><div class="cked-body"></div><iframe class="cked-pdf" style="display:none"></iframe></div>';
      document.body.appendChild(box);
      document.body.style.overflow = "hidden";
      box.addEventListener("input", onInput);
      box.addEventListener("change", onInput);
      box.addEventListener("click", onClick);
    }
    box.querySelector(".cked-bar").innerHTML = bar;
    box.querySelector(".cked-body").innerHTML = h;
    box.querySelector(".cked-body").scrollTop = y;
    var fr = box.querySelector(".cked-pdf"), src = d.source ? "/api/checklist/" + ed.id + "/source" : "";
    box.querySelector(".cked-main").className = "cked-main" + (ed.pdf && src ? " split" : "");
    if (!ed.pdf || !src) fr.style.display = "none";
    else {
      if (fr.getAttribute("data-src") !== src) { fr.src = src; fr.setAttribute("data-src", src); }
      fr.style.display = "";
    }
    var pv = $("#ed-pdfview");
    if (pv) pv.onclick = function () {
      if (window.KneedeckApp) { location.href = src; return; }   // the app opens it in its own PDF viewer
      ed.pdf = !ed.pdf; render();
    };
    $("#ed-close").onclick = function () { close(false); };
    $("#ed-save").onclick = save;
    $("#ed-openall").onclick = function () {
      var all = true, k;
      for (var a = 0; a < d.chapters.length; a++) for (var b = 0; b < d.chapters[a].sections.length; b++) if (!ed.open[a + "." + b]) all = false;
      ed.open = {};
      if (!all) for (a = 0; a < d.chapters.length; a++) for (b = 0; b < d.chapters[a].sections.length; b++) { k = a + "." + b; ed.open[k] = true; }
      render();
    };
    $("#ed-pdf").onchange = uploadPdf;
    var pd = $("#ed-pdf-del");
    if (pd) pd.onclick = function () {
      KD.dialog(t("cfg.cked.pdf_del"), { danger: true, ok: t("cfg.cked.del") }, function () {
        KD.api("DELETE", "/api/checklist/" + ed.id + "/source", null, function (err) {
          if (err) return KD.toast(KD.errText(err), true);
          delete ed.doc.source;
          render();
        });
      });
    };
  }

  /* ---- events */
  function onInput(e) {
    var el = e.target, f = el.getAttribute && el.getAttribute("data-f");
    if (!f) return;
    var ci = +el.getAttribute("data-c"), si = +el.getAttribute("data-s"), ii = +el.getAttribute("data-i"), d = ed.doc;
    var v = el.type === "checkbox" ? el.checked : el.value;
    if (f === "aircraft") { d.aircraft = v; var tt = $("#cked .ttl"); if (tt) tt.textContent = v; }
    else if (f === "note") d.note = v;
    else if (f === "ctitle") d.chapters[ci].title = v;
    else if (f === "cinfo") { if (v) d.chapters[ci].info = true; else delete d.chapters[ci].info; }
    else if (f === "stitle") d.chapters[ci].sections[si].title = v;
    else {
      var items = d.chapters[ci].sections[si].items, it = items[ii];
      if (f === "k") { if (e.type !== "change") return; items[ii] = convert(it, v); touch(); return render(); }
      if (f === "cells") it.cells = v.split("|").map(function (x) { return x.replace(/^\s+|\s+$/g, ""); });
      else if (f === "ind") { it.ind = v ? 1 : 0; el.parentNode.parentNode.className = "ed-it k-" + it.k + (v ? " ind" : ""); }
      else if (f === "imp") it.imp = v;
      else it[f] = v;
    }
    touch();
  }
  function onClick(e) {
    var el = e.target;
    while (el && el !== this && !el.getAttribute("data-act")) el = el.parentNode;
    if (!el || el === this) return;
    var act = el.getAttribute("data-act"), lv = el.getAttribute("data-l");
    var ci = +el.getAttribute("data-c"), si = +el.getAttribute("data-s"), ii = +el.getAttribute("data-i"), d = ed.doc;
    if (act === "tog") { ed.open[ci + "." + si] = !ed.open[ci + "." + si]; return render(); }
    if (act === "add-c") {
      d.chapters.push({ title: t("cfg.cked.new_chapter"), sections: [{ title: t("cfg.cked.new_section"), items: [newItem()] }] });
      ed.open[(d.chapters.length - 1) + ".0"] = true;
    } else if (act === "add-s") {
      d.chapters[ci].sections.push({ title: t("cfg.cked.new_section"), items: [newItem()] });
      ed.open[ci + "." + (d.chapters[ci].sections.length - 1)] = true;
    } else if (act === "add-i") {
      d.chapters[ci].sections[si].items.push(newItem());
    } else if (act === "ins") {
      var its = d.chapters[ci].sections[si].items, cur = its[ii];
      var n = newItem(cur.k === "row" || cur.k === "info" ? cur.k : "item");
      if (n.ind != null) n.ind = cur.ind || 0;
      its.splice(ii + 1, 0, n);
    } else if (act === "up" || act === "down") {
      var arr = list(lv, ci, si), i = lv === "c" ? ci : lv === "s" ? si : ii, j = i + (act === "up" ? -1 : 1);
      if (j < 0 || j >= arr.length) return;
      var tmp = arr[i]; arr[i] = arr[j]; arr[j] = tmp;
      if (lv !== "i") ed.open = {};
      if (lv === "s") ed.open[ci + "." + j] = true;
    } else if (act === "del") {
      var a2 = list(lv, ci, si), idx = lv === "c" ? ci : lv === "s" ? si : ii;
      var full = lv === "c" ? a2[idx].sections.length : lv === "s" ? a2[idx].items.length : 0;
      var go = function () { a2.splice(idx, 1); if (lv !== "i") ed.open = {}; touch(); render(); };
      if (!full) return go();
      return KD.dialog(t(lv === "c" ? "cfg.cked.del_chapter" : "cfg.cked.del_section"),
        { text: lv === "c" ? a2[idx].title : a2[idx].title, danger: true, ok: t("cfg.cked.del") }, go);
    } else return;
    touch();
    render();
  }

  /* empty lines (no text) are dropped when saving, so "+" can be pressed freely */
  function cleaned() {
    var d = JSON.parse(JSON.stringify(ed.doc));
    for (var c = 0; c < d.chapters.length; c++) for (var s = 0; s < d.chapters[c].sections.length; s++) {
      var sec = d.chapters[c].sections[s];
      sec.items = sec.items.filter(function (it) {
        return it.k === "row" ? it.cells.join("").replace(/\s/g, "") !== "" : (it.t || "").replace(/\s/g, "") !== "";
      });
    }
    return d;
  }
  function save(after) {
    KD.api("PUT", "/api/checklist/" + ed.id, cleaned(), function (err) {
      if (err) return KD.toast(KD.errText(err), true);
      ed.dirty = false;
      KD.toast(t("common.saved"));
      if (typeof after === "function") after(); else { ed.doc = cleaned(); render(); }
    });
  }
  function uploadPdf() {
    var f = this.files[0];
    if (!f) return;
    KD.putFile("/api/checklist/" + ed.id + "/source?name=" + encodeURIComponent(f.name), f,
      function (pc) { $("#ed-pdf-prog").textContent = pc + "%"; },
      function (err, data) {
        if (err) { $("#ed-pdf-prog").textContent = ""; return KD.toast(err, true); }
        ed.doc.source = data.source;
        render();
        KD.toast(t("common.saved"));
      });
  }
  function close(force) {
    if (ed.dirty && !force) {
      return KD.dialog(t("cfg.cked.leave"), { text: t("cfg.cked.leave.text"), ok: t("cfg.cked.leave.discard"), danger: true },
        function () { close(true); });
    }
    var box = $("#cked");
    if (box) box.parentNode.removeChild(box);
    document.body.style.overflow = "";
    var cb = ed.onClose;
    ed = null;
    if (cb) cb();
  }

  window.addEventListener("beforeunload", function (e) {
    if (ed && ed.dirty) { e.preventDefault(); e.returnValue = ""; return ""; }
  });

  /* open the editor on checklist `id`; onClose() is called when it is closed */
  /* draft: stats of a PDF import, shown on top; the PDF is then opened next to the editor (wide screens) */
  KD.editChecklist = function (id, onClose, draft) {
    KD.api("GET", "/api/checklist/" + id, null, function (err, doc) {
      if (err) return KD.toast(KD.errText(err), true);
      ed = { id: id, doc: doc, dirty: false, open: {}, onClose: onClose, draft: draft || null,
             pdf: !!(draft && doc.source && window.innerWidth >= 1000 && !window.KneedeckApp) };
      if (doc.chapters.length && doc.chapters[0].sections.length === 1) ed.open["0.0"] = true;
      render();
    });
  };
})();
