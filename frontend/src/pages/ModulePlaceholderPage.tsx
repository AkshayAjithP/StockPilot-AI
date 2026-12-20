import { Card, EmptyState, PageHeader } from "../components/ui";
import type { NavItem } from "../config/navigation";

interface ModulePlaceholderPageProps {
  item: NavItem;
}

export function ModulePlaceholderPage({ item }: ModulePlaceholderPageProps) {
  const Icon = item.icon;

  return (
    <div>
      <PageHeader title={item.label} subtitle={item.description} />

      <Card padding="lg" ariaLabel={`${item.label} module placeholder`}>
        <EmptyState
          icon={<Icon size={22} />}
          title={`${item.label} module coming soon`}
          description="This section is reserved in the StockPilot AI workspace and will be implemented in an upcoming milestone."
        />
      </Card>
    </div>
  );
}
