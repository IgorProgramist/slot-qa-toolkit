// Prints a local report HTML to an A4 PDF. Called by pdf.py: node pdf.mjs <report.html> <out.pdf>
import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { chromium } from 'playwright';

const [html, pdf] = process.argv.slice(2);
if (!html || !pdf || !existsSync(html)) {
  console.error('usage: node pdf.mjs <existing report.html> <out.pdf>');
  process.exit(2);
}
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.goto(pathToFileURL(html).href, { waitUntil: 'load' });
  // The defaults are Letter, no margin and no background colours.
  await page.pdf({ path: pdf, format: 'A4', printBackground: true, margin: { top: '14mm', bottom: '14mm', left: '12mm', right: '12mm' } });
} finally {
  await browser.close();
}
