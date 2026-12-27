import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import api, { formatDateTime, roleLabel, STAFF_ROLES } from '../lib/api';
import { Badge, Btn, Card, EmptyState, ErrorState, Field, Modal, PageHeader, Pagination, ResourcePage, SkeletonRows, Toggle, confirmAction, inputCls, toast, useResourceList } from '../components/ui';
import { ApiError } from '../lib/api';
import type { ColumnDef, FieldDef } from '../components/ui';

type TabKey = 'payments' | 'zones' | 'templates' | 'staff' | 'audit';

function PaymentsSettingsTab() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toggles, setToggles] = useState<Record<string, boolean>>({ cod: true, khalti: true, esewa: true, bank: true });
  const [credentials, setCredentials] = useState<Record<string, boolean>>({});
  const [taxRate, setTaxRate] = useState('0.13');
  const [freeThreshold, setFreeThreshold] = useState('5000');
  const [currency, setCurrency] = useState('NPR');
  const [saving, setSaving] = useState(false);
  const [rawMethods, setRawMethods] = useState<Record<string, any>>({});

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const data: any = await api.getSiteSettings();
      const pm = typeof data.payment_methods === 'object' && data.payment_methods !== null ? data.payment_methods : {};
      setRawMethods(pm);
      const read = (key: string) => (pm[key] === undefined ? true : Boolean(pm[key]));
      const ewallet = pm.ewallet;
      setToggles({
        cod: read('cod'),
        khalti: pm.khalti === undefined ? (ewallet === undefined ? true : Boolean(ewallet)) : Boolean(pm.khalti),
        esewa: pm.esewa === undefined ? (ewallet === undefined ? true : Boolean(ewallet)) : Boolean(pm.esewa),
        bank: read('bank'),
      });
      setCredentials(data.payment_credentials ?? {});
      setTaxRate(String(data.tax_rate ?? '0.13'));
      setFreeThreshold(String(data.free_shipping_threshold ?? ''));
      setCurrency(String(data.currency ?? 'NPR'));
    } catch (e: any) {
      setError(e?.message ?? 'Could not load settings.');
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const save = async () => {
    const rate = Number(taxRate);
    if (!Number.isFinite(rate) || rate < 0 || rate > 1) { toast('Tax rate must be between 0 and 1 (e.g. 0.13).', 'error'); return; }
    setSaving(true);
    try {
      await api.updateSiteSettings({
        payment_methods: { ...rawMethods, ...toggles },
        tax_rate: rate,
        free_shipping_threshold: freeThreshold === '' ? null : Number(freeThreshold),
        currency,
      });
      toast('Settings saved.', 'success');
      await load();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not save settings.', 'error');
    } finally { setSaving(false); }
  };

  if (loading) return <Card><SkeletonRows rows={4} /></Card>;
  if (error) return <Card><ErrorState message={error} onRetry={() => void load()} /></Card>;

  const credRows: [string, boolean | undefined, string][] = [
    ['Khalti secret key', credentials.khalti_configured, 'KHALTI_SECRET_KEY'],
    ['eSewa ePay gateway credentials', credentials.esewa_configured, 'ESEWA_SECRET_KEY / ESEWA_PRODUCT_CODE'],
    ['eSewa QR fallback image', credentials.esewa_qr_configured, 'ESEWA_QR_ENABLED / ESEWA_QR_IMAGE_URL'],
    ['Bank account details', credentials.bank_configured, 'BANK_ACCOUNT_NUMBER'],
    ['SMTP email host', credentials.email_configured, 'EMAIL_HOST'],
  ];

  return (
    <div className="space-y-4">
      <Card className="p-5">
        <h2 className="mb-1 font-display text-base font-bold">Payment methods</h2>
        <p className="mb-4 text-sm text-neutral-500">Controls which methods customers see at checkout. A method also needs its provider configured (below) — unconfigured wallets are disabled on the storefront with an explanatory note. Credentials are managed via environment variables and are never shown here.</p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {([
            ['cod', 'Cash on Delivery', 'Always available; no provider needed.'],
            ['khalti', 'Khalti', 'Requires KHALTI_SECRET_KEY.'],
            ['esewa', 'eSewa', 'Uses signed ePay gateway with ESEWA_SECRET_KEY + ESEWA_PRODUCT_CODE; otherwise displays the store eSewa QR for manual Finance verification.'],
            ['bank', 'Bank Transfer', 'Requires published BANK_* account details.'],
          ] as [string, string, string][]).map(([key, label, hint]) => (
            <div key={key} className="rounded-xl border border-line p-4">
              <Toggle label={`${label} — ${toggles[key] ? 'enabled' : 'disabled'}`} checked={Boolean(toggles[key])}
                onChange={(v) => setToggles((t) => ({ ...t, [key]: v }))} />
              <p className="mt-2 text-xs text-neutral-400">{hint}</p>
            </div>
          ))}
        </div>
        <h3 className="mb-3 mt-6 text-sm font-semibold">Provider configuration (status only)</h3>
        <ul className="space-y-2">
          {credRows.map(([label, ok, env]) => (
            <li key={label} className="flex items-center justify-between rounded-lg bg-surface px-3.5 py-2.5 text-sm">
              <span>{label} <span className="ml-1 font-mono text-xs text-neutral-400">{env}</span></span>
              {ok ? <Badge tone="green">Configured</Badge> : <Badge tone="amber">Not set</Badge>}
            </li>
          ))}
        </ul>
      </Card>

      <Card className="p-5">
        <h2 className="mb-4 font-display text-base font-bold">Tax, currency & delivery</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Field label="Currency" hint="Display currency code (NPR)."><input className={inputCls} value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} /></Field>
          <Field label="VAT / tax rate" hint="Decimal fraction, e.g. 0.13 = 13%. Applied server-side at quote/order time."><input type="number" step="any" min="0" max="1" className={inputCls} value={taxRate} onChange={(e) => setTaxRate(e.target.value)} /></Field>
          <Field label="Free delivery above (NPR)" hint="Cart progress bar threshold; actual fees come from shipping zones."><input type="number" step="any" min="0" className={inputCls} value={freeThreshold} onChange={(e) => setFreeThreshold(e.target.value)} /></Field>
        </div>
        <div className="mt-5 flex justify-end">
          <Btn onClick={() => void save()} disabled={saving}>{saving ? 'Saving…' : 'Save settings'}</Btn>
        </div>
      </Card>
    </div>
  );
}

const zoneFields: FieldDef[] = [
  { name: 'name', label: 'Zone name', required: true, hint: 'Matched against the delivery city at checkout.' },
  { name: 'description', label: 'Description' },
  { name: 'base_fee', label: 'Base fee (NPR)', type: 'number', required: true },
  { name: 'per_kg_fee', label: 'Per-kg fee (NPR)', type: 'number', required: true },
  { name: 'free_above', label: 'Free above (NPR)', type: 'number', hint: 'Leave empty to never waive the fee.' },
];

const zoneColumns: ColumnDef[] = [
  { key: 'name', label: 'Zone', render: (r) => <span className="font-medium">{r.name}</span> },
  { key: 'description', label: 'Description' },
  { key: 'base_fee', label: 'Base fee', render: (r) => `NPR ${r.base_fee}` },
  { key: 'per_kg_fee', label: 'Per kg', render: (r) => `NPR ${r.per_kg_fee}` },
  { key: 'free_above', label: 'Free above', render: (r) => r.free_above != null ? `NPR ${r.free_above}` : '—' },
];

const templateFields: FieldDef[] = [
  { name: 'key', label: 'Key', required: true, placeholder: 'e.g. order_confirmed' },
  { name: 'name', label: 'Name', required: true },
  { name: 'channel', label: 'Channel', type: 'select', options: [
    { value: 'email', label: 'Email' }, { value: 'sms', label: 'SMS' }, { value: 'in_app', label: 'In-app' },
  ] },
  { name: 'subject', label: 'Subject' },
  { name: 'body', label: 'Body', type: 'textarea', span2: true },
  { name: 'is_active', label: 'Active', type: 'bool' },
];

const templateColumns: ColumnDef[] = [
  { key: 'name', label: 'Template', render: (r) => <span className="font-medium">{r.name}</span> },
  { key: 'key', label: 'Key', render: (r) => <span className="font-mono text-xs">{r.key}</span> },
  { key: 'channel', label: 'Channel', render: (r) => <Badge tone="blue">{r.channel}</Badge> },
  { key: 'is_active', label: 'Status', render: (r) => r.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge> },
];

function StaffTab() {
  const list = useResourceList('staff', {}, 20);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: '', email: '', phone: '', role: 'support', password: '', is_active: true });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const onCreate = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      await api.create('staff', {
        first_name: form.name.trim().split(' ')[0] ?? '',
        last_name: form.name.trim().split(' ').slice(1).join(' '),
        email: form.email.trim(), phone: form.phone.trim(),
        role: form.role, password: form.password, is_active: form.is_active,
      });
      toast('Staff account created.', 'success');
      setOpen(false);
      setForm({ name: '', email: '', phone: '', role: 'support', password: '', is_active: true });
      await list.reload();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : 'Could not create this staff account.');
    } finally { setSaving(false); }
  };

  const onDeactivate = async (row: any) => {
    const ok = await confirmAction('Deactivate staff account?', `${row.name} will no longer be able to sign in. Their existing sessions stop working.`);
    if (!ok) return;
    try {
      await api.remove('staff', row.id);
      toast('Staff account deactivated.', 'success');
      await list.reload();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'Could not deactivate this account.', 'error');
    }
  };

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search staff…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search staff" />
        </div>
        <span className="text-sm text-neutral-400">{list.count} staff accounts</span>
        <Btn className="ml-auto" onClick={() => setOpen(true)}><span className="material-symbols-outlined text-[18px]">add</span> New staff account</Btn>
      </div>
      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="badge" title="No staff accounts" text="Staff accounts you create will appear here." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">Name</th>
                  <th className="px-4 py-3 font-semibold">Email</th>
                  <th className="px-4 py-3 font-semibold">Role</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((row: any) => (
                  <tr key={row.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                    <td className="px-4 py-3 font-medium">{row.name}</td>
                    <td className="px-4 py-3">{row.email}</td>
                    <td className="px-4 py-3"><Badge tone="blue">{roleLabel(row.role)}</Badge></td>
                    <td className="px-4 py-3">{row.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
                    <td className="px-4 py-3 text-right">
                      {row.is_active ? (
                        <Btn variant="ghost" danger={false} className="!px-2.5 !py-1.5 text-xs text-red-600" onClick={() => void onDeactivate(row)}>Deactivate</Btn>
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

      <Modal open={open} onClose={() => setOpen(false)} title="New staff account">
        <form onSubmit={onCreate} noValidate>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Full name *"><input className={inputCls} required value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} /></Field>
            <Field label="Email *"><input type="email" className={inputCls} required value={form.email} onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))} placeholder="name@smarthardware.com.np" /></Field>
            <Field label="Phone"><input className={inputCls} value={form.phone} onChange={(e) => setForm((f) => ({ ...f, phone: e.target.value }))} /></Field>
            <Field label="Role *">
              <select className={inputCls} value={form.role} onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}>
                {STAFF_ROLES.filter((r) => r !== 'owner').map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
              </select>
            </Field>
            <div className="sm:col-span-2">
              <Field label="Temporary password *" hint="Share it securely — the user should change it after first sign-in.">
                <input type="text" className={inputCls} required value={form.password} onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))} />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm sm:col-span-2">
              <input type="checkbox" checked={form.is_active} onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} /> Active immediately
            </label>
          </div>
          {formError ? (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700" role="alert">
              <span className="material-symbols-outlined text-[18px]">error</span><span>{formError}</span>
            </div>
          ) : null}
          <div className="mt-5 flex justify-end gap-2">
            <Btn variant="secondary" type="button" onClick={() => setOpen(false)}>Cancel</Btn>
            <Btn type="submit" disabled={saving}>{saving ? 'Creating…' : 'Create staff account'}</Btn>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function AuditTab() {
  const list = useResourceList('audit-logs', {}, 20);
  return (
    <div>
      <div className="mb-4 flex max-w-md items-center gap-2">
        <div className="relative flex-1">
          <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
          <input className={`${inputCls} pl-10`} placeholder="Search action, model, email…" value={list.search}
            onChange={(e) => { list.setSearch(e.target.value); list.setPage(1); }} aria-label="Search audit logs" />
        </div>
        <span className="text-sm text-neutral-400">{list.count} entries</span>
      </div>
      <Card>
        {list.loading ? <SkeletonRows /> : list.error ? (
          <ErrorState message={list.error} onRetry={() => void list.reload()} />
        ) : list.items.length === 0 ? (
          <EmptyState icon="fact_check" title="No audit entries" text="CRM mutations by staff are recorded here (field names only — never values or secrets)." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                  <th className="px-4 py-3 font-semibold">When</th>
                  <th className="px-4 py-3 font-semibold">Actor</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                  <th className="px-4 py-3 font-semibold">Object</th>
                  <th className="px-4 py-3 font-semibold">Changed fields</th>
                  <th className="px-4 py-3 font-semibold">IP</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((row: any) => {
                  const changes = row.changes && typeof row.changes === 'object' ? row.changes : {};
                  const changeKeys = Object.keys(changes);
                  return (
                    <tr key={row.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                      <td className="px-4 py-3 whitespace-nowrap">{formatDateTime(row.created_at)}</td>
                      <td className="px-4 py-3">{row.user_email ?? row.user_name ?? 'System'}</td>
                      <td className="px-4 py-3"><Badge tone="blue">{String(row.action).replace(/_/g, ' ')}</Badge></td>
                      <td className="px-4 py-3">{row.model_name}{row.object_id ? <span className="text-neutral-400"> #{row.object_id}</span> : null}</td>
                      <td className="px-4 py-3 text-xs text-neutral-500">{changeKeys.length ? changeKeys.join(', ') : '—'}</td>
                      <td className="px-4 py-3 text-xs text-neutral-400">{row.ip_address ?? '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <div className="mt-4 flex items-center justify-between">
        <span className="text-sm text-neutral-400">Page {list.page} of {list.totalPages}</span>
        <Pagination page={list.page} totalPages={list.totalPages} onChange={(p) => { list.setPage(p); void list.reload(p); }} />
      </div>
    </div>
  );
}

export default function SettingsPage() {
  const [tab, setTab] = useState<TabKey>('payments');
  const tabs: [TabKey, string, string][] = [
    ['payments', 'Payments & tax', 'payments'],
    ['zones', 'Shipping zones', 'local_shipping'],
    ['templates', 'Notification templates', 'notifications'],
    ['staff', 'Staff & roles', 'badge'],
    ['audit', 'Audit log', 'fact_check'],
  ];
  return (
    <div>
      <PageHeader title="Settings" subtitle="Payment toggles, tax, shipping zones, templates, staff accounts and the audit trail. Owner / Store Admin only." />
      <div className="mb-5 flex flex-wrap gap-2">
        {tabs.map(([key, label, icon]) => (
          <button key={key} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium transition ${tab === key ? 'bg-brand text-white' : 'border border-line bg-white text-neutral-600 hover:border-brand'}`}>
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">{icon}</span>{label}
          </button>
        ))}
      </div>
      {tab === 'payments' ? <PaymentsSettingsTab /> : tab === 'zones' ? (
        <ResourcePage
          title="Shipping zones"
          subtitle="Delivery fees are computed server-side from these zones (base + per-kg) at quote and order time."
          endpoint="shipping-zones"
          icon="local_shipping"
          fields={zoneFields}
          columns={zoneColumns}
          transform={(v) => ({
            ...v,
            base_fee: v.base_fee === '' || v.base_fee === null ? null : Number(v.base_fee),
            per_kg_fee: v.per_kg_fee === '' || v.per_kg_fee === null ? null : Number(v.per_kg_fee),
            free_above: v.free_above === '' || v.free_above === null ? null : Number(v.free_above),
          })}
        />
      ) : tab === 'templates' ? (
        <ResourcePage title="Notification templates" endpoint="notification-templates" icon="notifications" fields={templateFields} columns={templateColumns} defaults={{ channel: 'email', is_active: true }} />
      ) : tab === 'staff' ? <StaffTab /> : <AuditTab />}
    </div>
  );
}
