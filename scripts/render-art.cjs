// Optional link preview. Run with Node and Playwright from the repository root.
const {chromium} = require('playwright');
const {join, resolve} = require('node:path');

async function render() {
  const browser = await chromium.launch({executablePath: process.env.CHROME});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:630}, reducedMotion:'reduce'});
    // The lines under the plane are a module, and a page from disk cannot load one. This address serves docs/ and needs no network.
    await page.route('http://page.test/**', route => route.fulfill({path:join(resolve('docs'), new URL(route.request().url()).pathname)}));
    await page.goto('http://page.test/index.html');
    await page.addStyleTag({content: `
      body {height:630px;overflow:hidden}
      header {position:absolute;z-index:1;min-height:0;padding:36px 0 0 52px;border:0}
      .brand {gap:14px;font-size:32px}.brand img {width:64px;height:64px}
      header nav,.actions {display:none}
      .hero {--sc-gutter:54px;--band:74px;--headline:126px;--ask:400px;--body:23px;min-height:630px}
      .hero h1 {margin-bottom:34px}
      .ask {margin-top:126px}
      .intro {line-height:1.36}
      #flight {--nose:22px}
      .hoist {padding-block:24px}.hoist svg {width:40px}
      #labels text {font-size:calc(17*var(--px))}`});
    await page.evaluate(() => document.fonts.ready.then(measure));
    // The last thing to arrive is the lines.
    await page.waitForFunction(() => {
      const cells = lines.getContext('2d').getImageData(0, 0, lines.width, lines.height).data;
      return cells.some((value, i) => i % 4 === 3 && value);
    });
    await page.screenshot({path:'docs/share.png'});
  } finally {
    await browser.close();
  }
}
render().catch(error => {console.error(error);process.exitCode = 1;});
