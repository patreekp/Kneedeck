/* Shared helpers for every page: i18n, API calls with optional PIN, toast, PIN dialog.
   ES5 only: this must run on old Android WebViews (DESIGN.md §3.7). */
(function (w) {
  "use strict";
  var KD = w.KD = {};
  var dict = {};

  /* ---- i18n: t("key") -> translation; unknown keys are returned as they are (plain text allowed) */
  KD.t = function (key, vars) {
    var s = dict.hasOwnProperty(key) ? dict[key] : key;
    if (vars) for (var k in vars) if (vars.hasOwnProperty(k)) s = s.split("{" + k + "}").join(vars[k]);
    return s;
  };
  KD.loadLang = function (lang, cb) {
    req("GET", "/i18n/" + lang + ".json", null, function (err, data) {
      dict = err ? {} : data;
      document.documentElement.lang = lang;
      cb && cb();
    }, true);
  };
  KD.applyTheme = function (theme) {
    document.documentElement.className = theme === "light" ? "light" : "";
  };

  /* ---- escaping / DOM */
  KD.esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };
  KD.$ = function (sel, root) { return (root || document).querySelector(sel); };

  /* ---- API */
  var PIN_KEY = "kd.pin";
  function req(method, url, body, cb, noPin) {
    var x = new XMLHttpRequest();
    x.open(method, url);
    x.setRequestHeader("Accept", "application/json");
    if (body != null) x.setRequestHeader("Content-Type", "application/json");
    var pin = noPin ? null : sessionStorage.getItem(PIN_KEY);
    if (pin) x.setRequestHeader("X-Kneedeck-Pin", pin);
    x.onload = function () {
      var data = null;
      try { data = x.responseText ? JSON.parse(x.responseText) : null; } catch (e) { data = x.responseText; }
      if (x.status >= 200 && x.status < 300) return cb(null, data);
      cb({ status: x.status, detail: data && data.detail }, data);
    };
    x.onerror = function () { cb({ status: 0, detail: "network" }); };
    x.send(body != null ? JSON.stringify(body) : null);
  }

  /* api(): like req(), but on 401 asks the PIN once and retries */
  KD.api = function (method, url, body, cb) {
    req(method, url, body, function (err, data) {
      if (err && err.status === 401) {
        return KD.askPin(function (ok) {
          if (!ok) return cb(err, data);
          req(method, url, body, cb);
        });
      }
      cb(err, data);
    });
  };

  KD.askPin = function (done) {
    var m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = '<div class="card"><h3>' + KD.esc(KD.t("cfg.pin.ask")) + '</h3>' +
      '<input type="password" inputmode="numeric" autocomplete="off" id="pin-in">' +
      '<p class="mut" id="pin-msg" style="min-height:1.4em"></p>' +
      '<div style="text-align:right"><button class="btn" id="pin-no">' + KD.esc(KD.t("common.cancel")) +
      '</button> <button class="btn pri" id="pin-ok">' + KD.esc(KD.t("common.ok")) + '</button></div></div>';
    document.body.appendChild(m);
    var inp = KD.$("#pin-in", m);
    inp.focus();
    function close(ok) { document.body.removeChild(m); done(ok); }
    function submit() {   // check the typed PIN before keeping it
      var x = new XMLHttpRequest();
      x.open("POST", "/api/config/check-pin");
      x.setRequestHeader("X-Kneedeck-Pin", inp.value);
      x.onload = function () {
        if (x.status === 200) { sessionStorage.setItem(PIN_KEY, inp.value); close(true); }
        else { KD.$("#pin-msg", m).textContent = KD.t("cfg.pin.wrong"); inp.value = ""; }
      };
      x.send();
    }
    KD.$("#pin-ok", m).onclick = submit;
    KD.$("#pin-no", m).onclick = function () { close(false); };
    inp.onkeydown = function (e) { if (e.keyCode === 13) submit(); };
  };
  KD.forgetPin = function () { sessionStorage.removeItem(PIN_KEY); };

  /* ---- toast */
  var toastTimer;
  KD.toast = function (msg, bad) {
    var el = document.getElementById("toast");
    if (!el) { el = document.createElement("div"); el.id = "toast"; document.body.appendChild(el); }
    el.textContent = msg;
    el.className = bad ? "bad" : "";
    el.style.display = "block";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.style.display = "none"; }, bad ? 5000 : 2000);
  };
  KD.errText = function (err) {
    if (!err) return "";
    if (err.status === 0) return KD.t("common.offline");
    if (err.status === 401) return KD.t("cfg.pin.wrong");
    if (err.detail && err.detail.errors) {
      var parts = [];
      for (var k in err.detail.errors) parts.push(k + ": " + KD.t(err.detail.errors[k]));
      return parts.join(" · ");
    }
    return (err.detail && typeof err.detail === "string") ? err.detail : KD.t("common.error") + " " + err.status;
  };
})(window);
