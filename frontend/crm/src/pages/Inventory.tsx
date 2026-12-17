import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import api, { apiFetch, extractResults, formatCurrency, formatDateTime } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, ResourcePage, SkeletonRows, StatusBadge, confirmAction, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';
import type { ColumnDef, FieldDef } from '../components/ui';

type TabKey = 'stock' | 'transfers' | 'warehouses' | 'movements';

const ADJUST_REASONS = [
  { value: 'adjustment', label: 'Adjustment' },
  { value: 'incoming', label: 'Incoming' },
  { value: 'outgoing', label: 'Outgoing' },
  { value: 'damaged', label: 'Damaged' },
  { value: 'return', label: 'Return' },
];

function StockTab() {
  const [status, setStatus] = useState('');
  const [valuation, setValuation] = useState<any>(null);
  const extra = status ? { status } : {};
  const list = useResourceList('inventory', extra, 20);

  const [adjustFor, setAdjustFor] = useState<any | null>(null);
  const [adjustForm, setAdjustForm] = useState({ change: '', reason: 'adjustment', reference: '', note: '' });
  const [saving, setSaving] = useState(false);

  const [historyFor, setHistoryFor] = useState<any | null>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [historyCount, setHistoryCount] = useState(0);
  const [historyPage, setHistoryPage] = useState(1);
  const [historyLoading, setHistoryLoading] = useState(false);

  const loadValuation = useCallback(async () => {
    try {
      const data: any = await apiFetch('/crm/inventory/valuation/');
      setValuation(data);
    } catch { /* KPI strip optional */ }
  }, []);

  useEffect(() => { void loadValuation(); }, [loadValuation]);

  const loadHistory = useCallback(async (productId: number, page: number) => {
    setHistoryLoading(true);
    try {
      const data: any = await apiFetch(`/crm/inventory/${productId}/history/?page=${page}&page_size=10`);
      setHistory(extractResults(data));
      setHistoryCount(typeof data?.count === 'number' ? data.count : extractResults(data).length);
      setHistoryPage(page);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not load stock history.', 'error');
    } finally { setHistoryLoading(false); }
  }, []);

  const openHistory = (row: any) => {
    setHistoryFor(row);
    setHistory([]);
    void loadHistory(row.product_id, 1);
  };

  const onAdjust = async (e: FormEvent) => {
    e.preventDefault();
    if (!adjustFor) return;
    const change = Number(adjustForm.change);
    if (!Number.isInteger(change) || change === 0) { toast('Enter a non-zero whole-number change (+ or −).', 'error'); return; }
    setSaving(true);
    try {
      await api.action('inventory', adjustFor.product_id, 'adjust', {
        change,
        reason: adjustForm.reason,
        reference: adjustForm.reference.trim(),
        note: adjustForm.note.trim(),
      });
      toast(`Stock adjusted for ${adjustFor.sku}.`, 'success');
      setAdjustFor(null);
      await list.reload();
      void loadValuation();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not adjust stock.', 'error');
    } finally { setSaving(false); }
  };

  const chips: [string, string][] = [['', 'All stock'], ['in_stock', 'In stock'], ['low_stock', 'Low stock'], ['out_of_stock', 'Out of stock']];
  const valuationTotal = valuation?.total_value ?? valuation?.stock_value ?? valuation?.total_cost_value;

  return (
    <div>
      <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Card className="p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">Stock value (at cost)</p>
          <p className="mt-1 font-display text-xl font-extrabold">{valuationTotal != null ? formatCurrency(valuationTotal) : '—'}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">Products tracked</p>
          <p className="mt-1 font-display text-xl font-extrabold">{list.count}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">Showing</p>
          <p className="mt-1 font-display text-xl font-extrabold capitalize">{status.replace(/_/g, ' ') || 'All stock'}</p>
        </Card>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {chips.map(([value, label]) => (
          <button key={label} type="button" onClick={() => { setStatus(value); list.setPage(1); }}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition ${status === value ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}
            aria-pressed={status === value}>
            {label}
          </button>
        ))}
        <div className="relative ml-auto w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search SKU or name…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search inventory" />
        </div>
      </div>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="inventory_2" title="No stock records" text="Products with stock data will appear here." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Product</th>
                  <th className="px-4 py-3 font-semibold">Category</th>
                  <th className="px-4 py-3 font-semibold">On hand</th>
                  <th className="px-4 py-3 font-semibold">Reserved</th>
                  <th className="px-4 py-3 font-semibold">Available</th>
                  <th className="px-4 py-3 font-semibold">Stock value</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((row: any) => (
                  <tr key={row.product_id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3">
                      <span className="font-medium">{row.name || 'Untitled product'}</span>
                      <span className="block text-xs text-neutral-400">{row.sku}</span>
                    </td>
                    <td className="px-4 py-3">{row.category ?? '—'}</td>
                    <td className="px-4 py-3 font-medium">{row.quantity}</td>
                    <td className="px-4 py-3">{row.reserved ?? 0}</td>
                    <td className="px-4 py-3 font-medium">{row.available}</td>
                    <td className="px-4 py-3">{formatCurrency(row.stock_value)}</td>
                    <td className="px-4 py-3"><StatusBadge value={row.status} /></td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" onClick={() => { setAdjustFor(row); setAdjustForm({ change: '', reason: 'adjustment', reference: '', note: '' }); }}>
                          <span className="material-symbols-outlined text-[16px]">tune</span> Adjust
                        </Btn>
                        <button type="button" className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100" title="History" aria-label={`History for ${row.sku}`} onClick={() => openHistory(row)}>
                          <span className="material-symbols-outlined text-[18px]">history</span>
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

      <Modal open={!!adjustFor} onClose={() => setAdjustFor(null)} title={adjustFor ? `Adjust stock — ${adjustFor.sku}` : 'Adjust stock'}>
        {adjustFor ? (
          <form onSubmit={onAdjust} noValidate>
            <p className="mb-4 text-sm text-neutral-500">
              On hand <strong className="text-ink">{adjustFor.quantity}</strong> · Reserved <strong className="text-ink">{adjustFor.reserved}</strong> · Available <strong className="text-ink">{adjustFor.available}</strong>
            </p>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Change (+ or −) *" hint="Positive adds stock, negative removes it. Recorded in the ledger.">
                <input type="number" step="1" className={inputCls} value={adjustForm.change} required placeholder="e.g. -2 or 10"
                  onChange={(e) => setAdjustForm((f) => ({ ...f, change: e.target.value }))} />
              </Field>
              <Field label="Reason">
                <select className={inputCls} value={adjustForm.reason} onChange={(e) => setAdjustForm((f) => ({ ...f, reason: e.target.value }))}>
                  {ADJUST_REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                </select>
              </Field>
              <Field label="Reference"><input className={inputCls} value={adjustForm.reference} onChange={(e) => setAdjustForm((f) => ({ ...f, reference: e.target.value }))} placeholder="e.g. INV-1042" /></Field>
              <Field label="Note"><input className={inputCls} value={adjustForm.note} onChange={(e) => setAdjustForm((f) => ({ ...f, note: e.target.value }))} /></Field>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <Btn variant="secondary" type="button" onClick={() => setAdjustFor(null)}>Cancel</Btn>
              <Btn type="submit" disabled={saving}>{saving ? 'Saving…' : 'Apply adjustment'}</Btn>
            </div>
          </form>
        ) : null}
      </Modal>

      <Modal open={!!historyFor} onClose={() => setHistoryFor(null)} title={historyFor ? `Stock history — ${historyFor.sku}` : 'Stock history'} wide>
        {historyFor ? (
          historyLoading ? <SkeletonRows rows={4} /> : history.length === 0 ? (
            <p className="py-8 text-center text-sm text-neutral-400">No movements recorded for this product yet.</p>
          ) : (
            <div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-line text-xs uppercase tracking-wide text-neutral-500">
                      <th className="py-2 pr-3 font-semibold">When</th><th className="py-2 pr-3 font-semibold">Type</th>
                      <th className="py-2 pr-3 font-semibold">Warehouse</th><th className="py-2 pr-3 font-semibold">Qty</th>
                      <th className="py-2 font-semibold">Reference / note</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((m: any) => (
                      <tr key={m.id} className="border-b border-line/60 last:border-0">
                        <td className="py-2.5 pr-3 whitespace-nowrap">{formatDateTime(m.created_at)}</td>
                        <td className="py-2.5 pr-3"><Badge tone="blue">{String(m.movement_type).replace(/_/g, ' ')}</Badge></td>
                        <td className="py-2.5 pr-3">{m.warehouse_name ?? '—'}</td>
                        <td className={`py-2.5 pr-3 font-semibold ${Number(m.quantity) < 0 ? 'text-red-600' : 'text-emerald-600'}`}>{m.quantity > 0 ? `+${m.quantity}` : m.quantity}</td>
                        <td className="py-2.5 text-neutral-500">{[m.reference, m.note].filter(Boolean).join(' · ') || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-4 flex items-center justify-between">
                <span className="text-sm text-neutral-400">{historyCount} movements</span>
                <Pagination page={historyPage} totalPages={Math.max(1, Math.ceil(historyCount / 10))} onChange={(p) => void loadHistory(historyFor.product_id, p)} />
              </div>
            </div>
          )
        ) : null}
      </Modal>
    </div>
  );
}

interface ItemRow { product: string; quantity: string }

function TransfersTab() {
  const list = useResourceList('stock-transfers', {}, 20);
  const [warehouses, setWarehouses] = useState<any[]>([]);
  const [products, setProducts] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ from_warehouse: '', to_warehouse: '', note: '' });
  const [items, setItems] = useState<ItemRow[]>([{ product: '', quantity: '1' }]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const [wh, pr] = await Promise.all([
          api.list('warehouses', { page_size: 100 }),
          api.list('products', { page_size: 200 }),
        ]);
        setWarehouses(extractResults(wh));
        setProducts(extractResults(pr));
      } catch { /* selects optional */ }
    })();
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const validItems = items.filter((i) => i.product && Number(i.quantity) > 0);
    if (!validItems.length) { toast('Add at least one product line.', 'error'); return; }
    if (form.from_warehouse === form.to_warehouse) { toast('Source and destination must differ.', 'error'); return; }
    setSaving(true);
    try {
      await api.create('stock-transfers', {
        from_warehouse: Number(form.from_warehouse),
        to_warehouse: Number(form.to_warehouse),
        note: form.note.trim(),
        items_input: validItems.map((i) => ({ product: Number(i.product), quantity: Number(i.quantity) })),
      });
      toast('Transfer created (pending). Complete it to move stock.', 'success');
      setOpen(false);
      setItems([{ product: '', quantity: '1' }]);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not create the transfer.', 'error');
    } finally { setSaving(false); }
  };

  const act = async (row: any, action: 'complete' | 'cancel') => {
    const ok = action === 'complete'
      ? await confirmAction('Complete transfer?', 'Stock quantities will move between warehouses via paired ledger entries.')
      : await confirmAction('Cancel transfer?', 'This pending transfer will be cancelled.');
    if (!ok) return;
    try {
      await api.action('stock-transfers', row.id, action);
      toast(action === 'complete' ? 'Transfer completed.' : 'Transfer cancelled.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Action failed.', 'error');
    }
  };

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search transfers…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search transfers" />
        </div>
        <span className="text-sm text-neutral-400">{list.count} total</span>
        <Btn className="ml-auto" onClick={() => setOpen(true)}><span className="material-symbols-outlined text-[18px]">add</span> New transfer</Btn>
      </div>
      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="swap_horiz" title="No transfers yet" text="Warehouse-to-warehouse movements will appear here." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">From → To</th>
                  <th className="px-4 py-3 font-semibold">Items</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Created</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((row: any) => (
                  <tr key={row.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3 font-medium">{row.from_warehouse_name} → {row.to_warehouse_name}</td>
                    <td className="px-4 py-3">
                      {(row.items ?? []).map((i: any) => (
                        <span key={i.id} className="block text-xs text-neutral-500">{i.product_name ?? i.product_sku} × {i.quantity}</span>
                      ))}
                    </td>
                    <td className="px-4 py-3"><StatusBadge value={row.status} /></td>
                    <td className="px-4 py-3">{formatDateTime(row.created_at)}</td>
                    <td className="px-4 py-3">
                      {row.status === 'pending' ? (
                        <div className="flex justify-end gap-1">
                          <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" onClick={() => void act(row, 'complete')}>Complete</Btn>
                          <Btn variant="ghost" className="!px-2.5 !py-1.5 text-xs text-red-600" onClick={() => void act(row, 'cancel')}>Cancel</Btn>
                        </div>
                      ) : <span className="text-neutral-300">—</span>}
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

      <Modal open={open} onClose={() => setOpen(false)} title="New stock transfer" wide>
        <form onSubmit={submit} noValidate>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="From warehouse *">
              <select className={inputCls} required value={form.from_warehouse} onChange={(e) => setForm((f) => ({ ...f, from_warehouse: e.target.value }))}>
                <option value="">Select…</option>
                {warehouses.map((w: any) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
              </select>
            </Field>
            <Field label="To warehouse *">
              <select className={inputCls} required value={form.to_warehouse} onChange={(e) => setForm((f) => ({ ...f, to_warehouse: e.target.value }))}>
                <option value="">Select…</option>
                {warehouses.map((w: any) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
              </select>
            </Field>
            <div className="sm:col-span-2">
              <Field label="Note"><input className={inputCls} value={form.note} onChange={(e) => setForm((f) => ({ ...f, note: e.target.value }))} /></Field>
            </div>
          </div>
          <h3 className="mb-2 mt-5 text-sm font-semibold">Items</h3>
          <div className="space-y-2">
            {items.map((item, idx) => (
              <div key={idx} className="flex gap-2">
                <select className={`${inputCls} flex-1`} value={item.product} onChange={(e) => setItems((prev) => prev.map((r, i) => i === idx ? { ...r, product: e.target.value } : r))} aria-label="Product">
                  <option value="">Select product…</option>
                  {products.map((p: any) => <option key={p.id} value={p.id}>{p.name || 'Untitled'} ({p.sku})</option>)}
                </select>
                <input type="number" min="1" className={`${inputCls} w-24`} value={item.quantity} onChange={(e) => setItems((prev) => prev.map((r, i) => i === idx ? { ...r, quantity: e.target.value } : r))} aria-label="Quantity" />
                <button type="button" className="rounded-lg p-2 text-red-500 hover:bg-red-50" aria-label="Remove line" onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}>
                  <span className="material-symbols-outlined text-[18px]">delete</span>
                </button>
              </div>
            ))}
          </div>
          <Btn variant="secondary" type="button" className="mt-3" onClick={() => setItems((prev) => [...prev, { product: '', quantity: '1' }])}>
            <span className="material-symbols-outlined text-[18px]">add</span> Add line
          </Btn>
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setOpen(false)}>Cancel</Btn>
            <Btn type="submit" disabled={saving}>{saving ? 'Creating…' : 'Create transfer'}</Btn>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function MovementsTab() {
  const list = useResourceList('stock-movements', {}, 20);
  const [typeFilter, setTypeFilter] = useState('');
  const extra = typeFilter ? { movement_type: typeFilter } : {};
  const filtered = useResourceList('stock-movements', extra, 20);
  const active = typeFilter ? filtered : list;

  const typeOptions = ['', 'incoming', 'outgoing', 'adjustment', 'damaged', 'return', 'transfer_in', 'transfer_out'];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search product, reference…" value={active.search}
            onChange={(e) => { active.setSearch(e.target.value); active.setPage(1); }} aria-label="Search movements" />
        </div>
        <select className={`${inputCls} w-auto`} value={typeFilter} onChange={(e) => { setTypeFilter(e.target.value); }} aria-label="Filter by movement type">
          {typeOptions.map((t) => <option key={t || 'all'} value={t}>{t ? t.replace(/_/g, ' ') : 'All types'}</option>)}
        </select>
        <span className="text-sm capitalize text-neutral-400">{active.count} movements</span>
      </div>
      <Card>
        {active.loading ? <SkeletonRows /> : active.error ? (
          <ErrorState message={active.error} onRetry={() => void active.reload()} />
        ) : active.items.length === 0 ? (
          <EmptyState icon="history" title="No movements" text="Every stock change is recorded here with its reason and reference." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[800px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">When</th>
                  <th className="px-4 py-3 font-semibold">Product</th>
                  <th className="px-4 py-3 font-semibold">Type</th>
                  <th className="px-4 py-3 font-semibold">Warehouse</th>
                  <th className="px-4 py-3 font-semibold">Qty</th>
                  <th className="px-4 py-3 font-semibold">Reference</th>
                  <th className="px-4 py-3 font-semibold">By</th>
                </tr>
              </thead>
              <tbody>
                {active.items.map((m: any) => (
                  <tr key={m.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3 whitespace-nowrap">{formatDateTime(m.created_at)}</td>
                    <td className="px-4 py-3"><span className="font-medium">{m.product_name}</span><span className="block text-xs text-neutral-400">{m.product_sku}</span></td>
                    <td className="px-4 py-3"><Badge tone="blue">{String(m.movement_type).replace(/_/g, ' ')}</Badge></td>
                    <td className="px-4 py-3">{m.warehouse_name ?? '—'}</td>
                    <td className={`px-4 py-3 font-semibold ${Number(m.quantity) < 0 ? 'text-red-600' : 'text-emerald-600'}`}>{Number(m.quantity) > 0 ? `+${m.quantity}` : m.quantity}</td>
                    <td className="px-4 py-3 text-neutral-500">{[m.reference, m.note].filter(Boolean).join(' · ') || '—'}</td>
                    <td className="px-4 py-3">{m.performed_by_name ?? 'System'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <div className="mt-4 flex items-center justify-between">
        <span className="text-sm text-neutral-400">Page {active.page} of {active.totalPages}</span>
        <Pagination page={active.page} totalPages={active.totalPages} onChange={(p) => { active.setPage(p); void active.reload(p); }} />
      </div>
    </div>
  );
}

const warehouseFields: FieldDef[] = [
  { name: 'name', label: 'Name', required: true },
  { name: 'code', label: 'Code', required: true, placeholder: 'e.g. KTM-MAIN' },
  { name: 'city', label: 'City' },
  { name: 'address', label: 'Address', type: 'textarea' },
  { name: 'is_active', label: 'Active', type: 'bool' },
];

const warehouseColumns: ColumnDef[] = [
  { key: 'name', label: 'Name', render: (r) => <span className="font-medium">{r.name}</span> },
  { key: 'code', label: 'Code' },
  { key: 'city', label: 'City' },
  { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
];

export default function InventoryPage() {
  const [tab, setTab] = useState<TabKey>('stock');
  const tabs: [TabKey, string, string][] = [
    ['stock', 'Stock levels', 'inventory_2'],
    ['transfers', 'Transfers', 'swap_horiz'],
    ['warehouses', 'Warehouses', 'warehouse'],
    ['movements', 'Movement ledger', 'history'],
  ];
  return (
    <div>
      <PageHeader title="Inventory" subtitle="On-hand vs reserved stock, adjustments, transfers and the full movement ledger." />
      <div className="mb-5 flex flex-wrap gap-2">
        {tabs.map(([key, label, icon]) => (
          <button key={key} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>{label}
          </button>
        ))}
      </div>
      {tab === 'stock' ? <StockTab /> : tab === 'transfers' ? <TransfersTab /> : tab === 'movements' ? <MovementsTab /> : (
        <ResourcePage
          title="Warehouses"
          subtitle="Stock locations used by adjustments, transfers and goods receipts."
          endpoint="warehouses"
          icon="warehouse"
          fields={warehouseFields}
          columns={warehouseColumns}
          defaults={{ is_active: true }}
          hideCreate={false}
        />
      )}
    </div>
  );
}
