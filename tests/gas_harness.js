// Runs server/Code.gs locally with in-memory stand-ins for Google's services, behind a tiny HTTP server,
// so the order flow can be tested end to end without a Google account.
// Usage: node tests/gas_harness.js   (prints "READY <port>")
'use strict';
const fs = require('fs');
const http = require('http');
const path = require('path');
const vm = require('vm');
const crypto = require('crypto');

const emails = [];
const props = {};
const folders = {};
const sheets = {};

function stripText(v) { return (typeof v === 'string' && v.startsWith("'")) ? v.slice(1) : v; }

function makeSheet(name) {
  const data = [];
  const ensure = (r, c) => { while (data.length < r) data.push([]); const row = data[r - 1]; while (row.length < c) row.push(''); };
  const sheet = {
    name, raw: data,
    getRange(row, col, numRows = 1, numCols = 1) {
      const range = {
        setValues(values) { values.forEach((vals, i) => vals.forEach((v, j) => { ensure(row + i, col + j); data[row + i - 1][col + j - 1] = v; })); return range; },
        setValue(v) { ensure(row, col); data[row - 1][col - 1] = v; return range; },
        setFontWeight() { return range; },
      };
      return range;
    },
    setFrozenRows() {},
    appendRow(values) { data.push(values.slice()); },
    getDataRange() {
      return { getValues: () => data.map(r => r.map(stripText)) };
    },
  };
  return sheet;
}

const context = {
  SpreadsheetApp: {
    getActiveSpreadsheet: () => ({
      getSheetByName: n => sheets[n] || null,
      insertSheet: n => (sheets[n] = makeSheet(n)),
    }),
  },
  PropertiesService: {
    getScriptProperties: () => ({
      getProperty: k => (k in props ? props[k] : null),
      setProperty: (k, v) => { props[k] = String(v); },
    }),
  },
  Utilities: {
    getUuid: () => crypto.randomUUID(),
    base64Decode: s => Array.from(Buffer.from(s, 'base64')),
    newBlob: (bytes, type, name) => ({ bytes, name }),
    formatDate: d => d.toISOString().slice(0, 10),
  },
  Session: { getEffectiveUser: () => ({ getEmail: () => 'owner@example.com' }) },
  MailApp: { sendEmail: (to, subject, body) => emails.push({ to, subject, body }) },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  DriveApp: {
    createFolder: name => {
      const id = 'f' + Object.keys(folders).length;
      const folder = {
        files: [],
        getId: () => id,
        getUrl: () => 'https://drive.example/' + id,
        createFile: blob => { folder.files.push(blob); return { getUrl: () => 'https://drive.example/' + id + '/' + encodeURIComponent(blob.name) }; },
      };
      folders[id] = folder;
      return folder;
    },
    getFolderById: id => { if (!folders[id]) throw new Error('no folder'); return folders[id]; },
  },
  ContentService: {
    MimeType: { JSON: 'application/json' },
    createTextOutput: content => ({ content, setMimeType() { return this; } }),
  },
  Date, Math, JSON, String, Number, Object, Array, RegExp, Error,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'server', 'Code.gs'), 'utf8'), context, { filename: 'Code.gs' });

const server = http.createServer((req, res) => {
  const send = (obj) => { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end(typeof obj === 'string' ? obj : JSON.stringify(obj)); };
  if (req.method === 'GET' && req.url === '/__setup') return send({ token: context.setup() });
  if (req.method === 'GET' && req.url === '/__emails') return send(emails);
  if (req.method === 'GET' && req.url === '/__raw') return send(sheets.Orders ? sheets.Orders.raw : []);
  if (req.method === 'GET') return send(context.doGet().content);
  let body = '';
  req.on('data', c => { body += c; });
  req.on('end', () => send(context.doPost({ postData: { contents: body } }).content));
});
server.listen(0, '127.0.0.1', () => console.log('READY ' + server.address().port));
