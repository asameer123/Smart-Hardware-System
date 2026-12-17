import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import api, { apiFetch, extractResults, formatCurrency } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, SkeletonRows, StatusBadge, confirmAction, downloadBlob, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';

interface Option { value: string; label: string }

const EMPTY_FORM: Record<string, any> = {
  sku: '', barcode: '', name: '', slug: '', short_description: '', description: '',
  price: '', old_price: '', discount_price: '', cost_price: '', weight_kg: '1',
  category: '', brand: '', supplier: '', image: '', tax_class: 'standard',
  is_active: true, is_featured: false, is_bestseller: false,
  low_stock_threshold: 2, reorder_quantity: 0, initial_stock: 0, specifications: '{}',
};

export default function ProductsPage() {
  const [searchParams] = useSearchParams();
  const initialQ = searchParams.get('q') ?? '';
  const [categoryFilter, setCategoryFilter] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const extraParams: Record<string, unknown> = {};
  if (categoryFilter) extraParams.category = categoryFilter;
  if (brandFilter) extraParams.brand = brandFilter;
  if (statusFilter) extraParams.is_active = statusFilter === 'active' ? 'true' : 'false';

  const list = useResourceList('products', extraParams, 20);
  const [categories, setCategories] = useState<Option[]>([]);
  const [brands, setBrands] = useState<Option[]>([]);
  const [suppliers, setSuppliers] = useState<Option[]>([]);

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<any | null>(null);
  const [form, setForm] = useState<Record<string, any>>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [imagesFor, setImagesFor] = useState<any | null>(null);
  const [uploading, setUploading] = useState(false);
  const imageInputRef = useRef<HTMLInputElement>(null);

  const [variantsFor, setVariantsFor] = useState<any | null>(null);
  const [variantForm, setVariantForm] = useState<Record<string, any>>({ name: '', sku: '', price: '', stock_quantity: 0, options: '{}', is_active: true });
  const [editingVariant, setEditingVariant] = useState<any | null>(null);
  const [savingVariant, setSavingVariant] = useState(false);

  const [exporting, setExporting] = useState(false);
  const importRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (initialQ) list.setSearch(initialQ);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const [cats, brs, sups] = await Promise.all([
          api.list('categories', { page_size: 200 }),
          api.list('brands', { page_size: 200 }),
          api.list('suppliers', { page_size: 200 }),
        ]);
        const toOpt = (rows: any[], labelKey = 'name') => extractResults(rows).map((r: any) => ({ value: String(r.id), label: String(r[labelKey] ?? r.id) }));
        setCategories(toOpt(cats));
        setBrands(toOpt(brs));
        setSuppliers(extractResults(sups).map((r: any) => ({ value: String(r.id), label: String(r.name ?? r.id) })));
      } catch { /* selects stay empty; server validates */ }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const set = (k: string) => (e: any) => setForm((f) => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));

  const openCreate = () => {
    setEditing(null);
    setForm({ ...EMPTY_FORM });
    setFormError(null);
    setFormOpen(true);
  };

  const openEdit = (row: any) => {
    setEditing(row);
    setForm({
      sku: row.sku ?? '', barcode: row.barcode ?? '', name: row.name ?? '', slug: row.slug ?? '',
      short_description: row.short_description ?? '', description: row.description ?? '',
      price: row.price ?? '', old_price: row.old_price ?? '', discount_price: row.discount_price ?? '',
      cost_price: row.cost_price ?? '', weight_kg: row.weight_kg ?? '1',
      category: row.category ?? '', brand: row.brand ?? '', supplier: row.supplier ?? '',
      image: row.image ?? '', tax_class: row.tax_class ?? 'standard',
      is_active: !!row.is_active, is_featured: !!row.is_featured, is_bestseller: !!row.is_bestseller,
      low_stock_threshold: row.low_stock_threshold ?? 2, reorder_quantity: row.reorder_quantity ?? 0,
      initial_stock: 0,
      specifications: typeof row.specifications === 'object' && row.specifications !== null
        ? JSON.stringify(row.specifications, null, 2) : String(row.specifications ?? '{}'),
    });
    setFormError(null);
    setFormOpen(true);
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    let specifications: any = {};
    const specText = String(form.specifications ?? '{}').trim();
    if (specText) {
      try { specifications = JSON.parse(specText); }
      catch { setFormError('Specifications must be valid JSON (e.g. {"Weight": "1 kg"}).'); return; }
    }
    const payload: Record<string, any> = {
      sku: form.sku, barcode: form.barcode || '', name: form.name, slug: form.slug || '',
      short_description: form.short_description || '', description: form.description || '',
      price: form.price === '' ? null : Number(form.price),
      old_price: form.old_price === '' ? null : Number(form.old_price),
      discount_price: form.discount_price === '' ? null : Number(form.discount_price),
      cost_price: form.cost_price === '' ? null : Number(form.cost_price),
      weight_kg: form.weight_kg === '' ? null : Number(form.weight_kg),
      category: form.category === '' ? null : Number(form.category),
      brand: form.brand === '' ? null : Number(form.brand),
      supplier: form.supplier === '' ? null : Number(form.supplier),
      image: form.image || '', tax_class: form.tax_class,
      is_active: Boolean(form.is_active), is_featured: Boolean(form.is_featured), is_bestseller: Boolean(form.is_bestseller),
      low_stock_threshold: Number(form.low_stock_threshold ?? 0),
      reorder_quantity: Number(form.reorder_quantity ?? 0),
      specifications,
    };
    if (!editing) payload.initial_stock = Number(form.initial_stock ?? 0);
    setSaving(true);
    try {
      if (editing) await api.update('products', editing.id, payload);
      else await api.create('products', payload);
      toast(editing ? 'Product updated.' : 'Product created.', 'success');
      setFormOpen(false);
      await list.reload();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : 'Could not save the product.');
    } finally { setSaving(false); }
  };

  const onArchiveToggle = async (row: any) => {
    const archiving = row.is_active;
    const ok = await confirmAction(
      archiving ? 'Archive product?' : 'Restore product?',
      archiving ? `"${row.name}" will be hidden from the storefront. Its data is kept.` : `"${row.name}" will become visible on the storefront again.`,
    );
    if (!ok) return;
    try {
      if (archiving) await api.remove('products', row.id);
      else await api.action('products', row.id, 'restore');
      toast(archiving ? 'Product archived.' : 'Product restored.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not update this product.', 'error');
    }
  };

  const onDuplicate = async (row: any) => {
    try {
      const created: any = await api.action('products', row.id, 'duplicate');
      toast(`Duplicated as ${created?.sku ?? 'a new product'}.`, 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not duplicate this product.', 'error');
    }
  };

  const onUploadImage = async (file: File) => {
    if (!imagesFor) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('image', file);
      await apiFetch(`/crm/products/${imagesFor.id}/images/`, { method: 'POST', body: fd });
      toast('Image uploaded.', 'success');
      const fresh = await api.get('products', imagesFor.id);
      setImagesFor(fresh);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Image upload failed.', 'error');
    } finally { setUploading(false); }
  };

  const onImageAction = async (img: any, action: 'primary' | 'delete') => {
    if (!imagesFor) return;
    try {
      if (action === 'primary') await apiFetch(`/crm/products/${imagesFor.id}/images/${img.id}/`, { method: 'PATCH', body: { is_primary: true } });
      else {
        const ok = await confirmAction('Delete image?', 'This product image will be removed.');
        if (!ok) return;
        await apiFetch(`/crm/products/${imagesFor.id}/images/${img.id}/`, { method: 'DELETE' });
      }
      const fresh = await api.get('products', imagesFor.id);
      setImagesFor(fresh);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not update the image.', 'error');
    }
  };

  const openVariants = (row: any) => {
    setVariantsFor(row);
    setEditingVariant(null);
    setVariantForm({ name: '', sku: '', price: '', stock_quantity: 0, options: '{}', is_active: true });
  };

  const onSaveVariant = async (e: FormEvent) => {
    e.preventDefault();
    if (!variantsFor) return;
    let options: any = {};
    const optText = String(variantForm.options ?? '{}').trim();
    if (optText) {
      try { options = JSON.parse(optText); }
      catch { toast('Variant options must be valid JSON.', 'error'); return; }
    }
    const payload = {
      product: variantsFor.id,
      name: variantForm.name, sku: variantForm.sku,
      price: Number(variantForm.price),
      stock_quantity: Number(variantForm.stock_quantity ?? 0),
      options, is_active: Boolean(variantForm.is_active),
    };
    setSavingVariant(true);
    try {
      if (editingVariant) await api.update('product-variants', editingVariant.id, payload);
      else await api.create('product-variants', payload);
      toast(editingVariant ? 'Variant updated.' : 'Variant created.', 'success');
      const fresh = await api.get('products', variantsFor.id);
      setVariantsFor(fresh);
      setEditingVariant(null);
      setVariantForm({ name: '', sku: '', price: '', stock_quantity: 0, options: '{}', is_active: true });
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not save the variant.', 'error');
    } finally { setSavingVariant(false); }
  };

  const onExport = async () => {
    setExporting(true);
    try {
      const csv = await apiFetch('/crm/products/export/', { raw: true });
      downloadBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), 'products.csv');
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Export failed.', 'error');
    } finally { setExporting(false); }
  };

  const onImport = async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res: any = await apiFetch('/crm/products/import/', { method: 'POST', body: fd });
      toast(`Import finished: ${res?.created ?? 0} created, ${res?.updated ?? 0} updated.`, 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Import failed.', 'error');
    }
  };

  const selectField = (label: string, name: string, options: Option[], allowEmpty = true) => (
    <Field label={label}>
      <select className={inputCls} value={String(form[name] ?? '')} onChange={set(name)}>
        {allowEmpty ? <option value="">— None —</option> : <option value="">Select…</option>}
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );

  const checkField = (label: string, name: string) => (
    <Field label={label}>
      <label className="flex h-10 items-center gap-2 rounded-lg border border-line px-3">
        <input type="checkbox" checked={Boolean(form[name])} onChange={set(name)} />
        <span className="text-sm text-neutral-600">{form[name] ? 'Yes' : 'No'}</span>
      </label>
    </Field>
  );

  return (
    <div>
      <PageHeader
        title="Products"
        subtitle="Catalogue, pricing, stock thresholds, images and variants."
        actions={(
          <>
            <Btn variant="secondary" onClick={() => void onExport()} disabled={exporting}>
              <span className="material-symbols-outlined text-[18px]">download</span> {exporting ? 'Exporting…' : 'Export CSV'}
            </Btn>
            <Btn variant="secondary" onClick={() => importRef.current?.click()}>
              <span className="material-symbols-outlined text-[18px]">upload</span> Import CSV
            </Btn>
            <input ref={importRef} type="file" accept=".csv" className="hidden" aria-label="Import products CSV"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void onImport(f); e.target.value = ''; }} />
            <Btn onClick={openCreate}><span className="material-symbols-outlined text-[18px]">add</span> New product</Btn>
          </>
        )}
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search name, SKU…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search products" />
        </div>
        <select className={`${inputCls} w-auto`} value={categoryFilter} onChange={(e) => { setCategoryFilter(e.target.value); list.setPage(1); }} aria-label="Filter by category">
          <option value="">All categories</option>
          {categories.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
        <select className={`${inputCls} w-auto`} value={brandFilter} onChange={(e) => { setBrandFilter(e.target.value); list.setPage(1); }} aria-label="Filter by brand">
          <option value="">All brands</option>
          {brands.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
        </select>
        <select className={`${inputCls} w-auto`} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); list.setPage(1); }} aria-label="Filter by status">
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="archived">Archived</option>
        </select>
        <span className="text-sm text-neutral-400">{list.count} total</span>
      </div>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="inventory_2" title="No products found" text="Try a different search or create the first product." action={<Btn onClick={openCreate}><span className="material-symbols-outlined text-[18px]">add</span> New product</Btn>} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Product</th>
                  <th className="px-4 py-3 font-semibold">Category</th>
                  <th className="px-4 py-3 font-semibold">Brand</th>
                  <th className="px-4 py-3 font-semibold">Price</th>
                  <th className="px-4 py-3 font-semibold">Cost</th>
                  <th className="px-4 py-3 font-semibold">Stock</th>
                  <th className="px-4 py-3 font-semibold">Rating</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((row: any) => (
                  <tr key={row.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        {row.image ? (
                          <img src={row.image} alt="" className="h-10 w-10 shrink-0 rounded-lg border border-line object-cover" loading="lazy" />
                        ) : (
                          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-dashed border-line bg-surface text-neutral-300">
                            <span className="material-symbols-outlined text-[20px]">image_not_supported</span>
                          </span>
                        )}
                        <span className="min-w-0">
                          <span className="block max-w-[280px] truncate font-medium">{row.name || 'Untitled product'}</span>
                          <span className="block text-xs text-neutral-400">{row.sku}</span>
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3">{row.category_name ?? '—'}</td>
                    <td className="px-4 py-3">{row.brand_name ?? '—'}</td>
                    <td className="px-4 py-3 font-medium">{formatCurrency(row.selling_price ?? row.price)}</td>
                    <td className="px-4 py-3 text-neutral-500">{row.cost_price != null ? formatCurrency(row.cost_price) : '—'}</td>
                    <td className="px-4 py-3">
                      <span className="font-medium">{row.available_stock ?? row.stock_quantity ?? 0}</span>{' '}
                      <StatusBadge value={row.stock_status} />
                    </td>
                    <td className="px-4 py-3">{row.rating ?? '—'} <span className="text-xs text-neutral-400">({row.review_count ?? 0})</span></td>
                    <td className="px-4 py-3">{row.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="gray">Archived</Badge>}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-0.5">
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title="Images" aria-label={`Images for ${row.sku}`} onClick={() => setImagesFor(row)}>
                          <span className="material-symbols-outlined text-[18px]">photo_library</span>
                        </button>
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title="Variants" aria-label={`Variants for ${row.sku}`} onClick={() => openVariants(row)}>
                          <span className="material-symbols-outlined text-[18px]">tune</span>
                        </button>
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title="Duplicate" aria-label={`Duplicate ${row.sku}`} onClick={() => void onDuplicate(row)}>
                          <span className="material-symbols-outlined text-[18px]">content_copy</span>
                        </button>
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title="Edit" aria-label={`Edit ${row.sku}`} onClick={() => openEdit(row)}>
                          <span className="material-symbols-outlined text-[18px]">edit</span>
                        </button>
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title={row.is_active ? 'Archive' : 'Restore'} aria-label={`${row.is_active ? 'Archive' : 'Restore'} ${row.sku}`} onClick={() => void onArchiveToggle(row)}>
                          <span className="material-symbols-outlined text-[18px]">{row.is_active ? 'archive' : 'unarchive'}</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="mt-4 flex items-center justify-between">
        <span className="text-sm text-neutral-400">Page {list.page} of {list.totalPages}</span>
        <Pagination page={list.page} totalPages={list.totalPages} onChange={(p) => { list.setPage(p); void list.reload(p); }} />
      </div>

      {/* Create/edit */}
      <Modal open={formOpen} onClose={() => setFormOpen(false)} title={editing ? `Edit product — ${editing.sku}` : 'New product'} wide>
        <form onSubmit={onSubmit} noValidate>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="SKU *"><input className={inputCls} value={String(form.sku ?? '')} onChange={set('sku')} required placeholder="e.g. BOS-1" /></Field>
            <Field label="Name *"><input className={inputCls} value={String(form.name ?? '')} onChange={set('name')} required /></Field>
            <Field label="Barcode"><input className={inputCls} value={String(form.barcode ?? '')} onChange={set('barcode')} /></Field>
            <Field label="Slug" hint="Leave empty to auto-generate from the name."><input className={inputCls} value={String(form.slug ?? '')} onChange={set('slug')} /></Field>
            <Field label="Price (NPR) *"><input type="number" step="any" min="0" className={inputCls} value={String(form.price ?? '')} onChange={set('price')} required /></Field>
            <Field label="Cost price (NPR)" hint="Never shown to customers."><input type="number" step="any" min="0" className={inputCls} value={String(form.cost_price ?? '')} onChange={set('cost_price')} /></Field>
            <Field label="Old price (NPR)"><input type="number" step="any" min="0" className={inputCls} value={String(form.old_price ?? '')} onChange={set('old_price')} /></Field>
            <Field label="Discount price (NPR)"><input type="number" step="any" min="0" className={inputCls} value={String(form.discount_price ?? '')} onChange={set('discount_price')} /></Field>
            {selectField('Category *', 'category', categories, false)}
            {selectField('Brand', 'brand', brands)}
            {selectField('Supplier', 'supplier', suppliers)}
            <Field label="Tax class">
              <select className={inputCls} value={String(form.tax_class ?? 'standard')} onChange={set('tax_class')}>
                <option value="standard">Standard (13% VAT)</option>
                <option value="exempt">VAT exempt</option>
              </select>
            </Field>
            <Field label="Image URL" ><input className={inputCls} value={String(form.image ?? '')} onChange={set('image')} placeholder="https://…" /></Field>
            <Field label="Weight (kg)"><input type="number" step="any" min="0" className={inputCls} value={String(form.weight_kg ?? '')} onChange={set('weight_kg')} /></Field>
            <Field label="Low-stock threshold"><input type="number" min="0" className={inputCls} value={String(form.low_stock_threshold ?? '')} onChange={set('low_stock_threshold')} /></Field>
            <Field label="Reorder quantity"><input type="number" min="0" className={inputCls} value={String(form.reorder_quantity ?? '')} onChange={set('reorder_quantity')} /></Field>
            {!editing ? (
              <Field label="Initial stock" hint="Recorded in the default warehouse ledger."><input type="number" min="0" className={inputCls} value={String(form.initial_stock ?? 0)} onChange={set('initial_stock')} /></Field>
            ) : null}
            {checkField('Active', 'is_active')}
            {checkField('Featured', 'is_featured')}
            {checkField('Bestseller', 'is_bestseller')}
            <div className="sm:col-span-2">
              <Field label="Short description"><textarea className={inputCls} rows={2} value={String(form.short_description ?? '')} onChange={set('short_description')} /></Field>
            </div>
            <div className="sm:col-span-2">
              <Field label="Description"><textarea className={inputCls} rows={4} value={String(form.description ?? '')} onChange={set('description')} /></Field>
            </div>
            <div className="sm:col-span-2">
              <Field label="Specifications (JSON)" hint='Object shown on the product page, e.g. {"Weight": "1 kg", "Warranty": "1 year"}'>
                <textarea className={`${inputCls} font-mono text-xs`} rows={3} value={String(form.specifications ?? '{}')} onChange={set('specifications')} />
              </Field>
            </div>
          </div>
          {formError ? (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700" role="alert">
              <span className="material-symbols-outlined text-[18px]">error</span><span>{formError}</span>
            </div>
          ) : null}
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setFormOpen(false)}>Cancel</Btn>
            <Btn type="submit" disabled={saving}>{saving ? 'Saving…' : editing ? 'Save changes' : 'Create product'}</Btn>
          </div>
        </form>
      </Modal>

      {/* Images */}
      <Modal open={!!imagesFor} onClose={() => setImagesFor(null)} title={imagesFor ? `Images — ${imagesFor.sku}` : 'Images'} wide>
        {imagesFor ? (
          <div>
            <div className="mb-4 flex items-center gap-2">
              <Btn onClick={() => imageInputRef.current?.click()} disabled={uploading}>
                <span className="material-symbols-outlined text-[18px]">upload</span> {uploading ? 'Uploading…' : 'Upload image'}
              </Btn>
              <input ref={imageInputRef} type="file" accept="image/*" className="hidden" aria-label="Upload product image"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void onUploadImage(f); e.target.value = ''; }} />
              <span className="text-xs text-neutral-400">The first image (or the one marked primary) is the storefront main image. The URL field in Edit also works.</span>
            </div>
            {(imagesFor.images ?? []).length === 0 ? (
              <p className="py-8 text-center text-sm text-neutral-400">No gallery images yet — the product image URL will be used.</p>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {(imagesFor.images ?? []).map((img: any) => (
                  <figure key={img.id} className="overflow-hidden rounded-xl border border-line">
                    {img.image ? <img src={img.image} alt={img.alt_text || ''} className="h-32 w-full object-cover" loading="lazy" /> : null}
                    <figcaption className="flex items-center justify-between px-3 py-2">
                      <span className="text-xs font-medium">{img.is_primary ? <Badge tone="orange">Primary</Badge> : <span className="text-neutral-400">#{img.sort_order}</span>}</span>
                      <span className="flex gap-1">
                        {!img.is_primary ? (
                          <button type="button" className="rounded p-1 text-brand hover:bg-orange-50" title="Set as primary" aria-label="Set as primary image" onClick={() => void onImageAction(img, 'primary')}>
                            <span className="material-symbols-outlined text-[18px]">star</span>
                          </button>
                        ) : null}
                        <button type="button" className="rounded p-1 text-red-500 hover:bg-red-50" title="Delete image" aria-label="Delete image" onClick={() => void onImageAction(img, 'delete')}>
                          <span className="material-symbols-outlined text-[18px]">delete</span>
                        </button>
                      </span>
                    </figcaption>
                  </figure>
                ))}
              </div>
            )}
          </div>
        ) : null}
      </Modal>

      {/* Variants */}
      <Modal open={!!variantsFor} onClose={() => setVariantsFor(null)} title={variantsFor ? `Variants — ${variantsFor.sku}` : 'Variants'} wide>
        {variantsFor ? (
          <div>
            {(variantsFor.variants ?? []).length === 0 ? (
              <p className="mb-4 text-sm text-neutral-400">No variants yet. Add one below (e.g. size or pack options).</p>
            ) : (
              <div className="mb-4 overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-line text-xs uppercase tracking-wide text-neutral-500">
                      <th className="py-2 pr-3 font-semibold">Name</th><th className="py-2 pr-3 font-semibold">SKU</th>
                      <th className="py-2 pr-3 font-semibold">Price</th><th className="py-2 pr-3 font-semibold">Stock</th>
                      <th className="py-2 pr-3 font-semibold">Active</th><th className="py-2 font-semibold" />
                    </tr>
                  </thead>
                  <tbody>
                    {(variantsFor.variants ?? []).map((v: any) => (
                      <tr key={v.id} className="border-b border-line/60 last:border-0">
                        <td className="py-2.5 pr-3 font-medium">{v.name}</td>
                        <td className="py-2.5 pr-3">{v.sku}</td>
                        <td className="py-2.5 pr-3">{formatCurrency(v.price)}</td>
                        <td className="py-2.5 pr-3">{v.stock_quantity}</td>
                        <td className="py-2.5 pr-3">{v.is_active ? <Badge tone="green">Active</Badge> : <Badge>Off</Badge>}</td>
                        <td className="py-2.5 text-right">
                          <button type="button" className="rounded p-1 text-neutral-500 hover:bg-neutral-100" aria-label={`Edit variant ${v.sku}`}
                            onClick={() => { setEditingVariant(v); setVariantForm({ name: v.name, sku: v.sku, price: v.price, stock_quantity: v.stock_quantity, options: JSON.stringify(v.options ?? {}, null, 2), is_active: !!v.is_active }); }}>
                            <span className="material-symbols-outlined text-[18px]">edit</span>
                          </button>
                          <button type="button" className="rounded p-1 text-red-500 hover:bg-red-50" aria-label={`Delete variant ${v.sku}`}
                            onClick={async () => {
                              const ok = await confirmAction('Delete variant?', `"${v.name}" will be removed from ${variantsFor.sku}.`);
                              if (!ok) return;
                              try {
                                await api.remove('product-variants', v.id);
                                const fresh = await api.get('products', variantsFor.id);
                                setVariantsFor(fresh);
                                await list.reload();
                              } catch (err) { toast(err instanceof ApiError ? err.message : 'Could not delete the variant.', 'error'); }
                            }}>
                            <span className="material-symbols-outlined text-[18px]">delete</span>
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <form onSubmit={onSaveVariant} className="rounded-xl border border-line bg-surface p-4" noValidate>
              <h3 className="mb-3 font-display text-sm font-bold">{editingVariant ? 'Edit variant' : 'Add variant'}</h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field label="Name *"><input className={inputCls} value={String(variantForm.name ?? '')} required onChange={(e) => setVariantForm((f) => ({ ...f, name: e.target.value }))} placeholder="e.g. 10 m pack" /></Field>
                <Field label="SKU *"><input className={inputCls} value={String(variantForm.sku ?? '')} required onChange={(e) => setVariantForm((f) => ({ ...f, sku: e.target.value }))} /></Field>
                <Field label="Price (NPR) *"><input type="number" step="any" min="0" className={inputCls} value={String(variantForm.price ?? '')} required onChange={(e) => setVariantForm((f) => ({ ...f, price: e.target.value }))} /></Field>
                <Field label="Stock"><input type="number" min="0" className={inputCls} value={String(variantForm.stock_quantity ?? 0)} onChange={(e) => setVariantForm((f) => ({ ...f, stock_quantity: e.target.value }))} /></Field>
                <div className="sm:col-span-2">
                  <Field label="Options (JSON)" hint='e.g. {"Length": "10 m"}'>
                    <textarea className={`${inputCls} font-mono text-xs`} rows={2} value={String(variantForm.options ?? '{}')} onChange={(e) => setVariantForm((f) => ({ ...f, options: e.target.value }))} />
                  </Field>
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={Boolean(variantForm.is_active)} onChange={(e) => setVariantForm((f) => ({ ...f, is_active: e.target.checked }))} /> Active
                </label>
              </div>
              <div className="mt-4 flex justify-end gap-2">
                {editingVariant ? <Btn variant="secondary" type="button" onClick={() => { setEditingVariant(null); setVariantForm({ name: '', sku: '', price: '', stock_quantity: 0, options: '{}', is_active: true }); }}>Cancel edit</Btn> : null}
                <Btn type="submit" disabled={savingVariant}>{savingVariant ? 'Saving…' : editingVariant ? 'Save variant' : 'Add variant'}</Btn>
              </div>
            </form>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
