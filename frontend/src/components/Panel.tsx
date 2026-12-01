import { type ReactNode, useId } from 'react';
import './components.css';

interface PanelProps {
  title: string;
  description?: ReactNode;
  /** Controls beside the title (e.g. a legend). */
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Rendered next to the title, e.g. a demo-data chip. */
  badge?: ReactNode;
}

/** A titled results section (`.panel`). The title labels the region for assistive tech. */
export function Panel({ title, description, actions, children, className, badge }: PanelProps) {
  const titleId = useId();
  return (
    <section className={['panel', className].filter(Boolean).join(' ')} aria-labelledby={titleId}>
      <div className="panel__head">
        <div>
          <h3 id={titleId}>
            {title}
            {badge}
          </h3>
          {description && <p className="sub">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}
