import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import api, { ApiError, extractResults } from '../lib/api';

/* ---------------- toast ---------------- */

type ToastItem = { id: number; message: string; tone: 'success' | 'error' | 'info' };
let toastSeq = 0;
const toastListeners = new Set<(item: ToastItem) => void>();

export function toast(message: string, tone: ToastItem['tone'] = 'info'): void {
  const item: ToastItem = { id: ++toastSeq, message, tone };
  toastListeners.forEach((fn) => fn(item));
}

export function ToastHost() {
  const [items, setItems] = useState<ToastItem[]>([]);
  useEffect(() => {
    const fn = (item: ToastItem) => {
      setItems((prev) => [...prev.slice(-3), item]);
      window.setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== item.id)), 4200);
    };
    toastListeners.add(fn);
    return () => { toastListeners.delete(fn); };
  }, []);
  return (
    <div className="pointer-events-none fixed right-4 top-4 z-[120] flex w-[min(92vw,360px)] flex-col gap-2" aria-live="polite">
      {items.map((t) => (
        <div
          key={t.id}
          className={`pointer-events-auto flex items-start gap-2 rounded-xl border px-4 py-3 text-sm shadow-lg ${
            t.tone === 'success' ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
            : t.tone === 'error' ? 'border-red-200 bg-red-50 text-red-900'
            : 'border-line bg-white text-ink'
          }`}
          role={t.tone === 'error' ? 'alert' : 'status'}
        >
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
            {t.tone === 'success' ? 'check_circle' : t.tone === 'error' ? 'error' : 'info'}
          </span>
          <span className="flex-1">{t.message}</span>
        </div>
      ))}
    </div>
  );
}

/* ---------------- primitives ---------------- */

export function Btn({ variant = 'primary', className = '', ...props }: any) {
  const styles: Record<string, string> = {
    primary: 'bg-brand text-white hover:bg-brand-dark disabled:opacity-60',
    secondary: 'bg-white text-ink border border-line hover:border-neutral-300 disabled:opacity-60',
    outline: 'border border-brand text-brand hover:bg-orange-50 disabled:opacity-60',
    ghost: 'text-neutral-500 hover:bg-neutral-100 disabled:opacity-60',
    danger: 'bg-red-600 text-white hover:bg-red-700 disabled:opacity-60',
    dark: 'bg-charcoal text-white hover:bg-neutral-800 disabled:opacity-60',
  };
  return (
    <button
      {...props}
      className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-medium transition ${styles[variant] ?? styles.primary} ${className}`}
    />
  );
}

export const inputCls =
  'w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink placeholder:text-neutral-400 focus:border-brand focus:outline-none focus:ring-2 focus:ring-orange-100';

/** Compact auto-width sibling of inputCls for inline filter selects (inputCls' w-full would win the cascade). */
export const selectCls = 'max-w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink focus:border-brand focus:outline-none focus:ring-2 focus:ring-orange-100';

export function Field({ label, error, hint, children }: { label: string; error?: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-neutral-500">{label}</span>
      {children}
      {hint ? <span className="mt-1 block text-xs text-neutral-400">{hint}</span> : null}
      {error ? <span className="mt-1 block text-xs font-medium text-red-600" role="alert">{error}</span> : null}
    </label>
  );
}

const TONES: Record<string, string> = {
  green: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  red: 'bg-red-50 text-red-700 border-red-200',
  amber: 'bg-amber-50 text-amber-700 border-amber-200',
  blue: 'bg-sky-50 text-sky-700 border-sky-200',
  orange: 'bg-orange-50 text-brand-dark border-orange-200',
  gray: 'bg-neutral-100 text-neutral-600 border-line',
};

export function statusTone(status?: string): string {
  const s = String(status ?? '').toLowerCase();
  if (['paid', 'delivered', 'confirmed', 'active', 'success', 'completed', 'received', 'in_stock'].includes(s)) return 'green';
  if (['failed', 'cancelled', 'canceled', 'out_of_stock', 'refunded', 'rejected'].includes(s)) return 'red';
  if (['pending', 'initiated', 'requested', 'draft', 'low_stock', 'partially_refunded'].includes(s)) return 'amber';
  if (['packed', 'shipped', 'ordered', 'processing'].includes(s)) return 'blue';
  return 'gray';
}

export function Badge({ children, tone = 'gray' }: { children: ReactNode; tone?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium capitalize ${TONES[tone] ?? TONES.gray}`}>
      {children}
    </span>
  );
}

export function StatusBadge({ value }: { value?: unknown }) {
  const label = String(value ?? '—').replace(/_/g, ' ');
  return <Badge tone={statusTone(String(value ?? ''))}>{label}</Badge>;
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="font-display text-2xl font-bold text-ink">{title}</h1>
        {subtitle ? <p className="mt-0.5 text-sm text-neutral-500">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl border border-line bg-white shadow-sm ${className}`}>{children}</section>;
}

export function KpiCard({ label, value, icon, hint, testId }: { label: string; value: string; icon: string; hint?: string; testId?: string }) {
  return (
    <Card className="p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <p className="min-w-0 text-[11px] font-semibold uppercase leading-tight tracking-wide text-neutral-400 sm:text-xs" title={label}>{label}</p>
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-orange-50 text-brand sm:h-10 sm:w-10 sm:rounded-xl">
          <span className="material-symbols-outlined text-[20px] sm:text-[22px]" aria-hidden="true">{icon}</span>
        </span>
      </div>
      <p className="mt-2 font-display text-base font-extrabold leading-tight text-ink min-[400px]:text-lg sm:text-2xl xl:text-[26px]" data-testid={testId}>{value}</p>
      {hint ? <p className="mt-1.5 text-[11px] leading-snug text-neutral-400 sm:text-xs">{hint}</p> : null}
    </Card>
  );
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-5" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-10 animate-pulse rounded-lg bg-neutral-100" />
      ))}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-14 text-center">
      <span className="material-symbols-outlined text-5xl text-red-300" aria-hidden="true">cloud_off</span>
      <h3 className="font-display text-lg font-semibold">Something went wrong</h3>
      <p className="max-w-md text-sm text-neutral-500">{message}</p>
      {onRetry ? <Btn onClick={onRetry}><span className="material-symbols-outlined text-[18px]">refresh</span> Retry</Btn> : null}
    </div>
  );
}

export function EmptyState({ icon = 'inventory_2', title, text, action }: { icon?: string; title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-14 text-center">
      <span className="material-symbols-outlined text-5xl text-neutral-300" aria-hidden="true">{icon}</span>
      <h3 className="font-display text-lg font-semibold">{title}</h3>
      {text ? <p className="max-w-md text-sm text-neutral-500">{text}</p> : null}
      {action}
    </div>
  );
}

export function Pagination({ page, totalPages, onChange }: { page: number; totalPages: number; onChange: (p: number) => void }) {
  if (totalPages <= 1) return null;
  const pages: (number | '…')[] = [];
  for (let i = 1; i <= totalPages; i += 1) {
    if (i === 1 || i === totalPages || Math.abs(i - page) <= 1) pages.push(i);
    else if (pages[pages.length - 1] !== '…') pages.push('…');
  }
  const btn = 'inline-flex h-9 min-w-9 items-center justify-center rounded-lg border border-line bg-white px-2 text-sm font-medium hover:border-brand disabled:opacity-40';
  return (
    <nav className="flex flex-wrap items-center justify-end gap-1.5" aria-label="Pagination">
      <button type="button" className={btn} disabled={page <= 1} onClick={() => onChange(page - 1)} aria-label="Previous page">
        <span className="material-symbols-outlined text-[18px]">chevron_left</span>
      </button>
      {pages.map((p, i) => p === '…'
        ? <span key={`e${i}`} className="px-1 text-neutral-400">…</span>
        : <button key={p} type="button" className={`${btn} ${p === page ? 'border-brand bg-brand text-white hover:border-brand' : ''}`} onClick={() => onChange(p)} aria-current={p === page ? 'page' : undefined}>{p}</button>)}
      <button type="button" className={btn} disabled={page >= totalPages} onClick={() => onChange(page + 1)} aria-label="Next page">
        <span className="material-symbols-outlined text-[18px]">chevron_right</span>
      </button>
    </nav>
  );
}

/* ---------------- modal + confirm ---------------- */

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[100] flex items-end justify-center bg-black/45 p-0 sm:items-center sm:p-6" role="presentation" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={`max-h-[92vh] w-full overflow-y-auto rounded-t-2xl bg-white shadow-2xl sm:rounded-2xl ${wide ? 'max-w-3xl' : 'max-w-xl'}`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 flex items-center justify-between border-b border-line bg-white px-5 py-3.5">
          <h2 className="font-display text-base font-bold">{title}</h2>
          <button type="button" onClick={onClose} className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" aria-label="Close">
            <span className="material-symbols-outlined">close</span>
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
      </div>
    </div>
  );
}

export function confirmAction(title: string, message: string, _confirmText = 'Confirm'): Promise<boolean> {
  void _confirmText;
  return Promise.resolve(window.confirm(`${title}\n\n${message}`));
}

/* ---------------- list hook ---------------- */

export function useResourceList(endpoint: string, params: Record<string, unknown> = {}, pageSize = 20) {
  const [items, setItems] = useState<any[]>([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const paramsRef = useRef(params);
  paramsRef.current = params;
  const searchRef = useRef(search);
  searchRef.current = search;

  const reload = useCallback(async (nextPage?: number) => {
    const p = nextPage ?? page;
    setLoading(true);
    setError(null);
    try {
      const query: Record<string, unknown> = { page: p, page_size: pageSize, ...paramsRef.current };
      if (searchRef.current.trim()) query.search = searchRef.current.trim();
      const data = await api.list(endpoint, query);
      const results = extractResults(data);
      setItems(results);
      setCount(typeof data?.count === 'number' ? data.count : results.length);
      if (nextPage !== undefined) setPage(nextPage);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not load records.');
    } finally {
      setLoading(false);
    }
  }, [endpoint, page, pageSize]);

  useEffect(() => {
    const t = window.setTimeout(() => { void reload(1); }, search ? 350 : 0);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint, search, JSON.stringify(params), pageSize]);

  const totalPages = Math.max(1, Math.ceil(count / pageSize));
  return { items, count, page, setPage, search, setSearch, loading, error, reload, totalPages, setItems };
}

/* ---------------- generic resource page ---------------- */

export interface FieldDef {
  name: string;
  label: string;
  type?: 'text' | 'textarea' | 'number' | 'bool' | 'select' | 'date' | 'datetime' | 'color';
  options?: { value: string; label: string }[];
  required?: boolean;
  placeholder?: string;
  hint?: string;
  span2?: boolean;
}

export interface ColumnDef {
  key: string;
  label: string;
  render?: (row: any) => ReactNode;
}

interface ResourcePageProps {
  title: string;
  subtitle?: string;
  endpoint: string;
  icon?: string;
  fields: FieldDef[];
  columns: ColumnDef[];
  defaults?: Record<string, unknown>;
  pageSize?: number;
  extraParams?: Record<string, unknown>;
  createLabel?: string;
  hideCreate?: boolean;
  hideDelete?: boolean;
  renderRowActions?: (row: any, helpers: { reload: () => Promise<void> }) => ReactNode;
  transform?: (values: Record<string, any>, mode: 'create' | 'edit', id?: number) => Record<string, any>;
  beforeCreate?: () => Record<string, unknown> | null;
  toolbar?: ReactNode;
  emptyTitle?: string;
  emptyText?: string;
}

function cellValue(row: any, key: string): ReactNode {
  const v = row?.[key];
  if (v === null || v === undefined || v === '') return <span className="text-neutral-300">—</span>;
  if (typeof v === 'boolean') return v
    ? <span className="material-symbols-outlined text-[18px] text-emerald-600">check_circle</span>
    : <span className="material-symbols-outlined text-[18px] text-neutral-300">cancel</span>;
  return String(v);
}

export function ResourcePage(props: ResourcePageProps) {
  const { title, subtitle, endpoint, fields, columns, defaults = {}, pageSize = 20 } = props;
  const list = useResourceList(endpoint, props.extraParams ?? {}, pageSize);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [values, setValues] = useState<Record<string, any>>({});
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const openCreate = () => {
    setEditingId(null);
    const init: Record<string, any> = { ...defaults };
    fields.forEach((f) => { if (!(f.name in init)) init[f.name] = f.type === 'bool' ? false : ''; });
    setValues(init);
    setFormError(null); setFieldErrors({});
    setModalOpen(true);
  };

  const openEdit = (row: any) => {
    setEditingId(row.id);
    const init: Record<string, any> = { ...defaults };
    fields.forEach((f) => { init[f.name] = row[f.name] ?? (f.type === 'bool' ? false : ''); });
    setValues(init);
    setFormError(null); setFieldErrors({});
    setModalOpen(true);
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null); setFieldErrors({});
    const payload: Record<string, any> = {};
    fields.forEach((f) => {
      let v = values[f.name];
      if (f.type === 'number') v = v === '' || v === null || v === undefined ? null : Number(v);
      if (f.type === 'bool') v = Boolean(v);
      payload[f.name] = v;
    });
    const finalPayload = props.transform ? props.transform(payload, editingId ? 'edit' : 'create', editingId ?? undefined) : payload;
    setSaving(true);
    try {
      if (editingId) await api.update(endpoint, editingId, finalPayload);
      else await api.create(endpoint, finalPayload);
      toast(editingId ? `${title.replace(/s$/, '')} updated.` : `${title.replace(/s$/, '')} created.`, 'success');
      setModalOpen(false);
      await list.reload();
    } catch (err) {
      if (err instanceof ApiError) {
        const mapped: Record<string, string> = {};
        Object.entries(err.fields ?? {}).forEach(([k, v]) => { mapped[k] = Array.isArray(v) ? String(v[0]) : String(v); });
        setFieldErrors(mapped);
        setFormError(err.message);
      } else {
        setFormError('Could not save. Please try again.');
      }
    } finally {
      setSaving(false);
    }
  };

  const onDelete = async (row: any) => {
    const ok = await confirmAction(`Delete ${title.replace(/s$/, '').toLowerCase()}?`, 'This record will be permanently removed. This cannot be undone.', 'Delete');
    if (!ok) return;
    try {
      await api.remove(endpoint, row.id);
      toast('Deleted.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not delete this record.', 'error');
    }
  };

  return (
    <div>
      <PageHeader
        title={title}
        subtitle={subtitle}
        actions={(
          <>
            {props.toolbar}
            {!props.hideCreate ? (
              <Btn onClick={openCreate}><span className="material-symbols-outlined text-[18px]">add</span> {props.createLabel ?? `New ${title.replace(/s$/, '').toLowerCase()}`}</Btn>
            ) : null}
          </>
        )}
      />
      <div className="mb-4 flex max-w-md items-center gap-2">
        <div className="relative flex-1">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input
            className={`${inputCls} pl-10`}
            placeholder={`Search ${title.toLowerCase()}…`}
            value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }}
            aria-label={`Search ${title}`}
          />
        </div>
        <span className="text-sm text-neutral-400">{list.count} total</span>
      </div>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon={props.icon ?? 'inbox'} title={props.emptyTitle ?? `No ${title.toLowerCase()} yet`} text={props.emptyText ?? 'Records you create will appear here.'} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  {columns.map((c) => <th key={c.key} className="px-4 py-3 font-semibold">{c.label}</th>)}
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((row) => (
                  <tr key={row.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    {columns.map((c) => (
                      <td key={c.key} className="px-4 py-3 align-middle">{c.render ? c.render(row) : cellValue(row, c.key)}</td>
                    ))}
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1">
                        {props.renderRowActions ? props.renderRowActions(row, { reload: list.reload }) : null}
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" onClick={() => openEdit(row)} aria-label={`Edit ${row.id}`}>
                          <span className="material-symbols-outlined text-[18px]">edit</span>
                        </button>
                        {!props.hideDelete ? (
                          <button type="button" className="rounded-lg p-1.5 text-red-500 hover:bg-red-50" onClick={() => void onDelete(row)} aria-label={`Delete ${row.id}`}>
                            <span className="material-symbols-outlined text-[18px]">delete</span>
                          </button>
                        ) : null}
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editingId ? `Edit ${title.replace(/s$/, '').toLowerCase()}` : `New ${title.replace(/s$/, '').toLowerCase()}`}>
        <form onSubmit={onSubmit} noValidate>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {fields.map((f) => (
              <div key={f.name} className={f.span2 || f.type === 'textarea' ? 'sm:col-span-2' : ''}>
                <Field label={f.label} hint={f.hint} error={fieldErrors[f.name]}>
                  {f.type === 'textarea' ? (
                    <textarea className={inputCls} rows={3} value={String(values[f.name] ?? '')} placeholder={f.placeholder} required={f.required}
                      onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))} />
                  ) : f.type === 'select' ? (
                    <select className={inputCls} value={String(values[f.name] ?? '')} required={f.required}
                      onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}>
                      <option value="">Select…</option>
                      {(f.options ?? []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  ) : f.type === 'bool' ? (
                    <label className="flex h-10 items-center gap-2 rounded-lg border border-line px-3">
                      <input type="checkbox" checked={Boolean(values[f.name])} onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.checked }))} />
                      <span className="text-sm text-neutral-600">{values[f.name] ? 'Enabled' : 'Disabled'}</span>
                    </label>
                  ) : f.type === 'color' ? (
                    <input type="color" className={`${inputCls} h-10`} value={String(values[f.name] ?? '#F26A1B')}
                      onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))} />
                  ) : (
                    <input
                      type={f.type === 'number' ? 'number' : f.type === 'date' ? 'date' : f.type === 'datetime' ? 'datetime-local' : 'text'}
                      step={f.type === 'number' ? 'any' : undefined}
                      className={inputCls}
                      value={values[f.name] === null || values[f.name] === undefined ? '' : String(values[f.name])}
                      placeholder={f.placeholder}
                      required={f.required}
                      onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
                    />
                  )}
                </Field>
              </div>
            ))}
          </div>
          {formError ? (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700" role="alert">
              <span className="material-symbols-outlined text-[18px]">error</span><span>{formError}</span>
            </div>
          ) : null}
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setModalOpen(false)}>Cancel</Btn>
            <Btn type="submit" disabled={saving}>{saving ? 'Saving…' : editingId ? 'Save changes' : 'Create'}</Btn>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function Toggle({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className={`flex cursor-pointer items-center gap-2.5 rounded-lg border border-line px-3 py-2.5 text-sm ${disabled ? 'opacity-50' : ''}`}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={(e) => { e.preventDefault(); onChange(!checked); }}
        className={`relative h-6 w-11 shrink-0 rounded-full transition ${checked ? 'bg-brand' : 'bg-neutral-300'}`}
      >
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? 'left-[22px]' : 'left-0.5'}`} aria-hidden="true" />
      </button>
      <span className="text-neutral-700">{label}</span>
    </label>
  );
}

export function downloadBlob(content: Blob, filename: string): void {
  const url = URL.createObjectURL(content);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10000);
}
