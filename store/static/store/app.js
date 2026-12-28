/* CLOUD9 KENYA UI extras — vanilla JS, no dependencies. */
(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const THEME_KEY = 'cloud9-theme';
  const SAVED_KEY = 'cloud9-saved';
  const SCROLL_KEY = 'cloud9-scroll';

  // Preserve position when a form posts back to the same page (cart updates,
  // profile saves, validation errors) so people do not lose their place.
  try {
    const remembered = JSON.parse(sessionStorage.getItem(SCROLL_KEY) || 'null');
    sessionStorage.removeItem(SCROLL_KEY);
    if (
      remembered
      && remembered.path === window.location.pathname + window.location.search
      && Date.now() - remembered.at < 15000
    ) {
      window.requestAnimationFrame(() => window.scrollTo(0, remembered.y));
    }
  } catch (error) { /* sessionStorage unavailable */ }

  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.method && form.method.toLowerCase() !== 'post') return;
    try {
      sessionStorage.setItem(SCROLL_KEY, JSON.stringify({
        path: window.location.pathname + window.location.search,
        y: window.scrollY,
        at: Date.now(),
      }));
    } catch (error) { /* sessionStorage unavailable */ }
  });

  const root = document.documentElement;
  const storedTheme = localStorage.getItem(THEME_KEY);
  const initialTheme = storedTheme === 'dark' ? 'dark' : 'light';
  root.setAttribute('data-theme', initialTheme);
  localStorage.setItem(THEME_KEY, initialTheme);

  const updateThemeMeta = (theme) => {
    $('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#11231f' : '#275c53');
  };

  const themeButton = $('#themeToggle');
  const syncThemeIcon = (animate = false) => {
    if (!themeButton) return;
    const isDark = root.getAttribute('data-theme') === 'dark';
    themeButton.textContent = isDark ? '☀️' : '🌙';
    themeButton.title = isDark ? 'Switch to daylight mode' : 'Switch to night mode';
    themeButton.setAttribute('aria-label', themeButton.title);
    updateThemeMeta(isDark ? 'dark' : 'light');
    if (animate) {
      themeButton.classList.remove('icon-swap');
      void themeButton.offsetWidth;
      themeButton.classList.add('icon-swap');
    }
  };
  themeButton?.addEventListener('animationend', () => themeButton.classList.remove('icon-swap'));
  syncThemeIcon();
  themeButton?.addEventListener('click', () => {
    const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    localStorage.setItem(THEME_KEY, next);
    syncThemeIcon(true);
    toast(next === 'dark' ? 'Night mode on 🌙' : 'Daylight mode on ☀️');
  });

  function getCsrfToken() {
    return $('meta[name="csrf-token"]')?.content || '';
  }

  function toast(message) {
    let stack = $('#toastStack');
    if (!stack) {
      stack = document.createElement('div');
      stack.id = 'toastStack';
      stack.className = 'toast-stack';
      document.body.appendChild(stack);
    }
    const node = document.createElement('div');
    node.className = 'toast';
    node.textContent = message;
    stack.appendChild(node);
    window.setTimeout(() => node.remove(), 2600);
  }

  async function post(url, data = {}) {
    const body = new URLSearchParams();
    Object.entries(data).forEach(([key, value]) => body.append(key, value));
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'X-Requested-With': 'XMLHttpRequest',
        'X-CSRFToken': getCsrfToken(),
        'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
      },
      body: body.toString(),
    });
    if (!response.ok) throw new Error('Request failed');
    return response.json();
  }

  function updateBadges(count) {
    $$('.badge').forEach((badge) => {
      const changed = badge.textContent !== String(count);
      badge.textContent = count;
      if (!changed) return;
      badge.classList.remove('pulse');
      void badge.offsetWidth;
      badge.classList.add('pulse');
      badge.addEventListener('animationend', () => badge.classList.remove('pulse'), { once: true });
    });
  }

  // Keep background content still while the bag drawer or photo viewer is open.
  function syncScrollLock() {
    const drawerOpen = drawer?.classList.contains('open');
    const lightboxOpen = $('#lightbox')?.classList.contains('open');
    document.body.classList.toggle('no-scroll', Boolean(drawerOpen || lightboxOpen));
  }

  const drawer = $('#cartDrawer');
  const backdrop = $('#drawerBackdrop');
  const drawerBody = $('#cartDrawerBody');

  function openDrawer() {
    if (!drawer || !backdrop) return;
    refreshCartPanel();
    drawer.classList.add('open');
    backdrop.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    syncScrollLock();
  }

  function closeDrawer() {
    drawer?.classList.remove('open');
    backdrop?.classList.remove('open');
    drawer?.setAttribute('aria-hidden', 'true');
    syncScrollLock();
  }

  async function refreshCartPanel() {
    if (!drawerBody) return;
    try {
      const response = await fetch('/cart/panel/', { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!response.ok || response.redirected) return;
      drawerBody.innerHTML = await response.text();
      const countInput = $('[data-cart-count]', drawerBody);
      if (countInput) updateBadges(Number(countInput.value));
      bindDynamicButtons(drawerBody);
    } catch (error) {
      drawerBody.innerHTML = '<div class="empty-bag">Could not load your bag. Try again.</div>';
    }
  }

  $('#openCart')?.addEventListener('click', (event) => { event.preventDefault(); openDrawer(); });
  $('#openCartHero')?.addEventListener('click', (event) => { event.preventDefault(); openDrawer(); });
  $('#cartIcon')?.addEventListener('click', (event) => { event.preventDefault(); openDrawer(); });
  $('#closeDrawer')?.addEventListener('click', closeDrawer);
  backdrop?.addEventListener('click', closeDrawer);
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    closeDrawer();
    $('[data-lightbox-close]')?.click();
  });

  async function handleAdd(button) {
    const url = button.dataset.addUrl;
    if (!url) return;
    const originalLabel = button.innerHTML;
    button.disabled = true;
    button.textContent = 'Adding…';
    try {
      const data = await post(url, { quantity: 1 });
      updateBadges(data.cart_count);
      refreshCartPanel();
      toast(data.message || 'Added to your bag ✨');
      openDrawer();
    } catch (error) {
      toast('Could not add that item. Please try again.');
    } finally {
      button.innerHTML = originalLabel;
      button.disabled = false;
    }
  }

  async function handleRemove(button) {
    const url = button.dataset.removeUrl;
    if (!url) return;
    button.disabled = true;
    try {
      const data = await post(url);
      updateBadges(data.cart_count);
      refreshCartPanel();
      toast('Removed from your bag');
    } catch (error) {
      toast('Could not remove that item.');
      button.disabled = false;
    }
  }

  async function handleUpdate(button) {
    const url = button.dataset.updateUrl;
    if (!url) return;
    const data = {};
    if (button.dataset.quantity) data.quantity = button.dataset.quantity;
    else if (button.dataset.delta) data.delta = button.dataset.delta;
    button.disabled = true;
    try {
      const result = await post(url, data);
      updateBadges(result.cart_count);
      refreshCartPanel();
      toast(result.message || 'Bag updated');
    } catch (error) {
      toast('Could not update your bag.');
    } finally {
      button.disabled = false;
    }
  }

  function bindDynamicButtons(scope) {
    $$('[data-add-url]', scope).forEach((button) => {
      if (button.dataset.bound) return;
      button.dataset.bound = '1';
      button.addEventListener('click', (event) => { event.preventDefault(); handleAdd(button); });
    });
    $$('[data-remove-url]', scope).forEach((button) => {
      if (button.dataset.bound) return;
      button.dataset.bound = '1';
      button.addEventListener('click', (event) => { event.preventDefault(); handleRemove(button); });
    });
    $$('[data-update-url]', scope).forEach((button) => {
      if (button.dataset.bound) return;
      button.dataset.bound = '1';
      button.addEventListener('click', (event) => { event.preventDefault(); handleUpdate(button); });
    });
  }

  bindDynamicButtons(document);

  let saved = new Set();
  try { saved = new Set(JSON.parse(localStorage.getItem(SAVED_KEY) || '[]')); } catch (error) { saved = new Set(); }
  let savedOnly = false;

  $$('[data-save]').forEach((button) => {
    const id = button.dataset.save;
    const icon = $('.like-icon', button);
    const label = $('.like-label', button);
    const paint = () => {
      button.classList.toggle('saved', saved.has(id));
      button.setAttribute('aria-pressed', saved.has(id) ? 'true' : 'false');
      if (icon) icon.textContent = saved.has(id) ? '♥' : '♡';
      if (label) label.textContent = saved.has(id) ? 'Liked' : 'Like';
      if (!icon) button.textContent = saved.has(id) ? '♥' : '♡';
    };
    paint();
    button.setAttribute('aria-label', 'Save item');
    button.addEventListener('click', (event) => {
      // Keep the card-art click handler from opening the product preview.
      event.stopPropagation();
      if (saved.has(id)) saved.delete(id); else saved.add(id);
      localStorage.setItem(SAVED_KEY, JSON.stringify(Array.from(saved)));
      paint();
      toast(saved.has(id) ? 'Saved to your list ♥' : 'Removed from saved');
      applyFilters();
    });
  });

  const savedChip = $('#savedChip');
  savedChip?.addEventListener('click', () => {
    savedOnly = !savedOnly;
    savedChip.classList.toggle('active', savedOnly);
    savedChip.setAttribute('aria-pressed', savedOnly ? 'true' : 'false');
    savedChip.textContent = savedOnly ? '♥ Saved only' : '♥ Saved';
    applyFilters();
  });

  const searchInput = $('[data-live-search]');
  const searchForm = $('#productSearchForm');
  searchForm?.addEventListener('submit', (event) => event.preventDefault());
  searchInput?.addEventListener('input', applyFilters);

  const clearFilters = $('#clearFilters');
  clearFilters?.addEventListener('click', () => {
    if (searchInput) searchInput.value = '';
    savedOnly = false;
    savedChip?.classList.remove('active');
    savedChip?.setAttribute('aria-pressed', 'false');
    if (savedChip) savedChip.textContent = '♥ Saved';
    applyFilters();
    searchInput?.focus();
  });

  function applyFilters() {
    const query = (searchInput?.value || '').trim().toLowerCase();
    const cards = $$('.product-card');
    let visible = 0;
    cards.forEach((card) => {
      const text = `${card.dataset.name || ''} ${card.dataset.description || ''} ${card.dataset.category || ''}`.toLowerCase();
      const matchesQuery = !query || text.includes(query);
      const matchesSaved = !savedOnly || saved.has(card.dataset.id);
      const show = matchesQuery && matchesSaved;
      card.classList.toggle('is-hidden', !show);
      if (show) visible += 1;
    });
    const count = $('#resultCount');
    if (count) count.textContent = `${visible} item${visible === 1 ? '' : 's'}`;
    const empty = $('#liveEmpty');
    if (empty) empty.hidden = cards.length === 0 || visible !== 0;
  }
  applyFilters();

  $$('.card-art[data-url]').forEach((art) => {
    const go = () => { window.location.href = art.dataset.url; };
    art.addEventListener('click', (event) => {
      if (event.target.closest('button, a, [data-save], .tool')) return;
      go();
    });
    art.addEventListener('keydown', (event) => {
      if (event.target !== art) return;
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        go();
      }
    });
  });

  $$('[data-copy-whatsapp]').forEach((button) => {
    button.addEventListener('click', async () => {
      const text = $('#whatsappMessage')?.textContent?.trim() || '';
      try {
        await navigator.clipboard.writeText(text);
        toast('Order message copied ✓');
      } catch (error) {
        toast('Select and copy the message below');
      }
    });
  });

  const storyToggle = $('.story-toggle');
  storyToggle?.addEventListener('click', () => {
    const panel = storyToggle.closest('[data-story]');
    const expanded = storyToggle.getAttribute('aria-expanded') === 'true';
    storyToggle.setAttribute('aria-expanded', String(!expanded));
    panel?.classList.toggle('collapsed', expanded);
    storyToggle.innerHTML = expanded ? 'Show details <span>⌄</span>' : 'Hide details <span>⌃</span>';
  });

  $$('[data-step]').forEach((button) => {
    button.addEventListener('click', () => {
      const input = button.parentElement?.querySelector('input[type="number"]');
      if (!input) return;
      const min = Number(input.min || 1);
      const max = Number(input.max || 9999);
      const next = Math.min(max, Math.max(min, (Number(input.value) || min) + Number(button.dataset.step)));
      input.value = next;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
  });

  $$('[data-cart-step]').forEach((button) => {
    button.addEventListener('click', () => {
      const form = button.closest('form');
      const input = form?.querySelector('input[name="quantity"]');
      if (!form || !input) return;
      const min = Number(input.min || 1);
      const max = Number(input.max || 9999);
      input.value = Math.min(max, Math.max(min, (Number(input.value) || min) + Number(button.dataset.cartStep)));
      if (typeof form.requestSubmit === 'function') form.requestSubmit();
      else form.submit();
    });
  });

  $('[data-share]')?.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      toast('Product link copied 🔗');
    } catch (error) {
      toast('Copy this page URL to share');
    }
  });

  const detail = $('[data-product-detail]');
  if (detail) {
    const thumbs = $$('.thumb[data-gallery-index]', detail);
    const hero = $('[data-product-hero] img', detail);
    const images = thumbs.map((thumb) => thumb.dataset.image).filter(Boolean);
    if (!images.length && hero?.src) images.push(hero.src);
    const productName = detail.dataset.productName || 'Product';
    let current = 0;

    function paint(index) {
      if (!images.length) return;
      current = (index + images.length) % images.length;
      if (hero) {
        const changed = hero.getAttribute('src') !== images[current];
        hero.src = images[current];
        if (changed) {
          hero.classList.remove('img-swap');
          void hero.offsetWidth;
          hero.classList.add('img-swap');
        }
      }
      thumbs.forEach((thumb, i) => {
        thumb.classList.toggle('active', i === current);
        thumb.setAttribute('aria-pressed', i === current ? 'true' : 'false');
      });
    }

    thumbs.forEach((thumb) => thumb.addEventListener('click', () => paint(Number(thumb.dataset.galleryIndex))));
    $('[data-zoom-open]', detail)?.addEventListener('click', () => openLightbox(current));

    const lightbox = $('#lightbox');
    const lightboxImage = $('#lightboxImage');
    const lightboxCaption = $('#lightboxCaption');
    let lightboxIndex = 0;

    function renderLightbox() {
      if (!lightboxImage || !images.length) return;
      lightboxImage.src = images[lightboxIndex];
      lightboxImage.alt = `${productName} photo ${lightboxIndex + 1}`;
      if (lightboxCaption) lightboxCaption.textContent = `${productName} · ${lightboxIndex + 1} / ${images.length}`;
      lightboxImage.classList.remove('img-swap');
      void lightboxImage.offsetWidth;
      lightboxImage.classList.add('img-swap');
    }
    function openLightbox(index) {
      if (!lightbox || !images.length) return;
      lightboxIndex = (index + images.length) % images.length;
      renderLightbox();
      lightbox.classList.add('open');
      lightbox.setAttribute('aria-hidden', 'false');
      syncScrollLock();
    }
    function closeLightbox() {
      if (!lightbox || !lightbox.classList.contains('open')) return;
      lightbox.classList.remove('open');
      lightbox.setAttribute('aria-hidden', 'true');
      syncScrollLock();
    }

    $('[data-lightbox-prev]')?.addEventListener('click', () => {
      lightboxIndex = (lightboxIndex - 1 + images.length) % images.length;
      renderLightbox();
    });
    $('[data-lightbox-next]')?.addEventListener('click', () => {
      lightboxIndex = (lightboxIndex + 1) % images.length;
      renderLightbox();
    });
    $('[data-lightbox-close]')?.addEventListener('click', closeLightbox);
    lightbox?.addEventListener('click', (event) => {
      if (event.target === lightbox) closeLightbox();
    });

    // Swipe left/right on the full-screen product photo preview.
    let swipeStartX = 0;
    let swipeStartY = 0;
    let swipeTracking = false;
    lightbox?.addEventListener('touchstart', (event) => {
      if (event.touches.length !== 1 || images.length < 2) return;
      swipeStartX = event.touches[0].clientX;
      swipeStartY = event.touches[0].clientY;
      swipeTracking = true;
    }, { passive: true });
    lightbox?.addEventListener('touchcancel', () => { swipeTracking = false; }, { passive: true });
    lightbox?.addEventListener('touchend', (event) => {
      if (!swipeTracking) return;
      swipeTracking = false;
      const touch = event.changedTouches[0];
      if (!touch) return;
      const dx = touch.clientX - swipeStartX;
      const dy = touch.clientY - swipeStartY;
      if (Math.abs(dx) < 40 || Math.abs(dx) < Math.abs(dy)) return;
      lightboxIndex = (lightboxIndex + (dx < 0 ? 1 : -1) + images.length) % images.length;
      renderLightbox();
    }, { passive: true });
    document.addEventListener('keydown', (event) => {
      if (!lightbox?.classList.contains('open')) return;
      if (event.key === 'ArrowLeft') {
        lightboxIndex = (lightboxIndex - 1 + images.length) % images.length;
        renderLightbox();
      }
      if (event.key === 'ArrowRight') {
        lightboxIndex = (lightboxIndex + 1) % images.length;
        renderLightbox();
      }
    });

    const recentKey = 'cloud9-recent';
    const currentItem = {
      slug: detail.dataset.productSlug,
      name: productName,
      image: detail.dataset.productImage,
      price: detail.dataset.productPrice,
    };
    let recent = [];
    try { recent = JSON.parse(localStorage.getItem(recentKey) || '[]'); } catch (error) { recent = []; }
    if (currentItem.slug) {
      recent = [currentItem, ...recent.filter((item) => item.slug !== currentItem.slug)].slice(0, 5);
      localStorage.setItem(recentKey, JSON.stringify(recent));
    }
    const strip = $('#recentStrip');
    const list = $('#recentList');
    if (strip && list) {
      const others = recent.filter((item) => item.slug !== currentItem.slug);
      if (others.length) {
        strip.hidden = false;
        list.innerHTML = '';
        others.forEach((item) => {
          const link = document.createElement('a');
          link.className = 'recent-item';
          link.href = `/product/${encodeURIComponent(item.slug)}/`;
          const thumb = document.createElement('span');
          thumb.className = 'recent-img';
          if (item.image) {
            const img = document.createElement('img');
            img.src = item.image;
            img.alt = '';
            thumb.appendChild(img);
          } else {
            thumb.textContent = '🛍️';
          }
          const text = document.createElement('span');
          text.className = 'recent-text';
          const name = document.createElement('strong');
          name.textContent = item.name || 'Product';
          const price = document.createElement('small');
          price.textContent = item.price || '';
          text.append(name, price);
          link.append(thumb, text);
          list.appendChild(link);
        });
      }
    }
  }

  const reviews = $$('.review');
  if (reviews.length) {
    let index = 0;
    const showReview = (next) => {
      index = (next + reviews.length) % reviews.length;
      reviews.forEach((review, i) => review.classList.toggle('active', i === index));
      $$('.dot').forEach((dot, i) => dot.classList.toggle('active', i === index));
    };
    showReview(0);
    $('#reviewNext')?.addEventListener('click', () => showReview(index + 1));
    $('#reviewPrev')?.addEventListener('click', () => showReview(index - 1));
    $$('.dot').forEach((dot, i) => dot.addEventListener('click', () => showReview(i)));
    window.setInterval(() => showReview(index + 1), 6000);
  }

  const revealTargets = $$('[data-reveal], .product-card');
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('in-view');
        observer.unobserve(entry.target);
      });
    }, { threshold: .12 });
    revealTargets.forEach((target) => observer.observe(target));
  } else {
    revealTargets.forEach((target) => target.classList.add('in-view'));
  }

  const scrollTop = $('#scrollTop');
  window.addEventListener('scroll', () => {
    scrollTop?.classList.toggle('show', window.scrollY > 400);
  }, { passive: true });
  scrollTop?.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));

  $$('[data-append-query]').forEach((link) => {
    if (!searchInput) return;
    const query = searchInput.value.trim();
    if (!query) return;
    const url = new URL(link.href, window.location.origin);
    url.searchParams.set('q', query);
    link.href = url.toString();
  });

  refreshCartPanel();
})();
