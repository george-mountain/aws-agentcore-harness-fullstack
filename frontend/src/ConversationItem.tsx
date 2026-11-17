import {useEffect, useId, useRef, useState, type KeyboardEvent} from 'react';
import {Archive, ArchiveRestore, MessageSquare, MoreHorizontal, Pencil, Pin, PinOff, Trash2} from 'lucide-react';

export type Conversation = {id: string; title: string; updated_at: number; pinned: boolean; archived: boolean};
export type ConversationAction = 'rename' | 'pin' | 'archive' | 'delete';

export function ConversationItem({conversation, selected, pending, onOpen, onAction}: {
  conversation: Conversation;
  selected: boolean;
  pending: boolean;
  onOpen: () => void;
  onAction: (action: ConversationAction) => void;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const dismiss = (event: Event) => {
      if (!(event.target instanceof Node) || !menu.current?.contains(event.target)) menu.current?.hidePopover();
    };
    window.addEventListener('resize', dismiss);
    window.addEventListener('scroll', dismiss, true);
    return () => {
      window.removeEventListener('resize', dismiss);
      window.removeEventListener('scroll', dismiss, true);
    };
  }, [open]);

  function toggleMenu() {
    const element = menu.current;
    const button = trigger.current;
    if (!element || !button) return;
    if (element.matches(':popover-open')) {element.hidePopover(); return;}
    element.showPopover();
    const rect = button.getBoundingClientRect();
    element.style.left = `${Math.max(12, Math.min(rect.right - element.offsetWidth, window.innerWidth - element.offsetWidth - 12))}px`;
    element.style.top = `${Math.max(12, Math.min(rect.bottom + 4, window.innerHeight - element.offsetHeight - 12))}px`;
    element.querySelector<HTMLButtonElement>('button')?.focus();
  }

  function navigateMenu(event: KeyboardEvent<HTMLDivElement>) {
    const buttons = Array.from(menu.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? []);
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    let next: number;
    if (event.key === 'ArrowDown') next = (index + 1) % buttons.length;
    else if (event.key === 'ArrowUp') next = (index - 1 + buttons.length) % buttons.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = buttons.length - 1;
    else if (event.key === 'Escape') {
      event.preventDefault(); menu.current?.hidePopover(); trigger.current?.focus(); return;
    } else if (event.key === 'Tab') {menu.current?.hidePopover(); return;}
    else return;
    event.preventDefault();
    buttons[next]?.focus();
  }

  function choose(action: ConversationAction) {
    menu.current?.hidePopover();
    trigger.current?.focus();
    onAction(action);
  }

  return (
    <div className={`conversation-row ${selected ? 'selected' : ''}`} data-conversation-id={conversation.id}>
      <button type="button" className="conversation-select" onClick={onOpen} title={conversation.title} aria-current={selected ? 'page' : undefined}>
        {conversation.pinned ? <Pin aria-label="Pinned" /> : <MessageSquare aria-hidden="true" />}<span>{conversation.title}</span>
      </button>
      <button ref={trigger} type="button" className="conversation-options" aria-label={`Conversation options for ${conversation.title}`} aria-haspopup="menu" aria-expanded={open} aria-controls={id} disabled={pending} onClick={toggleMenu}><MoreHorizontal aria-hidden="true" /></button>
      <div id={id} ref={menu} popover="auto" className="conversation-menu" role="menu" aria-label="Conversation actions" onToggle={event => setOpen(event.newState === 'open')} onKeyDown={navigateMenu}>
        <button type="button" role="menuitem" onClick={() => choose('rename')}><Pencil />Rename</button>
        <button type="button" role="menuitem" onClick={() => choose('pin')}>{conversation.pinned ? <PinOff /> : <Pin />}{conversation.pinned ? 'Unpin' : 'Pin'}</button>
        <button type="button" role="menuitem" onClick={() => choose('archive')}>{conversation.archived ? <ArchiveRestore /> : <Archive />}{conversation.archived ? 'Restore' : 'Archive'}</button>
        <div className="menu-divider" role="separator" />
        <button type="button" role="menuitem" className="delete-action" onClick={() => choose('delete')}><Trash2 />Delete</button>
      </div>
    </div>
  );
}
