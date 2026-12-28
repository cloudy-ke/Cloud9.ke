/* CLOUD9 KENYA control room interactions. */
(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  if (!$('.admin-shell')) return;

  function getCsrfToken() {
    return $('meta[name="csrf-token"]')?.content || '';
  }

  function adminToast(message) {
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

  async function refreshMetrics() {
    try {
      const response = await fetch('/admin-panel/', {
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
      if (!response.ok || response.redirected) throw new Error('Session expired');
      const html = await response.text();
      const target = $('#overview');
      if (target) target.innerHTML = html;
    } catch (error) {
      adminToast('Could not refresh the metrics.');
    }
  }

  $('#refreshMetrics')?.addEventListener('click', () => {
    refreshMetrics();
    adminToast('Metrics refreshed ↻');
  });

  let orderFilter = 'all';

  function applyTableFilters() {
    const query = ($('#adminSearch')?.value || '').trim().toLowerCase();

    const orderRows = $$('#ordersTable tbody tr[data-search]');
    let visibleOrders = 0;
    orderRows.forEach((row) => {
      const matchesStatus = orderFilter === 'all' || row.dataset.status === orderFilter;
      const matchesQuery = !query || (row.dataset.search || '').toLowerCase().includes(query);
      const show = matchesStatus && matchesQuery;
      row.classList.toggle('is-admin-hidden', !show);
      if (show) visibleOrders += 1;
    });
    const orderCount = $('#orderCount');
    if (orderCount) orderCount.textContent = `${visibleOrders} of ${orderRows.length} orders shown`;

    const productRows = $$('#productsTable tbody tr[data-search]');
    let visibleProducts = 0;
    productRows.forEach((row) => {
      const show = !query || (row.dataset.search || '').toLowerCase().includes(query);
      row.classList.toggle('is-admin-hidden', !show);
      if (show) visibleProducts += 1;
    });
    const productCount = $('#productCount');
    if (productCount) productCount.textContent = `${visibleProducts} of ${productRows.length} products shown`;
  }

  $('#adminSearch')?.addEventListener('input', applyTableFilters);

  $$('[data-order-filter]').forEach((chip) => {
    chip.addEventListener('click', () => {
      orderFilter = chip.dataset.orderFilter;
      $$('[data-order-filter]').forEach((item) => item.classList.toggle('active', item === chip));
      applyTableFilters();
    });
  });

  $$('.status-select').forEach((select) => {
    select.addEventListener('change', async () => {
      const previous = select.dataset.previous || select.value;
      const previousClass = select.className;
      const row = select.closest('tr');
      const previousRowStatus = row?.dataset.status || '';
      // Show the new status immediately, roll back if the request fails.
      select.className = `status-select ${select.value}`;
      if (row) row.dataset.status = select.value;
      applyTableFilters();
      try {
        const data = await post(select.dataset.orderUrl, { status: select.value });
        select.dataset.previous = data.status;
        select.className = `status-select ${data.status}`;
        if (row) row.dataset.status = data.status;
        adminToast(data.message);
        refreshMetrics();
        applyTableFilters();
      } catch (error) {
        select.value = previous;
        select.className = previousClass;
        if (row) row.dataset.status = previousRowStatus;
        applyTableFilters();
        adminToast('Could not update that order.');
      }
    });
    select.dataset.previous = select.value;
  });

  $$('[data-stock-url]').forEach((button) => {
    button.addEventListener('click', async () => {
      const control = button.closest('.stock-control');
      const current = Number(button.dataset.current || 0);
      const next = Math.max(0, Math.min(9999, current + Number(button.dataset.delta || 0)));
      const label = $('[data-stock-value]', control);
      const controls = $$('[data-stock-url]', control);
      const paint = (value) => {
        if (label) label.textContent = value;
        $$('[data-current]', control).forEach((item) => { item.dataset.current = value; });
      };
      controls.forEach((item) => { item.disabled = true; });
      paint(next);
      try {
        const data = await post(button.dataset.stockUrl, { stock: next });
        paint(data.stock);
        adminToast(data.message);
        refreshMetrics();
      } catch (error) {
        paint(current);
        adminToast('Could not update stock.');
      } finally {
        controls.forEach((item) => { item.disabled = false; });
      }
    });
  });

  $$('[data-active-url]').forEach((button) => {
    button.addEventListener('click', async () => {
      const previousLabel = button.textContent;
      const previousActive = button.classList.contains('active');
      const optimisticActive = !previousActive;
      button.disabled = true;
      button.textContent = optimisticActive ? 'Live' : 'Hidden';
      button.classList.toggle('active', optimisticActive);
      try {
        const data = await post(button.dataset.activeUrl);
        button.textContent = data.label;
        button.classList.toggle('active', data.is_active);
        adminToast(data.message);
        refreshMetrics();
      } catch (error) {
        button.textContent = previousLabel;
        button.classList.toggle('active', previousActive);
        adminToast('Could not change visibility.');
      } finally {
        button.disabled = false;
      }
    });
  });

  $('#exportOrders')?.addEventListener('click', () => {
    const rows = $$('#ordersTable tbody tr[data-search]').filter(
      (row) => !row.classList.contains('is-admin-hidden')
    );
    const lines = [['Order', 'Customer', 'Placed', 'Items', 'Total (KES)', 'Status']];
    rows.forEach((row) => {
      const cells = $$('td', row).map((cell) => cell.innerText.replace(/\s+/g, ' ').trim());
      lines.push([
        cells[0] || '',
        cells[1] || '',
        cells[2] || '',
        cells[3] || '',
        (cells[4] || '').replace(/[^\d]/g, ''),
        cells[5] || '',
      ]);
    });
    const csv = lines.map((line) => line.map((value) => `"${String(value).replace(/"/g, '""')}"`).join(',')).join('\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'cloud9-orders.csv';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    adminToast(`Exported ${rows.length} orders`);
  });

  $$('.admin-nav a[href^="#"]').forEach((link) => {
    link.addEventListener('click', () => {
      $$('.admin-nav a').forEach((item) => item.classList.toggle('active', item === link));
    });
  });

  applyTableFilters();
})();
