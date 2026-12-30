export interface RetainedHeatingIncident {
  faultId: string;
  incidentId: string;
  installation: string;
  room?: string;
}

export function isHeatingFaultId(value: unknown): value is string {
  return typeof value === 'string' && /^Heating[A-Za-z]{1,60}$/.test(value);
}

export function decodeRetainedHeatingRows(value: unknown, faultId?: string): RetainedHeatingIncident[] {
  if (!Array.isArray(value)) return [];
  return value.slice(0, 32).flatMap(raw => {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return [];
    const row = raw as Record<string, unknown>;
    if (
      !isHeatingFaultId(row.fault_id) ||
      (faultId && row.fault_id !== faultId) ||
      typeof row.incident_id !== 'string' ||
      !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(row.incident_id) ||
      typeof row.installation !== 'string' ||
      !/^[A-Za-z][A-Za-z0-9]{0,127}$/.test(row.installation)
    )
      return [];
    return [
      {
        faultId: row.fault_id,
        incidentId: row.incident_id,
        installation: row.installation,
        room: typeof row.room === 'string' && /^[A-Za-z][A-Za-z0-9]{0,127}$/.test(row.room) ? row.room : undefined,
      },
    ];
  });
}
