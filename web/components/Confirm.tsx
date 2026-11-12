"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Button } from "./Button";

export function Confirm({ open, title, message, confirmText = "Delete", onConfirm, onCancel }: {
  open: boolean; title: string; message: string; confirmText?: string; onConfirm: () => void; onCancel: () => void;
}) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-40 grid place-items-center bg-black/60" onClick={onCancel}
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}
          onKeyDown={(e) => e.key === "Escape" && onCancel()}>
          <motion.div className="glass w-[380px] rounded-card p-6" onClick={(e) => e.stopPropagation()}
            initial={{ scale: 0.95, y: 8 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.97 }} transition={{ duration: 0.15 }}>
            <h2 className="text-[18px] font-bold">{title}</h2>
            <p className="mt-2 text-muted">{message}</p>
            <div className="mt-5 flex justify-end gap-2">
              <Button onClick={onCancel}>Cancel</Button>
              <Button kind="danger" autoFocus onClick={onConfirm}>{confirmText}</Button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
