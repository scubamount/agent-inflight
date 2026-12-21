// Optional artwork export. Run with Node and Playwright from the repository root.
const {chromium} = require('playwright');
const {resolve} = require('node:path');
const {pathToFileURL} = require('node:url');

async function render() {
  const browser = await chromium.launch({executablePath: process.env.CHROME});
  try {
    const page = await browser.newPage();
    await page.goto(pathToFileURL(resolve('docs/index.html')).href);
    await page.addStyleTag({content: `
      header,main {width:90%} header {height:104px;border:0}
      .brand {font-size:32px;gap:16px}.brand svg {width:48px}
      header nav,footer,main section:not(.hero),.hero .actions {display:none}
      .hero {padding:0;grid-template-columns:47% 53%}
      h1 {font-size:78px}.intro {font-size:22px;max-width:35ch}
      @media(max-height:400px){
        header {height:0;position:relative;top:70px}
        h1 {font-size:68px;margin:55px 0 0}.intro {display:none}
        .hero {grid-template-columns:58% 42%;height:380px}
      }`});
    for (const [name, height] of [['share',630],['banner',380]]) {
      await page.setViewportSize({width:1200,height});
      await page.screenshot({path:`docs/${name}.png`});
    }
    await page.setViewportSize({width:180,height:180});
    await page.evaluate(() => document.body.replaceChildren(document.querySelector('.brand svg')));
    await page.addStyleTag({content:'body>svg {padding:25px;width:180px;height:180px}'});
    await page.screenshot({path:'docs/touch.png'});
  } finally {
    await browser.close();
  }
}
render().catch(error => {console.error(error);process.exitCode = 1;});
