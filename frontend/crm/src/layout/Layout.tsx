import { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth, hasRole, displayRoleLabel } from '../auth';
import api, { apiFetch, extractResults, formatDateTime } from '../lib/api';

interface NavItem { to: string; label: string; icon: string; roles: string[] }

const ALL_STAFF = ['owner', 'store_admin', 'store_manager', 'product_manager', 'inventory_manager', 'sales_manager', 'support', 'accountant'];
const NAV: NavItem[] = [
  { to: '/dashboard', label: 'Dashboard', icon: 'dashboard', roles: ['owner', 'store_admin', 'store_manager', 'sales_manager', 'accountant'] },
  { to: '/products', label: 'Products', icon: 'inventory_2', roles: ALL_STAFF },
  { to: '/card-designer', label: 'Card Designer', icon: 'design_services', roles: ['owner', 'store_admin', 'store_manager', 'product_manager'] },
  { to: '/catalog', label: 'Categories & Brands', icon: 'category', roles: ALL_STAFF },
  { to: '/inventory', label: 'Inventory', icon: 'warehouse', roles: ['owner', 'store_admin', 'store_manager', 'inventory_manager', 'product_manager', 'accountant'] },
  { to: '/purchasing', label: 'Suppliers & Purchasing', icon: 'local_shipping', roles: ['owner', 'store_admin', 'store_manager', 'inventory_manager', 'accountant'] },
  { to: '/orders', label: 'Orders & Returns', icon: 'receipt_long', roles: ['owner', 'store_admin', 'store_manager', 'sales_manager', 'support'] },
  { to: '/customers', label: 'Customers', icon: 'group', roles: ['owner', 'store_admin', 'store_manager', 'sales_manager', 'support'] },
  { to: '/marketing', label: 'Marketing', icon: 'campaign', roles: ALL_STAFF },
  { to: '/finance', label: 'Finance & Payments', icon: 'account_balance_wallet', roles: ['owner', 'store_admin', 'store_manager', 'accountant'] },
  { to: '/website', label: 'Website CMS', icon: 'web', roles: ['owner', 'store_admin', 'store_manager', 'product_manager', 'sales_manager'] },
  { to: '/settings', label: 'Settings', icon: 'settings', roles: ['owner', 'store_admin'] },
];

function initials(name?: string, email?: string): string {
  const src = (name ?? '').trim() || (email ?? 'S');
  return src.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
}

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [unread, setUnread] = useState(0);
  const notifRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  const loadNotifications = useCallback(async () => {
    try {
      const data = await api.notifications({ page_size: 8 });
      const items = extractResults(data);
      setNotifications(items);
      setUnread(items.filter((n: any) => !n.is_read).length);
    } catch { /* bell is best-effort */ }
  }, []);

  useEffect(() => { void loadNotifications(); }, [loadNotifications, location.pathname]);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) setNotifOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  // Escape closes the mobile navigation drawer and returns focus to the trigger.
  useEffect(() => {
    if (!sidebarOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setSidebarOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [sidebarOpen]);

  const onSearch = (e: FormEvent) => {
    e.preventDefault();
    const q = search.trim();
    navigate(q ? `/products?q=${encodeURIComponent(q)}` : '/products');
    setSidebarOpen(false);
  };

  const markRead = async (n: any) => {
    if (n.is_read) return;
    try {
      await apiFetch(`/notifications/${n.id}/read/`, { method: 'POST', body: {} });
      setNotifications((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
      setUnread((c) => Math.max(0, c - 1));
    } catch { /* ignore */ }
  };

  const visibleNav = NAV.filter((item) => hasRole(user, item.roles));
  const activeItem = NAV.find((i) => location.pathname.startsWith(i.to));

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 px-5 pb-5 pt-6">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand font-display text-sm font-extrabold text-white">SH</div>
        <div className="min-w-0">
          <p className="truncate font-display text-[15px] font-bold leading-tight text-white">Smart Hardware</p>
          <p className="text-xs text-neutral-400">CRM workspace</p>
        </div>
      </div>
      <nav className="flex-1 space-y-1 overflow-y-auto px-3" aria-label="CRM">
        {visibleNav.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            onClick={() => setSidebarOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                isActive ? 'bg-brand text-white shadow-sm' : 'text-neutral-300 hover:bg-white/10 hover:text-white'
              }`}
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">{item.icon}</span>
            {item.label}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-white/10 px-4 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white/15 text-xs font-bold text-white">
            {initials(user?.name, user?.email)}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-white">{user?.name || user?.email}</p>
            <p className="truncate text-xs text-neutral-400">{displayRoleLabel(user)}</p>
          </div>
          <a href="../" target="_blank" rel="noopener" className="rounded-lg p-1.5 text-neutral-400 hover:bg-white/10 hover:text-white" aria-label="Open storefront" title="Open storefront">
            <span className="material-symbols-outlined text-[20px]">storefront</span>
          </a>
          <button type="button" onClick={() => void logout().then(() => navigate('/login'))}
            className="rounded-lg p-1.5 text-neutral-400 hover:bg-white/10 hover:text-white" aria-label="Sign out" title="Sign out">
            <span className="material-symbols-outlined text-[20px]">logout</span>
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-surface lg:flex">
      <a href="#main-content" className="skip-link">Skip to main content</a>
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 bg-charcoal lg:block">{sidebarContent}</aside>

      {/* Mobile sidebar */}
      {sidebarOpen ? (
        <div className="fixed inset-0 z-[90] lg:hidden">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-black/50" onClick={() => setSidebarOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-charcoal shadow-2xl">{sidebarContent}</aside>
        </div>
      ) : null}

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-40 flex items-center gap-3 border-b border-line bg-white/95 px-4 py-3 backdrop-blur sm:px-6">
          <button ref={menuButtonRef} type="button" className="rounded-lg p-1.5 hover:bg-neutral-100 lg:hidden" onClick={() => setSidebarOpen(true)} aria-label="Open menu">
            <span className="material-symbols-outlined">menu</span>
          </button>
          <p className="hidden font-display text-base font-bold text-ink sm:block">{activeItem?.label ?? 'CRM'}</p>
          <form onSubmit={onSearch} className="relative mx-auto w-full max-w-md flex-1" role="search">
            <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[20px] text-neutral-400">search</span>
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full rounded-full border border-line bg-surface py-2 pl-10 pr-4 text-sm focus:border-brand focus:bg-white focus:outline-none focus:ring-2 focus:ring-orange-100"
              placeholder="Search products…"
              aria-label="Global search"
            />
          </form>

          <div className="relative" ref={notifRef}>
            <button type="button" className="relative rounded-full p-2 text-neutral-600 hover:bg-neutral-100" onClick={() => setNotifOpen((o) => !o)} aria-label={`Notifications${unread ? ` (${unread} unread)` : ''}`} aria-expanded={notifOpen}>
              <span className="material-symbols-outlined">notifications</span>
              {unread > 0 ? (
                <span className="absolute -right-0.5 -top-0.5 flex h-5 min-w-5 items-center justify-center rounded-full bg-brand px-1 text-[11px] font-bold text-white">{unread > 99 ? '99+' : unread}</span>
              ) : null}
            </button>
            {notifOpen ? (
              <div className="absolute right-0 top-full z-50 mt-2 w-[min(90vw,360px)] overflow-hidden rounded-2xl border border-line bg-white shadow-xl" role="region" aria-label="Notifications">
                <div className="flex items-center justify-between border-b border-line px-4 py-3">
                  <p className="font-display text-sm font-bold">Notifications</p>
                  <button type="button" className="text-xs font-medium text-brand hover:underline" onClick={() => void loadNotifications()}>Refresh</button>
                </div>
                {notifications.length === 0 ? (
                  <p className="px-4 py-8 text-center text-sm text-neutral-400">No notifications yet.</p>
                ) : (
                  <ul className="max-h-80 divide-y divide-line/70 overflow-y-auto">
                    {notifications.map((n) => (
                      <li key={n.id}>
                        <button type="button" className="flex w-full gap-3 px-4 py-3 text-left hover:bg-orange-50/60" onClick={() => void markRead(n)}>
                          <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.is_read ? 'bg-neutral-200' : 'bg-brand'}`} aria-hidden="true" />
                          <span className="min-w-0">
                            <span className="block truncate text-sm font-medium text-ink">{n.title || n.type || 'Notification'}</span>
                            {n.message ? <span className="block truncate text-xs text-neutral-500">{n.message}</span> : null}
                            <span className="block text-[11px] text-neutral-400">{formatDateTime(n.created_at)}</span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ) : null}
          </div>

          <div className="hidden items-center gap-2.5 sm:flex">
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-orange-100 text-xs font-bold text-brand-dark">
              {initials(user?.name, user?.email)}
            </div>
            <div className="hidden leading-tight xl:block">
              <p className="max-w-[140px] truncate text-sm font-medium text-ink">{user?.name || user?.email}</p>
              <p className="text-xs text-neutral-400">{displayRoleLabel(user)}</p>
            </div>
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-[1400px] px-4 py-6 outline-none sm:px-6">
          <Suspense
            fallback={(
              <div className="flex min-h-[50vh] items-center justify-center" role="status" aria-live="polite">
                <span className="h-8 w-8 animate-spin rounded-full border-2 border-line border-t-brand" aria-hidden="true" />
                <span className="sr-only">Loading…</span>
              </div>
            )}
          >
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}

export function PageWrap({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
