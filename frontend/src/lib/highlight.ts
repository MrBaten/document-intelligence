export interface Segment {
  text: string;
  match: boolean;
}

function split(text: string, pattern: RegExp): Segment[] {
  const segments: Segment[] = [];
  let end = 0;
  for (const found of text.matchAll(pattern)) {
    if (found.index > end) segments.push({ text: text.slice(end, found.index), match: false });
    segments.push({ text: found[0], match: true });
    end = found.index + found[0].length;
  }
  if (end < text.length) segments.push({ text: text.slice(end), match: false });
  return segments;
}

function escape(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function highlightTerms(text: string, query: string): Segment[] {
  const terms = query.split(/[\s"']+/).filter((term) => term.length > 1);
  if (terms.length === 0) return text ? [{ text, match: false }] : [];
  const longestFirst = [...terms].sort((a, b) => b.length - a.length);
  return split(text, new RegExp(longestFirst.map(escape).join("|"), "gi"));
}

/** Line breaks and runs of spaces in the page may differ from the quoted evidence. */
export function highlightPhrase(text: string, phrase: string | null): Segment[] {
  const words = phrase?.trim().split(/\s+/).filter(Boolean) ?? [];
  if (words.length === 0) return text ? [{ text, match: false }] : [];
  return split(text, new RegExp(words.map(escape).join("\\s+"), "gi"));
}
