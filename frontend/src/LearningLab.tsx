import {useState} from 'react';
import {ArrowUpRight, BookOpen, Box, Braces, Check, Clock3, Code2, Database, FileText, GitBranch, Globe, Layers3, Search, Settings2, Terminal, Workflow} from 'lucide-react';
import './lab.css';

export type Capability = {id: string; title: string; enabled: boolean; execution: string; description: string; prompt: string};
export type LabConfig = {
  mode: string;
  configured: boolean;
  model: {provider: string; id: string};
  capabilities: Capability[];
  limits?: {max_iterations: number; max_tokens: number; timeout_seconds: number};
  memory?: {enabled: boolean; expiry_days: number; strategies: string[]};
  truncation?: {strategy: string};
  network?: string;
  session_storage_path?: string;
  all_tools?: boolean;
  provider_limitations: string[];
};

export function LearningLab({config, onPrompt}: {config: LabConfig; onPrompt: (prompt: string) => void}) {
  const [filter, setFilter] = useState('All capabilities');
  const [query, setQuery] = useState('');
  const icons = {orders: Box, time: Clock3, web_search: Search, web_answer: Globe, browser: Globe, code: Code2, workspace: Terminal, planning: Workflow, skills: BookOpen, memory: Database, mcp_aws_knowledge: Layers3, mcp_deepwiki: GitBranch};
  const category = (id: string) => ['web_search', 'web_answer', 'browser', 'mcp_aws_knowledge', 'mcp_deepwiki'].includes(id) || id.startsWith('mcp_') ? 'Research' : ['code', 'workspace', 'planning', 'skills'].includes(id) ? 'Build & learn' : 'Workspace';
  const visible = config.capabilities.filter(item => (filter === 'All capabilities' || category(item.id) === filter) && `${item.title} ${item.description} ${item.execution}`.toLowerCase().includes(query.toLowerCase()));
  return <section className="learning-lab" aria-label="Harness learning lab">
    <div className="lab-intro"><span className="eyebrow">AGENTCORE LEARNING LAB</span><span className="rule-blue"/><h1>Understand by <span>doing.</span></h1><p>Search, build, and explore with a connected agent.<br/>Choose a capability. Run an experiment. See how it works.</p></div>
    <div className="lab-model"><div><span className="status-dot"/><span>{config.mode === 'mock' ? 'Local demo' : config.configured ? 'Configured with Terraform' : 'Setup needed'}</span></div><strong>{config.model.id}</strong><span className="model-count">{config.capabilities.filter(item => item.enabled).length} capabilities</span></div>
    <div className="lab-toolbar"><div className="lab-filters" role="group" aria-label="Filter capabilities">{['All capabilities', 'Research', 'Build & learn', 'Workspace'].map(name => <button key={name} aria-pressed={filter === name} onClick={() => setFilter(name)}>{name}</button>)}</div><label className="capability-search"><Search/><input aria-label="Search capabilities" placeholder="Find a capability" value={query} onChange={event => setQuery(event.target.value)}/></label></div>
    <div className="capability-grid">{visible.map(capability => {
      const Icon = icons[capability.id as keyof typeof icons] || Braces;
      return <button className="capability-card" key={capability.id} disabled={!capability.enabled} onClick={() => onPrompt(capability.prompt)}>
        <span className="capability-top"><Icon/><span className="capability-state">{capability.enabled ? <Check/> : <CircleDisabled/>}{capability.enabled ? 'Configured' : 'Disabled'}</span></span>
        <strong>{capability.title}</strong><p>{capability.description}</p><span className="capability-footer"><span className="capability-kind">{capability.execution}</span><ArrowUpRight/></span>
      </button>;
    })}</div>
    {!visible.length && <div className="empty-results"><Search/><p>No capabilities match this search.</p><button className="text-button" onClick={() => {setQuery(''); setFilter('All capabilities');}}>Clear filters</button></div>}
    <div className="experiment-note"><FileText/><p>Choosing a capability prepares an example prompt. Review it, then send when you are ready.</p></div>
    <details className="lab-settings"><summary><Settings2/>Configuration & lifecycle</summary>
      <dl>
        {config.limits && <><dt>Per turn</dt><dd>{config.limits.max_iterations} iterations · {config.limits.max_tokens.toLocaleString()} tokens · {config.limits.timeout_seconds}s deadline</dd></>}
        {config.memory && <><dt>Memory</dt><dd>{config.memory.enabled ? `${config.memory.strategies.join(', ')} · ${config.memory.expiry_days} day event retention` : 'Disabled'}</dd></>}
        {config.truncation && <><dt>Context management</dt><dd>{config.truncation.strategy.replaceAll('_', ' ')}</dd></>}
        {config.network && <><dt>Runtime network</dt><dd>{config.network}</dd></>}
        {config.session_storage_path && <><dt>Session files</dt><dd><code>{config.session_storage_path}</code></dd></>}
        <dt>Tool selection</dt><dd>{config.all_tools ? 'Configured tools and AWS recommended built-ins, including shell and subagents' : 'Restricted or local demo'}</dd>
      </dl>
      <p>Capabilities shown here come from the Terraform outputs synchronized into this backend. An available capability can still fail because of model access, IAM, service availability or remote rate limits.</p>
      <ul>{config.provider_limitations.map(note => <li key={note}>{note}</li>)}</ul>
      <p>To decommission the AWS lab, review a Terraform destroy plan, then apply that saved plan. Local Docker conversations are separate from AWS resources. See the learning guide for the commands.</p>
    </details>
  </section>;
}

function CircleDisabled() { return <span className="disabled-marker" aria-hidden="true"/>; }
