// Roboto, self-hosted (no font CDN). Weights used by the design: 400, 500, 700, 900.
import '@fontsource/roboto/400.css';
import '@fontsource/roboto/500.css';
import '@fontsource/roboto/700.css';
import '@fontsource/roboto/900.css';
// Global styles first, so component styles can override them.
import './styles/tokens.css';
import './styles/base.css';
import { type ReactNode, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createAnalysisService } from './api';
import { Root } from './Root';

const root = document.getElementById('root');
if (!root) throw new Error('Missing #root element');

const render = (node: ReactNode) => createRoot(root).render(<StrictMode>{node}</StrictMode>);

if (import.meta.env.DEV && window.location.hash === '#design-system') {
  // Dev-only page with every shared piece; the production build drops this branch.
  void import('./dev/DesignSystem').then(({ DesignSystem }) => render(<DesignSystem />));
} else {
  render(<Root service={createAnalysisService()} />);
}
