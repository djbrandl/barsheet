// Reads the desk's own modules (argv[2]: their folder) with the parser that node carries, and prints as JSON: `undefined`, every name that is used
// and declared nowhere; `missing`, every import of a name its module does not export; `unused`, every import and every own name of a module that
// nothing in it uses; `alone`, every export that no other module imports. Run with node --expose-internals.
const fs = require("fs");
const path = require("path");
const acorn = require("internal/deps/acorn/acorn/dist/acorn");

const BROWSER = "document window location navigator fetch setTimeout clearTimeout setInterval clearInterval requestAnimationFrame cancelAnimationFrame queueMicrotask console URL URLSearchParams FormData XMLHttpRequest AbortController EventSource Blob File FileReader Image Audio AudioContext OfflineAudioContext ResizeObserver IntersectionObserver MutationObserver CustomEvent Event KeyboardEvent Node Element HTMLElement DOMParser getComputedStyle getSelection matchMedia localStorage sessionStorage history performance crypto structuredClone TextDecoder TextEncoder Response Request Headers DOMException CSS innerWidth innerHeight devicePixelRatio addEventListener removeEventListener dispatchEvent alert confirm Notification speechSynthesis SpeechSynthesisUtterance HTMLButtonElement".split(" ");
const KNOWN = new Set([...Object.getOwnPropertyNames(globalThis), ...BROWSER, "arguments", "undefined"]);

const names = (p) => !p ? [] : p.type === "Identifier" ? [p.name] : p.type === "ObjectPattern" ? p.properties.flatMap((x) => names(x.type === "RestElement" ? x.argument : x.value))
  : p.type === "ArrayPattern" ? p.elements.flatMap(names) : p.type === "AssignmentPattern" ? names(p.left) : p.type === "RestElement" ? names(p.argument) : [];
const FN = /^(FunctionDeclaration|FunctionExpression|ArrowFunctionExpression)$/;
const kids = (n) => Object.entries(n).flatMap(([k, v]) => (k === "type" ? [] : Array.isArray(v) ? v : [v])).filter((v) => v && typeof v.type === "string");

function read(file) {
  const tree = acorn.parse(fs.readFileSync(file, "utf-8"), { ecmaVersion: "latest", sourceType: "module", locations: true });
  const out = { undefined: [], imports: [], exports: new Set(), top: new Map(), own: null };
  const scope = (up) => ({ up, has: new Map() });
  const put = (s, name, at) => { if (!s.has.has(name)) s.has.set(name, { line: at.loc.start.line, used: 0 }); };
  /** What stands in a block itself: let, const, class, function; `var` goes to the function. */
  const declare = (body, s) => {
    for (let x of body) {
      if (!x) continue;
      if (/^Export(Named|Default)Declaration$/.test(x.type) && x.declaration) x = x.declaration;
      if (x.type === "VariableDeclaration") for (const d of x.declarations) for (const n of names(d.id)) put(s, n, x);
      if ((x.type === "FunctionDeclaration" || x.type === "ClassDeclaration") && x.id) put(s, x.id.name, x);
    }
  };
  const use = (name, s, at) => {
    for (let x = s; x; x = x.up) if (x.has.has(name)) return void (x.has.get(name).used += 1);
    if (!KNOWN.has(name)) out.undefined.push([name, at.loc.start.line]);
  };
  const pattern = (p, s) => { // the defaults and the computed keys in it are read
    if (!p) return;
    if (p.type === "AssignmentPattern") { pattern(p.left, s); walk(p.right, s); }
    if (p.type === "ObjectPattern") for (const x of p.properties) { if (x.computed) walk(x.key, s); pattern(x.type === "RestElement" ? x.argument : x.value, s); }
    if (p.type === "ArrayPattern") p.elements.forEach((x) => pattern(x, s));
    if (p.type === "RestElement") pattern(p.argument, s);
  };
  const fn = (n, s) => {
    const mine = scope(s);
    if (n.type === "FunctionExpression" && n.id) { put(mine, n.id.name, n); }
    for (const p of n.params) for (const x of names(p)) put(mine, x, n);
    for (const p of n.params) pattern(p, mine);
    if (n.body.type === "BlockStatement") { declare(n.body.body, mine); n.body.body.forEach((x) => walk(x, mine)); } else walk(n.body, mine);
  };
  function walk(n, s) {
    if (!n) return;
    if (FN.test(n.type)) return void fn(n, s);
    switch (n.type) {
      case "Identifier": return void use(n.name, s, n);
      case "ImportDeclaration": return;
      case "ExportNamedDeclaration":
        if (n.declaration) return void walk(n.declaration, s);
        if (!n.source) for (const x of n.specifiers) use(x.local.name, s, n);
        return;
      case "MemberExpression": walk(n.object, s); if (n.computed) walk(n.property, s); return;
      case "Property": case "MethodDefinition": case "PropertyDefinition": if (n.computed) walk(n.key, s); walk(n.value, s); return;
      case "VariableDeclarator": pattern(n.id, s); walk(n.init, s); return;
      case "LabeledStatement": walk(n.body, s); return;
      case "BreakStatement": case "ContinueStatement": case "MetaProperty": return;
      case "ClassDeclaration": case "ClassExpression": walk(n.superClass, s); walk(n.body, s); return;
      case "BlockStatement": case "StaticBlock": { const mine = scope(s); declare(n.body, mine); n.body.forEach((x) => walk(x, mine)); return; }
      case "SwitchStatement": { walk(n.discriminant, s); const mine = scope(s); declare(n.cases.flatMap((x) => x.consequent), mine); n.cases.forEach((x) => { walk(x.test, mine); x.consequent.forEach((y) => walk(y, mine)); }); return; }
      case "ForStatement": case "ForInStatement": case "ForOfStatement": { const mine = scope(s); declare([n.init || n.left], mine); kids(n).forEach((x) => walk(x, mine)); return; }
      case "CatchClause": { const mine = scope(s); for (const x of names(n.param)) put(mine, x, n); pattern(n.param, mine); walk(n.body, mine); return; }
      default: kids(n).forEach((x) => walk(x, s));
    }
  }
  const top = scope(null);
  for (const n of tree.body) {
    if (n.type === "ImportDeclaration") for (const x of n.specifiers) {
      put(top, x.local.name, n);
      out.imports.push([n.source.value, x.type === "ImportSpecifier" ? x.imported.name : x.type === "ImportDefaultSpecifier" ? "default" : "*", n.loc.start.line]);
    }
    if (n.type === "ExportDefaultDeclaration") out.exports.add("default");
    if (n.type === "ExportNamedDeclaration") {
      if (n.declaration) (n.declaration.id ? [n.declaration.id.name] : n.declaration.declarations.flatMap((d) => names(d.id))).forEach((x) => out.exports.add(x));
      for (const x of n.specifiers) { out.exports.add(x.exported.name); if (n.source) out.imports.push([n.source.value, x.local.name, n.loc.start.line]); }
    }
  }
  declare(tree.body, top);
  tree.body.forEach((x) => walk(x, top));
  // import("./x.js") reads a whole module
  const lazy = (n) => { if (n.type === "ImportExpression" && n.source.type === "Literal") out.imports.push([n.source.value, "*", n.loc.start.line]); kids(n).forEach(lazy); };
  lazy(tree);
  out.top = top.has;
  return out;
}

const home = path.resolve(process.argv[2]);
const files = fs.readdirSync(home, { recursive: true }).map(String).filter((f) => f.endsWith(".js")).map((f) => path.join(home, f));
const all = new Map(files.map((f) => [f, read(f)]));
const said = (f) => path.relative(home, f).replace(/\\/g, "/");
const got = { undefined: [], missing: [], unused: [], alone: [] };
const taken = new Map(files.map((f) => [f, new Set()]));
for (const [f, x] of all) {
  for (const [name, line] of x.undefined) got.undefined.push(`${said(f)}:${line} ${name}`);
  for (const [from, name, line] of x.imports) {
    const to = path.resolve(path.dirname(f), from);
    if (!from.startsWith(".")) continue;
    if (!all.has(to) || (name !== "*" && !all.get(to).exports.has(name))) got.missing.push(`${said(f)}:${line} ${name} of ${from}`);
    else taken.get(to).add(name);
  }
  for (const [name, y] of x.top) if (!y.used && !x.exports.has(name)) got.unused.push(`${said(f)}:${y.line} ${name}`);
}
for (const [f, x] of all) if (!taken.get(f).has("*")) for (const name of x.exports) if (!taken.get(f).has(name)) got.alone.push(`${said(f)} ${name}${x.top.get(name) && x.top.get(name).used ? " (used in its own file)" : ""}`);
console.log(JSON.stringify(got));
