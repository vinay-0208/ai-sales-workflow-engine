import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  FileBarChart2,
  GitBranch,
  LogOut,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { RoleBadge } from "./StateBadge";

export function AppShell() {
  const { user, isManager, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-400 ${
      isActive
        ? "bg-slate-800 text-white shadow-2xs"
        : "text-slate-300 hover:bg-slate-800/60 hover:text-white"
    }`;

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <header className="sticky top-0 z-30 border-b border-slate-800 bg-[#0F172A] text-white">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-5">
            <Link
              to="/"
              className="flex shrink-0 items-center gap-2.5 rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-400"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm ring-1 ring-white/15">
                <Workflow aria-hidden="true" className="h-4 w-4" />
              </span>
              <span className="flex items-center gap-2">
                <span className="text-sm font-semibold tracking-tight text-white">
                  SalesOps Engine
                </span>
                <span className="hidden rounded border border-indigo-400/25 bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-indigo-200 sm:inline-block">
                  GOVERNED FSM
                </span>
              </span>
            </Link>

            <nav
              aria-label="Primary navigation"
              className="flex items-center gap-1 overflow-x-auto"
            >
              <NavLink to="/" end className={navLinkClass}>
                <GitBranch aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                <span>Pipeline &amp; Queue</span>
              </NavLink>
              <NavLink to="/digest" className={navLinkClass}>
                <FileBarChart2 aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                <span>Daily Digest</span>
              </NavLink>
              {isManager && (
                <NavLink to="/admin" className={navLinkClass}>
                  <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
                  <span>Governance &amp; Audit</span>
                </NavLink>
              )}
            </nav>
          </div>

          {user && (
            <div className="flex shrink-0 items-center gap-2.5">
              <span className="hidden text-xs font-medium text-slate-300 md:inline">
                {user.email}
              </span>
              <RoleBadge role={user.role} variant="dark" />
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border border-slate-700 bg-slate-800/80 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-slate-600 hover:bg-slate-800 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-400"
              >
                <LogOut aria-hidden="true" className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Sign out</span>
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <Outlet />
      </main>
    </div>
  );
}
