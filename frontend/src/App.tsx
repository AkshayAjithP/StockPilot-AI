import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/auth/ProtectedRoute";
import { DashboardLayout } from "./components/layout/DashboardLayout";
import { Spinner } from "./components/ui/Spinner";
import { NAV_ITEMS } from "./config/navigation";
import { AuthProvider } from "./context/AuthContext";
import { AcceptInvitationPage } from "./pages/AcceptInvitationPage";
import { AccountSettingsPage } from "./pages/AccountSettingsPage";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { CategoryManagementPage } from "./pages/CategoryManagementPage";
import { CompanyManagementPage } from "./pages/CompanyManagementPage";
import { CustomerManagementPage } from "./pages/CustomerManagementPage";
import { DashboardOverviewPage } from "./pages/DashboardOverviewPage";
import { ImportsPage } from "./pages/ImportsPage";
import { LocationsPage } from "./pages/LocationsPage";
import { TrackingPage } from "./pages/TrackingPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { InventoryManagementPage } from "./pages/InventoryManagementPage";
import { LoginPage } from "./pages/LoginPage";
import { ModulePlaceholderPage } from "./pages/ModulePlaceholderPage";
import { ProductManagementPage } from "./pages/ProductManagementPage";
import { PurchaseOrderManagementPage } from "./pages/PurchaseOrderManagementPage";
import { ReportsPage } from "./pages/ReportsPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { ReturnsPage } from "./pages/ReturnsPage";
import { SalesOrderManagementPage } from "./pages/SalesOrderManagementPage";
import { SettingsPage } from "./pages/SettingsPage";
import { StockTransferManagementPage } from "./pages/StockTransferManagementPage";
import { SupplierCataloguePage } from "./pages/SupplierCataloguePage";
import { SupplierManagementPage } from "./pages/SupplierManagementPage";
import { UserManagementPage } from "./pages/UserManagementPage";
import { ValuationPage } from "./pages/ValuationPage";
import { WarehouseManagementPage } from "./pages/WarehouseManagementPage";

const AIAssistantPage = lazy(() =>
  import("./pages/AIAssistantPage").then((m) => ({ default: m.AIAssistantPage })),
);

export function AppRoutes() {
  const placeholderItems = NAV_ITEMS.filter(
    (item) =>
      item.path !== "/dashboard" &&
      item.path !== "/dashboard/user-management" &&
      item.path !== "/dashboard/warehouses" &&
      item.path !== "/dashboard/categories" &&
      item.path !== "/dashboard/products" &&
      item.path !== "/dashboard/suppliers" &&
      item.path !== "/dashboard/supplier-catalogue" &&
      item.path !== "/dashboard/companies" &&
      item.path !== "/dashboard/inventory" &&
      item.path !== "/dashboard/purchase-orders" &&
      item.path !== "/dashboard/sales-orders" &&
      item.path !== "/dashboard/customers" &&
      item.path !== "/dashboard/stock-transfers" &&
      item.path !== "/dashboard/returns" &&
      item.path !== "/dashboard/reports" &&
      item.path !== "/dashboard/valuation" &&
      item.path !== "/dashboard/audit-logs" &&
      item.path !== "/dashboard/settings" &&
      item.path !== "/dashboard/ai-assistant"
  );

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/accept-invitation" element={<AcceptInvitationPage />} />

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
          <Route path="supplier-catalogue" element={<SupplierCataloguePage />} />
          <Route path="inventory" element={<InventoryManagementPage />} />
          <Route path="inventory/*" element={<InventoryManagementPage />} />
          <Route path="purchase-orders" element={<PurchaseOrderManagementPage />} />
          <Route path="purchase-orders/*" element={<PurchaseOrderManagementPage />} />
          <Route path="sales-orders" element={<SalesOrderManagementPage />} />
          <Route path="sales-orders/*" element={<SalesOrderManagementPage />} />
          <Route path="customers" element={<CustomerManagementPage />} />
          <Route path="stock-transfers" element={<StockTransferManagementPage />} />
          <Route path="stock-transfers/*" element={<StockTransferManagementPage />} />
          <Route path="returns" element={<ReturnsPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="reports/*" element={<ReportsPage />} />
          <Route path="valuation" element={<ValuationPage />} />
          <Route path="imports" element={<ImportsPage />} />
          <Route path="tracking" element={<TrackingPage />} />
          <Route path="locations" element={<LocationsPage />} />
          <Route path="audit-logs" element={<AuditLogsPage />} />
          <Route
            path="ai-assistant"
            element={
              <Suspense
                fallback={
                  <div className="sp-ai-thinking" role="status" aria-live="polite">
                    <Spinner size={18} />
                    <span>Loading AI Assistant…</span>
                  </div>
                }
              >
                <AIAssistantPage />
              </Suspense>
            }
          />
          <Route path="settings" element={<SettingsPage />} />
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
