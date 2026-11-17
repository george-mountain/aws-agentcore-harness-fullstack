import Markdown, {defaultUrlTransform, type Components} from 'react-markdown';
import remarkGfm from 'remark-gfm';
import rehypeHighlight from 'rehype-highlight';
import {CodeBlock} from './CodeBlock';
import './markdown.css';

const components: Components = {
  table: ({children}) => (
    <div className="markdown-table" role="region" aria-label="Response table" tabIndex={0}>
      <table>{children}</table>
    </div>
  ),
  pre: CodeBlock,
};

export function MarkdownMessage({content, downloads = {}}: {content: string; downloads?: Record<string, string>}) {
  const capturedRuns = [...new Set(Object.entries(downloads)
    .filter(([path]) => !path.toLowerCase().endsWith('.zip'))
    .map(([, url]) => url.match(/^\/api\/runs\/([0-9a-f-]{36})\/files\/\d+$/)?.[1])
    .filter((id): id is string => Boolean(id)))];
  const renderers: Components = {
    ...components,
    a: ({children, href, title}) => {
      let path = href?.replace(/^sandbox:/, '');
      try { path = path && decodeURIComponent(path.split(/[?#]/, 1)[0]); } catch {}
      const workspaceFile = path?.startsWith('/mnt/');
      const target = workspaceFile ? downloads[path!] : href;
      if (workspaceFile && !target) return <span className="unavailable-file" title="This workspace file was not attached to the response.">{children}<small> (file not attached)</small></span>;
      if (target && /^\/api\/runs\/[0-9a-f-]{36}\/files\/\d+$/.test(target)) return <a href={target} download title={title}>{children}</a>;
      return <a href={target} title={title} target="_blank" rel="noopener noreferrer">{children}</a>;
    },
  };
  return (
    <div className="markdown-body">
      <Markdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]} components={renderers} urlTransform={(url, key) => key === 'href' && url.startsWith('sandbox:/mnt/') ? url : defaultUrlTransform(url)} skipHtml>{content}</Markdown>
      {capturedRuns.map(id => <div className="captured-download" key={id}>
        <a href={`/api/runs/${id}/files.zip`} download>Download captured files (.zip)</a>
        <small>Includes only the source files attached to this response. Dependencies and uncaptured files are excluded.</small>
      </div>)}
    </div>
  );
}
