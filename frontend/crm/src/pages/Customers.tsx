import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { apiFetch, extractResults, formatCurrency, formatDate, formatDateTime } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, SkeletonRows, StatusBadge, downloadBlob, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';

const SEGMENTS = ['', 'new', 'regular', 'vip', 'wholesale'];

export default function CustomersPage() {
  const navigate = useNavigate();
  const [segment, setSegment] = useState('');
  const extra = segment ? { segment } : {};
  const list = useResourceList('customers', extra, 20);

  const [detail, setDetail] = useState<any | null>(null);
  const [detailTab, setDetailTab] = useState<'profile' | 'orders' | 'notes' | 'activity'>('profile');
  const [orders, setOrders] = useState<any[]>([]);
  const [notes, setNotes] = useState<any[]>([]);
  const [activity, setActivity] = useState<any[]>([]);
  const [form, setForm] = useState<Record<string, any>>({});
  const [saving, setSaving] = useState(false);
  const [newNote, setNewNote] = useState('');
  const [newActivity, setNewActivity] = useState('');
  const [exporting, setExporting] = useState(false);

  const loadSubData = async (customerId: number, tab: string) => {
    try {
      if (tab === 'orders') {
        const data: any = await api.action('customers', customerId, 'orders');
        setOrders(extractResults(data));
      } else if (tab === 'notes') {
        const data: any = await api.action('customers', customerId, 'notes');
        setNotes(extractResults(data));
      } else if (tab === 'activity') {
        const data: any = await api.action('customers', customerId, 'activity');
        setActivity(extractResults(data));
      }
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not load customer details.', 'error');
    }
  };

  const openCustomer = async (row: any) => {
    setDetailTab('profile');
    try {
      const fresh = await api.get('customers', row.id);
      setDetail(fresh);
      setForm({
        name: fresh.name ?? '', phone: fresh.phone ?? '', city: fresh.city ?? '', address: fresh.address ?? '',
        segment: fresh.segment ?? 'new', discount_percent: fresh.discount_percent ?? '0.00',
        is_contractor: !!fresh.is_contractor, notes: fresh.profile_notes ?? '',
      });
      setOrders([]); setNotes([]); setActivity([]);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not load this customer.', 'error');
    }
  };

  useEffect(() => {
    if (detail && detailTab !== 'profile') void loadSubData(detail.id, detailTab);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detailTab]);

  const onSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    setSaving(true);
    try {
      await api.update('customers', detail.id, {
        name: form.name, phone: form.phone, city: form.city, address: form.address,
        segment: form.segment, discount_percent: Number(form.discount_percent ?? 0),
        is_contractor: Boolean(form.is_contractor), notes: form.notes ?? '',
      });
      toast('Customer updated.', 'success');
      await openCustomer(detail);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not update this customer.', 'error');
    } finally { setSaving(false); }
  };

  const addNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail || !newNote.trim()) return;
    try {
      await api.action('customers', detail.id, 'notes', { body: newNote.trim() });
      setNewNote('');
      await loadSubData(detail.id, 'notes');
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not add the note.', 'error');
    }
  };

  const addActivity = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail || !newActivity.trim()) return;
    try {
      await api.action('customers', detail.id, 'activity', { activity_type: 'note', description: newActivity.trim() });
      setNewActivity('');
      await loadSubData(detail.id, 'activity');
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not log the activity.', 'error');
    }
  };

  const onExport = async () => {
    setExporting(true);
    try {
      const csv = await apiFetch('/crm/customers/export/', { raw: true });
      downloadBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), 'customers.csv');
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Export failed.', 'error');
    } finally { setExporting(false); }
  };

  return (
    <div>
      <PageHeader
        title="Customers"
        subtitle="Segments, lifetime spend, saved addresses, orders, notes and activity."
        actions={
          <Btn variant="secondary" onClick={() => void onExport()} disabled={exporting}>
            <span className="material-symbols-outlined text-[18px]">download</span> {exporting ? 'Exporting…' : 'Export CSV'}
          </Btn>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {SEGMENTS.map((s) => (
          <button key={s || 'all'} type="button" onClick={() => { setSegment(s); list.setPage(1); }} aria-pressed={segment === s}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium capitalize transition ${segment === s ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            {s || 'All segments'}
          </button>
        ))}
        <div className="relative ml-auto w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Name, email, phone…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search customers" />
        </div>
      </div>
      <span className="mb-3 block text-sm text-neutral-400">{list.count} customers</span>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="group" title="No customers found" text="Registered customers will appear here once they sign up." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Customer</th>
                  <th className="px-4 py-3 font-semibold">Segment</th>
                  <th className="px-4 py-3 font-semibold">Orders</th>
                  <th className="px-4 py-3 font-semibold">Total spent</th>
                  <th className="px-4 py-3 font-semibold">Last order</th>
                  <th className="px-4 py-3 font-semibold">Joined</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((c: any) => (
                  <tr key={c.id} className="cursor-pointer border-b border-line/70 last:border-0 hover:bg-orange-50/40" onClick={() => void openCustomer(c)}>
                    <td className="px-4 py-3">
                      <span className="font-medium">{c.name}</span>
                      <span className="block text-xs text-neutral-400">{c.email}</span>
                      {c.is_contractor ? <Badge tone="orange">Contractor</Badge> : null}
                    </td>
                    <td className="px-4 py-3"><Badge tone={c.segment === 'vip' ? 'orange' : c.segment === 'wholesale' ? 'blue' : 'gray'}>{String(c.segment ?? 'new').replace(/_/g, ' ')}</Badge></td>
                    <td className="px-4 py-3">{c.orders_count ?? 0}</td>
                    <td className="px-4 py-3 font-medium">{formatCurrency(c.total_spent)}</td>
                    <td className="px-4 py-3">{formatDate(c.last_order_at)}</td>
                    <td className="px-4 py-3">{formatDate(c.date_joined)}</td>
                    <td className="px-4 py-3">{c.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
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

      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? `${detail.name} — ${detail.email}` : 'Customer'} wide>
        {detail ? (
          <div>
            <div className="mb-4 flex flex-wrap gap-2">
              {([['profile', 'Profile'], ['orders', 'Orders'], ['notes', 'Notes'], ['activity', 'Activity']] as [string, string][]).map(([key, label]) => (
                <button key={key} type="button" onClick={() => setDetailTab(key as any)} aria-pressed={detailTab === key}
                  className={`rounded-full px-3.5 py-1.5 text-sm font-medium transition ${detailTab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
                  {label}
                </button>
              ))}
            </div>

            {detailTab === 'profile' ? (
              <form onSubmit={onSaveProfile} noValidate>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <Field label="Full name"><input className={inputCls} value={String(form.name ?? '')} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} /></Field>
                  <Field label="Phone"><input className={inputCls} value={String(form.phone ?? '')} onChange={(e) => setForm((f) => ({ ...f, phone: e.target.value }))} /></Field>
                  <Field label="City"><input className={inputCls} value={String(form.city ?? '')} onChange={(e) => setForm((f) => ({ ...f, city: e.target.value }))} /></Field>
                  <Field label="Default address line"><input className={inputCls} value={String(form.address ?? '')} onChange={(e) => setForm((f) => ({ ...f, address: e.target.value }))} /></Field>
                  <Field label="Segment">
                    <select className={inputCls} value={String(form.segment ?? 'new')} onChange={(e) => setForm((f) => ({ ...f, segment: e.target.value }))}>
                      <option value="new">New</option><option value="regular">Regular</option>
                      <option value="vip">VIP</option><option value="wholesale">Wholesale</option>
                    </select>
                  </Field>
                  <Field label="Profile discount (%)" hint="Applied by the server on this customer's orders.">
                    <input type="number" step="any" min="0" max="100" className={inputCls} value={String(form.discount_percent ?? 0)} onChange={(e) => setForm((f) => ({ ...f, discount_percent: e.target.value }))} />
                  </Field>
                  <label className="flex items-center gap-2 text-sm sm:col-span-2">
                    <input type="checkbox" checked={Boolean(form.is_contractor)} onChange={(e) => setForm((f) => ({ ...f, is_contractor: e.target.checked }))} />
                    Contractor account
                  </label>
                  <div className="sm:col-span-2">
                    <Field label="Profile notes (internal)"><textarea className={inputCls} rows={3} value={String(form.notes ?? '')} onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))} /></Field>
                  </div>
                </div>
                <div className="mt-5 flex justify-end gap-2">
                  <Btn type="submit" disabled={saving}>{saving ? 'Saving…' : 'Save customer'}</Btn>
                </div>
                {(detail.addresses ?? []).length > 0 ? (
                  <div className="mt-6">
                    <h3 className="mb-2 text-sm font-semibold">Saved addresses</h3>
                    <ul className="space-y-2">
                      {(detail.addresses ?? []).map((a: any) => (
                        <li key={a.id} className="rounded-lg border border-line px-3.5 py-2.5 text-sm">
                          <span className="font-medium">{a.label || 'Address'}{a.is_default ? <Badge tone="orange"> Default</Badge> : null}</span>
                          <span className="block text-neutral-500">{a.full_name} · {a.phone}</span>
                          <span className="block text-neutral-500">{[a.address, a.landmark, a.city].filter(Boolean).join(', ')}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                <p className="mt-4 text-xs text-neutral-400">
                  {detail.orders_count ?? 0} orders · {formatCurrency(detail.total_spent)} lifetime spend · member since {formatDate(detail.date_joined)}
                </p>
              </form>
            ) : null}

            {detailTab === 'orders' ? (
              orders.length === 0 ? <p className="py-8 text-center text-sm text-neutral-400">No orders from this customer yet.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[560px] text-left text-sm">
                    <thead>
                      <tr className="border-b border-line text-xs uppercase tracking-wide text-neutral-500">
                        <th className="py-2 pr-3 font-semibold">Order</th><th className="py-2 pr-3 font-semibold">Status</th>
                        <th className="py-2 pr-3 font-semibold">Payment</th><th className="py-2 pr-3 font-semibold">Placed</th>
                        <th className="py-2 text-right font-semibold">Total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {orders.map((o: any) => (
                        <tr key={o.id} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-orange-50/40"
                          onClick={() => { setDetail(null); navigate(`/orders?order=${o.id}`); }}>
                          <td className="py-2.5 pr-3 font-medium text-brand">#{o.order_number}</td>
                          <td className="py-2.5 pr-3"><StatusBadge value={o.status} /></td>
                          <td className="py-2.5 pr-3"><StatusBadge value={o.payment_status} /></td>
                          <td className="py-2.5 pr-3">{formatDate(o.created_at)}</td>
                          <td className="py-2.5 text-right font-medium">{formatCurrency(o.total)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            ) : null}

            {detailTab === 'notes' ? (
              <div>
                {notes.length === 0 ? <p className="py-6 text-center text-sm text-neutral-400">No notes yet.</p> : (
                  <ul className="mb-4 space-y-2">
                    {notes.map((n: any) => (
                      <li key={n.id} className="rounded-lg bg-surface px-3.5 py-2.5 text-sm">
                        <span className="font-medium">{n.created_by_name ?? 'Staff'}</span>
                        <span className="text-xs text-neutral-400"> · {formatDateTime(n.created_at)}</span>
                        <span className="block">{n.body}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <form onSubmit={addNote} className="flex gap-2">
                  <input className={`${inputCls} flex-1`} value={newNote} onChange={(e) => setNewNote(e.target.value)} placeholder="Add an internal note…" aria-label="New customer note" />
                  <Btn type="submit" disabled={!newNote.trim()}>Add note</Btn>
                </form>
              </div>
            ) : null}

            {detailTab === 'activity' ? (
              <div>
                {activity.length === 0 ? <p className="py-6 text-center text-sm text-neutral-400">No activity logged yet.</p> : (
                  <ul className="mb-4 space-y-2">
                    {activity.map((a: any) => (
                      <li key={a.id} className="rounded-lg bg-surface px-3.5 py-2.5 text-sm">
                        <Badge tone="blue">{String(a.activity_type ?? 'note').replace(/_/g, ' ')}</Badge>{' '}
                        <span className="text-xs text-neutral-400">{formatDateTime(a.created_at)}</span>
                        <span className="block">{a.description}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <form onSubmit={addActivity} className="flex gap-2">
                  <input className={`${inputCls} flex-1`} value={newActivity} onChange={(e) => setNewActivity(e.target.value)} placeholder="Log an interaction (call, email, visit)…" aria-label="Log activity" />
                  <Btn type="submit" disabled={!newActivity.trim()}>Log activity</Btn>
                </form>
              </div>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
