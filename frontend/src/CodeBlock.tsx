import {useEffect, useRef, useState, type ComponentProps} from 'react';
import {Check, ChevronDown, ChevronUp, Code2, Copy, WrapText} from 'lucide-react';
import type {ExtraProps} from 'react-markdown';

const languageNames: Record<string, string> = {
  python: 'Python', py: 'Python', javascript: 'JavaScript', js: 'JavaScript',
  typescript: 'TypeScript', ts: 'TypeScript', jsx: 'JSX', tsx: 'TSX',
  json: 'JSON', html: 'HTML', xml: 'XML', css: 'CSS', sql: 'SQL',
  bash: 'Bash', sh: 'Shell', shell: 'Shell', shellscript: 'Shell',
  yaml: 'YAML', yml: 'YAML', markdown: 'Markdown', md: 'Markdown',
  text: 'Plain text', txt: 'Plain text', plaintext: 'Plain text',
  hcl: 'Terraform', terraform: 'Terraform', dockerfile: 'Dockerfile',
  go: 'Go', rust: 'Rust', java: 'Java', cpp: 'C++', c: 'C', csharp: 'C#',
};

export function CodeBlock({children, node}: ComponentProps<'pre'> & ExtraProps) {
  const preRef = useRef<HTMLPreElement>(null);
  const resetTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [copyStatus, setCopyStatus] = useState<'idle' | 'copied' | 'error'>('idle');
  const [wrap, setWrap] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [overflowing, setOverflowing] = useState(false);
  const code = node?.children.find(child => child.type === 'element' && child.tagName === 'code');
  const classes = code?.type === 'element' ? String(code.properties.className ?? '').split(/[ ,]+/) : [];
  const language = classes.find(name => name.startsWith('language-'))?.slice(9) || 'text';
  const languageLabel = languageNames[language.toLowerCase()] ?? language;

  useEffect(() => {
    const pre = preRef.current;
    if (!pre || expanded) return;
    const measure = () => setOverflowing(pre.scrollHeight > pre.clientHeight + 1);
    const observer = new ResizeObserver(measure);
    observer.observe(pre);
    if (pre.firstElementChild) observer.observe(pre.firstElementChild);
    measure();
    return () => observer.disconnect();
  }, [children, wrap, expanded]);

  useEffect(() => () => {
    if (resetTimer.current) clearTimeout(resetTimer.current);
  }, []);

  async function copyCode() {
    if (!preRef.current) return;
    if (resetTimer.current) clearTimeout(resetTimer.current);
    try {
      await navigator.clipboard.writeText(preRef.current.textContent ?? '');
      setCopyStatus('copied');
    } catch {
      setCopyStatus('error');
    }
    resetTimer.current = setTimeout(() => setCopyStatus('idle'), 2500);
  }

  return (
    <div className="code-block" data-wrap={wrap} data-expanded={expanded}>
      <div className="code-block-toolbar">
        <span className="code-block-language"><Code2 size={16} aria-hidden="true" />{languageLabel}</span>
        <div className="code-block-actions">
        <button type="button" className="code-block-wrap" onClick={() => setWrap(value => !value)} aria-label="Wrap code lines" aria-pressed={wrap} title="Wrap code lines"><WrapText size={16} aria-hidden="true" /></button>
        <button type="button" className="code-block-copy" onClick={copyCode} aria-label={copyStatus === 'error' ? 'Copy failed. Try copying code again' : 'Copy code'}>
          {copyStatus === 'copied' ? <Check size={14} strokeWidth={1.5} aria-hidden="true" /> : <Copy size={14} strokeWidth={1.5} aria-hidden="true" />}
          <span role="status">{copyStatus === 'copied' ? 'Copied' : copyStatus === 'error' ? 'Copy failed' : 'Copy code'}</span>
        </button>
        </div>
      </div>
      <pre ref={preRef} tabIndex={0} aria-label={`${language} code`}>{children}</pre>
      {overflowing && <button type="button" className="code-block-expand" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>{expanded ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}{expanded ? 'Show less' : 'Show full code'}</button>}
    </div>
  );
}
