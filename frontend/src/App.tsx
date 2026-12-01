import { Suspense, lazy, useRef } from 'react';
import type { AnalysisService } from './api/service';
import { ErrorState } from './dashboard/StatusViews';
import { Analyzing } from './flow/Analyzing';
import { AppBar } from './flow/AppBar';
import { StepFlow, type StepFlowHandle } from './flow/StepFlow';
import { useAnalysis } from './hooks/useAnalysis';
import { localToday } from './lib/dates';
import { DEMO_ERROR_CHANNELS, DEMO_SUCCESS_CHANNEL } from './mock/mockAnalysisService';
import './App.css';

// Charts (Recharts) are only needed once a result exists; keep them out of the first load.
const Dashboard = lazy(() => import('./dashboard/Dashboard').then((m) => ({ default: m.Dashboard })));

const RENDERING = { status: 'done', progress: 100, step: 'Preparing charts', phase: 'keywords', commentsFound: null } as const;
const DEMO_CHANNELS = [DEMO_SUCCESS_CHANNEL, ...Object.keys(DEMO_ERROR_CHANNELS)];

interface AppProps {
  service: AnalysisService;
  /** `YYYY-MM-DD`; injectable so tests are independent of the real date. */
  today?: string;
}

/** The analysis app (#app): sticky bar, the four steps, then progress, an error or the results. */
export function App({ service, today = localToday() }: AppProps) {
  const { state, run, reset } = useAnalysis(service);
  const flow = useRef<StepFlowHandle>(null);
  const isDemo = service.source === 'demo';

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <AppBar
        isDemo={isDemo}
        onNewAnalysis={() => {
          reset();
          flow.current?.reset();
        }}
      />

      <main id="main" className="app-main" tabIndex={-1}>
        <StepFlow
          ref={flow}
          service={service}
          today={today}
          demoChannels={isDemo ? DEMO_CHANNELS : undefined}
          onAnalyze={run}
          onReopen={reset}
        />

        {state.status === 'loading' && <Analyzing progress={state.progress} />}
        {state.status === 'error' && (
          <div className="col">
            <ErrorState
              error={state.error}
              onRetry={() => run(state.request)}
              onEditChannel={() => flow.current?.reopen(0, state.error.message)}
              onEditDates={() => flow.current?.reopen(1)}
            />
          </div>
        )}
        {state.status === 'success' && (
          <Suspense fallback={<Analyzing progress={RENDERING} />}>
            <div className="container results">
              <Dashboard key={state.result.key} result={state.result} service={service} />
            </div>
          </Suspense>
        )}
      </main>

      {/* TRANSITIONAL: moves into the results footnote in step 5. */}
      <footer className="container app-footer">
        <p>
          No generative AI: every figure is a count of comments labeled Loved it, Meh or Not a fan.
          {isDemo && ' Currently showing demo data only.'}
        </p>
      </footer>
    </>
  );
}
