// Dashboard phụ huynh: không dùng thư viện bên ngoài, không gửi dữ liệu tới bên thứ ba.
(function () {
  // Hộp xác nhận cho thao tác nguy hiểm
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // Ma trận lịch tuần 7×48: bấm hoặc kéo để tô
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
    td.classList.toggle("on", painting);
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
