'use strict';
(() => {
  const touchMin = 44;
  const submitIds = new Set(['auth-submit','search-form','ai-send','send','group-send']);
  const $q = (selector, root=document) => root.querySelector(selector);
  const announce = message => {
    const text = String(message || '').trim();
    if (!text) return;
    const live = $q('#ui-announcer');
    if (live) { live.textContent=''; requestAnimationFrame(() => { live.textContent=text; }); }
    if (typeof window.notice === 'function') window.notice(text);
  };
  window.netproAnnounce = announce;

  function harden(root=document) {
    root.querySelectorAll?.('button').forEach(button => {
      if (!button.type) button.type = button.closest('form') ? 'submit' : 'button';
      if (!button.getAttribute('aria-label') && !button.textContent.trim()) button.setAttribute('aria-label','Tindakan');
      if (button.getAttribute('aria-label') && !button.title) button.title = button.getAttribute('aria-label');
      if (!button.disabled) button.dataset.ready = 'true';if(button.closest('nav')&&!button.getAttribute('aria-current'))button.setAttribute('aria-current',button.classList.contains('active')?'page':'false');
    });
    root.querySelectorAll?.('input,textarea,select').forEach(field => {
      if (field.id === 'search' || field.id === 'inbox-filter' || field.id === 'ai-text' || field.id === 'group-text' || field.id === 'text') field.autocomplete = 'off';
      if ((field.tagName === 'TEXTAREA' || field.tagName === 'INPUT') && !field.getAttribute('spellcheck')) field.spellcheck = field.type !== 'password';
    });
    root.querySelectorAll?.('img').forEach(image => { if (!image.alt) image.alt = 'Media NetPro'; });
    root.querySelectorAll?.('a[target="_blank"]').forEach(link => { link.rel = 'noopener noreferrer'; });
    root.querySelectorAll?.('form').forEach(form => {
      if (form.dataset.uiGuard) return;
      form.dataset.uiGuard='1';
      let lastSubmit=0;
      form.addEventListener('submit', event => {
        const now=Date.now();
        if (now-lastSubmit<900) { event.preventDefault(); event.stopImmediatePropagation(); announce('Permintaan masih diproses. Tunggu sebentar.'); return; }
        lastSubmit=now;
        form.setAttribute('aria-busy','true');
        window.setTimeout(() => form.removeAttribute('aria-busy'), 1600);
      }, true);
    });
  }

  function updateConnection() {
    const offline=!navigator.onLine;
    const banner=$q('#offline-banner');
    if (banner) banner.hidden=!offline;
    document.documentElement.classList.toggle('is-offline',offline);
  }
  window.addEventListener('online', updateConnection);
  window.addEventListener('offline', updateConnection);

  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      const modal=$q('#modal');
      if (modal?.open) { if (typeof window.closeModal==='function') window.closeModal(); else modal.close(); }
    }
  });
  document.addEventListener('invalid', event => {const field=event.target;if(field?.setAttribute){field.setAttribute('aria-invalid','true');field.addEventListener('input',()=>field.removeAttribute('aria-invalid'),{once:true})}},true);
  document.addEventListener('click', event => {
    const button=event.target.closest?.('button');
    if (button && !button.disabled && button.dataset.busyLabel) {
      button.setAttribute('aria-busy','true');
      window.setTimeout(() => button.removeAttribute('aria-busy'), 1800);
    }
  });

  const modal=$q('#modal');
  if (modal) {
    let restoreFocus=null;
    const watch=new MutationObserver(() => {
      if (modal.open && !restoreFocus) {
        restoreFocus=document.activeElement;
        const first=modal.querySelector('input,textarea,select,button:not(#modal-close),[href]');
        if (first) window.setTimeout(() => first.focus(),0);
      }
      if (!modal.open && restoreFocus) {
        const target=restoreFocus;restoreFocus=null;
        if (target?.isConnected && !target.disabled) window.setTimeout(() => target.focus(),0);
      }
    });
    watch.observe(modal,{attributes:true,attributeFilter:['open']});
  }

  window.addEventListener('error', event => {
    const message=String(event?.message||'');
    if (!message || /ResizeObserver loop|Script error/i.test(message)) return;
    announce('Tampilan mengalami kendala kecil. Coba muat ulang bagian ini.');
  });
  window.addEventListener('unhandledrejection', event => {
    const message=String(event?.reason?.message||event?.reason||'');
    if (/AbortError|Failed to fetch/i.test(message)) return;
    announce('Permintaan belum selesai. Silakan coba lagi.');
  });

  const observer=new MutationObserver(records => {
    for (const record of records) for (const node of record.addedNodes) if (node.nodeType===1) harden(node);
  });
  observer.observe(document.documentElement,{subtree:true,childList:true});
  harden();
  updateConnection();
  window.setTimeout(() => harden(), 800);
})();
