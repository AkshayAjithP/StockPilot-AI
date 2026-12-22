import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationBell } from "../components/layout/NotificationBell";

const mockCount = vi.fn();
const mockList = vi.fn();
const mockRead = vi.fn();
const mockReadAll = vi.fn();

vi.mock("../api/notifications", () => ({
  fetchUnreadNotificationCount: () => mockCount(),
  fetchNotifications: () => mockList(),
  markNotificationRead: (id: string) => mockRead(id),
  markAllNotificationsRead: () => mockReadAll(),
}));

describe("NotificationBell (G-12)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows unread badge, opens center, and marks notifications read", async () => {
    mockCount.mockResolvedValue({ unread_count: 1 });
    mockList.mockResolvedValue({
      items: [
        {
          id: "n1",
          company_id: "c1",
          warehouse_id: "w1",
          user_id: null,
          event_type: "LOW_STOCK",
          severity: "WARNING",
          title: "Low stock alert",
          message: "SKU-1 below reorder point",
          entity_type: null,
          entity_id: null,
          is_read: false,
          read_at: null,
          created_at: "2026-12-22T10:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 15,
      total_pages: 1,
    });
    mockRead.mockResolvedValue({});

    render(<NotificationBell />);
    expect(await screen.findByTestId("unread-badge")).toHaveTextContent("1");

    fireEvent.click(screen.getByLabelText(/Notifications/));
    expect(await screen.findByText("Low stock alert")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Mark read"));
    await waitFor(() => expect(mockRead).toHaveBeenCalledWith("n1"));
  });
});
