import { useData } from "./use";

/** "tenant" or "branch:<id>" choices for granting a role, limited to what the user can see. */
export function useScopes(): [string, string][] {
  const entities = useData<any[]>("/legal-entities");
  const branches = useData<any[]>("/branches");
  const warehouses = useData<any[]>("/warehouses");
  const registers = useData<any[]>("/registers");
  const list = (type: string, label: string, rows?: any[]) =>
    (rows ?? []).map((r): [string, string] => [`${type}:${r.id}`, `${label}: ${r.name}`]);
  return [
    ["tenant", "Whole business"],
    ...list("legal_entity", "Legal entity", entities.data),
    ...list("branch", "Branch", branches.data),
    ...list("warehouse", "Warehouse", warehouses.data),
    ...list("register", "Register", registers.data),
  ];
}

export function assignment(roleId: string, scope: string) {
  const [scope_type, scope_id = null] = scope.split(":");
  return { role_id: roleId, scope_type, scope_id };
}
