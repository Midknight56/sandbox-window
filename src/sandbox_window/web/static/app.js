(function () {
  "use strict";
  var modal = document.querySelector('[data-testid="confirm"]');
  var text = document.querySelector('[data-testid="confirm-text"]');
  var yes = document.querySelector('[data-testid="confirm-yes"]');
  var no = document.querySelector('[data-testid="confirm-no"]');
  var working = document.querySelector('[data-testid="working"]');
  var pending = null;

  function close() { modal.hidden = true; pending = null; }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-confirm]");
    if (!button || button.dataset.confirmed === "1") { return; }
    event.preventDefault();
    pending = button;
    text.textContent = button.dataset.confirm;
    modal.hidden = false;
    yes.focus();
  });

  yes.addEventListener("click", function () {
    var button = pending;
    close();
    if (!button) { return; }
    button.dataset.confirmed = "1";
    if (button.form) { button.form.requestSubmit(button); } else { button.click(); }
  });
  no.addEventListener("click", close);
  document.addEventListener("keydown", function (event) { if (event.key === "Escape") { close(); } });

  document.addEventListener("submit", function () { working.hidden = false; });

  var cameFrom = false;
  try {
    var last = window.sessionStorage.getItem("sbw-last");
    cameFrom = !!last && last !== window.location.href;
    window.sessionStorage.setItem("sbw-last", window.location.href);
  } catch (error) { cameFrom = false; }

  document.addEventListener("click", function (event) {
    var back = event.target.closest("[data-back]");
    if (back && cameFrom) {      // a Back link goes back to where the reader came from; opened alone, its address leads to the start
      event.preventDefault();
      window.history.back();
      return;
    }
    var more = event.target.closest("[data-more]");
    if (!more) { return; }
    var column = more.closest(".stage, [data-fold]");
    Array.prototype.forEach.call(column.querySelectorAll(".extra"), function (card) { card.hidden = false; });
    more.hidden = true;
  });

  var refresh = document.querySelector("[data-refresh]");
  if (refresh) {
    window.setTimeout(function () { window.location.reload(); }, parseInt(refresh.dataset.refresh, 10));
  }

  var poll = document.querySelector("[data-poll]");
  if (poll) {
    var loading = document.querySelector('[data-testid="events-loading"]');
    var status = document.querySelector('[data-testid="events-status"]');
    poll.addEventListener("click", function () {
      loading.hidden = false;
      status.textContent = "";
      fetch(poll.dataset.poll, { headers: { Accept: "application/json" } })
        .then(function (r) { return r.json().then(function (body) { return { ok: r.ok, body: body }; }); })
        .then(function (r) {
          loading.hidden = true;
          if (!r.ok) { status.textContent = r.body.error || "Could not check."; return; }
          var rows = document.getElementById("event-rows");
          var table = rows.closest("table");
          table.hidden = false;
          var empty = document.querySelector('[data-testid="empty-events"]');
          if (empty) { empty.hidden = true; }
          var shown = {};
          Array.prototype.forEach.call(rows.querySelectorAll("tr"), function (tr) { shown[tr.dataset.key] = true; });
          var added = 0;
          r.body.events.slice().reverse().forEach(function (e) {
            var key = e.utc + e.identifier + e.detail_type;
            if (shown[key]) { return; }
            var tr = document.createElement("tr");
            tr.dataset.testid = "event-row";
            tr.setAttribute("data-testid", "event-row");
            tr.dataset.key = key;
            [e.utc, e.detail_type, e.identifier].forEach(function (value) {
              var td = document.createElement("td");
              td.textContent = value;
              tr.appendChild(td);
            });
            rows.insertBefore(tr, rows.firstChild);
            added += 1;
          });
          status.textContent = added ? added + " new" : "Nothing new.";
        })
        .catch(function () { loading.hidden = true; status.textContent = "Could not check."; });
    });
  }
})();
