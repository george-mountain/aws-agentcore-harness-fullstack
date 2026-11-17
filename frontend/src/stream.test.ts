import {describe,it,expect} from 'vitest';
import {JsonLines} from './stream';
describe('stream framing',()=>{
  it('handles split JSON and multiple records',()=>{
    const p = new JsonLines();
    expect(p.feed('{"type":"tok')).toEqual([]);
    expect(p.feed('en","text":"hello"}\n{"type":"done"}\n')).toEqual([{type:'token',text:'hello'},{type:'done'}]);
    expect(p.finish()).toEqual([]);
  });
  it('accepts a final line without newline',()=>{
    const p = new JsonLines(); p.feed('{"type":"done"}'); expect(p.finish()).toEqual([{type:'done'}]);
  });
  it('preserves escaped newlines and unicode',()=>{
    const p = new JsonLines(); expect(p.feed('{"type":"token","text":"こんにちは\\nworld"}\n')[0].text).toBe('こんにちは\nworld');
  });
  it('rejects corrupt and oversized frames',()=>{
    expect(()=>new JsonLines().feed('broken\n')).toThrow();
    expect(()=>new JsonLines().feed('x'.repeat(1000001))).toThrow();
  });
});
