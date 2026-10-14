export type GovernanceColumn = {
  name: string; logical_dtype: string; role: string; unit: string | null;
  definition: string | null; privacy: string; available_at: string; label_definition: string | null;
};

/** Structural schema contains nullable/precision/lineage; none are governance DTO fields. */
export function initialGovernanceFields(columns: readonly { name: string; logical_dtype: string }[]): GovernanceColumn[] {
  return columns.map(column => ({ name: column.name, logical_dtype: column.logical_dtype,
    role: 'unassigned', unit: null, definition: null, privacy: 'unreviewed',
    available_at: 'unknown', label_definition: null }));
}
