import { useEffect, useState } from "react";
import { listProductsRequest } from "../api/products";
import { listSuppliersRequest } from "../api/suppliers";
import { SupplierCatalogueSection } from "../components/suppliers/SupplierCatalogueSection";
import { PageHeader } from "../components/ui";
import type { Product } from "../types/products";
import type { Supplier } from "../types/suppliers";

export function SupplierCataloguePage() {
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [products, setProducts] = useState<Product[]>([]);

  useEffect(() => {
    listSuppliersRequest().then(setSuppliers).catch(() => setSuppliers([]));
    listProductsRequest().then(setProducts).catch(() => setProducts([]));
  }, []);

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Supplier Catalogue"
        subtitle="Manage supplier-specific product codes, current purchase prices, MOQ, lead times, and preferred suppliers."
      />
      <SupplierCatalogueSection suppliers={suppliers} products={products} />
    </div>
  );
}
