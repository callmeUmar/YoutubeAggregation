import { useEffect, useState } from 'react';
import type { AnalysisService } from '../api/service';
import type { KeywordStat } from '../api/types';
import { formatCount, share } from '../lib/format';
import type { NotableChange } from './changes';
import type { EvidenceSelection } from './selection';

const QUOTE_MAX = 160;
const pct = (k: KeywordStat, mood: 'praise' | 'criticism') => Math.round(share(k.sentiment[mood], k.count) ?? 0);

interface Props {
  changes: NotableChange[];
  service: AnalysisService;
  analysisKey: string;
  onSelect: (selection: EvidenceSelection) => void;
}

/** "What notably changed": up to four cards; nothing at all when no term moved enough. */
export function ChangeCards({ changes, service, analysisKey, onSelect }: Props) {
  if (changes.length === 0) return null;
  return (
    <section aria-labelledby="changes-title">
      <h3 id="changes-title" className="changes-title">
        What notably changed
      </h3>
      <div className="changes">
        {changes.map((change) => (
          <ChangeCard
            key={change.term}
            change={change}
            service={service}
            analysisKey={analysisKey}
            onOpen={() => onSelect({ kind: 'keyword', period: null, term: change.term })}
          />
        ))}
      </div>
    </section>
  );
}

interface Fetched {
  quote: string | null;
  /** Exact counts from the comments endpoint, for a term missing from a top list. */
  countA: number | null;
  countB: number | null;
}

function ChangeCard({
  change,
  service,
  analysisKey,
  onOpen,
}: {
  change: NotableChange;
  service: AnalysisService;
  analysisKey: string;
  onOpen: () => void;
}) {
  const [fetched, setFetched] = useState<Fetched>({ quote: null, countA: null, countB: null });

  // Lazily: the most-liked matching comment from period B (limit 1), whose total
  // is also period B's exact count; plus period A's count if A's list lacks the term.
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const none = () => null; // a failed fetch (or an abort) means no quote or count: the card still shows
    void Promise.all([
      service.getComments(analysisKey, { period: 'B', keyword: change.term, limit: 1 }, { signal }).catch(none),
      change.a
        ? Promise.resolve(null)
        : service.getComments(analysisKey, { period: 'A', keyword: change.term, limit: 1 }, { signal }).catch(none),
    ]).then(([inB, inA]) => {
      if (signal.aborted) return;
      setFetched({ quote: inB?.items[0]?.text ?? null, countA: inA?.total ?? null, countB: inB?.total ?? null });
    });
    return () => controller.abort();
  }, [service, analysisKey, change.term, change.a]);

  const countA = change.a?.count ?? fetched.countA;
  const countB = change.b?.count ?? fetched.countB;
  const mentions = `${countA === null ? '…' : formatCount(countA)} → ${countB === null ? '…' : formatCount(countB)} mentions`;
  const detail =
    change.kind === 'fewerComplaints' && change.a && change.b
      ? `${mentions} · criticism ${pct(change.a, 'criticism')}% → ${pct(change.b, 'criticism')}%`
      : (change.kind === 'rising' || change.kind === 'morePraise') && change.b
        ? `${mentions} · ${pct(change.b, 'praise')}% loved it`
        : mentions;
  const quote = fetched.quote && (fetched.quote.length > QUOTE_MAX ? `${fetched.quote.slice(0, QUOTE_MAX - 1).trimEnd()}…` : fetched.quote);

  return (
    <button type="button" className="chg" onClick={onOpen}>
      <span>{change.term}</span>
      <b>{change.title}</b>
      <span>{detail}</span>
      {quote && <span className="q">“{quote}”</span>}
    </button>
  );
}
