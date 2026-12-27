import { useRef, useState } from 'react';
import api, { ApiError, apiFetch, formatDateTime } from '../lib/api';
import { Badge, PageHeader, ResourcePage, toast } from '../components/ui';
import type { ColumnDef, FieldDef } from '../components/ui';

type TabKey = 'coupons' | 'promotions' | 'banners';

const DISCOUNT_OPTIONS = [
  { value: 'percent', label: 'Percentage (%)' },
  { value: 'fixed', label: 'Fixed amount (NPR)' },
];

const couponFields: FieldDef[] = [
  { name: 'code', label: 'Code', required: true, placeholder: 'e.g. FESTIVE10' },
  { name: 'description', label: 'Description' },
  { name: 'discount_type', label: 'Discount type', type: 'select', options: DISCOUNT_OPTIONS },
  { name: 'discount_value', label: 'Discount value *', type: 'number', required: true },
  { name: 'min_purchase', label: 'Min. purchase (NPR)', type: 'number' },
  { name: 'max_discount', label: 'Max. discount (NPR)', type: 'number', hint: 'Leave empty for no cap.' },
  { name: 'usage_limit', label: 'Usage limit', type: 'number', hint: 'Leave empty for unlimited.' },
  { name: 'per_user_limit', label: 'Per-user limit', type: 'number' },
  { name: 'starts_at', label: 'Starts at', type: 'datetime' },
  { name: 'expires_at', label: 'Expires at', type: 'datetime' },
  { name: 'is_active', label: 'Active', type: 'bool' },
];

const couponColumns: ColumnDef[] = [
  { key: 'code', label: 'Code', render: (r) => <span className="font-mono font-semibold">{r.code}</span> },
  { key: 'discount', label: 'Discount', render: (r) => r.discount_type === 'percent' ? `${r.discount_value}%` : `NPR ${r.discount_value}` },
  { key: 'description', label: 'Description' },
  { key: 'used_count', label: 'Used' },
  { key: 'expires_at', label: 'Expires', render: (r) => formatDateTime(r.expires_at) },
  { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
];

const promotionFields: FieldDef[] = [
  { name: 'name', label: 'Name', required: true },
  { name: 'description', label: 'Description', type: 'textarea' },
  { name: 'discount_type', label: 'Discount type', type: 'select', options: DISCOUNT_OPTIONS },
  { name: 'discount_value', label: 'Discount value *', type: 'number', required: true },
  { name: 'products', label: 'Product IDs', hint: 'Comma-separated product IDs. Leave empty to apply store-wide.' },
  { name: 'categories', label: 'Category IDs', hint: 'Comma-separated category IDs.' },
  { name: 'starts_at', label: 'Starts at', type: 'datetime' },
  { name: 'ends_at', label: 'Ends at', type: 'datetime' },
  { name: 'priority', label: 'Priority', type: 'number', hint: 'Higher runs first when promotions overlap.' },
  { name: 'is_active', label: 'Active', type: 'bool' },
];

const promotionColumns: ColumnDef[] = [
  { key: 'name', label: 'Name', render: (r) => <span className="font-medium">{r.name}</span> },
  { key: 'discount', label: 'Discount', render: (r) => r.discount_type === 'percent' ? `${r.discount_value}%` : `NPR ${r.discount_value}` },
  { key: 'scope', label: 'Applies to', render: (r) => {
    const parts: string[] = [];
    if ((r.products ?? []).length) parts.push(`${r.products.length} products`);
    if ((r.categories ?? []).length) parts.push(`${r.categories.length} categories`);
    return parts.length ? parts.join(' + ') : 'All products';
  } },
  { key: 'priority', label: 'Priority' },
  { key: 'ends_at', label: 'Ends', render: (r) => formatDateTime(r.ends_at) },
  { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
];

const bannerFields: FieldDef[] = [
  { name: 'title', label: 'Title', required: true },
  { name: 'subtitle', label: 'Subtitle' },
  { name: 'link_url', label: 'Link URL', placeholder: 'products.html or https://…' },
  { name: 'cta_text', label: 'Button text' },
  { name: 'placement', label: 'Placement', type: 'select', options: [
    { value: 'hero', label: 'Hero' }, { value: 'home', label: 'Homepage' }, { value: 'offer', label: 'Offer strip' },
  ] },
  { name: 'sort_order', label: 'Sort order', type: 'number' },
  { name: 'starts_at', label: 'Starts at', type: 'datetime' },
  { name: 'expires_at', label: 'Expires at', type: 'datetime' },
  { name: 'is_active', label: 'Active', type: 'bool' },
];

const bannerColumns: ColumnDef[] = [
  { key: 'title', label: 'Title', render: (r) => (
    <span className="flex items-center gap-2.5">
      {r.image_url ? <img src={r.image_url} alt="" className="h-9 w-14 rounded-md border border-line object-cover" loading="lazy" /> : null}
      <span className="font-medium">{r.title}</span>
    </span>
  ) },
  { key: 'placement', label: 'Placement', render: (r) => <Badge tone="blue">{r.placement}</Badge> },
  { key: 'link_url', label: 'Link' },
  { key: 'sort_order', label: 'Order' },
  { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
];

function idsToList(value: unknown): number[] {
  if (Array.isArray(value)) return value.map((v) => Number(v)).filter((n) => Number.isInteger(n));
  return String(value ?? '').split(',').map((s) => Number(s.trim())).filter((n) => Number.isInteger(n) && n > 0);
}

const ARTWORK_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const ARTWORK_MAX_BYTES = 5 * 1024 * 1024;

export default function MarketingPage() {
  const [tab, setTab] = useState<TabKey>('coupons');
  const artworkInputRef = useRef<HTMLInputElement>(null);
  const artworkTargetRef = useRef<{ row: any; reload: () => Promise<void> } | null>(null);
  const [uploadingId, setUploadingId] = useState<number | null>(null);

  const pickArtwork = (row: any, reload: () => Promise<void>) => {
    artworkTargetRef.current = { row, reload };
    artworkInputRef.current?.click();
  };

  const onArtworkSelected = async (file: File | undefined) => {
    const target = artworkTargetRef.current;
    artworkTargetRef.current = null;
    if (!file || !target) return;
    if (!ARTWORK_TYPES.includes(file.type)) {
      toast('Banner artwork must be a JPG, PNG or WEBP image.', 'error');
      return;
    }
    if (file.size > ARTWORK_MAX_BYTES) {
      toast('Banner artwork must be 5 MB or smaller.', 'error');
      return;
    }
    setUploadingId(target.row.id);
    try {
      const fd = new FormData();
      fd.append('image', file);
      await apiFetch(`/crm/banners/${target.row.id}/`, { method: 'PATCH', body: fd });
      toast(`Artwork updated for “${target.row.title}”.`, 'success');
      await target.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Artwork upload failed.', 'error');
    } finally { setUploadingId(null); }
  };

  const tabs: [TabKey, string, string][] = [
    ['coupons', 'Coupons', 'confirmation_number'],
    ['promotions', 'Promotions', 'local_offer'],
    ['banners', 'Banners', 'image'],
  ];

  return (
    <div>
      <PageHeader title="Marketing" subtitle="Coupons, automatic promotions and homepage banners. Discounts are always re-validated on the server at checkout." />
      <div className="mb-5 flex flex-wrap gap-2">
        {tabs.map(([key, label, icon]) => (
          <button key={key} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>{label}
          </button>
        ))}
      </div>

      {tab === 'coupons' ? (
        <ResourcePage
          title="Coupons"
          endpoint="coupons"
          icon="confirmation_number"
          fields={couponFields}
          columns={couponColumns}
          defaults={{ discount_type: 'percent', is_active: true }}
          transform={(v) => ({
            ...v,
            discount_value: v.discount_value === '' || v.discount_value === null ? null : Number(v.discount_value),
            min_purchase: v.min_purchase === '' || v.min_purchase === null ? null : Number(v.min_purchase),
            max_discount: v.max_discount === '' || v.max_discount === null ? null : Number(v.max_discount),
            usage_limit: v.usage_limit === '' || v.usage_limit === null ? null : Number(v.usage_limit),
            per_user_limit: v.per_user_limit === '' || v.per_user_limit === null ? null : Number(v.per_user_limit),
            starts_at: v.starts_at || null,
            expires_at: v.expires_at || null,
          })}
        />
      ) : tab === 'promotions' ? (
        <ResourcePage
          title="Promotions"
          endpoint="promotions"
          icon="local_offer"
          fields={promotionFields}
          columns={promotionColumns}
          defaults={{ discount_type: 'percent', is_active: true, priority: 0 }}
          transform={(v) => ({
            ...v,
            discount_value: v.discount_value === '' || v.discount_value === null ? null : Number(v.discount_value),
            priority: Number(v.priority ?? 0),
            products: idsToList(v.products),
            categories: idsToList(v.categories),
            starts_at: v.starts_at || null,
            ends_at: v.ends_at || null,
          })}
        />
      ) : (
        <ResourcePage
          title="Banners"
          subtitle="Titles, links, placement and scheduling are managed here. Use the image button on a banner row to upload or replace its artwork (JPG, PNG or WEBP, max 5 MB)."
          endpoint="banners"
          icon="image"
          fields={bannerFields}
          columns={bannerColumns}
          defaults={{ placement: 'home', is_active: true, sort_order: 0 }}
          transform={(v) => ({
            ...v,
            sort_order: Number(v.sort_order ?? 0),
            starts_at: v.starts_at || null,
            expires_at: v.expires_at || null,
          })}
          renderRowActions={(row, helpers) => (
            <button type="button" onClick={() => pickArtwork(row, helpers.reload)} disabled={uploadingId === row.id}
              className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100 disabled:opacity-50"
              title={row.image_url ? 'Replace artwork' : 'Upload artwork'}
              aria-label={`${row.image_url ? 'Replace' : 'Upload'} artwork for ${row.title}`}>
              <span className="material-symbols-outlined text-[18px]">{uploadingId === row.id ? 'hourglass_top' : 'add_photo_alternate'}</span>
            </button>
          )}
        />
      )}
      <input ref={artworkInputRef} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" aria-label="Choose banner artwork file"
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; void onArtworkSelected(f); }} />
    </div>
  );
}
