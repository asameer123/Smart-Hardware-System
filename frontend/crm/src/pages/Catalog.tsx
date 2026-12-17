import { useEffect, useState } from 'react';
import api, { extractResults } from '../lib/api';
import { Badge, ResourcePage } from '../components/ui';
import type { ColumnDef, FieldDef } from '../components/ui';

export default function CatalogPage() {
  const [tab, setTab] = useState<'categories' | 'brands'>('categories');
  const [parentOptions, setParentOptions] = useState<{ value: string; label: string }[]>([]);

  useEffect(() => {
    (async () => {
      try {
        const data = await api.list('categories', { page_size: 200 });
        setParentOptions(extractResults(data).map((c: any) => ({ value: String(c.id), label: c.parent_name ? `${c.parent_name} › ${c.name}` : String(c.name) })));
      } catch { /* options optional */ }
    })();
  }, [tab]);

  const categoryFields: FieldDef[] = [
    { name: 'name', label: 'Name', required: true },
    { name: 'slug', label: 'Slug', placeholder: 'Auto-generated if empty' },
    { name: 'parent', label: 'Parent category', type: 'select', options: parentOptions },
    { name: 'image', label: 'Image URL' },
    { name: 'description', label: 'Description', type: 'textarea' },
    { name: 'sort_order', label: 'Sort order', type: 'number' },
    { name: 'is_featured', label: 'Featured', type: 'bool' },
    { name: 'is_active', label: 'Active', type: 'bool' },
  ];

  const categoryColumns: ColumnDef[] = [
    { key: 'name', label: 'Name', render: (r) => <span className="font-medium">{r.name}</span> },
    { key: 'slug', label: 'Slug' },
    { key: 'product_count', label: 'Products' },
    { key: 'children_count', label: 'Subcategories' },
    { key: 'is_featured', label: 'Featured', render: (r) => r.is_featured ? <Badge tone="orange">Featured</Badge> : <span className="text-neutral-300">—</span> },
    { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
  ];

  const brandFields: FieldDef[] = [
    { name: 'name', label: 'Name', required: true },
    { name: 'slug', label: 'Slug', placeholder: 'Auto-generated if empty' },
    { name: 'website', label: 'Website' },
    { name: 'description', label: 'Description', type: 'textarea' },
    { name: 'is_active', label: 'Active', type: 'bool' },
  ];

  const brandColumns: ColumnDef[] = [
    { key: 'name', label: 'Name', render: (r) => <span className="font-medium">{r.name}</span> },
    { key: 'slug', label: 'Slug' },
    { key: 'website', label: 'Website', render: (r) => r.website ? <a className="text-brand hover:underline" href={r.website} target="_blank" rel="noreferrer">{r.website}</a> : '—' },
    { key: 'product_count', label: 'Products' },
    { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
  ];

  const tabs = ([['categories', 'Categories'], ['brands', 'Brands']] as const).map(([key, label]) => (
    <button
      key={key}
      type="button"
      onClick={() => setTab(key)}
      className={`rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'bg-white text-neutral-600 border border-line hover:border-brand'}`}
      aria-pressed={tab === key}
    >
      {label}
    </button>
  ));

  return (
    <div>
      <div className="mb-5 flex gap-2">{tabs}</div>
      {tab === 'categories' ? (
        <ResourcePage
          title="Categories"
          subtitle="Storefront departments. Deleting a category with products is blocked by the server."
          endpoint="categories"
          icon="category"
          fields={categoryFields}
          columns={categoryColumns}
          defaults={{ is_active: true, sort_order: 0 }}
          transform={(v) => ({ ...v, parent: v.parent === '' || v.parent === null ? null : Number(v.parent), sort_order: Number(v.sort_order ?? 0) })}
          emptyTitle="No categories yet"
          emptyText="Create a top-level category to start organizing the catalogue."
        />
      ) : (
        <ResourcePage
          title="Brands"
          subtitle="Manufacturers shown on product cards and filters."
          endpoint="brands"
          icon="branding_watermark"
          fields={brandFields}
          columns={brandColumns}
          defaults={{ is_active: true }}
          emptyTitle="No brands yet"
          emptyText="Add your first brand — products can then be assigned to it."
        />
      )}
    </div>
  );
}
