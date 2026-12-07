export type Role = 'ADMIN' | 'OPERATOR' | 'DEPARTMENT_OFFICER' | 'ANALYST' | 'CITIZEN';

export interface AuthUser {
  username: string;
  role: Role;
  scopes: string[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  role: Role;
  username: string;
}

export interface PaginatedResponse<T> {
  total: number;
  skip: number;
  limit: number;
  items: T[];
}

export interface OpsOverview {
  grievances: {
    total: number;
    open: number;
    resolved: number;
    emergency_escalations: number;
  };
  calls: {
    total: number;
    successful: number;
  };
  sms: {
    total: number;
    by_status: Record<string, number>;
    opted_out_contacts: number;
    webhook_events: number;
  };
  breakdowns: {
    by_department: Record<string, number>;
    by_language: Record<string, number>;
  };
  recent_activity: {
    complaints: Array<{
      id: number;
      session_id: string | null;
      department: string;
      urgency: string | null;
      status: string;
      created_at: string | null;
    }>;
    sms: Array<{
      id: number;
      ticket_id: string;
      status: string;
      to_number: string;
      created_at: string | null;
    }>;
  };
  integrations: Record<string, string>;
}

export interface ComplaintRecord {
  id: number;
  session_id: string | null;
  phone_number: string | null;
  issue: string;
  summary: string | null;
  department: string;
  category: string | null;
  language: string | null;
  urgency: string | null;
  urgency_score: number | null;
  emotion: string | null;
  status: string;
  vulgarity_detected: boolean;
  created_at: string | null;
}

export interface SmsHistoryItem {
  id: number;
  ticket_id: string;
  session_id: string | null;
  to_number: string;
  message_sid: string | null;
  status: string;
  error_code: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ContactConsentItem {
  id: number;
  phone_number: string;
  opted_in: boolean;
  opted_out: boolean;
  opt_out_reason: string | null;
  updated_at: string | null;
}

export interface UserRecord {
  id: number;
  username: string;
  role: Role;
  is_active: boolean;
  created_at: string | null;
}

export interface AuditLogItem {
  id: number;
  request_id: string | null;
  actor: string | null;
  role: string | null;
  action: string;
  resource: string | null;
  status_code: number | null;
  details: string | null;
  created_at: string | null;
}

export interface SendTicketSmsResponse {
  success: boolean;
  to: string;
  ticket_id: string;
  body: string;
  qr_link?: string | null;
  media_url?: string | null;
  status: string;
  sid?: string | null;
  detail?: string | null;
}
