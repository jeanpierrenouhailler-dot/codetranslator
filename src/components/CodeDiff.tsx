import { useState } from 'react';

const PANE = 'max-h-[480px] overflow-auto whitespace-pre p-3 font-mono text-xs leading-5 text-ink';

/** Two versions of a text, side by side. */
export function SideBySide({ left, right, labels }: { left: string; right: string; labels: [string, string] }) {
  return (
    <div className="grid divide-line md:grid-cols-2 md:divide-x">
      {[left, right].map((text, i) => (
        <div key={labels[i]} className="min-w-0">
          <p className="px-3 pt-2 text-xs font-medium text-muted">{labels[i]}</p>
          <pre tabIndex={0} aria-label={labels[i]} className={PANE}>{text}</pre>
        </div>
      ))}
    </div>
  );
}

export function Views({ views }: { views: Array<{ label: string; left: string; right: string; labels: [string, string] }> }) {
  const [index, setIndex] = useState(0);
  const view = views[Math.min(index, views.length - 1)];
  return (
    <div className="rounded-xl border border-line bg-surface">
      <div className="flex flex-wrap gap-4 border-b border-line px-4 py-2 text-xs">
        {views.map((v, i) => (
          <button
            key={v.label}
            type="button"
            aria-pressed={i === index}
            onClick={() => setIndex(i)}
            className={i === index ? 'font-semibold text-indigo-700 dark:text-indigo-300' : 'text-muted'}
          >
            {v.label}
          </button>
        ))}
      </div>
      <SideBySide left={view.left} right={view.right} labels={view.labels} />
    </div>
  );
}
