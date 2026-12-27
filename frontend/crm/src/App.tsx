import { Suspense, lazy } from 'react';
import { HashRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, ProtectedRoute } from './auth';
import { ToastHost } from './components/ui';

// Route-level code splitting: each CRM module (and Recharts inside Dashboard /
// Finance) loads on demand so the initial login/dashboard payload stays small.
const Layout = lazy(() => import('./layout/Layout'));
const LoginPage = lazy(() => import('./pages/Login'));
const DashboardPage = lazy(() => import('./pages/Dashboard'));
const ProductsPage = lazy(() => import('./pages/Products'));
const CardDesignerPage = lazy(() => import('./pages/CardDesigner'));
const CatalogPage = lazy(() => import('./pages/Catalog'));
const InventoryPage = lazy(() => import('./pages/Inventory'));
const PurchasingPage = lazy(() => import('./pages/Purchasing'));
const OrdersPage = lazy(() => import('./pages/Orders'));
const CustomersPage = lazy(() => import('./pages/Customers'));
const MarketingPage = lazy(() => import('./pages/Marketing'));
const FinancePage = lazy(() => import('./pages/Finance'));
const CmsPage = lazy(() => import('./pages/Cms'));
const SettingsPage = lazy(() => import('./pages/Settings'));

function RouteFallback() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center" role="status" aria-live="polite">
      <span className="h-8 w-8 animate-spin rounded-full border-2 border-line border-t-brand" aria-hidden="true" />
      <span className="sr-only">Loading…</span>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <HashRouter>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={(
                <ProtectedRoute>
                  <Layout />
                </ProtectedRoute>
              )}
            >
              <Route index element={<Navigate to="/dashboard" replace />} />
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="products" element={<ProductsPage />} />
              <Route path="card-designer" element={<CardDesignerPage />} />
              <Route path="catalog" element={<CatalogPage />} />
              <Route path="inventory" element={<InventoryPage />} />
              <Route path="purchasing" element={<PurchasingPage />} />
              <Route path="orders" element={<OrdersPage />} />
              <Route path="customers" element={<CustomersPage />} />
              <Route path="marketing" element={<MarketingPage />} />
              <Route path="finance" element={<FinancePage />} />
              <Route path="website" element={<CmsPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Route>
          </Routes>
        </Suspense>
      </HashRouter>
      <ToastHost />
    </AuthProvider>
  );
}
