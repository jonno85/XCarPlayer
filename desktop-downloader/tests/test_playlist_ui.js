"use strict";
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

class Element {
  constructor(tagName = "div") {
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.events = {};
    this.dataset = {};
    this.style = {};
    this.value = "";
    this.textContent = "";
    this.open = false;
    this.classList = { toggle() {}, add() {}, remove() {}, contains() { return false; } };
  }
  append(...children) { this.children.push(...children); }
  appendChild(child) { this.append(child); return child; }
  replaceChildren(...children) { this.children = children; }
  setAttribute() {}
  addEventListener(name, handler) { this.events[name] = handler; }
  querySelector(selector) {
    return queryAll(this, selector)[0] || null;
  }
}

function matches(node, selector) {
  if (selector === "summary") return node.tagName === "SUMMARY";
  const attribute = selector.match(/^\[data-([a-z-]+)\]$/)?.[1];
  if (!attribute) return false;
  const key = attribute.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
  return node.dataset[key] !== undefined;
}
function queryAll(root, selector) {
  return [root, ...root.children.flatMap((child) => queryAll(child, selector))].filter((node) => matches(node, selector));
}

const nodes = new Map();
function node(selector) {
  if (!nodes.has(selector)) nodes.set(selector, new Element());
  return nodes.get(selector);
}
node("#playlist-inspector").append(new Element("summary"));
const document = {
  querySelector: node,
  querySelectorAll(selector) {
    if (selector === "[data-playlist-group]") return queryAll(node("#playlist-inspector-body"), selector);
    if (selector === "[data-watchlist-row]") return queryAll(node("#watchlist-rows"), selector);
    return [];
  },
  createElement: (tagName) => new Element(tagName),
  addEventListener() {},
};
const context = { document, console, setTimeout, Date };
context.globalThis = context;
vm.createContext(context);
const source = fs.readFileSync(require.resolve("../web/app.js"), "utf8").replace(
  'document.addEventListener("DOMContentLoaded", initialize);',
  "globalThis.playlistTest = { state, renderPlaylistInspector, renderWatchlists, setAllPlaylistSectionsOpen };"
);
vm.runInContext(source, context);
const { state, renderPlaylistInspector, renderWatchlists, setAllPlaylistSectionsOpen } = context.playlistTest;
const entry = { _key: "row-1", id: "mix", name: "Mix", url: "https://example.test/mix", folder: "Mix", enabled: true };
const playlist = {
  id: "mix", name: "Mix",
  tracks: [
    { key: "old", title: "Old song", artist: "Artist", is_new: false, media_id: "old", available: true },
    { key: "new", title: "New song", artist: "Artist", is_new: true, media_id: "new", available: true },
  ],
};
state.watchedPlaylists = [entry];
state.watchlists = { playlists: [playlist, { id: "other", name: "Other", tracks: [playlist.tracks[1]] }], download_job: {}, task: null };
state.playlistInspectorId = "mix";

renderWatchlists();
assert.strictEqual(nodes.get("#watchlist-rows").children[0].open, true);
let groups = nodes.get("#playlist-inspector-body").children;
const newGroup = (playlistId = "mix") => nodes.get("#playlist-inspector-body").children.find((group) => group.dataset.playlistGroup === `${playlistId}:new`);
assert.strictEqual(newGroup().open, true);
const initialNewGroup = newGroup();
renderPlaylistInspector();
assert.strictEqual(newGroup(), initialNewGroup, "Unchanged polling snapshots must not rebuild inspector controls");

// Background refreshes must preserve the user's choice even before a toggle event fires.
newGroup().open = false;
state.playlistInspectorSignature = "";
renderPlaylistInspector();
assert.strictEqual(newGroup().open, false, "Newly added must stay collapsed after an inspector refresh");
nodes.get("#watchlist-rows").children[0].open = false;
state.playlistInspectorSignature = "";
renderWatchlists();
assert.strictEqual(nodes.get("#watchlist-rows").children[0].open, false, "Playlist rows must stay collapsed after a refresh");
assert.strictEqual(newGroup().open, false, "Row refreshes must not reopen Newly added");

setAllPlaylistSectionsOpen(true);
assert.strictEqual(nodes.get("#watchlist-rows").children[0].open, true);
assert.ok(nodes.get("#playlist-inspector-body").children.every((group) => group.open));
setAllPlaylistSectionsOpen(false);
assert.strictEqual(nodes.get("#watchlist-rows").children[0].open, false);
assert.ok(nodes.get("#playlist-inspector-body").children.every((group) => !group.open));
state.playlistInspectorSignature = "";
renderPlaylistInspector();
assert.ok(nodes.get("#playlist-inspector-body").children.every((group) => !group.open), "Collapse all must survive polling");
state.playlistInspectorId = "other";
state.playlistInspectorSignature = "";
renderPlaylistInspector();
assert.strictEqual(newGroup("other").open, false, "Collapse all must apply when another playlist is inspected");
console.log("playlist disclosure state and expand/collapse all passed");
