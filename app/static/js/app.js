/* Equipment Inspection Manager — progressive enhancement only.
 * All critical flows work without JavaScript; this file adds convenience.
 */
(function () {
  "use strict";

  var doc = document;
  var $ = function (selector, root) {
    return (root || doc).querySelector(selector);
  };
  var $$ = function (selector, root) {
    return Array.prototype.slice.call((root || doc).querySelectorAll(selector));
  };

  /* ---------------------------------------------------------------------
   * Sidebar (mobile navigation)
   * ------------------------------------------------------------------- */
  var body = doc.body;

  function setSidebar(open) {
    body.classList.toggle("sidebar-open", open);
    $$("[data-sidebar-open]").forEach(function (button) {
      button.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  $$("[data-sidebar-open]").forEach(function (el) {
    el.addEventListener("click", function () {
      setSidebar(true);
    });
  });
  $$("[data-sidebar-close]").forEach(function (el) {
    el.addEventListener("click", function () {
      setSidebar(false);
    });
  });

  /* ---------------------------------------------------------------------
   * Account menu: close when clicking elsewhere
   * ------------------------------------------------------------------- */
  $$(".user-menu").forEach(function (menu) {
    doc.addEventListener("click", function (event) {
      if (menu.open && !menu.contains(event.target)) {
        menu.open = false;
      }
    });
  });

  /* ---------------------------------------------------------------------
   * Flash messages
   * ------------------------------------------------------------------- */
  $$("[data-flash-close]").forEach(function (button) {
    button.addEventListener("click", function () {
      var flash = button.closest(".flash");
      if (flash) {
        flash.classList.add("is-hiding");
        window.setTimeout(function () {
          flash.remove();
        }, 180);
      }
    });
  });

  /* ---------------------------------------------------------------------
   * Confirm destructive submissions
   * ------------------------------------------------------------------- */
  $$("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var message = form.getAttribute("data-confirm") || "Are you sure?";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  /* ---------------------------------------------------------------------
   * Prevent accidental double submission
   * ------------------------------------------------------------------- */
  $$("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function () {
      if (form.dataset.submitting === "1") {
        return;
      }
      if (typeof form.checkValidity === "function" && !form.checkValidity()) {
        return;
      }
      form.dataset.submitting = "1";
      $$("button[type=submit]", form).forEach(function (button) {
        button.classList.add("is-loading");
        button.setAttribute("aria-busy", "true");
      });
    });
  });

  /* ---------------------------------------------------------------------
   * Photograph selection previews and camera capture
   * ------------------------------------------------------------------- */
  function formatBytes(bytes) {
    if (!bytes) return "";
    if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function renderPreview(files, target) {
    if (!target) return;
    target.innerHTML = "";
    if (!files.length) return;

    files.forEach(function (file) {
      if (!/^image\//.test(file.type)) return;
      var item = doc.createElement("figure");
      item.className = "preview-item";

      var img = doc.createElement("img");
      img.alt = file.name || "Selected photograph";
      img.loading = "lazy";

      var caption = doc.createElement("figcaption");
      caption.textContent = (file.name || "Photo") + " · " + formatBytes(file.size);

      var url = URL.createObjectURL(file);
      img.src = url;
      img.addEventListener("load", function () {
        URL.revokeObjectURL(url);
      });

      item.appendChild(img);
      item.appendChild(caption);
      target.appendChild(item);
    });
  }

  function collectFiles(form) {
    var files = [];
    $$("input[type=file][name=photos]", form).forEach(function (input) {
      Array.prototype.forEach.call(input.files || [], function (file) {
        if (file && file.size > 0) {
          files.push(file);
        }
      });
    });
    return files;
  }

  $$("form").forEach(function (form) {
    var targetId = null;
    var inputs = $$("input[type=file][name=photos]", form);
    if (!inputs.length) return;

    inputs.forEach(function (input) {
      var id = input.getAttribute("data-preview");
      if (id) targetId = id;
      input.addEventListener("change", function () {
        var target = targetId ? doc.getElementById(targetId) : $("[data-preview-target]", form);
        renderPreview(collectFiles(form), target);
      });
    });

    var cameraInput = $("[data-camera-input]", form);
    var cameraTrigger = $("[data-camera-trigger]", form);
    if (cameraInput && cameraTrigger) {
      cameraTrigger.addEventListener("click", function () {
        cameraInput.click();
      });
    }

    form.addEventListener("reset", function () {
      var target = targetId ? doc.getElementById(targetId) : $("[data-preview-target]", form);
      if (target) target.innerHTML = "";
    });
  });

  /* ---------------------------------------------------------------------
   * Lightbox gallery
   * ------------------------------------------------------------------- */
  var lightbox = $("#lightbox");
  if (lightbox) {
    var lightboxImage = $("img", lightbox);
    var lightboxCaption = $(".lightbox-caption", lightbox);
    var lastFocused = null;

    function openLightbox(source, caption) {
      lastFocused = doc.activeElement;
      lightboxImage.src = source;
      lightboxImage.alt = caption || "Photograph";
      lightboxCaption.textContent = caption || "";
      lightbox.classList.add("open");
      lightbox.setAttribute("aria-hidden", "false");
      body.classList.add("lightbox-active");
      var close = $("[data-lightbox-close]", lightbox);
      if (close) close.focus();
    }

    function closeLightbox() {
      lightbox.classList.remove("open");
      lightbox.setAttribute("aria-hidden", "true");
      body.classList.remove("lightbox-active");
      lightboxImage.src = "";
      if (lastFocused && lastFocused.focus) lastFocused.focus();
    }

    $$("[data-lightbox]").forEach(function (item) {
      item.addEventListener("click", function () {
        openLightbox(item.getAttribute("data-full"), item.getAttribute("data-caption"));
      });
      item.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openLightbox(item.getAttribute("data-full"), item.getAttribute("data-caption"));
        }
      });
    });

    $$("[data-lightbox-close]", lightbox).forEach(function (el) {
      el.addEventListener("click", closeLightbox);
    });
    lightbox.addEventListener("click", function (event) {
      if (event.target === lightbox) closeLightbox();
    });

    doc.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && lightbox.classList.contains("open")) {
        closeLightbox();
      }
    });
  }

  /* ---------------------------------------------------------------------
   * Keyboard shortcut: "/" focuses global search
   * ------------------------------------------------------------------- */
  var globalSearch = $(".global-search input[type=search]");
  doc.addEventListener("keydown", function (event) {
    var tag = (event.target.tagName || "").toLowerCase();
    var typing = tag === "input" || tag === "textarea" || tag === "select" || event.target.isContentEditable;
    if (event.key === "/" && !typing && globalSearch) {
      event.preventDefault();
      globalSearch.focus();
      globalSearch.select();
    }
  });

  /* ---------------------------------------------------------------------
   * Online / offline banner
   * ------------------------------------------------------------------- */
  var offlineBanner = $(".offline-banner");

  function syncConnectivity() {
    var offline = !navigator.onLine;
    body.classList.toggle("is-offline", offline);
    if (offlineBanner) {
      offlineBanner.classList.toggle("visible", offline);
    }
  }

  window.addEventListener("online", syncConnectivity);
  window.addEventListener("offline", syncConnectivity);
  syncConnectivity();

  /* ---------------------------------------------------------------------
   * Install prompt (PWA)
   * ------------------------------------------------------------------- */
  var deferredPrompt = null;
  var installButtons = $$("[data-install-app]");

  function showInstallButtons(show) {
    installButtons.forEach(function (button) {
      button.classList.toggle("hidden", !show);
    });
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    showInstallButtons(true);
  });

  installButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      deferredPrompt.userChoice.then(function () {
        deferredPrompt = null;
        showInstallButtons(false);
      });
    });
  });

  window.addEventListener("appinstalled", function () {
    deferredPrompt = null;
    showInstallButtons(false);
  });

  if (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) {
    showInstallButtons(false);
  }

  /* ---------------------------------------------------------------------
   * Service worker registration
   * ------------------------------------------------------------------- */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {
        /* Service worker registration is optional; ignore failures. */
      });
    });
  }

  /* ---------------------------------------------------------------------
   * File input labels: reflect the number of chosen files
   * ------------------------------------------------------------------- */
  $$("input[type=file].file-input").forEach(function (input) {
    input.addEventListener("change", function () {
      var count = input.files ? input.files.length : 0;
      var label = input.getAttribute("data-file-label");
      if (label) {
        input.setAttribute("data-selected", count ? count + " selected" : "");
      }
    });
  });
})();
