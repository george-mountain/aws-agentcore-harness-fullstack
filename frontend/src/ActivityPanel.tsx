import {Activity, Check, Circle, Cloud, ShieldCheck, TriangleAlert} from 'lucide-react';
import type {StreamEvent} from './stream';

export function ActivityPanel({mode, tools, usage, busy}: {mode: 'mock' | 'aws'; tools: StreamEvent[]; usage: {input: number; output: number}; busy: boolean}) {
  const calls = new Map<string, StreamEvent>();
  tools.forEach((event, index) => calls.set(event.tool_use_id || `${event.name}-${index}`, event));
  return <>
    <div className="panel-heading"><span className="eyebrow">BEHIND THE ANSWER</span><h2>Run activity</h2></div>
    <div className="runtime-card"><Cloud/><div><strong>{mode === 'aws' ? 'Managed Harness' : 'Local demo'}</strong><p>{mode === 'aws' ? 'Agent execution on AWS' : 'Simulated responses'}</p></div><span className="status-dot"/></div>
    <section className="activity-section" aria-label="Tool activity"><div className="section-heading"><h3 className="section-label">TOOL ACTIVITY</h3><span className="count">{calls.size.toString().padStart(2, '0')}</span></div>
      {calls.size ? <ol className="activity-list">{[...calls.entries()].map(([key, event]) => {
        const state = !busy && ['requested', 'running'].includes(event.state ?? '') ? 'interrupted' : event.state;
        const finished = state === 'finished';
        const failed = state === 'error' || state === 'interrupted';
        const source = event.server || (event.name?.startsWith('aws_knowledge_') ? 'AWS Knowledge MCP' : event.name?.startsWith('deepwiki_') ? 'DeepWiki MCP' : event.name?.startsWith('web-search___') || event.name?.startsWith('web-answer___') ? 'Research Gateway' : event.source || 'backend');
        return <li className="tool-entry" data-state={state} key={key}><span className={`tool-marker ${finished ? 'complete' : ''}`}>{finished ? <Check/> : failed ? <TriangleAlert/> : <Circle/>}</span><div><strong>{event.name}</strong><span>{source}</span><small>{state}</small>{failed && event.message && <small>{event.message}</small>}</div></li>;
      })}</ol> : <div className="empty-activity"><Activity/><p>Follow the work.<br/>Every tool call appears here.</p><small>Send a message to start a run.</small></div>}
    </section>
    <section className="activity-section" aria-label="Model usage"><h3 className="section-label">MODEL USAGE</h3><div className="metrics"><div><strong>{usage.input.toLocaleString()}</strong><span>Input tokens</span></div><div><strong>{usage.output.toLocaleString()}</strong><span>Output tokens</span></div></div><small className="usage-caption">For the latest turn in this conversation</small></section>
    <div className="inspector-note"><ShieldCheck/><p>Conversations stay in your account. Public research queries go to the selected tools.</p></div>
  </>;
}
