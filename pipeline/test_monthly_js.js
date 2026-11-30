// Run: node pipeline/test_monthly_js.js
// The Summary tab's month table is FORMULAS. This test (1) evaluates the declarative spec (monthlyEval_) and (2) PARSES + EVALUATES the exact formula strings
// monthlyFormulas_ generates (a tiny interpreter for FILTER / SUM / COUNTUNIQUE / ratio / DATEVALUE) over the sheet's raw tabs rebuilt from git
// (archive U export + the Live column, the delivered daily export) and compares both with the independent Python numbers in cmp_monthly.json.
const fs = require('fs'), path = require('path');
const dir = __dirname;
const src = fs.readFileSync(path.join(dir, 'gsheet', 'Code.gs'), 'utf8');
const sb = {};
new Function('sandbox', src + '\nsandbox.F = monthlyFormulas_; sandbox.E = monthlyEval_; sandbox.S = monthlySpec_; sandbox.L = colLetter_;')(sb);
const J = f => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
const monthly = J('cmp_monthly.json'), arch = J('archive/cmp_wfr_export_archive.json'), exp = J('cmp_wfr_export.json');
const darch = J('archive/delivered_daily_export_archive.json'), dexp = J('delivered_daily_export.json');

// raw tabs as the Apps Script builds them: archive U export (export wins), Live = Yes | History | Dropped
const wHdr = arch.columns.concat(arch.columns.indexOf('Live') < 0 ? ['Live'] : []);
const ec = {}; exp.columns.forEach((c, i) => ec[c] = i);
const liveKeys = new Set(exp.rows.map(r => r[ec['Order ID']] + '|' + r[ec['Complaint type']]));
const ai = {}; arch.columns.forEach((c, i) => ai[c] = i);
const wRows = arch.rows.map(r => {
  const o = r.concat(new Array(wHdr.length - r.length).fill(''));
  const k = r[ai['Order ID']] + '|' + r[ai['Complaint type']];
  o[wHdr.indexOf('Live')] = liveKeys.has(k) ? 'Yes' : (r[ai['Created date']] < exp.window_start ? 'History' : 'Dropped');
  return o;
});
const dHdr = ['Created date', 'Delivered orders'];
const dmap = {}; darch.rows.forEach(r => dmap[r[0]] = r[1]); dexp.rows.forEach(r => dmap[r[0]] = r[1]);
const dRows = Object.keys(dmap).sort().map(k => [k, dmap[k]]);

let bad = 0, cells = 0;
function chk(name, got, want) {
  cells++;
  if (Math.abs(got - want) > 1e-6 * Math.max(1, Math.abs(want))) { console.log('DIFF', name, got, want); bad++; }
}
const py = {};
monthly.rows.forEach(r => py[r.key] = r.values);
const spec = sb.S();
const pct = k => /ratio|pct/.test(k) && k !== 'accepted_pct' || k === 'accepted_pct' ? 100 : 1;
// (1) spec evaluator
const ev = sb.E(monthly, wHdr, wRows, dHdr, dRows);
spec.forEach(r => monthly.months.forEach((m, j) => {
  const scale = r.numfmt.indexOf('%') >= 0 ? 100 : 1;
  chk('spec ' + r.key + ' ' + m.label, ev[r.key][j] * scale, py[r.key][j]);
}));

// (2) interpret the generated formula strings
const forms = sb.F(monthly, wHdr, dHdr, 'WFR raw data', 'Delivered raw', 6);
const tabs = { 'WFR raw data': [wHdr, wRows], 'Delivered raw': [dHdr, dRows] };
function splitTop(s) { const out = []; let d = 0, cur = '', q = false; for (const ch of s) { if (ch === '"') q = !q; if (!q && ch === '(') d++; if (!q && ch === ')') d--; if (!q && ch === ',' && d === 0) { out.push(cur); cur = ''; } else cur += ch; } out.push(cur); return out; }
function colOf(ref) { const m = ref.match(/^'([^']+)'!\$([A-Z]+):\$([A-Z]+)$/); if (!m || m[2] !== m[3]) throw new Error('bad ref ' + ref); const [hdr, rows] = tabs[m[1]]; let i = 0; for (const ch of m[2]) i = i * 26 + (ch.charCodeAt(0) - 64); i -= 1; return { name: hdr[i], vals: rows.map(r => r[i]) }; }
function cellVal(ref, j) { const c = String.fromCharCode(66 + j); if (ref === c + '$4') return monthly.months[j].from; if (ref === c + '$5') return monthly.months[j].to; throw new Error('bad cell ' + ref); }
const results = {};
spec.forEach((r, ri) => { results[r.key] = []; });
spec.forEach((r, ri) => monthly.months.forEach((m, j) => {
  const f = forms[ri][j];
  let v;
  let mm = f.match(/^=IFERROR\((SUM|COUNTUNIQUE)\(FILTER\((.+?),(.*)\)\),0\)$/);
  if (mm) {
    const first = colOf(mm[2]);
    const conds = splitTop(mm[3]).map(s => { const x = s.match(/^(.+?)(>=|<=|<>|=)(.+)$/); const c = colOf(x[1]); const rhs = x[3].startsWith('"') ? x[3].slice(1, -1) : cellVal(x[3], j); return [c, x[2], rhs]; });
    const keep = first.vals.map((_, i) => conds.every(([c, op, rhs]) => { const a = String(c.vals[i] instanceof Date ? c.vals[i].toISOString().slice(0, 10) : c.vals[i]); return op === '>=' ? a >= rhs : op === '<=' ? a <= rhs : op === '<>' ? a !== rhs : a === rhs; }));
    const sel = first.vals.filter((_, i) => keep[i]);
    v = mm[1] === 'SUM' ? sel.reduce((a, b) => a + Number(b), 0) : new Set(sel.map(String)).size;
  } else if ((mm = f.match(/^=IFERROR\(([A-Z])(\d+)\/\(DATEVALUE\(([A-Z]\$5)\)-DATEVALUE\(([A-Z]\$4)\)\+1\),0\)$/))) {
    const num = results[spec[Number(mm[2]) - 6].key][j];
    v = num / ((new Date(cellVal(mm[3], j) + 'T00:00:00Z') - new Date(cellVal(mm[4], j) + 'T00:00:00Z')) / 86400000 + 1);
  } else if ((mm = f.match(/^=IFERROR\(([A-Z])(\d+)\/([A-Z])(\d+)(?:\*(\d+))?,0\)$/))) {
    const num = results[spec[Number(mm[2]) - 6].key][j], den = results[spec[Number(mm[4]) - 6].key][j];
    v = den ? num / den * (mm[5] ? Number(mm[5]) : 1) : 0;
  } else throw new Error('unparsed formula ' + f);
  results[r.key][j] = v;
  const scale = r.numfmt.indexOf('%') >= 0 ? 100 : 1;
  chk('formula ' + r.key + ' ' + m.label, v * scale, py[r.key][j]);
}));
// every column the formulas reference must be the intended header
const used = new Set(); forms.flat().forEach(f => (f.match(/'[^']+'!\$[A-Z]+:\$[A-Z]+/g) || []).forEach(r => used.add(colOf(r).name)));
const want = ['Created date', 'Delivered orders', 'Order ID', 'Live', 'In scope', 'WH input'];
want.forEach(w => { cells++; if (!used.has(w)) { console.log('formulas never reference', w); bad++; } });
[...used].forEach(u => { cells++; if (want.indexOf(u) < 0) { console.log('formulas reference unexpected column', u); bad++; } });
console.log(`month table: ${cells} checks (spec evaluator + interpreted formulas vs the Python numbers), ${bad} differences`);
process.exit(bad ? 1 : 0);
