export type StreamEvent = {type: string; sequence?: number; text?: string; message?: string; name?: string; path?: string; state?: string; source?: string; server?: string; tool_use_id?: string; stage?: string; decision?: string; usage?: Record<string, number>};

// UTF-8 decoding and JSON framing are separate: neither network chunks nor tokens
// are guaranteed to align with line boundaries.
export class JsonLines {
  private buffer = '';
  feed(chunk: string): StreamEvent[] {
    this.buffer += chunk;
    if (this.buffer.length > 1_000_000) throw new Error('Stream frame too large');
    const lines = this.buffer.split('\n');
    this.buffer = lines.pop() ?? '';
    return lines.filter(line => line.trim()).map(line => JSON.parse(line));
  }
  finish(): StreamEvent[] {
    const tail = this.buffer.trim(); this.buffer = '';
    return tail ? [JSON.parse(tail)] : [];
  }
}
