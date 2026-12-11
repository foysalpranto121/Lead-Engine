import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound, MoreHorizontal, Search, UserCheck, UserX, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Avatar, Badge, Card, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtDateTime, fmtRelative } from "@/lib/format";
import { useMe, usePerm, useToastError } from "@/lib/hooks";
import type { Role, User } from "@/lib/types";

const ROLES: Role[] = ["user", "supervisor", "admin"];
const STATUS_TONE = { active: "success", pending: "warning", rejected: "danger", disabled: "neutral" } as const;

export function UsersPage() {
  const { t } = useTranslation();
  const can = usePerm();
  const manage = can("users.manage");
  const [tab, setTab] = useState<"pending" | "members" | null>(null);
  const all = useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/users") });
  const users = all.data ?? [];
  const pending = users.filter((u) => u.status === "pending");
  const members = users.filter((u) => u.status !== "pending" && u.status !== "rejected");
  // Open on the requests tab when someone is waiting, until the admin picks a tab.
  const current = tab ?? (manage && pending.length ? "pending" : "members");

  return (
    <>
      <PageHeader title={t("users.title")} subtitle={t("users.subtitle")} />
      {all.isLoading ? (
        <Spinner />
      ) : (
        <Tabs
          value={current}
          onValueChange={(v) => setTab(v as "pending" | "members")}
          tabs={[
            { value: "members", label: t("users.membersTab") },
            ...(manage ? [{ value: "pending", label: t("users.pendingTab", { count: pending.length }) }] : []),
          ]}
        >
          <TabPanel value="members">
            <MembersTable users={members} everyone={users} manage={manage} />
          </TabPanel>
          {manage && (
            <TabPanel value="pending">
              <PendingList users={pending} supervisors={members.filter((u) => u.status === "active" && u.role !== "user")} />
            </TabPanel>
          )}
        </Tabs>
      )}
    </>
  );
}

function PendingList({ users, supervisors }: { users: User[]; supervisors: User[] }) {
  const { t } = useTranslation();
  if (!users.length) {
    return (
      <Card>
        <EmptyState icon={<UserCheck />} title={t("users.noPending")} />
      </Card>
    );
  }
  return (
    <div className="space-y-3">
      {users.map((u) => (
        <PendingCard key={u.id} user={u} supervisors={supervisors} />
      ))}
    </div>
  );
}

function PendingCard({ user, supervisors }: { user: User; supervisors: User[] }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [role, setRole] = useState<Role>("user");
  const [supervisor, setSupervisor] = useState("");
  const done = () => qc.invalidateQueries({ queryKey: ["users"] });
  const approve = useMutation({
    mutationFn: () => api.post(`/users/${user.id}/approve`, { role, supervisor_id: supervisor ? Number(supervisor) : null }),
    onSuccess: () => {
      toast.success(t("users.approved", { name: user.full_name }));
      void done();
    },
    onError: toastError,
  });
  const reject = useMutation({
    mutationFn: () => api.post(`/users/${user.id}/reject`, {}),
    onSuccess: () => {
      toast(t("users.rejected"));
      void done();
    },
    onError: toastError,
  });

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start gap-4">
        <Avatar name={user.full_name} size={44} />
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{user.full_name}</p>
          <p className="text-sm text-muted">
            {user.email}
            {user.phone ? ` · ${user.phone}` : ""}
            {user.title ? ` · ${user.title}` : ""}
          </p>
          {user.request_note && <p className="mt-2 rounded-lg bg-surface-2 px-3 py-2 text-sm">“{user.request_note}”</p>}
          <p className="mt-2 text-xs text-muted">{t("users.requestedAt", { when: fmtRelative(user.created_at) })}</p>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-border pt-4">
        <Field label={t("users.approveAs")} className="w-44">
          {(id) => (
            <Select id={id} value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {t(`roles.${r}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("users.supervisor")} className="w-52">
          {(id) => (
            <Select id={id} value={supervisor} onChange={(e) => setSupervisor(e.target.value)} disabled={role === "admin"}>
              <option value="">{t("users.noSupervisor")}</option>
              {supervisors.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.full_name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <p className="mb-2.5 flex-1 text-xs text-muted">{t(`roles.${role}Desc`)}</p>
        <div className="flex gap-2">
          <Button variant="danger-ghost" onClick={() => reject.mutate()} loading={reject.isPending}>
            <X /> {t("users.reject")}
          </Button>
          <Button onClick={() => approve.mutate()} loading={approve.isPending}>
            <Check /> {t("users.approve")}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function MembersTable({ users, everyone, manage }: { users: User[]; everyone: User[]; manage: boolean }) {
  const { t } = useTranslation();
  const { data: me } = useMe();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [q, setQ] = useState("");
  const [confirmEl, ask] = useConfirm();
  const [resetLink, setResetLink] = useState<{ name: string; url: string; expires_at: string } | null>(null);
  const byId = new Map(everyone.map((u) => [u.id, u]));
  const supervisors = users.filter((u) => u.status === "active" && u.role !== "user");
  const refresh = () => qc.invalidateQueries({ queryKey: ["users"] });

  const call = (fn: () => Promise<unknown>, ok?: string) =>
    fn()
      .then(() => {
        if (ok) toast.success(ok);
        return refresh();
      })
      .catch(toastError);

  const needle = q.trim().toLowerCase();
  const shown = needle ? users.filter((u) => u.full_name.toLowerCase().includes(needle) || u.email.toLowerCase().includes(needle)) : users;

  return (
    <Card>
      <div className="border-b border-border p-4">
        <div className="relative max-w-xs">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("users.searchPlaceholder")} className="pl-9" />
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border text-left text-xs text-muted">
              <th className="px-5 py-3 font-medium">{t("users.colName")}</th>
              <th className="px-3 py-3 font-medium">{t("users.colRole")}</th>
              <th className="px-3 py-3 font-medium">{t("users.colSupervisor")}</th>
              <th className="px-3 py-3 font-medium">{t("users.colStatus")}</th>
              <th className="px-3 py-3 font-medium">{t("users.colLastLogin")}</th>
              <th className="w-12" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {shown.map((u) => {
              const self = u.id === me?.user.id;
              const locked = self || u.is_org_owner || !manage;
              const sup = u.supervisor_id ? byId.get(u.supervisor_id) : null;
              return (
                <tr key={u.id} className="hover:bg-surface-2/50">
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-3">
                      <Avatar name={u.full_name} src={u.avatar_url} size={34} />
                      <div className="min-w-0">
                        <p className="flex items-center gap-1.5 font-medium">
                          <span className="truncate">{u.full_name}</span>
                          {self && <span className="text-xs font-normal text-muted">({t("common.you")})</span>}
                          {u.is_org_owner && <Badge tone="live">{t("common.owner")}</Badge>}
                        </p>
                        <p className="truncate text-xs text-muted">{u.title ? `${u.title} · ` : ""}{u.email}</p>
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3">
                    {locked ? (
                      <Badge tone={u.role === "admin" ? "primary" : "neutral"}>{t(`roles.${u.role}`)}</Badge>
                    ) : (
                      <Select
                        aria-label={t("users.colRole")}
                        value={u.role}
                        className="h-8 w-36 text-xs"
                        onChange={(e) => call(() => api.patch(`/users/${u.id}`, { role: e.target.value }), t("users.roleChanged"))}
                      >
                        {ROLES.map((r) => (
                          <option key={r} value={r}>
                            {t(`roles.${r}`)}
                          </option>
                        ))}
                      </Select>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    {locked || u.role === "admin" ? (
                      <span className="text-muted">{sup?.full_name ?? "—"}</span>
                    ) : (
                      <Select
                        aria-label={t("users.colSupervisor")}
                        value={u.supervisor_id ?? ""}
                        className="h-8 w-40 text-xs"
                        onChange={(e) =>
                          call(
                            () =>
                              api.patch(
                                `/users/${u.id}`,
                                e.target.value ? { supervisor_id: Number(e.target.value) } : { clear_supervisor: true },
                              ),
                            t("users.updated"),
                          )
                        }
                      >
                        <option value="">{t("users.noSupervisor")}</option>
                        {supervisors
                          .filter((s) => s.id !== u.id)
                          .map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.full_name}
                            </option>
                          ))}
                      </Select>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    <Badge tone={STATUS_TONE[u.status]}>{t(`status.${u.status}`)}</Badge>
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap text-muted">{u.last_login_at ? fmtRelative(u.last_login_at) : t("common.never")}</td>
                  <td className="px-3 py-3 text-right">
                    {!locked && (
                      <Menu>
                        <MenuTrigger asChild>
                          <Button variant="ghost" size="icon" aria-label="…">
                            <MoreHorizontal />
                          </Button>
                        </MenuTrigger>
                        <MenuContent>
                          <MenuLabel>{u.full_name}</MenuLabel>
                          <MenuSeparator />
                          {u.status === "active" && (
                            <MenuItem
                              onSelect={() =>
                                api
                                  .post<{ url: string; expires_at: string }>(`/users/${u.id}/reset-link`)
                                  .then((r) => setResetLink({ name: u.full_name, ...r }))
                                  .catch(toastError)
                              }
                            >
                              <KeyRound /> {t("users.resetLink")}
                            </MenuItem>
                          )}
                          {u.status === "active" ? (
                            <MenuItem
                              danger
                              onSelect={() =>
                                ask(t("users.confirmDeactivate", { name: u.full_name }), () =>
                                  call(() => api.post(`/users/${u.id}/deactivate`), t("users.updated")),
                                )
                              }
                            >
                              <UserX /> {t("users.deactivate")}
                            </MenuItem>
                          ) : (
                            <MenuItem onSelect={() => call(() => api.post(`/users/${u.id}/reactivate`), t("users.updated"))}>
                              <UserCheck /> {t("users.reactivate")}
                            </MenuItem>
                          )}
                        </MenuContent>
                      </Menu>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {confirmEl}
      <Dialog
        open={!!resetLink}
        onOpenChange={(o) => !o && setResetLink(null)}
        title={t("users.resetLink")}
        description={resetLink && t("users.resetLinkBody", { name: resetLink.name })}
        footer={
          <Button
            onClick={() =>
              resetLink && navigator.clipboard.writeText(resetLink.url).then(() => toast.success(t("common.copied")))
            }
          >
            <Copy /> {t("common.copy")}
          </Button>
        }
      >
        {resetLink && (
          <div className="space-y-2">
            <code className="block rounded-lg bg-surface-2 p-3 font-mono text-xs break-all">{resetLink.url}</code>
            <p className="text-xs text-muted">{t("users.resetLinkExpires", { when: fmtDateTime(resetLink.expires_at) })}</p>
          </div>
        )}
      </Dialog>
    </Card>
  );
}
