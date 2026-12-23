const params = new URLSearchParams(location.search);
const token = params.get('token') || '';
const form = document.querySelector('#preferences-form');
const message = document.querySelector('.preferences-message');
const fields = ['email_feedback_opt_in', 'whatsapp_feedback_opt_in', 'email_marketing_opt_in', 'whatsapp_marketing_opt_in'];

async function loadPreferences() {
  const response = await fetch(`/api/preferences?token=${encodeURIComponent(token)}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'This preferences link is no longer available.');
  fields.forEach(field => { form.elements[field].checked = Boolean(data[field]); });
  document.querySelector('.preferences-intro').textContent = `Hi ${data.full_name || 'there'} — choose which updates you’d like from Form & Field. Uncheck a box to stop that type of message.`;
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const body = { token };
  fields.forEach(field => { body[field] = form.elements[field].checked; });
  try {
    const response = await fetch('/api/preferences', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not save preferences.');
    message.textContent = data.message;
  } catch (error) { message.textContent = error.message; }
});

loadPreferences().catch(error => { message.textContent = error.message; form.hidden = true; });
