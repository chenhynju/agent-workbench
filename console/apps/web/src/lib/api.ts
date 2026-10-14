import axios from 'axios';

export const api = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || '/api/v1',
  withCredentials: true,
});

api.interceptors.request.use((config) => {
  // Browser authentication uses the HttpOnly session cookie.
  const orgId = typeof window !== 'undefined' ? localStorage.getItem('current_org_id') : null;
  if (orgId) {
    config.headers['x-organization-id'] = orgId;
  }
  return config;
});

api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401 && !err.config?.url?.startsWith('/auth/')) {
      if (typeof window !== 'undefined') {
        localStorage.removeItem('has_session');
        localStorage.removeItem('access_token');
        localStorage.removeItem('current_org_id');
        window.location.href = '/login';
      }
    }
    return Promise.reject(err);
  },
);
