import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
const TOKEN_STORAGE_KEY = 'dd_ops_session_token';
export const SESSION_EXPIRED_KEY = 'dd_ops_session_expired';

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

let memoryToken: string | null = null;
let onUnauthorizedCallback: (() => void) | null = null;

export function setAuthToken(token: string | null): void {
  memoryToken = token;
  if (token) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getAuthToken(): string | null {
  if (memoryToken) return memoryToken;
  const stored = sessionStorage.getItem(TOKEN_STORAGE_KEY);
  if (stored) {
    memoryToken = stored;
  }
  return memoryToken;
}

export function registerUnauthorizedHandler(cb: () => void): void {
  onUnauthorizedCallback = cb;
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = getAuthToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  if (!config.headers['X-Request-ID']) {
    config.headers['X-Request-ID'] =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `req-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<{ detail?: string }>) => {
    const config = error.config as (InternalAxiosRequestConfig & { _retryCount?: number }) | undefined;
    const status = error.response?.status;

    if (status === 401 && !config?.url?.includes('/auth/login')) {
      sessionStorage.setItem(SESSION_EXPIRED_KEY, '1');
      setAuthToken(null);
      if (onUnauthorizedCallback) {
        onUnauthorizedCallback();
      }
    }

    // Retry GET requests once on transient 502/503/network errors
    const isTransient = !status || status === 502 || status === 503;
    if (config && config.method?.toLowerCase() === 'get' && isTransient && (config._retryCount ?? 0) < 1) {
      config._retryCount = (config._retryCount ?? 0) + 1;
      await new Promise((r) => setTimeout(r, 400));
      return apiClient.request(config);
    }

    const message = !error.response
      ? `Cannot connect to backend API (${API_BASE_URL}). Verify the backend server is running.`
      : error.response?.data?.detail || error.message || 'Request failed';
    return Promise.reject(new Error(message));
  }
);
