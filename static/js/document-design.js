// Presentation only: preserve existing forms, handlers, URLs and feature data.
(() => {
  function start() {
    const header = document.querySelector('.account-header');
    if (!header) return;
    document.body.classList.add('opc-document-shell');
    if (document.querySelector('.dash-sidebar,.pe-sidebar,.admin-sidebar')) document.body.classList.add('opc-existing-sidebar');
    if (location.pathname === '/') {
      document.body.classList.add('opc-document-home');
      const search = document.querySelector('.home-search');
      if (search) { search.classList.add('opc-header-feature-search'); header.insertBefore(search, header.querySelector('.account-header-actions')); }
    }
    const path = location.pathname;
    const section = path === '/' ? 'home' : /^\/treasure-hunt\//.test(path) ? 'treasure' : /^\/(businesses|business|advertise|vouchers)\//.test(path) ? 'shops' : /^\/(portal|community|network|news|flicks)\//.test(path) ? 'community' : /^\/(jobs|tuition|campus)\//.test(path) ? 'opportunities' : /^\/(coupons|quiz)\//.test(path) ? 'rewards' : /^\/employer\//.test(path) ? 'business' : /^\/(smart-marketing|marketing)\//.test(path) ? 'marketing' : /^\/(profile|jobseeker|login)\//.test(path) ? 'account' : '';
    document.querySelectorAll('[data-visual-route]').forEach(link => { if (link.dataset.visualRoute === section) link.setAttribute('aria-current','page'); });
    if (location.hash === '#account-area-pin') { const picker = document.querySelector('.area-picker details'); if (picker) picker.open = true; }
    // Use the original area picker rather than a second pincode workflow.
    document.querySelectorAll('[data-visual-area]').forEach(link => link.addEventListener('click', event => {
      const picker = document.querySelector('.area-picker details');
      if (!picker) { location.href = '/#account-area-pin'; return; }
      event.preventDefault(); picker.open = true;
      picker.scrollIntoView({block:'start',behavior:'instant'});
      picker.querySelector('input[name=pincode]')?.focus({preventScroll:true});
    }));
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',start); else start();
})();
