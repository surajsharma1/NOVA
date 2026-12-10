"use client";
import { useState } from "react";
import { Button } from "@/components/Button";
import { inputCls } from "@/components/ui";
import { Modal } from "./Modal";

export function NameDialog({ title, initial = "", action, onSubmit, onClose }: { title: string; initial?: string; action: string; onSubmit: (name: string) => void; onClose: () => void }) {
  const [name, setName] = useState(initial);
  return (
    <Modal title={title} onClose={onClose}>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); if (name.trim()) onSubmit(name.trim()); }}>
        <input className={inputCls} autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-label="Name" maxLength={255} />
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" type="submit" disabled={!name.trim()}>{action}</Button></div>
      </form>
    </Modal>
  );
}
