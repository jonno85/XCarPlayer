"use strict";
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');
class Element {
  constructor() { this.children = []; this.events = {}; this.dataset = {}; this.value = ''; this.textContent = ''; this.classList = { toggle() {}, add() {}, remove() {} }; }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute() {}
  addEventListener(name, handler) { this.events[name] = handler; }
}
const nodes = new Map();
const document = {
  querySelector: (selector) => { if (!nodes.has(selector)) nodes.set(selector, new Element()); return nodes.get(selector); },
  querySelectorAll: () => [], createElement: () => new Element(), addEventListener() {},
};
const context = { document, console, setTimeout, Date };
context.globalThis = context;
vm.createContext(context);
const source = fs.readFileSync(require.resolve('../web/app.js'), 'utf8').replace(
  'document.addEventListener("DOMContentLoaded", initialize);',
  'globalThis.historyTest = { state, renderHistory, renderPreview, tagEditor };'
);
vm.runInContext(source, context);
const { state, renderHistory } = context.historyTest;
state.history = [{ id: 'song', label: 'Artist - Song', artist: 'Artist', title: 'Song', path: '/song.mp3', format: 'mp3', available: true, downloaded_at: '2026-01-01' }];
function allText(node) { return node.textContent + ' ' + node.children.map(allText).join(' '); }
renderHistory();
assert.match(allText(nodes.get('#history-list')), /View \/ edit tags/, 'download history must show the ID3 editor');
assert.strictEqual(nodes.get('#player-song-select').disabled, false, 'downloaded songs must be selectable in the player');
assert.strictEqual(nodes.get('#player-song-select').children.length, 2, 'player selector must include a placeholder and one downloaded song');
assert.strictEqual(nodes.get('#player-song-select').children[1].value, 'song');
assert.match(nodes.get('#player-song-select').children[1].textContent, /Artist - Song/);
console.log('history editor visible');

state.previewTracks = [{ artist: 'Artist', title: 'Song' }];
assert.doesNotThrow(() => context.historyTest.renderPreview(), 'preview must not access history entry variables');
const original = state.history[0];
state.history = Array.from({ length: 130 }, (_, index) => ({ ...original, id: String(index), label: `Song ${index}`, title: `Song ${index}`, archived: index >= 125 }));
renderHistory();
assert.strictEqual(nodes.get('#history-list').children.length, 25);
assert.match(nodes.get('#history-count').textContent, /125 songs/);
state.historyPage = 4;
renderHistory();
assert.match(allText(nodes.get('#history-list')), /Song 124/);
nodes.get('#history-view').value = 'all';
nodes.get('#history-search').value = 'SONG 129';
state.historyPage = 0;
renderHistory();
assert.strictEqual(nodes.get('#history-list').children.length, 1);
assert.match(allText(nodes.get('#history-list')), /Restore/);
nodes.get('#history-view').value = 'archived';
nodes.get('#history-search').value = '';
renderHistory();
assert.strictEqual(nodes.get('#history-list').children.length, 5);

(async () => {
  const calls = [];
  context.window = { setTimeout() {} };
  context.fetch = async (url, options) => {
    assert.strictEqual(typeof options.body, 'string', 'API bodies must be encoded JSON');
    const payload = JSON.parse(options.body);
    calls.push({ url, payload });
    return { ok: true, json: async () => ({ tags: { title: 'Song', key: 'Am', camelot: '8A' }, paths: { rekordbox: '/set.m3u8', serato: '/set.m3u' }, entries: state.history }) };
  };
  const menu = nodes.get('#history-list').children[0].children[6].children[1];
  const editor = context.historyTest.tagEditor(state.history[125]);
  editor.open = true;
  await editor.events.toggle();
  assert.strictEqual(calls[0].url, '/api/tags/read');
  const form = editor.children[1];
  assert.ok(form.children.some((child) => child.textContent === 'Save tags to file'));
  await menu.children.find((child) => child.textContent === 'Export DJ playlist').events.click();
  assert.strictEqual(calls[1].url, '/api/playlist/export');
  await menu.children.find((child) => child.textContent === 'Restore').events.click();
  assert.strictEqual(calls[2].url, '/api/history/archive');
  assert.strictEqual(calls[2].payload.archived, false);
  console.log('history search, paging, archived view, tag read, export and restore passed');
})().catch((error) => { console.error(error); process.exitCode = 1; });
