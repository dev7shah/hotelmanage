import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useRef, type ReactNode } from "react";

interface ResponsiveSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}

export function ResponsiveSheet({
  open,
  onOpenChange,
  title,
  description,
  children,
}: ResponsiveSheetProps) {
  const opener = useRef<HTMLElement | null>(null);

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-zinc-950/35 backdrop-blur-[1px]" />
        <Dialog.Content
          {...(!description ? { "aria-describedby": undefined } : {})}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
          }}
          onCloseAutoFocus={(event) => {
            // Status changes can move the card to another column and replace its DOM node.
            const target = opener.current?.isConnected
              ? opener.current
              : opener.current?.id ? document.getElementById(opener.current.id) : null;
            if (target && target.getClientRects().length > 0) {
              event.preventDefault();
              target.focus();
            }
          }}
          className={
            // Bottom sheet on phone/tablet (< lg), right side panel on desktop (>= lg)
            "fixed z-50 flex flex-col bg-white shadow-xl outline-none border-[#E6E4DE] " +
            "inset-x-0 bottom-0 max-h-[88dvh] rounded-t-2xl border-t " +
            "lg:inset-y-0 lg:right-0 lg:left-auto lg:w-full lg:max-w-[440px] lg:max-h-none lg:rounded-none lg:border-t-0 lg:border-l"
          }
        >
          {/* Mobile drag handle indicator */}
          <div className="flex justify-center pt-2.5 pb-1 lg:hidden" aria-hidden="true">
            <div className="h-1 w-10 rounded-full bg-zinc-300" />
          </div>

          <div className="flex items-start justify-between gap-3 border-b border-[#E6E4DE] px-5 py-3.5">
            <div className="min-w-0">
              <Dialog.Title className="text-base font-semibold text-zinc-900">
                {title}
              </Dialog.Title>
              {description ? (
                <Dialog.Description className="mt-0.5 text-xs text-zinc-500">
                  {description}
                </Dialog.Description>
              ) : null}
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close room details"
                className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
