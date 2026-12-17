import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import api, { formatCurrency, formatDate, formatDateTime } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, ResourcePage, SkeletonRows, StatusBadge, confirmAction, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';
import type { ColumnDef, FieldDef } from '../components/ui';

type TabKey = 'overview' | 'payments' | 'refunds' | 'expenses';

const METHOD_LABELS: Record<string, string> = {
  cod: 'Cash on Delivery', bank: 'Bank Transfer', khalti: 'Khalti', esewa: 'eSewa', test: 'Test wallet',
};

function OverviewTab() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reconciling, setReconciling] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try { setData(await api.financeSummary()); }
    catch (e: any) { setError(e?.message ?? 'Could not load the finance summary.'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const reconcileAll = async () => {
    setReconciling(true);
    try {
      const res: any = await api.collectionAction('payments', 'reconcile', {});
      toast(`Reconciled: checked ${res?.checked ?? 0}, updated ${res?.updated ?? 0}, errors ${res?.errors ?? 0}.`, 'success');
      await load();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Reconciliation failed.', 'error');
    } finally { setReconciling(false); }
  };

  if (loading && !data) return <Card><SkeletonRows rows={5} /></Card>;
  if (error || !data) return <Card><ErrorState message={error ?? 'Could not load finance.'} onRetry={() => void load()} /></Card>;

  const kpis = [
    { label: 'Collected', value: formatCurrency(data.collected), icon: 'payments', hint: 'Successful + later-refunded payments' },
    { label: 'Net cash', value: formatCurrency(data.net_cash), icon: 'account_balance_wallet', hint: 'Collected − refunds − expenses' },
    { label: 'Pending', value: formatCurrency(data.pending), icon: 'schedule', hint: `${data.cod_pending_count ?? 0} COD orders awaiting cash` },
    { label: 'Refunds total', value: formatCurrency(data.refunds_total), icon: 'undo', hint: `${formatCurrency(data.refunds_pending)} still pending` },
    { label: 'Expenses', value: formatCurrency(data.expenses_total), icon: 'receipt_long' },
    { label: 'Failed / cancelled', value: formatCurrency(data.failed_or_cancelled), icon: 'error' },
  ];

  return (
    <div>
      <div className="mb-4 flex justify-end">
        <Btn onClick={() => void reconcileAll()} disabled={reconciling}>
          <span className="material-symbols-outlined text-[18px]">sync</span>
          {reconciling ? 'Reconciling…' : 'Reconcile pending payments'}
        </Btn>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {kpis.map((k) => (
          <Card key={k.label} className="p-5">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">{k.label}</p>
                <p className="mt-1.5 font-display text-[24px] font-extrabold leading-none">{k.value}</p>
                {k.hint ? <p className="mt-2 text-xs text-neutral-400">{k.hint}</p> : null}
              </div>
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-50 text-brand">
                <span className="material-symbols-outlined text-[22px]" aria-hidden="true">{k.icon}</span>
              </span>
            </div>
          </Card>
        ))}
      </div>

      <Card className="mt-4 overflow-hidden">
        <div className="border-b border-line px-5 py-3.5">
          <h2 className="font-display text-base font-bold">Collections by method & status</h2>
          <p className="text-xs text-neutral-400">Every payment record grouped by provider method — the same figures behind the KPIs above.</p>
        </div>
        {(data.by_method ?? []).length === 0 ? (
          <p className="px-5 py-8 text-sm text-neutral-400">No payments recorded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-5 py-2.5 font-semibold">Method</th><th className="px-4 py-2.5 font-semibold">Status</th>
                  <th className="px-4 py-2.5 font-semibold">Count</th><th className="px-4 py-2.5 text-right font-semibold">Total</th>
                </tr>
              </thead>
              <tbody>
                {(data.by_method ?? []).map((row: any, i: number) => (
                  <tr key={i} className="border-b border-line/60 last:border-0">
                    <td className="px-5 py-3 font-medium">{METHOD_LABELS[row.method] ?? row.method}</td>
                    <td className="px-4 py-3"><StatusBadge value={row.status} /></td>
                    <td className="px-4 py-3">{row.count}</td>
                    <td className="px-4 py-3 text-right font-medium">{formatCurrency(row.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function PaymentsTab() {
  const [statusFilter, setStatusFilter] = useState('');
  const [methodFilter, setMethodFilter] = useState('');
  const extra: Record<string, unknown> = {};
  if (statusFilter) extra.status = statusFilter;
  if (methodFilter) extra.method = methodFilter;
  const list = useResourceList('payments', extra, 20);

  const [detail, setDetail] = useState<any | null>(null);
  const [verifyFor, setVerifyFor] = useState<any | null>(null);
  const [verifyForm, setVerifyForm] = useState({ provider_reference: '', note: '' });
  const [busy, setBusy] = useState(false);
  const [reconcilingAll, setReconcilingAll] = useState(false);

  const openDetail = async (row: any) => {
    try { setDetail(await api.get('payments', row.id)); }
    catch (err) { toast(err instanceof ApiError ? err.message : 'Could not load this payment.', 'error'); }
  };

  const onVerify = async (e: FormEvent) => {
    e.preventDefault();
    if (!verifyFor) return;
    setBusy(true);
    try {
      await api.action('payments', verifyFor.id, 'verify', {
        provider_reference: verifyForm.provider_reference.trim(),
        note: verifyForm.note.trim(),
      });
      toast('Bank payment verified — order confirmed.', 'success');
      setVerifyFor(null);
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Verification failed.', 'error');
    } finally { setBusy(false); }
  };

  const onReconcileOne = async (row: any) => {
    setBusy(true);
    try {
      const res: any = await api.action('payments', row.id, 'reconcile');
      toast(`Reconcile outcome: ${res?.outcome ?? 'checked'}.`, res?.outcome === 'success' ? 'success' : 'info');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Reconciliation failed.', 'error');
    } finally { setBusy(false); }
  };

  const onReconcileAll = async () => {
    setReconcilingAll(true);
    try {
      const res: any = await api.collectionAction('payments', 'reconcile', {});
      toast(`Checked ${res?.checked ?? 0}, updated ${res?.updated ?? 0}, errors ${res?.errors ?? 0}.`, 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Reconciliation failed.', 'error');
    } finally { setReconcilingAll(false); }
  };

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Order #, reference, email…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search payments" />
        </div>
        <select className={`${inputCls} w-auto`} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); list.setPage(1); }} aria-label="Filter by status">
          <option value="">All statuses</option>
          {['initiated', 'pending', 'success', 'failed', 'cancelled', 'refunded'].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select className={`${inputCls} w-auto`} value={methodFilter} onChange={(e) => { setMethodFilter(e.target.value); list.setPage(1); }} aria-label="Filter by method">
          <option value="">All methods</option>
          {Object.entries(METHOD_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <span className="text-sm text-neutral-400">{list.count} total</span>
        <Btn variant="secondary" className="ml-auto" onClick={() => void onReconcileAll()} disabled={reconcilingAll}>
          <span className="material-symbols-outlined text-[18px]">sync</span> {reconcilingAll ? 'Reconciling…' : 'Reconcile pending'}
        </Btn>
      </div>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="payments" title="No payments found" text="Payments will appear here as customers check out." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[840px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Order</th>
                  <th className="px-4 py-3 font-semibold">Customer</th>
                  <th className="px-4 py-3 font-semibold">Method</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Reference</th>
                  <th className="px-4 py-3 font-semibold">Created</th>
                  <th className="px-4 py-3 text-right font-semibold">Amount</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((p: any) => (
                  <tr key={p.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3">
                      <Link className="font-medium text-brand hover:underline" to={`/orders?order=${p.order}`}>{p.order_number ? `#${p.order_number}` : `#${p.order}`}</Link>
                    </td>
                    <td className="px-4 py-3"><span className="font-medium">{p.customer_name ?? '—'}</span><span className="block text-xs text-neutral-400">{p.customer_email ?? ''}</span></td>
                    <td className="px-4 py-3">{METHOD_LABELS[p.method] ?? p.method}</td>
                    <td className="px-4 py-3"><StatusBadge value={p.status} /></td>
                    <td className="px-4 py-3 max-w-[160px] truncate text-xs text-neutral-500">{p.provider_reference || '—'}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{formatDate(p.created_at)}</td>
                    <td className="px-4 py-3 text-right font-medium">{formatCurrency(p.amount)}</td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1">
                        <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" onClick={() => void openDetail(p)}>Details</Btn>
                        {p.method === 'bank' && ['pending', 'initiated'].includes(p.status) ? (
                          <Btn className="!px-2.5 !py-1.5 text-xs" onClick={() => { setVerifyFor(p); setVerifyForm({ provider_reference: '', note: '' }); }}>Verify bank</Btn>
                        ) : null}
                        {['khalti', 'esewa', 'test'].includes(p.method) && ['pending', 'initiated'].includes(p.status) ? (
                          <Btn variant="secondary" className="!px-2.5 !py-1.5 text-xs" disabled={busy} onClick={() => void onReconcileOne(p)}>Reconcile</Btn>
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

      <Modal open={!!verifyFor} onClose={() => setVerifyFor(null)} title={verifyFor ? `Verify bank payment — ${formatCurrency(verifyFor.amount)}` : 'Verify bank payment'}>
        <form onSubmit={onVerify} noValidate>
          <p className="mb-4 text-sm text-neutral-500">
            Confirm that the transfer for order <strong className="text-ink">{verifyFor?.order_number}</strong> has arrived in the store bank account.
            The order will be confirmed and stock committed. This action is audited and idempotent.
          </p>
          <div className="grid grid-cols-1 gap-4">
            <Field label="Bank reference / UTR"><input className={inputCls} value={verifyForm.provider_reference} onChange={(e) => setVerifyForm((f) => ({ ...f, provider_reference: e.target.value }))} placeholder="e.g. TXN123456789" /></Field>
            <Field label="Note"><input className={inputCls} value={verifyForm.note} onChange={(e) => setVerifyForm((f) => ({ ...f, note: e.target.value }))} /></Field>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setVerifyFor(null)}>Cancel</Btn>
            <Btn type="submit" disabled={busy}>{busy ? 'Verifying…' : 'Verify payment'}</Btn>
          </div>
        </form>
      </Modal>

      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? `Payment #${detail.id} — ${detail.order_number ?? ''}` : 'Payment'} wide>
        {detail ? (
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <div className="rounded-xl border border-line p-4 text-sm">
              <h3 className="mb-3 font-semibold">Payment</h3>
              <dl className="space-y-2">
                {[
                  ['Method', METHOD_LABELS[detail.method] ?? detail.method],
                  ['Status', detail.status],
                  ['Amount', `${formatCurrency(detail.amount)} ${detail.currency ?? 'NPR'}`],
                  ['Provider reference', detail.provider_reference || '—'],
                  ['Customer', `${detail.customer_name ?? '—'} (${detail.customer_email ?? '—'})`],
                  ['Created', formatDateTime(detail.created_at)],
                  ['Paid at', formatDateTime(detail.paid_at)],
                ].map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-4"><dt className="text-neutral-400">{k}</dt><dd className="text-right font-medium">{v}</dd></div>
                ))}
              </dl>
              <div className="mt-4">
                <Link className="font-medium text-brand hover:underline" to={`/orders?order=${detail.order}`}>Open the full order →</Link>
              </div>
            </div>
            <div className="rounded-xl border border-line p-4">
              <h3 className="mb-3 text-sm font-semibold">Attempt log (no secrets stored)</h3>
              {(detail.attempts ?? []).length === 0 ? (
                <p className="text-sm text-neutral-400">No attempts recorded.</p>
              ) : (
                <ul className="space-y-2.5">
                  {(detail.attempts ?? []).map((a: any) => (
                    <li key={a.id} className="text-sm">
                      <StatusBadge value={a.status} /> <span className="text-xs text-neutral-400">{formatDateTime(a.created_at)}</span>
                      <span className="block text-xs text-neutral-500">{[a.provider, a.reference, a.message].filter(Boolean).join(' · ')}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

function RefundsTab() {
  const [statusFilter, setStatusFilter] = useState('');
  const extra = statusFilter ? { status: statusFilter } : {};
  const list = useResourceList('refunds', extra, 20);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({ payment: '', amount: '', reason: '' });
  const [saving, setSaving] = useState(false);
  const [completeFor, setCompleteFor] = useState<any | null>(null);
  const [completeRef, setCompleteRef] = useState('');
  const [busy, setBusy] = useState(false);

  const onCreate = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.create('refunds', {
        payment: Number(form.payment),
        amount: Number(form.amount),
        reason: form.reason.trim(),
      });
      toast('Refund created (pending). Execute it with the provider or complete it manually.', 'success');
      setCreateOpen(false);
      setForm({ payment: '', amount: '', reason: '' });
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not create the refund.', 'error');
    } finally { setSaving(false); }
  };

  const onExecute = async (row: any) => {
    const ok = await confirmAction('Execute provider refund?', `This asks the payment provider to refund ${formatCurrency(row.amount)} for order ${row.order_number}.`);
    if (!ok) return;
    setBusy(true);
    try {
      await api.action('refunds', row.id, 'execute');
      toast('Provider refund executed.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Provider refund failed.', 'error');
    } finally { setBusy(false); }
  };

  const onComplete = async (e: FormEvent) => {
    e.preventDefault();
    if (!completeFor) return;
    setBusy(true);
    try {
      await api.action('refunds', completeFor.id, 'complete', { provider_reference: completeRef.trim() });
      toast('Refund marked complete.', 'success');
      setCompleteFor(null);
      setCompleteRef('');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not complete the refund.', 'error');
    } finally { setBusy(false); }
  };

  const onFail = async (row: any) => {
    const ok = await confirmAction('Mark refund failed?', 'The refund balance will be released back to the payment.');
    if (!ok) return;
    try {
      await api.action('refunds', row.id, 'fail', {});
      toast('Refund marked failed.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not update the refund.', 'error');
    }
  };

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select className={`${inputCls} w-auto`} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); list.setPage(1); }} aria-label="Filter refunds by status">
          <option value="">All statuses</option>
          {['pending', 'success', 'failed'].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <span className="text-sm text-neutral-400">{list.count} refunds</span>
        <Btn className="ml-auto" onClick={() => setCreateOpen(true)}><span className="material-symbols-outlined text-[18px]">add</span> New manual refund</Btn>
      </div>

      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="undo" title="No refunds yet" text="Refunds issued from returns or manually will appear here." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[800px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Refund</th>
                  <th className="px-4 py-3 font-semibold">Order</th>
                  <th className="px-4 py-3 font-semibold">Reason</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Created</th>
                  <th className="px-4 py-3 text-right font-semibold">Amount</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((r: any) => (
                  <tr key={r.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3 font-medium">#{r.id}</td>
                    <td className="px-4 py-3">
                      <Link className="text-brand hover:underline" to={`/orders?order=${r.order_id}`}>{r.order_number ? `#${r.order_number}` : `Payment #${r.payment}`}</Link>
                    </td>
                    <td className="px-4 py-3 max-w-[240px] truncate">{r.reason || '—'}</td>
                    <td className="px-4 py-3"><StatusBadge value={r.status} /></td>
                    <td className="px-4 py-3 whitespace-nowrap">{formatDate(r.created_at)}</td>
                    <td className="px-4 py-3 text-right font-medium">{formatCurrency(r.amount)}</td>
                    <td className="px-4 py-3">
                      {r.status === 'pending' ? (
                        <div className="flex flex-wrap justify-end gap-1">
                          <Btn variant="outline" className="!px-2.5 !py-1.5 text-xs" disabled={busy} onClick={() => void onExecute(r)}>Execute</Btn>
                          <Btn variant="secondary" className="!px-2.5 !py-1.5 text-xs" onClick={() => { setCompleteFor(r); setCompleteRef(''); }}>Complete</Btn>
                          <Btn variant="ghost" className="!px-2.5 !py-1.5 text-xs text-red-600" onClick={() => void onFail(r)}>Fail</Btn>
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

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="New manual refund">
        <form onSubmit={onCreate} noValidate>
          <div className="grid grid-cols-1 gap-4">
            <Field label="Payment ID *" hint="From the Payments tab (the numeric payment record ID)."><input type="number" min="1" className={inputCls} required value={form.payment} onChange={(e) => setForm((f) => ({ ...f, payment: e.target.value }))} /></Field>
            <Field label="Amount (NPR) *"><input type="number" step="any" min="0" className={inputCls} required value={form.amount} onChange={(e) => setForm((f) => ({ ...f, amount: e.target.value }))} /></Field>
            <Field label="Reason"><input className={inputCls} value={form.reason} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} /></Field>
          </div>
          <p className="mt-3 text-xs text-neutral-400">Creates a pending refund. Use Execute for provider-supported refunds (Khalti/test), or Complete for COD/bank/manual refunds.</p>
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setCreateOpen(false)}>Cancel</Btn>
            <Btn type="submit" disabled={saving}>{saving ? 'Creating…' : 'Create refund'}</Btn>
          </div>
        </form>
      </Modal>

      <Modal open={!!completeFor} onClose={() => setCompleteFor(null)} title={completeFor ? `Complete refund #${completeFor.id}` : 'Complete refund'}>
        <form onSubmit={onComplete} noValidate>
          <p className="mb-4 text-sm text-neutral-500">Mark this {formatCurrency(completeFor?.amount)} refund as completed (e.g. cash/bank refund already sent outside the provider).</p>
          <Field label="Provider / bank reference"><input className={inputCls} value={completeRef} onChange={(e) => setCompleteRef(e.target.value)} placeholder="Optional" /></Field>
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setCompleteFor(null)}>Cancel</Btn>
            <Btn type="submit" disabled={busy}>{busy ? 'Completing…' : 'Mark complete'}</Btn>
          </div>
        </form>
      </Modal>
    </div>
  );
}

const expenseFields: FieldDef[] = [
  { name: 'category', label: 'Category', type: 'select', options: [
    { value: 'rent', label: 'Rent' }, { value: 'utilities', label: 'Utilities' },
    { value: 'salaries', label: 'Salaries' }, { value: 'marketing', label: 'Marketing' },
    { value: 'logistics', label: 'Logistics' }, { value: 'other', label: 'Other' },
  ] },
  { name: 'description', label: 'Description', required: true },
  { name: 'amount', label: 'Amount (NPR) *', type: 'number', required: true },
  { name: 'incurred_on', label: 'Date', type: 'date' },
];

const expenseColumns: ColumnDef[] = [
  { key: 'incurred_on', label: 'Date', render: (r) => formatDate(r.incurred_on) },
  { key: 'category', label: 'Category', render: (r) => <Badge tone="blue">{String(r.category).replace(/_/g, ' ')}</Badge> },
  { key: 'description', label: 'Description' },
  { key: 'amount', label: 'Amount', render: (r) => <span className="font-medium">{formatCurrency(r.amount)}</span> },
  { key: 'created_by_name', label: 'Recorded by' },
];

export default function FinancePage() {
  const [tab, setTab] = useState<TabKey>('overview');
  const tabs: [TabKey, string, string][] = [
    ['overview', 'Overview', 'insights'],
    ['payments', 'Payments', 'payments'],
    ['refunds', 'Refunds', 'undo'],
    ['expenses', 'Expenses', 'receipt_long'],
  ];
  return (
    <div>
      <PageHeader title="Finance & Payments" subtitle="Collections, bank verification, reconciliation, refunds and expenses — server-verified, never browser-trusted." />
      <div className="mb-5 flex flex-wrap gap-2">
        {tabs.map(([key, label, icon]) => (
          <button key={key} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>{label}
          </button>
        ))}
      </div>
      {tab === 'overview' ? <OverviewTab /> : tab === 'payments' ? <PaymentsTab /> : tab === 'refunds' ? <RefundsTab /> : (
        <ResourcePage
          title="Expenses"
          endpoint="expenses"
          icon="receipt_long"
          fields={expenseFields}
          columns={expenseColumns}
          transform={(v) => ({ ...v, amount: v.amount === '' || v.amount === null ? null : Number(v.amount), incurred_on: v.incurred_on || null })}
        />
      )}
    </div>
  );
}
