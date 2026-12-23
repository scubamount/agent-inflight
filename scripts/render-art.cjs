// Optional link preview. Run with Node and Playwright from the repository root.
const {chromium} = require('playwright');
const {resolve} = require('node:path');
const {pathToFileURL} = require('node:url');

async function render() {
  const browser = await chromium.launch({executablePath: process.env.CHROME});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:630}, reducedMotion:'reduce'});
    await page.goto(pathToFileURL(resolve('docs/index.html')).href);
    await page.addStyleTag({content: `
      body {height:630px;overflow:hidden;border-bottom:10px solid var(--sc-accent)}
      header {min-height:0;padding:38px 57px 0;border:0}
      .brand {gap:14px;font-size:32px}.brand img {width:64px;height:64px}
      header nav,footer,main > :not(.hero),.actions {display:none}
      .hero {grid-template-columns:524px 565px;padding:12px 0 0 60px}
      .hero figure {margin:0}
      h1 {margin-bottom:28px;font-size:80px}
      .intro {max-width:484px;font-size:24px;line-height:1.4}`});
    await page.evaluate(() => document.fonts.ready.then(() => true));
    await page.screenshot({path:'docs/share.png'});
  } finally {
    await browser.close();
  }
}
render().catch(error => {console.error(error);process.exitCode = 1;});
