import { ChevronDown, ChevronRight, FolderTree } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "../../api/client";
import { Alert, Button, EmptyState, Input, Select, StatusBadge, TableSkeleton } from "../ui";

export interface CategoryTreeNode {
  id: string;
  company_id: string;
  parent_id: string | null;
  code: string;
  name: string;
  description: string | null;
  is_active: boolean;
  product_count: number;
  children: CategoryTreeNode[];
}

interface Props {
  companyId?: string;
  canWrite: boolean;
  onChanged?: () => void;
}

function flatten(nodes: CategoryTreeNode[], depth = 0): Array<{ node: CategoryTreeNode; depth: number }> {
  const out: Array<{ node: CategoryTreeNode; depth: number }> = [];
  for (const n of nodes) {
    out.push({ node: n, depth });
    if (n.children.length > 0) out.push(...flatten(n.children, depth + 1));
  }
  return out;
}

function descendantIds(node: CategoryTreeNode): Set<string> {
  const set = new Set<string>([node.id]);
  for (const ch of node.children) {
    for (const id of descendantIds(ch)) set.add(id);
  }
  return set;
}

export function CategoryTreeView({ companyId, canWrite, onChanged }: Props) {
  const [tree, setTree] = useState<CategoryTreeNode[]>([]);
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadTree = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const sp = new URLSearchParams();
      if (companyId && companyId !== "all") sp.set("company_id", companyId);
      if (search.trim()) sp.set("search", search.trim());
      const q = sp.toString();
      const res = await apiRequest<CategoryTreeNode[]>(`/api/v1/categories/tree${q ? `?${q}` : ""}`);
      setTree(Array.isArray(res) ? res : []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load category tree.");
    } finally {
      setLoading(false);
    }
  }, [companyId, search]);

  useEffect(() => {
    void loadTree();
  }, [loadTree]);

  const allFlat = flatten(tree);

  async function handleMoveParent(nodeId: string, nextParentId: string) {
    setBusyId(nodeId);
    setError(null);
    try {
      await apiRequest(`/api/v1/categories/${nodeId}/parent`, {
        method: "PATCH",
        includeCsrf: true,
        body: JSON.stringify({ parent_id: nextParentId || null }),
      });
      await loadTree();
      onChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to move category.");
    } finally {
      setBusyId(null);
    }
  }

  function renderNode(node: CategoryTreeNode, depth: number) {
    const hasChildren = node.children.length > 0;
    const isExpanded = expanded[node.id] ?? true;
    const forbiddenParents = descendantIds(node);

    return (
      <div key={node.id}>
        <div
          className="sp-tree-row"
          style={{ paddingLeft: `${12 + depth * 22}px` }}
        >
          <div className="sp-tree-name">
            {hasChildren ? (
              <button
                type="button"
                className="sp-tree-toggle"
                aria-label={isExpanded ? `Collapse ${node.name}` : `Expand ${node.name}`}
                onClick={() => setExpanded((p) => ({ ...p, [node.id]: !isExpanded }))}
              >
                {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              </button>
            ) : (
              <span className="sp-tree-spacer" />
            )}
            <strong>{node.name}</strong>
            <span className="sp-mono-code">{node.code}</span>
            <StatusBadge variant="neutral">{node.product_count} products</StatusBadge>
            {!node.is_active ? <StatusBadge variant="neutral">Inactive</StatusBadge> : null}
          </div>

          {canWrite ? (
            <Select
              aria-label={`Parent category for ${node.name}`}
              value={node.parent_id ?? ""}
              disabled={busyId === node.id}
              onChange={(e) => handleMoveParent(node.id, e.target.value)}
            >
              <option value="">Top-level (Root)</option>
              {allFlat
                .filter((f) => !forbiddenParents.has(f.node.id) && f.node.company_id === node.company_id)
                .map((f) => (
                  <option key={f.node.id} value={f.node.id}>
                    {"— ".repeat(f.depth)}
                    {f.node.name} ({f.node.code})
                  </option>
                ))}
            </Select>
          ) : null}
        </div>
        {hasChildren && isExpanded ? node.children.map((ch) => renderNode(ch, depth + 1)) : null}
      </div>
    );
  }

  return (
    <div className="sp-tree">
      <div className="sp-tree-bar">
        <Input
          placeholder="Search category tree by name or code..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Button variant="secondary" size="sm" onClick={() => void loadTree()}>
          Refresh Tree
        </Button>
      </div>

      {error ? (
        <div className="sp-list-note">
          <Alert variant="danger">{error}</Alert>
        </div>
      ) : null}

      {loading ? (
        <div>
          <p className="sp-loading-note">Loading category hierarchy…</p>
          <TableSkeleton />
        </div>
      ) : tree.length === 0 ? (
        <EmptyState
          icon={<FolderTree size={22} />}
          title="No categories in hierarchy"
          description="Create categories to organize your catalog into parent and child groups."
        />
      ) : (
        <div className="sp-tree-rows">
          {tree.map((node) => renderNode(node, 0))}
        </div>
      )}
    </div>
  );
}
