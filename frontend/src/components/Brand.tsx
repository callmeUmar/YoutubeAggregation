import './components.css';

/** The rising line from the brand mark (concept: 72×44 viewBox). */
const LINE = '4,36 20,24 32,30 50,10 68,16';

/** Small brand mark for the top bar: red rounded square, white rising line, no tail. */
export function BrandMark() {
  return (
    <span className="logo" aria-hidden="true">
      <svg width="22" height="14" viewBox="0 0 72 44" focusable="false">
        <polyline points={LINE} fill="none" stroke="#fff" strokeWidth="8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

/** The large rising line with its end dot, drawn over the red blob on the landing. */
export function RisingLine({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 72 44" aria-hidden="true" focusable="false">
      <polyline points={LINE} fill="none" stroke="currentColor" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="50" cy="10" r="6" fill="currentColor" />
    </svg>
  );
}
