import { lazy, type ComponentType } from "react";
import { createBrowserRouter, Navigate } from "react-router";

import { AppShell } from "@/components/layout/AppShell";
import { GuestOnly, RequireAuth, RequirePerm, RequireSetup } from "@/components/layout/guards";
import { ALL_ITEMS } from "@/lib/nav";
import { LoginPage } from "@/pages/auth/LoginPage";
import { ForgotPasswordPage, ResetPasswordPage, SetupPasswordPage } from "@/pages/auth/PasswordPages";
import { RequestAccessPage } from "@/pages/auth/RequestAccessPage";
import { Setup2faPage } from "@/pages/auth/Setup2faPage";
import { ComingSoonPage, NotFoundPage } from "@/pages/SimplePages";


/** Each page is its own download, fetched the first time it is opened (the shell and login load at once). */
function lazyPage<K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) {
  return lazy(() => load().then((m) => ({ default: m[name] })));
}

const AuditPage = lazyPage(() => import("@/pages/admin/AuditPage"), "AuditPage");
const ModelLabPage = lazyPage(() => import("@/pages/agents/ModelLabPage"), "ModelLabPage");
const ModelsPage = lazyPage(() => import("@/pages/agents/ModelsPage"), "ModelsPage");
const PenthousePage = lazyPage(() => import("@/pages/agents/PenthousePage"), "PenthousePage");
const TowerPage = lazyPage(() => import("@/pages/agents/TowerPage"), "TowerPage");
const WorkflowPage = lazyPage(() => import("@/pages/agents/WorkflowPage"), "WorkflowPage");
const UsersPage = lazyPage(() => import("@/pages/admin/UsersPage"), "UsersPage");
const HomePage = lazyPage(() => import("@/pages/HomePage"), "HomePage");
const InsightsPage = lazyPage(() => import("@/pages/InsightsPage"), "InsightsPage");
const ProfilePage = lazyPage(() => import("@/pages/ProfilePage"), "ProfilePage");
const CompanyPage = lazyPage(() => import("@/pages/settings/CompanyPage"), "CompanyPage");
const IntegrationsPage = lazyPage(() => import("@/pages/settings/IntegrationsPage"), "IntegrationsPage");
const CallsPage = lazyPage(() => import("@/pages/calls/CallsPage"), "CallsPage");
const RulesPage = lazyPage(() => import("@/pages/CatalogPages"), "RulesPage");
const SourcesPage = lazyPage(() => import("@/pages/CatalogPages"), "SourcesPage");
const TemplatesPage = lazyPage(() => import("@/pages/CatalogPages"), "TemplatesPage");
const DataPage = lazyPage(() => import("@/pages/DataPage"), "DataPage");
const LeadsPage = lazyPage(() => import("@/pages/leads/LeadsPage"), "LeadsPage");
const PipelinePage = lazyPage(() => import("@/pages/leads/PipelinePage"), "PipelinePage");
const ApprovalsPage = lazyPage(() => import("@/pages/outreach/ApprovalsPage"), "ApprovalsPage");
const InboxPage = lazyPage(() => import("@/pages/outreach/InboxPage"), "InboxPage");
const SequencesPage = lazyPage(() => import("@/pages/outreach/SequencesPage"), "SequencesPage");
const WhatsAppPage = lazyPage(() => import("@/pages/outreach/WhatsAppPage"), "WhatsAppPage");
const ProductsPage = lazyPage(() => import("@/pages/ProductsPage"), "ProductsPage");

/** Modules from later phases: each gets its own route now, showing what is coming. */
const soonRoutes = ALL_ITEMS.filter((i) => i.phase).map((item) => ({
  path: item.path.slice(1),
  element: item.perm ? (
    <RequirePerm perm={item.perm}>
      <ComingSoonPage item={item} />
    </RequirePerm>
  ) : (
    <ComingSoonPage item={item} />
  ),
}));

export const router = createBrowserRouter([
  {
    element: <GuestOnly />,
    children: [
      { path: "/login", element: <LoginPage /> },
      { path: "/request-access", element: <RequestAccessPage /> },
      { path: "/forgot-password", element: <ForgotPasswordPage /> },
    ],
  },
  // Reachable signed in or out: the link comes from an Admin or an email.
  { path: "/reset-password", element: <ResetPasswordPage /> },
  { path: "/setup/password", element: <RequireSetup step="password" />, children: [{ index: true, element: <SetupPasswordPage /> }] },
  { path: "/setup/2fa", element: <RequireSetup step="2fa" />, children: [{ index: true, element: <Setup2faPage /> }] },
  {
    element: <RequireAuth />,
    children: [
      {
        path: "/",
        element: <AppShell />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "tower", element: <TowerPage />, handle: { wide: true } },
          { path: "workflow", element: <RequirePerm perm="agents.control"><WorkflowPage /></RequirePerm>, handle: { wide: true } },
          { path: "models", element: <RequirePerm perm="models.manage"><ModelsPage /></RequirePerm> },
          { path: "lab", element: <RequirePerm perm="models.manage"><ModelLabPage /></RequirePerm>, handle: { wide: true } },
          { path: "penthouse", element: <PenthousePage />, handle: { wide: true } },
          { path: "insights", element: <RequirePerm perm="insights.read"><InsightsPage /></RequirePerm>, handle: { wide: true } },
          { path: "profile", element: <ProfilePage /> },
          { path: "admin/users", element: <RequirePerm perm="users.read"><UsersPage /></RequirePerm> },
          { path: "admin/audit", element: <RequirePerm perm="audit.read"><AuditPage /></RequirePerm> },
          { path: "settings", element: <Navigate to="/settings/company" replace /> },
          { path: "settings/company", element: <RequirePerm perm="org.manage"><CompanyPage /></RequirePerm> },
          { path: "settings/integrations", element: <RequirePerm perm="integrations.read"><IntegrationsPage /></RequirePerm> },
          { path: "leads", element: <LeadsPage />, handle: { wide: true } },
          { path: "pipeline", element: <PipelinePage />, handle: { wide: true } },
          { path: "calls", element: <RequirePerm perm="calls.log"><CallsPage /></RequirePerm> },
          { path: "whatsapp", element: <RequirePerm perm="inbox.reply"><WhatsAppPage /></RequirePerm> },
          { path: "approvals", element: <RequirePerm perm="outreach.approve"><ApprovalsPage /></RequirePerm>, handle: { wide: true } },
          { path: "inbox", element: <RequirePerm perm="inbox.reply"><InboxPage /></RequirePerm>, handle: { wide: true } },
          { path: "sequences", element: <RequirePerm perm="outreach.approve"><SequencesPage /></RequirePerm> },
          { path: "products", element: <ProductsPage /> },
          { path: "data", element: <RequirePerm perm="data.import"><DataPage /></RequirePerm> },
          { path: "sources", element: <RequirePerm perm="agents.configure"><SourcesPage /></RequirePerm> },
          { path: "templates", element: <RequirePerm perm="agents.configure"><TemplatesPage /></RequirePerm> },
          { path: "email-studio", element: <Navigate to="/templates?tab=material" replace /> },
          { path: "rules", element: <RequirePerm perm="agents.configure"><RulesPage /></RequirePerm> },
          ...soonRoutes,
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
]);
