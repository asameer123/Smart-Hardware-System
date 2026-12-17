import { useCallback, useEffect, useMemo, useState } from 'react';
import api, { apiFetch, extractResults, formatCurrency } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, PageHeader, SkeletonRows, Toggle, inputCls, toast } from '../components/ui';
import { ApiError } from '../lib/api';

/* Mirror of backend default_card_config() (store/models.py) — used as the
   editing baseline and to compute per-product override diffs. */
const DEFAULTS: Record<string, any> = {
  image_ratio: '1:1', image_fit: 'cover',
  show_image: true, show_title: true, show_sku: true, show_short_description: false,
  show_price: true, show_original_price: true, show_discount_badge: true, show_new_badge: true,
  show_bestseller_badge: true, show_featured_badge: true, show_stock_indicator: true,
  show_rating: true, show_review_count: true, show_wishlist: true, show_quick_view: false,
  show_add_to_cart: true, add_to_cart_text: 'Add to Cart', button_style: 'primary',
  background_color: '#FFFFFF', text_color: '#1B1C1A', border_color: '#E4E7EB',
  border_radius: 16, font_family: 'body', spacing: 'comfortable', badge_text: '', view: 'grid',
};

const BOOL_KEYS: [string, string][] = [
  ['show_image', 'Image'], ['show_title', 'Title'], ['show_sku', 'SKU'],
  ['show_short_description', 'Short description'], ['show_price', 'Price'],
  ['show_original_price', 'Original price'], ['show_discount_badge', 'Discount badge'],
  ['show_new_badge', 'New badge'], ['show_bestseller_badge', 'Bestseller badge'],
  ['show_featured_badge', 'Featured badge'], ['show_stock_indicator', 'Stock indicator'],
  ['show_rating', 'Rating stars'], ['show_review_count', 'Review count'],
  ['show_wishlist', 'Wishlist button'], ['show_quick_view', 'Quick view'], ['show_add_to_cart', 'Add to cart button'],
];

const ENUMS: Record<string, string[]> = {
  image_ratio: ['1:1', '4:3', '3:4', '16:9'],
  image_fit: ['cover', 'contain'],
  button_style: ['primary', 'secondary', 'outline', 'ghost'],
  font_family: ['body', 'heading', 'mono'],
  spacing: ['compact', 'comfortable', 'spacious'],
  view: ['grid', 'list'],
};

const RATIO_CSS: Record<string, string> = { '1:1': '1 / 1', '4:3': '4 / 3', '3:4': '3 / 4', '16:9': '16 / 9' };
const FONT_CSS: Record<string, string> = {
  body: 'Inter, system-ui, sans-serif',
  heading: '"Plus Jakarta Sans", Inter, system-ui, sans-serif',
  mono: 'ui-monospace, SFMono-Regular, Menlo, monospace',
};

function mergeDraft(base: any): Record<string, any> {
  const out = { ...DEFAULTS };
  if (base && typeof base === 'object') {
    Object.keys(DEFAULTS).forEach((k) => { if (k in base) out[k] = base[k]; });
  }
  return out;
}

function diffVsDefaults(draft: Record<string, any>): Record<string, any> {
  const diff: Record<string, any> = {};
  Object.keys(DEFAULTS).forEach((k) => { if (draft[k] !== DEFAULTS[k]) diff[k] = draft[k]; });
  return diff;
}

export default function CardDesignerPage() {
  const [presets, setPresets] = useState<any[]>([]);
  const [products, setProducts] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [productId, setProductId] = useState('');
  const [draft, setDraft] = useState<Record<string, any>>({ ...DEFAULTS });
  const [editingPreset, setEditingPreset] = useState<any | null>(null);
  const [presetName, setPresetName] = useState('');
  const [isDefault, setIsDefault] = useState(false);
  const [isPublished, setIsPublished] = useState(true);
  const [saving, setSaving] = useState(false);

  const selectedProduct = useMemo(() => products.find((p) => String(p.id) === productId) ?? null, [products, productId]);

  const loadPresets = useCallback(async () => {
    try {
      const data = await api.list('card-settings', { page_size: 100 });
      setPresets(extractResults(data));
    } catch { /* list is supplementary */ }
  }, []);

  const loadProductConfig = useCallback(async (id: string) => {
    if (!id) return;
    try {
      const payload: any = await apiFetch(`/crm/products/${id}/card-config/`);
      const effective = payload?.preset?.effective_config ?? payload?.effective_config;
      setDraft(mergeDraft(effective));
      const preset = payload?.preset;
      if (preset) {
        setEditingPreset(preset);
        setPresetName(preset.name ?? '');
        setIsDefault(!!preset.is_default);
        setIsPublished(!!preset.is_published);
      } else {
        setEditingPreset(null);
        setPresetName('');
        setIsDefault(false);
        setIsPublished(true);
      }
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not load this product card config.', 'error');
    }
  }, []);

  useEffect(() => {
    (async () => {
      setLoading(true); setError(null);
      try {
        const [presetData, productData] = await Promise.all([
          api.list('card-settings', { page_size: 100 }),
          api.list('products', { page_size: 100 }),
        ]);
        setPresets(extractResults(presetData));
        setProducts(extractResults(productData));
        const def = extractResults(presetData).find((p: any) => p.is_default);
        if (def) {
          setEditingPreset(def);
          setPresetName(def.name ?? '');
          setIsDefault(true);
          setIsPublished(!!def.is_published);
          setDraft(mergeDraft(def.effective_config ?? def.config));
        }
      } catch (e: any) {
        setError(e?.message ?? 'Could not load the card designer.');
      } finally { setLoading(false); }
    })();
  }, []);

  const setKey = (k: string, v: any) => setDraft((d) => ({ ...d, [k]: v }));

  const pickPreset = (preset: any) => {
    setEditingPreset(preset);
    setProductId(preset.product ? String(preset.product) : '');
    setPresetName(preset.name ?? '');
    setIsDefault(!!preset.is_default);
    setIsPublished(!!preset.is_published);
    setDraft(mergeDraft(preset.effective_config ?? preset.config));
  };

  const startNewPreset = () => {
    setEditingPreset(null);
    setPresetName('');
    setIsDefault(false);
    setIsPublished(true);
    setDraft({ ...DEFAULTS });
  };

  const savePreset = async () => {
    if (!presetName.trim()) { toast('Give the preset a name first.', 'error'); return; }
    const payload = {
      name: presetName.trim(),
      product: productId ? Number(productId) : null,
      is_default: isDefault,
      is_published: isPublished,
      config: draft,
    };
    setSaving(true);
    try {
      if (editingPreset) await api.update('card-settings', editingPreset.id, payload);
      else await api.create('card-settings', payload);
      toast('Card preset saved.', 'success');
      await loadPresets();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not save the preset.', 'error');
    } finally { setSaving(false); }
  };

  const saveProductOverride = async () => {
    if (!productId) { toast('Select a product first.', 'error'); return; }
    setSaving(true);
    try {
      await apiFetch(`/crm/products/${productId}/card-config/`, {
        method: 'PATCH',
        body: { card_override: diffVsDefaults(draft) },
      });
      toast('Product card override saved. It applies immediately on the storefront.', 'success');
      await loadProductConfig(productId);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not save the override.', 'error');
    } finally { setSaving(false); }
  };

  const togglePublish = async (preset: any) => {
    try {
      if (preset.is_published) await api.update('card-settings', preset.id, { is_published: false });
      else await api.action('card-settings', preset.id, 'publish');
      toast(preset.is_published ? 'Preset unpublished — storefront will stop using it.' : 'Preset published.', 'success');
      await loadPresets();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not change publishing.', 'error');
    }
  };

  const sample = selectedProduct ?? { name: 'Sample product', sku: 'SKU-001', selling_price: '1800.00', price: '1800.00', old_price: '2000.00', discount_percent: 10, image: '', short_description: 'A short product description shown on the card.', rating: '4.5', review_count: 24, stock_status: 'in_stock' };

  const padding = draft.spacing === 'compact' ? 12 : draft.spacing === 'spacious' ? 24 : 16;
  const buttonCls: Record<string, string> = {
    primary: 'bg-brand text-white',
    secondary: 'bg-charcoal text-white',
    outline: 'border-2 border-brand text-brand bg-transparent',
    ghost: 'bg-transparent text-current underline',
  };

  if (loading) {
    return (
      <div>
        <PageHeader title="Product Card Designer" subtitle="Published card configuration drives every storefront product card. Changes apply instantly." />
        <Card><SkeletonRows rows={6} /></Card>
      </div>
    );
  }
  if (error) {
    return (
      <div>
        <PageHeader title="Product Card Designer" />
        <Card><ErrorState message={error} onRetry={() => window.location.reload()} /></Card>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Product Card Designer"
        subtitle="Schema-validated presentation config — never executable code. Published presets and overrides apply on the storefront immediately."
        actions={<Btn variant="secondary" onClick={startNewPreset}><span className="material-symbols-outlined text-[18px]">add</span> New preset</Btn>}
      />

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-5">
        {/* Editor */}
        <div className="space-y-4 xl:col-span-3">
          <Card className="p-5">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Preset name">
                <input className={inputCls} value={presetName} onChange={(e) => setPresetName(e.target.value)} placeholder="e.g. Compact deals grid" />
              </Field>
              <Field label="Applies to product" hint="Leave empty for a global preset, or pick a product override.">
                <select className={inputCls} value={productId} onChange={(e) => { setProductId(e.target.value); if (e.target.value) void loadProductConfig(e.target.value); }}>
                  <option value="">Global (all products)</option>
                  {products.map((p: any) => <option key={p.id} value={p.id}>{p.name || 'Untitled'} ({p.sku})</option>)}
                </select>
              </Field>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} disabled={!!productId} /> Default preset (storefront fallback)</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={isPublished} onChange={(e) => setIsPublished(e.target.checked)} /> Published</label>
            </div>

            <h3 className="mb-3 mt-6 font-display text-sm font-bold uppercase tracking-wide text-neutral-500">Layout & style</h3>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {Object.entries(ENUMS).map(([key, values]) => (
                <Field key={key} label={key.replace(/_/g, ' ')}>
                  <select className={inputCls} value={String(draft[key] ?? DEFAULTS[key])} onChange={(e) => setKey(key, e.target.value)}>
                    {values.map((v) => <option key={v} value={v}>{v}</option>)}
                  </select>
                </Field>
              ))}
              <Field label="Border radius (px)">
                <input type="number" min={0} max={48} className={inputCls} value={String(draft.border_radius ?? 16)} onChange={(e) => setKey('border_radius', Math.max(0, Math.min(48, Number(e.target.value) || 0)))} />
              </Field>
              <Field label="Background color"><input type="color" className={`${inputCls} h-10`} value={String(draft.background_color ?? '#FFFFFF')} onChange={(e) => setKey('background_color', e.target.value.toUpperCase())} /></Field>
              <Field label="Text color"><input type="color" className={`${inputCls} h-10`} value={String(draft.text_color ?? '#1B1C1A')} onChange={(e) => setKey('text_color', e.target.value.toUpperCase())} /></Field>
              <Field label="Border color"><input type="color" className={`${inputCls} h-10`} value={String(draft.border_color ?? '#E4E7EB')} onChange={(e) => setKey('border_color', e.target.value.toUpperCase())} /></Field>
              <Field label="Badge text" hint="Optional custom badge, max 40 chars.">
                <input className={inputCls} maxLength={40} value={String(draft.badge_text ?? '')} onChange={(e) => setKey('badge_text', e.target.value)} placeholder="e.g. SALE" />
              </Field>
              <Field label="Add-to-cart text" hint="Max 40 chars.">
                <input className={inputCls} maxLength={40} value={String(draft.add_to_cart_text ?? '')} onChange={(e) => setKey('add_to_cart_text', e.target.value)} />
              </Field>
            </div>

            <h3 className="mb-3 mt-6 font-display text-sm font-bold uppercase tracking-wide text-neutral-500">Visible elements</h3>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
              {BOOL_KEYS.map(([key, label]) => (
                <Toggle key={key} label={label} checked={Boolean(draft[key])} onChange={(v) => setKey(key, v)} />
              ))}
            </div>

            <div className="mt-6 flex flex-wrap justify-end gap-2 border-t border-line pt-4">
              <Btn variant="secondary" type="button" onClick={() => { setDraft({ ...DEFAULTS }); toast('Reset to schema defaults (not saved yet).', 'info'); }}>
                Reset to defaults
              </Btn>
              {productId ? (
                <Btn variant="outline" type="button" disabled={saving} onClick={() => void saveProductOverride()}>Save product override</Btn>
              ) : null}
              <Btn type="button" disabled={saving} onClick={() => void savePreset()}>
                {saving ? 'Saving…' : editingPreset ? 'Save preset' : 'Create preset'}
              </Btn>
            </div>
          </Card>

          <Card className="overflow-hidden">
            <div className="border-b border-line px-5 py-3.5">
              <h2 className="font-display text-base font-bold">Presets</h2>
              <p className="text-xs text-neutral-400">Global presets feed every product without an override; per-product presets win over overrides.</p>
            </div>
            {presets.length === 0 ? (
              <EmptyState icon="design_services" title="No presets yet" text="The storefront currently uses the built-in schema defaults. Create and publish a preset to change it." />
            ) : (
              <ul className="divide-y divide-line/70">
                {presets.map((p: any) => (
                  <li key={p.id} className="flex flex-wrap items-center gap-3 px-5 py-3 hover:bg-orange-50/40">
                    <span className="material-symbols-outlined text-neutral-400">style</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{p.name || 'Untitled preset'}</span>
                      <span className="block text-xs text-neutral-400">{p.product_name ? `Product: ${p.product_name}` : 'Global'} · updated by {p.updated_by_name ?? '—'}</span>
                    </span>
                    {p.is_default ? <Badge tone="orange">Default</Badge> : null}
                    {p.is_published ? <Badge tone="green">Published</Badge> : <Badge tone="gray">Draft</Badge>}
                    <span className="flex gap-1">
                      <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title="Edit" aria-label={`Edit preset ${p.name}`} onClick={() => pickPreset(p)}>
                        <span className="material-symbols-outlined text-[18px]">edit</span>
                      </button>
                      <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title={p.is_published ? 'Unpublish' : 'Publish'} aria-label={`${p.is_published ? 'Unpublish' : 'Publish'} preset ${p.name}`} onClick={() => void togglePublish(p)}>
                        <span className="material-symbols-outlined text-[18px]">{p.is_published ? 'visibility_off' : 'visibility'}</span>
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        {/* Live preview */}
        <div className="xl:col-span-2">
          <div className="sticky top-24">
            <Card className="p-5">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="font-display text-base font-bold">Live preview</h2>
                <Badge tone="orange">{draft.view} view</Badge>
              </div>
              <div className="rounded-xl border border-dashed border-line bg-surface p-4">
                <div
                  style={{
                    backgroundColor: draft.background_color,
                    color: draft.text_color,
                    border: `1px solid ${draft.border_color}`,
                    borderRadius: Number(draft.border_radius) || 0,
                    fontFamily: FONT_CSS[String(draft.font_family)] ?? FONT_CSS.body,
                    padding,
                  }}
                  className="relative mx-auto max-w-[300px] shadow-sm"
                >
                  {draft.show_wishlist ? (
                    <span className="absolute right-3 top-3 flex h-8 w-8 items-center justify-center rounded-full bg-white/90 shadow-sm" aria-hidden="true">
                      <span className="material-symbols-outlined text-[18px] text-neutral-500">favorite_border</span>
                    </span>
                  ) : null}
                  <div className="absolute left-3 top-3 flex flex-col gap-1">
                    {draft.badge_text ? <span className="rounded-full bg-brand px-2 py-0.5 text-[10px] font-bold text-white">{draft.badge_text}</span> : null}
                    {draft.show_discount_badge && Number(sample.discount_percent) > 0 ? (
                      <span className="rounded-full bg-emerald-700 px-2 py-0.5 text-[10px] font-bold text-white">-{sample.discount_percent}%</span>
                    ) : null}
                    {draft.show_new_badge ? <span className="rounded-full bg-sky-700 px-2 py-0.5 text-[10px] font-bold text-white">NEW</span> : null}
                  </div>
                  {draft.show_image ? (
                    <div style={{ aspectRatio: RATIO_CSS[String(draft.image_ratio)] ?? '1 / 1', borderRadius: Math.max(0, (Number(draft.border_radius) || 0) - 4) }} className="mb-3 overflow-hidden bg-neutral-100">
                      {sample.image ? (
                        <img src={sample.image} alt="" className="h-full w-full" style={{ objectFit: draft.image_fit === 'contain' ? 'contain' : 'cover' }} />
                      ) : (
                        <span className="flex h-full flex-col items-center justify-center gap-1 text-neutral-400">
                          <span className="material-symbols-outlined text-4xl">image_not_supported</span>
                          <span className="text-[11px]">No image yet</span>
                        </span>
                      )}
                    </div>
                  ) : null}
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {draft.show_sku ? <span className="text-[11px] uppercase tracking-wide opacity-70">{sample.sku}</span> : null}
                    {draft.show_title ? <p className="text-[15px] font-semibold leading-snug">{sample.name || 'Untitled product'}</p> : null}
                    {draft.show_rating ? (
                      <p className="flex items-center gap-1 text-xs">
                        <span className="material-symbols-outlined text-[16px] text-amber-500" style={{ fontVariationSettings: "'FILL' 1" }}>star</span>
                        {sample.rating ?? '0.0'}
                        {draft.show_review_count ? <span className="opacity-70">({sample.review_count ?? 0} reviews)</span> : null}
                      </p>
                    ) : null}
                    {draft.show_short_description ? <p className="text-xs opacity-70">{sample.short_description}</p> : null}
                    {draft.show_price ? (
                      <p className="flex flex-wrap items-baseline gap-2">
                        <span className="text-lg font-extrabold">{formatCurrency(sample.selling_price ?? sample.price)}</span>
                        {draft.show_original_price && sample.old_price ? (
                          <span className="text-sm line-through opacity-70">{formatCurrency(sample.old_price)}</span>
                        ) : null}
                      </p>
                    ) : null}
                    {draft.show_stock_indicator ? (
                      <p className="flex items-center gap-1.5 text-xs font-medium">
                        <span className={`h-2 w-2 rounded-full ${sample.stock_status === 'out_of_stock' ? 'bg-red-500' : sample.stock_status === 'low_stock' ? 'bg-amber-500' : 'bg-emerald-500'}`} aria-hidden="true" />
                        {sample.stock_status === 'out_of_stock' ? 'Out of stock' : sample.stock_status === 'low_stock' ? 'Low stock' : 'In stock'}
                      </p>
                    ) : null}
                    {draft.show_add_to_cart ? (
                      <button type="button" tabIndex={-1} className={`mt-2 w-full rounded-lg px-4 py-2.5 text-sm font-semibold ${buttonCls[String(draft.button_style)] ?? buttonCls.primary}`}>
                        {draft.add_to_cart_text || 'Add to Cart'}
                      </button>
                    ) : null}
                    {draft.show_quick_view ? <p className="mt-1 text-center text-xs font-medium underline">Quick view</p> : null}
                  </div>
                </div>
              </div>
              <p className="mt-4 text-xs leading-relaxed text-neutral-400">
                Preview uses {selectedProduct ? 'the selected product' : 'sample data'}. Saving a published preset (or a product
                override) updates the storefront product cards immediately — no deployment needed.
              </p>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}
