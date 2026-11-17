import {useEffect, useId, useRef, useState, type FormEvent} from 'react';
import type {Conversation} from './ConversationItem';

export function ConversationDialog({kind, conversation, onConfirm, onDismiss}: {
  kind: 'rename' | 'delete';
  conversation: Conversation;
  onConfirm: (title: string) => Promise<void>;
  onDismiss: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const [title, setTitle] = useState(conversation.title);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const deleting = kind === 'delete';

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    input.current?.select();
    return () => element?.close();
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || (!deleting && !title.trim())) return;
    setPending(true); setError('');
    try {await onConfirm(title.trim()); onDismiss();}
    catch (failure) {setError((failure as Error).message); setPending(false);}
  }

  return <dialog className="conversation-dialog" ref={dialog} aria-labelledby={`${id}-title`} aria-describedby={deleting ? `${id}-description` : undefined} onCancel={event => {event.preventDefault(); if (!pending) onDismiss();}} onClick={event => {if (event.target === event.currentTarget && !pending) onDismiss();}}>
    <form onSubmit={submit}>
      <h2 id={`${id}-title`}>{deleting ? 'Delete conversation?' : 'Rename conversation'}</h2>
      {deleting ? <p id={`${id}-description`}>This permanently deletes <strong>{conversation.title}</strong> and its saved messages and downloads from this app. This cannot be undone.</p> : <label htmlFor={`${id}-input`}>Conversation name<input id={`${id}-input`} ref={input} value={title} onChange={event => setTitle(event.target.value)} maxLength={120} required autoFocus disabled={pending} /></label>}
      {error && <p className="dialog-error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <button type="button" className="dialog-cancel" onClick={onDismiss} disabled={pending} autoFocus={deleting}>Cancel</button>
        <button type="submit" className={deleting ? 'dialog-delete' : 'dialog-save'} disabled={pending || (!deleting && !title.trim())}>{pending ? 'Saving…' : deleting ? 'Delete' : 'Save'}</button>
      </div>
    </form>
  </dialog>;
}
