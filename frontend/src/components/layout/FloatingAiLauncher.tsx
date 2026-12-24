import { Sparkles } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";

interface FloatingAiLauncherProps {
  hidden?: boolean;
}

export function FloatingAiLauncher({ hidden = false }: FloatingAiLauncherProps) {
  const navigate = useNavigate();
  const location = useLocation();

  const onAssistantPage =
    location.pathname === "/dashboard/ai-assistant" ||
    location.pathname.startsWith("/dashboard/ai-assistant/");

  if (hidden || onAssistantPage) {
    return null;
  }

  return (
    <button
      type="button"
      className="sp-ai-fab"
      aria-label="Ask StockPilot AI"
      title="Ask StockPilot AI"
      onClick={() => navigate("/dashboard/ai-assistant")}
    >
      <Sparkles size={20} strokeWidth={2} aria-hidden="true" />
      <span className="sp-ai-fab-tooltip" role="tooltip">
        Ask StockPilot AI
      </span>
    </button>
  );
}
