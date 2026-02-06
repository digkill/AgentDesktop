"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { LogOut, Play, Square } from "lucide-react";
import { api, AuditLog, Role, Run, Task, User } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

type StreamState = {
  status: string;
  report: string;
  output: string;
};

export default function DashboardPage() {
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [audit, setAudit] = useState<AuditLog[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [stream, setStream] = useState<StreamState>({ status: "", report: "", output: "" });
  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<Role>("viewer");
  const [error, setError] = useState("");
  const router = useRouter();

  const selectedRun = useMemo(() => runs.find((x) => x.id === selectedRunId) ?? null, [runs, selectedRunId]);
  const canOperate = currentUser?.role === "admin" || currentUser?.role === "operator";
  const isAdmin = currentUser?.role === "admin";

  async function load() {
    try {
      const me = await api.me();
      setCurrentUser(me);

      const baseRequests: Promise<unknown>[] = [api.tasks(), api.runs()];
      const [taskData, runData] = (await Promise.all(baseRequests)) as [Task[], Run[]];
      setTasks(taskData);
      setRuns(runData);
      if (!selectedRunId && runData.length) {
        setSelectedRunId(runData[0].id);
      }

      if (me.role === "admin") {
        const [usersData, auditData] = await Promise.all([api.users(), api.audit()]);
        setUsers(usersData);
        setAudit(auditData);
      } else {
        setUsers([]);
        setAudit([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load");
      router.replace("/login");
    }
  }

  useEffect(() => {
    load();
    const id = setInterval(() => load(), 5000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!selectedRunId) return;
    setStream({ status: "", report: "", output: "" });
    const ws = new WebSocket(api.wsUrl(selectedRunId));
    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data) as { type: string; data?: string; status?: string; report?: string };
      if (msg.type === "chunk" && msg.data) {
        setStream((prev) => ({ ...prev, output: prev.output + msg.data }));
      }
      if (msg.type === "status") {
        setStream((prev) => ({
          ...prev,
          status: msg.status ?? prev.status,
          report: msg.report ?? prev.report
        }));
      }
    };
    ws.onerror = () => setError("WebSocket stream error");
    ws.onclose = () => load();
    return () => ws.close();
  }, [selectedRunId]);

  async function createTask() {
    setError("");
    if (!canOperate || !title.trim() || !prompt.trim()) return;
    try {
      await api.createTask(title, prompt);
      setTitle("");
      setPrompt("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Task creation failed");
    }
  }

  async function startTask(taskId: number) {
    setError("");
    if (!canOperate) return;
    try {
      const run = await api.startTask(taskId);
      setSelectedRunId(run.id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Task start failed");
    }
  }

  async function stopRun(runId: number) {
    setError("");
    if (!canOperate) return;
    try {
      await api.stopRun(runId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Stop failed");
    }
  }

  async function createUser() {
    setError("");
    if (!isAdmin || !newUsername || !newPassword) return;
    try {
      await api.createUser(newUsername, newPassword, newRole);
      setNewUsername("");
      setNewPassword("");
      setNewRole("viewer");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "User creation failed");
    }
  }

  async function logout() {
    await api.logout().catch(() => {});
    router.replace("/login");
  }

  return (
    <main className="mx-auto max-w-7xl p-6">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Agent Control Panel</h1>
          <p className="text-sm text-slate-600">
            User: {currentUser?.username ?? "..."} | Role: {currentUser?.role ?? "..."} | Tenant ID:{" "}
            {currentUser?.tenant_id ?? "..."}
          </p>
        </div>
        <Button variant="secondary" onClick={logout}>
          <LogOut className="mr-2 h-4 w-4" />
          Logout
        </Button>
      </div>

      {error ? <p className="mb-4 text-sm text-red-600">{error}</p> : null}

      <div className="grid gap-4 md:grid-cols-3">
        <Card className="space-y-3 md:col-span-1">
          <h2 className="font-medium">New Task</h2>
          <Input placeholder="Task title" value={title} onChange={(e) => setTitle(e.target.value)} />
          <Textarea placeholder="Prompt for interpreter" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
          <Button disabled={!canOperate} onClick={createTask}>
            Create
          </Button>
          {!canOperate ? <p className="text-xs text-slate-500">Viewer role cannot create tasks.</p> : null}
        </Card>

        <Card className="space-y-3 md:col-span-1">
          <h2 className="font-medium">Tasks</h2>
          <div className="max-h-80 space-y-2 overflow-auto">
            {tasks.map((task) => (
              <div key={task.id} className="rounded-md border border-border p-2">
                <div className="text-sm font-medium">{task.title}</div>
                <div className="mb-2 text-xs text-slate-500">{task.status}</div>
                <Button className="h-8 px-3" disabled={!canOperate} onClick={() => startTask(task.id)}>
                  <Play className="mr-1 h-3.5 w-3.5" />
                  Start
                </Button>
              </div>
            ))}
          </div>
        </Card>

        <Card className="space-y-3 md:col-span-1">
          <h2 className="font-medium">Runs</h2>
          <div className="max-h-80 space-y-2 overflow-auto">
            {runs.map((run) => (
              <button
                key={run.id}
                className={`w-full rounded-md border p-2 text-left ${
                  selectedRunId === run.id ? "border-blue-500 bg-blue-50" : "border-border bg-white"
                }`}
                onClick={() => setSelectedRunId(run.id)}
              >
                <div className="text-sm font-medium">Run #{run.id}</div>
                <div className="text-xs text-slate-500">{run.status}</div>
                {(run.status === "running" || run.status === "queued") && canOperate ? (
                  <Button
                    variant="destructive"
                    className="mt-2 h-8 px-3"
                    onClick={(e) => {
                      e.stopPropagation();
                      stopRun(run.id);
                    }}
                  >
                    <Square className="mr-1 h-3.5 w-3.5" />
                    Stop
                  </Button>
                ) : null}
              </button>
            ))}
          </div>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Card className="h-[420px] overflow-auto">
          <h3 className="mb-2 font-medium">Live Output {selectedRun ? `(Run #${selectedRun.id})` : ""}</h3>
          <pre className="whitespace-pre-wrap text-xs">{stream.output || "No data yet."}</pre>
        </Card>
        <Card className="h-[420px] overflow-auto">
          <h3 className="mb-2 font-medium">Report</h3>
          <p className="mb-2 text-sm text-slate-600">Status: {stream.status || selectedRun?.status || "unknown"}</p>
          <pre className="whitespace-pre-wrap text-xs">{stream.report || selectedRun?.report || "No report yet."}</pre>
        </Card>
      </div>

      {isAdmin ? (
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <Card className="space-y-3">
            <h2 className="font-medium">Create Tenant User</h2>
            <Input placeholder="Username" value={newUsername} onChange={(e) => setNewUsername(e.target.value)} />
            <Input
              type="password"
              placeholder="Password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
            <select
              className="w-full rounded-md border border-input bg-white px-3 py-2 text-sm"
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as Role)}
            >
              <option value="viewer">viewer</option>
              <option value="operator">operator</option>
              <option value="admin">admin</option>
            </select>
            <Button onClick={createUser}>Create User</Button>
            <div className="max-h-56 overflow-auto rounded-md border border-border">
              {users.map((u) => (
                <div key={u.id} className="border-b border-border px-3 py-2 text-sm last:border-b-0">
                  #{u.id} {u.username} ({u.role})
                </div>
              ))}
            </div>
          </Card>

          <Card className="space-y-3">
            <h2 className="font-medium">Audit Trail</h2>
            <div className="max-h-80 overflow-auto rounded-md border border-border">
              {audit.map((a) => (
                <div key={a.id} className="border-b border-border px-3 py-2 text-xs last:border-b-0">
                  <div>
                    {a.created_at} | actor={a.actor_id ?? "system"} | {a.action}
                  </div>
                  <div className="text-slate-500">
                    {a.entity_type}:{a.entity_id ?? "-"}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      ) : null}
    </main>
  );
}
