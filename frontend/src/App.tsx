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
const Results = lazy(() => import('./results/Results').then((m) => ({ default: m.Results })));

const RENDERING = { status: 'done', progress: 100, step: 'Preparing charts', phase: 'keywords', commentsFound: null } as const;
const DEMO_CHANNELS = [DEMO_SUCCESS_CHANNEL, ...Object.keys(DEMO_ERROR_CHANNELS)];

interface AppProps {
  service: AnalysisService;
  /** `YYYY-MM-DD`; injectable so tests are independent of the real date. */
  today?: string;
}

/** The analysis app (#app): sticky bar, the four steps, then progress, an error or the results. */
export function App({ service, today = localToday() }: AppProps) {
  const flow = useRef<StepFlowHandle>(null);
  const { state, run, reset } = useAnalysis(service, {
    // An unknown channel goes back to step 1 with the message inline, not to an error card.
    onError: (error) => {
      if (error.code === 'INVALID_CHANNEL') flow.current?.reopen(0, error.message);
    },
  });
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
            <Results key={state.result.key} result={state.result} service={service} today={today} />
          </Suspense>
        )}
      </main>

    </>
  );
}
