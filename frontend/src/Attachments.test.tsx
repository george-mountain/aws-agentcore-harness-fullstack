import {renderToStaticMarkup} from 'react-dom/server';
import {describe, expect, it} from 'vitest';
import {Attachments, validateFiles} from './Attachments';

describe('attachments', () => {
  it('validates file types, counts, empty files and separate text limits', () => {
    expect(validateFiles([{name: 'photo.PNG', size: 3000}], 3)).toBeNull();
    expect(validateFiles([{name: 'photo.png', size: 1}], 4)).toContain('4 files');
    expect(validateFiles([{name: 'photo.png', size: 4 * 1024 * 1024}], 0)).toContain('3 MB');
    expect(validateFiles([{name: 'source.py', size: 102401}], 0)).toContain('100 KB');
    expect(validateFiles([{name: 'attack.svg', size: 100}], 0)).toContain('choose an image');
    expect(validateFiles([{name: 'empty.txt', size: 0}], 0)).toContain('nonempty');
  });
  it('renders authenticated previews and original downloads with accessible removal', () => {
    const html = renderToStaticMarkup(<Attachments files={[{id: 'a', name: '<report>.png', media_type: 'image/png', size: 1024, url: '/api/attachments/a', preview_url: '/api/attachments/a?preview=true'}]} onRemove={() => {}}/>);
    expect(html).toContain('src="/api/attachments/a?preview=true"');
    expect(html).toContain('href="/api/attachments/a"');
    expect(html).toContain('aria-label="Remove &lt;report&gt;.png"');
    expect(html).not.toContain('<report>');
  });
});
