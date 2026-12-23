// Optional browser check. Uses the same Playwright installation as scripts/render-art.cjs.
const {strict: assert} = require('node:assert');
const {pathToFileURL} = require('node:url');
const {resolve} = require('node:path');
const {chromium} = require('playwright');

const url = pathToFileURL(resolve('docs/index.html')).href;
// The page measures the scene again when its fonts arrive.
async function open(page) {
  await page.goto(url);
  await page.evaluate(() => document.fonts.ready.then(() => true));
}
async function at(page, progress) {
  return page.evaluate(async p => {
    const track = document.querySelector('#journey');
    const stage = document.querySelector('#demo');
    const top = parseFloat(getComputedStyle(stage).top);
    const start = track.getBoundingClientRect().top + scrollY - top;
    window.scrollTo({top:start + (track.offsetHeight - stage.offsetHeight) * p, behavior:'instant'});
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    const box = stage.getBoundingClientRect();
    return {
      visible: box.top >= -1 && box.bottom <= innerHeight + 1,
      owner: document.querySelector('#who').textContent,
      rev: document.querySelector('#rev').textContent,
      count: document.querySelector('#count').textContent,
      x: document.querySelector('#courier').getBoundingClientRect().x,
      overflow: document.documentElement.scrollWidth > innerWidth,
    };
  }, progress);
}

async function check(browser, width, height) {
  const page = await browser.newPage({viewport:{width,height}, reducedMotion:'no-preference'});
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  await open(page);
  assert.equal(await page.locator('#journey').count(), 1, 'missing scroll-driven handoff');
  assert.match(await page.innerText('.intro'), /automatically/i);
  assert.equal(await page.locator('.hero .button').getAttribute('href'), '#install');
  assert.match(await page.innerText('#pickup'), /uncommitted: 1 untracked/);
  assert.match(await page.innerText('#pickup'), /no .*task entry/i);
  await page.waitForFunction(() => getComputedStyle(document.querySelector('#demo')).position === 'sticky', null, {timeout:2500});
  const folded = await page.evaluate(async () => {
    const wing = document.querySelector('#airframe');
    const y = () => wing.transform.baseVal.consolidate()?.matrix.f || 0;
    const before = y();
    window.scrollTo({top:document.querySelector('#flight').getBoundingClientRect().top, behavior:'instant'});
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return y() > before;
  });
  assert.ok(folded, 'the hero folds as it leaves');
  const start = await at(page, 0);
  const moving = await at(page, .25);
  const sent = await at(page, .55);
  await at(page, .7);
  const retry = await page.locator('#old-copy').boundingBox();
  const refused = await at(page, .95);
  const blocked = await page.locator('#old-copy').boundingBox();
  assert.ok(retry.x < blocked.x && blocked.x + blocked.width < sent.x);
  assert.ok([start,moving,sent,refused].every(frame => frame.visible && !frame.overflow));
  assert.ok(start.x < moving.x && moving.x < sent.x);
  assert.deepEqual([start.owner, sent.owner, refused.owner], ['build-7','review-3','review-3']);
  assert.deepEqual([start.rev, sent.rev, refused.rev], ['1','2','2']);
  assert.match(await page.textContent('#feedback'), /refused/i);
  assert.equal((await at(page,.55)).count, '2 / 3');
  assert.match(await page.innerText('#feedback'), /brief.*Review the diff/);
  assert.equal((await at(page,0)).count, '1 / 3');
  assert.equal((await at(page,1)).count, '3 / 3');
  await page.locator('.step').press('Enter');
  await page.waitForFunction(() => document.querySelector('#count').textContent === '1 / 3');
  await page.locator('#install').scrollIntoViewIfNeeded();
  assert.equal(await page.locator('.host:visible').getAttribute('data-name'), 'Claude Code');
  assert.ok(await page.locator('#setup-prompt .copy').isVisible());
  assert.match(await page.innerText('#verify'), /before .*tools/i);
  await page.locator('#verify a').click();
  await page.locator('#connection p').waitFor({state:'visible',timeout:2500});
  await page.getByRole('button', {name:'Codex',exact:true}).click();
  await page.evaluate(() => window.scrollTo({top:document.body.scrollHeight,behavior:'instant'}));
  await page.waitForFunction(() => document.querySelector('#landing').dataset.landed === 'true', null, {timeout:2500});
  assert.equal(await page.locator('.host:visible').getAttribute('data-name'), 'Codex');
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`PASS ${width}x${height}: forward, reverse, fast jump, keyboard, setup, landing`);
}

async function checkResize(browser) {
  const width = 1440;
  const page = await browser.newPage({viewport:{width,height:900}, reducedMotion:'no-preference'});
  await open(page);
  const height = await page.locator('#journey.guided #demo').evaluate(stage => stage.offsetHeight);
  for (const extra of [50,42,50]) {
    await page.setViewportSize({width,height:height + extra});
    const states = await page.evaluate(async () => {
      await new Promise(done => requestAnimationFrame(done));
      const track = document.querySelector('#journey');
      return Array.from({length:4}, () => {
        window.dispatchEvent(new Event('resize'));
        return track.classList.contains('guided');
      });
    });
    assert.deepEqual(states, Array(4).fill(extra === 50), `resize with ${extra}px spare`);
    if (extra === 50) assert.ok((await at(page,.5)).visible, 'fitting stage stays fully visible');
  }
  await page.close();
  console.log('PASS stable resize at +42px and visible guided stage at +50px');
}

// A block that the reader can see does not fade out, and a control with focus is not hidden.
async function checkReveals(browser) {
  for (const [width,height] of [[1512,861],[1440,900],[1280,720],[430,932]]) {
    const page = await browser.newPage({viewport:{width,height}, reducedMotion:'no-preference'});
    await page.addInitScript(() => {
      const seen = new Map();
      window.faded = [];
      requestAnimationFrame(function watch() {
        for (const block of document.querySelectorAll('.split > div > *, .split > figure')) {
          const {top,bottom,height} = block.getBoundingClientRect();
          if (!height || top > innerHeight - 4 || bottom < 4) continue;
          const opacity = +getComputedStyle(block).opacity;
          const most = seen.get(block) || 0;
          if (opacity < most - .02) window.faded.push(block.textContent.trim().slice(0,30));
          seen.set(block, Math.max(opacity, most));
        }
        requestAnimationFrame(watch);
      });
    });
    await open(page);
    for (let turn = 0; turn < 24; turn++) {
      await page.mouse.wheel(0,60);
      await page.waitForTimeout(30);
    }
    assert.deepEqual([...new Set(await page.evaluate(() => window.faded))], [], `blocks that fade out at ${width}x${height}`);
    await page.close();
  }
  const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'no-preference'});
  await open(page);
  // Each stop must be at rest, or the next scroll starts from another place.
  await page.addStyleTag({content:'html {scroll-behavior:auto}'});
  const last = page.locator('footer a').last();
  let stops = 0;
  do {
    await page.keyboard.press('Tab');
    await page.waitForFunction(() => {
      let opacity = 1;
      for (let el = document.activeElement; el; el = el.parentElement) opacity *= getComputedStyle(el).opacity;
      return opacity > .99;
    }, null, {timeout:2500});
  } while (++stops < 60 && !await last.evaluate(el => el === document.activeElement));
  assert.ok(stops > 20 && stops < 60, `the Tab key reaches the last link, ${stops} stops`);
  await page.close();
  console.log('PASS reveals and keyboard focus');
}

async function checkWidths(browser) {
  const page = await browser.newPage({reducedMotion:'reduce'});
  await open(page);
  const wide = [];
  for (let width = 320; width <= 430; width++) {
    await page.setViewportSize({width,height:800});
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) wide.push(width);
  }
  assert.deepEqual(wide, [], 'widths that scroll sideways');
  await page.close();
  console.log('PASS every phone width from 320 to 430 px');
}

async function main() {
  const browser = await chromium.launch({executablePath:process.env.CHROME});
  try {
    await checkResize(browser);
    await checkReveals(browser);
    await checkWidths(browser);
    // 1280x653 and 320x568 leave the least room around the scene.
    for (const size of [[1440,900],[1280,720],[1280,653],[390,844],[375,667],[320,640],[320,568]]) await check(browser,...size);
    const manual = await browser.newPage({viewport:{width:1280,height:800}});
    await open(manual);
    await manual.click('#fly');
    await manual.waitForFunction(() => document.querySelector('#count').textContent === '2 / 3', null, {timeout:3000});
    await manual.click('.step');
    await manual.waitForFunction(() => document.querySelector('#count').textContent === '3 / 3', null, {timeout:3000});
    await manual.setViewportSize({width:844,height:390});
    await manual.waitForFunction(() => !document.querySelector('#journey').classList.contains('guided'));
    await manual.click('.step');
    assert.equal(await manual.textContent('#count'), '1 / 3');
    await manual.close();
    console.log('PASS manual navigation and short viewport');
    for (const javaScriptEnabled of [false,true]) {
      const page = await browser.newPage({javaScriptEnabled,reducedMotion:'reduce'});
      await open(page);
      assert.notEqual(await page.locator('#demo').evaluate(el => getComputedStyle(el).position), 'sticky');
      assert.equal(await page.locator('.host:visible').count(), javaScriptEnabled ? 1 : 4);
      if (javaScriptEnabled) {
        await page.click('#fly');
        assert.equal(await page.textContent('#rev'), '2');
        await page.click('.step');
        assert.equal(await page.textContent('#count'), '3 / 3');
        assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
      }
      await page.click('summary');
      assert.match(await page.innerText('#commands'), /REFUSED/);
      await page.close();
    }
    console.log('PASS reduced motion and no JavaScript');
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error);process.exitCode = 1;});
