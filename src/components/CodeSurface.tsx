import { Component, type ErrorInfo, type ReactNode, useEffect, useState } from 'react';
import Editor from '@monaco-editor/react';

interface CodeSurfaceProps {
  value: string;
  onChange?: (next: string) => void;
  language: string;
  isDark: boolean;
  readOnly?: boolean;
  height?: string;
  ariaLabel: string;
}

class MonacoErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { hasError: boolean }
> {
  constructor(props: { fallback: ReactNode; children: ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Graceful fallback handled by state
  }

  render(): ReactNode {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}

export function CodeSurface({
  value,
  onChange,
  language,
  isDark,
  readOnly = false,
  height = '380px',
  ariaLabel,
}: CodeSurfaceProps) {
  const [useFallback, setUseFallback] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      // Check if Monaco mounted into DOM; if blocked offline, provide local textarea
      const monacoNodes = document.querySelectorAll('.monaco-editor');
      if (monacoNodes.length === 0) {
        setUseFallback(true);
      }
    }, 3500);
    return () => window.clearTimeout(timer);
  }, []);

  const fallbackTextarea = (
    <div className="flex flex-col" style={{ height }}>
      <textarea
        aria-label={ariaLabel}
        value={value}
        readOnly={readOnly}
        spellCheck={false}
        onChange={(e) => onChange?.(e.target.value)}
        className="w-full flex-1 resize-none bg-white dark:bg-slate-950 p-4 font-mono text-xs leading-6 text-slate-800 dark:text-slate-100 focus:outline-none"
      />
      <div className="border-t border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 px-3 py-1.5 text-[11px] text-slate-500 dark:text-slate-400">
        Éditeur local de secours actif (Monaco indisponible hors-ligne ou en attente de chargement).
      </div>
    </div>
  );

  if (useFallback) {
    return fallbackTextarea;
  }

  return (
    <MonacoErrorBoundary fallback={fallbackTextarea}>
      <div style={{ height }} className="w-full overflow-hidden">
        <Editor
          height={height}
          language={language}
          theme={isDark ? 'vs-dark' : 'vs'}
          value={value}
          onChange={(val) => onChange?.(val ?? '')}
          loading={
            <div className="flex h-full items-center justify-center text-xs text-slate-500 dark:text-slate-400">
              Initialisation de Monaco Editor...
            </div>
          }
          options={{
            readOnly,
            minimap: { enabled: false },
            fontSize: 13,
            fontFamily: 'IBM Plex Mono, ui-monospace, monospace',
            lineNumbers: 'on',
            scrollBeyondLastLine: false,
            automaticLayout: true,
            tabSize: 2,
            wordWrap: 'on',
            padding: { top: 12, bottom: 12 },
          }}
        />
      </div>
    </MonacoErrorBoundary>
  );
}
