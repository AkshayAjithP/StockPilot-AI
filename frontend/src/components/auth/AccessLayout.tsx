import type { ReactNode } from "react";
import { BrandMark } from "../ui/BrandMark";

interface AccessLayoutProps {
  children: ReactNode;
  /** Text for the petrol side panel. Without it the panel stays plain, so the form never moves between pages. */
  aside?: ReactNode;
}

/** Visual only: the one layout behind sign-in, password reset and invitations. */
export function AccessLayout({ children, aside }: AccessLayoutProps) {
  return (
    <div className="sp-login-page">
      <main className="sp-login-main">
        <div className="sp-login-card">
          <div className="sp-login-brand">
            <BrandMark />
          </div>
          {children}
        </div>
      </main>
      {aside}
    </div>
  );
}
