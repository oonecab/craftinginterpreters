(function () {
  "use strict";

  var versions = window.CraftingInterpretersLanguages;
  if (!versions || !versions.en || !versions.zh) return;

  var script = document.currentScript;
  var siteUrl = new URL(".", script.src);
  var preferenceKey = "crafting-interpreters:language:" + siteUrl.href;
  var protectedTags = /^(PRE|CODE|SCRIPT|STYLE|KBD|SAMP)$/;
  var textBindings = [];
  var attributeBindings = [];
  var language;
  var button;

  // Text is grouped between child elements so that formatting whitespace need
  // not create identical text nodes in both languages. Existing elements and
  // their event handlers, code examples, and anchors stay in place.
  function textSlots(element) {
    var slots = [""];
    Array.prototype.forEach.call(element.childNodes, function (node) {
      if (node.nodeType === 1) slots.push("");
      else if (node.nodeType === 3) slots[slots.length - 1] += node.data;
    });
    return slots;
  }

  function collectBindings(actual, english, chinese) {
    if (actual.tagName !== english.tagName ||
        english.tagName !== chinese.tagName) {
      throw new Error("The language versions have different page structures.");
    }
    if (protectedTags.test(actual.tagName)) return;

    ["title", "alt"].forEach(function (name) {
      var en = english.getAttribute(name);
      var zh = chinese.getAttribute(name);
      if (en !== zh) {
        attributeBindings.push({element: actual, name: name, en: en, zh: zh});
      }
    });

    var children = Array.prototype.slice.call(actual.children);
    if (children.length !== english.children.length ||
        children.length !== chinese.children.length) {
      throw new Error("The language versions have different page structures.");
    }

    var enSlots = textSlots(english);
    var zhSlots = textSlots(chinese);
    enSlots.forEach(function (en, index) {
      if (en !== zhSlots[index]) {
        textBindings.push({
          element: actual,
          before: index > 0 ? children[index - 1] : null,
          after: children[index] || null,
          en: en,
          zh: zhSlots[index]
        });
      }
    });

    children.forEach(function (child, index) {
      collectBindings(child, english.children[index], chinese.children[index]);
    });
  }

  function replaceText(binding, text) {
    var node = binding.before ? binding.before.nextSibling :
        binding.element.firstChild;
    while (node && node !== binding.after) {
      var next = node.nextSibling;
      if (node.nodeType === 3) binding.element.removeChild(node);
      node = next;
    }
    if (text) {
      binding.element.insertBefore(document.createTextNode(text), binding.after);
    }
  }

  function readPreference() {
    try {
      return window.localStorage.getItem(preferenceKey);
    } catch (error) {
      return null;
    }
  }

  function rememberPreference(value) {
    try {
      window.localStorage.setItem(preferenceKey, value);
    } catch (error) {
      // Language switching still works when browser storage is unavailable.
    }
  }

  function requestedLanguage() {
    var requested = new URL(window.location.href).searchParams.get("lang");
    if (requested === "en" || requested === "zh") return requested;
    var saved = readPreference();
    return saved === "en" ? "en" : "zh";
  }

  function updateLinks(value) {
    Array.prototype.forEach.call(document.querySelectorAll("a[href]"),
        function (link) {
      var original = link.getAttribute("href");
      // In-page anchors should continue to scroll without reloading the page.
      if (!original || original.charAt(0) === "#") return;
      var url = new URL(original, window.location.href);
      if (original === "/") url = new URL("index.html", siteUrl);
      if (url.origin !== siteUrl.origin ||
          url.pathname.indexOf(siteUrl.pathname) !== 0 ||
          !/\.html$/.test(url.pathname)) return;
      url.searchParams.set("lang", value);
      link.setAttribute("href", url.href);
    });
  }

  function readingPosition() {
    if (window.pageYOffset === 0) return {top: 0};
    var line = Math.min(96, window.innerHeight / 4);
    var best;
    var distance = Infinity;
    var blocks = document.querySelectorAll(
        "article h1, article h2, article h3, article h4, article p, article pre, article li");
    Array.prototype.forEach.call(blocks, function (block) {
      if (block.closest("aside")) return;
      var rect = block.getBoundingClientRect();
      if (!rect.height) return;
      var nextDistance = rect.top <= line && rect.bottom > line ? 0 :
          Math.min(Math.abs(rect.top - line), Math.abs(rect.bottom - line));
      if (nextDistance <= distance) {
        distance = nextDistance;
        best = {element: block, fraction: (line - rect.top) / rect.height, line: line};
      }
    });
    return best || {top: window.pageYOffset};
  }

  function restorePosition(position) {
    if (typeof window.refreshAsides === "function") window.refreshAsides();
    var top = position.top;
    if (position.element) {
      var rect = position.element.getBoundingClientRect();
      top = window.pageYOffset + rect.top + rect.height * position.fraction -
          position.line;
    }
    window.scrollTo(0, Math.max(0, top));
  }

  function applyLanguage(value, keepPosition) {
    var position = keepPosition ? readingPosition() : null;
    textBindings.forEach(function (binding) {
      replaceText(binding, binding[value]);
    });
    attributeBindings.forEach(function (binding) {
      if (binding[value] === null) binding.element.removeAttribute(binding.name);
      else binding.element.setAttribute(binding.name, binding[value]);
    });

    language = value;
    document.documentElement.lang = value === "zh" ? "zh-CN" : "en";
    document.title = versions[value].title;
    button.textContent = value === "zh" ? "English" : "中文";
    button.lang = value === "zh" ? "en" : "zh-CN";
    button.setAttribute("aria-label", value === "zh" ?
        "Switch to English" : "切换到中文");
    rememberPreference(value);
    updateLinks(value);

    if (position) restorePosition(position);
    else if (typeof window.refreshAsides === "function") window.refreshAsides();
  }

  function updateAddress(value) {
    var url = new URL(window.location.href);
    url.searchParams.set("lang", value);
    try {
      window.history.replaceState(window.history.state, "", url.href);
    } catch (error) {
      // Some browsers restrict history changes on local file URLs.
    }
  }

  function initialize() {
    try {
      var parser = new DOMParser();
      var english = parser.parseFromString(versions.en.body, "text/html").body;
      var chinese = parser.parseFromString(versions.zh.body, "text/html").body;
      collectBindings(document.body, english, chinese);
    } catch (error) {
      window.console.error("Could not initialize the language switch:", error);
      return;
    }

    button = document.createElement("button");
    button.type = "button";
    button.id = "book-language-toggle";
    button.className = "language-toggle";
    button.addEventListener("click", function () {
      var next = language === "zh" ? "en" : "zh";
      applyLanguage(next, true);
      updateAddress(next);
    });
    applyLanguage(requestedLanguage(), false);
    document.body.appendChild(button);

    window.addEventListener("popstate", function () {
      applyLanguage(requestedLanguage(), true);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialize);
  } else {
    initialize();
  }
}());
