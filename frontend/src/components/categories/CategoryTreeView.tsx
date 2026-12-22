import { ChevronDown, ChevronRight, FolderTree } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "../../api/client";
import { Alert, Button, Card, EmptyState, Input, Select, StatusBadge } from "../ui";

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
          className="flex flex-wrap items-center justify-between gap-2 py-2 px-3 border-b border-slate-100 hover:bg-slate-50"
          style={{ paddingLeft: `${12 + depth * 22}px` }}
        >
          <div className="flex items-center gap-2 min-w-0">
            {hasChildren ? (
              <button
                type="button"
                className="text-slate-500 hover:text-slate-800"
                aria-label={isExpanded ? `Collapse ${node.name}` : `Expand ${node.name}`}
                onClick={() => setExpanded((p) => ({ ...p, [node.id]: !isExpanded }))}
              >
                {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
              </button>
            ) : (
              <span className="w-[15px]" />
            )}
            <span className="font-medium text-sm text-slate-900">{node.name}</span>
            <span className="font-mono text-xs text-slate-500">{node.code}</span>
            <StatusBadge variant="neutral">{node.product_count} products</StatusBadge>
            {!node.is_active ? <StatusBadge variant="warning">Inactive</StatusBadge> : null}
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
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Input
          placeholder="Search category tree by name or code..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Button variant="secondary" size="sm" onClick={() => void loadTree()}>
          Refresh Tree
        </Button>
      </div>

      {error ? <Alert variant="danger">{error}</Alert> : null}

      {loading ? (
        <div className="p-6 text-center text-sm text-slate-500">Loading category hierarchy…</div>
      ) : tree.length === 0 ? (
        <EmptyState
          icon={<FolderTree size={22} />}
          title="No categories in hierarchy"
          description="Create categories to organize your catalog into parent and child groups."
        />
      ) : (
        <div className="border border-slate-200 rounded-md overflow-hidden">
          {tree.map((node) => renderNode(node, 0))}
        </div>
      )}
    </Card>
  );
}
