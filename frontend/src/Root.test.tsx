import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createMockAnalysisService } from './mock/mockAnalysisService';
import { Root } from './Root';

function mockReducedMotion(reduce: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: reduce && query.includes('prefers-reduced-motion'),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
}

function setup() {
  const user = userEvent.setup();
  const view = render(<Root service={createMockAnalysisService({ latencyMs: 0 })} today="2026-11-11" />);
  return { user, ...view };
}

// The app bar's wordmark is an h1 "Aggregator" too, so the landing is found by its intro region.
const landingHeading = () => screen.queryByRole('region', { name: 'Intro' });
const channelInput = () => screen.queryByRole('textbox', { name: 'Channel' });

beforeEach(() => {
  window.history.replaceState(null, '', '/');
  mockReducedMotion(false);
});
afterEach(() => vi.unstubAllGlobals());

describe('hash routing', () => {
  it('shows the landing when there is no hash', () => {
    setup();
    expect(landingHeading()).toBeInTheDocument();
    expect(screen.getByText('Comment insights for YouTube channels')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: "Read a whole channel's comments in a minute" })).toBeInTheDocument();
    for (const title of ['Pick a channel', 'Choose two periods', 'See what changed']) {
      expect(screen.getByRole('heading', { level: 3, name: title })).toBeInTheDocument();
    }
    expect(screen.getByText('Only public comments are used')).toBeInTheDocument();
    expect(channelInput()).not.toBeInTheDocument();
  });

  it('"Start analyzing" fades the landing out, then opens #app with the channel field focused', async () => {
    const { user } = setup();
    await user.click(screen.getByRole('button', { name: 'Start analyzing' }));

    expect(document.querySelector('.landing')).toHaveClass('leaving');
    expect(window.location.hash).toBe('');
    await waitFor(() => expect(window.location.hash).toBe('#app'));
    expect(landingHeading()).not.toBeInTheDocument();
    expect(channelInput()).toHaveFocus();
  });

  it('a reload on #app skips the landing and its intro', () => {
    window.history.replaceState(null, '', '/#app');
    setup();
    expect(landingHeading()).not.toBeInTheDocument();
    expect(channelInput()).toBeInTheDocument();
    expect(document.querySelector('.app-screen')).toHaveClass('in');
  });

  it('Back returns to the landing, without replaying the intro', async () => {
    const { user, container } = setup();
    expect(container.querySelectorAll('.drop')).toHaveLength(7);
    await user.click(screen.getByRole('button', { name: 'Start analyzing' }));
    await waitFor(() => expect(channelInput()).toBeInTheDocument());

    await act(async () => {
      window.history.back();
      await new Promise((resolve) => window.addEventListener('popstate', resolve, { once: true }));
    });

    expect(landingHeading()).toBeInTheDocument();
    expect(container.querySelector('.hero')).toHaveClass('hero--still');
    expect(container.querySelectorAll('.drop')).toHaveLength(0);
  });

  it('the scroll cue scrolls to the how-it-works section', async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const { user } = setup();
    await user.click(screen.getByRole('button', { name: 'Scroll down' }));
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth' });
    expect(scrollIntoView.mock.contexts[0]).toBe(document.getElementById('how'));
  });
});

describe('reduced motion', () => {
  it('shows the landing at once: no melt, no drips, no flash', () => {
    mockReducedMotion(true);
    const { container } = setup();
    const hero = container.querySelector('.hero');
    expect(hero).toHaveClass('hero--still');
    expect(container.querySelectorAll('.drop')).toHaveLength(0);
    expect(landingHeading()).toBeInTheDocument();
  });

  it('opens the app immediately and jumps instead of smooth-scrolling', async () => {
    mockReducedMotion(true);
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const { user } = setup();

    await user.click(screen.getByRole('button', { name: 'Scroll down' }));
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'auto' });

    await user.click(screen.getByRole('button', { name: 'Start analyzing' }));
    await waitFor(() => expect(channelInput()).toBeInTheDocument(), { timeout: 100 });
  });
});

describe('scroll cue focus', () => {
  it('stays out of the tab order until it fades in during the intro', () => {
    setup();
    const cue = screen.getByRole('button', { name: 'Scroll down' });
    expect(cue).toHaveAttribute('tabindex', '-1');

    fireEvent.animationStart(cue.querySelector('svg')!, { animationName: 'bob' }); // the arrow's own animation doesn't count
    expect(cue).toHaveAttribute('tabindex', '-1');
    fireEvent.animationStart(cue, { animationName: 'fade' });
    expect(cue).not.toHaveAttribute('tabindex');
  });

  it('is focusable at once on a still landing (reduced motion)', () => {
    mockReducedMotion(true);
    setup();
    expect(screen.getByRole('button', { name: 'Scroll down' })).not.toHaveAttribute('tabindex');
  });
});

describe('demo fine print', () => {
  it('on sample data, says so and links to the Docker quick start', () => {
    mockReducedMotion(true);
    setup();
    const link = screen.getByRole('link', { name: 'Run it locally with Docker' });
    expect(link.closest('p')).toHaveTextContent(
      'This demo uses sample data. Run it locally with Docker to analyze a real channel.',
    );
    expect(link).toHaveAttribute('href', 'https://github.com/callmeUmar/YoutubeAggregation#quick-start-docker');
  });

  it('is absent when the app talks to the real backend', () => {
    mockReducedMotion(true);
    const backend = { ...createMockAnalysisService({ latencyMs: 0 }), source: 'youtube' as const };
    render(<Root service={backend} today="2026-11-11" />);
    expect(screen.getByRole('region', { name: 'Intro' })).toBeInTheDocument();
    expect(screen.queryByText(/This demo uses sample data/)).not.toBeInTheDocument();
  });
});
