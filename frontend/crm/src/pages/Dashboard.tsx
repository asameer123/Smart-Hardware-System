import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import api, { formatCurrency, formatDate } from '../lib/api';
import { Badge, Card, ErrorState, PageHeader, SkeletonRows, StatusBadge } from '../components/ui';

interface Kpi { label: string; value: string; icon: string; hint?: string }

function KpiCard({ label, value, icon, hint }: Kpi) {
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-400">{label}</p>
          <p className="mt-1.5 font-display text-[26px] font-extrabold leading-none text-ink" data-testid={`kpi-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}>{value}</p>
          {hint ? <p className="mt-2 text-xs text-neutral-400">{hint}</p> : null}
        </div>
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-50 text-brand">
          <span className="material-symbols-outlined text-[22px]" aria-hidden="true">{icon}</span>
        </span>
      </div>
    </Card>
  );
}

type RangeKey = 'trend' | '7d' | '30d' | '12m';

export default function DashboardPage() {
  const [data, setData] = useState<any>(null);
  const [series, setSeries] = useState<any[]>([]);
  const [range, setRange] = useState<RangeKey>('trend');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const dash = await api.dashboard();
      setData(dash);
      setSeries(Array.isArray(dash.sales_trend) ? dash.sales_trend.map((r: any) => ({ label: r.period, revenue: Number(r.revenue ?? 0), orders: Number(r.orders ?? 0) })) : []);
    } catch (e: any) {
      setError(e?.message ?? 'Could not load the dashboard.');
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const loadRange = async (key: RangeKey) => {
    setRange(key);
    if (key === 'trend') {
      if (data) setSeries(Array.isArray(data.sales_trend) ? data.sales_trend.map((r: any) => ({ label: r.period, revenue: Number(r.revenue ?? 0), orders: Number(r.orders ?? 0) })) : []);
      return;
    }
    const today = new Date();
    const from = new Date(today);
    let interval = 'daily';
    if (key === '7d') from.setDate(today.getDate() - 7);
    if (key === '30d') from.setDate(today.getDate() - 30);
    if (key === '12m') { from.setMonth(today.getMonth() - 12); interval = 'monthly'; }
    try {
      const res = await api.salesAnalytics({ from: from.toISOString().slice(0, 10), to: today.toISOString().slice(0, 10), interval });
      const rows = Array.isArray(res?.results) ? res.results : [];
      setSeries(rows.map((r: any) => ({ label: r.date, revenue: Number(r.revenue ?? 0), orders: Number(r.orders ?? 0) })));
    } catch { /* keep previous series */ }
  };

  if (loading && !data) {
    return (
      <div>
        <PageHeader title="Dashboard" subtitle="Live store performance from the CRM analytics API." />
        <Card><SkeletonRows rows={6} /></Card>
      </div>
    );
  }
  if (error || !data) {
    return (
      <div>
        <PageHeader title="Dashboard" subtitle="Live store performance from the CRM analytics API." />
        <Card><ErrorState message={error ?? 'Could not load the dashboard.'} onRetry={() => void load()} /></Card>
      </div>
    );
  }

  const s = data.summary ?? {};
  const alerts: any[] = Array.isArray(data.alerts) ? data.alerts : [];
  const recent: any[] = Array.isArray(data.recent_orders) ? data.recent_orders : [];
  const best: any[] = Array.isArray(data.best_sellers) ? data.best_sellers : [];
  const lowStock: any[] = Array.isArray(data.low_stock) ? data.low_stock : [];

  const kpis: Kpi[] = [
    { label: 'Total sales', value: formatCurrency(s.total_sales), icon: 'payments', hint: 'Billable orders, all time' },
    { label: 'Net profit', value: formatCurrency(s.net_profit), icon: 'trending_up', hint: 'After discounts and COGS' },
    { label: 'Orders', value: String(s.order_count ?? 0), icon: 'receipt_long', hint: `${s.pending_orders ?? 0} pending confirmation` },
    { label: 'Avg. order value', value: formatCurrency(s.average_order_value), icon: 'shopping_bag' },
    { label: 'Customers', value: String(s.total_customers ?? 0), icon: 'group', hint: `${s.new_customers_30d ?? 0} new in 30 days` },
    { label: 'Stock alerts', value: String((s.low_stock_count ?? 0) + (s.out_of_stock_count ?? 0)), icon: 'warning', hint: `${s.out_of_stock_count ?? 0} out of stock` },
  ];

  const rangeBtn = (key: RangeKey, label: string) => (
    <button
      key={key}
      type="button"
      onClick={() => void loadRange(key)}
      className={`rounded-full px-3 py-1.5 text-xs font-medium transition ${range === key ? 'bg-brand text-white' : 'bg-neutral-100 text-neutral-600 hover:bg-neutral-200'}`}
      aria-pressed={range === key}
    >
      {label}
    </button>
  );

  return (
    <div>
      <PageHeader title="Dashboard" subtitle="Live store performance from the CRM analytics API." actions={
        <button type="button" onClick={() => void load()} className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-white px-3.5 py-2 text-sm font-medium hover:border-brand">
          <span className="material-symbols-outlined text-[18px]">refresh</span> Refresh
        </button>
      } />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {kpis.map((k) => <KpiCard key={k.label} {...k} />)}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="p-5 xl:col-span-2">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-display text-base font-bold">Revenue trend</h2>
              <p className="text-xs text-neutral-400">Billable order revenue (NPR)</p>
            </div>
            <div className="flex gap-1.5">
              {rangeBtn('trend', '6 months')}
              {rangeBtn('7d', '7 days')}
              {rangeBtn('30d', '30 days')}
              {rangeBtn('12m', '12 months')}
            </div>
          </div>
          {series.length === 0 ? (
            <p className="py-14 text-center text-sm text-neutral-400">No sales in this range yet.</p>
          ) : (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
              <div className="h-64 min-w-0 lg:col-span-3">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={series} margin={{ top: 5, right: 5, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eceff2" vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#8a929c' }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 11, fill: '#8a929c' }} axisLine={false} tickLine={false} width={64} tickFormatter={(v: any) => `Rs ${Number(v).toLocaleString('en-IN')}`} />
                    <Tooltip itemStyle={{ color: '#A63E00' }} formatter={(v: any, name: any) => [name === 'revenue' ? formatCurrency(v) : v, name === 'revenue' ? 'Revenue' : 'Orders']} />
                    <Area type="monotone" dataKey="revenue" isAnimationActive={false} stroke="#F26A1B" strokeWidth={2.5} fill="#F26A1B" fillOpacity={0.12} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              <div className="h-64 min-w-0 lg:col-span-2">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={series} margin={{ top: 5, right: 5, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eceff2" vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#8a929c' }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 11, fill: '#8a929c' }} axisLine={false} tickLine={false} width={36} />
                    <Tooltip itemStyle={{ color: '#A63E00' }} formatter={(v: any) => [v, 'Orders']} />
                    <Bar dataKey="orders" isAnimationActive={false} fill="#23272b" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </Card>

        <Card className="p-5">
          <h2 className="font-display text-base font-bold">Needs attention</h2>
          <p className="text-xs text-neutral-400">Alerts generated from live store data</p>
          {alerts.length === 0 ? (
            <p className="py-8 text-center text-sm text-neutral-400">All clear — no alerts right now.</p>
          ) : (
            <ul className="mt-4 space-y-3">
              {alerts.map((a: any, i: number) => (
                <li key={i} className="flex flex-wrap gap-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-3 text-sm text-amber-900">
                  <span className="material-symbols-outlined shrink-0 text-[20px] text-amber-500" aria-hidden="true">
                    {a.type === 'low_stock' || a.type === 'out_of_stock' ? 'inventory_2' : a.type === 'pending_returns' ? 'undo' : 'pending_actions'}
                  </span>
                  <span className="min-w-0 flex-1 break-words">{a.message}</span>
                  {a.product_id ? <Link className="shrink-0 font-medium text-brand hover:underline" to="/inventory">Stock</Link> : null}
                </li>
              ))}
            </ul>
          )}
          {lowStock.length ? (
            <div className="mt-4 border-t border-line pt-4">
              <h3 className="text-sm font-semibold">Low stock</h3>
              <ul className="mt-2 space-y-1.5 text-sm text-neutral-600">
                {lowStock.map((p: any) => (
                  <li key={p.product_id} className="flex items-center justify-between">
                    <span className="min-w-0 truncate">{p.name} <span className="text-xs text-neutral-400">({p.sku})</span></span>
                    <Badge tone="amber">{p.stock_quantity} left</Badge>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </Card>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between px-5 py-4">
            <h2 className="font-display text-base font-bold">Recent orders</h2>
            <Link to="/orders" className="text-sm font-medium text-brand hover:underline">View all</Link>
          </div>
          {recent.length === 0 ? <p className="px-5 pb-6 text-sm text-neutral-400">No orders yet.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-left text-sm">
                <thead>
                  <tr className="border-y border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                    <th className="px-5 py-2.5 font-semibold">Order</th><th className="px-4 py-2.5 font-semibold">Customer</th>
                    <th className="px-4 py-2.5 font-semibold">Status</th><th className="px-4 py-2.5 font-semibold">Payment</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.map((o: any) => (
                    <tr key={o.id} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                      <td className="px-5 py-3">
                        <Link className="font-medium text-brand hover:underline" to={`/orders?order=${o.id}`}>#{o.order_number}</Link>
                        <span className="block text-xs text-neutral-400">{formatDate(o.created_at)}</span>
                      </td>
                      <td className="max-w-[180px] truncate px-4 py-3">{o.customer_name}<span className="block truncate text-xs text-neutral-400">{o.customer_email}</span></td>
                      <td className="px-4 py-3"><StatusBadge value={o.status} /></td>
                      <td className="px-4 py-3"><StatusBadge value={o.payment_status} /></td>
                      <td className="px-4 py-3 text-right font-medium">{formatCurrency(o.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="overflow-hidden">
          <div className="flex items-center justify-between px-5 py-4">
            <h2 className="font-display text-base font-bold">Best sellers</h2>
            <Link to="/products" className="text-sm font-medium text-brand hover:underline">Manage products</Link>
          </div>
          {best.length === 0 ? <p className="px-5 pb-6 text-sm text-neutral-400">No sales data yet.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[460px] text-left text-sm">
                <thead>
                  <tr className="border-y border-line bg-neutral-50 text-xs uppercase tracking-wide text-neutral-500">
                    <th className="px-5 py-2.5 font-semibold">Product</th><th className="px-4 py-2.5 font-semibold">Units sold</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {best.map((p: any, i: number) => (
                    <tr key={p.id ?? p.product_id ?? i} className="border-b border-line/70 last:border-0 hover:bg-orange-50/40">
                      <td className="px-5 py-3">
                        <span className="font-medium">{p.name}</span>
                        {p.sku ? <span className="block text-xs text-neutral-400">{p.sku}</span> : null}
                      </td>
                      <td className="px-4 py-3">{p.units_sold ?? p.quantity_sold ?? p.total_quantity ?? '—'}</td>
                      <td className="px-4 py-3 text-right font-medium">{formatCurrency(p.revenue ?? p.total_revenue)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
