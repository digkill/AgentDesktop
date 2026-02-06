const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Role = "admin" | "operator" | "viewer";

export type User = {
  id: number;
  tenant_id: number;
  username: string;
  role: Role;
};

export type Task = {
  id: number;
  tenant_id: number;
  owner_id: number;
  title: string;
  prompt: string;
  status: string;
  created_at: string;
};

export type Run = {
  id: number;
  tenant_id: number;
  task_id: number;
  status: string;
  celery_task_id: string | null;
  started_at: string;
  finished_at: string | null;
  report: string | null;
};

export type AuditLog = {
  id: number;
  tenant_id: number;
  actor_id: number | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
};

async function refreshSession(): Promise<boolean> {
  const res = await fetch(`${API_URL}/api/auth/refresh`, {
    method: "POST",
    credentials: "include"
  });
  return res.ok;
}

async function request<T>(path: string, init?: RequestInit, canRetry = true): Promise<T> {
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(init?.headers ?? {})
  };

  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers,
    credentials: "include"
  });

  if (res.status === 401 && canRetry && !path.startsWith("/api/auth/")) {
    const refreshed = await refreshSession();
    if (refreshed) {
      return request<T>(path, init, false);
    }
  }

  if (!res.ok) {
    const msg = await res.text();
    throw new Error(msg || `Request failed: ${res.status}`);
  }

  return (await res.json()) as T;
}

export const api = {
  login: (tenant: string, username: string, password: string) =>
    request<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ tenant, username, password })
    }),
  logout: () =>
    request<{ message: string }>("/api/auth/logout", {
      method: "POST"
    }),
  me: () => request<User>("/api/me"),
  users: () => request<User[]>("/api/users"),
  createUser: (username: string, password: string, role: Role) =>
    request<User>("/api/users", {
      method: "POST",
      body: JSON.stringify({ username, password, role })
    }),
  tasks: () => request<Task[]>("/api/tasks"),
  createTask: (title: string, prompt: string) =>
    request<Task>("/api/tasks", {
      method: "POST",
      body: JSON.stringify({ title, prompt })
    }),
  startTask: (taskId: number) =>
    request<Run>(`/api/tasks/${taskId}/start`, {
      method: "POST"
    }),
  runs: () => request<Run[]>("/api/runs"),
  stopRun: (runId: number) =>
    request<Run>(`/api/runs/${runId}/stop`, {
      method: "POST"
    }),
  audit: () => request<AuditLog[]>("/api/audit"),
  wsUrl: (runId: number) => `${API_URL.replace(/^http/, "ws")}/ws/runs/${runId}`
};
