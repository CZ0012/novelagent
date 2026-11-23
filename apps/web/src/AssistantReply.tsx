import type { ReactNode } from "react";

// Only paired ** delimiters are presentation. Everything else remains a React
// text node, including HTML, tool-looking strings and TeX.
const markers = /^ {0,3}(`{3,}|~{3,})[^\r\n]*|\\[\\*`$()[\]]|`+|\$\$?|\*+|\r?\n(?:[ \t]*\r?\n)?/gm;

function paragraphBreak(token: string) {
  return token.indexOf("\n") !== token.lastIndexOf("\n");
}

export function AssistantReply({ text, streaming = false }: { text: string; streaming?: boolean }) {
  if (!text.includes("**") && !(streaming && text.endsWith("*"))) return <>{text}</>;

  const tokens = Array.from(text.matchAll(markers));
  // A lone currency sign or inline backtick should not hide later emphasis.
  const next = new Map<string, number>();
  const closing = new Map<number, number>();
  for (let i = tokens.length - 1; i >= 0; i--) {
    const match = tokens[i], token = match[0];
    if (match[1] || paragraphBreak(token)) {
      next.clear();
      continue;
    }
    if (token.includes("\n")) { next.delete("$"); continue; }
    if (!/^(?:`+|\$\$?|\\[()[\]])$/.test(token)) continue;
    const end = token === "\\(" ? "\\)" : token === "\\[" ? "\\]" : token;
    const later = next.get(end);
    if (later !== undefined) closing.set(i, later);
    const at = match.index!;
    if (token !== "$" || (at > 0 && !/\s/.test(text[at - 1]) && !/\d/.test(text[at + 1] ?? ""))) {
      next.set(token, i);
    }
  }

  const nodes: ReactNode[] = [];
  let start = 0, open = -1, fence = "", visibleEnd = text.length;
  function strong(end: number) {
    if (start < open) nodes.push(text.slice(start, open));
    nodes.push(<strong key={open}>{text.slice(open + 2, end)}</strong>);
    start = end + 2;
    open = -1;
  }

  for (let i = 0; i < tokens.length; i++) {
    const match = tokens[i], token = match[0], at = match.index!;
    if (match[1]) {
      const marker = match[1];
      if (!fence) { fence = marker; open = -1; }
      else if (marker[0] === fence[0] && marker.length >= fence.length && token.trim() === marker) fence = "";
      continue;
    }
    if (fence) continue;
    if (token.includes("\n")) {
      if (paragraphBreak(token)) open = -1;
      continue;
    }
    if (token[0] === "`" || token[0] === "$" || token === "\\(" || token === "\\[") {
      const end = closing.get(i);
      if (end !== undefined && (token !== "$" || !/\s/.test(text[at + 1] ?? ""))) i = end;
      else if (streaming && end === undefined && (token !== "$" || !/[\d\s]/.test(text[at + 1] ?? ""))) break;
      continue;
    }
    if (streaming && open === -1 && (token === "*" || token === "**") && at + token.length === text.length) {
      visibleEnd = at; // Wait for the next character to disambiguate a split opening delimiter.
      break;
    }
    if (token !== "**" && !(token === "****" && open !== -1)) continue;
    const before = text[at - 1] ?? "", after = text[at + token.length] ?? "";
    if (/\w/.test(before) && /\d/.test(after)) continue; // Plain-text exponent, e.g. x**2.
    if (open !== -1 && before && !/\s/.test(before)) {
      strong(at);
      if (token === "****" && after && !/\s/.test(after)) open = at + 2;
    } else if (token === "**" && after && !/\s/.test(after)) {
      open = at;
    }
  }

  if (streaming && open !== -1 && text.length > open + 2) {
    // A preview can end in the middle of a span. Reparse the canonical reply
    // on completion so a genuinely unmatched delimiter remains literal.
    if (start < open) nodes.push(text.slice(start, open));
    const partial = text.slice(open + 2);
    nodes.push(<strong key={open}>{partial.endsWith("*") ? partial.slice(0, -1) : partial}</strong>);
  } else {
    nodes.push(text.slice(start, visibleEnd));
  }
  return <>{nodes}</>;
}
