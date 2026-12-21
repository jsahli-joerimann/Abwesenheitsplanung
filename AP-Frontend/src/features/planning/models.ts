export const absenceDisplay = {
  PF: { label: 'Provisorische Ferien', background: '#548235', foreground: '#000000' },
  F: { label: 'Genehmigte Ferien', background: '#A9D18E', foreground: '#18261a' },
  HF: { label: 'Halber Ferientag', background: '#E6DAB8', foreground: '#2d2517' },
  UK: { label: 'Krankheit / Unfall', background: '#FFC000', foreground: '#302103' },
  KS: { label: 'Kurs / Schulung', background: '#FF9966', foreground: '#341b15' },
  UA: { label: 'Überzeitabbau', background: '#FCE4D6', foreground: '#37251d' },
  FT: { label: 'Feiertag', background: '#FFFF00', foreground: '#262600' },
} as const

export type AbsenceCode = keyof typeof absenceDisplay
export const baseAbsenceRevision = 0

export interface EmployeePlanning {
  employee_number: string
  first_name: string
  last_name: string
  company: string
  department: string
  location: string
  absences: Partial<Record<string, AbsenceCode>>
  manual_absence_revisions: Partial<Record<string, number>>
  editable: boolean
  unavailable_days: string[]
  partial_days: string[]
}

export interface PlanningData {
  calendar_start: string
  calendar_end: string
  days: string[]
  employees: EmployeePlanning[]
  site_absences: Record<string, Partial<Record<string, 'F' | 'FT'>>>
}
