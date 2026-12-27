// A page without a browser: as much of the DOM as the desk's own modules use, so a test can draw them in node and read
// what stands there. No layout: every box is where `place(el)` says, and nothing scrolls by itself.
const camel = (s) => s.replace(/-(\w)/g, (_, c) => c.toUpperCase());

class Node {
  constructor() { this.childNodes = []; this.parentNode = null; this.on = {}; }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  get parentElement() { return this.parentNode; }
  get isConnected() { return this === document.body || !!(this.parentNode && this.parentNode.isConnected); }
  appendChild(c) { c.remove(); this.childNodes.push(c); c.parentNode = this; return c; }
  append(...all) { for (const c of all) this.appendChild(c instanceof Node ? c : document.createTextNode(String(c))); }
  removeChild(c) { this.childNodes.splice(this.childNodes.indexOf(c), 1); c.parentNode = null; return c; }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceWith(c) { const p = this.parentNode; c.remove(); p.childNodes.splice(p.childNodes.indexOf(this), 1, c); c.parentNode = p; this.parentNode = null; }
  replaceChildren(...all) { this.textContent = ""; this.append(...all); }
  contains(c) { return !!c && (c === this || this.contains(c.parentNode)); }
  addEventListener(name, fn) { (this.on[name] ||= new Set()).add(fn); }
  removeEventListener(name, fn) { if (this.on[name]) this.on[name].delete(fn); }
  dispatchEvent(e) { e.target ||= this; for (const fn of this.on[e.type] || []) fn(e); return true; }
  fire(type, more = {}) { this.dispatchEvent({ type, target: this, currentTarget: this, preventDefault() {}, stopPropagation() {}, ...more }); }
  get textContent() { return this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(t) { for (const c of [...this.childNodes]) c.remove(); if (t !== "") this.appendChild(document.createTextNode(String(t))); }
}

Node.TEXT_NODE = 3;

class Text extends Node {
  constructor(t) { super(); this.data = t; this.nodeType = Node.TEXT_NODE; }
  get textContent() { return this.data; }
}

class Element extends Node {
  constructor(tag) {
    super();
    Object.assign(this, { nodeType: 1, tagName: tag.toUpperCase(), attrs: {}, dataset: {}, style: {}, className: "", title: "", scrollTop: 0, disabled: false, hidden: false, open: false, value: "", id: "" });
    const names = () => this.className.split(/\s+/).filter(Boolean);
    this.classList = {
      contains: (c) => names().includes(c),
      add: (...cs) => { this.className = [...new Set([...names(), ...cs])].join(" "); },
      remove: (...cs) => { this.className = names().filter((c) => !cs.includes(c)).join(" "); },
      toggle: (c, on = !names().includes(c)) => { this.classList[on ? "add" : "remove"](c); return on; },
    };
  }
  get children() { return this.childNodes.filter((c) => c instanceof Element); }
  get all() { return this.children.flatMap((c) => [c, ...c.all]); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k.startsWith("data-")) this.dataset[camel(k.slice(5))] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  matches(sel) {
    const any = /^(.*):is\((.*)\)$/.exec(sel);
    if (any) return any[2].split(/,(?![^(]*\))/).some((x) => this.matches(any[1] + x.trim()));
    return sel.split(",").some((all) => {
      const parts = all.trim().split(/\s+/), one = parts.pop();
      if (parts.length) return this.matches(one) && !!(this.parentNode && this.parentNode.closest && this.parentNode.closest(parts.join(" ")));
      const m = /^([a-z0-9]*)((?:\.[\w-]+|\[[^\]]+\]|:not\([^)]*\))*)$/i.exec(one);
      if (!m) throw new Error(`the stand-in page does not know the selector ${one}`);
      if (m[1] && m[1].toUpperCase() !== this.tagName) return false;
      return (m[2].match(/\.[\w-]+|\[[^\]]+\]|:not\([^)]*\)/g) || []).every((p) => {
        if (p[0] === ".") return this.classList.contains(p.slice(1));
        if (p[0] === ":") return !this.matches(p.slice(5, -1));
        const [, k, v] = /^\[([\w-]+)(?:=["']?([^"'\]]*)["']?)?\]$/.exec(p);
        const has = k.startsWith("data-") ? this.dataset[camel(k.slice(5))] : k in this.attrs ? this.attrs[k] : this[k];
        return v === undefined ? has !== undefined && has !== null : String(has) === v;
      });
    });
  }
  querySelectorAll(sel) { return this.all.filter((x) => x.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { return this.matches(sel) ? this : this.parentNode && this.parentNode.closest ? this.parentNode.closest(sel) : null; }
  getBoundingClientRect() { return globalThis.place(this); }
  get offsetHeight() { const r = this.getBoundingClientRect(); return r.bottom - r.top; }
  scrollIntoView() {}
  focus() { document.activeElement = this; }
  blur() {}
  click() { this.fire("click"); }
  setSelectionRange() {}
  showModal() { this.open = true; }
  close() { this.open = false; this.fire("close"); }
}

class Watcher { // it never sees anything by itself
  observe() {}
  unobserve() {}
  disconnect() {}
}

globalThis.place = () => ({ top: 0, bottom: 10, left: 0, right: 100 });
globalThis.Node = Node;
globalThis.IntersectionObserver = Watcher;
globalThis.ResizeObserver = Watcher;
globalThis.document = Object.assign(new Node(), { createElement: (t) => new Element(t), createElementNS: (ns, t) => new Element(t), createTextNode: (t) => new Text(t), activeElement: null });
document.body = new Element("body");
document.documentElement = document.body;
document.querySelector = (s) => document.body.querySelector(s);
document.querySelectorAll = (s) => document.body.querySelectorAll(s);
document.getElementById = (id) => document.body.all.find((x) => x.id === id) || null;
globalThis.window = globalThis;
globalThis.innerHeight = 800;
globalThis.addEventListener = () => {};
globalThis.dispatchEvent = () => true;
globalThis.requestAnimationFrame = () => 0; // nothing is laid out
for (const id of ["bar", "note"]) document.body.appendChild(Object.assign(new Element("div"), { id })); // the foot of every page
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
/** What the server answers: `routes` holds [piece of the address, the answer or a function of the request] pairs. */
globalThis.serve = (routes) => {
  globalThis.fetch = async (url, init = {}) => {
    const hit = routes.find(([piece]) => String(url).includes(piece));
    if (!hit) throw new Error(`nothing answers ${url}`);
    const got = typeof hit[1] === "function" ? hit[1](init.body ? JSON.parse(init.body) : null, String(url)) : hit[1];
    return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => got, text: async () => JSON.stringify(got) };
  };
};
globalThis.settle = async (n = 30) => { for (let i = 0; i < n; i++) await new Promise((go) => setImmediate(go)); };
