const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.setViewport({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  p.on('pageerror', e => console.log('PAGEERROR:', e.message));
  await p.goto('http://127.0.0.1:5183/?view=retail', { waitUntil: 'networkidle0' });
  await new Promise(r=>setTimeout(r,3500));
  await p.screenshot({ path: 'preview-mobile-closed.png' });   // viewport only
  // open drawer via hamburger (first button in the md:hidden bar)
  await p.evaluate(()=>{const b=[...document.querySelectorAll('button[aria-label=\"Open menu\"]')][0]; b&&b.click();});
  await new Promise(r=>setTimeout(r,700));
  await p.screenshot({ path: 'preview-mobile-drawer.png' });
  await b.close(); console.log('done');
})();
