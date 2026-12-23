const alertBox = document.querySelector('.admin-alert');
let dashboard = null;

function showAlert(message, error = false) {
  alertBox.textContent = message;
  alertBox.classList.toggle('error', error);
}

async function loadDashboard() {
  const response = await fetch('/api/admin/overview');
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Could not load the customer database.');
  dashboard = data;
  const stats = data.stats;
  const consentCards = [
    ['Customers', stats.customers], ['Paid orders', stats.paidOrders], ['Email · feedback', stats.email_feedback_opt_in],
    ['WhatsApp · feedback', stats.whatsapp_feedback_opt_in], ['Email · offers', stats.email_marketing_opt_in], ['WhatsApp · offers', stats.whatsapp_marketing_opt_in]
  ];
  document.querySelector('#admin-stats').innerHTML = consentCards.map(([label, value]) => `<article><strong>${Number(value).toLocaleString('en-IN')}</strong><span>${label}</span></article>`).join('');
  document.querySelector('#customer-rows').innerHTML = data.customers.map(customer => {
    const check = value => value ? 'Yes' : 'No';
    return `<tr><td>${escapeHtml(customer.full_name || '—')}</td><td>${escapeHtml(customer.email || '—')}</td><td>${escapeHtml(customer.phone || '—')}</td><td>Email ${check(customer.email_feedback_opt_in)}<br>WhatsApp ${check(customer.whatsapp_feedback_opt_in)}</td><td>Email ${check(customer.email_marketing_opt_in)}<br>WhatsApp ${check(customer.whatsapp_marketing_opt_in)}</td><td>${customer.order_count || 0}</td></tr>`;
  }).join('') || '<tr><td colspan="6">No customers yet.</td></tr>';
  document.querySelector('#campaign-rows').innerHTML = data.campaigns.map(campaign => `<tr><td>${new Date(campaign.created_at * 1000).toLocaleString()}</td><td>${escapeHtml(campaign.channel)}</td><td>${escapeHtml(campaign.purpose)}</td><td>${campaign.recipient_count}</td><td>${escapeHtml(campaign.send_status || 'sent')}</td><td>${campaign.failed_count}</td></tr>`).join('') || '<tr><td colspan="6">No campaigns sent.</td></tr>';
  const readiness = `Email ${data.providers.email ? 'ready' : 'needs Brevo setup'} · WhatsApp ${data.providers.whatsapp ? 'ready' : 'needs Meta setup'} · Preferences ${data.providers.preferences ? 'ready' : 'needs a signing secret'}.`;
  document.querySelector('.campaign-provider-note').textContent = `${readiness} WhatsApp uses your approved template with one body placeholder, {{1}}. Every campaign includes a preferences link.`;
  updateAudience();
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
}

const fulfillmentStatuses = [
  ['unfulfilled', 'Unfulfilled'],
  ['processing', 'Processing'],
  ['ready_to_ship', 'Ready to ship'],
  ['shipped', 'Shipped'],
  ['delivered', 'Delivered'],
  ['on_hold', 'On hold'],
];

function orderMoney(value) {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(Number(value) || 0);
}

function appendOrderText(parent, tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = value;
  parent.append(element);
  return element;
}

function renderOrders(orders) {
  const list = document.querySelector('#order-list');
  list.replaceChildren();
  if (!orders.length) {
    appendOrderText(list, 'p', 'orders-empty', 'No orders have been placed yet.');
    return;
  }
  orders.forEach(order => {
    const card = document.createElement('article');
    card.className = 'admin-order-card';
    const header = document.createElement('div');
    header.className = 'admin-order-header';
    const heading = document.createElement('div');
    appendOrderText(heading, 'h3', '', `Order ${order.order_id}`);
    appendOrderText(heading, 'small', '', new Date(order.created_at * 1000).toLocaleString());
    appendOrderText(header, 'span', `order-payment order-payment-${String(order.payment_status).toLowerCase()}`, `Payment ${String(order.payment_status).toLowerCase()}`);
    header.prepend(heading);
    card.append(header);

    const body = document.createElement('div');
    body.className = 'admin-order-body';
    const customer = document.createElement('div');
    customer.className = 'admin-order-customer';
    appendOrderText(customer, 'strong', '', order.customer_name || 'Customer');
    appendOrderText(customer, 'span', '', order.customer_email || 'No email');
    appendOrderText(customer, 'span', '', order.customer_phone || 'No phone');
    appendOrderText(customer, 'span', '', `${order.address}, ${order.city}, ${order.state} ${order.pin_code}`);

    const items = document.createElement('ul');
    items.className = 'admin-order-items';
    (order.items || []).forEach(item => {
      const line = document.createElement('li');
      const quantity = Number(item.quantity);
      const unitPrice = item.unitPrice === null || item.unitPrice === undefined ? null : Number(item.unitPrice);
      line.textContent = `${item.name || item.id} × ${quantity}${unitPrice === null ? '' : ` · ${orderMoney(unitPrice)} each`}`;
      items.append(line);
    });

    const totals = document.createElement('dl');
    totals.className = 'admin-order-totals';
    [
      ['Subtotal', order.subtotal],
      ['Delivery', order.shipping],
      ['Total', order.amount],
    ].forEach(([label, amount]) => {
      appendOrderText(totals, 'dt', '', label);
      appendOrderText(totals, 'dd', '', orderMoney(amount));
    });
    body.append(customer, items, totals);
    const inventoryMessages = {
      reserved: 'Inventory reserved for this order.',
      committed: 'Inventory committed.',
      released: 'Inventory reservation released.',
      needs_review: 'Inventory needs manual review before fulfilment.',
    };
    if (inventoryMessages[order.inventory_status]) {
      appendOrderText(
        body,
        'p',
        `admin-order-inventory${order.inventory_status === 'needs_review' ? ' needs-review' : ''}`,
        inventoryMessages[order.inventory_status],
      );
    }
    card.append(body);

    const form = document.createElement('form');
    form.className = 'admin-order-fulfillment';
    form.dataset.orderId = order.order_id;
    const statusLabel = document.createElement('label');
    statusLabel.textContent = 'Fulfilment status';
    const statusSelect = document.createElement('select');
    statusSelect.name = 'fulfillmentStatus';
    statusSelect.required = true;
    fulfillmentStatuses.forEach(([value, label]) => {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      option.selected = value === order.fulfillment_status;
      statusSelect.append(option);
    });
    statusLabel.append(statusSelect);
    const trackingLabel = document.createElement('label');
    trackingLabel.textContent = 'Tracking number';
    const trackingInput = document.createElement('input');
    trackingInput.name = 'trackingNumber';
    trackingInput.maxLength = 100;
    trackingInput.value = order.tracking_number || '';
    trackingInput.placeholder = 'Optional';
    trackingLabel.append(trackingInput);
    const trackingUrlLabel = document.createElement('label');
    trackingUrlLabel.textContent = 'Tracking link (HTTPS)';
    const trackingUrlInput = document.createElement('input');
    trackingUrlInput.name = 'trackingUrl';
    trackingUrlInput.type = 'url';
    trackingUrlInput.maxLength = 500;
    trackingUrlInput.value = order.tracking_url || '';
    trackingUrlInput.placeholder = 'https://carrier.example/track/…';
    trackingUrlLabel.append(trackingUrlInput);
    const save = document.createElement('button');
    save.type = 'submit';
    save.className = 'button button-dark';
    save.textContent = 'Save fulfilment';
    save.disabled = order.payment_status !== 'PAID';
    form.append(statusLabel, trackingLabel, trackingUrlLabel, save);
    const statusMessage = appendOrderText(form, 'small', 'order-update-message', '');
    card.append(form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      save.disabled = true;
      statusMessage.textContent = 'Saving…';
      statusMessage.classList.remove('error');
      try {
        const response = await fetch(`/api/admin/orders/${encodeURIComponent(order.order_id)}`, {
          method: 'PUT',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({
            fulfillmentStatus: statusSelect.value,
            trackingNumber: trackingInput.value,
            trackingUrl: trackingUrlInput.value,
          }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not update fulfilment.');
        statusMessage.textContent = 'Fulfilment saved.';
        showAlert(`Order ${order.order_id} updated.`);
      } catch (error) {
        statusMessage.textContent = error.message;
        statusMessage.classList.add('error');
        showAlert(error.message, true);
      } finally {
        save.disabled = order.payment_status !== 'PAID';
      }
    });
    list.append(card);
  });
}

async function loadOrders() {
  const response = await fetch('/api/admin/orders?limit=100', { cache: 'no-store' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Could not load orders.');
  renderOrders(data.orders);
}

function updateAudience() {
  if (!dashboard) return;
  const values = new FormData(document.querySelector('#campaign-form'));
  const channel = values.get('channel');
  const type = values.get('campaignType');
  const purpose = type === 'feedback' ? 'feedback' : 'marketing';
  const field = `${channel}_${purpose}_opt_in`;
  const size = dashboard.stats[field] || 0;
  document.querySelector('.campaign-audience').textContent = `${size} customer${size === 1 ? '' : 's'} currently opted in for ${channel} ${purpose} messages. You will review before sending.`;
  document.querySelector('.subject-field').hidden = channel !== 'email';
}

document.querySelector('#campaign-form').addEventListener('change', updateAudience);
document.querySelector('#campaign-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  const payload = Object.fromEntries(new FormData(form));
  const confirmed = window.confirm(`Send this ${payload.channel} ${payload.campaignType} campaign to the opted-in audience? This will contact customers outside the website.`);
  if (!confirmed) return;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  showAlert('Sending to opted-in customers…');
  try {
    const response = await fetch('/api/admin/campaign', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Campaign could not be sent.');
    showAlert(data.status === 'scheduled' ? `Email campaign scheduled in Brevo · ${data.recipients} eligible customers.` : `WhatsApp campaign complete · ${data.sent} sent · ${data.failed} failed.`);
    await loadDashboard();
  } catch (error) { showAlert(error.message, true); }
  finally { button.disabled = false; }
});

document.querySelector('#import-form').addEventListener('submit', async event => {
  event.preventDefault();
  const file = document.querySelector('#customer-csv').files[0];
  if (!file) return;
  if (file.size > 450000) return showAlert('CSV must be smaller than 450 KB.', true);
  showAlert('Importing contacts…');
  try {
    const response = await fetch('/api/admin/import', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ csv: await file.text() }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Import failed.');
    showAlert(`Imported ${data.imported} · opted in with consent evidence ${data.optedIn} · skipped ${data.skipped}.`);
    event.currentTarget.reset();
    await loadDashboard();
  } catch (error) { showAlert(error.message, true); }
});

document.querySelector('.refresh-customers').addEventListener('click', () => loadDashboard().catch(error => showAlert(error.message, true)));
document.querySelector('.refresh-orders').addEventListener('click', () => loadOrders().catch(error => showAlert(error.message, true)));
loadDashboard().catch(error => showAlert(error.message, true));
loadOrders().catch(error => showAlert(error.message, true));
