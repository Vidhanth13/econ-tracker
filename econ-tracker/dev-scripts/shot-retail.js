const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1400, height: 2300, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('PAGEERROR:', e.message));
  const click = async (t) => p.evaluate((t)=>{const x=[...document.querySelectorAll('button')].find(b=>b.textContent.includes(t)); if(x){x.click();return true;} return false;}, t);
  await p.goto('http://127.0.0.1:5183/', { waitUntil: 'networkidle0' });
  await new Promise(r=>setTimeout(r,1200));
  console.log('retail', await click('Retail Sales'));
  await new Promise(r=>setTimeout(r,4000));
  await p.screenshot({ path: 'preview-retail.png', fullPage: true });
  await b.close(); console.log('done');
})();
