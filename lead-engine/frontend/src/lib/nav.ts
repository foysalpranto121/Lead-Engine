import {
  Building2,
  ClipboardCheck,
  Cpu,
  Crown,
  Database,
  FlaskConical,
  GitBranch,
  History,
  Inbox,
  KeyRound,
  LayoutDashboard,
  LineChart,
  ListOrdered,
  MessageCircle,
  Package,
  Phone,
  Radar,
  ScrollText,
  SlidersHorizontal,
  SquareKanban,
  Users,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  key: string; // i18n key under nav.*
  path: string;
  icon: LucideIcon;
  perm?: string; // hidden when the user lacks it
  phase?: number; // not built yet: shown with a badge, opens the "coming soon" page
  agent?: string; // agent in charge (i18n key under agents.*)
  badge?: "approvals" | "open"; // a count from /inbox/counts beside the name
}

export interface NavGroup {
  key: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    key: "office",
    items: [
      { key: "home", path: "/", icon: LayoutDashboard },
      { key: "penthouse", path: "/penthouse", icon: Crown, agent: "maya" },
      { key: "tower", path: "/tower", icon: Building2, agent: "maya" },
      { key: "workflow", path: "/workflow", icon: GitBranch, perm: "agents.control" },
    ],
  },
  {
    key: "sales",
    items: [
      { key: "leads", path: "/leads", icon: UsersRound, agent: "rafi" },
      { key: "pipeline", path: "/pipeline", icon: SquareKanban, agent: "mithila" },
      { key: "approvals", path: "/approvals", icon: ClipboardCheck, perm: "outreach.approve", agent: "sadia", badge: "approvals" },
      { key: "inbox", path: "/inbox", icon: Inbox, perm: "inbox.reply", agent: "nusrat", badge: "open" },
      { key: "whatsapp", path: "/whatsapp", icon: MessageCircle, perm: "inbox.reply", agent: "imran" },
      { key: "calls", path: "/calls", icon: Phone, perm: "calls.log", agent: "rakib" },
      { key: "sequences", path: "/sequences", icon: ListOrdered, perm: "outreach.approve", agent: "imran" },
      { key: "templates", path: "/templates", icon: ScrollText, perm: "agents.configure", agent: "tania" },
    ],
  },
  {
    key: "data",
    items: [
      { key: "insights", path: "/insights", icon: LineChart, perm: "insights.read", agent: "farhan" },
      { key: "sources", path: "/sources", icon: Radar, perm: "agents.configure", agent: "nadia" },
      { key: "rules", path: "/rules", icon: SlidersHorizontal, perm: "agents.configure", agent: "mithila" },
      { key: "products", path: "/products", icon: Package },
      { key: "dataPage", path: "/data", icon: Database, perm: "data.import" },
      { key: "models", path: "/models", icon: Cpu, perm: "models.manage" },
      { key: "lab", path: "/lab", icon: FlaskConical, perm: "models.manage" },
    ],
  },
  {
    key: "admin",
    items: [
      { key: "users", path: "/admin/users", icon: Users, perm: "users.read" },
      { key: "audit", path: "/admin/audit", icon: History, perm: "audit.read" },
      { key: "company", path: "/settings/company", icon: Building2, perm: "org.manage" },
      { key: "integrations", path: "/settings/integrations", icon: KeyRound, perm: "integrations.read" },
    ],
  },
];

export const ALL_ITEMS = NAV.flatMap((g) => g.items);

/** Agents by floor, top to bottom (PLAN.md §3), with the phase each one starts work. */
export const AGENTS: { key: string; phase: number }[] = [
  { key: "maya", phase: 5 },
  { key: "farhan", phase: 5 },
  { key: "rakib", phase: 4 },
  { key: "imran", phase: 3 },
  { key: "sadia", phase: 3 },
  { key: "arif", phase: 3 },
  { key: "mithila", phase: 2 },
  { key: "tanvir", phase: 2 },
  { key: "nadia", phase: 5 },
  { key: "rafi", phase: 2 },
  { key: "nusrat", phase: 3 },
  { key: "sentinel", phase: 2 },
];
