import { Marked } from "marked";

function toHeadingId(html: string): string {
  return html
    .replace(/<[^>]+>/g, "") // strip inline HTML (e.g. <code>)
    .toLowerCase()
    .replace(/[^\w\s-]/g, "") // remove punctuation (colons, parens, em dashes, etc.)
    .replace(/\s+/g, "-") // spaces → hyphens
    .replace(/-+/g, "-") // collapse multiple hyphens
    .trim();
}

export const markedWithIds = new Marked({
  renderer: {
    heading({ tokens, depth }) {
      const html = this.parser.parseInline(tokens);
      const id = toHeadingId(html);
      return `<h${depth} id="${id}">${html}</h${depth}>\n`;
    },
  },
});
