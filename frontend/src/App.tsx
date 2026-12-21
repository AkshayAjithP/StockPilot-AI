import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/auth/ProtectedRoute";
import { DashboardLayout } from "./components/layout/DashboardLayout";
import { NAV_ITEMS } from "./config/navigation";
import { AuthProvider } from "./context/AuthContext";
import { AccountSettingsPage } from "./pages/AccountSettingsPage";
import { CategoryManagementPage } from "./pages/CategoryManagementPage";
import { CompanyManagementPage } from "./pages/CompanyManagementPage";
import { CustomerManagementPage } from "./pages/CustomerManagementPage";
import { DashboardOverviewPage } from "./pages/DashboardOverviewPage";
import { InventoryManagementPage } from "./pages/InventoryManagementPage";
import { LoginPage } from "./pages/LoginPage";
import { ModulePlaceholderPage } from "./pages/ModulePlaceholderPage";
import { ProductManagementPage } from "./pages/ProductManagementPage";
import { PurchaseOrderManagementPage } from "./pages/PurchaseOrderManagementPage";
import { ReportsPage } from "./pages/ReportsPage";
import { SalesOrderManagementPage } from "./pages/SalesOrderManagementPage";
import { StockTransferManagementPage } from "./pages/StockTransferManagementPage";
import { SupplierManagementPage } from "./pages/SupplierManagementPage";
import { UserManagementPage } from "./pages/UserManagementPage";
import { WarehouseManagementPage } from "./pages/WarehouseManagementPage";

export function AppRoutes() {
  const placeholderItems = NAV_ITEMS.filter(
    (item) =>
      item.path !== "/dashboard" &&
      item.path !== "/dashboard/user-management" &&
      item.path !== "/dashboard/warehouses" &&
      item.path !== "/dashboard/categories" &&
      item.path !== "/dashboard/products" &&
      item.path !== "/dashboard/suppliers" &&
      item.path !== "/dashboard/companies" &&
      item.path !== "/dashboard/inventory" &&
      item.path !== "/dashboard/purchase-orders" &&
      item.path !== "/dashboard/sales-orders" &&
      item.path !== "/dashboard/customers" &&
      item.path !== "/dashboard/stock-transfers" &&
      item.path !== "/dashboard/reports"
  );

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<ProtectedRoute />}>
        <Route path="/dashboard" element={<DashboardLayout />}>
          <Route index element={<DashboardOverviewPage />} />
          <Route path="account-settings" element={<AccountSettingsPage />} />
          <Route path="companies" element={<CompanyManagementPage />} />
          <Route path="user-management" element={<UserManagementPage />} />
          <Route path="warehouses" element={<WarehouseManagementPage />} />
          <Route path="categories" element={<CategoryManagementPage />} />
          <Route path="products" element={<ProductManagementPage />} />
          <Route path="suppliers" element={<SupplierManagementPage />} />
          <Route path="inventory" element={<InventoryManagementPage />} />
          <Route path="inventory/*" element={<InventoryManagementPage />} />
          <Route path="purchase-orders" element={<PurchaseOrderManagementPage />} />
          <Route path="purchase-orders/*" element={<PurchaseOrderManagementPage />} />
          <Route path="sales-orders" element={<SalesOrderManagementPage />} />
          <Route path="sales-orders/*" element={<SalesOrderManagementPage />} />
          <Route path="customers" element={<CustomerManagementPage />} />
          <Route path="stock-transfers" element={<StockTransferManagementPage />} />
          <Route path="stock-transfers/*" element={<StockTransferManagementPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="reports/*" element={<ReportsPage />} />
          {placeholderItems.map((item) => (
            <Route
              key={item.id}
              path={item.path.replace(/^\/dashboard\//, "")}
              element={<ModulePlaceholderPage item={item} />}
            />
          ))}
        </Route>
      </Route>

      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
