#!/usr/bin/env node
// Checks diagrams in svg/ against SVG-STYLE.md and renders each one in light and dark mode.
//
// Usage: node svgcheck.cjs [--out DIR] [file.svg ...]
//   No files: checks every svg/*.svg. PNGs go to DIR (default: <os tmpdir>/svgcheck).
//   Exit code 1 if any file has an issue.
// Browser: puppeteer's bundled Chrome, or the binary named by PUPPETEER_EXECUTABLE_PATH.

const fs = require('fs');
const os = require('os');
const path = require('path');
const puppeteer = require('puppeteer');

const SVG_DIR = path.resolve(__dirname, '..');
const REFERENCE = 'example.svg';          // visual reference; exempt from the shared-style check
const TEMPLATE = 'sno.svg';               // source of the shared <style>/<defs> block
const SHARED_HEAD = /  <style>[\s\S]*?<\/defs>/;

function parseArgs(argv) {
  const args = { out: path.join(os.tmpdir(), 'svgcheck'), files: [] };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--out') args.out = path.resolve(argv[++i]);
    else args.files.push(path.resolve(argv[i]));
  }
  if (!args.files.length) {
    args.files = fs.readdirSync(SVG_DIR).filter(f => f.endsWith('.svg')).sort().map(f => path.join(SVG_DIR, f));
  }
  return args;
}

// Runs in the page: well-formedness, root attributes, and text placement.
function inspect(source) {
  const out = [];
  const doc = new DOMParser().parseFromString(source, 'image/svg+xml');
  const err = doc.querySelector('parsererror');
  if (err) {
    const msg = err.textContent.match(/error on line .*?(?=Below is|$)/s);
    return [`XML parse error: ${(msg ? msg[0] : err.textContent).trim()}`];
  }

  const root = doc.documentElement;
  const vb = (root.getAttribute('viewBox') || '').split(/\s+/).map(Number);
  if (vb.length !== 4) out.push('missing viewBox');
  else if (root.getAttribute('width') !== String(vb[2]) || root.getAttribute('height') !== String(vb[3])) {
    out.push(`width/height (${root.getAttribute('width')}x${root.getAttribute('height')}) do not match viewBox ${vb[2]}x${vb[3]}`);
  }
  if (!root.querySelector('title#title')) out.push('missing <title id="title">');
  if (!root.querySelector('desc#desc')) out.push('missing <desc id="desc">');
  if (root.getAttribute('aria-labelledby') !== 'title desc') out.push('aria-labelledby is not "title desc"');

  // Measure in the live document so fonts and CSS apply.
  const svg = document.documentElement;
  const [, , W, H] = vb;
  const rects = [...svg.querySelectorAll('rect')].map(r => r.getBBox())
    .filter(b => !(b.width >= W - 2 && b.height >= H - 2));          // skip the canvas background
  const texts = [...svg.querySelectorAll('text')].map(t => ({ s: t.textContent, b: t.getBBox() }));
  const inside = (p, r) => p.x >= r.x && p.x <= r.x + r.width && p.y >= r.y && p.y <= r.y + r.height;

  for (const { s, b } of texts) {
    if (b.x < 0 || b.y < 0 || b.x + b.width > W || b.y + b.height > H) out.push(`off-canvas: "${s}"`);
    // smallest rect containing the text's left-middle point is its host card or panel
    const anchor = { x: b.x + 1, y: b.y + b.height / 2 };
    const host = rects.filter(r => inside(anchor, r)).sort((a, c) => a.width * a.height - c.width * c.height)[0];
    if (host && b.x + b.width > host.x + host.width - 2) {
      out.push(`overflows its box by ${Math.ceil(b.x + b.width - host.x - host.width + 2)}px: "${s}"`);
    }
  }
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length; j++) {
      const a = texts[i].b, c = texts[j].b;
      const ox = Math.min(a.x + a.width, c.x + c.width) - Math.max(a.x, c.x);
      const oy = Math.min(a.y + a.height, c.y + c.height) - Math.max(a.y, c.y);
      if (ox > 1 && oy > 2) out.push(`text overlap: "${texts[i].s}" / "${texts[j].s}"`);
    }
  }
  return out;
}

(async () => {
  const { out, files } = parseArgs(process.argv.slice(2));
  fs.mkdirSync(out, { recursive: true });

  const templatePath = path.join(SVG_DIR, TEMPLATE);
  const sharedHead = fs.existsSync(templatePath) ? (fs.readFileSync(templatePath, 'utf8').match(SHARED_HEAD) || [])[0] : null;

  const browser = await puppeteer.launch({ headless: true });
  const page = await browser.newPage();
  let failed = 0;

  for (const file of files) {
    const name = path.basename(file, '.svg');
    const source = fs.readFileSync(file, 'utf8');
    const issues = [];

    if (sharedHead && path.basename(file) !== REFERENCE && path.basename(file) !== TEMPLATE) {
      const head = (source.match(SHARED_HEAD) || [])[0];
      if (head !== sharedHead) issues.push(`<style>/<defs> differ from ${TEMPLATE}`);
    }

    for (const scheme of ['light', 'dark']) {
      await page.emulateMediaFeatures([{ name: 'prefers-color-scheme', value: scheme }]);
      await page.goto('file://' + file);
      if (scheme === 'light') issues.push(...await page.evaluate(inspect, source));
      const svg = await page.$('svg');
      if (svg) await svg.screenshot({ path: path.join(out, `${name}-${scheme}.png`) });
    }

    if (issues.length) failed++;
    console.log(issues.length ? `${name}: FAIL\n  ${issues.join('\n  ')}` : `${name}: OK`);
  }

  await browser.close();
  console.log(`\n${files.length - failed}/${files.length} OK · renders in ${out}`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e.message); process.exit(2); });
