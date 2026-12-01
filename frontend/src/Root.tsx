import { type ReactNode, useEffect, useState } from 'react';
import type { AnalysisService } from './api/service';
import { App } from './App';
import { CHANNEL_INPUT_ID } from './flow/stepIds';
import { useHashRoute } from './hooks/useHashRoute';
import { usePrefersReducedMotion } from './hooks/usePrefersReducedMotion';
import { Landing } from './landing/Landing';
import './Root.css';

interface RootProps {
  service: AnalysisService;
  /** `YYYY-MM-DD`; injectable so tests are independent of the real date. */
  today?: string;
}

/**
 * Landing (no hash) or the analysis app (`#app`). The intro plays once per
 * page load: not after a reload on `#app`, and not when Back returns to the
 * landing.
 */
export function Root({ service, today }: RootProps) {
  const [route, navigate] = useHashRoute();
  const reducedMotion = usePrefersReducedMotion();
  // Seen once the app has opened: after a reload on #app, or after "Start analyzing".
  const [introDone, setIntroDone] = useState(route === 'app');
  const [animateApp, setAnimateApp] = useState(false);

  if (route === 'landing') {
    return (
      <Landing
        intro={!introDone && !reducedMotion}
        demo={service.source === 'demo'}
        onStart={() => {
          setIntroDone(true);
          setAnimateApp(true);
          navigate('app');
        }}
      />
    );
  }
  return (
    <AppScreen animateIn={animateApp}>
      <App service={service} today={today} />
    </AppScreen>
  );
}

/** Fades the app up after "Start analyzing"; shown at once after a reload on #app. */
function AppScreen({ animateIn, children }: { animateIn: boolean; children: ReactNode }) {
  const [shown, setShown] = useState(!animateIn);

  useEffect(() => {
    if (!animateIn) return;
    window.scrollTo(0, 0);
    document.getElementById(CHANNEL_INPUT_ID)?.focus({ preventScroll: true });
    let second = 0;
    const first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => setShown(true));
    });
    return () => {
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
    };
  }, [animateIn]);

  return <div className={shown ? 'app-screen in' : 'app-screen'}>{children}</div>;
}
