const buy = document.querySelector('#buy-credits');
const checkout = document.querySelector('#checkout-link');
const check = document.querySelector('#check-payment');
const status = document.querySelector('#billing-status');
const storageKey = 'drapelab-test-checkout';
let order;

try {
  order = JSON.parse(localStorage.getItem(storageKey));
} catch {
  order = null;
}

async function billingRequest(path, options) {
  const response = await fetch('/api/billing' + path, options);
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('Start DrapeLab with the FastAPI command in the README.');
  }
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Checkout could not be completed.');
  return data;
}

function showCheckout() {
  if (!order || !/^https:\/\/rzp\.io\//.test(order.checkout_url) || !/^[a-f0-9]{32}$/.test(order.order_id)) return;
  checkout.href = order.checkout_url;
  checkout.hidden = false;
  check.hidden = false;
}

buy.addEventListener('click', async () => {
  buy.disabled = true;
  check.disabled = true;
  status.textContent = 'Creating a Razorpay test checkout…';
  try {
    order = await billingRequest('/orders', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-DrapeLab': 'studio' },
      body: JSON.stringify({ pack_id: 'test-10' }),
    });
    showCheckout();
    try { localStorage.setItem(storageKey, JSON.stringify(order)); } catch { /* Storage may be disabled. */ }
    status.textContent = 'Checkout ready. Open Razorpay, then return here to check payment.';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    buy.disabled = false;
    check.disabled = false;
  }
});

check.addEventListener('click', async () => {
  check.disabled = true;
  buy.disabled = true;
  status.textContent = 'Checking with Razorpay…';
  try {
    const result = await billingRequest('/orders/' + order.order_id);
    if (result.status === 'paid') {
      checkout.hidden = true;
      status.textContent = 'Payment confirmed. Test balance: ' + result.balance + ' credits.';
    } else {
      status.textContent = 'Payment is pending. Check again after completing checkout.';
    }
  } catch (error) {
    status.textContent = error.message;
  } finally {
    check.disabled = false;
    buy.disabled = false;
  }
});

showCheckout();
