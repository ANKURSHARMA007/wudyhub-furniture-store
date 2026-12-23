const alertBox = document.querySelector('.catalog-alert');
const categoryForm = document.querySelector('#category-form');
const productForm = document.querySelector('#product-form');
const fileInput = document.querySelector('#product-image-files');
let catalog = { categories: [], products: [] };
let categoryEditId = null;
let productImages = [];

function showAlert(message, error = false) {
  alertBox.textContent = message;
  alertBox.classList.toggle('error', error);
}

async function request(url, options = {}) {
  const response = await fetch(url, options);
  let data = {};
  try { data = await response.json(); } catch {}
  if (!response.ok) {
    if (response.status === 401) throw new Error('Admin login is required. Reload this page and sign in.');
    throw new Error(data.error || `Request failed (${response.status}).`);
  }
  return data;
}

function makeLabel(text) {
  const label = document.createElement('label');
  label.textContent = text;
  return label;
}

function clearProductForm() {
  productImages.forEach(image => { if (image.preview) URL.revokeObjectURL(image.preview); });
  productImages = [];
  productForm.reset();
  productForm.elements.productId.value = '';
  productForm.elements.position.value = String(catalog.products.length);
  productForm.elements.active.checked = true;
  productForm.elements.featured.checked = true;
  renderSpecifications([]);
  fileInput.value = '';
  renderImages();
  productForm.elements.name.focus();
}

function clearCategoryForm() {
  categoryEditId = null;
  categoryForm.reset();
  categoryForm.elements.position.value = String(catalog.categories.length);
  categoryForm.querySelector('button[type="submit"]').innerHTML = 'Add category <span>+</span>';
  document.querySelector('#cancel-category-edit').hidden = true;
}

function renderCategories() {
  const list = document.querySelector('#category-list');
  const select = productForm.elements.categoryId;
  const selectedCategory = select.value;
  select.replaceChildren();
  catalog.categories.forEach(category => {
    const option = document.createElement('option');
    option.value = category.id;
    option.textContent = category.name;
    select.append(option);
  });
  if (catalog.categories.some(category => category.id === selectedCategory)) {
    select.value = selectedCategory;
  }
  list.replaceChildren();
  catalog.categories.forEach(category => {
    const count = catalog.products.filter(product => product.categoryId === category.id).length;
    const row = document.createElement('article');
    row.className = 'catalog-category-row';
    const text = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = category.name;
    const description = document.createElement('small');
    description.textContent = category.description || `${count} product${count === 1 ? '' : 's'}`;
    text.append(title, description);
    const actions = document.createElement('div');
    actions.className = 'catalog-row-actions';
    actions.append(
      actionButton('Edit', 'edit-category', category.id),
      actionButton('Delete', 'delete-category', category.id),
    );
    row.append(text, actions);
    list.append(row);
  });
  if (!catalog.categories.length) {
    const empty = document.createElement('p');
    empty.className = 'catalog-empty';
    empty.textContent = 'Add a category before creating products.';
    list.append(empty);
  }
  productForm.querySelector('button[type="submit"]').disabled = !catalog.categories.length;
}

function actionButton(label, action, id) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'catalog-action';
  button.setAttribute(`data-${action}`, id);
  button.textContent = label;
  return button;
}

function renderProducts() {
  const list = document.querySelector('#product-list');
  list.replaceChildren();
  catalog.products.forEach(product => {
    const row = document.createElement('article');
    row.className = 'catalog-product-row';
    const image = document.createElement('img');
    image.src = product.images[0]?.url || '/assets/hero-storage.png';
    image.alt = product.images[0]?.alt || product.name;
    const details = document.createElement('div');
    details.className = 'catalog-product-row-details';
    const title = document.createElement('strong');
    title.textContent = product.name;
    const category = catalog.categories.find(value => value.id === product.categoryId);
    const subtitle = document.createElement('small');
    subtitle.textContent = `${category?.name || 'Unknown category'} · ₹${Number(product.price).toLocaleString('en-IN')} · ${product.active ? 'Visible' : 'Hidden'} · ${product.availableQuantity} available · ${product.reservedQuantity} reserved · ${product.images.length} image${product.images.length === 1 ? '' : 's'}`;
    details.append(title, subtitle);
    const actions = document.createElement('div');
    actions.className = 'catalog-row-actions';
    actions.append(actionButton('Edit', 'edit-product', product.id), actionButton('Delete', 'delete-product', product.id));
    row.append(image, details, actions);
    list.append(row);
  });
  if (!catalog.products.length) {
    const empty = document.createElement('p');
    empty.className = 'catalog-empty';
    empty.textContent = 'No products yet. Use Add product to create the first listing.';
    list.append(empty);
  }
}

function renderImages() {
  const list = document.querySelector('#product-image-list');
  list.replaceChildren();
  if (!productImages.length) {
    const empty = document.createElement('p');
    empty.className = 'catalog-empty';
    empty.textContent = 'No images added yet.';
    list.append(empty);
    return;
  }
  productImages.forEach((image, index) => {
    const row = document.createElement('article');
    row.className = 'catalog-image-row';
    const preview = document.createElement('img');
    preview.src = image.preview || image.url;
    preview.alt = image.alt || `Product image ${index + 1}`;
    const alt = document.createElement('input');
    alt.type = 'text';
    alt.maxLength = 160;
    alt.value = image.alt || '';
    alt.placeholder = `Image ${index + 1} description`;
    alt.setAttribute('aria-label', `Image ${index + 1} description`);
    alt.addEventListener('input', () => { image.alt = alt.value; preview.alt = alt.value; });
    const actions = document.createElement('div');
    actions.className = 'catalog-image-actions';
    const up = actionButton('↑', 'move-image-up', String(index));
    up.disabled = index === 0;
    up.setAttribute('aria-label', `Move image ${index + 1} earlier`);
    const down = actionButton('↓', 'move-image-down', String(index));
    down.disabled = index === productImages.length - 1;
    down.setAttribute('aria-label', `Move image ${index + 1} later`);
    const remove = actionButton('Remove', 'remove-image', String(index));
    actions.append(up, down, remove);
    row.append(preview, alt, actions);
    list.append(row);
  });
}

function renderSpecifications(specifications = []) {
  const list = document.querySelector('#product-specification-list');
  list.replaceChildren();
  specifications.forEach(specification => {
    const row = document.createElement('div');
    row.className = 'catalog-specification-row';
    const label = document.createElement('input');
    label.type = 'text';
    label.maxLength = 60;
    label.value = specification.label || '';
    label.placeholder = 'e.g. Dimensions';
    label.setAttribute('aria-label', 'Specification name');
    const value = document.createElement('input');
    value.type = 'text';
    value.maxLength = 300;
    value.value = specification.value || '';
    value.placeholder = 'e.g. 120 × 45 × 180 cm (W × D × H)';
    value.setAttribute('aria-label', 'Specification value');
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'catalog-action';
    remove.dataset.removeSpecification = '';
    remove.textContent = 'Remove';
    remove.setAttribute('aria-label', 'Remove specification');
    row.append(label, value, remove);
    list.append(row);
  });
}

function renderCatalog() {
  renderCategories();
  renderProducts();
  if (!productForm.elements.categoryId.value && catalog.categories.length) {
    productForm.elements.categoryId.value = catalog.categories[0].id;
  }
}

async function loadCatalog() {
  catalog = await request('/api/admin/catalog');
  renderCatalog();
}

function editCategory(category) {
  categoryEditId = category.id;
  categoryForm.elements.name.value = category.name;
  categoryForm.elements.description.value = category.description;
  categoryForm.elements.position.value = String(category.position);
  categoryForm.querySelector('button[type="submit"]').innerHTML = 'Save category <span>→</span>';
  document.querySelector('#cancel-category-edit').hidden = false;
  categoryForm.elements.name.focus();
}

function editProduct(product) {
  clearProductForm();
  productForm.elements.productId.value = product.id;
  productForm.elements.name.value = product.name;
  productForm.elements.categoryId.value = product.categoryId;
  productForm.elements.price.value = String(product.price);
  productForm.elements.stockQuantity.value = String(product.stockQuantity);
  productForm.elements.shortDescription.value = product.shortDescription;
  productForm.elements.description.value = product.description;
  productForm.elements.position.value = String(product.position);
  productForm.elements.active.checked = product.active;
  productForm.elements.featured.checked = product.featured;
  productForm.elements.isNew.checked = product.isNew;
  productForm.elements.bestseller.checked = product.bestseller;
  productImages = product.images.map(image => ({ ...image }));
  renderImages();
  renderSpecifications(product.specifications || []);
  productForm.elements.name.focus();
}

function fileAsBase64(file) {
  return file.arrayBuffer().then(buffer => {
    const bytes = new Uint8Array(buffer);
    let binary = '';
    for (let offset = 0; offset < bytes.length; offset += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
    }
    return btoa(binary);
  });
}

async function uploadImage(image) {
  if (!image.file) return { url: image.url, alt: image.alt };
  const data = await fileAsBase64(image.file);
  const uploaded = await request('/api/admin/product-images', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ type: image.file.type, data }),
  });
  image.url = uploaded.url;
  image.file = null;
  return { url: image.url, alt: image.alt };
}

fileInput.addEventListener('change', () => {
  const incoming = [...fileInput.files];
  if (productImages.length + incoming.length > 8) {
    showAlert('A product can have up to eight images.', true);
    fileInput.value = '';
    return;
  }
  const invalid = incoming.find(file => !['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 5_000_000);
  if (invalid) {
    showAlert('Choose PNG, JPEG, or WebP images smaller than 5 MB each.', true);
    fileInput.value = '';
    return;
  }
  incoming.forEach(file => productImages.push({
    file,
    preview: URL.createObjectURL(file),
    alt: file.name.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' '),
  }));
  fileInput.value = '';
  renderImages();
});

document.querySelector('#product-image-list').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  const index = Number(Object.values(button.dataset)[0]);
  if (!Number.isInteger(index)) return;
  if (button.dataset.removeImage !== undefined) {
    const [removed] = productImages.splice(index, 1);
    if (removed.preview) URL.revokeObjectURL(removed.preview);
  } else if (button.dataset.moveImageUp !== undefined && index > 0) {
    [productImages[index - 1], productImages[index]] = [productImages[index], productImages[index - 1]];
  } else if (button.dataset.moveImageDown !== undefined && index < productImages.length - 1) {
    [productImages[index + 1], productImages[index]] = [productImages[index], productImages[index + 1]];
  } else {
    return;
  }
  renderImages();
});

document.querySelector('#add-product-specification').addEventListener('click', () => {
  const list = document.querySelector('#product-specification-list');
  if (list.children.length >= 30) {
    showAlert('A product can have up to 30 specifications.', true);
    return;
  }
  renderSpecifications([
    ...[...list.querySelectorAll('.catalog-specification-row')].map(row => ({
      label: row.querySelector('input[aria-label="Specification name"]').value,
      value: row.querySelector('input[aria-label="Specification value"]').value,
    })),
    { label: '', value: '' },
  ]);
  list.lastElementChild.querySelector('input').focus();
});

document.querySelector('#product-specification-list').addEventListener('click', event => {
  if (!event.target.closest('[data-remove-specification]')) return;
  const list = document.querySelector('#product-specification-list');
  const specifications = [...list.querySelectorAll('.catalog-specification-row')]
    .filter(row => row !== event.target.closest('.catalog-specification-row'))
    .map(row => ({
      label: row.querySelector('input[aria-label="Specification name"]').value,
      value: row.querySelector('input[aria-label="Specification value"]').value,
    }));
  renderSpecifications(specifications);
});

categoryForm.addEventListener('submit', async event => {
  event.preventDefault();
  if (!categoryForm.reportValidity()) return;
  const editing = Boolean(categoryEditId);
  const button = categoryForm.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const payload = Object.fromEntries(new FormData(categoryForm));
    const url = categoryEditId ? `/api/admin/categories/${encodeURIComponent(categoryEditId)}` : '/api/admin/categories';
    await request(url, {
      method: categoryEditId ? 'PUT' : 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(payload),
    });
    clearCategoryForm();
    await loadCatalog();
    showAlert(editing ? 'Category saved.' : 'Category added.');
  } catch (error) {
    showAlert(error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.querySelector('#category-list').addEventListener('click', async event => {
  const edit = event.target.closest('[data-edit-category]');
  const remove = event.target.closest('[data-delete-category]');
  if (edit) {
    const category = catalog.categories.find(value => value.id === edit.dataset.editCategory);
    if (category) editCategory(category);
  }
  if (remove) {
    const category = catalog.categories.find(value => value.id === remove.dataset.deleteCategory);
    if (!category || !window.confirm(`Delete category “${category.name}”?`)) return;
    try {
      await request(`/api/admin/categories/${encodeURIComponent(category.id)}`, { method: 'DELETE' });
      await loadCatalog();
      showAlert('Category deleted.');
    } catch (error) { showAlert(error.message, true); }
  }
});

productForm.addEventListener('submit', async event => {
  event.preventDefault();
  if (!productForm.reportValidity()) return;
  const button = productForm.querySelector('button[type="submit"]');
  button.disabled = true;
  showAlert('Saving product and images…');
  try {
    const uploadedImages = [];
    for (const image of productImages) uploadedImages.push(await uploadImage(image));
    const payload = {
      name: productForm.elements.name.value,
      categoryId: productForm.elements.categoryId.value,
      price: Number(productForm.elements.price.value),
      stockQuantity: Number(productForm.elements.stockQuantity.value),
      shortDescription: productForm.elements.shortDescription.value,
      description: productForm.elements.description.value,
      specifications: [...document.querySelectorAll('#product-specification-list .catalog-specification-row')].map(row => ({
        label: row.querySelector('input[aria-label="Specification name"]').value,
        value: row.querySelector('input[aria-label="Specification value"]').value,
      })),
      position: Number(productForm.elements.position.value),
      active: productForm.elements.active.checked,
      featured: productForm.elements.featured.checked,
      isNew: productForm.elements.isNew.checked,
      bestseller: productForm.elements.bestseller.checked,
      images: uploadedImages,
    };
    const productId = productForm.elements.productId.value;
    await request(productId ? `/api/admin/products/${encodeURIComponent(productId)}` : '/api/admin/products', {
      method: productId ? 'PUT' : 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(payload),
    });
    clearProductForm();
    await loadCatalog();
    showAlert('Product saved.');
  } catch (error) {
    showAlert(error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.querySelector('#product-list').addEventListener('click', async event => {
  const edit = event.target.closest('[data-edit-product]');
  const remove = event.target.closest('[data-delete-product]');
  if (edit) {
    const product = catalog.products.find(value => value.id === edit.dataset.editProduct);
    if (product) editProduct(product);
  }
  if (remove) {
    const product = catalog.products.find(value => value.id === remove.dataset.deleteProduct);
    if (!product || !window.confirm(`Delete product “${product.name}”?`)) return;
    try {
      await request(`/api/admin/products/${encodeURIComponent(product.id)}`, { method: 'DELETE' });
      if (productForm.elements.productId.value === product.id) clearProductForm();
      await loadCatalog();
      showAlert('Product deleted.');
    } catch (error) { showAlert(error.message, true); }
  }
});

document.querySelector('#new-product').addEventListener('click', clearProductForm);
document.querySelector('#cancel-product-edit').addEventListener('click', clearProductForm);
document.querySelector('#cancel-category-edit').addEventListener('click', clearCategoryForm);
loadCatalog().catch(error => showAlert(error.message, true));
