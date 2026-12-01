import { useCallback, useSyncExternalStore } from 'react';

/**
 * Two screens, no router library: no hash = the landing, `#app` = the analysis
 * app. A reload on `#app` opens the app directly; Back returns to the landing.
 */
export type Route = 'landing' | 'app';

export const APP_HASH = '#app';

const listeners = new Set<() => void>();

function routeOf(hash: string): Route {
  return hash === APP_HASH ? 'app' : 'landing';
}

function subscribe(callback: () => void) {
  listeners.add(callback);
  window.addEventListener('popstate', callback);
  window.addEventListener('hashchange', callback);
  return () => {
    listeners.delete(callback);
    window.removeEventListener('popstate', callback);
    window.removeEventListener('hashchange', callback);
  };
}

export function useHashRoute(): [Route, (next: Route) => void] {
  const route = useSyncExternalStore(subscribe, () => routeOf(window.location.hash), () => 'landing' as const);
  const navigate = useCallback((next: Route) => {
    if (routeOf(window.location.hash) === next) return;
    // pushState, so the browser's Back button returns to the previous screen.
    const url = next === 'app' ? APP_HASH : window.location.pathname + window.location.search;
    window.history.pushState(null, '', url);
    listeners.forEach((listener) => listener());
  }, []);
  return [route, navigate];
}
