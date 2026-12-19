import { useState, type FormEvent } from "react";
import { ShieldCheck, Lock, AlertCircle, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";

export function LoginPage() {
  const { login, authStatus, authError, refreshAuth } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!username.trim() || !password) {
      setError("Enter both username and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const displayError = error ?? authError;
  const accountsMissing = authStatus !== null && !authStatus.accounts_configured;

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F4F8F9] p-4">
      <div className="w-full max-w-md rounded-2xl border border-[#dce8eb] bg-white p-8 shadow-sm">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#202B46] text-[#5CE1E6]">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-[#202B46]">SafeGuard AI</h1>
            <p className="text-xs text-muted-foreground">Operator Authentication Required</p>
          </div>
        </div>

        {accountsMissing && (
          <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <p className="font-semibold">Operator accounts are not provisioned</p>
            <p className="mt-1">
              Configure <code className="font-mono">AUTH_SECRET_KEY</code> and{" "}
              <code className="font-mono">AUTH_USERS_JSON</code> on the backend server before signing in.
            </p>
          </div>
        )}

        {displayError && (
          <div className="mb-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{displayError}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="login-username">Operator Username</Label>
            <Input
              id="login-username"
              type="text"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={submitting || accountsMissing}
              placeholder="Enter username"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="login-password">Password</Label>
            <Input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting || accountsMissing}
              placeholder="Enter password"
            />
          </div>

          <Button
            type="submit"
            disabled={submitting || accountsMissing}
            className="w-full bg-[#202B46] text-white hover:bg-[#1a233a]"
          >
            {submitting ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Signing in...
              </>
            ) : (
              <>
                <Lock className="mr-2 h-4 w-4" />
                Sign In
              </>
            )}
          </Button>
        </form>

        <div className="mt-5 flex items-center justify-between text-[11px] text-muted-foreground">
          <span>Monitored worker records are not login accounts.</span>
          <button
            type="button"
            onClick={() => void refreshAuth()}
            className="font-medium text-[#18827E] hover:underline cursor-pointer"
          >
            Retry
          </button>
        </div>
      </div>
    </div>
  );
}
