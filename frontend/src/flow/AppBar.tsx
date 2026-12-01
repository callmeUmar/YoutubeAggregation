import { BrandMark } from '../components/Brand';
import { DemoChip } from '../components/MoodPill';
import '../components/components.css';

/** Sticky top bar: mark, "Aggregator", a demo-data chip in demo mode, and "New analysis". */
export function AppBar({ isDemo, onNewAnalysis }: { isDemo: boolean; onNewAnalysis: () => void }) {
  return (
    <header className="bar">
      <BrandMark />
      <h1 className="bar__name">Aggregator</h1>
      {isDemo && <DemoChip />}
      <button type="button" className="ghost" onClick={onNewAnalysis}>
        New analysis
      </button>
    </header>
  );
}
