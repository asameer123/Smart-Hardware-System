import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import api, { extractResults } from '../lib/api';
import { Btn, Card, ErrorState, Field, PageHeader, SkeletonRows, Toggle, inputCls, toast } from '../components/ui';
import { ApiError } from '../lib/api';

const SECTION_DEFS: [string, string][] = [
  ['hero', 'Hero'], ['trust', 'Trust strip'], ['banners', 'Banners'], ['categories', 'Categories'],
  ['featured_products', 'Featured products'], ['popular_products', 'Popular products'],
  ['new_arrivals', 'New arrivals'], ['brands', 'Brands'], ['recently_viewed', 'Recently viewed'],
  ['promo', 'Promo'], ['features', 'Features'],
];

const SOCIAL_KEYS = ['facebook', 'instagram', 'youtube', 'tiktok', 'linkedin', 'x'];

interface NavRow { label: string; url: string; key?: string }
interface FooterColumn { title: string; linksText: string }

function SectionCard({ title, icon, children }: { title: string; icon: string; children: ReactNode }) {
  return (
    <Card className="p-5">
      <h2 className="mb-4 flex items-center gap-2 font-display text-base font-bold">
        <span className="material-symbols-outlined text-[20px] text-brand" aria-hidden="true">{icon}</span>{title}
      </h2>
      {children}
    </Card>
  );
}

export default function CmsPage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState<Record<string, any>>({});
  const [hero, setHero] = useState<Record<string, any>>({});
  const [social, setSocial] = useState<Record<string, string>>({});
  const [footerText, setFooterText] = useState('');
  const [footerExtra, setFooterExtra] = useState<Record<string, any>>({});
  const [columns, setColumns] = useState<FooterColumn[]>([]);
  const [nav, setNav] = useState<NavRow[]>([]);
  const [pagesText, setPagesText] = useState('{}');
  const [sections, setSections] = useState<{ key: string; enabled: boolean }[]>(SECTION_DEFS.map(([key]) => ({ key, enabled: true })));
  const [categoryOrder, setCategoryOrder] = useState<number[]>([]);
  const [categoryNames, setCategoryNames] = useState<Record<number, string>>({});

  const load = async () => {
    setLoading(true); setError(null);
    try {
      const [cms, cats] = await Promise.all([
        api.getCms(),
        api.list('categories', { page_size: 200 }).catch(() => null),
      ]);
      const data: any = cms;
      setForm({
        business_name: data.business_name ?? '', logo_url: data.logo_url ?? '',
        brand_primary_color: data.brand_primary_color ?? '#F26A1B',
        brand_secondary_color: data.brand_secondary_color ?? '#1F2933',
        contact_email: data.contact_email ?? '', contact_phone: data.contact_phone ?? '',
        address: data.address ?? '',
      });
      setHero(typeof data.hero === 'object' && data.hero !== null ? data.hero : {});
      const socialObj: Record<string, string> = {};
      if (data.social_links && typeof data.social_links === 'object' && !Array.isArray(data.social_links)) {
        Object.entries(data.social_links).forEach(([k, v]) => { socialObj[k] = String(v ?? ''); });
      }
      setSocial(socialObj);

      const footer = typeof data.footer === 'object' && data.footer !== null ? data.footer : {};
      const { columns: fCols, ...restFooter } = footer as any;
      setFooterExtra(restFooter);
      setFooterText(String((footer as any).tagline ?? (footer as any).text ?? ''));
      setColumns(Array.isArray(fCols) ? fCols.map((c: any) => ({
        title: String(c.title ?? ''),
        linksText: (Array.isArray(c.links) ? c.links : []).map((l: any) => `${l.label ?? l.title ?? ''} | ${l.url ?? l.href ?? ''}`).join('\n'),
      })) : []);

      setNav((Array.isArray(data.navigation) ? data.navigation : []).map((n: any) =>
        typeof n === 'string' ? { label: n, url: n, key: '' } : { label: String(n.label ?? n.title ?? ''), url: String(n.url ?? n.href ?? ''), key: String(n.key ?? '') }));

      const configured = Array.isArray(data.homepage_sections) ? data.homepage_sections : [];
      const parsed = configured.map((entry: any) => {
        if (typeof entry === 'string') return { key: entry, enabled: true };
        if (entry && typeof entry === 'object') return { key: String(entry.key ?? entry.type ?? entry.section ?? ''), enabled: entry.enabled !== false && entry.visible !== false };
        return { key: '', enabled: true };
      }).filter((s: any) => s.key);
      const byKey = new Map<string, { key: string; enabled: boolean }>(parsed.map((s: any) => [s.key, s]));
      const ordered = SECTION_DEFS.map(([key]) => byKey.get(key) ?? { key, enabled: !configured.length });
      parsed.forEach((s: any) => { if (!SECTION_DEFS.some(([k]) => k === s.key)) ordered.push(s); });
      setSections(ordered);

      setPagesText(JSON.stringify(data.pages ?? {}, null, 2));
      setCategoryOrder(Array.isArray(data.category_order) ? data.category_order.map(Number) : []);
      if (cats) {
        const names: Record<number, string> = {};
        extractResults(cats).forEach((c: any) => { names[c.id] = c.name; });
        setCategoryNames(names);
      }
    } catch (e: any) {
      setError(e?.message ?? 'Could not load CMS settings.');
    } finally { setLoading(false); }
  };

  useEffect(() => { void load(); }, []);

  const set = (k: string) => (e: any) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const setHeroField = (k: string, v: any) => setHero((h) => ({ ...h, [k]: v }));
  const setCta = (which: 'primary_cta' | 'secondary_cta', k: string, v: string) =>
    setHero((h) => ({ ...h, [which]: { ...(h[which] ?? {}), [k]: v } }));

  const save = async () => {
    let pages: any = {};
    try { pages = JSON.parse(pagesText || '{}'); }
    catch { toast('Extra pages/content must be valid JSON.', 'error'); return; }

    const footerCols = columns
      .map((c) => ({
        title: c.title.trim(),
        links: c.linksText.split('\n').map((line) => line.trim()).filter(Boolean).map((line) => {
          const [label, url] = line.split('|').map((s) => s.trim());
          return { label: label ?? '', url: url ?? '' };
        }).filter((l) => l.label || l.url),
      }))
      .filter((c) => c.title || c.links.length);

    const payload = {
      business_name: form.business_name, logo_url: form.logo_url,
      brand_primary_color: form.brand_primary_color, brand_secondary_color: form.brand_secondary_color,
      contact_email: form.contact_email, contact_phone: form.contact_phone, address: form.address,
      social_links: Object.fromEntries(Object.entries(social).filter(([, v]) => String(v).trim() !== '')),
      hero,
      navigation: nav.filter((n) => n.label.trim()).map((n) => ({ label: n.label.trim(), url: n.url.trim(), ...(n.key ? { key: n.key } : {}) })),
      footer: { ...footerExtra, ...(footerText.trim() ? { tagline: footerText.trim() } : {}), columns: footerCols },
      homepage_sections: sections.map((s) => ({ key: s.key, enabled: s.enabled })),
      pages,
      category_order: categoryOrder,
    };
    setSaving(true);
    try {
      await api.updateCms(payload);
      toast('Website content saved — the storefront updates immediately.', 'success');
      await load();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not save the CMS content.', 'error');
    } finally { setSaving(false); }
  };

  const move = <T,>(arr: T[], idx: number, dir: -1 | 1): T[] => {
    const next = [...arr];
    const j = idx + dir;
    if (j < 0 || j >= next.length) return arr;
    [next[idx], next[j]] = [next[j], next[idx]];
    return next;
  };

  if (loading) {
    return (
      <div>
        <PageHeader title="Website CMS" subtitle="Everything the storefront renders: brand, hero, navigation, sections, footer." />
        <Card><SkeletonRows rows={6} /></Card>
      </div>
    );
  }
  if (error) {
    return (
      <div>
        <PageHeader title="Website CMS" />
        <Card><ErrorState message={error} onRetry={() => void load()} /></Card>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Website CMS"
        subtitle="Brand, hero, navigation, homepage sections, footer and category order. Saved changes apply on the storefront immediately."
        actions={<Btn onClick={() => void save()} disabled={saving}><span className="material-symbols-outlined text-[18px]">save</span> {saving ? 'Saving…' : 'Save all changes'}</Btn>}
      />

      <div className="space-y-4">
        <SectionCard title="Business & brand" icon="storefront">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Business name"><input className={inputCls} value={String(form.business_name ?? '')} onChange={set('business_name')} /></Field>
            <Field label="Logo URL"><input className={inputCls} value={String(form.logo_url ?? '')} onChange={set('logo_url')} placeholder="https://… (empty uses SA-style monogram)" /></Field>
            <Field label="Contact email"><input className={inputCls} value={String(form.contact_email ?? '')} onChange={set('contact_email')} /></Field>
            <Field label="Contact phone"><input className={inputCls} value={String(form.contact_phone ?? '')} onChange={set('contact_phone')} /></Field>
            <Field label="Primary brand color"><input type="color" className={`${inputCls} h-10`} value={String(form.brand_primary_color ?? '#F26A1B')} onChange={(e) => setForm((f) => ({ ...f, brand_primary_color: e.target.value.toUpperCase() }))} /></Field>
            <Field label="Secondary brand color"><input type="color" className={`${inputCls} h-10`} value={String(form.brand_secondary_color ?? '#1F2933')} onChange={(e) => setForm((f) => ({ ...f, brand_secondary_color: e.target.value.toUpperCase() }))} /></Field>
            <div className="sm:col-span-2 lg:col-span-3">
              <Field label="Address"><input className={inputCls} value={String(form.address ?? '')} onChange={set('address')} /></Field>
            </div>
          </div>
          <h3 className="mb-3 mt-6 text-sm font-semibold">Social links</h3>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {SOCIAL_KEYS.map((k) => (
              <Field key={k} label={k}>
                <input className={inputCls} value={social[k] ?? ''} onChange={(e) => setSocial((s) => ({ ...s, [k]: e.target.value }))} placeholder="https://…" />
              </Field>
            ))}
          </div>
        </SectionCard>

        <SectionCard title="Hero" icon="web_asset">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Badge / eyebrow"><input className={inputCls} value={String(hero.badge ?? hero.eyebrow ?? '')} onChange={(e) => setHeroField('badge', e.target.value)} /></Field>
            <Field label="Hero image URL"><input className={inputCls} value={String(hero.image ?? '')} onChange={(e) => setHeroField('image', e.target.value)} placeholder="https://… (empty shows the stats panel)" /></Field>
            <div className="sm:col-span-2">
              <Field label="Title"><input className={inputCls} value={String(hero.title ?? hero.heading ?? '')} onChange={(e) => setHeroField('title', e.target.value)} /></Field>
            </div>
            <div className="sm:col-span-2">
              <Field label="Subtitle"><textarea className={inputCls} rows={2} value={String(hero.subtitle ?? hero.description ?? '')} onChange={(e) => setHeroField('subtitle', e.target.value)} /></Field>
            </div>
            <Field label="Primary button label"><input className={inputCls} value={String(hero.primary_cta?.label ?? '')} onChange={(e) => setCta('primary_cta', 'label', e.target.value)} /></Field>
            <Field label="Primary button URL"><input className={inputCls} value={String(hero.primary_cta?.url ?? '')} onChange={(e) => setCta('primary_cta', 'url', e.target.value)} /></Field>
            <Field label="Secondary button label"><input className={inputCls} value={String(hero.secondary_cta?.label ?? '')} onChange={(e) => setCta('secondary_cta', 'label', e.target.value)} /></Field>
            <Field label="Secondary button URL"><input className={inputCls} value={String(hero.secondary_cta?.url ?? '')} onChange={(e) => setCta('secondary_cta', 'url', e.target.value)} /></Field>
          </div>
        </SectionCard>

        <SectionCard title="Navigation" icon="menu">
          <p className="mb-3 text-xs text-neutral-400">Header links in display order. Keys highlight the active page (shop, wishlist, orders, profile).</p>
          <div className="space-y-2">
            {nav.map((row, idx) => (
              <div key={idx} className="flex flex-wrap gap-2 sm:flex-nowrap">
                <input className={`${inputCls} flex-1`} value={row.label} placeholder="Label" aria-label="Nav label"
                  onChange={(e) => setNav((prev) => prev.map((r, i) => i === idx ? { ...r, label: e.target.value } : r))} />
                <input className={`${inputCls} flex-1`} value={row.url} placeholder="URL (e.g. products.html)" aria-label="Nav URL"
                  onChange={(e) => setNav((prev) => prev.map((r, i) => i === idx ? { ...r, url: e.target.value } : r))} />
                <input className={`${inputCls} w-32`} value={row.key ?? ''} placeholder="key (opt.)" aria-label="Nav key"
                  onChange={(e) => setNav((prev) => prev.map((r, i) => i === idx ? { ...r, key: e.target.value } : r))} />
                <button type="button" className="rounded-lg p-2 text-neutral-500 hover:bg-neutral-100" aria-label="Move up" onClick={() => setNav((prev) => move(prev, idx, -1))}><span className="material-symbols-outlined text-[18px]">arrow_upward</span></button>
                <button type="button" className="rounded-lg p-2 text-neutral-500 hover:bg-neutral-100" aria-label="Move down" onClick={() => setNav((prev) => move(prev, idx, 1))}><span className="material-symbols-outlined text-[18px]">arrow_downward</span></button>
                <button type="button" className="rounded-lg p-2 text-red-500 hover:bg-red-50" aria-label="Remove link" onClick={() => setNav((prev) => prev.filter((_, i) => i !== idx))}><span className="material-symbols-outlined text-[18px]">delete</span></button>
              </div>
            ))}
          </div>
          <Btn variant="secondary" className="mt-3" type="button" onClick={() => setNav((prev) => [...prev, { label: '', url: '', key: '' }])}>
            <span className="material-symbols-outlined text-[18px]">add</span> Add link
          </Btn>
        </SectionCard>

        <SectionCard title="Homepage sections" icon="view_column">
          <p className="mb-3 text-xs text-neutral-400">Order and visibility of storefront homepage sections. Hero always renders first.</p>
          <div className="space-y-1.5">
            {sections.map((s, idx) => {
              const label = SECTION_DEFS.find(([k]) => k === s.key)?.[1] ?? s.key;
              return (
                <div key={s.key} className="flex flex-wrap items-center gap-x-2 gap-y-2 rounded-lg border border-line px-3 py-2.5 sm:gap-x-3 sm:px-3.5">
                  <span className="material-symbols-outlined hidden text-[18px] text-neutral-300 sm:inline" aria-hidden="true">drag_indicator</span>
                  <span className="min-w-[84px] flex-1 truncate text-sm font-medium" title={label}>{label}</span>
                  <div className="flex shrink-0 items-center gap-1">
                    <Toggle label={s.enabled ? 'Visible' : 'Hidden'} checked={s.enabled}
                      onChange={(v) => setSections((prev) => prev.map((r, i) => i === idx ? { ...r, enabled: v } : r))} />
                    <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" aria-label={`Move ${label} up`} onClick={() => setSections((prev) => move(prev, idx, -1))}><span className="material-symbols-outlined text-[18px]">arrow_upward</span></button>
                    <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" aria-label={`Move ${label} down`} onClick={() => setSections((prev) => move(prev, idx, 1))}><span className="material-symbols-outlined text-[18px]">arrow_downward</span></button>
                  </div>
                </div>
              );
            })}
          </div>
        </SectionCard>

        <SectionCard title="Footer" icon="web">
          <div className="mb-4">
            <Field label="Footer tagline" hint="Shown under the business name in the footer.">
              <input className={inputCls} value={footerText} onChange={(e) => setFooterText(e.target.value)} />
            </Field>
          </div>
          <div className="space-y-4">
            {columns.map((col, idx) => (
              <div key={idx} className="rounded-xl border border-line p-4">
                <div className="mb-3 flex items-center gap-2">
                  <input className={`${inputCls} max-w-xs`} value={col.title} placeholder="Column title" aria-label="Column title"
                    onChange={(e) => setColumns((prev) => prev.map((c, i) => i === idx ? { ...c, title: e.target.value } : c))} />
                  <button type="button" className="rounded-lg p-2 text-red-500 hover:bg-red-50" aria-label="Remove column" onClick={() => setColumns((prev) => prev.filter((_, i) => i !== idx))}>
                    <span className="material-symbols-outlined text-[18px]">delete</span>
                  </button>
                </div>
                <Field label="Links (one per line: Label | URL)">
                  <textarea className={`${inputCls} font-mono text-xs`} rows={3} value={col.linksText}
                    onChange={(e) => setColumns((prev) => prev.map((c, i) => i === idx ? { ...c, linksText: e.target.value } : c))} />
                </Field>
              </div>
            ))}
          </div>
          <Btn variant="secondary" className="mt-3" type="button" onClick={() => setColumns((prev) => [...prev, { title: '', linksText: '' }])}>
            <span className="material-symbols-outlined text-[18px]">add</span> Add column
          </Btn>
        </SectionCard>

        <SectionCard title="Category order & extra pages" icon="sort">
          <h3 className="mb-2 text-sm font-semibold">Top-level category order on the storefront</h3>
          {categoryOrder.length === 0 ? (
            <p className="mb-4 text-sm text-neutral-400">No explicit order saved — categories sort by their sort-order field.</p>
          ) : (
            <div className="mb-4 space-y-1.5">
              {categoryOrder.map((id, idx) => (
                <div key={id} className="flex items-center gap-3 rounded-lg border border-line px-3.5 py-2">
                  <span className="w-6 text-center text-xs font-bold text-neutral-400">{idx + 1}</span>
                  <span className="flex-1 text-sm font-medium">{categoryNames[id] ?? `Category ${id}`}</span>
                  <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" aria-label="Move up" onClick={() => setCategoryOrder((prev) => move(prev, idx, -1))}><span className="material-symbols-outlined text-[18px]">arrow_upward</span></button>
                  <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" aria-label="Move down" onClick={() => setCategoryOrder((prev) => move(prev, idx, 1))}><span className="material-symbols-outlined text-[18px]">arrow_downward</span></button>
                </div>
              ))}
            </div>
          )}
          <Field label="Extra pages / promo content (JSON)" hint="Advanced: keys such as promo are read by the storefront home page.">
            <textarea className={`${inputCls} font-mono text-xs`} rows={5} value={pagesText} onChange={(e) => setPagesText(e.target.value)} />
          </Field>
        </SectionCard>

        <div className="flex justify-end">
          <Btn onClick={() => void save()} disabled={saving} className="px-6 py-2.5">
            <span className="material-symbols-outlined text-[18px]">save</span> {saving ? 'Saving…' : 'Save all changes'}
          </Btn>
        </div>
      </div>
    </div>
  );
}
