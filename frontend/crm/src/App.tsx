import { HashRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, ProtectedRoute } from './auth';
import { ToastHost } from './components/ui';
import Layout from './layout/Layout';
import LoginPage from './pages/Login';
import DashboardPage from './pages/Dashboard';
import ProductsPage from './pages/Products';
import CardDesignerPage from './pages/CardDesigner';
import CatalogPage from './pages/Catalog';
import InventoryPage from './pages/Inventory';
import PurchasingPage from './pages/Purchasing';
import OrdersPage from './pages/Orders';
import CustomersPage from './pages/Customers';
import MarketingPage from './pages/Marketing';
import FinancePage from './pages/Finance';
import CmsPage from './pages/Cms';
import SettingsPage from './pages/Settings';

export default function App() {
  return (
    <AuthProvider>
      <HashRouter>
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
      </HashRouter>
      <ToastHost />
    </AuthProvider>
  );
}
