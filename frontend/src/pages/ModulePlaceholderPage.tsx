import type { NavItem } from "../config/navigation";

interface ModulePlaceholderPageProps {
  item: NavItem;
}

export function ModulePlaceholderPage({ item }: ModulePlaceholderPageProps) {
  const Icon = item.icon;

  return (
    <div>
      <div className="sp-page-header">
        <h1 className="sp-page-title">{item.label}</h1>
        <p className="sp-page-subtitle">{item.description}</p>
      </div>

      <section className="sp-card sp-placeholder-card" aria-label={`${item.label} module placeholder`}>
        <div className="sp-placeholder-icon" aria-hidden="true">
          <Icon size={24} />
        </div>
        <h2 className="sp-placeholder-title">{item.label} module coming soon</h2>
        <p className="sp-placeholder-desc">
          This section is reserved in the StockPilot AI workspace and will be
          implemented in an upcoming milestone.
        </p>
      </section>
    </div>
  );
}
