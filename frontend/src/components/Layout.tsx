import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import type { Health } from "../types";

const NAV = [
  { to: "/", label: "Dashboard", icon: "◧" },
  { to: "/investigations", label: "Investigations", icon: "◎" },
  { to: "/transactions", label: "Transactions", icon: "▤" },
  { to: "/audit", label: "Audit trail", icon: "≡" },
];

export function Layout({ children, health, backendDown }: { children: ReactNode; health: Health | null; backendDown: boolean }) {
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">T</div>
          <div>
            <div className="brand-name">TRACE</div>
            <div className="brand-sub">Autonomous Case Engine</div>
          </div>
        </div>
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}
          >
            <span className="nav-icon">{item.icon}</span>
            {item.label}
          </NavLink>
        ))}
        <div className="sidebar-footer">
          Payment Operations
          <div className="runtime-pill">
            <span className={`dot${backendDown ? " warn" : ""}`} />
            {backendDown
              ? "backend offline"
              : `${health?.model_mode ?? "…"} · ${health?.storage ?? ""} · ${health?.event_bus ?? ""}`}
          </div>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}
