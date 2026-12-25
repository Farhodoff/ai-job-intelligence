import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const safeDomSource = readFileSync(join(root, "app/static/safe_dom.js"), "utf8");

class FakeNode {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attrs = {};
    this.className = "";
    this.dataset = {};
    this._text = "";
    this.href = "";
    this.target = "";
    this.rel = "";
  }
  set textContent(value) {
    this._text = String(value);
    this.children = [];
  }
  get textContent() {
    if (this.children.length) return this.children.map((child) => child.textContent).join("");
    return this._text;
  }
  append(...nodes) {
    nodes.forEach((node) => this.children.push(node));
  }
  appendChild(node) {
    this.children.push(node);
    return node;
  }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
  }
}

const document = {
  createElement(tag) {
    return new FakeNode(tag);
  },
};

const context = { window: {}, document, URL, globalThis: {} };
context.globalThis = context;
vm.createContext(context);
vm.runInContext(safeDomSource, context);
const SafeDom = context.window.SafeDom;

assert.equal(SafeDom.safeHttpUrl("https://japan-dev.com/jobs/example"), "https://japan-dev.com/jobs/example");
assert.equal(SafeDom.safeHttpUrl("javascript:alert(1)"), null);
assert.equal(SafeDom.safeHttpUrl("data:text/html,hi"), null);
assert.equal(SafeDom.safeHttpUrl("vbscript:msgbox(1)"), null);

const maliciousTitle = '<img src=x onerror=alert(1)>';
const maliciousQuote = '<script>alert("xss")</script>';
const titleNode = SafeDom.textEl("h3", maliciousTitle);
const quoteNode = SafeDom.textEl("blockquote", maliciousQuote);
assert.equal(titleNode.textContent, maliciousTitle);
assert.equal(quoteNode.textContent, maliciousQuote);
assert.equal(titleNode.children.length, 0);
assert.equal(quoteNode.children.length, 0);

const link = document.createElement("a");
const safe = SafeDom.safeHttpUrl("javascript:alert(1)");
if (safe) link.href = safe;
assert.equal(link.href, "");

console.log("xss_dom_ok");
