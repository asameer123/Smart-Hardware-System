import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import api, { extractResults, formatCurrency, formatDate, formatDateTime } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, ResourcePage, SkeletonRows, StatusBadge, confirmAction, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';
import type { ColumnDef, FieldDef } from '../components/ui';

type TabKey = 'orders' | 'suppliers' | 'payments';

interface PoItemRow { product: string; quantity: string; unit_cost: string }

function PurchaseOrdersTab() {
  const [statusFilter, setStatusFilter] = useState('');
  const extra = statusFilter ? { status: statusFilter } : {};
  const list = useResourceList('purchase-orders', extra, 20);
  const [suppliers, setSuppliers] = useState<any[]>([]);
  const [products, setProducts] = useState<any[]>([]);

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({ supplier: '', order_date: '', expected_date: '', notes: '' });
  const [items, setItems] = useState<PoItemRow[]>([{ product: '', quantity: '1', unit_cost: '' }]);
  const [saving, setSaving] = useState(false);

  const [detail, setDetail] = useState<any | null>(null);
  const [receiveOpen, setReceiveOpen] = useState(false);
  const [receiveQtys, setReceiveQtys] = useState<Record<number, string>>({});
  const [receiveForm, setReceiveForm] = useState({ reference: '', notes: '' });
  const [receiving, setReceiving] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const [sups, prods] = await Promise.all([
          api.list('suppliers', { page_size: 200 }),
          api.list('products', { page_size: 200 }),
        ]);
        setSuppliers(extractResults(sups));
        setProducts(extractResults(prods));
      } catch { /* selects optional */ }
    })();
  }, []);

  const refreshDetail = useCallback(async (id: number) => {
    const fresh = await api.get('purchase-orders', id);
    setDetail(fresh);
    return fresh;
  }, []);

  const onCreate = async (e: FormEvent) => {
    e.preventDefault();
    const validItems = items.filter((i) => i.product && Number(i.quantity) > 0 && Number(i.unit_cost) > 0);
    if (!validItems.length) { toast('Add at least one product line with quantity and unit cost.', 'error'); return; }
    setSaving(true);
    try {
      await api.create('purchase-orders', {
        supplier: Number(form.supplier),
        order_date: form.order_date || undefined,
        expected_date: form.expected_date || undefined,
        notes: form.notes.trim(),
        items_input: validItems.map((i) => ({ product: Number(i.product), quantity: Number(i.quantity), unit_cost: Number(i.unit_cost) })),
      });
      toast('Purchase order created.', 'success');
      setCreateOpen(false);
      setItems([{ product: '', quantity: '1', unit_cost: '' }]);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not create the purchase order.', 'error');
    } finally { setSaving(false); }
  };

  const openReceive = (po: any) => {
    const qtys: Record<number, string> = {};
    (po.items ?? []).forEach((i: any) => { qtys[i.id] = String(Math.max(0, (i.quantity ?? 0) - (i.received_quantity ?? 0))); });
    setReceiveQtys(qtys);
    setReceiveForm({ reference: '', notes: '' });
    setReceiveOpen(true);
  };

  const onReceive = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    const receiveItems = (detail.items ?? [])
      .map((i: any) => ({ order_item_id: i.id, quantity: Number(receiveQtys[i.id] ?? 0) }))
      .filter((i: any) => i.quantity > 0);
    if (!receiveItems.length) { toast('Enter a quantity to receive for at least one line.', 'error'); return; }
    setReceiving(true);
    try {
      await api.action('purchase-orders', detail.id, 'receive', {
        items: receiveItems,
        reference: receiveForm.reference.trim(),
        notes: receiveForm.notes.trim(),
      });
      toast('Goods received — stock updated and receipt recorded.', 'success');
      setReceiveOpen(false);
      await refreshDetail(detail.id);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not receive this purchase order.', 'error');
    } finally { setReceiving(false); }
  };

  const onCancel = async (po: any) => {
    const ok = await confirmAction('Cancel purchase order?', 'This purchase order will be cancelled. Received stock is unaffected.');
    if (!ok) return;
    try {
      await api.action('purchase-orders', po.id, 'cancel');
      toast('Purchase order cancelled.', 'success');
      if (detail?.id === po.id) await refreshDetail(po.id);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not cancel this order.', 'error');
    }
  };

  const onDelete = async (po: any) => {
    const ok = await confirmAction('Delete purchase order?', 'Only draft or cancelled purchase orders can be deleted.');
    if (!ok) return;
    try {
      await api.remove('purchase-orders', po.id);
      toast('Purchase order deleted.', 'success');
      setDetail(null);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not delete this purchase order.', 'error');
    }
  };

  const statusOptions = ['', 'draft', 'ordered', 'partial', 'received', 'cancelled'];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search PO number or supplier…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search purchase orders" />
        </div>
        <select className={`${inputCls} w-auto`} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); list.setPage(1); }} aria-label="Filter by status">
          {statusOptions.map((s) => <option key={s || 'all'} value={s}>{s ? s.replace(/_/g, ' ') : 'All statuses'}</option>)}
        </select>
        <span className="text-sm text-neutral-400">{list.count} total</span>
        <Btn className="ml-auto" onClick={() => setCreateOpen(true)}><span className="material-symbols-outlined text-[18px]">add</span> New purchase order</Btn>
      </div>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="local_shipping" title="No purchase orders" text="Create a PO to restock products from a supplier." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">PO</th>
                  <th className="px-4 py-3 font-semibold">Supplier</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Expected</th>
                  <th className="px-4 py-3 font-semibold">Created</th>
                  <th className="px-4 py-3 text-right font-semibold">Total</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((po: any) => (
                  <tr key={po.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3">
                      <button type="button" className="font-medium text-brand hover:underline" onClick={() => setDetail(po)}>{po.order_number}</button>
                    </td>
                    <td className="px-4 py-3">{po.supplier_name ?? '—'}</td>
                    <td className="px-4 py-3"><StatusBadge value={po.status} /></td>
                    <td className="px-4 py-3">{formatDate(po.expected_date)}</td>
                    <td className="px-4 py-3">{formatDate(po.created_at)}</td>
                    <td className="px-4 py-3 text-right font-medium">{formatCurrency(po.total)}</td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1">
                        <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" onClick={() => setDetail(po)}>View</Btn>
                        {['draft', 'ordered', 'partial'].includes(po.status) ? (
                          <Btn variant="secondary" className="!px-2.5 !py-1.5 text-xs" onClick={() => { setDetail(po); openReceive(po); }}>Receive</Btn>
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

      {/* Create */}
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="New purchase order" wide>
        <form onSubmit={onCreate} noValidate>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Supplier *">
              <select className={inputCls} required value={form.supplier} onChange={(e) => setForm((f) => ({ ...f, supplier: e.target.value }))}>
                <option value="">Select supplier…</option>
                {suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </Field>
            <Field label="Order date"><input type="date" className={inputCls} value={form.order_date} onChange={(e) => setForm((f) => ({ ...f, order_date: e.target.value }))} /></Field>
            <Field label="Expected date"><input type="date" className={inputCls} value={form.expected_date} onChange={(e) => setForm((f) => ({ ...f, expected_date: e.target.value }))} /></Field>
            <Field label="Notes"><input className={inputCls} value={form.notes} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
          </div>
          <h3 className="mb-2 mt-5 text-sm font-semibold">Lines</h3>
          <div className="space-y-2">
            {items.map((item, idx) => (
              <div key={idx} className="flex flex-wrap gap-2 sm:flex-nowrap">
                <select className={`${inputCls} flex-1`} value={item.product} onChange={(e) => setItems((prev) => prev.map((r, i) => i === idx ? { ...r, product: e.target.value } : r))} aria-label="Product">
                  <option value="">Select product…</option>
                  {products.map((p: any) => <option key={p.id} value={p.id}>{p.name || 'Untitled'} ({p.sku})</option>)}
                </select>
                <input type="number" min="1" className={`${inputCls} w-24`} value={item.quantity} onChange={(e) => setItems((prev) => prev.map((r, i) => i === idx ? { ...r, quantity: e.target.value } : r))} aria-label="Quantity" placeholder="Qty" />
                <input type="number" step="any" min="0" className={`${inputCls} w-32`} value={item.unit_cost} onChange={(e) => setItems((prev) => prev.map((r, i) => i === idx ? { ...r, unit_cost: e.target.value } : r))} aria-label="Unit cost" placeholder="Unit cost" />
                <button type="button" className="rounded-lg p-2 text-red-500 hover:bg-red-50" aria-label="Remove line" onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}>
                  <span className="material-symbols-outlined text-[18px]">delete</span>
                </button>
              </div>
            ))}
          </div>
          <Btn variant="secondary" type="button" className="mt-3" onClick={() => setItems((prev) => [...prev, { product: '', quantity: '1', unit_cost: '' }])}>
            <span className="material-symbols-outlined text-[18px]">add</span> Add line
          </Btn>
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setCreateOpen(false)}>Cancel</Btn>
            <Btn type="submit" disabled={saving}>{saving ? 'Creating…' : 'Create purchase order'}</Btn>
          </div>
        </form>
      </Modal>

      {/* Detail */}
      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? `Purchase order ${detail.order_number}` : 'Purchase order'} wide>
        {detail ? (
          <div>
            <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
              <StatusBadge value={detail.status} />
              <span className="text-neutral-500">Supplier: <strong className="text-ink">{detail.supplier_name}</strong></span>
              <span className="text-neutral-500">Total: <strong className="text-ink">{formatCurrency(detail.total)}</strong></span>
              <span className="text-neutral-400">Created {formatDateTime(detail.created_at)} by {detail.created_by_name ?? '—'}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead>
                  <tr className="border-b border-line text-xs uppercase tracking-wide text-neutral-500">
                    <th className="py-2 pr-3 font-semibold">Product</th><th className="py-2 pr-3 font-semibold">Qty</th>
                    <th className="py-2 pr-3 font-semibold">Received</th><th className="py-2 pr-3 font-semibold">Unit cost</th>
                    <th className="py-2 font-semibold">Line total</th>
                  </tr>
                </thead>
                <tbody>
                  {(detail.items ?? []).map((i: any) => (
                    <tr key={i.id} className="border-b border-line/60 last:border-0">
                      <td className="py-2.5 pr-3"><span className="font-medium">{i.product_name}</span><span className="block text-xs text-neutral-400">{i.product_sku}</span></td>
                      <td className="py-2.5 pr-3">{i.quantity}</td>
                      <td className="py-2.5 pr-3">{i.received_quantity ?? 0}</td>
                      <td className="py-2.5 pr-3">{formatCurrency(i.unit_cost)}</td>
                      <td className="py-2.5">{formatCurrency(i.line_total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {detail.notes ? <p className="mt-3 text-sm text-neutral-500">Notes: {detail.notes}</p> : null}
            {(detail.receipts ?? []).length > 0 ? (
              <div className="mt-4">
                <h3 className="mb-2 text-sm font-semibold">Goods receipts</h3>
                <ul className="space-y-1.5 text-sm text-neutral-500">
                  {(detail.receipts ?? []).map((r: any) => (
                    <li key={r.id} className="flex flex-wrap gap-2">
                      <Badge tone="blue">{formatDate(r.received_at ?? r.created_at)}</Badge>
                      <span>{(r.items ?? []).map((ri: any) => `${ri.product_name ?? ''} × ${ri.quantity}`).join(', ')}</span>
                      {r.reference ? <span className="text-neutral-400">Ref: {r.reference}</span> : null}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            <div className="mt-5 flex flex-wrap justify-end gap-2 border-t border-line pt-4">
              {['draft', 'cancelled'].includes(detail.status) ? <Btn variant="ghost" className="text-red-600" onClick={() => void onDelete(detail)}>Delete</Btn> : null}
              {['draft', 'ordered', 'partial'].includes(detail.status) ? <Btn variant="ghost" className="text-red-600" onClick={() => void onCancel(detail)}>Cancel order</Btn> : null}
              {['draft', 'ordered', 'partial'].includes(detail.status) ? (
                <Btn onClick={() => openReceive(detail)}><span className="material-symbols-outlined text-[18px]">inventory_2</span> Receive stock</Btn>
              ) : null}
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Receive */}
      <Modal open={receiveOpen && !!detail} onClose={() => setReceiveOpen(false)} title={`Receive — ${detail?.order_number ?? ''}`}>
        {detail ? (
          <form onSubmit={onReceive} noValidate>
            <p className="mb-4 text-sm text-neutral-500">Enter the quantity received per line. Receiving updates stock and records a goods receipt; over-receiving is rejected by the server.</p>
            <div className="space-y-2.5">
              {(detail.items ?? []).map((i: any) => {
                const remaining = Math.max(0, (i.quantity ?? 0) - (i.received_quantity ?? 0));
                return (
                  <div key={i.id} className="flex items-center gap-3 rounded-xl border border-line px-3.5 py-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{i.product_name}</p>
                      <p className="text-xs text-neutral-400">{i.quantity} ordered · {i.received_quantity ?? 0} received · {remaining} remaining</p>
                    </div>
                    <input type="number" min="0" max={remaining} className={`${inputCls} w-24`} value={receiveQtys[i.id] ?? '0'}
                      onChange={(e) => setReceiveQtys((q) => ({ ...q, [i.id]: e.target.value }))} aria-label={`Receive quantity for ${i.product_name}`} />
                  </div>
                );
              })}
            </div>
            <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Reference"><input className={inputCls} value={receiveForm.reference} onChange={(e) => setReceiveForm((f) => ({ ...f, reference: e.target.value }))} placeholder="Delivery note / invoice no." /></Field>
              <Field label="Notes"><input className={inputCls} value={receiveForm.notes} onChange={(e) => setReceiveForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <Btn variant="secondary" type="button" onClick={() => setReceiveOpen(false)}>Cancel</Btn>
              <Btn type="submit" disabled={receiving}>{receiving ? 'Receiving…' : 'Confirm receipt'}</Btn>
            </div>
          </form>
        ) : null}
      </Modal>
    </div>
  );
}

const supplierFields: FieldDef[] = [
  { name: 'name', label: 'Name', required: true },
  { name: 'contact', label: 'Contact person' },
  { name: 'email', label: 'Email' },
  { name: 'phone', label: 'Phone' },
  { name: 'address', label: 'Address', type: 'textarea' },
  { name: 'payment_terms', label: 'Payment terms', placeholder: 'e.g. 30 days net' },
  { name: 'notes', label: 'Notes', type: 'textarea' },
  { name: 'is_active', label: 'Active', type: 'bool' },
];

const supplierColumns: ColumnDef[] = [
  { key: 'name', label: 'Supplier', render: (r) => <span className="font-medium">{r.name}</span> },
  { key: 'contact', label: 'Contact' },
  { key: 'email', label: 'Email' },
  { key: 'phone', label: 'Phone' },
  { key: 'purchase_orders_count', label: 'POs' },
  { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
];

export default function PurchasingPage() {
  const [tab, setTab] = useState<TabKey>('orders');
  const [supplierOptions, setSupplierOptions] = useState<{ value: string; label: string }[]>([]);
  const [paymentPoOptions, setPaymentPoOptions] = useState<{ value: string; label: string }[]>([]);

  useEffect(() => {
    (async () => {
      try {
        const [sups, pos] = await Promise.all([
          api.list('suppliers', { page_size: 200 }),
          api.list('purchase-orders', { page_size: 200 }),
        ]);
        setSupplierOptions(extractResults(sups).map((s: any) => ({ value: String(s.id), label: String(s.name) })));
        setPaymentPoOptions(extractResults(pos).map((p: any) => ({ value: String(p.id), label: String(p.order_number) })));
      } catch { /* options optional */ }
    })();
  }, [tab]);

  const paymentFields: FieldDef[] = [
    { name: 'supplier', label: 'Supplier *', type: 'select', options: supplierOptions, required: true },
    { name: 'purchase_order', label: 'Purchase order', type: 'select', options: paymentPoOptions },
    { name: 'amount', label: 'Amount (NPR) *', type: 'number', required: true },
    { name: 'method', label: 'Method', type: 'select', options: [
      { value: 'bank', label: 'Bank transfer' }, { value: 'cash', label: 'Cash' },
      { value: 'cheque', label: 'Cheque' }, { value: 'card', label: 'Card' },
    ] },
    { name: 'reference', label: 'Reference' },
    { name: 'note', label: 'Note', type: 'textarea' },
  ];

  const paymentColumns: ColumnDef[] = [
    { key: 'supplier_name', label: 'Supplier', render: (r) => <span className="font-medium">{r.supplier_name ?? '—'}</span> },
    { key: 'purchase_order_number', label: 'PO' },
    { key: 'amount', label: 'Amount', render: (r) => <span className="font-medium">{formatCurrency(r.amount)}</span> },
    { key: 'method', label: 'Method', render: (r) => <Badge tone="blue">{String(r.method ?? '—').replace(/_/g, ' ')}</Badge> },
    { key: 'paid_at', label: 'Paid at', render: (r) => formatDateTime(r.paid_at) },
  ];

  const tabs: [TabKey, string, string][] = [
    ['orders', 'Purchase orders', 'receipt_long'],
    ['suppliers', 'Suppliers', 'factory'],
    ['payments', 'Supplier payments', 'payments'],
  ];

  return (
    <div>
      <PageHeader title="Suppliers & Purchasing" subtitle="Suppliers, purchase orders, goods receipts and supplier payments." />
      <div className="mb-5 flex flex-wrap gap-2">
        {tabs.map(([key, label, icon]) => (
          <button key={key} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>{label}
          </button>
        ))}
      </div>
      {tab === 'orders' ? <PurchaseOrdersTab /> : tab === 'suppliers' ? (
        <ResourcePage title="Suppliers" endpoint="suppliers" icon="factory" fields={supplierFields} columns={supplierColumns} defaults={{ is_active: true }} />
      ) : (
        <ResourcePage
          title="Supplier payments"
          endpoint="supplier-payments"
          icon="payments"
          fields={paymentFields}
          columns={paymentColumns}
          transform={(v) => ({
            ...v,
            supplier: v.supplier === '' || v.supplier === null ? null : Number(v.supplier),
            purchase_order: v.purchase_order === '' || v.purchase_order === null ? null : Number(v.purchase_order),
            amount: v.amount === '' || v.amount === null ? null : Number(v.amount),
          })}
        />
      )}
    </div>
  );
}
