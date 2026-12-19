import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/auth/ProtectedRoute";
import { DashboardLayout } from "./components/layout/DashboardLayout";
import { NAV_ITEMS } from "./config/navigation";
import { AuthProvider } from "./context/AuthContext";
import { DashboardOverviewPage } from "./pages/DashboardOverviewPage";
import { LoginPage } from "./pages/LoginPage";
import { ModulePlaceholderPage } from "./pages/ModulePlaceholderPage";

export function AppRoutes() {
  const placeholderItems = NAV_ITEMS.filter((item) => item.path !== "/dashboard");

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<ProtectedRoute />}>
        <Route path="/dashboard" element={<DashboardLayout />}>
          <Route index element={<DashboardOverviewPage />} />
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
