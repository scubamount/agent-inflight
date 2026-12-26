// Optional link preview. Run with Node and Playwright from the repository root.
const {chromium} = require('playwright');
const {createHash} = require('node:crypto');
const {copyFileSync, readFileSync, writeFileSync} = require('node:fs');
const {join, resolve} = require('node:path');

async function render() {
  const browser = await chromium.launch({executablePath: process.env.CHROME});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:630}, reducedMotion:'reduce'});
    // The lines under the plane are a module, and a page from disk cannot load one. This address serves docs/ and needs no network.
    await page.route('http://page.test/**', route => route.fulfill({path:join(resolve('docs'), new URL(route.request().url()).pathname)}));
    await page.goto('http://page.test/index.html');
    // A link preview is small, so it has the plane, the headline and three large notes.
    await page.addStyleTag({content: `
      body {height:630px;overflow:hidden}
      header {position:absolute;z-index:3;min-height:0;padding:36px 0 0 52px;border:0}
      .brand {gap:14px;font-size:32px}.brand img {width:64px;height:64px}
      header nav,.ask {display:none}
      .hero {--sc-gutter:54px;--band:74px;--headline:114px;min-height:630px}
      .hero h1 {margin-bottom:34px}
      #flight {--nose:22px}
      .hoist {padding-block:24px}.hoist svg {width:40px}
      #labels text {font-size:calc(24*var(--px))}`});
    await page.evaluate(() => document.fonts.ready.then(measure));
    // The last thing to arrive is the lines.
    await page.waitForFunction(() => {
      const cells = lines.getContext('2d').getImageData(0, 0, lines.width, lines.height).data;
      return cells.some((value, i) => i % 4 === 3 && value);
    });
    await page.screenshot({path:'docs/share.png'});
    // Whoever shows a link preview keeps the picture by its address, so a new picture gets a new name, here and in the page.
    const name = `share-${createHash('sha256').update(readFileSync('docs/share.png')).digest('hex').slice(0, 12)}.png`;
    copyFileSync('docs/share.png', `docs/${name}`);
    writeFileSync('docs/index.html', readFileSync('docs/index.html', 'utf8').replace(/share(?:-[0-9a-f]{12})?\.png/g, name));
  } finally {
    await browser.close();
  }
}
render().catch(error => {console.error(error);process.exitCode = 1;});
