import { useState } from 'react';

const PANE = 'max-h-[480px] overflow-auto whitespace-pre p-3 font-mono text-xs leading-5 text-slate-800 dark:text-slate-200';

/** Two versions of a text, side by side. */
export function SideBySide({ left, right, labels }: { left: string; right: string; labels: [string, string] }) {
  return (
    <div className="grid divide-slate-200 dark:divide-slate-800 md:grid-cols-2 md:divide-x">
      {[left, right].map((text, i) => (
        <div key={labels[i]} className="min-w-0">
          <p className="px-3 pt-2 text-xs font-medium text-slate-500 dark:text-slate-400">{labels[i]}</p>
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
    <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
      <div className="flex flex-wrap gap-4 border-b border-slate-200 dark:border-slate-800 px-4 py-2 text-xs">
        {views.map((v, i) => (
          <button
            key={v.label}
            type="button"
            aria-pressed={i === index}
            onClick={() => setIndex(i)}
            className={i === index ? 'font-semibold text-blue-700 dark:text-blue-300' : 'text-slate-500 dark:text-slate-400'}
          >
            {v.label}
          </button>
        ))}
      </div>
      <SideBySide left={view.left} right={view.right} labels={view.labels} />
    </div>
  );
}
