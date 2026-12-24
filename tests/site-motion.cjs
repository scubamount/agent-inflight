// Optional browser check. Uses the same Playwright installation as scripts/render-art.cjs.
const {strict: assert} = require('node:assert');
const {pathToFileURL} = require('node:url');
const {join, resolve} = require('node:path');
const {chromium} = require('playwright');

const url = pathToFileURL(resolve('docs/index.html')).href;
// The page measures the scene again when its fonts arrive.
async function open(page, address = url) {
  await page.goto(address);
  await page.evaluate(() => document.fonts.ready.then(() => true));
}
// A page from disk cannot load modules. This address serves docs/ and needs no network.
async function serve(page) {
  await page.route('http://page.test/**', route => route.fulfill({path:join(resolve('docs'), new URL(route.request().url()).pathname)}));
  await open(page, 'http://page.test/index.html');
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
    window.scrollTo({top:innerHeight * .3, behavior:'instant'});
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
  for (const extra of [50,42,50]) {
    // The scene grows with the window, so look for the window that leaves this room.
    for (let height = 0, next = 700; next !== height;) {
      height = next;
      await page.setViewportSize({width,height});
      next = extra + await page.locator('#demo').evaluate(stage => stage.offsetHeight);
    }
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

// The page comes to rest softly at both ends. With less motion it simply ends.
async function checkEnds(browser) {
  const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'no-preference'});
  await serve(page);
  await page.waitForFunction(() => document.querySelector('.sc-crew.live'));
  // How far the first and the last block are from their place at rest, with this much scroll left.
  const left = (end, scroll) => page.evaluate(async ([end, scroll]) => {
    const all = document.documentElement.scrollHeight - innerHeight;
    window.scrollTo({top:end ? all - scroll : scroll, behavior:'instant'});
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return end ? document.querySelector('body > footer').getBoundingClientRect().bottom - innerHeight : -document.querySelector('body > header').getBoundingClientRect().top;
  }, [end, scroll]);
  for (const end of [false, true]) {
    const name = end ? 'end' : 'top';
    assert.ok(Math.abs(await left(end, 0)) < 1, `the page stands at its ${name}`);
    const [near, far, before, more] = [await left(end, 120), await left(end, 240), await left(end, 600), await left(end, 700)];
    assert.ok(near > 15 && near < 50 && far < 130, `slower and slower at the ${name}: ${near} and ${far}`);
    assert.ok(Math.abs(more - before - 100) < 1, `as fast as the scroll before the ${name}`);
  }
  await page.emulateMedia({reducedMotion:'reduce'});
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).paddingBlock), '0px');
  assert.ok(Math.abs(await left(false, 120) - 120) < 1);
  await page.close();
  console.log('PASS soft stop at both ends');
}

// A block that the reader can see does not fade out, and a control with focus is not hidden.
async function checkReveals(browser) {
  for (const [width,height] of [[1512,861],[1440,900],[1280,720],[430,932]]) {
    const page = await browser.newPage({viewport:{width,height}, reducedMotion:'no-preference'});
    await page.addInitScript(() => {
      const seen = new Map();
      window.faded = [];
      requestAnimationFrame(function watch() {
        for (const block of document.querySelectorAll('.split > *, .split > div > *')) {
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

// The lines of the plane, when they stand still: how many cells of them lie on each of these parts.
async function lines(page, y) {
  return page.evaluate(async top => {
    window.scrollTo({top, behavior:'instant'});
    for (let last, now = ''; now !== last;) {
      last = now;
      await new Promise(done => setTimeout(done, 150));
      now = JSON.stringify(flow);
    }
    const canvas = document.querySelector('#drip');
    const {left, top:start, width, height} = canvas.getBoundingClientRect();
    // A column of the lines is wider than a row is high.
    const [across, along] = [width / canvas.width, height / canvas.height];
    const covered = (parts, channel = 3, above = 0) => [...document.querySelectorAll(parts)].reduce((sum, part) => {
      const box = part.getBoundingClientRect();
      if (!box.width) return sum;
      const cells = canvas.getContext('2d').getImageData((box.left - left) / across, (box.top - start) / along, box.width / across, box.height / along).data;
      return sum + cells.filter((value, i) => i % 4 === channel && value > above).length;
    }, 0);
    return {all:covered('#drip'), small:covered('.intro, .actions a, #labels text'), bright:covered('.intro, .actions a', 0, 200), next:covered('#pickup-title'), rest:covered('#pickup > :not(h2)')};
  }, y);
}

// The first screen: a print of the plane, lines that hang from it, and nothing on small words or in the way of the pointer.
async function checkPicture(browser) {
  for (const [width,height] of [[1440,900],[1024,768],[768,1024],[390,844],[320,568]]) {
    const page = await browser.newPage({viewport:{width,height}, reducedMotion:'no-preference'});
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await serve(page);
    await page.waitForFunction(() => pour && !unfolding);
    const hero = await page.locator('.hero').evaluate(el => el.offsetHeight);
    const before = await lines(page, 0);
    assert.ok(before.all > 30 && !before.small && !before.next, `lines at rest at ${width}x${height}: ${JSON.stringify(before)}`);
    // The nose of the plane is free: there is canvas between the picture and the flags.
    const air = await page.evaluate(() => {
      const band = document.querySelector('.hoist').getBoundingClientRect().left;
      return Math.min(...['#picture','#drip'].map(id => band - document.querySelector(id).getBoundingClientRect().right));
    });
    assert.ok(air >= 8, `${air} px between the picture and the flags at ${width}x${height}`);
    const hit = await page.locator('#mark').evaluate(el => {
      const box = el.getBoundingClientRect();
      return document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2).closest('canvas, svg, figure');
    });
    assert.equal(hit, null, 'the pointer goes through the picture');
    for (const link of await page.locator('.actions a').all()) await link.click({trial:true});
    const middle = await lines(page, hero * .5);
    assert.ok(middle.all > before.all && middle.next && !middle.rest, `lines over the next headline at ${width}x${height}: ${JSON.stringify(middle)}`);
    // On a tall screen the lines cross the small text. They pass behind it, in carbon.
    assert.equal(middle.bright, 0, `Flame on small text at ${width}x${height}`);
    if (await page.evaluate(() => place.tall)) {
      // The button looks the same without the lines. Its outer pixels do not count: they can be part of the page.
      const box = await page.locator('.actions .button').boundingBox();
      const clip = {x:Math.ceil(box.x) + 1, y:Math.ceil(box.y) + 1, width:Math.floor(box.width) - 3, height:Math.floor(box.height) - 3};
      const show = value => page.locator('#drip').evaluate((canvas, value) => { canvas.style.visibility = value; }, value);
      const over = await page.screenshot({clip});
      await show('hidden');
      assert.ok(over.equals(await page.screenshot({clip})), `a line in front of the button at ${width}x${height}`);
      await show('');
    }
    assert.equal((await lines(page, hero)).all, 0, 'the lines let go');
    assert.deepEqual(await lines(page, 0), before, 'and hang again');
    assert.deepEqual(errors, []);
    await page.close();
  }
  const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'reduce'});
  await serve(page);
  await page.waitForFunction(() => pour);
  const still = await lines(page, 0);
  assert.ok(still.all && !still.small);
  assert.deepEqual(await lines(page, 400), still, 'with less motion the lines stand still');
  await page.locator('.sc-crew.live').waitFor({timeout:2500});
  await open(page);
  assert.deepEqual(await page.evaluate(() => [!!document.querySelector('.hero.printed'), !!pour, !!document.querySelector('.sc-crew.live')]), [true,false,false], 'from disk the picture has no lines, and the crew is a still print');
  await page.close();
  console.log('PASS picture, lines and pointer on the first screen, and the page from disk');
}

// In a short window, such as a phone on its side, the first screen still has its words and its main action.
async function checkShort(browser) {
  for (const [width,height] of [[844,390],[667,375],[640,360],[720,450],[932,430],[960,500]]) {
    const page = await browser.newPage({viewport:{width,height}, reducedMotion:'reduce'});
    await serve(page);
    await page.waitForFunction(() => pour && !unfolding);
    const inside = await page.evaluate(() => ['.intro','.button','#headline'].filter(part => document.querySelector(part).getBoundingClientRect().bottom > innerHeight + 1));
    assert.deepEqual(inside, [], `below the window at ${width}x${height}`);
    const {all, small} = await lines(page, 0);
    assert.ok(all && !small, `lines at ${width}x${height}: ${all}, on small text: ${small}`);
    await page.close();
  }
  console.log('PASS words and main action in short windows');
}

// A finger leaves nothing lit: a colour that a pointer gives does not stay after a tap.
async function checkTap(browser) {
  const page = await browser.newPage({viewport:{width:390,height:844}, hasTouch:true, isMobile:true, reducedMotion:'reduce'});
  await open(page);
  await page.addStyleTag({content:'*{transition:none!important}'});
  for (const part of ['.hero .button','.actions a:not(.button)','#fly','.step','.replay-log summary','#setup-prompt .copy','.questions summary']) {
    const control = page.locator(part).first();
    const look = () => control.evaluate(el => { const {color, backgroundColor, borderColor} = getComputedStyle(el); return [color, backgroundColor, borderColor].join(); });
    const before = await look();
    await control.tap();
    assert.equal(await look(), before, `${part} after a tap`);
  }
  await page.close();
  console.log('PASS controls after a tap');
}

// The file that the plane lands in is a print. Its last line is written while the plane arrives.
async function checkFile(browser) {
  const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'no-preference'});
  await open(page);
  const flame = () => page.evaluate(() => {
    const canvas = document.querySelector('#file');
    const cells = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
    // The rows of the last line: 146 to 160 of the 234 units of the drawing.
    const row = cells.length / 4 / canvas.width;
    const unit = landing.getBoundingClientRect().height / 234 / (canvas.getBoundingClientRect().height / row);
    let sum = 0;
    for (let i = Math.round(146 * unit) * canvas.width; i < Math.round(160 * unit) * canvas.width; i++) sum += cells[i * 4] > 200 && cells[i * 4 + 2] < 100;
    return sum;
  });
  const settle = share => page.evaluate(async share => {
    window.scrollTo({top:scrollY + landing.getBoundingClientRect().bottom - innerHeight * share, behavior:'instant'});
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return landing.dataset.landed;
  }, share);
  assert.equal(await settle(.85), 'false');
  const before = await flame();
  assert.equal(await settle(.6), 'true');
  assert.ok(await flame() > before + 50, 'the last line of the file');
  await page.close();
  console.log('PASS the task is written into the file');
}

// On paper the drawings and the still crew stand there, because a canvas keeps the size of the window.
async function checkPaper(browser) {
  const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'reduce'});
  await serve(page);
  await page.locator('.sc-crew.live').waitFor({timeout:2500});
  await page.emulateMedia({media:'print'});
  assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll('canvas')].filter(canvas => canvas.getClientRects().length).length), 0);
  assert.deepEqual(await page.evaluate(() => ['#airframe','#blueprint','#file-front'].map(id => getComputedStyle(document.querySelector(id)).visibility)), Array(3).fill('visible'));
  assert.notEqual(await page.locator('.sc-crew').evaluate(crew => getComputedStyle(crew, '::before').display), 'none');
  // The window gave the crew another number of columns than this paper needs.
  for (const [width, drawn, columns, second] of [[1440,3,6,'none'],[650,6,3,'block']]) {
    await page.setViewportSize({width,height:900});
    const paper = await page.locator('.sc-crew').evaluate((crew, drawn) => {
      crew.style.setProperty('--n', drawn);
      return [getComputedStyle(crew).gridTemplateColumns.split(' ').length, getComputedStyle(crew, '::after').display];
    }, drawn);
    assert.deepEqual(paper, [columns, second], `crew on paper of ${width} px`);
  }
  await page.close();
  console.log('PASS drawings and still crew on paper');
}

// In high contrast the drawing itself stands there. The headline and the notes look the same without the sheets: nothing covers them or lies behind them.
async function checkContrast(browser) {
  for (const [width,height] of [[1440,900],[768,1024],[390,844],[320,568]]) {
    const page = await browser.newPage({viewport:{width,height}, forcedColors:'active', reducedMotion:'reduce'});
    await open(page);
    const parts = await page.evaluate(() => {
      const {left, top} = hero.getBoundingClientRect();
      const start = title.getBoundingClientRect().left;
      return [
        ...Array.from(document.querySelectorAll('#labels text'), note => [note.textContent, note.getBoundingClientRect().toJSON()]),
        ...words.map(({right, middle, size}) => ['the headline', {x:start, y:top + middle - size * .36, width:left + right - start, height:size * .72}]),
      ].map(([name, {x, y, width, height}]) => ({name, clip:{x, y, width, height}}));
    });
    assert.ok(parts.length > 4);
    const seen = [];
    for (const {clip} of parts) seen.push(await page.screenshot({clip}));
    await page.addStyleTag({content:'.hero:after,#stack{display:none!important}'});
    for (const [i, {name, clip}] of parts.entries()) assert.ok(seen[i].equals(await page.screenshot({clip})), `${name} in high contrast at ${width}x${height}`);
    await page.close();
  }
  console.log('PASS headline and notes in high contrast');
}

// The name on the last screen runs from margin to margin.
async function checkName(browser) {
  const page = await browser.newPage({reducedMotion:'reduce'});
  await open(page);
  for (const width of [320,375,768,1024,1440,1920]) {
    await page.setViewportSize({width,height:800});
    const [gap, left, right] = await page.locator('.sc-name').evaluate(name => {
      const range = document.createRange();
      range.selectNodeContents(name);
      const box = range.getBoundingClientRect();
      return [parseFloat(getComputedStyle(name).paddingLeft), box.left, document.documentElement.clientWidth - box.right];
    });
    assert.ok(Math.abs(left - gap) < 2 && Math.abs(right - gap) < 12, `margins of the name at ${width}px: ${gap}, ${left}, ${right}`);
  }
  await page.close();
  console.log('PASS name on the last screen from 320 to 1920 px');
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
    await checkPicture(browser);
    await checkEnds(browser);
    await checkShort(browser);
    await checkTap(browser);
    await checkFile(browser);
    await checkPaper(browser);
    await checkContrast(browser);
    await checkName(browser);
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
