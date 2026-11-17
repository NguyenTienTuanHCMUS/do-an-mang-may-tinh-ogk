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

  // ---------- <sakuga-input>: bổ sung những gì component chưa có ----------
  // Component không chuyển required/minlength/maxlength vào ô thật và không gửi form khi nhấn Enter
  // (ô nằm trong shadow DOM). Ở đây chép thuộc tính vào ô bên trong, báo lỗi qua ElementInternals
  // để trình duyệt chặn gửi form như ô gốc, và đặt name để trình quản lý mật khẩu nhận ra ô.
  document.querySelectorAll("sakuga-input").forEach(function (el) {
    var inp = el.shadowRoot && el.shadowRoot.querySelector("input");
    if (!inp || !el.internals) return;
    if (el.getAttribute("name")) inp.name = el.getAttribute("name");
    if (el.hasAttribute("maxlength")) inp.maxLength = +el.getAttribute("maxlength");
    var min = +el.getAttribute("minlength") || 0, req = el.hasAttribute("required");
    inp.required = req;
    function check() {
      var v = inp.value, msg = "";
      if (req && !v.trim()) msg = "Vui lòng điền ô này.";
      else if (min && v && v.length < min) msg = "Cần ít nhất " + min + " ký tự (hiện có " + v.length + ").";
      else if (inp.type === "email" && v && inp.validity.typeMismatch) msg = "Email chưa đúng dạng, ví dụ: me@email.com";
      if (msg) el.internals.setValidity({ customError: true }, msg, inp); else el.internals.setValidity({});
      return !msg;
    }
    check();
    inp.addEventListener("input", check);
    inp.addEventListener("keydown", function (e) {
      var form = el.closest("form");
      if (e.key === "Enter" && !e.isComposing && form) { e.preventDefault(); form.requestSubmit(); }
    });
    if (el.hasAttribute("autofocus")) inp.focus();
  });

  // ---------- <sakuga-tabs> dùng làm ô chọn trong form ----------
  // Component chỉ vẽ tab, không gửi giá trị theo form; giá trị được đồng bộ vào ô ẩn cùng form có name = data-input.
  document.querySelectorAll("sakuga-tabs[data-input]").forEach(function (t) {
    var form = t.closest("form");
    var hidden = form && form.querySelector('input[type=hidden][name="' + t.dataset.input + '"]');
    if (!hidden) return;
    var start = Array.prototype.findIndex.call(t.querySelectorAll("option"), function (o) { return o.value === hidden.value; });
    if (start > 0) t.selected = start;
    t.addEventListener("change", function (e) { hidden.value = e.detail.value; });
  });

  // ---------- Báo lỗi nhập liệu bằng <sakuga-tooltip> thay cho bong bóng mặc định của trình duyệt ----------
  // Khi gửi form, trình duyệt bắn sự kiện "invalid" cho từng ô sai. Ta chặn bong bóng gốc, gắn một nút "!" ở mép phải ô
  // (sakuga-tooltip) và bật lời nhắc lên cho ô sai đầu tiên; gõ sửa đúng thì nút tự biến mất.
  var lastInvalid = 0;
  function validity(el) { return el.internals ? el.internals.validity : el.validity; }
  function message(el) {
    if (el.internals) return el.internals.validationMessage || "Ô này chưa hợp lệ.";
    var v = el.validity;                         // ô gốc: viết lại lời nhắc bằng tiếng Việt, không phụ thuộc ngôn ngữ trình duyệt
    if (v.valueMissing) return el.type === "checkbox" ? "Vui lòng đánh dấu ô này để tiếp tục."
      : el.tagName === "SELECT" ? "Vui lòng chọn một mục." : "Vui lòng điền ô này.";
    if (v.badInput) return "Vui lòng nhập một số.";
    if (v.rangeUnderflow) return "Nhỏ nhất là " + el.min + ".";
    if (v.rangeOverflow) return "Lớn nhất là " + el.max + ".";
    if (v.stepMismatch) return "Vui lòng nhập số nguyên.";
    if (v.tooShort) return "Cần ít nhất " + el.minLength + " ký tự.";
    if (v.typeMismatch || v.patternMismatch) return "Giá trị chưa đúng dạng.";
    return el.validationMessage || "Ô này chưa hợp lệ.";
  }
  function tipOf(el) {
    var box = el.closest(".field") || el.parentElement;
    return { box: box, tip: box.querySelector(":scope > sakuga-tooltip.err-tip") };
  }
  function showError(el, open) {
    if (!customElements.get("sakuga-tooltip")) return false;
    var t = tipOf(el), tip = t.tip;
    if (!tip) {
      tip = document.createElement("sakuga-tooltip");
      tip.className = "err-tip"; tip.setAttribute("label", "Lỗi nhập liệu"); tip.textContent = "!";
      t.box.appendChild(tip);
    }
    tip.setAttribute("text", message(el));
    var box = el.type === "checkbox" || el.type === "radio";
    tip.classList.toggle("at-box", box);           // ô vuông nhỏ: bong bóng trỏ thẳng vào ô, không đặt nút "!" ở mép phải
    tip.style.top = (el.offsetTop + el.offsetHeight / 2) + "px";
    tip.style.left = box ? (el.offsetLeft + el.offsetWidth / 2) + "px" : "";
    el.setAttribute("data-invalid", "");
    if (open) { tip.hide(); requestAnimationFrame(function () { tip.show(); }); }
    return true;
  }
  function clearError(el) {
    el.removeAttribute("data-invalid");
    var tip = tipOf(el).tip;
    if (!tip) return;
    tip.hide();
    setTimeout(function () { if (!tip.open) tip.remove(); }, 300);
  }
  document.addEventListener("invalid", function (e) {
    var el = e.target, first = Date.now() - lastInvalid > 80;
    lastInvalid = Date.now();
    if (!showError(el, first)) return;          // không có tooltip thì để trình duyệt tự báo
    e.preventDefault();
    if (first) el.focus();
  }, true);
  document.addEventListener("input", function (e) {
    var el = e.target;                          // sự kiện từ ô trong shadow DOM được quy về thẻ <sakuga-input>
    if (!el.hasAttribute || !el.hasAttribute("data-invalid")) return;
    if (validity(el).valid) clearError(el); else showError(el, false);
  });

  // ---------- Ô nhập gốc còn lại (danh sách tên miền nhiều dòng, số phút…): bụi bay từ con trỏ ----------
  var meas = document.createElement("canvas").getContext("2d");
  document.querySelectorAll("textarea, input[type=text], input[type=number]").forEach(function (t) {
    t.addEventListener("focus", function () {
      if (!live()) return;
      var c = fx.at(t, 1, 0);
      fx.ticks(c.x - 6, c.y - 4, { dir: -1.05, n: 3, r: 5, len: 14, fan: 0.36, life: 0.45 });
    });
    t.addEventListener("input", function () {
      if (!live()) return;
      var cs = getComputedStyle(t), b = t.getBoundingClientRect();
      meas.font = cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
      var pos = t.selectionStart == null ? t.value.length : t.selectionStart;
      var lines = t.value.slice(0, pos).split("\n"), row = lines.length - 1;
      var lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.45;
      var x = b.left + scrollX + parseFloat(cs.paddingLeft) - t.scrollLeft + Math.min(b.width - 30, meas.measureText(lines[row]).width);
      var y = t.tagName === "TEXTAREA"
        ? b.top + scrollY + parseFloat(cs.paddingTop) + (row + 0.5) * lh - t.scrollTop
        : b.top + scrollY + b.height / 2;
      if (y < b.top + scrollY || y > b.bottom + scrollY) return;   // con trỏ đang ở phần bị cuộn khuất
      fx.puff(x, y + 6, { size: 4 + Math.random() * 2, n: 2, vy: -22, vx: (Math.random() - 0.5) * 20, life: 0.4 });
      if (Math.random() < 0.3) fx.shards(x, y, { n: 2, speed: 110, size: 3, life: 0.5 });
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
