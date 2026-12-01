/** Wraps whole-word, case-insensitive matches of `term` in <mark> (a subtle highlight). */
export function Highlight({ text, term }: { text: string; term: string | null }) {
  if (!term) return <>{text}</>;
  const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const parts = text.split(new RegExp(`(\\b${escaped}\\b)`, 'gi'));
  return <>{parts.map((part, i) => (i % 2 === 1 ? <mark key={i}>{part}</mark> : part))}</>;
}
