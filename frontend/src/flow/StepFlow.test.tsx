import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createMockAnalysisService } from '../mock/mockAnalysisService';
import { StepFlow } from './StepFlow';

beforeEach(() => vi.useFakeTimers({ now: new Date('2026-11-11T18:00:00Z') }));
afterEach(() => vi.useRealTimers());

describe('step focus', () => {
  it('drops a pending step focus when the analysis starts, so it never pulls focus from the results', async () => {
    const results = document.body.appendChild(document.createElement('button')); // stands in for the results heading
    const onAnalyze = vi.fn(() => results.focus());
    render(
      <StepFlow
        service={createMockAnalysisService({ latencyMs: 0 })}
        today="2026-11-11"
        onAnalyze={onAnalyze}
        onReopen={() => {}}
      />,
    );
    const submit = (label: string) => fireEvent.submit(within(screen.getByRole('region', { name: label })).getByRole('button', { name: /Next|Analyze/ }));

    fireEvent.change(screen.getByRole('textbox', { name: 'Channel' }), { target: { value: '@creatorlab' } });
    submit('Channel');
    submit('Period A');
    submit('Period B'); // schedules the Videos step's focus, 350 ms from now
    await act(() => vi.advanceTimersByTimeAsync(10)); // the video list arrives
    submit('Videos');
    expect(onAnalyze).toHaveBeenCalledOnce();
    expect(results).toHaveFocus();

    await act(() => vi.advanceTimersByTimeAsync(400)); // past the pending step focus
    expect(results).toHaveFocus();
    results.remove();
  });
});
