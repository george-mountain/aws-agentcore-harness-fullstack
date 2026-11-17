import {FileText, X} from 'lucide-react';

export type Attachment = {id: string; name: string; media_type: string; size: number; url: string; preview_url: string | null};
export const fileAccept = '.png,.jpg,.jpeg,.gif,.webp,.pdf,.txt,.md,.csv,.json,.py,.js,.jsx,.ts,.tsx,.html,.css,.xml,.yaml,.yml,.toml,.sql,.sh,.tf,.log,.rst,.ini';

export function validateFiles(files: Pick<File, 'name' | 'size'>[], existing: number): string | null {
  if (files.length + existing > 4) return 'Attach up to 4 files per message.';
  for (const file of files) {
    const extension = '.' + file.name.split('.').pop()?.toLowerCase();
    if (!fileAccept.split(',').includes(extension)) return `${file.name}: choose an image, PDF, text or code file. Archives and office documents are not supported yet.`;
    if (!file.size || file.size > 3 * 1024 * 1024) return `${file.name}: files must be nonempty and no larger than 3 MB.`;
    if (!['.png', '.jpg', '.jpeg', '.gif', '.webp', '.pdf'].includes(extension) && file.size > 100 * 1024) return `${file.name}: text and code files must be no larger than 100 KB.`;
  }
  return null;
}

export function Attachments({files, onRemove, disabled = false}: {files: Attachment[]; onRemove?: (file: Attachment) => void; disabled?: boolean}) {
  if (!files.length) return null;
  return <ul className="attachments" aria-label={onRemove ? 'Attached files ready to send' : 'Message attachments'}>{files.map(file => <li className="attachment" key={file.id}>
    <a href={file.url} download={file.name} title={`Download ${file.name}`}>
      {file.preview_url ? <img src={file.preview_url} alt={`Preview of ${file.name}`}/> : <span className="attachment-icon"><FileText/></span>}
      <span className="attachment-info"><strong>{file.name}</strong><small>{file.media_type.startsWith('image/') ? 'Image' : file.media_type === 'application/pdf' ? 'PDF' : 'Text'} · {Math.max(1, Math.round(file.size / 1024))} KB</small></span>
    </a>
    {onRemove && <button type="button" aria-label={`Remove ${file.name}`} disabled={disabled} onClick={() => onRemove(file)}><X size={16}/></button>}
  </li>)}</ul>;
}
