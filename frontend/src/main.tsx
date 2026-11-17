import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {JsonLines, type StreamEvent} from './stream';
import {MarkdownMessage} from './MarkdownMessage';
import {ConversationItem, type Conversation, type ConversationAction} from './ConversationItem';
import {ConversationDialog} from './ConversationDialog';
import {LearningLab, type LabConfig} from './LearningLab';
import {Archive, Activity, ArrowRight, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronRight, Command, FlaskConical, LogOut, Menu, MessageSquare, Paperclip, Plus, Search, ShieldCheck, Square, X} from 'lucide-react';
import {Attachments, fileAccept, validateFiles, type Attachment} from './Attachments';
import {ActivityPanel} from './ActivityPanel';
import '@fontsource-variable/inter';
import '@fontsource-variable/chivo-mono';
import './archix.css';
import './style.css';

type User = {email: string; mode: 'mock'|'aws'};
type Message = {id: number; role: string; content: string; status: string; downloads?: Record<string, string>; attachments?: Attachment[]};
type Detail = Conversation & {messages: Message[]; active_run_id: string|null; last_run?: {id: string; status: string; events: StreamEvent[]}|null};
const terminal = new Set(['done','error','cancelled','interrupted']);
async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const r = await fetch(`/api${path}`, {credentials:'same-origin', ...options,
    headers: {'Content-Type':'application/json', ...options.headers}});
  if (!r.ok) {
    if (r.status === 413) throw new Error('The file is too large. Choose a file no larger than 3 MB.');
    const text = await r.text(); let message = text;
    try { const data = JSON.parse(text); message = typeof data.detail === 'string' ? data.detail : 'Please check your input.'; } catch {}
    throw new Error(message || `Request failed (${r.status})`);
  }
  return r.json();
}
function Mark() { return <span className="mark" aria-hidden="true"><Command/></span>; }
function Brand() { return <div className="brand"><Mark/><div>Harness<span>Studio</span><small>AGENTCORE LEARNING LAB</small></div></div>; }

function App() {
  const [user,setUser] = useState<User|null>(null), [loading,setLoading] = useState(true);
  const [email,setEmail] = useState('demo@example.com'), [password,setPassword] = useState('');
  const [conversations,setConversations] = useState<Conversation[]>([]);
  const [selected,setSelected] = useState<string|null>(null), [messages,setMessages] = useState<Message[]>([]);
  const [prompt,setPrompt] = useState(''), [live,setLive] = useState(''), [error,setError] = useState('');
  const [run,setRun] = useState<string|null>(null), [busy,setBusy] = useState(false);
  const [status,setStatus] = useState('Ready when you are'), [tools,setTools] = useState<StreamEvent[]>([]);
  const [lab,setLab] = useState<LabConfig|null>(null), [showLab,setShowLab] = useState(true);
  const [usage,setUsage] = useState({input:0,output:0});
  const [liveDownloads, setLiveDownloads] = useState<Record<string, string>>({});
  const controller = useRef<AbortController|null>(null), bottom = useRef<HTMLDivElement>(null);
  const [conversationQuery, setConversationQuery] = useState('');
  const [showArchived, setShowArchived] = useState(false);
  const [actionPending, setActionPending] = useState(false);
  const [actionNotice, setActionNotice] = useState('');
  const [dialogAction, setDialogAction] = useState<{kind: 'rename' | 'delete'; conversation: Conversation} | null>(null);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const uploadInFlight = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const composerInput = useRef<HTMLTextAreaElement>(null);
  const navigationDialog = useRef<HTMLDialogElement>(null);
  const activityDialog = useRef<HTMLDialogElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const followOutput = useRef(true);
  const navigation = useRef(0);
  const pendingRequest = useRef<{id:string;text:string;files:string;key:string}|null>(null);
  const refresh = async () => {
    const [active, archived] = await Promise.all([api<Conversation[]>('/conversations'), api<Conversation[]>('/conversations?archived=true')]);
    setConversations([...active, ...archived]);
  };
  useEffect(() => { api<User>('/me').then(u => {setUser(u); return Promise.all([refresh(), api<LabConfig>('/capabilities').then(setLab)]);}).catch(()=>{}).finally(()=>setLoading(false));
    return () => controller.current?.abort(); }, []);
  useEffect(() => {if (!showLab && followOutput.current && thread.current) thread.current.scrollTop = thread.current.scrollHeight;}, [live,messages,status,showLab]);

  async function signIn(e: React.FormEvent) {
    e.preventDefault(); setError(''); setLoading(true);
    try {await api('/auth/login',{method:'POST',body:JSON.stringify({email,password})}); setUser(await api<User>('/me')); setPassword(''); await refresh(); setLab(await api<LabConfig>('/capabilities'));}
    catch(e) {setError((e as Error).message);} finally {setLoading(false);}
  }
  async function watch(runId: string, conversationId: string) {
    controller.current?.abort(); const control = new AbortController(); controller.current = control;
    setRun(runId); setBusy(true); setLiveDownloads({}); let cursor = 0, ended = false;
    function receive(event: StreamEvent) {
      if (event.sequence !== undefined) {
        if (event.sequence <= cursor) return;
        cursor = event.sequence;
      }
      if (event.type === 'token') setLive(v => v + (event.text ?? ''));
      if (event.type === 'artifact' && event.path && event.sequence !== undefined) setLiveDownloads(value => ({...value, ['/mnt/session/' + event.path]: `/api/runs/${runId}/files/${event.sequence}`}));
      if (event.type === 'status') setStatus(event.message ?? 'Working...');
      if (event.type === 'tool') {
        setStatus(['requested', 'running'].includes(event.state ?? '') ? `Using ${event.name}...` : 'Preparing your answer...');
        setTools(v => [...v, event]);
      }
      if (event.type === 'hook') setTools(v => [...v, {...event, state: event.decision ?? 'observed', source: 'hook'}]);
      if (event.type === 'usage') setUsage(v => ({input:v.input+(event.usage?.inputTokens??0),output:v.output+(event.usage?.outputTokens??0)}));
      if (terminal.has(event.type)) {
        ended = true; setStatus(event.type === 'done' ? 'Response complete' : 'Run stopped');
        if (event.type === 'error' || event.type === 'interrupted') setError(event.message ?? 'Run failed');
      }
    }
    try {
      for (let attempt=0; attempt<5 && !ended; attempt++) {
        if (control.signal.aborted) return;
        try {
          const response = await fetch(`/api/runs/${runId}/events?after=${cursor}`,{credentials:'same-origin',signal:control.signal});
          if (!response.ok || !response.body) throw new Error('Could not connect to the response stream.');
          const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
          const lines = new JsonLines();
          try {
            while (true) {const {value,done} = await reader.read(); if (done) break; lines.feed(value).forEach(receive);}
            lines.finish().forEach(receive);
          } finally {reader.releaseLock();}
        } catch(e) {if (control.signal.aborted) return; if (attempt === 4) throw e;}
        if (!ended) {setStatus('Reconnecting...'); await new Promise(resolve=>setTimeout(resolve,500*(attempt+1)));}
      }
      if (!ended) throw new Error('Stream disconnected. Reopen this conversation to reconnect.');
      const detail = await api<Detail>(`/conversations/${conversationId}`);
      if (!control.signal.aborted) {setMessages(detail.messages); setLive(''); await refresh();}
    } catch(e) {if (!control.signal.aborted) setError((e as Error).message);}
    finally {if (controller.current === control) {setBusy(false); setRun(null);}}
  }
  async function openConversation(id: string) {
    navigationDialog.current?.close(); followOutput.current = true;
    const version = ++navigation.current;
    controller.current?.abort(); setBusy(false); setRun(null); setError(''); setLive(''); setTools([]); setUsage({input:0,output:0}); setAttachments([]); setPrompt('');
    try {const [d, drafts] = await Promise.all([api<Detail>(`/conversations/${id}`), api<Attachment[]>(`/conversations/${id}/attachments`)]); if(version !== navigation.current) return;
      setAttachments(drafts);
      setSelected(id); setMessages(d.messages); setShowLab(false); setStatus('Ready when you are');
      if (d.last_run && !d.active_run_id) {
        setTools(d.last_run.events.filter(event => event.type === 'tool' || event.type === 'hook').map(event => event.type === 'hook' ? {...event, state: event.decision ?? 'observed', source: 'hook'} : event));
        setUsage(d.last_run.events.reduce((total, event) => ({input: total.input + (event.usage?.inputTokens ?? 0), output: total.output + (event.usage?.outputTokens ?? 0)}), {input: 0, output: 0}));
        setStatus(d.last_run.status === 'done' ? 'Response complete' : 'Run stopped');
        const failure = [...d.last_run.events].reverse().find(event => event.type === 'error' || event.type === 'interrupted');
        if (failure?.message) setError(failure.message);
      }
      if(d.active_run_id) void watch(d.active_run_id,id);
    } catch(e) {if(version === navigation.current) setError((e as Error).message);}
  }
  function newChat() {setAttachments([]); setDragging(false); navigationDialog.current?.close(); setShowArchived(false); setConversationQuery(''); setShowLab(false); setPrompt(''); followOutput.current = true; navigation.current++; controller.current?.abort(); setSelected(null);setMessages([]);setLive('');setRun(null);setBusy(false);setError('');setTools([]);setUsage({input:0,output:0});setStatus('Ready when you are');}
  async function send(e: React.FormEvent) {
    e.preventDefault(); if ((!prompt.trim() && !attachments.length) || busy || uploadInFlight.current || selectedArchived) return;
    const text = prompt.trim() || 'Please describe and analyze the attached files.'; const fileIds = attachments.map(file => file.id); const fileKey = [...fileIds].sort().join(','); followOutput.current = true; setShowLab(false); setError(''); setBusy(true); setLive('');setTools([]);setUsage({input:0,output:0});
    const version = navigation.current;
    try {
      let id = selected;
      if (!id) {const c = await api<Conversation>('/conversations',{method:'POST'}); id=c.id; if(version !== navigation.current) return; setSelected(id);}
      if (pendingRequest.current?.id !== id || pendingRequest.current?.text !== text || pendingRequest.current?.files !== fileKey) pendingRequest.current={id,text,files:fileKey,key:crypto.randomUUID()};
      const result = await api<{run_id:string}>(`/conversations/${id}/runs`,{method:'POST',body:JSON.stringify({message:text,request_id:pendingRequest.current.key,attachment_ids:fileIds})});
      pendingRequest.current=null;
      if(version !== navigation.current) return;
      setMessages(v=>[...v,{id:Date.now(),role:'user',content:text,status:'complete',attachments}]);setPrompt('');setAttachments([]); await refresh();
      if(version === navigation.current) void watch(result.run_id,id);
    } catch(e) {if(version === navigation.current) {setError((e as Error).message);setBusy(false);}}
  }
  async function addFiles(files: File[]) {
    if (!files.length || busy || uploadInFlight.current || selectedArchived) return;
    const invalid = validateFiles(files, attachments.length);
    if (invalid) {setError(invalid); return;}
    const version = navigation.current;
    uploadInFlight.current = true; setUploading(true); setError(''); setShowLab(false);
    try {
      let id = selected;
      if (!id) {
        const conversation = await api<Conversation>('/conversations', {method: 'POST'});
        id = conversation.id;
        if (version !== navigation.current) return;
        setSelected(id); await refresh();
      }
      for (const file of files) {
        if (version !== navigation.current) return;
        const attachment = await api<Attachment>(`/conversations/${id}/attachments?filename=${encodeURIComponent(file.name)}`, {
          method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: file,
        });
        if (version === navigation.current) setAttachments(current => [...current, attachment]);
      }
    } catch (e) {if (version === navigation.current) setError((e as Error).message);}
    finally {uploadInFlight.current = false; setUploading(false);}
  }
  async function removeFile(file: Attachment) {
    if (uploadInFlight.current || busy) return;
    const version = navigation.current;
    uploadInFlight.current = true; setUploading(true);
    try {
      await api(`/attachments/${file.id}`, {method: 'DELETE'});
      if (version === navigation.current) setAttachments(current => current.filter(item => item.id !== file.id));
    } catch (e) {if (version === navigation.current) setError((e as Error).message);}
    finally {uploadInFlight.current = false; setUploading(false);}
  }
  async function stop() {if(run) {try {await api(`/runs/${run}/cancel`,{method:'POST'});setStatus('Stopping after the current operation...');} catch(e) {setError((e as Error).message);}}}
  async function signOut() {try {await api('/auth/logout',{method:'POST'});newChat();setUser(null);setConversations([]);setShowArchived(false);setActionNotice('');} catch(e) {setError((e as Error).message);}}

  function choosePrompt(text: string) {
    setPrompt(text); setShowLab(false);
    requestAnimationFrame(() => composerInput.current?.focus());
  }
  async function mutateConversation(item: Conversation, changes: Partial<Pick<Conversation, 'title' | 'pinned' | 'archived'>>, deleting = false) {
    const version = navigation.current;
    if (deleting) await api(`/conversations/${item.id}`, {method: 'DELETE'});
    else await api(`/conversations/${item.id}`, {method: 'PATCH', body: JSON.stringify(changes)});
    if ((deleting || changes.archived) && selected === item.id && version === navigation.current) newChat();
    await refresh();
    setActionNotice(deleting ? 'Conversation deleted.' : changes.title !== undefined ? 'Conversation renamed.' : changes.archived !== undefined ? changes.archived ? 'Conversation archived.' : 'Conversation restored.' : changes.pinned ? 'Conversation pinned.' : 'Conversation unpinned.');
  }

  async function conversationAction(item: Conversation, action: ConversationAction) {
    if (actionPending) return;
    setActionNotice('');
    if (action === 'rename' || action === 'delete') {
      navigationDialog.current?.close();
      setDialogAction({kind: action, conversation: item});
      return;
    }
    setActionPending(true);
    try {await mutateConversation(item, action === 'pin' ? {pinned: !item.pinned} : {archived: !item.archived});}
    catch (failure) {setActionNotice((failure as Error).message);}
    finally {setActionPending(false);}
  }

  function dismissConversationDialog() {
    const id = dialogAction?.conversation.id;
    setDialogAction(null);
    requestAnimationFrame(() => {
      const buttons = document.querySelectorAll<HTMLButtonElement>(`[data-conversation-id="${id}"] .conversation-options, .new-chat`);
      const visible = Array.from(buttons).filter(button => button.getClientRects().length);
      (visible.find(button => button.classList.contains('conversation-options')) ?? visible[0])?.focus();
    });
  }

  const selectedArchived = Boolean(conversations.find(item => item.id === selected)?.archived);
  const activeCount = conversations.filter(item => !item.archived).length;
  const archivedCount = conversations.filter(item => item.archived).length;
  const visibleConversations = conversations.filter(item => Boolean(item.archived) === showArchived && item.title.toLowerCase().includes(conversationQuery.toLowerCase()));
  const sidebar = user && <>
    <div className="sidebar-brand"><Brand/><button className="icon-button mobile-only" aria-label="Close navigation" onClick={() => navigationDialog.current?.close()}><X/></button></div>
    <button className="new-chat" onClick={newChat}><Plus/>New conversation</button>
    <button className={`lab-nav ${showLab ? 'active' : ''}`} onClick={() => {setShowLab(true); navigationDialog.current?.close();}}><FlaskConical/>Learning lab<span>{lab?.capabilities.length ?? '—'}</span></button>
    <div className="conversation-heading"><span className="eyebrow">{showArchived ? 'ARCHIVED CHATS' : 'CONVERSATIONS'}</span><span className="count">{(showArchived ? archivedCount : activeCount).toString().padStart(2, '0')}</span></div>
    <label className="conversation-search"><Search/><input aria-label="Search conversations" placeholder="Search conversations" value={conversationQuery} onChange={event => setConversationQuery(event.target.value)}/></label>
    <button type="button" className="archive-toggle" aria-pressed={showArchived} onClick={() => {setShowArchived(value => !value);setConversationQuery('');setActionNotice('');}}><Archive/>{showArchived ? 'Back to conversations' : 'Archived chats'}<span>{archivedCount}</span></button>
    {actionNotice && <p className="conversation-notice" role="status">{actionNotice}</p>}
    <nav aria-label="Conversations">{!visibleConversations.length && <p className="empty-list">{conversationQuery ? 'No matching conversations.' : showArchived ? 'No archived conversations.' : 'Your conversations will appear here.'}</p>}{visibleConversations.map(item => <ConversationItem key={item.id} conversation={item} selected={selected === item.id && !showLab} pending={actionPending} onOpen={() => void openConversation(item.id)} onAction={action => void conversationAction(item, action)}/>)}</nav>
    <div className="sidebar-bottom"><span className="eyebrow">LEARN. BUILD. UNDERSTAND.</span><div className="profile"><span className="avatar">{user.email[0].toUpperCase()}</span><div><strong>Your workspace</strong><small title={user.email}>{user.email}</small></div><button className="icon-button" title="Sign out" aria-label="Sign out" onClick={() => void signOut()}><LogOut/></button></div></div>
  </>;
  if (!user) return <div className="login-page">
    <section className="login-art"><Brand/><div className="login-copy"><span className="eyebrow">A WORKSPACE FOR EXPLORATION</span><span className="rule-blue"/><h1>Learn what an<br/>agent can <span>do.</span></h1><p>Connect tools, explore ideas, and follow every step from question to answer.</p><ul className="login-features">{['Research with current sources', 'Experiment with code and tools', 'Understand the work behind each answer'].map(text => <li key={text}><span className="framed-check"><Check/></span>{text}</li>)}</ul></div><div className="login-foot"><span>Harness Studio</span><span>Powered by Amazon Bedrock AgentCore</span></div></section>
    <main className="login-form"><div><span className="eyebrow">YOUR WORKSPACE</span><span className="rule-blue"/><h2>Welcome back.</h2><p>Sign in to continue exploring.</p><form onSubmit={signIn}><label>Email address<input type="email" autoComplete="username" value={email} onChange={event => setEmail(event.target.value)} required/></label><label>Password<input type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} required/></label>{error && <div role="alert" className="error">{error}</div>}<button className="primary" disabled={loading}>{loading ? 'Connecting…' : 'Enter workspace'}<ArrowRight/></button></form><div className="login-help"><ShieldCheck/><span>Use the account created during setup.</span></div></div></main>
  </div>;
  return <div className="workspace">
    {dialogAction && <ConversationDialog key={`${dialogAction.kind}:${dialogAction.conversation.id}`} kind={dialogAction.kind} conversation={dialogAction.conversation} onDismiss={dismissConversationDialog} onConfirm={title => mutateConversation(dialogAction.conversation, {title}, dialogAction.kind === 'delete')}/>}
    <aside className="sidebar">{sidebar}</aside>
    <dialog className="mobile-drawer navigation-drawer" ref={navigationDialog} aria-label="Workspace navigation" onClick={event => {if (event.target === event.currentTarget) navigationDialog.current?.close();}}><div className="drawer-body sidebar-content">{sidebar}</div></dialog>
    <main className="chat">
      <header className="topbar"><div className="header-location"><button className="icon-button mobile-only" aria-label="Open navigation" onClick={() => navigationDialog.current?.showModal()}><Menu/></button><span>Workspace</span><ChevronRight/><strong>{showLab ? 'Learning lab' : 'Conversation'}</strong></div><div className="header-actions"><button className="explore-button" aria-expanded={showLab} onClick={() => setShowLab(value => !value)}><BookOpen/><span>Explore capabilities</span></button><span className={`mode ${user.mode}`}><i/>{user.mode === 'aws' ? 'AWS Harness' : 'Local demo'}</span><button className="icon-button compact-only" aria-label="Open activity" onClick={() => activityDialog.current?.showModal()}><Activity/></button></div></header>
      <div className="thread" ref={thread} onScroll={event => {const element = event.currentTarget; followOutput.current = element.scrollHeight - element.scrollTop - element.clientHeight < 100;}}>
        {showLab && lab ? <LearningLab config={lab} onPrompt={choosePrompt}/> : showLab && !lab ? <section className="welcome"><span className="eyebrow">LEARNING LAB</span><h1>Preparing your <span>workspace.</span></h1><p>Loading configured capabilities.</p></section> : <>
          {!messages.length && !live && !busy && <section className="welcome"><span className="eyebrow">A NEW CONVERSATION</span><span className="rule-blue"/><h1>Start with a <span>question.</span></h1><p>Research a topic, work through a problem, or try a connected tool.</p><div className="suggestions">{['Find today’s AI news with sources', 'Analyze 12, 18, 21, 25 and 44 using code', 'Check order TS-1001'].map(text => <button key={text} onClick={() => choosePrompt(text)}><span>{text}</span><ArrowUpRight/></button>)}</div>{user.mode === 'mock' && <p className="demo-note">Demo mode uses simulated responses and real local order data.</p>}</section>}
          {messages.map(message => <article className={`message ${message.role}`} key={message.id}><div className="message-label"><span className="message-avatar">{message.role === 'user' ? user.email[0].toUpperCase() : <Command/>}</span><span className="speaker">{message.role === 'user' ? 'YOU' : 'HARNESS'}</span></div>{message.role === 'assistant' ? <MarkdownMessage content={message.content} downloads={message.downloads}/> : <div className="user-message"><Attachments files={message.attachments ?? []}/>{message.content}</div>}{message.status !== 'complete' && <small className="partial">Partial response · {message.status}</small>}</article>)}
          {(busy || live) && <article className="message assistant"><div className="message-label"><span className="message-avatar"><Command/></span><span className="speaker">HARNESS</span></div>{live ? <MarkdownMessage content={live} downloads={liveDownloads}/> : <div className="thinking"><span className="status-dot pulse"/>Working on your request…</div>}</article>}
        </>}
        <div ref={bottom}/>
      </div>
      <div className="composer-area">{error && <div className="error" role="alert">{error}{selected && <button onClick={() => void openConversation(selected)}>Reload conversation</button>}</div>}<div className="run-status" aria-live="polite"><span className={`status-dot ${busy ? 'pulse' : ''} ${error ? 'failed' : ''}`}/>{status}</div>
        {selectedArchived && <div className="archived-banner"><span>This conversation is archived.</span><button type="button" disabled={actionPending} onClick={() => {const item = conversations.find(item => item.id === selected); if (item) void conversationAction(item, 'archive');}}>Restore to continue</button></div>}
        <form className={`composer ${dragging ? 'is-dragging' : ''}`} onSubmit={send}
          onDragOver={event => {if (event.dataTransfer.types.includes('Files')) {event.preventDefault(); if (!busy && !selectedArchived) setDragging(true);}}}
          onDragLeave={event => {if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false);}}
          onDrop={event => {event.preventDefault(); setDragging(false); void addFiles(Array.from(event.dataTransfer.files));}}>
          <input ref={fileInput} type="file" className="file-input" aria-label="Choose files to attach" accept={fileAccept} multiple disabled={busy || uploading || selectedArchived} onChange={event => {void addFiles(Array.from(event.target.files ?? [])); event.target.value = '';}}/>
          <Attachments files={attachments} onRemove={file => void removeFile(file)} disabled={busy || uploading}/>
          {uploading && <p className="attachment-status" role="status">Saving attachments…</p>}
          {dragging && <p className="attachment-status">Drop files to attach them</p>}
          <textarea onPaste={event => {const files = Array.from(event.clipboardData.files); if (files.length) {event.preventDefault(); void addFiles(files);}}} ref={composerInput} disabled={selectedArchived} aria-label="Your message" placeholder="Ask a question or describe an experiment…" value={prompt} maxLength={12000} onChange={event => setPrompt(event.target.value)} onKeyDown={event => {if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {event.preventDefault(); event.currentTarget.form?.requestSubmit();}}}/><div className="composer-toolbar"><button type="button" className="attach-button" aria-label="Attach images or files" title="Attach images, PDFs, text or code" disabled={busy || uploading || selectedArchived || attachments.length >= 4} onClick={() => fileInput.current?.click()}><Paperclip/></button><span className="composer-label"><Command/>Harness assistant</span><span className="composer-hint">Shift + Enter for a new line</span>{busy ? <button type="button" className="stop" onClick={() => void stop()}><Square/>Stop</button> : <button className="send" disabled={(!prompt.trim() && !attachments.length) || uploading || selectedArchived} aria-label="Send message"><ArrowUp/></button>}</div><p className="attachment-help">Paste an image or drop files here · Up to 4 files, 3 MB each · Text/code up to 100 KB</p></form>
        <small className="disclaimer">Tools make the work visible. Always verify important answers.</small>
      </div>
    </main>
    <aside className="inspector"><ActivityPanel mode={user.mode} tools={tools} usage={usage} busy={busy}/></aside>
    <dialog className="mobile-drawer activity-drawer" ref={activityDialog} aria-label="Run activity" onClick={event => {if (event.target === event.currentTarget) activityDialog.current?.close();}}><div className="drawer-body"><button className="icon-button drawer-close" aria-label="Close activity" onClick={() => activityDialog.current?.close()}><X/></button><ActivityPanel mode={user.mode} tools={tools} usage={usage} busy={busy}/></div></dialog>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
