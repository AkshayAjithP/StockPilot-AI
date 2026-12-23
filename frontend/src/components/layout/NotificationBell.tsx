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
    <div className="sp-notify">
      <button
        type="button"
        className="sp-icon-btn"
        aria-label={unreadCount > 0 ? `Notifications (${unreadCount} unread)` : "Notifications"}
        onClick={() => setOpen((prev) => !prev)}
      >
        <Bell size={20} strokeWidth={1.75} aria-hidden="true" />
        {unreadCount > 0 ? (
          <span
            className="sp-notify-count"
            data-testid="unread-badge"
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          className="sp-notifications"
          role="dialog"
          aria-label="Notification center"
        >
          <div className="sp-notifications-head">
            <span className="sp-notifications-title">Notifications</span>
            {unreadCount > 0 ? (
              <button
                type="button"
                className="sp-popover-action"
                onClick={handleMarkAll}
              >
                <CheckCheck size={16} strokeWidth={1.75} aria-hidden="true" />
                Mark all read
              </button>
            ) : null}
          </div>

          <div className="sp-notifications-list">
            {loading ? (
              <div className="sp-popover-note">Loading notifications…</div>
            ) : items.length === 0 ? (
              <div className="sp-popover-note">No operational notifications</div>
            ) : (
              items.map((n) => (
                <div
                  key={n.id}
                  className={`sp-notification ${n.is_read ? "" : "is-unread"}`}
                >
                  <div className="sp-notification-head">
                    <span className="sp-notification-title">{n.title}</span>
                    {!n.is_read ? (
                      <button
                        type="button"
                        className="sp-popover-action"
                        onClick={() => handleMarkRead(n.id)}
                      >
                        Mark read
                      </button>
                    ) : null}
                  </div>
                  <p className="sp-notification-text">{n.message}</p>
                </div>
              ))
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
