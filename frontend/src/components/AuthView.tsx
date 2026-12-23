import { useState, type FormEvent } from "react";
import { BookOpen, ShieldCheck, FileSearch, AlertCircle } from "lucide-react";
import { ApiClientError } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function AuthView() {
  const { login, register, sessionNotice, clearNotice } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const switchMode = (nextMode: "login" | "register") => {
    setMode(nextMode);
    setError(null);
    clearNotice();
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!email.trim() || !password) {
      setError("Please enter both your email and password.");
      return;
    }
    if (mode === "register" && password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        await register(email.trim(), password, fullName);
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.code === "RATE_LIMIT_EXCEEDED") {
          setError("Too many attempts. Please wait a minute before trying again.");
        } else {
          setError(err.message);
        }
      } else {
        setError("Unable to reach the ResearchPilot server. Check that the API is running.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-paper text-ink flex flex-col lg:flex-row">
      {/* Left Editorial Monograph Column */}
      <aside className="lg:w-[48%] border-b lg:border-b-0 lg:border-r border-rule px-6 py-10 sm:px-12 lg:px-16 lg:py-16 flex flex-col justify-between bg-sunken/45">
        <div className="max-w-lg animate-fade-slide">
          <div className="flex items-center gap-2.5 text-terracotta font-mono text-xs uppercase tracking-[0.18em] mb-6">
            <BookOpen className="w-4 h-4" aria-hidden="true" />
            <span>ResearchPilot Workbench</span>
          </div>

          <h1 className="font-serif text-4xl sm:text-5xl font-medium tracking-[-0.02em] leading-[1.12] text-ink mb-5">
            Every claim traced back to its exact page.
          </h1>
          <p className="text-ink-muted text-base sm:text-lg leading-relaxed mb-10">
            A private archival reading room for your research papers. Upload PDFs, Markdown, or
            notes, query across your library, and inspect verified source chunks side by side.
          </p>

          <dl className="space-y-5 border-t border-rule pt-8">
            <div className="flex items-start gap-3.5">
              <FileSearch className="w-5 h-5 text-verdigris shrink-0 mt-0.5" aria-hidden="true" />
              <div>
                <dt className="font-semibold text-sm text-ink">Server-Verified Citations</dt>
                <dd className="text-sm text-ink-muted mt-0.5">
                  Every inline <span className="font-mono text-xs">[Source N]</span> resolves to an
                  exact indexed chunk UUID, page number, and similarity score.
                </dd>
              </div>
            </div>
            <div className="flex items-start gap-3.5">
              <ShieldCheck className="w-5 h-5 text-verdigris shrink-0 mt-0.5" aria-hidden="true" />
              <div>
                <dt className="font-semibold text-sm text-ink">Strict Library Isolation</dt>
                <dd className="text-sm text-ink-muted mt-0.5">
                  Documents, embeddings, and research sessions are scoped exclusively to your
                  authenticated account.
                </dd>
              </div>
            </div>
          </dl>
        </div>

        <p className="mt-10 text-xs font-mono text-ink-muted">
          SUPPORTED FORMATS: .PDF (UP TO 50 PAGES) · .MD · .TXT · MAX 10 MB
        </p>
      </aside>

      {/* Right Auth Form Column */}
      <main className="flex-1 flex items-center justify-center px-6 py-12 sm:px-12">
        <div className="w-full max-w-md bg-surface border border-rule rounded-lg p-7 sm:p-9 shadow-[0_12px_32px_rgba(24,26,31,0.06)] animate-fade-slide">
          <div className="flex border-b border-rule mb-6" role="tablist" aria-label="Authentication">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => switchMode("login")}
              className={`pb-3 pr-5 text-sm font-semibold border-b-2 transition-colors cursor-pointer ${
                mode === "login"
                  ? "border-terracotta text-ink"
                  : "border-transparent text-ink-muted hover:text-ink"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => switchMode("register")}
              className={`pb-3 px-5 text-sm font-semibold border-b-2 transition-colors cursor-pointer ${
                mode === "register"
                  ? "border-terracotta text-ink"
                  : "border-transparent text-ink-muted hover:text-ink"
              }`}
            >
              Create Account
            </button>
          </div>

          <h2 className="font-serif text-2xl font-medium text-ink mb-1.5">
            {mode === "login" ? "Enter your reading room" : "Open a research account"}
          </h2>
          <p className="text-sm text-ink-muted mb-6">
            {mode === "login"
              ? "Sign in with your ResearchPilot credentials."
              : "Register with an email and an 8+ character password."}
          </p>

          {(sessionNotice || error) && (
            <div
              role="alert"
              className="mb-5 flex items-start gap-2.5 rounded-md border border-crimson/30 bg-crimson/5 px-3.5 py-2.5 text-sm text-crimson"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{error ?? sessionNotice}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            {mode === "register" && (
              <div>
                <label htmlFor="full-name" className="block text-sm font-medium text-ink mb-1.5">
                  Full Name <span className="text-ink-muted font-normal">(optional)</span>
                </label>
                <input
                  id="full-name"
                  type="text"
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Ada Lovelace"
                  className="w-full rounded-md border border-rule bg-paper/60 px-3.5 py-2.5 text-base text-ink placeholder:text-ink-muted/60 focus:bg-surface"
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-email" className="block text-sm font-medium text-ink mb-1.5">
                Email Address
              </label>
              <input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="researcher@university.edu"
                className="w-full rounded-md border border-rule bg-paper/60 px-3.5 py-2.5 text-base text-ink placeholder:text-ink-muted/60 focus:bg-surface"
              />
            </div>

            <div>
              <label htmlFor="auth-password" className="block text-sm font-medium text-ink mb-1.5">
                Password
              </label>
              <input
                id="auth-password"
                type="password"
                required
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "Minimum 8 characters" : "Enter your password"}
                className="w-full rounded-md border border-rule bg-paper/60 px-3.5 py-2.5 text-base text-ink placeholder:text-ink-muted/60 focus:bg-surface"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full mt-2 rounded-md bg-terracotta hover:bg-terracotta-hover disabled:opacity-50 text-white font-semibold text-sm py-3 px-4 transition-colors cursor-pointer"
            >
              {submitting
                ? mode === "login"
                  ? "Signing in..."
                  : "Creating account..."
                : mode === "login"
                  ? "Sign In"
                  : "Create Account & Enter"}
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}
