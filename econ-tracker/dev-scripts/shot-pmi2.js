const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 2400, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('PAGEERROR:', e.message));
  const click = async (txt) => p.evaluate((t) => {
    const btn = [...document.querySelectorAll('button')].find(b => b.textContent.includes(t));
    if (btn) { btn.click(); return true; } return false;
  }, txt);
  await p.goto('http://127.0.0.1:5183/', { waitUntil: 'networkidle0' });
  await new Promise(r => setTimeout(r, 1200));
  console.log('pmi', await click('PMI · Regional Fed'));
  await new Promise(r => setTimeout(r, 4000));
  await p.screenshot({ path: 'preview-pmi2.png', fullPage: true });
  console.log('cpi', await click('Consumer prices'));
  await new Promise(r => setTimeout(r, 3500));
  await p.screenshot({ path: 'preview-cpi-explain.png', fullPage: true });
  await b.close(); console.log('done');
})();
