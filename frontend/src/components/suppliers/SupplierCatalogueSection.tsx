import { useCallback, useEffect, useState, type FormEvent } from "react";
import { PackagePlus, RefreshCw, Star } from "lucide-react";
import { ApiError } from "../../api/client";
import {
  createSupplierProduct,
  listSupplierProducts,
  setPreferredSupplierProduct,
  setSupplierProductStatus,
  type PaginatedSupplierProducts,
} from "../../api/supplierProducts";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  Dialog,
  EmptyState,
  FilterBar,
  FormField,
  Input,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../ui";
import { useAuth } from "../../context/AuthContext";
import type { Product } from "../../types/products";
import type { Supplier } from "../../types/suppliers";

interface SupplierCatalogueSectionProps {
  suppliers: Supplier[];
  products: Product[];
}

export function SupplierCatalogueSection({ suppliers, products }: SupplierCatalogueSectionProps) {
  const { user } = useAuth();
  const canManage = user?.role === "superadmin" || user?.role === "company_admin";

  const [data, setData] = useState<PaginatedSupplierProducts | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [supplierFilter, setSupplierFilter] = useState("all");
  const [preferredFilter, setPreferredFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  const [createOpen, setCreateOpen] = useState(false);
  const [formSupplierId, setFormSupplierId] = useState("");
  const [formProductId, setFormProductId] = useState("");
  const [formSku, setFormSku] = useState("");
  const [formPrice, setFormPrice] = useState("");
  const [formCurrency, setFormCurrency] = useState("");
  const [formMoq, setFormMoq] = useState("");
  const [formLead, setFormLead] = useState("");
  const [formPreferred, setFormPreferred] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const loadCatalogue = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listSupplierProducts({
        supplier_id: supplierFilter,
        is_preferred: preferredFilter === "all" ? undefined : preferredFilter === "true",
        search: search.trim() || undefined,
        page,
        page_size: 20,
      });
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load supplier catalogue.");
    } finally {
      setLoading(false);
    }
  }, [supplierFilter, preferredFilter, search, page]);

  useEffect(() => {
    loadCatalogue();
  }, [loadCatalogue]);

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!formSupplierId || !formProductId || formPrice.trim() === "") {
      setFormError("Supplier, product, and unit price are required.");
      return;
    }
    setSaving(true);
    try {
      await createSupplierProduct({
        supplier_id: formSupplierId,
        product_id: formProductId,
        supplier_sku: formSku.trim() || undefined,
        unit_price: formPrice.trim(),
        currency: formCurrency.trim() || undefined,
        min_order_qty: formMoq.trim() || undefined,
        lead_time_days: formLead.trim() ? Number(formLead) : undefined,
        is_preferred: formPreferred,
      });
      setCreateOpen(false);
      setFormSku("");
      setFormPrice("");
      setFormMoq("");
      setFormLead("");
      setFormPreferred(false);
      setFeedback("Supplier-product association added.");
      await loadCatalogue();
    } catch (err: unknown) {
      setFormError(err instanceof ApiError ? err.message : "Failed to link supplier and product.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSetPreferred(id: string) {
    setError(null);
    try {
      await setPreferredSupplierProduct(id);
      setFeedback("Preferred supplier updated.");
      await loadCatalogue();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to set preferred supplier.");
    }
  }

  async function handleToggleStatus(id: string, isActive: boolean) {
    setError(null);
    try {
      await setSupplierProductStatus(id, !isActive);
      setFeedback(isActive ? "Catalogue item deactivated." : "Catalogue item activated.");
      await loadCatalogue();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to update status.");
    }
  }

  return (
    <Card padding="none" className="sp-list-panel">
      <CardHeader
        title="Supplier-Product Catalogue"
        description="Associate suppliers with products, supplier SKUs, current purchase prices, MOQ, lead times, and preferred status."
        action={
          <div className="sp-doc-buttons">
            <Button variant="secondary" size="sm" onClick={loadCatalogue} disabled={loading}>
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
              Refresh
            </Button>
            {canManage && (
              <Button size="sm" onClick={() => setCreateOpen(true)}>
                <PackagePlus size={14} aria-hidden="true" />
                Link Product
              </Button>
            )}
          </div>
        }
      />

      {(feedback || error) && (
        <div className="sp-list-note sp-inventory-stack">
          {feedback && <Alert variant="success">{feedback}</Alert>}
          {error && <Alert variant="danger">{error}</Alert>}
        </div>
      )}

      <FilterBar>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <FormField label="Search">
            <Input
              placeholder="Product, SKU, supplier code..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </FormField>
          <FormField label="Supplier">
            <Select
              value={supplierFilter}
              onChange={(e) => {
                setSupplierFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="all">All suppliers</option>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Preferred">
            <Select
              value={preferredFilter}
              onChange={(e) => {
                setPreferredFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="all">All items</option>
              <option value="true">Preferred only</option>
              <option value="false">Non-preferred</option>
            </Select>
          </FormField>
        </div>
      </FilterBar>

      {loading ? (
        <TableSkeleton rows={4} columns={6} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<PackagePlus size={22} />}
          title="No supplier-product links found"
          description="Link suppliers to products to track supplier SKUs, pricing, MOQ, and lead times."
        />
      ) : (
        <>
          <div className="sp-table-wrap">
            <table className="sp-table sp-ruled-list sp-doc-table sp-master-table" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader">Supplier</th>
                  <th role="columnheader">Product</th>
                  <th role="columnheader">Supplier SKU</th>
                  <th role="columnheader" className="sp-num-cell">Price</th>
                  <th role="columnheader">MOQ / Lead</th>
                  <th role="columnheader">Status</th>
                  {canManage && <th role="columnheader">Actions</th>}
                </tr>
              </thead>
              <tbody role="rowgroup">
                {data.items.map((item) => (
                  <tr role="row" key={item.id}>
                    <td role="cell" className="sp-doc-party is-wide" data-label="Supplier">
                      <div>{item.supplier.name}</div>
                      <div className="sp-mono-code">{item.supplier.code}</div>
                    </td>
                    <td role="cell" className="sp-rec-lead">
                      <strong>{item.product.name}</strong>
                      <div className="sp-mono-code">{item.product.sku}</div>
                    </td>
                    <td role="cell" className="sp-rec-code" data-label="Supplier SKU"><span className="sp-mono-code">{item.supplier_sku ?? "—"}</span></td>
                    <td role="cell" className="sp-num-cell" data-label="Price">
                      {item.currency} {item.unit_price}
                    </td>
                    <td role="cell" data-label="MOQ / Lead">
                      {item.min_order_qty ?? "—"} / {item.lead_time_days !== null ? `${item.lead_time_days}d` : "—"}
                    </td>
                    <td role="cell" className="sp-rec-mark">
                      <div className="sp-badge-row">
                        <StatusBadge variant={item.is_active ? "success" : "neutral"}>
                          {item.is_active ? "Active" : "Inactive"}
                        </StatusBadge>
                        {item.is_preferred && <StatusBadge variant="warning">Preferred</StatusBadge>}
                      </div>
                    </td>
                    {canManage && (
                      <td role="cell" className="sp-doc-actions">
                        <div>
                          {item.is_active && !item.is_preferred && (
                            <Button size="sm" variant="ghost" onClick={() => handleSetPreferred(item.id)}>
                              <Star size={13} aria-hidden="true" />
                              Prefer
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleToggleStatus(item.id, item.is_active)}
                          >
                            {item.is_active ? "Deactivate" : "Activate"}
                          </Button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <Pagination
            page={data.page}
            pageSize={data.page_size}
            totalItems={data.total}
            onPageChange={setPage}
          />
        </>
      )}

      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Link Supplier & Product"
        description="Current commercial terms do not modify historical purchase orders."
      >
        <form onSubmit={handleCreateSubmit} className="sp-form-stack">
          {formError && <Alert variant="danger">{formError}</Alert>}
          <FormField label="Supplier" required>
            <Select value={formSupplierId} onChange={(e) => setFormSupplierId(e.target.value)}>
              <option value="">Select supplier...</option>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Product" required>
            <Select value={formProductId} onChange={(e) => setFormProductId(e.target.value)}>
              <option value="">Select product...</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </Select>
          </FormField>
          <div className="sp-form-grid">
            <FormField label="Supplier SKU">
              <Input value={formSku} onChange={(e) => setFormSku(e.target.value)} placeholder="e.g. SUPA-1001" />
            </FormField>
            <FormField label="Currency (ISO)">
              <Input value={formCurrency} onChange={(e) => setFormCurrency(e.target.value)} placeholder="Default: company base" maxLength={3} />
            </FormField>
          </div>
          <div className="sp-form-grid is-thirds">
            <FormField label="Unit Price" required>
              <Input type="number" step="0.000001" min="0" value={formPrice} onChange={(e) => setFormPrice(e.target.value)} />
            </FormField>
            <FormField label="MOQ">
              <Input type="number" step="0.0001" min="0.0001" value={formMoq} onChange={(e) => setFormMoq(e.target.value)} />
            </FormField>
            <FormField label="Lead Time (days)">
              <Input type="number" min="0" value={formLead} onChange={(e) => setFormLead(e.target.value)} />
            </FormField>
          </div>
          <label className="sp-receipt-override">
            <input type="checkbox" className="sp-check-control" checked={formPreferred} onChange={(e) => setFormPreferred(e.target.checked)} />
            Mark as preferred supplier for this product
          </label>
          <div className="sp-form-actions">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" isLoading={saving}>
              Save Link
            </Button>
          </div>
        </form>
      </Dialog>
    </Card>
  );
}
