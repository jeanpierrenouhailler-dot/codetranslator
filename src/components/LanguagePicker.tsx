import { Check } from 'lucide-react';
import { languageColor, languageName } from '../lib/languages';

export interface PickerOption {
  id: string;
  available: boolean;
  /** Why it cannot be chosen; shown as a tooltip, and summed up under the picker. */
  reason?: string;
  extensions?: string[];
}

/**
 * A visual choice of language: name, colour and extension. An unavailable language stays visible
 * (struck through, "indisponible") so that people see what exists and what does not, and why.
 */
export function LanguagePicker({
  label,
  options,
  value,
  onChange,
  note,
}: {
  label: string;
  options: PickerOption[];
  value: string;
  onChange: (id: string) => void;
  note?: string;
}) {
  return (
    <fieldset className="min-w-0 space-y-2">
      <legend className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{label}</legend>
      <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1.5">
        {options.map((o) => {
          const checked = o.id === value;
          return (
            <button
              key={o.id}
              type="button"
              role="radio"
              aria-checked={checked}
              disabled={!o.available}
              title={o.available ? `${languageName(o.id)}${o.extensions?.length ? ` (${o.extensions.join(', ')})` : ''}` : o.reason}
              onClick={() => onChange(o.id)}
              data-demo-id={`langue-${label.toLowerCase()}-${o.id}`}
              className={`group relative inline-flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-left text-sm transition-colors ${
                checked
                  ? 'border-transparent bg-surface font-semibold text-ink shadow-sm ring-2 ring-indigo-500'
                  : o.available
                    ? 'border-line bg-surface text-ink hover:border-indigo-400'
                    : 'cursor-not-allowed border-dashed border-line bg-transparent text-muted'
              }`}
            >
              <span
                aria-hidden="true"
                className="h-2.5 w-2.5 shrink-0 rounded-full"
                style={{ background: o.available ? languageColor(o.id) : 'transparent', border: `2px solid ${languageColor(o.id)}` }}
              />
              <span className={o.available ? '' : 'line-through decoration-1'}>{languageName(o.id)}</span>
              {o.extensions?.[0] && <span className="font-mono text-[10px] text-muted">{o.extensions[0]}</span>}
              {checked && <Check className="h-3.5 w-3.5 text-accent" aria-hidden="true" />}
              {!o.available && <span className="sr-only">, indisponible : {o.reason}</span>}
            </button>
          );
        })}
      </div>
      {note && <p className="text-xs leading-relaxed text-muted">{note}</p>}
    </fieldset>
  );
}
