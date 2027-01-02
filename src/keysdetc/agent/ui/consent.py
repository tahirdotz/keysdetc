"""First-run consent window (tkinter, stdlib). Returns the employee id or None if declined."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

CONSENT_VERSION = "2027-01-v2"
TEXT = Path(__file__).resolve().parent.parent / "consent_text.txt"


def ask_consent(default_id: str = "") -> Optional[str]:
    import tkinter as tk
    from tkinter import scrolledtext

    result: dict = {}
    root = tk.Tk()
    root.title("KeySDetc - consent")
    root.geometry("680x640")
    root.attributes("-topmost", True)

    box = scrolledtext.ScrolledText(root, wrap="word", font=("Segoe UI", 10), padx=10, pady=10)
    box.insert("1.0", TEXT.read_text(encoding="utf-8"))
    box.configure(state="disabled")
    box.pack(fill="both", expand=True, padx=10, pady=(10, 4))

    row = tk.Frame(root)
    row.pack(fill="x", padx=12, pady=4)
    tk.Label(row, text="Your employee ID:").pack(side="left")
    emp = tk.StringVar(value=default_id)
    tk.Entry(row, textvariable=emp, width=24).pack(side="left", padx=8)

    agreed = tk.BooleanVar(value=False)
    tk.Checkbutton(root, text="I have read the above and I agree to take part.", variable=agreed,
                   command=lambda: refresh()).pack(anchor="w", padx=12)

    buttons = tk.Frame(root)
    buttons.pack(fill="x", padx=12, pady=10)

    def accept() -> None:
        result["id"] = emp.get().strip()
        root.destroy()

    ok = tk.Button(buttons, text="I agree", width=14, state="disabled", command=accept)
    ok.pack(side="right")
    tk.Button(buttons, text="No, thanks", width=14, command=root.destroy).pack(side="right", padx=8)

    def refresh(*_a) -> None:
        ok.configure(state="normal" if agreed.get() and emp.get().strip() else "disabled")

    emp.trace_add("write", refresh)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    return result.get("id") or None
