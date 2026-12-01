import type { AnalysisError, AnalysisErrorCode } from '../api/errors';
import { Icon, type IconName } from '../components/Icon';
import { formatResetTime } from '../lib/format';
import './StatusViews.css';

/* ------------------------------------------------------------------ */
/* Demo banner                                                         */
/* ------------------------------------------------------------------ */

export function DemoBanner() {
  return (
    <div className="demo-banner" role="note" aria-label="Demo data notice">
      <Icon name="flask" size={18} />
      <p>
        <strong>DEMO DATA.</strong> These numbers and comments are generated locally from a fixed seed so the
        dashboard can be reviewed before the backend is ready. They are <strong>not</strong> from the YouTube API and
        don’t describe any real channel.
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Errors                                                              */
/* ------------------------------------------------------------------ */

interface ErrorCopy {
  icon: IconName;
  title: string;
  body: string;
  action: 'editChannel' | 'editDates' | 'retry' | null;
  actionLabel?: string;
}

const ERROR_COPY: Record<AnalysisErrorCode, ErrorCopy> = {
  INVALID_CHANNEL: {
    icon: 'search',
    title: 'We couldn’t find that channel',
    body: 'Check the spelling of the handle or paste the channel’s link from YouTube. Handles look like @creatorlab.',
    action: 'editChannel',
    actionLabel: 'Edit channel',
  },
  COMMENTS_UNAVAILABLE: {
    icon: 'chat',
    title: 'No comments to analyze',
    body: 'Comments are turned off, or no videos were published in these periods. Try wider date ranges.',
    action: 'editDates',
    actionLabel: 'Change dates',
  },
  QUOTA_EXHAUSTED: {
    icon: 'clock',
    title: 'Daily YouTube quota reached',
    body: 'The app has used today’s YouTube API allowance, so new channels can’t be fetched right now. Analyses that were already run can still be opened.',
    action: null,
  },
  NETWORK: {
    icon: 'offline',
    title: 'Can’t reach the analysis service',
    body: 'Check your internet connection and try again. If the problem continues, the service may be down.',
    action: 'retry',
    actionLabel: 'Try again',
  },
  UNKNOWN: {
    icon: 'alert',
    title: 'Something went wrong',
    body: 'The analysis didn’t finish. Trying again usually helps.',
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
    <section className={`status-panel error error--${error.code}`} role="alert" aria-labelledby="error-title">
      <div className="status-panel__icon status-panel__icon--error">
        <Icon name={copy.icon} size={22} />
      </div>
      <h2 id="error-title" className="status-panel__title">
        {copy.title}
      </h2>
      <p className="status-panel__body">{copy.body}</p>
      {error.code === 'QUOTA_EXHAUSTED' && error.retryAt && (
        <p className="status-panel__meta">
          Quota resets at midnight Pacific time ({formatResetTime(error.retryAt)}).
        </p>
      )}
      <p className="status-panel__detail">
        <span className="visually-hidden">Details: </span>
        {error.message}
      </p>
      {copy.action && (
        <button type="button" className="btn" onClick={handler[copy.action]}>
          {copy.actionLabel}
        </button>
      )}
    </section>
  );
}

