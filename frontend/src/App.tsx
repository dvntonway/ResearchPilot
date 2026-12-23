import { AuthProvider, useAuth } from "./context/AuthContext";
import { AuthView } from "./components/AuthView";
import { Workbench } from "./components/Workbench";

function AppShell() {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-screen bg-paper flex items-center justify-center">
        <p className="font-mono text-xs uppercase tracking-[0.16em] text-ink-muted">
          Restoring session...
        </p>
      </div>
    );
  }

  return user ? <Workbench /> : <AuthView />;
}

export default function App() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}
