import { Bell, CheckCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  fetchNotifications,
  fetchUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
  type NotificationItem,
} from "../../api/notifications";
import { useWarehouseContext } from "../../context/WarehouseContext";

export function NotificationBell() {
  const { selectedCompanyId, selectedWarehouseId } = useWarehouseContext();
  const [open, setOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(false);

  const loadCount = useCallback(async () => {
    try {
      const res = await fetchUnreadNotificationCount({
        company_id: selectedCompanyId || undefined,
        warehouse_id: selectedWarehouseId || undefined,
      });
      setUnreadCount(res?.unread_count ?? 0);
    } catch {
      // Non-fatal in topbar
    }
  }, [selectedCompanyId, selectedWarehouseId]);

  const loadItems = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchNotifications({
        company_id: selectedCompanyId || undefined,
        warehouse_id: selectedWarehouseId || undefined,
        page: 1,
        page_size: 15,
      });
      setItems(Array.isArray(res?.items) ? res.items : []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [selectedCompanyId, selectedWarehouseId]);

  useEffect(() => {
    void loadCount();
  }, [loadCount]);

  useEffect(() => {
    if (open) {
      void loadItems();
    }
  }, [open, loadItems]);

  async function handleMarkRead(id: string) {
    try {
      await markNotificationRead(id);
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch {
      // Ignore transient error
    }
  }

  async function handleMarkAll() {
    try {
      await markAllNotificationsRead({
        company_id: selectedCompanyId || undefined,
        warehouse_id: selectedWarehouseId || undefined,
      });
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
    } catch {
      // Ignore transient error
    }
  }

  return (
    <div className="relative">
      <button
        type="button"
        className="sp-icon-btn relative"
        aria-label={unreadCount > 0 ? `Notifications (${unreadCount} unread)` : "Notifications"}
        onClick={() => setOpen((prev) => !prev)}
      >
        <Bell size={18} />
        {unreadCount > 0 ? (
          <span
            className="absolute -top-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-red-600 text-white text-[10px] font-semibold flex items-center justify-center"
            data-testid="unread-badge"
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          className="sp-notifications absolute right-0 mt-2 w-80 max-w-[90vw] rounded-lg border border-slate-200 bg-white shadow-lg z-50 overflow-hidden"
          role="dialog"
          aria-label="Notification center"
        >
          <div className="flex items-center justify-between px-3 py-2 border-b border-slate-100">
            <span className="text-sm font-semibold text-slate-800">Notifications</span>
            {unreadCount > 0 ? (
              <button
                type="button"
                className="text-xs text-blue-600 hover:text-blue-700 inline-flex items-center gap-1"
                onClick={handleMarkAll}
              >
                <CheckCheck size={13} />
                Mark all read
              </button>
            ) : null}
          </div>

          <div className="max-h-80 overflow-y-auto divide-y divide-slate-100">
            {loading ? (
              <div className="p-4 text-xs text-slate-500 text-center">Loading notifications…</div>
            ) : items.length === 0 ? (
              <div className="p-4 text-xs text-slate-500 text-center">No operational notifications</div>
            ) : (
              items.map((n) => (
                <div
                  key={n.id}
                  className={`p-3 text-xs ${n.is_read ? "bg-white text-slate-600" : "bg-blue-50/50 text-slate-900"}`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold">{n.title}</span>
                    {!n.is_read ? (
                      <button
                        type="button"
                        className="text-[11px] text-blue-600 hover:underline shrink-0"
                        onClick={() => handleMarkRead(n.id)}
                      >
                        Mark read
                      </button>
                    ) : null}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-600">{n.message}</p>
                </div>
              ))
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
