import { apiRequest } from "./api";

export type ImportRepository = {
  id: number;
  full_name: string;
  default_branch: string;
  archived: boolean;
};

export async function discoverRepositories(signal?: AbortSignal) {
  const repositories = new Map<number, ImportRepository>();
  for (let page = 1; ; page++) {
    const result = await apiRequest<{items: ImportRepository[]; more: boolean}>(
      `/api/reports/repositories?for_import=true&page=${page}`, { signal },
    );
    for (const repository of result.items) repositories.set(repository.id, repository);
    if (!result.more) return Array.from(repositories.values());
  }
}

export type ImportSite = { id: string; name: string; accountId: string; repository?: string };

export async function discoverSites(signal?: AbortSignal) {
  const connection = await apiRequest<{saved: boolean; team: string}>("/api/reports/vercel/connection", { signal });
  if (!connection.saved) return [];
  return apiRequest<ImportSite[]>("/api/reports/vercel/projects?team=" + encodeURIComponent(connection.team), { signal });
}
