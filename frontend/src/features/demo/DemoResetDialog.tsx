import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, RotateCcw, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, resetDemoData } from "@/lib/api";

interface DemoResetDialogProps {
  onResetComplete?: () => void;
  triggerLabel?: string;
  triggerVariant?: "outline" | "secondary";
}

export function DemoResetDialog({
  onResetComplete,
  triggerLabel = "Reset demo",
  triggerVariant = "outline",
}: DemoResetDialogProps) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const resetMutation = useMutation({
    mutationFn: resetDemoData,
    onSuccess: async () => {
      setErrorMsg(null);
      setOpen(false);
      onResetComplete?.();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["rooms"] }),
        queryClient.invalidateQueries({ queryKey: ["room"] }),
        queryClient.invalidateQueries({ queryKey: ["cleaners"] }),
        queryClient.invalidateQueries({ queryKey: ["guest-requests"] }),
      ]);
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to reset demo data.");
    },
  });

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!resetMutation.isPending) {
          setErrorMsg(null);
          setOpen(next);
        }
      }}
    >
      <Dialog.Trigger asChild>
        <Button variant={triggerVariant} size="sm" className="min-h-10 shrink-0">
          <RotateCcw className="h-3.5 w-3.5" />
          <span>{triggerLabel}</span>
        </Button>
      </Dialog.Trigger>

      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-zinc-950/40 backdrop-blur-[1px]" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-[#E6E4DE] bg-white p-5 shadow-xl outline-none">
          <div className="flex items-start justify-between gap-3">
            <div>
              <Dialog.Title className="text-base font-semibold text-zinc-900">
                Reset demo data?
              </Dialog.Title>
              <Dialog.Description className="mt-1.5 text-xs leading-relaxed text-zinc-600">
                This restores the initial 10 fictional rooms (101–110), 4 staff members, turnover
                tasks, and sample guest requests. Any changes made during this session will be
                cleared.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close reset dialog"
                disabled={resetMutation.isPending}
                className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900 disabled:opacity-50"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          {errorMsg ? (
            <div
              role="alert"
              className="mt-3 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          ) : null}

          <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button
              variant="outline"
              size="md"
              disabled={resetMutation.isPending}
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              size="md"
              disabled={resetMutation.isPending}
              onClick={() => resetMutation.mutate()}
            >
              <RotateCcw className="h-4 w-4" />
              {resetMutation.isPending ? "Resetting..." : "Confirm reset"}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
