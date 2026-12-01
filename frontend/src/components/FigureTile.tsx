import type { ReactNode } from 'react';
import './components.css';

/** How a change reads: by its meaning (fewer complaints = good), never by its sign. */
export type Tone = 'good' | 'bad' | 'flat';

const TONE_CLASS: Record<Tone, string> = { good: 'up', bad: 'down', flat: 'flat' };

interface FigureTileProps {
  label: string;
  value: ReactNode;
  /** The line under the number, e.g. "+9.5 pts from 51.5%". */
  detail?: ReactNode;
  tone?: Tone;
}

export function FigureTile({ label, value, detail, tone = 'flat' }: FigureTileProps) {
  return (
    <div className="fg">
      <span>{label}</span>
      <b>{value}</b>
      {detail && <em className={TONE_CLASS[tone]}>{detail}</em>}
    </div>
  );
}
