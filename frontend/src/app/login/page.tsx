'use client';

import { useState } from 'react';
import { login } from '@/lib/api';

function safeNextPath(): string {
  const next = new URLSearchParams(window.location.search).get('next') || '/';
  // Resolve like the browser would ("//x", "/\\x" become other hosts) and
  // only follow it if it stays on this origin.
  try {
    const target = new URL(next, window.location.origin);
    if (target.origin !== window.location.origin) return '/';
    // Absolute URL: a bare pathname like "//evil.example" would be re-read
    // as protocol-relative.
    return target.href;
  } catch {
    return '/';
  }
}

export default function LoginPage() {
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await login(password);
      window.location.href = safeNextPath();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Nie udało się zalogować.');
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <form
        onSubmit={onSubmit}
        className="w-full max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-sm ring-1 ring-slate-200"
      >
        <h1 className="text-xl font-semibold text-slate-900">HolidaysHunter</h1>
        <label className="block space-y-1">
          <span className="text-sm text-slate-600">Hasło</span>
          <input
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 focus:border-sky-500 focus:outline-none"
          />
        </label>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <button
          type="submit"
          disabled={loading || !password}
          className="w-full rounded-lg bg-sky-600 px-3 py-2 font-medium text-white disabled:opacity-50"
        >
          {loading ? 'Logowanie…' : 'Zaloguj'}
        </button>
      </form>
    </main>
  );
}
