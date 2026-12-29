import calendar
import logging
import os
import queue
import shutil
import sys
import threading
import uuid
from datetime import date, datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
os.chdir(ROOT)

from app_store import Store, save_bom, save_config, validate_input
from login import login
from main import load_config, parse_input_to_dict, process_sn_or_panel_sn


class DatePickerDialog(tk.Toplevel):
    def __init__(self, parent, initial_date, title):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result = None

        if isinstance(initial_date, date):
            self.selected_date = initial_date
        else:
            try:
                self.selected_date = datetime.strptime(initial_date, "%Y-%m-%d").date()
            except (TypeError, ValueError):
                self.selected_date = date.today()
        self.display_date = self.selected_date.replace(day=1)

        header = ttk.Frame(self, padding=8)
        header.pack(fill="x")
        self.previous_year_button = ttk.Button(header, text="<<", width=3, command=self.previous_year)
        self.previous_year_button.pack(side="left")
        self.previous_month_button = ttk.Button(header, text="<", width=3, command=self.previous_month)
        self.previous_month_button.pack(side="left")
        self.month_label = ttk.Label(header, width=16, anchor="center")
        self.month_label.pack(side="left", expand=True)
        self.next_year_button = ttk.Button(header, text=">>", width=3, command=self.next_year)
        self.next_year_button.pack(side="right")
        self.next_month_button = ttk.Button(header, text=">", width=3, command=self.next_month)
        self.next_month_button.pack(side="right")

        calendar_frame = ttk.Frame(self, padding=(8, 0, 8, 8))
        calendar_frame.pack()
        for column, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            ttk.Label(calendar_frame, text=name, width=4, anchor="center").grid(
                row=0, column=column, padx=1, pady=2
            )

        self.day_buttons = []
        for row in range(6):
            for column in range(7):
                button = ttk.Button(calendar_frame, width=4)
                button.grid(row=row + 1, column=column, padx=1, pady=1)
                self.day_buttons.append(button)

        footer = ttk.Frame(self, padding=(8, 0, 8, 8))
        footer.pack(fill="x")
        ttk.Button(footer, text="Today", command=self.select_today).pack(side="left")
        ttk.Button(footer, text="Cancel", command=self.destroy).pack(side="right")

        self.render_calendar()
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.bind("<Escape>", lambda event: self.destroy())
        self.wait_window()

    def previous_year(self):
        self.display_date = self.display_date.replace(year=self.display_date.year - 1)
        self.render_calendar()

    def next_year(self):
        self.display_date = self.display_date.replace(year=self.display_date.year + 1)
        self.render_calendar()

    def previous_month(self):
        if self.display_date.month == 1:
            self.display_date = self.display_date.replace(year=self.display_date.year - 1, month=12)
        else:
            self.display_date = self.display_date.replace(month=self.display_date.month - 1)
        self.render_calendar()

    def next_month(self):
        if self.display_date.month == 12:
            self.display_date = self.display_date.replace(year=self.display_date.year + 1, month=1)
        else:
            self.display_date = self.display_date.replace(month=self.display_date.month + 1)
        self.render_calendar()

    def select_today(self):
        self.result = date.today()
        self.destroy()

    def select_day(self, selected_date):
        self.result = selected_date
        self.destroy()

    def render_calendar(self):
        self.month_label.config(text=self.display_date.strftime("%B %Y"))
        year, month = self.display_date.year, self.display_date.month
        self.previous_year_button.config(state="disabled" if year == date.min.year else "normal")
        self.next_year_button.config(state="disabled" if year == date.max.year else "normal")
        self.previous_month_button.config(state="disabled" if (year, month) == (1, 1) else "normal")
        self.next_month_button.config(state="disabled" if (year, month) == (9999, 12) else "normal")
        first_weekday, days_in_month = calendar.monthrange(year, month)

        for index, button in enumerate(self.day_buttons):
            day_number = index - first_weekday + 1
            if 1 <= day_number <= days_in_month:
                selected_date = self.display_date.replace(day=day_number)
                button.config(
                    text=str(day_number),
                    state="normal",
                    command=lambda value=selected_date: self.select_day(value),
                )
            else:
                button.config(text="", state="disabled", command=None)


class Application:
    def __init__(self, root):
        self.root = root
        self.root.title("BOM / SN PVS")

        # Tự động điều chỉnh kích thước và căn giữa màn hình
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()

        window_width = int(screen_width * 0.8)
        window_height = int(screen_height * 0.8)

        x = (screen_width - window_width) // 2
        y = (screen_height - window_height) // 2

        self.root.geometry(f"{window_width}x{window_height}+{x}+{y}")

        # Giữ nguyên logic hiện tại
        self.store = Store(ROOT / "app_history.sqlite3")
        self.config = load_config(str(ROOT / "config.json"))
        self.logger = logging.getLogger("bom_app")

        handler = RotatingFileHandler(
            ROOT / "app_debug.log",
            maxBytes=5_000_000,
            backupCount=3,
            encoding="utf-8"
        )

        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        )

        self.logger.addHandler(handler)
        self.logger.setLevel(logging.INFO)

        self.events = queue.Queue()
        self.session = None
        self.username = None
        self.busy = False
        self.history_rows = {}

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_login()
        self.root.after(100, self.poll_events)


    def clear(self):
        for child in self.root.winfo_children():
            child.destroy()

    def show_login(self):
        self.clear()
        frame = ttk.Frame(self.root, padding=30)
        frame.pack(expand=True)
        ttk.Label(frame, text="SFIS Login", font=("Segoe UI", 18)).grid(
            row=0, column=0, columnspan=2, pady=15
        )
        ttk.Label(frame, text="Username").grid(row=1, column=0, sticky="w", pady=5)
        username = ttk.Entry(frame, width=35)
        username.grid(row=1, column=1, pady=5)
        ttk.Label(frame, text="Password").grid(row=2, column=0, sticky="w", pady=5)
        password = ttk.Entry(frame, width=35, show="*")
        password.grid(row=2, column=1, pady=5)
        self.login_status = ttk.Label(frame, text="")
        self.login_status.grid(row=4, column=0, columnspan=2)

        def submit():
            if self.busy:
                return
            user, secret = username.get().strip(), password.get()
            password.delete(0, tk.END)
            if not user or not secret:
                messagebox.showerror("Login", "Please enter your username and password.")
                return
            self.login_status.config(text="Logging in...")
            self.start_worker(self.login_worker, user, secret)

        login_button = ttk.Button(frame, text="Login", command=submit)
        login_button.grid(row=3, column=0, columnspan=2, pady=12)
        for widget in (username, password, login_button):
            widget.bind("<Return>", lambda event: submit())
        username.focus_set()

    def login_worker(self, username, password):
        try:
            session = login(username, password)
        except Exception as exc:
            self.store.event(username, "login_failed", type(exc).__name__)
            self.logger.warning("SFIS login failed for user %s: %s", username, type(exc).__name__)
            self.events.put(("login_failed", None))
        else:
            try:
                self.store.event(username, "login", "Logged in using the current SFIS checks.")
            except Exception:
                session.close()
                raise
            self.events.put(("login_success", (username, session)))

    def show_application(self):
        self.clear()
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text=f"User: {self.username}").pack(side="left")
        ttk.Button(top, text="Logout", command=self.logout).pack(side="right")
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=5)
        self.run_tab = ttk.Frame(self.tabs, padding=10)
        self.history_tab = ttk.Frame(self.tabs, padding=10)
        self.bom_tab = ttk.Frame(self.tabs, padding=10)
        for tab, label in (
            (self.run_tab, "Run comparison"),
            (self.history_tab, "SN history"),
            (self.bom_tab, "BOM and configuration"),
        ):
            self.tabs.add(tab, text=label)
        self.build_run_tab()
        self.build_history_tab()
        self.build_bom_tab()
        self.refresh_history()

    def build_run_tab(self):
        ttk.Label(
            self.run_tab,
            text="One entry per line: [D/N] Line Model Lane SN (e.g. LANE 1 or A1)",
        ).pack(anchor="w")
        dates = ttk.Frame(self.run_tab)
        dates.pack(anchor="w", pady=5)
        today = date.today()
        ttk.Label(dates, text="From date (YYYY-MM-DD):").pack(side="left")
        self.from_date_entry = ttk.Entry(dates, width=12)
        self.from_date_entry.insert(0, (today - timedelta(days=1)).isoformat())
        self.from_date_entry.pack(side="left", padx=(5, 15))
        ttk.Button(
            dates,
            text="Select",
            command=lambda: self.choose_date(self.from_date_entry, "Select From Date"),
        ).pack(side="left", padx=(5, 15))
        ttk.Label(dates, text="To date (YYYY-MM-DD):").pack(side="left")
        self.to_date_entry = ttk.Entry(dates, width=12)
        self.to_date_entry.insert(0, today.isoformat())
        self.to_date_entry.pack(side="left", padx=5)
        ttk.Button(
            dates,
            text="Select",
            command=lambda: self.choose_date(self.to_date_entry, "Select To Date"),
        ).pack(side="left", padx=(5, 0))
        ttk.Label(self.run_tab, text=f"Output folder: {ROOT / 'output'}").pack(anchor="w")
        ttk.Label(self.run_tab, text="Files are saved under <date>\\SMT1 or <date>\\SMT2. Matching names are overwritten.").pack(anchor="w")
        ttk.Label(self.run_tab, text=f"Downloaded SFIS files: {ROOT / 'downloads'}").pack(anchor="w")
        folders = ttk.Frame(self.run_tab)
        folders.pack(anchor="w")
        ttk.Button(folders, text="Open output folder", command=lambda: self.open_folder(ROOT / "output")).pack(side="left")
        ttk.Button(folders, text="Open downloads folder", command=lambda: self.open_folder(ROOT / "downloads")).pack(side="left", padx=5)
        ttk.Button(folders, text="Delete downloaded files", command=self.delete_downloads).pack(side="left")
        self.input_text = tk.Text(self.run_tab, height=10, wrap="none")
        self.input_text.pack(fill="both", expand=True, pady=8)
        ttk.Button(self.run_tab, text="Start processing", command=self.run).pack(anchor="w")
        self.progress = ttk.Progressbar(self.run_tab, maximum=100)
        self.progress.pack(fill="x", pady=8)
        self.run_status = ttk.Label(self.run_tab, text="")
        self.run_status.pack(anchor="w")
        ttk.Label(self.run_tab, text="Processing steps (current run only)").pack(anchor="w")
        self.run_output = tk.Text(self.run_tab, height=10, state="disabled")
        self.run_output.pack(fill="both", expand=True, pady=8)

    def make_table(self, parent, columns, **options):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=5)
        tree = ttk.Treeview(frame, columns=columns, show="headings", **options)
        vertical = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return tree

    def build_history_tab(self):
        columns = ("id", "created_at", "sn", "status", "output_file", "error")
        self.history_tree = self.make_table(self.history_tab, columns)
        headings = ("ID", "Time", "SN", "Status", "File", "Error")
        for column, heading in zip(columns, headings):
            self.history_tree.heading(column, text=heading)
            self.history_tree.column(column, width=120 if column != "output_file" else 300)
        self.history_tree.bind("<Double-1>", lambda event: self.open_output())
        buttons = ttk.Frame(self.history_tab)
        buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="Refresh", command=self.refresh_history).pack(side="left")
        ttk.Button(buttons, text="Open file", command=self.open_output).pack(side="left", padx=5)
        ttk.Button(buttons, text="Save file as...", command=self.save_output).pack(side="left")
        ttk.Label(self.history_tab, text="Showing the latest 500 runs; overwritten results cannot be opened from history.").pack(anchor="w")

    def build_bom_tab(self):
        ttk.Label(self.bom_tab, text="Model and family configuration").pack(anchor="w")
        self.config_tree = self.make_table(self.bom_tab, ("model", "family"), height=12)
        self.config_tree.heading("model", text="Model")
        self.config_tree.heading("family", text="Family")
        self.config_tree.bind("<<TreeviewSelect>>", self.select_config)
        config_form = ttk.Frame(self.bom_tab)
        config_form.pack(fill="x", pady=5)
        ttk.Label(config_form, text="Model").grid(row=0, column=0, padx=5)
        self.config_model = ttk.Entry(config_form, width=25)
        self.config_model.grid(row=0, column=1, padx=5)
        ttk.Label(config_form, text="Family").grid(row=0, column=2, padx=5)
        self.config_family = ttk.Entry(config_form, width=25)
        self.config_family.grid(row=0, column=3, padx=5)
        ttk.Button(config_form, text="Add / update", command=self.update_config).grid(row=0, column=4, padx=5)
        ttk.Button(config_form, text="Delete selected", command=self.delete_config).grid(row=0, column=5, padx=5)
        form = ttk.Frame(self.bom_tab)
        form.pack(fill="x")
        ttk.Label(form, text="Model").grid(row=0, column=0, padx=5)
        self.bom_model = ttk.Combobox(form, values=list(self.config), state="readonly", width=25)
        self.bom_model.grid(row=0, column=1, padx=5)
        if self.config:
            self.bom_model.current(0)
        ttk.Label(form, text="Stage").grid(row=0, column=2, padx=5)
        self.bom_stage = ttk.Combobox(form, values=("SMT1", "SMT2"), state="readonly", width=10)
        self.bom_stage.current(0)
        self.bom_stage.grid(row=0, column=3, padx=5)
        ttk.Button(form, text="Select and update BOM .xls", command=self.upload_bom).grid(
            row=0, column=4, padx=5
        )
        ttk.Label(self.bom_tab, text="SMT1: <model>A2.xls; SMT2: <model>A1.xls").pack(anchor="w", pady=5)
        self.refresh_config()

    def start_worker(self, function, *args):
        self.busy = True

        def work():
            try:
                function(*args)
            except Exception as exc:
                self.events.put(("error", f"{type(exc).__name__}: {exc}"))
            finally:
                self.events.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def poll_events(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "login_success":
                    self.username, self.session = data
                    self.show_application()
                elif kind == "login_failed":
                    self.login_status.config(text="")
                    messagebox.showerror("Login", "SFIS login failed. Check your username, password, and connection.")
                elif kind == "step":
                    sn, step, status = data
                    self.run_status.config(text=f"{sn}: {step} - {status}")
                    self.append_run_output(f"{sn}: {step} - {status}")
                elif kind == "progress":
                    index, total, text = data
                    self.progress["value"] = index * 100 / total
                    self.run_status.config(text=f"Processed {index}/{total}")
                    self.append_run_output(text)
                elif kind == "summary":
                    succeeded, failed = data
                    self.run_status.config(text=f"Completed: {len(succeeded)} succeeded, {len(failed)} failed")
                    lines = ["", "Run summary", f"Succeeded ({len(succeeded)}):"]
                    lines.extend(f"  {sn}: {output}" for sn, output in succeeded)
                    if not succeeded:
                        lines.append("  (none)")
                    lines.append(f"Failed ({len(failed)}):")
                    lines.extend(f"  {sn}" for sn in failed)
                    if not failed:
                        lines.append("  (none)")
                    self.append_run_output("\n".join(lines))
                elif kind == "error":
                    messagebox.showerror("Error", data)
                elif kind == "done":
                    self.busy = False
                    if self.session is not None:
                        self.refresh_history()
        except queue.Empty:
            pass
        self.root.after(100, self.poll_events)

    def append_run_output(self, text):
        self.run_output.config(state="normal")
        self.run_output.insert("end", text + "\n")
        self.run_output.see("end")
        self.run_output.config(state="disabled")

    def run(self):
        if self.busy:
            messagebox.showinfo("Processing", "Please wait for the current task to finish.")
            return
        from_text = self.from_date_entry.get().strip()
        to_text = self.to_date_entry.get().strip()
        try:
            from_date = datetime.strptime(from_text, "%Y-%m-%d").date()
            to_date = datetime.strptime(to_text, "%Y-%m-%d").date()
            if from_date.isoformat() != from_text or to_date.isoformat() != to_text:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid date", "Enter both dates in YYYY-MM-DD format.")
            return
        if from_date > to_date:
            messagebox.showerror("Invalid date", "From date must not be later than to date.")
            return
        raw_data = self.input_text.get("1.0", "end")
        errors = validate_input(raw_data, self.config)
        if errors:
            self.store.event(self.username, "input_invalid", f"{len(errors)} input validation errors.")
            messagebox.showerror("Invalid input", "\n".join(errors))
            return
        try:
            inputs = parse_input_to_dict(
                raw_data, self.config, output_dir=str(ROOT / "output"),
                from_date=from_date.strftime("%Y%m%d"), to_date=to_date.strftime("%Y%m%d"),
            )
        except (OSError, ValueError) as exc:
            messagebox.showerror("Error", str(exc))
            return
        self.run_output.config(state="normal")
        self.run_output.delete("1.0", "end")
        self.run_output.config(state="disabled")
        self.progress["value"] = 0
        self.start_worker(self.run_worker, inputs, self.username, self.session)

    def run_worker(self, inputs, username, session):
        self.store.event(username, "run_started", f"{len(inputs)} SN.")
        succeeded, failed = [], []
        for index, (sn, values) in enumerate(inputs.items(), 1):
            run_id = self.store.start(username, sn)
            output = Path(values["output_file"])
            temporary = output.with_name(f"~{output.stem}_{uuid.uuid4().hex}{output.suffix}")
            current_step = None

            def report_step(step, status):
                nonlocal current_step
                current_step = step if status == "running" else None
                self.events.put(("step", (sn, step, status)))

            try:
                report_step("Check BOM", "running")
                bom = ROOT / "templates" / "BOM" / (values["bom_path"] + ".xls")
                if not bom.is_file():
                    raise FileNotFoundError(f"BOM not found: {bom.name}")
                report_step("Check BOM", "success")
                try:
                    process_sn_or_panel_sn(
                        input=sn, bom_path=values["bom_path"], output_file=str(temporary),
                        session=session, progress_callback=report_step,
                        from_date=values["from_date"], to_date=values["today"],
                    )
                    report_step("Save output", "running")
                    os.replace(temporary, output)
                    report_step("Save output", "success")
                finally:
                    if temporary.exists():
                        temporary.unlink()
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                if current_step:
                    report_step(current_step, "failed")
                self.logger.exception("Processing failed for user %s, SN %s", username, sn)
                self.store.finish(run_id, "failed", error=error)
                self.store.event(username, "sn_failed", f"{sn}: {error}")
                failed.append(sn)
                text = f"{sn}: Failed - {error}"
            else:
                self.store.finish(run_id, "success", output_file=str(output))
                self.store.event(username, "sn_success", f"{sn}: {output.name}")
                succeeded.append((sn, str(output)))
                text = f"{sn}: Success - {output}"
            self.events.put(("progress", (index, len(inputs), text)))
        self.events.put(("summary", (succeeded, failed)))

    def refresh_history(self):
        self.history_tree.delete(*self.history_tree.get_children())
        self.history_rows = {}
        for row in self.store.history(self.username):
            self.history_rows[str(row["id"])] = row
            status = "success (overwritten)" if row["superseded"] else row["status"]
            self.history_tree.insert("", "end", iid=str(row["id"]), values=(
                row["id"], row["created_at"], row["sn"], status,
                row["output_file"] or "", row["error"] or "",
            ))

    def refresh_config(self):
        self.config_tree.delete(*self.config_tree.get_children())
        for model, family in self.config.items():
            self.config_tree.insert("", "end", values=(model, family))
        selected = self.bom_model.get()
        self.bom_model.config(values=list(self.config))
        if selected not in self.config:
            self.bom_model.set(next(iter(self.config), ""))

    def select_config(self, event):
        selected = self.config_tree.selection()
        if not selected:
            return
        model, family = self.config_tree.item(selected[0], "values")
        self.config_model.delete(0, tk.END)
        self.config_model.insert(0, model)
        self.config_family.delete(0, tk.END)
        self.config_family.insert(0, family)

    def choose_date(self, date_entry, title):
        dialog = DatePickerDialog(self.root, date_entry.get().strip(), title)
        if dialog.result:
            if date_entry is self.to_date_entry:
                try:
                    from_date = datetime.strptime(
                        self.from_date_entry.get().strip(), "%Y-%m-%d"
                    ).date()
                except ValueError:
                    messagebox.showerror("Invalid date", "Enter From date in YYYY-MM-DD format.")
                    return
                if dialog.result <= from_date:
                    if dialog.result == date.min:
                        messagebox.showerror("Invalid date", "To date must be later than 0001-01-01.")
                        return
                    self.from_date_entry.delete(0, tk.END)
                    self.from_date_entry.insert(0, (dialog.result - timedelta(days=1)).isoformat())
            if date_entry is self.from_date_entry:
                try:
                    to_date = datetime.strptime(
                        self.to_date_entry.get().strip(), "%Y-%m-%d"
                    ).date()
                except ValueError:
                    messagebox.showerror("Invalid date", "Enter To date in YYYY-MM-DD format.")
                    return
                if dialog.result >= to_date:
                    if dialog.result == date.max:
                        messagebox.showerror("Invalid date", "From date must be earlier than 9999-12-31.")
                        return
                    self.to_date_entry.delete(0, tk.END)
                    self.to_date_entry.insert(0, (dialog.result + timedelta(days=1)).isoformat())
                    
            date_entry.delete(0, tk.END)
            date_entry.insert(0, dialog.result.isoformat())

    def update_config(self):
        if self.busy:
            messagebox.showinfo("Processing", "Cannot change configuration while processing.")
            return
        model, family = self.config_model.get().strip(), self.config_family.get().strip()
        updated = dict(self.config)
        updated[model] = family
        try:
            save_config(ROOT / "config.json", updated)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Configuration", str(exc))
            return
        self.config = updated
        self.refresh_config()
        self.store.event(self.username, "config_updated", f"{model}: {family}")
        messagebox.showinfo("Configuration", "Configuration saved.")

    def delete_config(self):
        if self.busy:
            messagebox.showinfo("Processing", "Cannot change configuration while processing.")
            return
        selected = self.config_tree.selection()
        if not selected:
            messagebox.showerror("Configuration", "Please select a model to delete.")
            return
        model = self.config_tree.item(selected[0], "values")[0]
        if not messagebox.askyesno("Delete model", f"Remove {model} from the configuration?"):
            return
        updated = dict(self.config)
        del updated[model]
        try:
            save_config(ROOT / "config.json", updated)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Configuration", str(exc))
            return
        self.config = updated
        self.refresh_config()
        self.store.event(self.username, "config_deleted", model)

    def open_folder(self, directory):
        try:
            directory.mkdir(exist_ok=True)
            os.startfile(directory)
        except OSError as exc:
            messagebox.showerror("Open folder", str(exc))

    def delete_downloads(self):
        if self.busy:
            messagebox.showinfo("Processing", "Cannot delete downloads while processing.")
            return
        directory = ROOT / "downloads"
        if not messagebox.askyesno(
            "Delete downloaded files",
            f"Permanently delete all files directly in {directory}? Subfolders will not be deleted.",
        ):
            return
        deleted = 0
        try:
            directory.mkdir(exist_ok=True)
            for path in directory.iterdir():
                if path.is_file():
                    path.unlink()
                    deleted += 1
        except OSError as exc:
            messagebox.showerror("Delete downloaded files", f"Deleted {deleted} file(s). Error: {exc}")
            return
        messagebox.showinfo("Delete downloaded files", f"Deleted {deleted} file(s).")

    def selected_output(self):
        selected = self.history_tree.selection()
        if not selected:
            raise ValueError("Please select a run.")
        row = self.history_rows[selected[0]]
        if row["status"] != "success" or not row["output_file"]:
            raise ValueError("This run has no successful output file.")
        if row["superseded"]:
            raise ValueError("This result was overwritten by a later run.")
        path = Path(row["output_file"]).resolve()
        if not path.is_relative_to((ROOT / "output").resolve()) or not path.is_file():
            raise FileNotFoundError("File not found in the output directory.")
        return path

    def open_output(self):
        try:
            os.startfile(self.selected_output())
        except (OSError, ValueError) as exc:
            messagebox.showerror("Open file", str(exc))

    def save_output(self):
        try:
            path = self.selected_output()
            target = filedialog.asksaveasfilename(
                initialfile=path.name, defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")]
            )
            if target:
                shutil.copy2(path, target)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save file", str(exc))

    def upload_bom(self):
        if self.busy:
            messagebox.showinfo("Processing", "Cannot update the BOM while processing.")
            return
        model, stage = self.bom_model.get(), self.bom_stage.get()
        if model not in self.config:
            messagebox.showerror("BOM", "Please select a valid model.")
            return
        filename = filedialog.askopenfilename(filetypes=[("Excel 97-2003", "*.xls")])
        if not filename:
            return
        suffix = "A2" if stage == "SMT1" else "A1"
        target = ROOT / "templates" / "BOM" / stage / f"{model}{suffix}.xls"
        replace = target.exists()
        if replace and not messagebox.askyesno("Overwrite BOM", f"Overwrite {target.name}?"):
            return
        try:
            saved = save_bom(ROOT, model, stage, Path(filename).read_bytes(), replace)
            self.store.event(self.username, "bom_updated", f"{model} {stage}: {saved.name}")
        except (OSError, ValueError) as exc:
            self.store.event(self.username, "bom_failed", f"{model} {stage}: {exc}")
            self.logger.exception("BOM update failed for user %s, model %s", self.username, model)
            messagebox.showerror("BOM", str(exc))
        else:
            messagebox.showinfo("BOM", f"Saved {saved.name}.")

    def logout(self):
        if self.busy:
            messagebox.showinfo("Processing", "Please wait for the current task to finish.")
            return
        self.store.event(self.username, "logout", "Logged out.")
        self.session.close()
        self.session = None
        self.username = None
        self.show_login()

    def close(self):
        if self.busy:
            messagebox.showinfo("Processing", "Please wait for the current task to finish before exiting.")
            return
        if self.session is not None:
            self.store.event(self.username, "logout", "Application closed.")
            self.session.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Application(root)
    root.mainloop()
