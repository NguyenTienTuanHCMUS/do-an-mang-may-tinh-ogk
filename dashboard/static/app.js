// Dashboard phụ huynh: không dùng thư viện bên ngoài, không gửi dữ liệu tới bên thứ ba.
// Hiệu ứng "sakuga" dùng lõi Sakuga VFX (static/sakuga/core.js, MIT). Mọi điều khiển vẫn là thẻ HTML gốc;
// hiệu ứng chỉ trang trí, tắt hẳn khi hệ điều hành bật "giảm chuyển động" và trang vẫn chạy nếu lõi không tải được.
(function () {
  var fx = window.SakugaFX;
  var live = function () { return fx && !fx.calm; };

  // ---------- Nén khi nhấn: nút bẹp xuống, thả ra thì nảy lại trên lò xo (giữ thể tích) ----------
  var springs = new Map(), running = false, last = 0;
  function loop(t) {
    var dt = Math.min(0.05, (t - last) / 1000); last = t;
    springs.forEach(function (s, el) {
      var y = s.step(dt);
      if (Math.abs(y - 1) < 0.002 && Math.abs(s.v) < 0.02 && s.to === 1) { el.style.transform = ""; springs.delete(el); return; }
      el.style.transform = "scale(" + (1 + (1 - y) * 0.55).toFixed(3) + "," + y.toFixed(3) + ")";
    });
    if (springs.size) requestAnimationFrame(loop); else running = false;
  }
  function squash(el, to) {
    if (!live() || el.disabled) return;
    var s = springs.get(el) || new fx.Spring(1, 520, 15);
    s.to = to; if (to === 1) s.v -= 4;          // thả tay: bật vượt lên một chút
    springs.set(el, s);
    if (!running) { running = true; last = performance.now(); requestAnimationFrame(loop); }
  }
  document.querySelectorAll(".btn, .icon-btn").forEach(function (el) {
    el.addEventListener("pointerdown", function () { squash(el, 0.78); });
    ["pointerup", "pointerleave", "pointercancel", "blur"].forEach(function (n) {
      el.addEventListener(n, function () { if (springs.has(el)) squash(el, 1); });
    });
  });

  // ---------- Các nhịp hiệu ứng ----------
  function hit(el) {                               // nút chính / đồng ý: khung tác động + ドン!
    var c = fx.at(el, 0.5, 0.5), b = el.getBoundingClientRect();
    el.classList.add("fx-hit"); setTimeout(function () { el.classList.remove("fx-hit"); }, 190);
    fx.ticks(c.x, c.y - b.height / 2, { dir: -Math.PI / 2, n: 5, r: 14, len: 12, fan: 0.55, life: 0.45 });
    fx.shards(c.x, c.y, { n: 9, speed: 230, size: 5 });
    fx.puff(c.x - b.width / 2, c.y + b.height / 2, { n: 4, size: 11, vx: -26, vy: -10 });
    fx.puff(c.x + b.width / 2, c.y + b.height / 2, { n: 4, size: 11, vx: 26, vy: -10 });
    fx.later(110, function () { fx.donut(c.x + b.width / 2 + 6, c.y - b.height / 2, { r: 12, vx: 40, vy: -60, life: 0.8 }); });
    fx.sfx("don", c.x + b.width / 2 + 10, c.y - b.height / 2 - 26, { size: 58 });
  }
  function cut(el) {                               // thao tác nguy hiểm (khóa, gỡ, xóa): một nhát chém + ズザッ
    var c = fx.at(el, 0.5, 0.5), b = el.getBoundingClientRect();
    fx.slash(c.x, c.y, { len: Math.max(110, b.width * 1.25), ang: -0.42, life: 0.4, thick: 13 });
    fx.later(70, function () { fx.slash(c.x, c.y + 4, { len: Math.max(90, b.width), ang: 2.6, life: 0.36, thick: 9 }); });
    fx.shards(c.x, c.y, { n: 8, speed: 210, size: 5, dir: -Math.PI / 2, arc: Math.PI * 1.4 });
    fx.sfx("zuza", c.x + b.width / 2 + 12, c.y - b.height / 2 - 22, Object.assign({ size: 54 }, fx.dotted()));
  }
  function tap(el) {                               // nút phụ: ba nét nhấn ở góc, thật nhẹ
    var c = fx.at(el, 1, 0);
    fx.ticks(c.x, c.y, { n: 3, r: 10, len: 8, dir: -0.8, life: 0.35 });
  }
  function click(el) {                             // sao chép: カチッ
    var c = fx.at(el, 0.5, 0.5);
    fx.ticks(c.x, c.y, { n: 6, r: 16, len: 9, dir: -Math.PI / 2, fan: 0.6, life: 0.4 });
    fx.sfx("kachi", c.x + 20, c.y - 34, Object.assign({ size: 46 }, fx.hollow()));
  }
  function play(el) {
    if (!live() || !el) return;
    if (el.classList.contains("danger")) cut(el);
    else if (el.classList.contains("primary") || el.classList.contains("good")) hit(el);
    else tap(el);
  }

  // ---------- Gửi form: hỏi xác nhận → diễn hiệu ứng → gửi thật → khóa nút tránh gửi hai lần ----------
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (form.dataset.go) return lock(form);
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) { e.preventDefault(); return; }
      var btn = e.submitter || form.querySelector("button:not([type=button])");
      if (!live() || !btn || btn.classList.contains("icon-btn")) return lock(form);
      e.preventDefault();
      play(btn);
      setTimeout(function () {
        form.dataset.go = "1";
        if (e.submitter) form.requestSubmit(e.submitter); else form.requestSubmit();
      }, 260);
    });
  });
  function lock(form) {
    setTimeout(function () {
      form.querySelectorAll("button:not([type=button])").forEach(function (b) { b.disabled = true; });
    }, 0);
  }
  // Quay lại trang bằng nút Back (bfcache): mở khóa nút và cho phép gửi lại
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form").forEach(function (f) {
      delete f.dataset.go;
      f.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
    });
  });
  document.querySelectorAll("button[type=button].btn").forEach(function (b) {
    b.addEventListener("click", function () { if (live()) tap(b); });
  });

  // ---------- Công tắc, ô chọn, nút phân đoạn ----------
  document.querySelectorAll("input.switch").forEach(function (sw) {
    sw.addEventListener("change", function () {
      if (!live()) return;
      if (!sw.checked) { var o = fx.at(sw, 0.25, 0.5); fx.puff(o.x, o.y, { n: 3, size: 7, life: 0.45 }); return; }
      var c = fx.at(sw, 0.75, 0.5);
      fx.slash(c.x, c.y, { len: 70, ang: -0.6, life: 0.34, thick: 9 });
      fx.later(60, function () { fx.slash(c.x, c.y, { len: 60, ang: 2.5, life: 0.3, thick: 7 }); });
      fx.shards(c.x, c.y, { n: 6, speed: 170, size: 4 });
      fx.later(140, function () { fx.kira(c.x + 12, c.y - 12, { r: 8 }); });
      fx.sfx("zuza", c.x + 38, c.y - 30, Object.assign({ size: 40 }, fx.dotted()));
    });
  });
  document.querySelectorAll(".check input[type=checkbox]").forEach(function (cb) {
    cb.addEventListener("change", function () {
      if (!live() || !cb.checked) return;
      var c = fx.at(cb, 0.5, 0.5);
      fx.ticks(c.x, c.y, { n: 5, r: 12, len: 8, dir: -Math.PI / 2, fan: 0.6, life: 0.4 });
    });
  });
  document.querySelectorAll(".segmented input").forEach(function (r) {
    r.addEventListener("change", function () {
      if (!live()) return;
      var c = fx.at(r.nextElementSibling || r, 0.5, 0.5);
      fx.ticks(c.x, c.y - 12, { n: 5, r: 14, len: 9, dir: -Math.PI / 2, fan: 0.5, life: 0.42 });
      fx.puff(c.x - 26, c.y + 6, { n: 2, size: 7, vx: -14 });
      fx.sfx("pon", c.x + 30, c.y - 30, Object.assign({ size: 40 }, fx.hollow()));
    });
  });

  // ---------- Nút sao chép (mã ghép, địa chỉ máy chủ, dấu vân tay) ----------
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.dataset.copy;
      var done = function () {
        btn.classList.add("copied");
        btn.title = "Đã sao chép";
        if (live()) click(btn);
        setTimeout(function () { btn.classList.remove("copied"); btn.title = "Sao chép"; }, 1500);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(done);
      } else {
        var ta = document.createElement("textarea");
        ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); done(); } catch (err) { /* bỏ qua */ }
        ta.remove();
      }
    });
  });

  // ---------- Thông báo vừa lao vào và tiếp đất (CSS lo chuyển động, ở đây thêm bụi) ----------
  if (live()) {
    document.querySelectorAll(".flash").forEach(function (f) {
      var l = fx.at(f, 0, 0.5), r = fx.at(f, 1, 0);
      fx.lines(l.x, l.y, { n: 6, dir: Math.PI, len: 60, spread: 22, life: 0.3 });
      fx.later(230, function () {
        fx.puff(l.x + 10, l.y + 16, { n: 5, size: 10, vx: -30, vy: -8 });
        if (f.classList.contains("ok")) fx.sfx("zuza", Math.min(r.x - 40, l.x + 260), r.y - 8, Object.assign({ size: 46 }, fx.dotted()));
      });
    });
  }

  // ---------- Tab vừa đổi: ba nét nhấn trên tab mới (chỉ khi thật sự đổi tab) ----------
  var tab = document.querySelector(".tabs a.active");
  if (tab && live()) {
    var key = "ogk.tab." + location.pathname, prev = null;
    try { prev = sessionStorage.getItem(key); sessionStorage.setItem(key, tab.getAttribute("href")); } catch (err) { /* bỏ qua */ }
    if (prev && prev !== tab.getAttribute("href")) {
      var c = fx.at(tab, 0.5, 0);
      fx.ticks(c.x, c.y, { n: 3, r: 8, len: 9, dir: -Math.PI / 2, fan: 0.5, life: 0.4 });
      fx.puff(c.x - tab.offsetWidth / 2, c.y + 18, { n: 2, size: 7, vx: -16, vy: -6 });
    }
  }

  // ---------- Ma trận lịch tuần 7×48: bấm hoặc kéo để tô ----------
  var table = document.getElementById("sched");
  if (!table) return;
  var painting = null;

  function sync() {
    for (var d = 0; d < 7; d++) {
      var bits = new Array(48).fill("0");
      table.querySelectorAll('td[data-d="' + d + '"]').forEach(function (td) {
        if (td.classList.contains("on")) bits[+td.dataset.s] = "1";
      });
      document.getElementById("sched_" + d).value = bits.join("");
    }
  }
  function paint(td) {
    if (!td || td.tagName !== "TD" || painting === null) return;
    if (td.classList.contains("on") === painting) return;
    td.classList.toggle("on", painting);
    if (live() && Math.random() < 0.35) { var c = fx.at(td, 0.5, 0.5); fx.puff(c.x, c.y, { n: 1, size: 5, life: 0.35, vy: -10 }); }
  }
  table.addEventListener("pointerdown", function (e) {
    if (e.target.tagName !== "TD") return;
    painting = !e.target.classList.contains("on");
    paint(e.target);
    e.preventDefault();
  });
  table.addEventListener("pointermove", function (e) {
    if (painting === null) return;
    paint(document.elementFromPoint(e.clientX, e.clientY));
  });
  window.addEventListener("pointerup", function () {
    if (painting !== null) { painting = null; sync(); }
  });
  document.querySelectorAll("button[data-fill]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      table.querySelectorAll("td").forEach(function (td) { td.classList.toggle("on", btn.dataset.fill === "1"); });
      sync();
    });
  });
})();
