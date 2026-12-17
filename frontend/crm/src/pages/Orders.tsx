import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import api, { formatCurrency, formatDate, formatDateTime } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, SkeletonRows, StatusBadge, confirmAction, downloadBlob, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';

const ORDER_STATUSES = ['pending', 'confirmed', 'packed', 'shipped', 'delivered', 'cancelled', 'returned', 'refunded'];
const NEXT_STATUSES: Record<string, string[]> = {
  pending: ['confirmed', 'cancelled'],
  confirmed: ['packed', 'cancelled'],
  packed: ['shipped', 'cancelled'],
  shipped: ['delivered', 'returned'],
  delivered: ['returned'],
  returned: ['refunded'],
  cancelled: [],
  refunded: [],
};

function paymentMethodLabel(method?: string): string {
  const labels: Record<string, string> = {
    cod: 'Cash on Delivery', bank: 'Bank Transfer', khalti: 'Khalti', esewa: 'eSewa',
    ewallet: 'eSewa / Khalti', test: 'Test wallet',
  };
  return labels[String(method ?? '')] ?? String(method ?? '—').replace(/_/g, ' ');
}

function OrdersTab() {
  const [searchParams] = useSearchParams();
  const [statusFilter, setStatusFilter] = useState('');
  const extra = statusFilter ? { status: statusFilter } : {};
  const list = useResourceList('orders', extra, 20);

  const [detail, setDetail] = useState<any | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [nextStatus, setNextStatus] = useState('');
  const [statusNote, setStatusNote] = useState('');
  const [applying, setApplying] = useState(false);
  const [newNote, setNewNote] = useState('');
  const [addingNote, setAddingNote] = useState(false);

  const openOrder = async (id: number) => {
    setLoadingDetail(true);
    try {
      const fresh = await api.get('orders', id);
      setDetail(fresh);
      setNextStatus((NEXT_STATUSES[fresh.status] ?? [])[0] ?? '');
      setStatusNote('');
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not load this order.', 'error');
    } finally { setLoadingDetail(false); }
  };

  useEffect(() => {
    const oid = Number(searchParams.get('order'));
    if (Number.isInteger(oid) && oid > 0) void openOrder(oid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyStatus = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail || !nextStatus) return;
    setApplying(true);
    try {
      const updated = await api.action('orders', detail.id, 'status', { status: nextStatus, note: statusNote.trim() });
      setDetail(updated);
      toast(`Order moved to ${nextStatus.replace(/_/g, ' ')}.`, 'success');
      setStatusNote('');
      setNextStatus((NEXT_STATUSES[updated.status] ?? [])[0] ?? '');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not update the order status.', 'error');
    } finally { setApplying(false); }
  };

  const cancelOrder = async () => {
    if (!detail) return;
    const ok = await confirmAction('Cancel this order?', 'Stock reservations will be released. Paid orders also move to a refund workflow.');
    if (!ok) return;
    try {
      const updated = await api.action('orders', detail.id, 'cancel', {});
      setDetail(updated);
      toast('Order cancelled.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not cancel this order.', 'error');
    }
  };

  const addNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail || !newNote.trim()) return;
    setAddingNote(true);
    try {
      await api.action('orders', detail.id, 'notes', { body: newNote.trim() });
      setNewNote('');
      const fresh = await api.get('orders', detail.id);
      setDetail(fresh);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not add the note.', 'error');
    } finally { setAddingNote(false); }
  };

  const downloadInvoice = async () => {
    if (!detail) return;
    try {
      const html = await api.getInvoiceHtml(detail.id);
      downloadBlob(new Blob([html], { type: 'text/html;charset=utf-8' }), `invoice-${detail.order_number}.html`);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not load the invoice.', 'error');
    }
  };

  const chips: [string, string][] = [['', 'All'], ...ORDER_STATUSES.slice(0, 6).map((s) => [s, s[0].toUpperCase() + s.slice(1)] as [string, string])];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {chips.map(([value, label]) => (
          <button key={label} type="button" onClick={() => { setStatusFilter(value); list.setPage(1); }} aria-pressed={statusFilter === value}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition ${statusFilter === value ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            {label}
          </button>
        ))}
        <div className="relative ml-auto w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Order #, email, phone…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search orders" />
        </div>
      </div>
      <span className="mb-3 block text-sm text-neutral-400">{list.count} orders</span>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="receipt_long" title="No orders found" text="Orders matching this filter will appear here." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Order</th>
                  <th className="px-4 py-3 font-semibold">Customer</th>
                  <th className="px-4 py-3 font-semibold">Items</th>
                  <th className="px-4 py-3 font-semibold">Payment</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Placed</th>
                  <th className="px-4 py-3 text-right font-semibold">Total</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((o: any) => (
                  <tr key={o.id} className="cursor-pointer border-b border-line/70 last:border-0 hover:bg-orange-50/40" onClick={() => void openOrder(o.id)}>
                    <td className="px-4 py-3 font-medium text-brand">#{o.order_number}</td>
                    <td className="px-4 py-3">
                      <span className="font-medium">{o.customer_name ?? o.user_name ?? o.shipping_name ?? '—'}</span>
                      <span className="block text-xs text-neutral-400">{o.customer_email ?? o.user_email ?? o.shipping_phone ?? ''}</span>
                    </td>
                    <td className="px-4 py-3">{o.item_count ?? o.item_count_annotated ?? (o.items?.length ?? '—')}</td>
                    <td className="px-4 py-3">
                      <StatusBadge value={o.payment_status} />
                      <span className="block text-xs text-neutral-400">{paymentMethodLabel(o.payment_method ?? o.payment?.method)}</span>
                    </td>
                    <td className="px-4 py-3"><StatusBadge value={o.status} /></td>
                    <td className="px-4 py-3 whitespace-nowrap">{formatDate(o.created_at)}</td>
                    <td className="px-4 py-3 text-right font-medium">{formatCurrency(o.total)}</td>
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

      <Modal open={!!detail || loadingDetail} onClose={() => setDetail(null)} title={detail ? `Order ${detail.order_number}` : 'Order'} wide>
        {loadingDetail && !detail ? <SkeletonRows rows={4} /> : detail ? (
          <div>
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <StatusBadge value={detail.status} />
              <StatusBadge value={detail.payment_status} />
              <span className="text-sm text-neutral-500">{paymentMethodLabel(detail.payment_method ?? detail.payment?.method)}</span>
              {detail.payment?.provider_reference ? <span className="text-xs text-neutral-400">Ref: {detail.payment.provider_reference}</span> : null}
              <span className="ml-auto flex gap-2">
                <Btn variant="secondary" onClick={() => void downloadInvoice()}><span className="material-symbols-outlined text-[18px]">download</span> Invoice</Btn>
                {detail.status !== 'cancelled' && detail.status !== 'refunded' ? (
                  <Btn variant="ghost" className="text-red-600" onClick={() => void cancelOrder()}>Cancel order</Btn>
                ) : null}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
              <div className="space-y-4 lg:col-span-3">
                <div className="rounded-xl border border-line">
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                        <th className="px-3.5 py-2.5 font-semibold">Item</th><th className="px-3 py-2.5 text-right font-semibold">Qty</th>
                        <th className="px-3 py-2.5 text-right font-semibold">Unit</th><th className="px-3.5 py-2.5 text-right font-semibold">Line total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detail.items ?? []).map((i: any) => (
                        <tr key={i.id} className="border-b border-line/60 last:border-0">
                          <td className="px-3.5 py-2.5"><span className="font-medium">{i.product_name || i.product?.name || 'Product'}</span><span className="block text-xs text-neutral-400">{i.product_sku || i.product?.sku || ''}</span></td>
                          <td className="px-3 py-2.5 text-right">{i.quantity}</td>
                          <td className="px-3 py-2.5 text-right">{formatCurrency(i.unit_price)}</td>
                          <td className="px-3.5 py-2.5 text-right font-medium">{formatCurrency(i.line_total)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="space-y-1 border-t border-line px-3.5 py-3 text-sm">
                    <div className="flex justify-between"><span className="text-neutral-500">Subtotal</span><span>{formatCurrency(detail.subtotal)}</span></div>
                    {Number(detail.discount_amount) > 0 ? (
                      <div className="flex justify-between text-emerald-700"><span>Discount{detail.coupon_code ? ` (${detail.coupon_code})` : ''}</span><span>− {formatCurrency(detail.discount_amount)}</span></div>
                    ) : null}
                    <div className="flex justify-between"><span className="text-neutral-500">Delivery</span><span>{Number(detail.delivery_fee) === 0 ? 'Free' : formatCurrency(detail.delivery_fee)}</span></div>
                    <div className="flex justify-between"><span className="text-neutral-500">VAT</span><span>{formatCurrency(detail.tax)}</span></div>
                    <div className="flex justify-between border-t border-line pt-2 text-base font-bold"><span>Total</span><span>{formatCurrency(detail.total)}</span></div>
                  </div>
                </div>

                <div className="rounded-xl border border-line p-4">
                  <h3 className="mb-2 text-sm font-semibold">Internal notes</h3>
                  {(detail.notes ?? []).length === 0 ? (
                    <p className="text-sm text-neutral-400">No notes yet.</p>
                  ) : (
                    <ul className="mb-3 space-y-2">
                      {(detail.notes ?? []).map((n: any) => (
                        <li key={n.id} className="rounded-lg bg-surface px-3 py-2 text-sm">
                          <span className="font-medium">{n.author_name ?? 'Staff'}</span>
                          <span className="text-xs text-neutral-400"> · {formatDateTime(n.created_at)}</span>
                          <span className="block">{n.body}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                  <form onSubmit={addNote} className="flex gap-2">
                    <input className={`${inputCls} flex-1`} value={newNote} onChange={(e) => setNewNote(e.target.value)} placeholder="Add an internal note…" aria-label="New internal note" />
                    <Btn type="submit" disabled={addingNote || !newNote.trim()}>{addingNote ? 'Adding…' : 'Add'}</Btn>
                  </form>
                </div>
              </div>

              <div className="space-y-4 lg:col-span-2">
                <div className="rounded-xl border border-line p-4 text-sm">
                  <h3 className="mb-2 text-sm font-semibold">Delivery</h3>
                  <p className="font-medium">{detail.shipping_name}</p>
                  <p className="text-neutral-500">{detail.shipping_phone}</p>
                  <p className="mt-1 text-neutral-500">
                    {[detail.shipping_address, detail.shipping_landmark, detail.shipping_city].filter(Boolean).join(', ')}
                  </p>
                  {detail.shipping_notes ? <p className="mt-1 text-neutral-500">Notes: {detail.shipping_notes}</p> : null}
                  {detail.shipping_zone_name ? <p className="mt-1 text-xs text-neutral-400">Zone: {detail.shipping_zone_name}</p> : null}
                  <p className="mt-2 text-xs text-neutral-400">Placed {formatDateTime(detail.created_at)}</p>
                </div>

                <div className="rounded-xl border border-line p-4">
                  <h3 className="mb-3 text-sm font-semibold">Change status</h3>
                  {(NEXT_STATUSES[detail.status] ?? []).length === 0 ? (
                    <p className="text-sm text-neutral-400">This order is in a terminal state.</p>
                  ) : (
                    <form onSubmit={applyStatus} className="space-y-3">
                      <Field label="New status">
                        <select className={inputCls} value={nextStatus} onChange={(e) => setNextStatus(e.target.value)}>
                          {(NEXT_STATUSES[detail.status] ?? []).map((s) => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}
                        </select>
                      </Field>
                      <Field label="Note (optional)"><input className={inputCls} value={statusNote} onChange={(e) => setStatusNote(e.target.value)} placeholder="Recorded in the timeline" /></Field>
                      <Btn type="submit" disabled={applying || !nextStatus} className="w-full">{applying ? 'Applying…' : 'Apply status'}</Btn>
                    </form>
                  )}
                </div>

                <div className="rounded-xl border border-line p-4">
                  <h3 className="mb-3 text-sm font-semibold">Timeline</h3>
                  {(detail.status_history ?? detail.status_entries ?? []).length === 0 ? (
                    <p className="text-sm text-neutral-400">No status history recorded.</p>
                  ) : (
                    <ul className="space-y-3">
                      {(detail.status_history ?? detail.status_entries ?? []).map((h: any, i: number) => (
                        <li key={i} className="flex gap-2.5">
                          <span className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-brand" aria-hidden="true" />
                          <span className="text-sm">
                            <StatusBadge value={h.status} /> <span className="text-xs text-neutral-400">{formatDateTime(h.timestamp ?? h.created_at)}</span>
                            {h.note ? <span className="block text-xs text-neutral-500">{h.note}</span> : null}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {(detail.return_requests ?? []).length > 0 ? (
                  <div className="rounded-xl border border-line p-4">
                    <h3 className="mb-2 text-sm font-semibold">Returns on this order</h3>
                    <ul className="space-y-1.5 text-sm">
                      {(detail.return_requests ?? []).map((r: any) => (
                        <li key={r.id} className="flex items-center justify-between">
                          <span>#{r.id} · {String(r.reason ?? '').slice(0, 40)}</span><StatusBadge value={r.status} />
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

function ReturnsTab() {
  const [statusFilter, setStatusFilter] = useState('');
  const extra = statusFilter ? { status: statusFilter } : {};
  const list = useResourceList('returns', extra, 20);

  const act = async (row: any, action: 'approve' | 'reject' | 'receive' | 'refund') => {
    const labels: Record<string, [string, string]> = {
      approve: ['Approve return?', 'The customer can now send the item back.'],
      reject: ['Reject return?', 'The return request will be closed without a refund.'],
      receive: ['Mark items received?', 'Received items are restocked into inventory.'],
      refund: ['Refund this return?', 'A refund is issued for the returned item amount and the order payment status syncs.'],
    };
    const [title, msg] = labels[action];
    const ok = await confirmAction(title, msg);
    if (!ok) return;
    try {
      await api.action('returns', row.id, action, { note: '' });
      toast(`Return ${action === 'refund' ? 'refunded' : `${action}d`}.`, 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not update this return.', 'error');
    }
  };

  const chips: [string, string][] = [['', 'All'], ['requested', 'Requested'], ['approved', 'Approved'], ['received', 'Received'], ['refunded', 'Refunded'], ['rejected', 'Rejected']];

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {chips.map(([value, label]) => (
          <button key={label} type="button" onClick={() => { setStatusFilter(value); list.setPage(1); }} aria-pressed={statusFilter === value}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition ${statusFilter === value ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            {label}
          </button>
        ))}
        <span className="ml-auto text-sm text-neutral-400">{list.count} requests</span>
      </div>
      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="undo" title="No return requests" text="Customer return requests will appear here for review." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Return</th>
                  <th className="px-4 py-3 font-semibold">Order</th>
                  <th className="px-4 py-3 font-semibold">Reason</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Requested</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((r: any) => (
                  <tr key={r.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3 font-medium">#{r.id}</td>
                    <td className="px-4 py-3">{r.order_number ?? r.order ?? '—'}</td>
                    <td className="px-4 py-3 max-w-[260px]">
                      <span className="block truncate">{r.reason}</span>
                      {r.resolution_note ? <span className="block truncate text-xs text-neutral-400">{r.resolution_note}</span> : null}
                    </td>
                    <td className="px-4 py-3"><StatusBadge value={r.status} /></td>
                    <td className="px-4 py-3 whitespace-nowrap">{formatDate(r.created_at)}</td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap justify-end gap-1">
                        {r.status === 'requested' ? (
                          <>
                            <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" onClick={() => void act(r, 'approve')}>Approve</Btn>
                            <Btn variant="ghost" className="!px-2.5 !py-1.5 text-xs text-red-600" onClick={() => void act(r, 'reject')}>Reject</Btn>
                          </>
                        ) : null}
                        {r.status === 'approved' ? (
                          <>
                            <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" onClick={() => void act(r, 'receive')}>Mark received</Btn>
                            <Btn variant="secondary" className="!px-2.5 !py-1.5 text-xs" onClick={() => void act(r, 'refund')}>Refund</Btn>
                          </>
                        ) : null}
                        {r.status === 'received' ? (
                          <Btn variant="secondary" className="!px-2.5 !py-1.5 text-xs" onClick={() => void act(r, 'refund')}>Refund</Btn>
                        ) : null}
                        {r.status !== 'requested' && r.status !== 'approved' && r.status !== 'received' ? <span className="text-neutral-300">—</span> : null}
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
      <p className="mt-3 flex items-start gap-1.5 text-xs text-neutral-400">
        <span className="material-symbols-outlined text-[16px]">info</span>
        Refunds issued here complete immediately for manual/test flows; provider refunds (Khalti) are executed from Finance.
      </p>
    </div>
  );
}

export default function OrdersPage() {
  const [tab, setTab] = useState<'orders' | 'returns'>('orders');
  return (
    <div>
      <PageHeader title="Orders & Returns" subtitle="Fulfilment pipeline, notes, invoices, cancellations and return handling." />
      <div className="mb-5 flex gap-2">
        {([['orders', 'Orders', 'receipt_long'], ['returns', 'Returns', 'undo']] as [string, string, string][]).map(([key, label, icon]) => (
          <button key={key} type="button" onClick={() => setTab(key as 'orders' | 'returns')} aria-pressed={tab === key}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>{label}
          </button>
        ))}
      </div>
      {tab === 'orders' ? <OrdersTab /> : <ReturnsTab />}
    </div>
  );
}

export { Badge };
