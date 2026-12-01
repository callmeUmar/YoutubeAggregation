import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { AnalysisService } from '../api/service';
import type { CommentEvidence, Sentiment } from '../api/types';
import { MoodPill } from '../components/MoodPill';
import { type SegmentOption, SegmentedControl } from '../components/SegmentedControl';
import { useComments } from '../hooks/useComments';
import { prefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import { formatDate } from '../lib/dates';
import { formatCount } from '../lib/format';
import { MOODS, moodLabel } from '../lib/mood';
import { Highlight } from './Highlight';
import { type EvidenceSelection, selectionSummary, selectionTitle, selectionToFilter } from './selection';
import './Drawer.css';

type MoodFilter = Sentiment | 'all';
const MOOD_FILTERS: readonly SegmentOption<MoodFilter>[] = [
  { value: 'all', label: 'All' },
  ...MOODS.map((m) => ({ value: m, label: moodLabel(m) })),
];
const CLOSE_MS = 250; // the concept's .shade / .drawer transition
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface Props {
  selection: EvidenceSelection;
  service: AnalysisService;
  analysisKey: string;
  isDemo: boolean;
  onClose: () => void;
}

/**
 * The comments behind a number: a modal dialog from the right over a dimmed
 * page. Esc, the backdrop and Close all close it; focus is trapped inside and
 * returns to whatever opened it.
 */
export function EvidenceDrawer({ selection, service, analysisKey, isDemo, onClose }: Props) {
  const [open, setOpen] = useState(false);
  const shade = useRef<HTMLDivElement>(null);
  const drawer = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const closing = useRef(false);

  const close = () => {
    if (closing.current) return;
    closing.current = true;
    setOpen(false);
    window.setTimeout(onClose, prefersReducedMotion() ? 0 : CLOSE_MS);
  };

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // The rest of the page is inert and doesn't scroll while the dialog is open.
    const others = [...document.body.children].filter((el) => el !== shade.current && !el.hasAttribute('inert'));
    others.forEach((el) => el.setAttribute('inert', ''));
    const overflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    closeButton.current?.focus();
    const frame = requestAnimationFrame(() => setOpen(true));
    return () => {
      cancelAnimationFrame(frame);
      others.forEach((el) => el.removeAttribute('inert'));
      document.documentElement.style.overflow = overflow;
      opener?.focus({ preventScroll: true });
    };
  }, []);

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') close();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  });

  const trapFocus = (event: KeyboardEvent) => {
    if (event.key !== 'Tab' || !drawer.current) return;
    const items = [...drawer.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) return;
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  return createPortal(
    <div
      ref={shade}
      className={open ? 'shade open' : 'shade'}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div ref={drawer} className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title" aria-describedby="drawer-sub" onKeyDown={trapFocus}>
        <header>
          <h3 id="drawer-title">{selectionTitle(selection)}</h3>
          <button ref={closeButton} type="button" className="ghost" onClick={close}>
            Close
          </button>
        </header>
        <DrawerComments selection={selection} service={service} analysisKey={analysisKey} isDemo={isDemo} />
      </div>
    </div>,
    document.body,
  );
}

function DrawerComments({
  selection,
  service,
  analysisKey,
  isDemo,
}: Omit<Props, 'onClose'>) {
  const [mood, setMood] = useState<MoodFilter>('all');
  const activeMood = mood === 'all' ? null : mood;
  const filter = useMemo(() => selectionToFilter(selection, activeMood), [selection, activeMood]);
  const comments = useComments(service, analysisKey, filter);
  const term = selection.kind === 'keyword' ? selection.term : null;

  return (
    <>
      <p id="drawer-sub" className="sub" aria-live="polite">
        {comments.status === 'success'
          ? selectionSummary(selection, comments.total, selection.kind === 'sentiment' ? null : activeMood)
          : comments.status === 'error'
            ? 'Couldn’t load the comments.'
            : 'Loading comments…'}
      </p>
      {selection.kind !== 'sentiment' && (
        <div className="drawer__moods">
          <SegmentedControl label="Show comments by mood" options={MOOD_FILTERS} value={mood} onChange={setMood} />
        </div>
      )}

      {comments.status === 'error' && (
        <p className="drawer__error" role="alert">
          {comments.error?.message}{' '}
          <button type="button" className="ghost" onClick={comments.retry}>
            Try again
          </button>
        </p>
      )}
      {comments.status === 'success' && comments.items.length > 0 && (
        <ol className="cms" aria-label="Comments">
          {comments.items.map((comment) => (
            <CommentItem key={comment.id} comment={comment} term={term} isDemo={isDemo} />
          ))}
        </ol>
      )}
      {comments.status === 'success' && comments.total > 0 && (
        <div className="drawer__more">
          <span>
            Showing {formatCount(comments.items.length)} of {formatCount(comments.total)}
          </span>
          {comments.nextCursor && (
            <button
              type="button"
              className="ghost"
              onClick={comments.loadMore}
              disabled={comments.loadingMore}
              aria-busy={comments.loadingMore || undefined}
            >
              {comments.loadingMore ? 'Loading…' : 'Show more'}
            </button>
          )}
        </div>
      )}
      {comments.loadMoreError && (
        <p className="drawer__error" role="alert">
          Couldn’t load more comments. {comments.loadMoreError.message}
        </p>
      )}
      {isDemo && (
        <p className="drawer__demo">Demo comments, authors and video titles are made up, so they aren’t linked to YouTube.</p>
      )}
    </>
  );
}

function CommentItem({ comment, term, isDemo }: { comment: CommentEvidence; term: string | null; isDemo: boolean }) {
  return (
    <li className="cm">
      <div className="who">
        {comment.authorName ?? 'A viewer'} <span>· {comment.video.title}</span>
      </div>
      <p>
        <Highlight text={comment.text} term={term} />
      </p>
      <div className="meta">
        <MoodPill sentiment={comment.sentiment} />
        <span>{formatCount(comment.likeCount)} likes</span>
        <span>Period {comment.period}</span>
        {comment.isReply && <span>Reply</span>}
        <time dateTime={comment.publishedAt}>{formatDate(comment.publishedAt)}</time>
        {!isDemo && (
          <a href={comment.url} target="_blank" rel="noopener noreferrer">
            Open on YouTube<span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        )}
      </div>
    </li>
  );
}
