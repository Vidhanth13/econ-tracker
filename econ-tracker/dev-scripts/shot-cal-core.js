const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 1050, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('PAGEERROR:', e.message));
  await p.goto('http://127.0.0.1:5183/?view=calendar', { waitUntil: 'networkidle0' });
  await new Promise(r => setTimeout(r, 2500));
  await p.screenshot({ path: 'C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-cal-month.png' });
  // click Core
  const clicked = await p.evaluate(() => {
    const btn = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Core');
    if (btn) { btn.click(); return true; } return false;
  });
  console.log('Core clicked:', clicked);
  await new Promise(r => setTimeout(r, 2500));
  const info = await p.evaluate(() => {
    const seqHdr = [...document.querySelectorAll('div')].find(d => /the month in order/i.test(d.textContent) && d.textContent.length < 60);
    return { hasSeq: !!seqHdr, usd: (document.body.innerText.match(/USD/g)||[]).length };
  });
  console.log('month-seq header present:', info.hasSeq, '| USD rows:', info.usd);
  await p.screenshot({ path: 'C:/Users/sbhee/.openclaw/workspace/services/econ-tracker/preview-cal-core.png' });
  await b.close();
})();
