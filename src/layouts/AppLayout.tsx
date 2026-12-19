import { useState, type FormEvent } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  CheckCheck,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  Scale,
  Search,
  Settings,
  ShieldCheck,
  Users,
  Video,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useAuth } from "@/context/AuthContext";
import { useSafetyData } from "@/context/SafetyDataContext";
import { cn, formatShortDateTime } from "@/lib/utils";

interface NavItem {
  label: string;
  path: string;
  icon: typeof LayoutDashboard;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", path: "/", icon: LayoutDashboard },
  { label: "Live Monitoring", path: "/live-monitoring", icon: Video },
  { label: "Departments", path: "/departments", icon: Building2 },
  { label: "Worker Management", path: "/workers", icon: Users },
  { label: "Safety Zones", path: "/safety-zones", icon: MapPin },
  { label: "Incidents & Alerts", path: "/incidents", icon: AlertTriangle },
  { label: "Reports & Analytics", path: "/reports", icon: BarChart3 },
  { label: "Safety Rules", path: "/safety-rules", icon: Scale },
  { label: "Virtual Scenarios", path: "/scenarios", icon: FlaskConical },
  { label: "Settings", path: "/settings", icon: Settings },
];

function SidebarContent({
  onNavigate,
  isDesktop = false,
}: {
  onNavigate?: () => void;
  isDesktop?: boolean;
}) {
  return (
    <div className="flex h-full flex-col bg-[#209F9A] text-white select-none">
      {/* Brand */}
      <div className="flex h-16 shrink-0 items-center gap-3 px-5">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/20 text-white backdrop-blur-xs">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <div className="min-w-0 leading-tight">
          <p className="truncate text-base font-bold tracking-tight text-white">
            SafeGuard AI
          </p>
          <p className="truncate text-[11px] text-white/75">Worker Safety Console</p>
        </div>
      </div>

      {/* Navigation Links */}
      <nav
        className={cn(
          "sidebar-scroll flex-1 overflow-y-auto py-3 space-y-1",
          isDesktop ? "pl-3 pr-0" : "px-3",
        )}
        aria-label="Main navigation"
      >
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === "/"}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  "group relative flex items-center gap-3 px-4 py-2.5 text-[13px] font-medium transition-colors",
                  isDesktop ? "rounded-l-full" : "rounded-xl",
                  isActive
                    ? cn(
                        "bg-white text-[#202B46] font-semibold",
                        isDesktop && "sidebar-active-tab",
                      )
                    : "text-white/90 hover:bg-white/12 hover:text-white",
                )
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    className={cn(
                      "h-4 w-4 shrink-0",
                      isActive
                        ? "text-[#209F9A]"
                        : "text-white/80 group-hover:text-white",
                    )}
                  />
                  <span className="truncate">{item.label}</span>
                </>
              )}
            </NavLink>
          );
        })}
      </nav>

      {/* Reference-inspired Accent Card */}
      <div className="shrink-0 p-4">
        <div className="rounded-2xl bg-white/15 p-3.5 text-white backdrop-blur-xs">
          <p className="text-xs font-semibold">Scenario Lab</p>
          <p className="mt-1 text-[11px] leading-relaxed text-white/80">
            Test helmet, vest, proximity &amp; hazard rules with simulated data.
          </p>
          <NavLink
            to="/scenarios"
            onClick={onNavigate}
            className="mt-3 inline-flex w-full items-center justify-center rounded-full bg-[#F5D96B] px-3 py-1.5 text-xs font-semibold text-[#202B46] transition-colors hover:bg-[#ecd056]"
          >
            Open Scenarios
          </NavLink>
        </div>
      </div>
    </div>
  );
}

export function AppLayout() {
  const navigate = useNavigate();
  const { authRequired, user, logout } = useAuth();
  const {
    alerts,
    unreadAlertCount,
    markAlertRead,
    markAllAlertsRead,
    acknowledgeAlert,
    settings,
    isBackendConnected,
  } = useSafetyData();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [alertsDrawerOpen, setAlertsDrawerOpen] = useState(false);
  const [globalSearch, setGlobalSearch] = useState("");

  const handleGlobalSearch = (e: FormEvent) => {
    e.preventDefault();
    const q = globalSearch.trim();
    if (!q) return;
    navigate(`/live-monitoring?q=${encodeURIComponent(q)}`);
  };

  return (
    <div className="min-h-screen bg-[#DDF6F8] p-0 lg:p-4">
      <div className="mx-auto flex min-h-screen max-w-[1600px] overflow-hidden bg-[#209F9A] lg:min-h-[calc(100vh-2rem)] lg:rounded-[28px] lg:shadow-[0_20px_50px_-20px_rgba(32,43,70,0.2)]">
        {/* Desktop Teal Sidebar */}
        <aside className="hidden lg:flex lg:w-60 lg:shrink-0 lg:flex-col">
          <SidebarContent isDesktop />
        </aside>

        {/* Mobile / Tablet Drawer */}
        <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
          <SheetContent side="left" hideCloseButton className="w-64 p-0 border-0 bg-[#209F9A]">
            <SheetTitle className="sr-only">Navigation Menu</SheetTitle>
            <SheetDescription className="sr-only">
              Navigate between Worker Safety AI modules
            </SheetDescription>
            <SidebarContent onNavigate={() => setMobileNavOpen(false)} />
          </SheetContent>
        </Sheet>

        {/* Main White Workspace Panel */}
        <div className="flex min-w-0 flex-1 flex-col bg-white lg:rounded-[24px] lg:my-2 lg:mr-2">
          {/* Top Header */}
          <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-[#edf3f5] bg-white/95 px-4 backdrop-blur-xs sm:px-6 lg:rounded-t-[24px]">
            <div className="flex flex-1 items-center gap-3 min-w-0">
              <Button
                variant="ghost"
                size="icon"
                className="lg:hidden shrink-0"
                onClick={() => setMobileNavOpen(true)}
                aria-label="Open navigation menu"
              >
                <Menu className="h-5 w-5 text-[#202B46]" />
              </Button>

              <form onSubmit={handleGlobalSearch} className="relative w-full max-w-sm">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#8693ab]" />
                <input
                  type="search"
                  value={globalSearch}
                  onChange={(e) => setGlobalSearch(e.target.value)}
                  placeholder="Search cameras, zones, departments..."
                  className="h-9 w-full rounded-full bg-[#F4F8F9] pl-9 pr-4 text-xs text-[#202B46] placeholder:text-[#8693ab] outline-none transition-colors focus:bg-white focus:ring-2 focus:ring-[#209F9A]/25"
                  aria-label="Global search"
                />
              </form>
            </div>

            <div className="flex items-center gap-2.5 shrink-0">
              <span
                className={cn(
                  "hidden md:inline-flex items-center rounded-full px-3 py-1 text-[11px] font-semibold",
                  isBackendConnected
                    ? "bg-[#DDF6F8] text-[#18827E]"
                    : "bg-[#fef7db] text-[#8a6105]",
                )}
              >
                {isBackendConnected ? "API Connected · Live DB" : "Backend Offline"}
              </span>

              <button
                type="button"
                onClick={() => setAlertsDrawerOpen(true)}
                className="relative flex h-9 w-9 items-center justify-center rounded-full bg-[#F4F8F9] text-[#202B46] transition-colors hover:bg-[#DDF6F8] cursor-pointer"
                aria-label={`Open alerts drawer (${unreadAlertCount} unread)`}
              >
                <Bell className="h-4 w-4" />
                {unreadAlertCount > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-safety-emergency px-1 text-[10px] font-bold text-white tabular-nums">
                    {unreadAlertCount}
                  </span>
                )}
              </button>

              <div className="flex items-center gap-2 pl-1">
                <div className="hidden sm:block text-right leading-tight">
                  <p className="text-xs font-semibold text-[#202B46]">
                    {authRequired && user ? user.username : "Safety Lead"}
                  </p>
                  <p className="text-[10px] text-muted-foreground">
                    {authRequired && user ? user.role.toUpperCase() : settings.plantCode}
                  </p>
                </div>
                <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#202B46] text-xs font-semibold text-white">
                  {authRequired && user ? user.username.slice(0, 2).toUpperCase() : "SL"}
                </div>
                {authRequired && user && (
                  <button
                    type="button"
                    onClick={() => void logout()}
                    className="flex h-9 w-9 items-center justify-center rounded-full bg-[#F4F8F9] text-[#202B46] transition-colors hover:bg-red-50 hover:text-red-700 cursor-pointer"
                    aria-label="Sign out"
                    title="Sign out"
                  >
                    <LogOut className="h-4 w-4" />
                  </button>
                )}
              </div>
            </div>
          </header>

          {/* Main Content */}
          <main className="flex-1 bg-[#F4F8F9]/45 p-4 sm:p-6">
            <Outlet />
          </main>

          {/* Footer */}
          <footer className="border-t border-[#edf3f5] bg-white px-4 py-3 text-[11px] text-muted-foreground sm:px-6 lg:rounded-b-[24px]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {settings.facilityName} · Context-Aware Multimodal AI for Worker Safety
              </span>
              <span>Frontend UI Redesign · Sample Demonstration Data Only</span>
            </div>
          </footer>
        </div>
      </div>

      {/* Alerts Drawer */}
      <Sheet open={alertsDrawerOpen} onOpenChange={setAlertsDrawerOpen}>
        <SheetContent side="right" className="w-full max-w-md p-0 rounded-l-2xl">
          <SheetHeader>
            <div className="flex items-center justify-between pr-8">
              <div>
                <SheetTitle className="text-[#202B46]">Safety Alerts</SheetTitle>
                <SheetDescription>
                  {unreadAlertCount} unread in-app alert{unreadAlertCount === 1 ? "" : "s"}
                </SheetDescription>
              </div>
              {unreadAlertCount > 0 && (
                <Button variant="cyan" size="sm" onClick={() => void markAllAlertsRead()}>
                  <CheckCheck className="h-3.5 w-3.5" />
                  Mark all read
                </Button>
              )}
            </div>
          </SheetHeader>
          <div className="flex-1 overflow-y-auto divide-y divide-[#edf3f5]">
            {alerts.map((alert) => (
              <div
                key={alert.id}
                className={cn(
                  "p-4 space-y-2 transition-colors",
                  !alert.isRead && "bg-[#DDF6F8]/35",
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <SafetyStatusBadge status={alert.severity} />
                  <span className="text-[11px] text-muted-foreground tabular-nums">
                    {formatShortDateTime(alert.timestamp)}
                  </span>
                </div>
                <div>
                  <p className="text-sm font-semibold text-[#202B46]">{alert.title}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">{alert.message}</p>
                  <p className="mt-1 text-[11px] text-[#18827E] font-medium">
                    {alert.departmentName} · {alert.zoneName}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  {!alert.isRead && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 text-xs"
                      onClick={() => void markAlertRead(alert.id)}
                    >
                      Mark read
                    </Button>
                  )}
                  {alert.acknowledged ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-safety-safe">
                      <CheckCheck className="h-3.5 w-3.5" />
                      Acknowledged
                    </span>
                  ) : (
                    <Button
                      variant="cyan"
                      size="sm"
                      className="h-7 text-xs"
                      onClick={() => void acknowledgeAlert(alert.id)}
                    >
                      Acknowledge
                    </Button>
                  )}
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 text-xs text-[#209F9A]"
                    onClick={() => {
                      setAlertsDrawerOpen(false);
                      navigate(`/incidents?incident=${encodeURIComponent(alert.eventId)}`);
                    }}
                  >
                    View Incident
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
