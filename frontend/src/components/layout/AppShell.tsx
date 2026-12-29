import React, { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertOctagon,
  Bell,
  Bot,
  BrainCircuit,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Database,
  FileBarChart2,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  Search,
  Settings,
  Wrench,
  X,
} from 'lucide-react'
import { apiRequest } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { cn, formatDateTime } from '../../lib/utils'
import type { NotificationItem } from '../../types'

// EXACTLY 12 MAIN DASHBOARD PAGES grouped cleanly
const NAV_GROUPS = [
  {
    label: 'Operations',
    items: [
      { path: '/', label: 'Overview', icon: LayoutDashboard },
      { path: '/data-sources', label: 'Data Sources', icon: Database },
      { path: '/monitoring', label: 'Monitoring', icon: Activity },
      { path: '/incidents', label: 'Incidents', icon: AlertOctagon },
    ],
  },
  {
    label: 'Investigation',
    items: [
      { path: '/investigation', label: 'Investigation', icon: Search },
      { path: '/evidence-graph', label: 'Evidence Graph', icon: GitBranch },
      { path: '/agent-runs', label: 'Agent Runs', icon: Bot },
      { path: '/ml-training', label: 'ML Training Center', icon: BrainCircuit },
    ],
  },
  {
    label: 'Governance',
    items: [
      { path: '/remediation', label: 'Remediation', icon: Wrench },
      { path: '/approvals', label: 'Approval Center', icon: CheckSquare },
      { path: '/audit-reports', label: 'Audit & Reports', icon: FileBarChart2 },
      { path: '/settings', label: 'Settings', icon: Settings },
    ],
  },
]

const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items)

function BrandMark() {
  return (
    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-[#0F5CA8] text-white shadow-sm ring-1 ring-white/10">
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="6" cy="6" r="2.2" />
        <circle cx="18" cy="6" r="2.2" />
        <circle cx="12" cy="18" r="2.2" />
        <path d="M8.2 6h7.6M7.2 7.9l3.6 8.2M16.8 7.9l-3.6 8.2" />
      </svg>
    </div>
  )
}

export function AppShell() {
  const { user, logout } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [notifications, setNotifications] = useState<NotificationItem[]>([])

  const currentNav = ALL_NAV_ITEMS.find((n) =>
    n.path === '/' ? location.pathname === '/' : location.pathname.startsWith(n.path),
  )

  const loadNotifications = async () => {
    try {
      const items = await apiRequest<NotificationItem[]>('/overview/notifications')
      setNotifications(items)
    } catch {
      // silent failure preserves real empty notification list
    }
  }

  useEffect(() => {
    void loadNotifications()
  }, [location.pathname])

  const unreadCount = notifications.filter((n) => !n.is_read).length

  const handleMarkRead = async () => {
    try {
      await apiRequest('/overview/notifications/mark-read', { method: 'POST' })
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })))
    } catch {
      // ignore
    }
  }

  const handleLogout = async () => {
    await logout()
    navigate('/login')
  }

  const SidebarContent = (
    <div className="flex h-full flex-col bg-[#111C2D] text-[#C6D2E3] border-r border-[#1E2E45]">
      <div className={cn('flex h-14 items-center border-b border-[#1E2E45] px-4', collapsed ? 'justify-center px-2' : 'justify-between')}>
        <div className="flex items-center gap-2.5 overflow-hidden">
          <BrandMark />
          {!collapsed && (
            <div className="min-w-0 leading-tight">
              <p className="truncate text-[14px] font-bold tracking-[0.04em] text-white">VYORIS</p>
              <p className="truncate text-[10px] text-[#7B90AC]">{user?.tenant_name || 'Workspace'}</p>
            </div>
          )}
        </div>
        <button
          onClick={() => setCollapsed((c) => !c)}
          className="hidden lg:flex h-6 w-6 items-center justify-center rounded text-[#7B90AC] hover:bg-[#192840] hover:text-white"
          aria-label="Toggle sidebar"
        >
          {collapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronLeft className="h-3.5 w-3.5" />}
        </button>
        <button
          onClick={() => setMobileOpen(false)}
          className="flex lg:hidden h-7 w-7 items-center justify-center rounded text-[#7B90AC] hover:bg-[#192840]"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2.5 py-4 space-y-5" aria-label="Main navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            {!collapsed && (
              <p className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-[0.09em] text-[#647B99]">
                {group.label}
              </p>
            )}
            <div className="space-y-0.5">
              {group.items.map(({ path, label, icon: Icon }) => (
                <NavLink
                  key={path}
                  to={path}
                  end={path === '/'}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      'group relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] transition-colors',
                      collapsed && 'justify-center px-2',
                      isActive
                        ? 'bg-[#1D304C] font-medium text-white'
                        : 'font-normal text-[#B4C4D8] hover:bg-[#192840] hover:text-white',
                    )
                  }
                  title={collapsed ? label : undefined}
                >
                  {({ isActive }) => (
                    <>
                      {isActive && !collapsed && (
                        <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-[#38BDF8]" />
                      )}
                      <Icon className={cn('h-[16px] w-[16px] shrink-0', isActive ? 'text-[#38BDF8]' : 'text-[#7B90AC] group-hover:text-[#DCE6F2]')} />
                      {!collapsed && <span className="truncate">{label}</span>}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-[#1E2E45] p-2.5">
        {!collapsed && (
          <div className="mb-2 flex items-center justify-between rounded-md border border-[#23354F] bg-[#16253B] px-2.5 py-1.5 text-[11px] text-[#B4C4D8]">
            <span className="flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-[#34D399]" />
              Read-only mode
            </span>
            <span className="font-mono text-[10px] text-[#34D399]">SAFE</span>
          </div>
        )}
        <button
          onClick={handleLogout}
          className={cn(
            'flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-[12px] font-medium text-[#9DB1C9] hover:bg-[#2B1D27] hover:text-[#FCA5A5] transition-colors',
            collapsed && 'justify-center px-2',
          )}
        >
          <LogOut className="h-3.5 w-3.5 shrink-0" />
          {!collapsed && <span>Sign out</span>}
        </button>
      </div>
    </div>
  )

  return (
    <div className="flex min-h-screen bg-[#F4F6F9]">
      {/* Desktop Sidebar */}
      <aside className={cn('hidden lg:block shrink-0 transition-all duration-150 sticky top-0 h-screen', collapsed ? 'w-[60px]' : 'w-[232px]')}>
        {SidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-[#0F1B2D]/55" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 w-[248px] h-full">{SidebarContent}</aside>
        </div>
      )}

      {/* Main Workspace */}
      <div className="flex flex-1 min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-[#DCE3EE] bg-white px-4 sm:px-6 shadow-[0_1px_2px_rgba(15,27,45,0.03)]">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="flex lg:hidden h-8 w-8 items-center justify-center rounded-md border border-[#DCE3EE] text-[#243652] hover:bg-[#F4F6F9]"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-[13px]">
              <span className="hidden sm:inline text-[#64748B]">Workspace</span>
              <span className="hidden sm:inline text-[#CBD5E1]">/</span>
              <span className="font-semibold text-[#0F1B2D]">{currentNav?.label || 'Overview'}</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Real Notifications Dropdown */}
            <div className="relative">
              <button
                onClick={() => setNotifOpen((o) => !o)}
                className="relative flex h-8 w-8 items-center justify-center rounded-md border border-[#DCE3EE] bg-white text-[#4A5B75] hover:bg-[#F4F6F9] hover:text-[#0F1B2D]"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-[#0F5CA8] px-1 text-[10px] font-semibold text-white tabular-nums">
                    {unreadCount}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-1.5 w-80 rounded-lg border border-[#CBD5E1] bg-white shadow-lg z-40">
                  <div className="flex items-center justify-between border-b border-[#EDF1F7] px-4 py-2.5">
                    <span className="text-[12px] font-semibold text-[#0F1B2D]">Notifications</span>
                    {unreadCount > 0 && (
                      <button onClick={handleMarkRead} className="text-[11px] font-medium text-[#0F5CA8] hover:underline">
                        Mark all read
                      </button>
                    )}
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-[#F1F5F9]">
                    {notifications.length === 0 ? (
                      <p className="px-4 py-6 text-center text-[12px] text-[#64748B]">No notifications.</p>
                    ) : (
                      notifications.map((n) => (
                        <button
                          key={n.id}
                          onClick={() => {
                            setNotifOpen(false)
                            if (n.link_path) navigate(n.link_path)
                          }}
                          className={cn(
                            'w-full px-4 py-2.5 text-left hover:bg-[#F7F9FC] transition-colors',
                            !n.is_read && 'bg-[#EFF6FF]/60',
                          )}
                        >
                          <p className="text-[12px] font-medium text-[#0F1B2D]">{n.title}</p>
                          <p className="mt-0.5 text-[11px] text-[#4A5B75] line-clamp-2">{n.message}</p>
                          <p className="mt-1 font-mono text-[10px] text-[#94A3B8]">{formatDateTime(n.created_at)}</p>
                        </button>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            <div className="h-5 w-px bg-[#DCE3EE]" />

            {/* Compact User Pill */}
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-[#0F5CA8] text-[11px] font-semibold text-white">
                {user?.full_name?.[0]?.toUpperCase() || 'U'}
              </div>
              <div className="hidden sm:block leading-tight">
                <p className="text-[12px] font-medium text-[#0F1B2D]">{user?.full_name}</p>
                <p className="text-[10px] uppercase tracking-wider text-[#64748B]">{user?.role}</p>
              </div>
            </div>
          </div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8 max-w-[1400px] w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
