const content = document.querySelector('#catalog-content');
const categoryNav = document.querySelector('#catalog-navigation');
let categories = [];
const money = value => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(value);
const bagKey = 'form-field-cart-v1';

function safeImage(path) {
  return typeof path === 'string' && /^\/assets\/(?:products\/[a-z0-9-]+\.svg|product-uploads\/[a-f0-9]{32}\.(?:png|jpg|webp))$/.test(path)
    ? path : '/assets/hero-storage.png';
}

function imageList(product) {
  const images = Array.isArray(product.images) ? product.images : [];
  return images.length ? images.map(image => ({ url: safeImage(image.url), alt: image.alt || product.name })) : [{ url: '/assets/hero-storage.png', alt: product.name }];
}

function productForBag(product) {
  return {
    ...product,
    id: String(product.id),
    title: product.name,
    description: product.shortDescription || '',
    categoryId: product.categoryId,
    price: Number(product.price),
    images: imageList(product),
  };
}

function refreshBagCount() {
  let bag = [];
  try { bag = JSON.parse(localStorage.getItem(bagKey) || '[]'); } catch { bag = []; }
  const count = bag.reduce((total, item) => total + (Number(item.quantity) || 0), 0);
  const badge = document.querySelector('.bag-count');
  if (badge) badge.textContent = String(count);
}

function addToBag(product, quantity = 1) {
  let bag = [];
  try { bag = JSON.parse(localStorage.getItem(bagKey) || '[]'); } catch { bag = []; }
  const item = productForBag(product);
  const existing = bag.find(entry => entry.id === item.id);
  if (existing) existing.quantity = Math.min(10, (Number(existing.quantity) || 0) + quantity);
  else bag.push({ ...item, quantity });
  localStorage.setItem(bagKey, JSON.stringify(bag));
  refreshBagCount();
  const message = document.querySelector('.catalog-toast');
  message.textContent = `${product.name} added to your bag`;
  message.classList.add('show');
  window.setTimeout(() => message.classList.remove('show'), 2200);
}

function productSpecs(product, category) {
  const specs = Array.isArray(product.specifications)
    ? product.specifications.filter(spec => spec.label && spec.value)
    : [];
  if (!specs.length) {
    specs.push({ label: 'Category', value: category?.name || 'Furniture' });
    if (product.shortDescription) specs.push({ label: 'Details', value: product.shortDescription });
    specs.push({ label: 'Delivery', value: 'Available across India' });
  }
  return specs;
}

function buildProductCard(product) {
  const card = document.createElement('article');
  card.className = 'catalog-product-card';
  const link = document.createElement('a');
  link.className = 'catalog-product-image-link';
  link.href = `/product/${encodeURIComponent(product.id)}`;
  const image = document.createElement('img');
  image.src = imageList(product)[0].url;
  image.alt = imageList(product)[0].alt;
  image.loading = 'lazy';
  link.append(image);
  if (product.bestseller || product.isNew) {
    const badge = document.createElement('span');
    badge.className = 'catalog-product-badge';
    badge.textContent = product.bestseller ? 'Bestseller' : 'New arrival';
    link.append(badge);
  }
  const details = document.createElement('div');
  details.className = 'catalog-product-info';
  const title = document.createElement('a');
  title.className = 'catalog-product-title';
  title.href = link.href;
  title.textContent = product.name;
  const description = document.createElement('p');
  description.textContent = product.shortDescription || '';
  const specs = document.createElement('div');
  specs.className = 'catalog-product-specs';
  productSpecs(product, categories.find(category => category.id === product.categoryId)).slice(0, 3).forEach(spec => {
    const chip = document.createElement('span');
    chip.textContent = `${spec.label}: ${spec.value}`;
    specs.append(chip);
  });
  const purchase = document.createElement('div');
  purchase.className = 'catalog-product-purchase';
  const price = document.createElement('strong');
  price.textContent = money(product.price);
  const add = document.createElement('button');
  add.type = 'button';
  add.className = 'button button-dark';
  add.innerHTML = 'Add to bag <span>+</span>';
  add.addEventListener('click', () => addToBag(product));
  purchase.append(price, add);
  details.append(title, description, specs, purchase);
  card.append(link, details);
  return card;
}

function renderCategory(category, products) {
  const matches = category ? products.filter(product => product.categoryId === category.id) : products;
  const crumbs = document.createElement('nav');
  crumbs.className = 'catalog-breadcrumbs';
  crumbs.setAttribute('aria-label', 'Breadcrumb');
  crumbs.innerHTML = '<a href="/">Home</a><span> / </span><span>Furniture</span>';
  const heading = document.createElement('header');
  heading.className = 'catalog-heading';
  const eyebrow = document.createElement('p');
  eyebrow.className = 'eyebrow';
  eyebrow.textContent = category ? 'Find a piece that fits' : 'Thoughtful furniture for everyday living';
  const title = document.createElement('h1');
  title.textContent = category?.name || 'Shop all furniture';
  const description = document.createElement('p');
  description.textContent = category?.description || 'Browse every piece in our collection, with clear details and practical specifications.';
  const count = document.createElement('span');
  count.className = 'catalog-count';
  count.textContent = `${matches.length} ${matches.length === 1 ? 'piece' : 'pieces'}`;
  heading.append(eyebrow, title, description, count);
  const grid = document.createElement('div');
  grid.className = 'catalog-products-grid';
  if (matches.length) grid.append(...matches.map(buildProductCard));
  else {
    const empty = document.createElement('p');
    empty.className = 'catalog-empty';
    empty.textContent = 'There are no products in this collection yet.';
    grid.append(empty);
  }
  content.replaceChildren(crumbs, heading, grid);
  document.title = `${category?.name || 'Shop all furniture'} — Wudyhub`;
}

function renderProduct(product, categories, allProducts) {
  const category = categories.find(item => item.id === product.categoryId);
  const images = imageList(product);
  const crumbs = document.createElement('nav');
  crumbs.className = 'catalog-breadcrumbs';
  crumbs.setAttribute('aria-label', 'Breadcrumb');
  const home = document.createElement('a'); home.href = '/'; home.textContent = 'Home';
  const separatorOne = document.createElement('span'); separatorOne.textContent = ' / ';
  const categoryLink = document.createElement('a'); categoryLink.href = `/catalog/${encodeURIComponent(product.categoryId)}`; categoryLink.textContent = category?.name || 'Furniture';
  const separatorTwo = document.createElement('span'); separatorTwo.textContent = ' / ';
  const current = document.createElement('span'); current.textContent = product.name;
  crumbs.append(home, separatorOne, categoryLink, separatorTwo, current);

  const layout = document.createElement('section');
  layout.className = 'product-detail-layout';
  const gallery = document.createElement('div');
  gallery.className = 'catalog-gallery';
  const mainImage = document.createElement('img');
  mainImage.className = 'catalog-gallery-main';
  mainImage.src = images[0].url;
  mainImage.alt = images[0].alt;
  const thumbnails = document.createElement('div');
  thumbnails.className = 'catalog-gallery-thumbnails';
  images.forEach((image, index) => {
    const thumb = document.createElement('button');
    thumb.type = 'button';
    thumb.setAttribute('aria-label', `Show product image ${index + 1}`);
    thumb.setAttribute('aria-current', String(index === 0));
    const thumbImage = document.createElement('img');
    thumbImage.src = image.url;
    thumbImage.alt = '';
    thumb.addEventListener('click', () => {
      mainImage.src = image.url;
      mainImage.alt = image.alt;
      thumbnails.querySelectorAll('button').forEach((button, i) => button.setAttribute('aria-current', String(i === index)));
    });
    thumb.append(thumbImage);
    thumbnails.append(thumb);
  });
  gallery.append(mainImage, thumbnails);

  const info = document.createElement('div');
  info.className = 'catalog-product-detail-info';
  const eyebrow = document.createElement('p'); eyebrow.className = 'eyebrow'; eyebrow.textContent = category?.name || 'Furniture';
  const title = document.createElement('h1'); title.textContent = product.name;
  const short = document.createElement('p'); short.className = 'catalog-short-description'; short.textContent = product.shortDescription || '';
  const price = document.createElement('strong'); price.className = 'catalog-detail-price'; price.textContent = money(product.price);
  const long = document.createElement('p'); long.className = 'catalog-long-description'; long.textContent = product.description || 'Designed to bring useful storage and everyday function to your home.';
  const specSection = document.createElement('section'); specSection.className = 'catalog-detail-specifications';
  const specHeading = document.createElement('h2'); specHeading.textContent = 'Product details';
  const specList = document.createElement('dl');
  productSpecs(product, category).forEach(spec => {
    const label = document.createElement('dt'); label.textContent = spec.label;
    const value = document.createElement('dd'); value.textContent = spec.value;
    specList.append(label, value);
  });
  const delivery = document.createElement('p'); delivery.className = 'catalog-delivery-note'; delivery.textContent = 'Delivery available across India. Delivery options are confirmed at checkout.';
  const actions = document.createElement('div'); actions.className = 'catalog-detail-actions';
  const quantityLabel = document.createElement('label'); quantityLabel.className = 'catalog-quantity'; quantityLabel.textContent = 'Qty';
  const quantity = document.createElement('input'); quantity.type = 'number'; quantity.min = '1'; quantity.max = '10'; quantity.value = '1'; quantity.setAttribute('aria-label', 'Quantity');
  quantityLabel.append(quantity);
  const add = document.createElement('button'); add.type = 'button'; add.className = 'button button-dark'; add.innerHTML = 'Add to bag <span>+</span>';
  add.addEventListener('click', () => addToBag(product, Math.max(1, Math.min(10, Number(quantity.value) || 1))));
  actions.append(quantityLabel, add);
  info.append(eyebrow, title, short, price, long, specSection, delivery, actions);
  specSection.append(specHeading, specList);
  layout.append(gallery, info);

  const relatedProducts = allProducts.filter(item => item.categoryId === product.categoryId && item.id !== product.id).slice(0, 4);
  const fragments = [crumbs, layout];
  if (relatedProducts.length) {
    const related = document.createElement('section'); related.className = 'catalog-related';
    const heading = document.createElement('h2'); heading.textContent = `More from ${category?.name || 'this collection'}`;
    const grid = document.createElement('div'); grid.className = 'catalog-products-grid';
    grid.append(...relatedProducts.map(buildProductCard));
    related.append(heading, grid);
    fragments.push(related);
  }
  content.replaceChildren(...fragments);
  document.title = `${product.name} — Wudyhub`;
}

async function loadPage() {
  const response = await fetch('/api/catalog', { cache: 'no-store' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Could not load the furniture catalogue.');
  categories = data.categories || [];
  const products = (data.products || []).map(product => ({ ...product, id: String(product.id), price: Number(product.price), specifications: Array.isArray(product.specifications) ? product.specifications : [] }));
  categories.forEach(category => {
    const link = document.createElement('a');
    link.href = `/catalog/${encodeURIComponent(category.id)}`;
    link.textContent = category.name;
    categoryNav.append(link);
  });
  const parts = location.pathname.split('/').filter(Boolean);
  if (parts[0] === 'product' && parts[1]) {
    const product = products.find(item => item.id === decodeURIComponent(parts[1]));
    if (!product) throw new Error('That product could not be found. Browse the catalogue to see available furniture.');
    renderProduct(product, categories, products);
  } else {
    const category = parts[0] === 'catalog' && parts[1] ? categories.find(item => item.id === decodeURIComponent(parts[1])) : null;
    if (parts[0] === 'catalog' && parts[1] && !category) throw new Error('That furniture collection could not be found.');
    renderCategory(category, products);
  }
  refreshBagCount();
}

window.addEventListener('storage', refreshBagCount);
loadPage().catch(error => {
  content.textContent = error.message;
  content.classList.add('catalog-error');
});
