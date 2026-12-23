const menuToggle = document.querySelector('.menu-toggle');
const nav = document.querySelector('.main-nav');
const searchDialog = document.querySelector('.search-dialog');
const productDialog = document.querySelector('.product-dialog');
const searchInput = document.querySelector('#search-input');
let productCards = [];
let products = [];
let categories = [];
const cartStorageKey = 'form-field-cart-v1';
const wishlistStorageKey = 'form-field-wishlist-v1';
let cart = readStorage(cartStorageKey, []);
let wishlist = readStorage(wishlistStorageKey, []);
let activeFilter = 'all';
let toastTimer;
let cashfreeMode = 'sandbox';
let cashfreeConfigured = false;
let deliveryFees = { standard: 599, express: 1299 };
let productCarouselTimer;

const consentOptions = document.createElement('fieldset');
consentOptions.className = 'consent-options';
consentOptions.innerHTML = '<legend>Choose the updates you want</legend><label><input type="checkbox" name="emailFeedback"><span>Email me once to ask how my furniture worked out.</span></label><label><input type="checkbox" name="whatsappFeedback"><span>Send that feedback request to me on WhatsApp.</span></label><label><input type="checkbox" name="emailMarketing"><span>Email me occasional product offers and sale updates.</span></label><label><input type="checkbox" name="whatsappMarketing"><span>Send occasional product offers and sale updates on WhatsApp.</span></label><small>These are optional and separate from order updates. You can change your choices later.</small>';
document.querySelector('.delivery-message').before(consentOptions);

const newsletterConsent = document.createElement('label');
newsletterConsent.className = 'newsletter-consent';
newsletterConsent.innerHTML = '<input type="checkbox" name="emailMarketing" required><span>Email me occasional product offers and sale updates. I can unsubscribe any time.</span>';
document.querySelector('.newsletter-form').append(newsletterConsent);

function readStorage(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key) || JSON.stringify(fallback)); }
  catch { return fallback; }
}

function money(value) {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(value);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
}

function safeImageUrl(value) {
  return typeof value === 'string' && /^\/assets\/(?:products\/[a-z0-9-]+\.svg|product-uploads\/[a-f0-9]{32}\.(?:png|jpg|webp))$/.test(value)
    ? value
    : '/assets/hero-storage.png';
}

function normalizeProduct(product) {
  const images = Array.isArray(product.images)
    ? product.images.map(image => ({ url: safeImageUrl(image.url), alt: String(image.alt || product.name) }))
    : [];
  const firstImage = images[0]?.url || '/assets/hero-storage.png';
  return {
    ...product,
    id: String(product.id),
    title: String(product.name),
    description: String(product.shortDescription || ''),
    longDescription: String(product.description || ''),
    categoryId: String(product.categoryId),
    price: Number(product.price),
    inStock: typeof product.inStock === 'boolean' ? product.inStock : true,
    specifications: Array.isArray(product.specifications)
      ? product.specifications
        .filter(specification => specification && typeof specification === 'object')
        .map(specification => ({
          label: String(specification.label || ''),
          value: String(specification.value || ''),
        }))
      : [],
    images,
    image: `url("${firstImage}")`,
  };
}

function announce(message) {
  const toast = document.querySelector('.toast');
  toast.textContent = message;
  toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('show'), 2200);
}

function saveCart() {
  localStorage.setItem(cartStorageKey, JSON.stringify(cart));
  renderCart();
}

function addToCart(product) {
  if (product.inStock === false) {
    announce(`${product.title} is currently out of stock`);
    return;
  }
  const current = cart.find(item => item.id === product.id);
  if (current) current.quantity += 1;
  else cart.push({ ...product, quantity: 1 });
  saveCart();
  announce(`${product.title} added to your bag`);
}

function renderCart() {
  const count = cart.reduce((total, item) => total + item.quantity, 0);
  const subtotal = cart.reduce((total, item) => total + item.price * item.quantity, 0);
  document.querySelector('.bag-count').textContent = count;
  document.querySelector('.cart-item-total').textContent = `(${count})`;
  document.querySelector('.cart-subtotal').textContent = money(subtotal);
  document.querySelector('.cart-empty').hidden = cart.length > 0;
  document.querySelector('.cart-foot').hidden = cart.length === 0;
  document.querySelector('.cart-lines').innerHTML = cart.map(item => {
    const currentProduct = products.find(product => product.id === item.id);
    const imageUrl = currentProduct?.images[0]?.url || safeImageUrl(item.images?.[0]?.url);
    return `
    <article class="cart-line" data-id="${escapeHtml(item.id)}">
      <div class="cart-thumb" style="background-image:url(&quot;${imageUrl}&quot;)"></div>
      <div class="cart-line-info"><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.description)}</small><b>${money(item.price)}</b>
        <div class="quantity-control"><button type="button" data-quantity="-1" aria-label="Decrease quantity">−</button><span>${item.quantity}</span><button type="button" data-quantity="1" aria-label="Increase quantity">+</button><button class="remove-item" type="button" data-remove>Remove</button></div>
      </div>
    </article>`;
  }).join('');
  updateCheckoutTotal();
}

function filterProducts(filter = activeFilter) {
  activeFilter = filter;
  productCards.forEach(card => { card.hidden = filter !== 'all' && card.dataset.category !== filter; });
  const category = categories.find(item => item.id === filter);
  document.querySelector('.filter-status').textContent = filter === 'all' ? 'Showing all furniture' : `Showing ${category?.name || filter}`;
  document.querySelector('.clear-filter').hidden = filter === 'all';
  const featuredSlider = document.querySelector('#featured-product-slider');
  if (featuredSlider) featuredSlider.scrollTo({ left: 0, behavior: 'smooth' });
  updateCarouselCounter();
}

function productById(id) {
  return products.find(product => product.id === id);
}

function productPageUrl(product) {
  return `/product/${encodeURIComponent(product.id)}`;
}

function createProductCard(product) {
  const card = document.createElement('article');
  card.className = 'product-card';
  card.dataset.productId = product.id;
  card.dataset.category = product.categoryId;
  card.dataset.price = String(product.price);
  const photo = document.createElement('div');
  photo.className = 'product-photo';
  const imageUrl = product.images[0]?.url || '/assets/hero-storage.png';
  photo.style.backgroundImage = `url("${imageUrl}")`;
  if (product.bestseller || product.isNew) {
    const tag = document.createElement('span');
    tag.className = 'tag';
    tag.textContent = product.bestseller ? 'Bestseller' : 'New arrival';
    photo.append(tag);
  }
  const add = document.createElement('button');
  add.className = 'quick-add';
  add.type = 'button';
  add.setAttribute('aria-label', `Add ${product.title} to bag`);
  add.textContent = '+';
  add.disabled = !product.inStock;
  const save = document.createElement('button');
  save.className = 'save-product';
  save.type = 'button';
  save.setAttribute('aria-label', 'Save this item');
  save.setAttribute('aria-pressed', 'false');
  save.textContent = '♡';
  photo.append(add, save);
  const details = document.createElement('div');
  details.className = 'product-details';
  const descriptionGroup = document.createElement('div');
  const title = document.createElement('h3');
  title.textContent = product.title;
  const description = document.createElement('p');
  description.textContent = product.description;
  descriptionGroup.append(title, description);
  const price = document.createElement('span');
  price.textContent = money(product.price);
  const availability = document.createElement('small');
  availability.className = `product-stock${product.inStock ? '' : ' out-of-stock'}`;
  availability.textContent = product.inStock ? 'In stock' : 'Out of stock';
  details.append(descriptionGroup, price, availability);
  const specs = document.createElement('div');
  specs.className = 'product-slide-specs';
  specs.setAttribute('aria-label', 'Product specifications');
  const visibleSpecifications = product.specifications
    .filter(specification => specification.label && specification.value)
    .slice(0, 3)
    .map(specification => `${specification.label}: ${specification.value}`);
  const cardSpecifications = visibleSpecifications.length
    ? visibleSpecifications
    : product.description.split(/[·,|]/).map(value => value.trim()).filter(Boolean).slice(0, 3);
  cardSpecifications.forEach(value => {
    const spec = document.createElement('span');
    spec.textContent = value;
    specs.append(spec);
  });
  if (product.longDescription) {
    const detail = document.createElement('p');
    detail.className = 'product-slide-description';
    detail.textContent = product.longDescription;
    specs.append(detail);
  }
  const view = document.createElement('button');
  view.type = 'button';
  view.className = 'product-slide-view';
  view.textContent = 'View full details';
  details.append(view);
  card.append(photo, details, specs);
  return card;
}

function visibleFeaturedCards() {
  return [...document.querySelectorAll('#featured-product-slider .product-card:not([hidden])')];
}

function updateCarouselCounter() {
  const slider = document.querySelector('#featured-product-slider');
  const cards = visibleFeaturedCards();
  if (!slider || !cards.length) return;
  const current = Math.min(cards.length, Math.max(1, Math.round(slider.scrollLeft / Math.max(1, slider.clientWidth)) + 1));
  document.querySelector('.product-slide-count').textContent = `${String(current).padStart(2, '0')} / ${String(cards.length).padStart(2, '0')}`;
}

function moveProductSlide(direction) {
  const slider = document.querySelector('#featured-product-slider');
  const cards = visibleFeaturedCards();
  if (!slider || !cards.length) return;
  const current = Math.round(slider.scrollLeft / Math.max(1, slider.clientWidth));
  const next = (current + direction + cards.length) % cards.length;
  slider.scrollTo({ left: next * slider.clientWidth, behavior: 'smooth' });
}

function setupProductCarousel() {
  const slider = document.querySelector('#featured-product-slider');
  if (!slider) return;
  slider.addEventListener('scroll', updateCarouselCounter, { passive: true });
  document.querySelectorAll('.product-controls button').forEach((button, index) => {
    button.onclick = () => moveProductSlide(index === 0 ? -1 : 1);
  });
  const pause = () => clearInterval(productCarouselTimer);
  const play = () => {
    pause();
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.hidden) return;
    productCarouselTimer = setInterval(() => moveProductSlide(1), 5200);
  };
  slider.addEventListener('mouseenter', pause);
  slider.addEventListener('mouseleave', play);
  slider.addEventListener('focusin', pause);
  slider.addEventListener('focusout', play);
  document.addEventListener('visibilitychange', () => document.hidden ? pause() : play());
  play();
  updateCarouselCounter();
}

function renderCategoryCards() {
  const grid = document.querySelector('.category-grid');
  grid.replaceChildren();
  categories.forEach((category, index) => {
    const firstProduct = products.find(product => product.categoryId === category.id);
    const link = document.createElement('a');
    link.className = 'category-card';
    link.href = `/catalog/${encodeURIComponent(category.id)}`;
    const image = document.createElement('div');
    image.className = 'category-image';
    image.style.backgroundImage = `url("${firstProduct?.images[0]?.url || '/assets/hero-storage.png'}")`;
    const number = document.createElement('span');
    number.textContent = String(index + 1).padStart(2, '0');
    image.append(number);
    const details = document.createElement('div');
    const title = document.createElement('h3');
    title.textContent = category.name;
    const description = document.createElement('span');
    description.textContent = category.description;
    details.append(title, description);
    link.append(image, details);
    grid.append(link);
  });
}

function renderCategoryNavigation() {
  nav.querySelectorAll('a[data-filter]').forEach(link => link.remove());
  const storyLink = nav.querySelector('a[href="#story"]');
  categories.forEach(category => {
    const link = document.createElement('a');
    link.href = `/catalog/${encodeURIComponent(category.id)}`;
    link.textContent = category.name;
    nav.insertBefore(link, storyLink);
  });
}

function renderCatalog(data) {
  categories = data.categories;
  products = data.products.map(normalizeProduct);
  renderCategoryCards();
  renderCategoryNavigation();
  const featuredGrid = document.querySelector('#products .product-grid');
  const arrivalsGrid = document.querySelector('#arrivals .product-grid');
  featuredGrid.replaceChildren(...products.filter(product => product.featured || !product.isNew).map(createProductCard));
  arrivalsGrid.replaceChildren(...products.filter(product => product.isNew).map(createProductCard));
  productCards = [...document.querySelectorAll('.product-card')];
  const featuredSlider = document.querySelector('#featured-product-slider');
  featuredSlider.scrollLeft = 0;
  setupProductCarousel();
  observeMotionTargets();
  if (activeFilter !== 'all' && !categories.some(category => category.id === activeFilter)) activeFilter = 'all';
  filterProducts(activeFilter);
  cart = cart.map(item => {
    const current = productById(item.id);
    return current ? { ...current, quantity: item.quantity } : item;
  });
  wishlist = wishlist.filter(id => products.some(product => product.id === id));
  saveCart();
  renderWishlist();
}

async function loadCatalog() {
  const response = await fetch('/api/catalog', { cache: 'no-store' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The furniture catalogue could not be loaded.');
  if (!Array.isArray(data.categories) || !Array.isArray(data.products)) {
    throw new Error('The furniture catalogue response was incomplete.');
  }
  renderCatalog(data);
}

function openProduct(product) {
  const dialogContent = document.querySelector('.product-dialog-content');
  dialogContent.replaceChildren();
  const gallery = document.createElement('div');
  gallery.className = 'product-gallery';
  const mainImageContainer = document.createElement('div');
  mainImageContainer.className = 'product-gallery-main';
  const mainImage = document.createElement('img');
  mainImage.alt = product.images[0]?.alt || product.title;
  mainImage.src = product.images[0]?.url || '/assets/hero-storage.png';
  mainImageContainer.append(mainImage);
  const thumbnails = document.createElement('div');
  thumbnails.className = 'product-gallery-thumbnails';
  const images = product.images.length ? product.images : [{ url: '/assets/hero-storage.png', alt: product.title }];
  let activeImage = 0;
  const updateGallery = index => {
    activeImage = index;
    mainImage.src = images[index].url;
    mainImage.alt = images[index].alt || `${product.title}, image ${index + 1}`;
    thumbnails.querySelectorAll('button').forEach((button, buttonIndex) => {
      button.setAttribute('aria-current', String(buttonIndex === index));
    });
  };
  images.forEach((image, index) => {
    const thumbnail = document.createElement('button');
    thumbnail.type = 'button';
    thumbnail.className = 'product-gallery-thumbnail';
    thumbnail.setAttribute('aria-label', `View image ${index + 1} of ${images.length}`);
    thumbnail.setAttribute('aria-current', String(index === activeImage));
    const thumbnailImage = document.createElement('img');
    thumbnailImage.src = image.url;
    thumbnailImage.alt = '';
    thumbnail.append(thumbnailImage);
    thumbnail.addEventListener('click', () => updateGallery(index));
    thumbnails.append(thumbnail);
  });
  if (images.length > 1) {
    const controls = document.createElement('div');
    controls.className = 'product-gallery-nav';
    const previous = document.createElement('button');
    previous.type = 'button';
    previous.setAttribute('aria-label', 'Previous product image');
    previous.textContent = '‹';
    previous.addEventListener('click', () => updateGallery((activeImage + images.length - 1) % images.length));
    const next = document.createElement('button');
    next.type = 'button';
    next.setAttribute('aria-label', 'Next product image');
    next.textContent = '›';
    next.addEventListener('click', () => updateGallery((activeImage + 1) % images.length));
    controls.append(previous, next);
    mainImageContainer.append(controls);
  }
  gallery.append(mainImageContainer, thumbnails);
  const info = document.createElement('div');
  info.className = 'product-dialog-info';
  const kicker = document.createElement('p');
  kicker.className = 'eyebrow';
  kicker.textContent = categories.find(category => category.id === product.categoryId)?.name || 'Furniture';
  const title = document.createElement('h2'); title.textContent = product.title;
  const description = document.createElement('p'); description.textContent = product.description;
  const longDescription = document.createElement('p');
  longDescription.className = 'product-long-description';
  longDescription.textContent = product.longDescription;
  longDescription.hidden = !product.longDescription;
  const availability = document.createElement('p');
  availability.className = `product-stock${product.inStock ? '' : ' out-of-stock'}`;
  availability.textContent = product.inStock ? 'In stock' : 'Out of stock';
  const specifications = document.createElement('section');
  specifications.className = 'product-specifications';
  specifications.setAttribute('aria-label', 'Product specifications');
  const specificationsHeading = document.createElement('h3');
  specificationsHeading.textContent = 'Specifications';
  const specificationList = document.createElement('dl');
  product.specifications.forEach(specification => {
    if (!specification.label || !specification.value) return;
    const label = document.createElement('dt');
    label.textContent = specification.label;
    const value = document.createElement('dd');
    value.textContent = specification.value;
    specificationList.append(label, value);
  });
  specifications.hidden = !specificationList.children.length;
  specifications.append(specificationsHeading, specificationList);
  const price = document.createElement('strong'); price.textContent = money(product.price);
  const add = document.createElement('button');
  add.className = 'button button-dark detail-add'; add.type = 'button'; add.innerHTML = 'Add to bag <span>+</span>';
  add.disabled = !product.inStock;
  if (!product.inStock) add.textContent = 'Out of stock';
  add.addEventListener('click', () => { addToCart(product); productDialog.close(); });
  info.append(kicker, title, description, longDescription, availability, specifications, price, add);
  dialogContent.append(gallery, info);
  productDialog.showModal();
}

function renderSearchResults(query) {
  const results = document.querySelector('.search-results');
  const normalized = query.trim().toLowerCase();
  const matches = normalized ? products.filter(item => {
    const category = categories.find(value => value.id === item.categoryId)?.name || '';
    return `${item.title} ${item.description} ${item.longDescription} ${category}`.toLowerCase().includes(normalized);
  }) : products.slice(0, 4);
  results.innerHTML = matches.length ? matches.map(item => `
    <button type="button" class="search-result" data-product="${escapeHtml(item.id)}">
      <span class="search-result-image" style="background-image:${escapeHtml(item.image)}"></span><span><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.description)}</small></span><b>${money(item.price)}</b>
    </button>`).join('') : '<p class="no-search-results">No matching pieces yet. Try “desk”, “storage” or “bookshelf”.</p>';
}

function renderWishlist() {
  document.querySelector('.wishlist-count').textContent = wishlist.length;
  productCards.forEach(card => {
    const id = card.dataset.productId;
    const button = card.querySelector('.save-product');
    if (!button) return;
    const saved = wishlist.includes(id);
    button.classList.toggle('saved', saved);
    button.setAttribute('aria-pressed', String(saved));
    button.setAttribute('aria-label', saved ? 'Remove from saved items' : 'Save this item');
    button.textContent = saved ? '♥' : '♡';
  });
  const list = document.querySelector('.wishlist-items');
  const savedProducts = products.filter(item => wishlist.includes(item.id));
  document.querySelector('.wishlist-empty').hidden = savedProducts.length > 0;
  list.innerHTML = savedProducts.map(item => `<article class="wishlist-item" data-id="${escapeHtml(item.id)}"><span class="wishlist-thumb" style="background-image:${escapeHtml(item.image)}"></span><div><strong>${escapeHtml(item.title)}</strong><small>${money(item.price)}</small></div><button type="button" data-wishlist-remove aria-label="Remove ${escapeHtml(item.title)}">×</button><button type="button" data-wishlist-add>Add to bag</button></article>`).join('');
}

function toggleWishlist(product) {
  wishlist = wishlist.includes(product.id) ? wishlist.filter(id => id !== product.id) : [...wishlist, product.id];
  localStorage.setItem(wishlistStorageKey, JSON.stringify(wishlist));
  renderWishlist();
}

function updateCheckoutTotal() {
  const subtotal = cart.reduce((total, item) => total + item.price * item.quantity, 0);
  const delivery = document.querySelector('input[name="delivery"]:checked')?.value || 'standard';
  const fee = delivery === 'standard' && subtotal >= 25000 ? 0 : deliveryFees[delivery] || 0;
  document.querySelector('.checkout-total-value').textContent = money(subtotal + fee);
  const standardFee = subtotal >= 25000 ? 0 : deliveryFees.standard;
  document.querySelector('[data-delivery-fee="standard"]').textContent = standardFee === 0 ? 'Free delivery' : money(standardFee);
  document.querySelector('[data-delivery-fee="express"]').textContent = money(deliveryFees.express);
}

async function checkDelivery() {
  const pin = document.querySelector('#checkout-pin').value.trim();
  const message = document.querySelector('.delivery-message');
  const subtotal = cart.reduce((total, item) => total + item.price * item.quantity, 0);
  message.className = 'delivery-message'; message.textContent = 'Checking PIN code…';
  try {
    const response = await fetch('/api/delivery/quote', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ pinCode: pin, subtotal }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Please check your PIN code.');
    for (const option of data.options) deliveryFees[option.id] = option.fee;
    message.classList.add('notice');
    message.textContent = `${data.note} Sample options: ${data.options.map(option => `${option.label} ${option.estimate}`).join(' · ')}.`;
    updateCheckoutTotal();
  } catch (error) {
    message.classList.add('error'); message.textContent = error.message;
  }
}

async function loadGatewayConfig() {
  try {
    const response = await fetch('/api/config');
    const config = await response.json();
    cashfreeMode = config.mode || 'sandbox';
    cashfreeConfigured = config.configured;
    document.querySelector('.gateway-state').textContent = cashfreeConfigured
      ? `Cashfree ${cashfreeMode} checkout is ready.`
      : 'Cashfree sandbox keys are needed to start a test payment.';
  } catch {
    document.querySelector('.gateway-state').textContent = 'Start the local storefront server to use checkout.';
  }
}

async function createOrder(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const errorBox = document.querySelector('.checkout-error');
  if (!form.reportValidity()) return;
  if (!cart.length) { errorBox.textContent = 'Your bag is empty.'; return; }
  const submit = document.querySelector('.place-order');
  submit.disabled = true; submit.textContent = 'Preparing secure checkout…'; errorBox.textContent = '';
  try {
    const values = Object.fromEntries(new FormData(form));
    const response = await fetch('/api/create-order', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ ...values, items: cart.map(item => ({ id: item.id, quantity: item.quantity })) })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not start payment.');
    if (typeof Cashfree !== 'function') throw new Error('Cashfree checkout could not load. Refresh and try again.');
    Cashfree({ mode: data.mode || cashfreeMode }).checkout({ paymentSessionId: data.paymentSessionId, redirectTarget: '_self' });
  } catch (error) {
    errorBox.textContent = error.message;
    submit.disabled = false; submit.innerHTML = 'Continue to secure payment <span>→</span>';
  }
}

async function verifyReturnedOrder() {
  const orderId = new URLSearchParams(location.search).get('order_id');
  if (!orderId) return;
  const statusBox = document.querySelector('.order-status');
  statusBox.hidden = false; statusBox.textContent = 'Checking payment status…';
  try {
    const response = await fetch(`/api/orders/${encodeURIComponent(orderId)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'We could not confirm your payment yet.');
    if (data.status === 'PAID') {
      cart = []; saveCart();
      statusBox.textContent = `Payment received. Your order ${data.orderId} is confirmed.`;
      statusBox.classList.add('success');
    } else {
      statusBox.textContent = `Order ${data.orderId}: payment status is ${String(data.status).toLowerCase()}. We’ll confirm it before dispatch.`;
    }
  } catch (error) { statusBox.textContent = error.message; }
  history.replaceState({}, document.title, location.pathname);
}

async function lookupOrder(orderId, output) {
  output.textContent = 'Checking Cashfree for the latest payment status…';
  try {
    const response = await fetch(`/api/orders/${encodeURIComponent(orderId)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Order not found.');
    output.textContent = `Order ${data.orderId}: ${String(data.status).toLowerCase()} · ${money(Number(data.amount) || 0)} ${data.currency || 'INR'}.`;
  } catch (error) { output.textContent = error.message; }
}

menuToggle.addEventListener('click', () => {
  const open = nav.classList.toggle('open');
  menuToggle.setAttribute('aria-expanded', String(open));
});
nav.querySelectorAll('a').forEach(link => link.addEventListener('click', () => {
  nav.classList.remove('open'); menuToggle.setAttribute('aria-expanded', 'false');
}));

document.querySelectorAll('.product-grid').forEach(grid => grid.addEventListener('click', event => {
  const card = event.target.closest('.product-card');
  if (!card) return;
  const product = productById(card.dataset.productId);
  if (!product) return;
  const button = event.target.closest('button');
  if (button?.matches('.quick-add')) {
    event.stopPropagation();
    addToCart(product);
  } else if (button?.matches('.save-product')) {
    event.stopPropagation();
    toggleWishlist(product);
  } else if (button?.matches('.product-slide-view')) {
    event.stopPropagation();
    location.href = productPageUrl(product);
  } else if (!button) {
    location.href = productPageUrl(product);
  }
}));
document.addEventListener('click', event => {
  const link = event.target.closest('a[data-filter]');
  if (!link) return;
  if (nav.contains(link)) {
    nav.classList.remove('open');
    menuToggle.setAttribute('aria-expanded', 'false');
  }
  const categoryId = link.dataset.filter;
  location.href = categoryId === 'all' ? '/catalog' : `/catalog/${encodeURIComponent(categoryId)}`;
});
document.querySelector('.clear-filter').addEventListener('click', () => filterProducts('all'));
document.querySelector('.search-link').addEventListener('click', () => {
  searchDialog.showModal(); renderSearchResults(''); setTimeout(() => searchInput.focus(), 0);
});
searchInput.addEventListener('input', () => renderSearchResults(searchInput.value));
document.querySelector('.search-results').addEventListener('click', event => {
  const result = event.target.closest('[data-product]');
  if (!result) return;
  const product = products.find(item => item.id === result.dataset.product);
  searchDialog.close(); if (product) location.href = productPageUrl(product);
});

const drawer = document.querySelector('.drawer-backdrop');
function openCart() { drawer.hidden = false; document.body.classList.add('drawer-open'); document.querySelector('.cart-close').focus(); }
function closeCart() { drawer.hidden = true; document.body.classList.remove('drawer-open'); document.querySelector('.bag-button').focus(); }
document.querySelector('.bag-button').addEventListener('click', openCart);
document.querySelector('.cart-close').addEventListener('click', closeCart);
drawer.addEventListener('click', event => { if (event.target === drawer) closeCart(); });
document.querySelector('.cart-lines').addEventListener('click', event => {
  const line = event.target.closest('.cart-line'); if (!line) return;
  const item = cart.find(product => product.id === line.dataset.id); if (!item) return;
  if (event.target.matches('[data-remove]')) cart = cart.filter(product => product.id !== item.id);
  else if (event.target.dataset.quantity) {
    item.quantity += Number(event.target.dataset.quantity);
    if (item.quantity < 1) cart = cart.filter(product => product.id !== item.id);
  } else return;
  saveCart();
});
document.querySelector('.checkout-button').addEventListener('click', () => {
  if (!cart.length) return;
  drawer.hidden = true; document.body.classList.remove('drawer-open');
  document.querySelector('.checkout-dialog').showModal(); updateCheckoutTotal();
});
document.querySelector('.checkout-close').addEventListener('click', () => document.querySelector('.checkout-dialog').close());
document.querySelector('.pin-check').addEventListener('click', checkDelivery);
document.querySelectorAll('input[name="delivery"]').forEach(input => input.addEventListener('change', updateCheckoutTotal));
document.querySelector('#checkout-form').addEventListener('submit', createOrder);

const wishlistDialog = document.querySelector('.wishlist-dialog');
document.querySelector('.wishlist-open').addEventListener('click', () => wishlistDialog.showModal());
document.querySelector('.wishlist-close').addEventListener('click', () => wishlistDialog.close());
document.querySelector('.wishlist-items').addEventListener('click', event => {
  const row = event.target.closest('[data-id]'); if (!row) return;
  const product = products.find(item => item.id === row.dataset.id); if (!product) return;
  if (event.target.matches('[data-wishlist-remove]')) toggleWishlist(product);
  if (event.target.matches('[data-wishlist-add]')) addToCart(product);
});

const trackDialog = document.querySelector('.track-dialog');
document.querySelector('.track-order-open').addEventListener('click', () => trackDialog.showModal());
document.querySelector('.track-close').addEventListener('click', () => trackDialog.close());
document.querySelector('.track-form').addEventListener('submit', event => {
  event.preventDefault();
  const orderId = document.querySelector('#track-id').value.trim();
  lookupOrder(orderId, document.querySelector('.track-result'));
});

document.querySelector('.newsletter-form').addEventListener('submit', event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  const payload = { email: form.querySelector('#email').value, email_marketing_opt_in: true };
  fetch('/api/subscribe', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) })
    .then(async response => { const data = await response.json(); if (!response.ok) throw new Error(data.error || 'Could not save your signup.'); return data; })
    .then(data => { document.querySelector('.form-message').textContent = data.message; form.reset(); })
    .catch(error => { document.querySelector('.form-message').textContent = error.message; });
});
document.querySelector('.product-dialog-close').addEventListener('click', () => productDialog.close());

let motionObserver;
function observeMotionTargets() {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) return;
  if (!motionObserver) {
    motionObserver = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add('motion-visible');
      motionObserver.unobserve(entry.target);
    }), { threshold: 0.12, rootMargin: '0px 0px -35px 0px' });
    document.body.classList.add('motion-ready');
  }
  const targets = document.querySelectorAll('.service-strip,.intro,.collection,.rooms,.arrivals,.craft,.business,.faq,.newsletter,.category-card,.arrivals .product-card');
  targets.forEach((target, index) => {
    if (target.classList.contains('motion-observed')) return;
    target.classList.add('motion-reveal', 'motion-observed');
    if (target.matches('.category-card,.arrivals .product-card')) target.style.setProperty('--motion-delay', `${(index % 4) * 80}ms`);
    motionObserver.observe(target);
  });
}
observeMotionTargets();

renderCart();
renderWishlist();
if (new URLSearchParams(location.search).get('bag') === '1') {
  history.replaceState({}, document.title, location.pathname);
  openCart();
}
filterProducts('all');
updateCheckoutTotal();
loadGatewayConfig();
verifyReturnedOrder();
loadCatalog().catch(error => {
  document.querySelector('.filter-status').textContent = error.message;
  document.querySelectorAll('.product-grid').forEach(grid => grid.replaceChildren());
  document.querySelector('.category-grid').replaceChildren();
});
