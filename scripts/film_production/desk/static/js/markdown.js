// barsheet: the one way a text written in markdown is shown: the conversation, the idea and the script, a film's reading
// pane, a .md file opened to read. Text becomes DOM nodes and is never parsed as HTML. What is not a mark stays as it was
// typed, line breaks too, so a script's "Place: ..." and "Cast: ..." keep their own lines.

import { h } from "./ui.js";

const INLINE = /(`[^`\n]+`|\*\*[^\n]+?\*\*|(?<![\w*])\*[^\s*](?:[^*\n]*[^\s*])?\*(?![\w*])|\[added(?:@\d+|:[^\]\n]*)?\])/;

/** Inline `code`, **bold**, *italic* and a draft's [added] mark to nodes; everything else stays literal text. */
let words = null; // while a reply is drawn: how its plain text and a code in it are said (names.js)

function inline(text) {
  const out = [];
  for (const part of text.split(INLINE)) {
    if (!part) continue;
    if (/^`[^`\n]+`$/.test(part)) {
      const code = part.slice(1, -1);
      const said = words && !/\s/.test(code) ? words(code) : code;
      out.push(said === code ? h("code", { class: "md-code" }, code) : h("span", { title: code }, said));
    }
    else if (/^\*\*[^\n]+\*\*$/.test(part)) out.push(h("strong", {}, inline(part.slice(2, -2))));
    else if (/^\*[^*\n]+\*$/.test(part)) out.push(h("em", {}, inline(part.slice(1, -1))));
    else if (/^\[added@\d+\]$/.test(part)) out.push(h("span", { class: "md-added", dataset: { line: part.slice(7, -1) } })); // assumed.js puts its words and its press here
    else if (/^\[added(?::[^\]\n]*)?\]$/.test(part)) out.push(h("span", { class: "md-added", title: "Claude added this" }, part));
    else out.push(words ? words(part) : part);
  }
  return out;
}

/** The cells of a table's line; a \| is a bar in the text, and so is one inside `code`. */
function cells(line) {
  const out = [""];
  let code = false;
  const s = line.trim().replace(/^\|/, "");
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "\\" && s[i + 1] === "|") { out[out.length - 1] += "|"; i++; continue; }
    if (s[i] === "`") code = !code;
    if (s[i] === "|" && !code) out.push("");
    else out[out.length - 1] += s[i];
  }
  if (out.length > 1 && !out[out.length - 1].trim()) out.pop();
  return out.map((x) => x.trim());
}

const isRule = (line) => typeof line === "string" && line.includes("|") && cells(line).every((c) => /^:?-+:?$/.test(c));

/** `text` as blocks: {type: "p", text} | {type: "h", level, text} | {type: "list", ordered, start, items: [{depth, text}]} |
 * {type: "table", head, align, rows} | {type: "code", text} | {type: "rule"}. */
export function parseBlocks(text) {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let para = [];
  let list = null;
  const flush = () => {
    if (para.length) blocks.push({ type: "p", text: para.join("\n") });
    if (list) blocks.push(list);
    para = [];
    list = null;
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {
      flush();
      // the rest of the opening line is a language label, kept as code when it is anything else
      const info = line.trim().slice(3);
      const code = /^[\w+#.-]*$/.test(info) ? [] : [info];
      i++;
      // only a line that is exactly three backticks closes the block
      while (i < lines.length && lines[i].trim() !== "```") code.push(lines[i++]);
      blocks.push({ type: "code", text: code.join("\n") });
      continue;
    }
    const heading = /^\s{0,3}(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      flush();
      blocks.push({ type: "h", level: heading[1].length, text: heading[2].replace(/\s+#+\s*$/, "") });
      continue;
    }
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) {
      flush();
      blocks.push({ type: "rule" });
      continue;
    }
    if (line.includes("|") && isRule(lines[i + 1]) && cells(line).length === cells(lines[i + 1]).length) {
      flush();
      const head = cells(line);
      const align = cells(lines[++i]).map((c) => (/^:-+:$/.test(c) ? "center" : /-:$/.test(c) ? "right" : ""));
      const rows = [];
      while (i + 1 < lines.length && lines[i + 1].trim() && lines[i + 1].includes("|")) {
        const row = cells(lines[++i]);
        while (row.length < head.length) row.push("");
        rows.push(row);
      }
      blocks.push({ type: "table", head, align, rows });
      continue;
    }
    const item = /^(\s*)(?:[-*]|(\d+)[.)])\s+(.*)$/.exec(line);
    if (item) {
      const ordered = item[2] !== undefined;
      const indent = item[1].replace(/\t/g, "    ").length;
      if (para.length || (list && !indent && list.ordered !== ordered)) flush();
      if (!list) list = { type: "list", ordered, start: ordered ? Number(item[2]) : 1, items: [] };
      list.items.push({ depth: Math.min(3, Math.floor(indent / 2)), text: item[3] });
      continue;
    }
    if (!line.trim()) {
      flush();
      continue;
    }
    if (list) flush();
    para.push(line);
  }
  flush();
  return blocks;
}

function tableNode(block) {
  const cell = (tag, text, i) => h(tag, { class: block.align[i] ? `md-${block.align[i]}` : "" }, inline(text));
  return h("div", { class: "md-table", tabIndex: 0, attrs: { role: "region", "aria-label": "Table" } }, h("table", {},
    h("thead", {}, h("tr", {}, block.head.map((c, i) => cell("th", c, i)))),
    h("tbody", {}, block.rows.map((row) => h("tr", {}, row.map((c, i) => cell("td", c, i)))))));
}

function blockNode(block) {
  if (block.type === "code") return h("pre", { class: "md-pre" }, h("code", {}, block.text));
  if (block.type === "rule") return h("hr", { class: "md-rule" });
  if (block.type === "table") return tableNode(block);
  if (block.type === "h") return h(block.level === 1 ? "h3" : block.level === 2 ? "h4" : "h5", { class: "md-h" }, inline(block.text));
  if (block.type === "list") {
    return h(block.ordered ? "ol" : "ul", { class: "md-list", attrs: block.start > 1 ? { start: String(block.start) } : {} },
      block.items.map((x) => h("li", { class: x.depth ? `md-in${x.depth}` : "" }, inline(x.text))));
  }
  return h("p", { class: "md-p" }, inline(block.text));
}

/**
 * Show `text` in `container`. `state` ({blocks: [], words?: (text) => text}) is kept by the caller between calls: a block that has not changed keeps
 * its node, so only the block still growing is rebuilt on each delta and a selection in earlier text survives.
 */
export function renderRich(container, text, state) {
  container.classList.add("md");
  const blocks = parseBlocks(text);
  blocks.forEach((block, i) => {
    const key = JSON.stringify(block);
    const old = state.blocks[i];
    if (old && old.key === key) return;
    words = state.words || null;
    const node = blockNode(block);
    words = null;
    if (old) old.node.replaceWith(node);
    else container.appendChild(node);
    state.blocks[i] = { key, node };
  });
  while (state.blocks.length > blocks.length) state.blocks.pop().node.remove();
}

/** A whole text shown in `container` in place of what it held. */
export function richText(container, text) {
  container.replaceChildren();
  renderRich(container, String(text || ""), { blocks: [] });
  return container;
}
