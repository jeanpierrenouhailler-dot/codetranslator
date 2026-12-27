import { Component, type ErrorInfo, type ReactNode, useEffect, useRef, useState } from 'react';
import Editor, { type OnMount } from '@monaco-editor/react';

/** A part of the code to mark: whole lines, or columns of one line (1-based, end column excluded). */
export interface CodeHighlight {
  startLine: number;
  endLine: number;
  startColumn?: number;
  endColumn?: number;
  tone: 'main' | 'related' | 'fragment';
}

type MonacoEditor = Parameters<OnMount>[0];
type MonacoApi = Parameters<OnMount>[1];

interface CodeSurfaceProps {
  value: string;
  onChange?: (next: string) => void;
  language: string;
  isDark: boolean;
  readOnly?: boolean;
  height?: string;
  ariaLabel: string;
  /** Optional marks (Phase UI 2). Without them the editor behaves as before. */
  highlights?: CodeHighlight[];
  /** Called when the person moves the cursor (click or keyboard), with 1-based line and column. */
  onCursor?: (line: number, column: number) => void;
  /** Scrolls to this line when `key` changes. */
  reveal?: { line: number; key: number } | null;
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
  highlights,
  onCursor,
  reveal,
}: CodeSurfaceProps) {
  const [useFallback, setUseFallback] = useState(false);
  const editorRef = useRef<MonacoEditor | null>(null);
  const monacoRef = useRef<MonacoApi | null>(null);
  const decorations = useRef<ReturnType<MonacoEditor['createDecorationsCollection']> | null>(null);
  const cursorRef = useRef(onCursor);
  cursorRef.current = onCursor;
  const fallbackRef = useRef<HTMLTextAreaElement | null>(null);

  const applyHighlights = () => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco) return;
    const marks = (highlights ?? []).map((h) => {
      const inline = h.startColumn !== undefined && h.endColumn !== undefined;
      return {
        range: new monaco.Range(h.startLine, inline ? h.startColumn! : 1, h.endLine, inline ? h.endColumn! : 1),
        options: inline
          ? { inlineClassName: h.tone === 'fragment' ? 'ct-hl-fragment' : h.tone === 'main' ? 'ct-hl-main' : 'ct-hl-related' }
          : {
              isWholeLine: true,
              className: h.tone === 'main' ? 'ct-hl-main' : h.tone === 'related' ? 'ct-hl-related' : 'ct-hl-fragment',
              linesDecorationsClassName: h.tone === 'related' ? 'ct-hl-gutter-related' : 'ct-hl-gutter-main',
            },
      };
    });
    if (!decorations.current) decorations.current = editor.createDecorationsCollection(marks);
    else decorations.current.set(marks);
  };

  useEffect(applyHighlights, [highlights]);

  useEffect(() => {
    if (!reveal) return;
    const editor = editorRef.current;
    if (editor) {
      editor.revealLineInCenterIfOutsideViewport(reveal.line);
    } else if (fallbackRef.current) {
      const lineHeight = 24;
      fallbackRef.current.scrollTop = Math.max(0, (reveal.line - 3) * lineHeight);
    }
  }, [reveal]);

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    editor.onDidChangeCursorPosition((event: { position: { lineNumber: number; column: number }; source: string }) => {
      // Only moves made by the person: a program edit (value change) does not select anything.
      if (event.source === 'mouse' || event.source === 'keyboard') {
        cursorRef.current?.(event.position.lineNumber, event.position.column);
      }
    });
    applyHighlights();
  };

  const fallbackCursor = () => {
    const area = fallbackRef.current;
    if (!area || !cursorRef.current) return;
    const before = area.value.slice(0, area.selectionStart);
    const rows = before.split('\n');
    cursorRef.current(rows.length, rows[rows.length - 1].length + 1);
  };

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
        ref={fallbackRef}
        aria-label={ariaLabel}
        onClick={onCursor ? fallbackCursor : undefined}
        onKeyUp={onCursor ? fallbackCursor : undefined}
        value={value}
        readOnly={readOnly}
        spellCheck={false}
        onChange={(e) => onChange?.(e.target.value)}
        className="w-full flex-1 resize-none bg-surface p-4 font-mono text-xs leading-6 text-ink focus:outline-none"
      />
      <div className="border-t border-line bg-raised px-3 py-1.5 text-[11px] text-muted">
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
          onMount={handleMount}
          loading={
            <div className="flex h-full items-center justify-center text-xs text-muted">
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
            // Once the editor is scrolled to its end, the wheel scrolls the page instead of being trapped.
            scrollbar: { alwaysConsumeMouseWheel: false },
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
