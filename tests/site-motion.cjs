// Optional browser check. Requires Playwright and Chromium.
const { strict: assert } = require('node:assert');
const { pathToFileURL } = require('node:url');
const { join, resolve } = require('node:path');
const { chromium } = require('playwright');

const url = pathToFileURL(resolve('docs/index.html')).href;
// The page measures the scene again when its fonts arrive.
async function open(page, address = url) {
  await page.goto(address);
  await page.evaluate(() => document.fonts.ready.then(() => true));
}
// A page from disk cannot load modules. This address serves docs/ and needs no network.
async function serve(page) {
  await page.route('http://page.test/**', route => route.fulfill({ path: join(resolve('docs'), new URL(route.request().url()).pathname) }));
  await open(page, 'http://page.test/index.html');
}
// A place in the scene of the handoff: 0 where it comes to a stand, 1 where its way ends. A scene catches up with the scroll, and this lets it start there.
async function at(page, progress) {
  return page.evaluate(async p => {
    window.scrollTo({ top: scrollY + ahead(handoff) + handoff.way * p, behavior: 'instant' });
    // Everything counts as finished here, so the scene does not play on by itself.
    Object.assign(handoff, { goal: undefined, done: [[0, 1]] });
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    const stage = document.querySelector('.stage');
    const box = stage.getBoundingClientRect();
    return {
      // All of it is in the window, and the next part does not cover its lower end.
      visible: box.top >= -1 && box.bottom <= innerHeight + 1 && stage.contains(document.elementFromPoint(innerWidth / 2, box.bottom - 2)),
      owner: document.querySelector('#who').textContent,
      rev: document.querySelector('#rev').textContent,
      count: document.querySelector('#count').textContent,
      x: document.querySelector('#courier').getBoundingClientRect().x,
      overflow: document.documentElement.scrollWidth > innerWidth,
    };
  }, progress);
}

async function check(browser, width, height) {
  const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'no-preference' });
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  await open(page);
  assert.equal(await page.locator('#journey').count(), 1, 'missing scroll-driven handoff');
  assert.match(await page.innerText('.intro'), /owner/i);
  assert.equal(await page.locator('.hero .button').getAttribute('href'), '#install');
  assert.match(await page.innerText('#pickup'), /uncommitted: 1 untracked/);
  assert.match(await page.innerText('#pickup'), /no .*task entry/i);
  await page.waitForFunction(() => getComputedStyle(document.querySelector('#demo')).position === 'sticky', null, { timeout: 2500 });
  const folded = await page.evaluate(async () => {
    const wing = document.querySelector('#airframe');
    const y = () => wing.transform.baseVal.consolidate()?.matrix.f || 0;
    const before = y();
    window.scrollTo({ top: innerHeight * .3, behavior: 'instant' });
    poster.goal = undefined;
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return { closed: y() > before, held: poster.held, still: Math.abs(hero.getBoundingClientRect().top - poster.top) < 1 };
  });
  assert.ok(folded.closed, 'the sheets close with the scroll');
  assert.equal(folded.still, folded.held, 'the first screen stands still while they do');
  assert.equal(folded.held, height >= 620, 'the first screen holds from a window of 620 px');
  const start = await at(page, 0);
  const moving = await at(page, .3);
  const sent = await at(page, .52);
  await at(page, .66);
  const retry = await page.locator('#old-copy').boundingBox();
  const refused = await at(page, 1);
  const blocked = await page.locator('#old-copy').boundingBox();
  assert.ok(retry.x < blocked.x && blocked.x + blocked.width < sent.x);
  assert.ok([start, moving, sent, refused].every(frame => frame.visible && !frame.overflow));
  assert.ok(start.x < moving.x && moving.x < sent.x);
  assert.deepEqual([start.owner, sent.owner, refused.owner], ['build-7', 'review-3', 'review-3']);
  assert.deepEqual([start.rev, sent.rev, refused.rev], ['1', '2', '2']);
  const words = () => page.innerText('#acts [data-now]');
  assert.match(await words(), /refused/i);
  assert.equal((await at(page, .52)).count, '2 / 3');
  assert.match(await words(), /brief.*Review the diff/);
  // One step shows at a time, and a screen reader finds all three.
  assert.deepEqual(await page.evaluate(() => acts.map(act => getComputedStyle(act).opacity > .5)), [false, true, false]);
  assert.equal((await at(page, 0)).count, '1 / 3');
  assert.equal((await at(page, 1)).count, '3 / 3');
  await page.locator('.step').press('Enter');
  await page.waitForFunction(() => document.querySelector('#count').textContent === '1 / 3');
  await checkRecovery(page);
  await page.locator('#install').scrollIntoViewIfNeeded();
  await page.locator('#upgrade summary').press('Enter');
  assert.match(await page.innerText('#upgrade'), /before rebuilding/);
  assert.equal(await page.locator('.host:visible').getAttribute('data-name'), 'Claude Code');
  assert.ok(await page.locator('#setup-prompt .copy').isVisible());
  assert.match(await page.innerText('#verify'), /before .*tools/i);
  await page.locator('#verify a').click();
  await page.locator('#connection p').waitFor({ state: 'visible', timeout: 2500 });
  await page.getByRole('button', { name: 'Codex', exact: true }).click();
  await page.evaluate(() => window.scrollTo({ top: document.body.scrollHeight, behavior: 'instant' }));
  await page.waitForFunction(() => document.querySelector('#landing').dataset.landed === 'true', null, { timeout: 2500 });
  assert.equal(await page.locator('.host:visible').getAttribute('data-name'), 'Codex');
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`PASS ${width}x${height}: forward, reverse, fast jump, keyboard, setup, landing`);
}

async function checkRecovery(page) {
  const recovery = page.locator('#recovery');
  await recovery.scrollIntoViewIfNeeded();
  assert.match(await recovery.innerText(), /inflight inbox invoice rounding --json/);
  assert.match(await recovery.innerText(), /inflight pending 4e0028 --json/);
  assert.match(await recovery.innerText(), /Do not publish/);
  await recovery.locator('summary').press('Enter');
  assert.match(await recovery.innerText(), /steer 4e0028 .*--if-revision 2/);
  assert.ok(await recovery.locator('pre').evaluateAll(blocks =>
    blocks.every(block => block.scrollWidth <= block.clientWidth && block.getBoundingClientRect().right <= innerWidth)
  ));
}

async function checkResize(browser) {
  const width = 1440;
  const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: 'no-preference' });
  await open(page);
  for (const extra of [50, 42, 50]) {
    // The scene grows with the window, so look for the window that leaves this room.
    for (let height = 0, next = 700; next !== height;) {
      height = next;
      await page.setViewportSize({ width, height });
      // The stage is lower while it holds, because then only one step shows.
      next = extra + await page.locator('#journey').evaluate(box => {
        const was = box.classList.contains('guided');
        box.classList.add('guided');
        const { offsetHeight } = box.querySelector('.stage');
        box.classList.toggle('guided', was);
        return offsetHeight;
      });
    }
    const states = await page.evaluate(async () => {
      await new Promise(done => requestAnimationFrame(done));
      const track = document.querySelector('#journey');
      return Array.from({ length: 4 }, () => {
        window.dispatchEvent(new Event('resize'));
        return track.classList.contains('guided');
      });
    });
    assert.deepEqual(states, Array(4).fill(extra === 50), `resize with ${extra}px spare`);
    if (extra === 50) assert.ok((await at(page, .5)).visible, 'fitting stage stays fully visible');
  }
  await page.close();
  console.log('PASS stable resize at +42px and visible guided stage at +50px');
}

// At the top the first screen stands still, and the page comes to rest softly at its end. In a low window it does so at both ends. With less motion it simply ends.
async function checkEnds(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
  await serve(page);
  await page.waitForFunction(() => document.querySelector('.project-signs img'));
  // How far the first and the last block are from their place at rest, with this much scroll left.
  const left = (end, scroll) => page.evaluate(async ([end, scroll]) => {
    const all = document.documentElement.scrollHeight - innerHeight;
    window.scrollTo({ top: end ? all - scroll : scroll, behavior: 'instant' });
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return end ? document.querySelector('body > footer').getBoundingClientRect().bottom - innerHeight : -document.querySelector('body > header').getBoundingClientRect().top;
  }, [end, scroll]);
  // After 120 px it has moved between low and high, and after 240 px less than most.
  const soft = async (end, low, high, most) => {
    const name = `${end ? 'end' : 'top'} of a window of ${page.viewportSize().height} px`;
    assert.ok(Math.abs(await left(end, 0)) < 1, `the page stands at the ${name}`);
    const [near, far, before, more] = [await left(end, 120), await left(end, 240), await left(end, 600), await left(end, 700)];
    assert.ok(near > low && near < high && far < most, `slower and slower at the ${name}: ${near} and ${far}`);
    assert.ok(Math.abs(more - before - 100) < 1, `as fast as the scroll before the ${name}`);
  };
  await soft(true, 15, 50, 130);
  // The bar leaves with the scroll, and the picture stands until its way is over.
  const way = await page.evaluate(() => poster.way);
  for (const scroll of [0, 240, way, way + 120]) {
    assert.ok(Math.abs(await left(false, scroll) - scroll) < 1);
    assert.equal(await page.evaluate(() => hero.getBoundingClientRect().top), Math.min(0, way - scroll), 'the first screen leaves as soon as the fold is over');
  }
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).paddingTop), '0px');
  // After another size of the window the page first goes back to the place of the reader.
  const settled = () => page.waitForTimeout(450);
  await page.setViewportSize({ width: 1440, height: 600 });
  await page.waitForFunction(() => !poster.held);
  await settled();
  await soft(false, 30, 60, 160);
  await soft(true, 15, 60, 150);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await settled();
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).paddingBlock), '0px');
  assert.ok(Math.abs(await left(false, 120) - 120) < 1);
  await page.close();
  console.log('PASS first screen at rest, and soft stop at the ends');
}

// A block that the reader can see does not fade out, and a control with focus is not hidden.
async function checkReveals(browser) {
  for (const [width, height] of [[1512, 861], [1440, 900], [1280, 720], [430, 932]]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'no-preference' });
    await page.addInitScript(() => {
      const seen = new Map();
      window.faded = [];
      requestAnimationFrame(function watch() {
        for (const block of document.querySelectorAll('.split > *, .split > div > *')) {
          const { top, bottom, height } = block.getBoundingClientRect();
          if (!height || top > innerHeight - 4 || bottom < 4) continue;
          const opacity = +getComputedStyle(block).opacity;
          const most = seen.get(block) || 0;
          if (opacity < most - .02) window.faded.push(block.textContent.trim().slice(0, 30));
          seen.set(block, Math.max(opacity, most));
        }
        requestAnimationFrame(watch);
      });
    });
    await open(page);
    const ended = () => page.evaluate(() => scrollY >= document.documentElement.scrollHeight - innerHeight - 2);
    for (let turn = 0; turn < 300 && !await ended(); turn++) {
      await page.mouse.wheel(0, 100);
      await page.waitForTimeout(20);
    }
    assert.ok(await ended(), 'the wheel reaches the end of the page');
    assert.deepEqual([...new Set(await page.evaluate(() => window.faded))], [], `blocks that fade out at ${width}x${height}`);
    await page.close();
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
  await open(page);
  // Each stop must be at rest, or the next scroll starts from another place.
  await page.addStyleTag({ content: 'html {scroll-behavior:auto}' });
  const last = page.locator('footer a').last();
  let stops = 0;
  do {
    await page.keyboard.press('Tab');
    await page.waitForFunction(() => {
      let opacity = 1;
      for (let el = document.activeElement; el; el = el.parentElement) opacity *= getComputedStyle(el).opacity;
      return opacity > .99;
    }, null, { timeout: 2500 });
  } while (++stops < 60 && !await last.evaluate(el => el === document.activeElement));
  assert.ok(stops > 20 && stops < 60, `the Tab key reaches the last link, ${stops} stops`);
  await page.close();
  console.log('PASS reveals and keyboard focus');
}

// The lines of the plane, when they stand still: how many cells of them lie on each of these parts.
async function lines(page, y) {
  return page.evaluate(async top => {
    window.scrollTo({ top, behavior: 'instant' });
    Object.assign(poster, { goal: undefined, done: [[0, 1]] });
    for (let last, now = ''; now !== last;) {
      last = now;
      await new Promise(done => setTimeout(done, 150));
      now = JSON.stringify(flow);
    }
    const canvas = document.querySelector('#drip');
    const { left, top: start, width, height } = canvas.getBoundingClientRect();
    // A column of the lines is wider than a row is high.
    const [across, along] = [width / canvas.width, height / canvas.height];
    const covered = (parts, channel = 3, above = 0) => [...document.querySelectorAll(parts)].reduce((sum, part) => {
      const box = part.getBoundingClientRect();
      if (!box.width) return sum;
      const cells = canvas.getContext('2d').getImageData((box.left - left) / across, (box.top - start) / along, box.width / across, box.height / along).data;
      return sum + cells.filter((value, i) => i % 4 === channel && value > above).length;
    }, 0);
    return { all: covered('#drip'), small: covered('.intro, .actions a, #labels text'), bright: covered('.intro, .actions a', 0, 200), own: covered('#headline'), next: covered('#pickup-title'), rest: covered('#pickup .split > :not(h2)') };
  }, y);
}

// The first screen: a print of the plane, lines that hang from it, and nothing on small words or in the way of the pointer.
async function checkPicture(browser) {
  for (const [width, height] of [[1440, 900], [1024, 768], [768, 1024], [390, 844], [320, 568]]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'no-preference' });
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await serve(page);
    await page.waitForFunction(() => pour && pour.ready !== false && !unfolding);
    const hero = await page.locator('.hero').evaluate(el => el.offsetHeight);
    // The first screen holds, and then it leaves from here.
    const [held, leaves] = await page.evaluate(() => [poster.held, poster.held ? poster.way - poster.top : 0]);
    assert.equal(held, height >= 620);
    const before = await lines(page, 0);
    assert.ok(before.all > 30 && !before.small && !before.next, `lines at rest at ${width}x${height}: ${JSON.stringify(before)}`);
    // The nose of the plane is free: there is canvas between the picture and the flags.
    const air = await page.evaluate(() => {
      const band = document.querySelector('.hoist').getBoundingClientRect().left;
      return Math.min(...['#picture', '#drip'].map(id => band - document.querySelector(id).getBoundingClientRect().right));
    });
    assert.ok(air >= 8, `${air} px between the picture and the flags at ${width}x${height}`);
    const hit = await page.locator('#mark').evaluate(el => {
      const box = el.getBoundingClientRect();
      return document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2).closest('canvas, svg, figure');
    });
    assert.equal(hit, null, 'the pointer goes through the picture');
    for (const link of await page.locator('.actions a').all()) await link.click({ trial: true });
    if (held) {
      const [run, rest] = [await lines(page, leaves * .3), await lines(page, leaves * .95)];
      assert.ok(run.own > before.own + 100 && !run.bright, `lines over the headline at ${width}x${height}: ${JSON.stringify(run)}`);
      assert.equal(rest.all, 0, `clean words at the end of the first scene at ${width}x${height}`);
      assert.equal(await page.evaluate(() => down('airframe')), 73, 'the sheets are one plane');
    }
    const middle = await lines(page, leaves + hero * .5);
    assert.ok(middle.all > before.all && middle.next && !middle.rest, `lines over the next headline at ${width}x${height}: ${JSON.stringify(middle)}`);
    // On a tall screen the lines cross the small text. They pass behind it, in carbon.
    assert.equal(middle.bright, 0, `Flame on small text at ${width}x${height}`);
    if (await page.evaluate(() => place.tall)) {
      // The button looks the same without the lines. Its outer pixels do not count: they can be part of the page.
      const box = await page.locator('.actions .button').boundingBox();
      const clip = { x: Math.ceil(box.x) + 1, y: Math.ceil(box.y) + 1, width: Math.floor(box.width) - 3, height: Math.floor(box.height) - 3 };
      const show = value => page.locator('#drip').evaluate((canvas, value) => { canvas.style.visibility = value; }, value);
      const over = await page.screenshot({ clip });
      await show('hidden');
      assert.ok(over.equals(await page.screenshot({ clip })), `a line in front of the button at ${width}x${height}`);
      await show('');
    }
    assert.equal((await lines(page, leaves + hero)).all, 0, 'the lines let go');
    assert.deepEqual(await lines(page, 0), before, 'and hang again');
    assert.deepEqual(errors, []);
    await page.close();
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  await serve(page);
  await page.waitForFunction(() => pour && pour.ready !== false);
  const still = await lines(page, 0);
  assert.ok(still.all && !still.small);
  assert.deepEqual(await lines(page, 400), still, 'with less motion the lines stand still');
  await page.locator('.project-signs img').last().waitFor({ timeout: 2500 });
  await open(page);
  assert.deepEqual(await page.evaluate(() => [!!document.querySelector('.hero.printed'), !!pour, !!document.querySelector('.project-signs img')]), [true, false, true], 'from disk the picture has no lines and the signs still appear');
  await page.close();
  console.log('PASS picture, lines and pointer on the first screen, and the page from disk');
}

// In a short window, such as a phone on its side, the first screen still has its words and its main action.
async function checkShort(browser) {
  for (const [width, height] of [[844, 390], [667, 375], [640, 360], [720, 450], [932, 430], [960, 500]]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'reduce' });
    await serve(page);
    await page.waitForFunction(() => pour && pour.ready !== false && !unfolding);
    const inside = await page.evaluate(() => ['.intro', '.button', '#headline'].filter(part => document.querySelector(part).getBoundingClientRect().bottom > innerHeight + 1));
    assert.deepEqual(inside, [], `below the window at ${width}x${height}`);
    const { all, small } = await lines(page, 0);
    assert.ok(all && !small, `lines at ${width}x${height}: ${all}, on small text: ${small}`);
    await page.close();
  }
  console.log('PASS words and main action in short windows');
}

// A finger leaves nothing lit: a colour that a pointer gives does not stay after a tap.
async function checkTap(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, reducedMotion: 'reduce' });
  await open(page);
  await page.addStyleTag({ content: '*{transition:none!important}' });
  for (const part of ['.hero .button', '.actions a:not(.button)', '#fly', '.step', '.replay-log summary', '#setup-prompt .copy', '.questions summary']) {
    const control = page.locator(part).first();
    const look = () => control.evaluate(el => { const { color, backgroundColor, borderColor } = getComputedStyle(el); return [color, backgroundColor, borderColor].join(); });
    const before = await look();
    await control.tap();
    assert.equal(await look(), before, `${part} after a tap`);
  }
  await page.close();
  console.log('PASS controls after a tap');
}

// The file that the plane lands in is a print. Its last line is written while the plane arrives.
async function checkFile(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 600 }, reducedMotion: 'no-preference' });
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
    window.scrollTo({ top: scrollY + landing.getBoundingClientRect().bottom - innerHeight * share, behavior: 'instant' });
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return landing.dataset.landed;
  }, share);
  // In a low window the plane lands while the file goes up the window.
  assert.equal(await settle(.85), 'false');
  const before = await flame();
  assert.equal(await settle(.6), 'true');
  assert.ok(await flame() > before + 50, 'the last line of the file');
  // In other windows the file stands still, and the marker comes after the plane.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForFunction(() => tracker.held);
  const scene = share => page.evaluate(async share => {
    window.scrollTo({ top: scrollY + ahead(tracker) + tracker.way * share, behavior: 'instant' });
    Object.assign(tracker, { goal: undefined, done: [[0, 1]] });
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return [landing.dataset.landed, Math.round(landing.getBoundingClientRect().top), parseFloat(tracker.part.querySelector('mark').style.getPropertyValue('--sc-ink'))];
  }, share);
  const [early, mid, late] = [await scene(0), await scene(.4), await scene(.9)];
  assert.deepEqual([early[0], mid[0], late[0]], ['false', 'false', 'true']);
  assert.deepEqual([mid[1], late[1]], [early[1], early[1]], 'the file stands still');
  assert.deepEqual([early[2], mid[2], late[2]], [0, 0, 100]);
  await page.close();
  console.log('PASS the task is written into the file');
}

// On paper the drawings and the project signs stand there, because a canvas keeps the size of the window.
async function checkPaper(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  await serve(page);
  await page.locator('.project-signs img').last().waitFor({ timeout: 2500 });
  await page.emulateMedia({ media: 'print' });
  assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll('canvas')].filter(canvas => canvas.getClientRects().length).length), 0);
  assert.deepEqual(await page.evaluate(() => ['#airframe', '#blueprint', '#file-front'].map(id => getComputedStyle(document.querySelector(id)).visibility)), Array(3).fill('visible'));
  for (const [width, columns] of [[1440, 6], [650, 3]]) {
    await page.setViewportSize({ width, height: 900 });
    const paper = await page.locator('.project-signs').evaluate(nav => [
      getComputedStyle(nav).gridTemplateColumns.split(' ').length,
      [...nav.querySelectorAll('img')].filter(sign => sign.naturalWidth && sign.clientWidth).length,
    ]);
    assert.deepEqual(paper, [columns, 6], `project signs on paper of ${width} px`);
  }
  await page.close();
  // Paper gets the end of each scene, also from a page that is still at its top.
  const moving = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
  await serve(moving);
  const state = () => moving.evaluate(async () => {
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    return [byId('count').textContent, byId('who').textContent, landing.dataset.landed, getComputedStyle(stage).position, acts.filter(act => getComputedStyle(act).opacity > .5).length];
  });
  assert.deepEqual(await state(), ['1 / 3', 'build-7', 'false', 'sticky', 1]);
  await moving.emulateMedia({ media: 'print' });
  assert.deepEqual(await state(), ['3 / 3', 'review-3', 'true', 'static', 3]);
  await moving.emulateMedia({ media: 'screen' });
  assert.deepEqual(await state(), ['1 / 3', 'build-7', 'false', 'sticky', 1]);
  // The browser takes a print before it draws the next frame.
  await moving.emulateMedia({ media: null });
  await moving.evaluate(() => paper.addEventListener('change', ({ matches }) => {
    if (matches) window.printed = [byId('count').textContent, landing.dataset.landed];
  }));
  await moving.pdf();
  assert.deepEqual(await moving.evaluate(() => window.printed), ['3 / 3', 'true'], 'a print from the top of the page');
  await moving.close();
  console.log('PASS drawings, project signs and the end of each scene on paper');
}

// In high contrast the drawing itself stands there. The headline and the notes look the same without the sheets: nothing covers them or lies behind them.
async function checkContrast(browser) {
  for (const [width, height] of [[1440, 900], [768, 1024], [390, 844], [320, 568]]) {
    const page = await browser.newPage({ viewport: { width, height }, forcedColors: 'active', reducedMotion: 'reduce' });
    await open(page);
    const parts = await page.evaluate(() => {
      const { left, top } = hero.getBoundingClientRect();
      const start = title.getBoundingClientRect().left;
      return [
        ...Array.from(document.querySelectorAll('#labels text'), note => [note.textContent, note.getBoundingClientRect().toJSON()]),
        ...words.map(({ right, middle, size }) => ['the headline', { x: start, y: top + middle - size * .36, width: left + right - start, height: size * .72 }]),
      ].map(([name, { x, y, width, height }]) => ({ name, clip: { x, y, width, height } }));
    });
    assert.ok(parts.length > 4);
    const seen = [];
    for (const { clip } of parts) seen.push(await page.screenshot({ clip }));
    await page.addStyleTag({ content: '.hero:after,#stack{display:none!important}' });
    for (const [i, { name, clip }] of parts.entries()) assert.ok(seen[i].equals(await page.screenshot({ clip })), `${name} in high contrast at ${width}x${height}`);
    await page.close();
  }
  console.log('PASS headline and notes in high contrast');
}

// Reading time is inside the scene. The next part rises as soon as its way ends.
async function checkScenes(browser) {
  for (const [width, height] of [[1440, 900], [1280, 720], [430, 739], [390, 664]]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'no-preference' });
    await serve(page);
    await page.waitForFunction(() => document.querySelectorAll('.sc-glow').length === 4);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `no sideways scroll with the dots at ${width}x${height}`);
    const seen = await page.evaluate(async () => {
      const go = async top => {
        window.scrollTo({ top, behavior: 'instant' });
        for (const scene of scenes) scene.goal = undefined;
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
      };
      const all = [];
      for (const { box, part, way, held } of scenes) {
        let next = box.nextElementSibling;
        while (!next.offsetHeight) next = next.nextElementSibling;
        const tops = [], from = scrollY + ahead(scenes.find(scene => scene.box === box));
        for (const share of [0, .3, .7, 1]) {
          await go(from + way * share);
          tops.push(part.getBoundingClientRect().top);
        }
        // How much of a line of its headline the upper edge of the window cuts. The entrance of the headline does not count.
        const title = part.querySelector('h1, h2'), line = parseFloat(getComputedStyle(title).lineHeight), above = -tops[0] - title.offsetTop;
        const cut = above > 0 && above < title.offsetHeight ? Math.min(above % line, line - above % line) : 0;
        // The upper edge of the next part, in windows, when the way is over, and one window later.
        const edge = next.getBoundingClientRect().top / innerHeight;
        await go(from + way + innerHeight);
        all.push({ held, moved: Math.max(...tops) - Math.min(...tops), cut, windows: way / innerHeight, edge, covered: next.getBoundingClientRect().top / innerHeight, over: box.classList.contains('over') });
      }
      return all;
    });
    for (const { held, moved, cut, windows, edge, covered, over } of seen) {
      assert.ok(held && moved < 1, `a scene stands still at ${width}x${height}: ${JSON.stringify(seen)}`);
      assert.ok(cut < 2, `no line of a headline is cut at ${width}x${height}: ${cut}`);
      assert.ok(windows > 0, `a scrollable scene at ${width}x${height}: ${windows}`);
      if (over) assert.ok(Math.abs(edge - 1) < .02 && Math.abs(covered) < .02, `the next part rises without an extra hold: ${edge} and ${covered}`);
    }
    await page.close();
  }
  console.log('PASS scenes stand still, rest, and are covered');
}

// A fling or reversal leaves the caption, entry and drawing at the reader's position.
async function checkPace(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
  await open(page);
  // The same rule as in the page, with even frames of a sixtieth of a second. Each scene comes to its last result, and to three quarters of its way, before the next part covers it.
  const ends = speed => page.evaluate(speed => scenes.map(scene => {
    let scroll = 0;
    const copy = { ...scene, box: { getBoundingClientRect: () => ({ top: -scroll }) }, top: 0, now: 0, goal: 0, on: 0 };
    while (scroll < scene.way) {
      scroll += speed / 60;
      follow(copy, 1 / 60);
    }
    return [copy.now, scene.done.at(-1)[0]];
  }), speed);
  for (const speed of [1000, 2500]) for (const [now, result] of await ends(speed)) assert.ok(now > .75 && now >= result, `at ${speed} px a second a scene comes to ${now}, and its result is at ${result}`);
  const way = await page.evaluate(() => {
    window.scrollTo({ top: scrollY + ahead(handoff), behavior: 'instant' });
    return handoff.way;
  });
  const state = () => page.evaluate(() => [
    byId('count').textContent, byId('who').textContent, byId('rev').textContent,
    byId('retry').style.opacity, parseFloat(acts[current].querySelector('mark').style.getPropertyValue('--sc-ink')),
  ]);
  for (const direction of [1, -1]) {
    for (let turn = 0; turn < 4; turn++) {
      await page.mouse.wheel(0, direction * way / 4);
      await page.waitForTimeout(60);
    }
    await page.waitForTimeout(140);
    if (direction > 0) assert.deepEqual(await state(), ['3 / 3', 'review-3', '2', '1', 100]);
    else assert.deepEqual((await state()).slice(0, 4), ['1 / 3', 'build-7', '1', '0']);
  }
  await page.mouse.wheel(0, way * .27);
  await page.waitForFunction(() => byId('count').textContent === '2 / 3');
  for (const [button, expected] of [['Retry', '3 / 3'], ['Save', '1 / 3'], ['Hand off', '2 / 3']]) {
    await page.getByRole('button', { name: button, exact: true }).click();
    assert.equal((await state())[0], expected);
  }
  await page.waitForTimeout(350);
  assert.deepEqual(await state(), ['2 / 3', 'review-3', '2', '0', 100]);
  await page.close();
  console.log('PASS pace of the scenes');
}

// When the scroll rests in the middle of something, the scene plays on to its next result, and the page stands still. What is finished stays as it is.
async function checkRest(browser) {
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'no-preference' });
    await open(page);
    const rest = (id, share) => page.evaluate(async ([id, share]) => {
      const scene = scenes.find(({ box }) => box.id === id);
      scene.goal = undefined;
      window.scrollTo({ top: scrollY + ahead(scene) + scene.way * share, behavior: 'instant' });
      await new Promise(done => setTimeout(done, 100));
      const top = scrollY, before = scene.now;
      for (let i = 0; i < 40 && !(i > 6 && scene.now === reached(scene, scene.goal)); i++) await new Promise(done => setTimeout(done, 100));
      const { opacity } = getComputedStyle(document.querySelector('.answer'));
      return { before, now: scene.now, moved: scrollY - top, state: [byId('count').textContent, landing.dataset.landed, opacity, down('airframe')] };
    }, [id, share]);
    for (const [id, share, end] of [['first', .2, .76], ['pickup', 0, .54], ['journey', 0, .08], ['journey', .3, .43], ['journey', .66, .82], ['tracker', .3, .84]]) {
      const seen = await rest(id, share);
      assert.ok(Math.abs(seen.before - share) < .02 && Math.abs(seen.now - end) < .001, `${id} plays on from ${share} to ${end} at ${width}x${height}: ${JSON.stringify(seen)}`);
      assert.equal(seen.moved, 0, 'the page does not move');
      if (id === 'first') assert.equal(seen.state[3], 73, 'the sheets are one plane');
      if (id === 'pickup') assert.equal(seen.state[2], '1', 'the answer');
      if (id === 'journey') assert.equal(seen.state[0], { '0': '1 / 3', '0.3': '2 / 3', '0.66': '3 / 3' }[share]);
      if (id === 'tracker') assert.equal(seen.state[1], 'true', 'the plane has landed');
    }
    // Something finished does not go on. The first screen is finished at its start too.
    for (const [id, share] of [['first', 0], ['first', .8], ['pickup', .6], ['journey', .15], ['journey', .5], ['journey', .9], ['tracker', .9]]) {
      const seen = await rest(id, share);
      assert.ok(Math.abs(seen.now - share) < .001 && seen.moved === 0, `${id} stays at ${share} at ${width}x${height}: ${JSON.stringify(seen)}`);
    }
    // After that the scroll plays the rest, forward and backward, and the buttons lead to their steps.
    await rest('journey', .3);
    await page.locator('.step').click();
    await page.waitForFunction(() => byId('count').textContent === '3 / 3' && Math.abs(handoff.now - stops[2]) < .01, null, { timeout: 8000 });
    await page.close();
  }
  console.log('PASS scenes play on to their result');
}

// Somebody who turns the phone in the middle of a scene and turns it back is at the same place again. After a print too.
async function checkKeep(browser) {
  for (const reducedMotion of ['no-preference', 'reduce']) {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, reducedMotion });
    await serve(page);
    // The part of scene.js that keeps the place measures the window with this element.
    await page.waitForFunction(() => document.querySelector('body > i[aria-hidden=true]'));
    for (const [part, share] of [['#pickup', .5], ['#journey', .3], ['#journey', .8], ['#install', .4], ['#tracker', .5], ['#questions', .6]]) {
      const turn = async (width, height) => {
        await page.setViewportSize({ width, height });
        await page.waitForTimeout(700);
        return page.evaluate(part => {
          const { top, height } = document.querySelector(part).getBoundingClientRect();
          return [scrollY, (72 - top) / height];
        }, part);
      };
      await page.evaluate(async ([part, share]) => {
        const box = document.querySelector(part);
        window.scrollTo({ top: scrollY + box.getBoundingClientRect().top + box.offsetHeight * share - 72, behavior: 'instant' });
        await new Promise(done => setTimeout(done, 300));
      }, [part, share]);
      const start = await page.evaluate(() => scrollY);
      const side = await turn(844, 390), back = await turn(390, 844);
      assert.ok(Math.abs(side[1] - share) < .05, `${part} at ${share} is at the same place on its side: ${side}`);
      assert.ok(Math.abs(back[0] - start) < 6, `${part} at ${share}: ${start} -> ${back[0]} with ${reducedMotion}`);
    }
    await page.close();
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
  await serve(page);
  for (const part of ['#journey', '#install']) {
    const start = await page.evaluate(async part => {
      window.scrollTo({ top: scrollY + document.querySelector(part).getBoundingClientRect().top + 900, behavior: 'instant' });
      await new Promise(done => setTimeout(done, 300));
      return scrollY;
    }, part);
    await page.pdf();
    await page.waitForTimeout(400);
    assert.ok(Math.abs(await page.evaluate(() => scrollY) - start) < 2, `${part} after a print: ${start} -> ${await page.evaluate(() => scrollY)}`);
  }
  await page.close();
  console.log('PASS the place of the reader after a turn and a print');
}

// How bright the rows of screen pixels are around this height of the window: their red, from 0 to 255.
async function rows(page, y) {
  const clip = { x: 0, y: Math.floor(y) - 2, width: page.viewportSize().width, height: 5 };
  return page.evaluate(async picture => {
    const image = await createImageBitmap(await (await fetch(`data:image/png;base64,${picture}`)).blob());
    const pen = new OffscreenCanvas(image.width, image.height).getContext('2d');
    pen.drawImage(image, 0, 0);
    return Array.from({ length: image.height }, (_, row) => pen.getImageData(0, row, image.width, 1).data.reduce((sum, value, i) => i % 4 ? sum : sum + value, 0) / image.width);
  }, (await page.screenshot({ clip })).toString('base64'));
}

// The last screen lies over everything before it, also when the questions are lower than the window. The dots at its edge touch it, and they end below the last question.
async function checkBottom(browser) {
  for (const [width, height, scale] of [[1440, 900, 2], [1024, 1366, 2], [390, 844, 3], [375, 667, 2], [412, 915, 2.625]]) {
    const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale, reducedMotion: 'no-preference' });
    await serve(page);
    await page.waitForFunction(() => document.querySelectorAll('.sc-glow').length === 4 && document.querySelector('.project-signs img'));
    for (const open of [true, false]) {
      await page.locator('.questions details').first().evaluate((row, open) => { row.open = open; }, open);
      for (const left of [height * .7, 500, 250, 137, 61, 0]) {
        const seen = await page.evaluate(async left => {
          window.scrollTo({ top: document.documentElement.scrollHeight - innerHeight - left, behavior: 'instant' });
          await new Promise(done => setTimeout(done, 120));
          const end = document.querySelector('.sc-end'), { top } = end.getBoundingClientRect();
          const dots = document.querySelector('.last .sc-glow').getBoundingClientRect();
          const over = [2, 30, 60].filter(y => top + y > 0 && top + y < innerHeight).map(y => end.contains(document.elementFromPoint(innerWidth * .5, top + y)));
          return { over, top, signs: document.querySelector('.project-signs').getBoundingClientRect().top, bottom: end.getBoundingClientRect().bottom, seam: dots.bottom - top, room: dots.top - document.querySelector('.questions').getBoundingClientRect().bottom, wide: dots.width - document.documentElement.clientWidth };
        }, left);
        assert.ok(seen.over.every(Boolean) && Math.abs(seen.seam) < 2 && seen.room > 0 && Math.abs(seen.wide) < 1, `the edge of the last screen at ${width}x${height}, ${left} px before the end: ${JSON.stringify(seen)}`);
        // The page brakes here, so the edges lie between two pixels. A line would be a row that is darker or brighter than both its neighbours.
        for (const edge of [seen.top, seen.signs, seen.bottom]) {
          if (edge < 3 || edge > height - 3) continue;
          const found = await rows(page, edge);
          const line = found.some((row, i) => i && i < found.length - 1 && (row - found[i - 1]) * (row - found[i + 1]) > 200);
          assert.ok(!line, `a line across the page at ${width}x${height}, ${left} px before the end: ${found.map(Math.round)}`);
        }
      }
    }
    await page.close();
  }
  console.log('PASS edge of the last screen');
}

// A link leads to the start of its part, and a control with the focus is never under the next part.
async function checkPlaces(browser) {
  for (const place of ['pickup', 'demo', 'install', 'questions']) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
    await open(page, `${url}#${place}`);
    // A part that holds stands at the top while its box goes on.
    await page.waitForFunction(place => {
      const target = document.getElementById(place);
      return Math.abs((target.querySelector('.scene') || target).getBoundingClientRect().top) < 2;
    }, place, { timeout: 4000 });
    assert.ok(await page.evaluate(place => document.getElementById(place).contains(document.elementFromPoint(innerWidth / 2, 450)), place), `#${place} is not covered`);
    await page.close();
  }
  // The link on the first screen shows what the plugin finds, and nobody has to scroll on for it.
  for (const [width, height] of [[1440, 900], [390, 664]]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'no-preference' });
    await open(page);
    await page.click('.actions a:not(.button)');
    await page.waitForFunction(() => {
      const { top, bottom } = document.querySelector('.answer').getBoundingClientRect();
      return top > 0 && bottom < innerHeight && getComputedStyle(document.querySelector('.answer')).opacity === '1' && parseFloat(chat.part.querySelector('mark').style.getPropertyValue('--sc-ink')) === 100;
    }, null, { timeout: 6000 });
    await page.close();
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
  await open(page);
  for (const [from, to] of [['.replay-log summary', '.step'], ['.step', '#scrub button:last-child'], ['#scrub button', '#fly']]) {
    // The next part covers more than half of the scene, and the Tab key goes back.
    await page.evaluate(from => {
      const next = document.querySelector(from);
      const scene = scenes.find(({ box }) => box.contains(next)) || { box: next.parentElement };
      window.scrollTo({ top: scrollY + scene.box.getBoundingClientRect().top - 250, behavior: 'instant' });
      next.focus({ preventScroll: true });
    }, from);
    await page.keyboard.press('Shift+Tab');
    await page.waitForFunction(to => {
      const control = document.querySelector(to), { left, top, width, height } = control.getBoundingClientRect();
      return document.activeElement === control && control.contains(document.elementFromPoint(left + width / 2, top + height / 2));
    }, to, { timeout: 2500 });
  }
  await page.close();
  console.log('PASS links and focus');
}

// The name on the last screen runs from margin to margin.
async function checkName(browser) {
  const page = await browser.newPage({ reducedMotion: 'reduce' });
  await open(page);
  for (const width of [320, 375, 768, 1024, 1440, 1920]) {
    await page.setViewportSize({ width, height: 800 });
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
  const page = await browser.newPage({ reducedMotion: 'reduce' });
  await open(page);
  const wide = [];
  for (let width = 320; width <= 430; width++) {
    await page.setViewportSize({ width, height: 800 });
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) wide.push(width);
  }
  assert.deepEqual(wide, [], 'widths that scroll sideways');
  await page.close();
  console.log('PASS every phone width from 320 to 430 px');
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME });
  try {
    await checkResize(browser);
    await checkReveals(browser);
    await checkWidths(browser);
    await checkPicture(browser);
    await checkEnds(browser);
    await checkScenes(browser);
    await checkPace(browser);
    await checkRest(browser);
    await checkKeep(browser);
    await checkBottom(browser);
    await checkPlaces(browser);
    await checkShort(browser);
    await checkTap(browser);
    await checkFile(browser);
    await checkPaper(browser);
    await checkContrast(browser);
    await checkName(browser);
    // 1280x653 and 320x568 leave the least room around the scene.
    for (const size of [[1440, 900], [1280, 720], [1280, 653], [390, 844], [375, 667], [320, 640], [320, 568]]) await check(browser, ...size);
    const manual = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    await open(manual);
    await manual.click('#fly');
    await manual.waitForFunction(() => document.querySelector('#count').textContent === '2 / 3', null, { timeout: 5000 });
    await manual.waitForFunction(() => Math.abs(handoff.now - stops[1]) < .01, null, { timeout: 5000 });
    await manual.click('.step');
    await manual.waitForFunction(() => document.querySelector('#count').textContent === '3 / 3', null, { timeout: 5000 });
    assert.match(await manual.textContent('#said'), /The old chat is too late\. .*refused/);
    await manual.setViewportSize({ width: 844, height: 390 });
    await manual.waitForFunction(() => !document.querySelector('#journey').classList.contains('guided'));
    await manual.click('.step');
    assert.equal(await manual.textContent('#count'), '1 / 3');
    await manual.close();
    console.log('PASS manual navigation and short viewport');
    for (const javaScriptEnabled of [false, true]) {
      const page = await browser.newPage({ javaScriptEnabled, reducedMotion: 'reduce' });
      await open(page);
      assert.notEqual(await page.locator('#demo').evaluate(el => getComputedStyle(el).position), 'sticky');
      // The drawing shows the end, and all three steps can be read.
      assert.deepEqual([await page.textContent('#count'), await page.textContent('#who'), await page.textContent('#rev')], ['3 / 3', 'review-3', '2']);
      assert.deepEqual(await page.locator('#acts li').evaluateAll(acts => acts.map(act => getComputedStyle(act).opacity)), ['1', '1', '1']);
      assert.equal(await page.locator('#retry').evaluate(el => getComputedStyle(el).opacity), '1');
      assert.equal(await page.locator('.host:visible').count(), javaScriptEnabled ? 1 : 4);
      if (javaScriptEnabled) {
        await page.click('#fly');
        assert.equal(await page.textContent('#rev'), '2');
        await page.click('.step');
        assert.equal(await page.textContent('#count'), '3 / 3');
        assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
      }
      await page.locator('#handoff-log summary').press('Enter');
      assert.match(await page.innerText('#commands'), /revision changed \(now 2\)/);
      await checkRecovery(page);
      await page.close();
    }
    console.log('PASS reduced motion and no JavaScript');
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
