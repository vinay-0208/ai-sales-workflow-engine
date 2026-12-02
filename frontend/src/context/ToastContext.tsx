import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { AlertTriangle, CheckCircle2, Info, ShieldAlert, X } from "lucide-react";

export type ToastTone = "success" | "error" | "warning" | "info";

interface ToastItem {
  id: string;
  tone: ToastTone;
  title: string;
  message?: string;
}

interface ToastContextValue {
  notify: (tone: ToastTone, title: string, message?: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const TONE_STYLES: Record<
  ToastTone,
  { border: string; bg: string; iconColor: string; textColor: string }
> = {
  success: {
    border: "border-emerald-200",
    bg: "bg-emerald-50",
    iconColor: "text-emerald-700",
    textColor: "text-emerald-950",
  },
  error: {
    border: "border-red-200",
    bg: "bg-red-50",
    iconColor: "text-red-700",
    textColor: "text-red-950",
  },
  warning: {
    border: "border-amber-300",
    bg: "bg-amber-50",
    iconColor: "text-amber-700",
    textColor: "text-amber-950",
  },
  info: {
    border: "border-blue-200",
    bg: "bg-blue-50",
    iconColor: "text-blue-700",
    textColor: "text-blue-950",
  },
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const notify = useCallback(
    (tone: ToastTone, title: string, message?: string) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev.slice(-3), { id, tone, title, message }]);
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((item) => item.id !== id));
      }, 6500);
    },
    []
  );

  const value = useMemo(() => ({ notify }), [notify]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        aria-label="Notifications"
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-full max-w-md flex-col gap-2"
      >
        {toasts.map((toast) => {
          const style = TONE_STYLES[toast.tone];
          const Icon =
            toast.tone === "success"
              ? CheckCircle2
              : toast.tone === "error"
                ? ShieldAlert
                : toast.tone === "warning"
                  ? AlertTriangle
                  : Info;

          return (
            <div
              key={toast.id}
              role="status"
              className={`pointer-events-auto flex items-start gap-3 rounded-lg border px-4 py-3 shadow-lg ${style.border} ${style.bg} ${style.textColor}`}
            >
              <Icon
                aria-hidden="true"
                className={`mt-0.5 h-5 w-5 shrink-0 ${style.iconColor}`}
              />
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-semibold leading-snug">{toast.title}</p>
                {toast.message && (
                  <p className="mt-0.5 text-xs leading-relaxed opacity-90 break-words">
                    {toast.message}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(toast.id)}
                aria-label="Dismiss notification"
                className="rounded p-1 opacity-70 transition-opacity hover:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
              >
                <X aria-hidden="true" className="h-4 w-4" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used within ToastProvider");
  }
  return ctx;
}
