import type { AnalysisError, AnalysisErrorCode } from '../api/errors';
import { formatResetTime } from '../lib/format';
import './StatusViews.css';

interface ErrorCopy {
  title: string;
  body: string;
  action: 'editChannel' | 'editDates' | 'retry' | null;
  actionLabel?: string;
}

/** Calm wording per error; the card sits in the step column, not over the page. */
const ERROR_COPY: Record<AnalysisErrorCode, ErrorCopy> = {
  // Normally handled by reopening step 1 with the message inline (see App).
  INVALID_CHANNEL: {
    title: "We couldn't find that channel",
    body: 'Check the spelling of the handle, or paste the channel link from YouTube. Handles look like @creatorlab.',
    action: 'editChannel',
    actionLabel: 'Edit channel',
  },
  COMMENTS_UNAVAILABLE: {
    title: 'No comments to analyze',
    body: 'Comments are turned off on these videos, or no videos were published in these periods. Try wider dates.',
    action: 'editDates',
    actionLabel: 'Change dates',
  },
  QUOTA_EXHAUSTED: {
    title: 'Daily YouTube quota reached',
    body: "Today's YouTube allowance is used up, so new videos and comments can't be fetched. Analyses that already ran still open.",
    action: null,
  },
  NETWORK: {
    title: "Can't reach the analysis service",
    body: 'Check your connection and try again. If it keeps happening, the service may be down.',
    action: 'retry',
    actionLabel: 'Try again',
  },
  UNKNOWN: {
    title: 'Something went wrong',
    body: "The analysis didn't finish. Trying again usually helps.",
    action: 'retry',
    actionLabel: 'Try again',
  },
};

interface ErrorStateProps {
  error: AnalysisError;
  onRetry: () => void;
  onEditChannel: () => void;
  onEditDates: () => void;
}

export function ErrorState({ error, onRetry, onEditChannel, onEditDates }: ErrorStateProps) {
  const copy = ERROR_COPY[error.code];
  const handler = { editChannel: onEditChannel, editDates: onEditDates, retry: onRetry };
  return (
    <section className="step notice" role="alert" aria-labelledby="notice-title">
      <div className="pad">
        <h2 id="notice-title">{copy.title}</h2>
        <p className="hint">{copy.body}</p>
        {error.code === 'QUOTA_EXHAUSTED' && error.retryAt && (
          <p className="notice__meta">It resets at midnight Pacific time ({formatResetTime(error.retryAt)}).</p>
        )}
        {(error.code === 'UNKNOWN' || error.code === 'COMMENTS_UNAVAILABLE') && error.message && (
          <p className="notice__detail">
            <span className="visually-hidden">Details: </span>
            {error.message}
          </p>
        )}
        {copy.action && (
          <button type="button" className="btn" onClick={handler[copy.action]}>
            {copy.actionLabel}
          </button>
        )}
      </div>
    </section>
  );
}
