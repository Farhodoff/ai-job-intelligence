(function (root) {
  function safeHttpUrl(value) {
    if (!value || typeof value !== "string") return null;
    const candidate = value.trim();
    if (!candidate) return null;
    try {
      const parsed = new URL(candidate);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
      if (!parsed.hostname) return null;
      if (parsed.username || parsed.password) return null;
      return parsed.href;
    } catch (_error) {
      return null;
    }
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function textEl(tag, text, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text == null ? "" : String(text);
    return node;
  }

  root.SafeDom = { safeHttpUrl, clear, textEl };
})(typeof window !== "undefined" ? window : globalThis);
