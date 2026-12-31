// The rules form of the page (words to keep, words not to use, contract) and the list of what stays. The server checks
// the words again (src/engine/rules.ts); nothing here touches the text.
const lines = text => String(text ?? "").split("\n").map(line => line.trim()).filter(Boolean);

/** The form's values as the rules of a job, or undefined when the form asks for nothing. */
export function rulesFromForm({ keep, ban, contract, strict }) {
  const kept = lines(keep);
  const banned = lines(ban).map(line => {
    const [term, use] = line.split(/\s*(?:→|=>|->)\s*/u);
    return use ? { term, use } : term;
  }).filter(rule => typeof rule === "string" ? rule : rule.term);
  if (!kept.length && !banned.length && !contract) return undefined;
  return { keep: kept, ban: banned, ...(contract ? { contract } : {}), strict: Boolean(strict) };
}

/** Sections of a rules-report event for the page; a section with nothing in it is left out. */
export function reportSections(report) {
  const section = (title, total, items, words) => ({ title: `${title} ${total}곳`, rest: total - items.length, total,
    items: items.map(item => ({ words: words(item), sentence: item.sentence })) });
  return [
    section("남은 금지어", report.leftTotal, report.left, item => item.use ? `${item.term} → ${item.use}` : item.term),
    section("다른 법의 용어", report.basisTotal, report.basis, item => `${item.term} → ${item.expected}`),
    section("쉬운 말이 있는 용어", report.plainTotal, report.plain, item => `${item.term} → ${item.plain}`)
  ].filter(entry => entry.total > 0).map(({ total: _total, ...entry }) => entry);
}
