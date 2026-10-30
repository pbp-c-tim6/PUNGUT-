// Progressive enhancement for module 5 forms marked with `data-ajax`.
// Without JavaScript the forms still post normally; with it they are sent
// via fetch() and the page is updated in place from the JSON response:
//   { ok, message, remove?, html?, counts?, invited?, read_all? }
(function () {
  "use strict";

  function toastHost() {
    let host = document.querySelector("[data-ajax-toast]");
    if (!host) {
      host = document.createElement("div");
      host.className = "lb-toast-host";
      host.setAttribute("data-ajax-toast", "");
      host.setAttribute("role", "status");
      host.setAttribute("aria-live", "polite");
      document.body.appendChild(host);
    }
    return host;
  }

  function toast(message, ok) {
    if (!message) return;
    const item = document.createElement("div");
    item.className = "lb-toast" + (ok ? "" : " is-error");
    item.textContent = message;
    toastHost().appendChild(item);
    setTimeout(function () {
      item.classList.add("is-leaving");
      setTimeout(function () { item.remove(); }, 300);
    }, 3500);
  }

  function updateCounts(counts) {
    Object.keys(counts || {}).forEach(function (key) {
      document.querySelectorAll('[data-count="' + key + '"]').forEach(function (el) {
        el.textContent = counts[key];
      });
    });
  }

  function removeItem(item) {
    const list = item.closest("[data-ajax-list]");
    item.remove();
    if (list && !list.querySelector("[data-ajax-item]") && list.dataset.empty) {
      const empty = document.createElement("p");
      empty.className = "lb-card lb-empty";
      empty.textContent = list.dataset.empty;
      list.appendChild(empty);
    }
  }

  function markInvited(ids) {
    (ids || []).forEach(function (id) {
      const box = document.querySelector('input[name="friends"][value="' + id + '"]');
      if (!box) return;
      box.checked = false;
      box.disabled = true;
      const row = box.closest(".lb-invite-row");
      if (row && !row.classList.contains("is-invited")) {
        row.classList.add("is-invited");
        const tag = document.createElement("em");
        tag.className = "lb-tag";
        tag.textContent = "Sudah diajak";
        row.appendChild(tag);
      }
    });
  }

  function markAllRead(form) {
    document.querySelectorAll(".nt-item.is-unread").forEach(function (el) {
      el.classList.remove("is-unread");
    });
    document.querySelectorAll(".nt-dot, .nav-bell-count").forEach(function (el) { el.remove(); });
    form.remove();
  }

  function apply(form, data) {
    updateCounts(data.counts);
    const item = form.closest("[data-ajax-item]");
    if (data.html && item) {
      item.outerHTML = data.html;
    } else if (data.remove && item) {
      removeItem(item);
    }
    if (data.invited) markInvited(data.invited);
    if (data.read_all) markAllRead(form);
  }

  document.addEventListener("submit", async function (event) {
    const form = event.target.closest("form[data-ajax]");
    if (!form || event.defaultPrevented) return;
    event.preventDefault();

    const button = event.submitter || form.querySelector('[type="submit"]');
    if (button) button.disabled = true;
    const body = new FormData(form);
    if (event.submitter && event.submitter.name) body.append(event.submitter.name, event.submitter.value);

    let data;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: body,
        credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
      });
      data = await response.json();
    } catch (error) {
      // Network or unexpected server error: fall back to a normal form post.
      form.submit();
      return;
    } finally {
      if (button && document.contains(button)) button.disabled = false;
    }

    toast(data.message, data.ok);
    if (data.ok) apply(form, data);
  });
})();
