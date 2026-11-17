import {renderToStaticMarkup} from 'react-dom/server';
import {describe, expect, it} from 'vitest';
import {MarkdownMessage} from './MarkdownMessage';

describe('assistant Markdown', () => {
  it('offers one captured-source ZIP per run, including for existing responses', () => {
    const run = '12345678-1234-1234-1234-123456789abc';
    const html = renderToStaticMarkup(<MarkdownMessage content="Saved files" downloads={{
      '/mnt/session/app/main.py': `/api/runs/${run}/files/9`,
      '/mnt/session/app/requirements.txt': `/api/runs/${run}/files/10`,
    }} />);
    expect(html.match(/Download captured files/g)).toHaveLength(1);
    expect(html).toContain(`href="/api/runs/${run}/files.zip" download=""`);
    expect(html).toContain('Dependencies and uncaptured files are excluded');
  });

  it('maps captured workspace files to authenticated downloads, including sandbox links', () => {
    const url = '/api/runs/12345678-1234-1234-1234-123456789abc/files/9';
    const html = renderToStaticMarkup(<MarkdownMessage content={'[Download](/mnt/session/project.zip)\n\n[Archive](sandbox:/mnt/session/project.zip)'} downloads={{'/mnt/session/project.zip': url}} />);
    expect(html.match(new RegExp('href="' + url + '"', 'g'))).toHaveLength(2);
    expect(html).toContain('download=""');
    expect(html).not.toContain('target="_blank"');
    expect(html).not.toContain('href="/mnt/');
  });

  it('does not turn uncaptured workspace files into broken browser routes', () => {
    const html = renderToStaticMarkup(<MarkdownMessage content={'[Missing](/mnt/session/missing.zip)\n\n[Sandbox](sandbox:/mnt/data/missing.zip)'} />);
    expect(html).not.toContain('<a ');
    expect(html).toContain('file not attached');
    expect(html).toContain('Missing');
    expect(html).toContain('Sandbox');
  });

  it('formats the order response with paragraphs, emphasis, and list items', () => {
    const html = renderToStaticMarkup(<MarkdownMessage content={'*Retrieving order status*\n\nHere is your order:\n\n- **Order ID:** TS-1001\n- **Order Status:** Shipped'} />);
    expect(html).toContain('<em>Retrieving order status</em>');
    expect(html).toContain('<p>Here is your order:</p>');
    expect(html).toContain('<li><strong>Order ID:</strong> TS-1001</li>');
    expect(html).not.toContain('**Order');
  });

  it('renders tables, fenced code, headings, and safe links', () => {
    const html = renderToStaticMarkup(<MarkdownMessage content={'## Details\n\n| Order | Status |\n| --- | --- |\n| TS-1001 | Shipped |\n\n```json\n{"status":"shipped"}\n```\n\n[Help](https://example.com)'} />);
    expect(html).toContain('<h2>Details</h2>');
    expect(html).toContain('<th>Order</th>');
    expect(html).toContain('<td>Shipped</td>');
    expect(html).toContain('aria-label="json code"');
    expect(html).toContain('class="hljs language-json"');
    expect(html).toContain('class="hljs-attr"');
    expect(html).toContain('aria-label="Copy code"');
    expect(html).toContain('href="https://example.com"');
    expect(html).toContain('rel="noopener noreferrer"');
  });

  it('handles an incomplete code fence during streaming and its completed form', () => {
    const partial = '```json\n{"status":';
    const streaming = renderToStaticMarkup(<MarkdownMessage content={partial} />);
    const complete = renderToStaticMarkup(<MarkdownMessage content={partial + '"shipped"}\n```'} />);
    expect(streaming).toContain('class="hljs language-json"');
    expect(complete).toContain('class="hljs language-json"');
    expect(complete).toContain('shipped');
    expect(complete).not.toContain('```');
  });

  it('highlights Python while leaving inline code and untagged project trees intact', () => {
    const html = renderToStaticMarkup(<MarkdownMessage content={'Use `main.py`.\n\n```python\ndef echo(text):\n    return text\n```\n\n```\nproject/\n    main.py\n```'} />);
    expect(html).toContain('<code>main.py</code>');
    expect(html).toContain('<span class="hljs-keyword">def</span>');
    expect(html).toContain('    <span class="hljs-keyword">return</span> text');
    expect(html).toContain('<code>project/\n    main.py\n</code>');
    expect(html).toContain('aria-label="text code"');
  });

  it('falls back to readable code for unknown languages and escapes HTML inside code fences', () => {
    const html = renderToStaticMarkup(<MarkdownMessage content={'```unknown-language\n  <script>alert(1)</script>\n```\n\n```html\n<script>alert(1)</script>\n```'} />);
    expect(html).toContain('  &lt;script&gt;alert(1)&lt;/script&gt;');
    expect(html).toContain('aria-label="unknown-language code"');
    expect(html).not.toContain('<script>');
  });

  it('does not execute raw HTML or JavaScript links from model output', () => {
    const html = renderToStaticMarkup(<MarkdownMessage content={'<script>alert(1)</script>\n\n<img src="x" onerror="alert(1)">\n\n[Click](javascript:alert%281%29)'} />);
    expect(html).not.toContain('<script');
    expect(html).not.toContain('<img');
    expect(html).not.toContain('onerror');
    expect(html).not.toContain('javascript:');
  });
});
