"""Desktop conversation window for the Final Expense chatbot."""

import re
import tkinter as tk
from queue import Empty, Queue
from threading import Thread
from tkinter import ttk

import requests

from final_expense_chatbot import INSTRUCTIONS, ask_groq, read_api_key
from core.conversation import recent_context


class ChatWindow:
    def __init__(self, root):
        self.root = root
        self.history = []
        self.results = Queue()
        self.waiting = False
        root.title("Final Expense Chat")
        root.geometry("700x600")
        root.minsize(390, 320)
        root.configure(bg="#f6f8f8")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        tk.Label(root, text="Final Expense Chat", font=("Segoe UI", 16, "bold"),
                 bg="#174941", fg="white", padx=22, pady=14, anchor="w").grid(sticky="ew")

        pane = tk.Frame(root, bg="#f6f8f8")
        pane.grid(row=1, column=0, sticky="nsew")
        self.log = tk.Text(pane, wrap="word", state="disabled", bg="#f6f8f8",
                           fg="#1b3231", relief="flat", padx=22, pady=14,
                           font=("Segoe UI", 12), cursor="arrow")
        scroll = ttk.Scrollbar(pane, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("strong", font=("Segoe UI", 12, "bold"))
        for tag, side, color in (("you", "right", "#185d52"), ("bot", "left", "#233d46")):
            self.log.tag_configure(tag, justify=side, foreground=color, spacing3=10)
            self.log.tag_configure(tag + "_name", justify=side, foreground=color,
                                   font=("Segoe UI", 10, "bold"), spacing1=6)

        self.status = tk.StringVar()
        tk.Label(root, textvariable=self.status, bg="#f6f8f8", fg="#51605f",
                 anchor="w", padx=22).grid(row=2, sticky="ew")
        composer = tk.Frame(root, bg="white", padx=16, pady=14)
        composer.grid(row=3, sticky="ew")
        composer.columnconfigure(0, weight=1)
        self.entry = ttk.Entry(composer, font=("Segoe UI", 12))
        self.entry.grid(row=0, column=0, sticky="ew", ipady=6)
        self.button = tk.Button(composer, text="Send", command=self.send, bg="#176659",
                                fg="white", font=("Segoe UI", 11, "bold"), relief="flat",
                                padx=18, pady=6)
        self.button.grid(row=0, column=1, padx=(10, 0))
        self.entry.bind("<Return>", self.send)
        self.entry.focus_set()

    def append(self, name, text, tag):
        self.log.configure(state="normal")
        self.log.insert("end", name + "\n", tag + "_name")
        if tag == "bot":
            for index, part in enumerate(re.split(r"\*\*(.+?)\*\*", text, flags=re.S)):
                self.log.insert("end", part, (tag, "strong") if index % 2 else (tag,))
            self.log.insert("end", "\n", tag)
        else:
            self.log.insert("end", text + "\n", tag)
        self.log.configure(state="disabled")
        self.log.see("end")

    def send(self, event=None):
        question = self.entry.get().strip()
        if self.waiting or not question:
            return
        key = read_api_key()
        if not key:
            self.status.set("Add your Groq API key to .env, then press Send.")
            return
        turn = {"role": "user", "content": question}
        messages = [{"role": "system", "content": INSTRUCTIONS}, *recent_context(self.history, turn["content"]), turn]
        self.append("You", question, "you")
        self.entry.delete(0, "end")
        self.button.configure(state="disabled")
        self.status.set("Replying…")
        self.waiting = True
        Thread(target=self.fetch, args=(key, messages), daemon=True).start()
        self.root.after(100, self.receive, turn)

    def fetch(self, key, messages):
        try:
            reply = ask_groq(key, messages)
        except requests.HTTPError as error:
            status = error.response.status_code
            if status == 401:
                message = "Please check the Groq key in .env and try again."
            elif status == 429:
                message = "Groq's usage limit was reached. Please try again later."
            else:
                message = f"Groq returned error {status}. Please try again."
            self.results.put((False, message))
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            self.results.put((False, "Could not get a reply. Check your connection and try again."))
        else:
            self.results.put((True, reply))

    def receive(self, turn):
        try:
            success, reply = self.results.get_nowait()
        except Empty:
            self.root.after(100, self.receive, turn)
            return
        if success:
            self.append("Bali Agent", reply, "bot")
            self.history.extend((turn, {"role": "assistant", "content": reply}))
        elif not self.entry.get():
            self.entry.insert(0, turn["content"])
        self.status.set("" if success else reply)
        self.waiting = False
        self.button.configure(state="normal")
        self.entry.focus_set()


if __name__ == "__main__":
    window = tk.Tk()
    ChatWindow(window)
    window.mainloop()
