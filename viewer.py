"""Windows desktop viewer for SQLite database files."""

import ctypes
import sqlite3
import sys
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from settings import load_page_size, save_page_size
from sqlite_source import MAX_PAGE_SIZE, RowFilter, SQLiteSource, inspect_value, preview, text_for_screen


BACKGROUND = "#f4f6fb"
PAPER = "#ffffff"
INK = "#17233d"
MUTED = "#536381"
ACCENT = "#254ec5"
LINE = "#dce3f0"
FONT = ("Segoe UI", 10)
ASSETS = Path(__file__).resolve().with_name("assets")


class Grid(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, style="Paper.TFrame")
        self.tree = ttk.Treeview(self, show="headings", selectmode="browse")
        ybar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xbar = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.tree.tag_configure("alternate", background="#f5f8ff")
        self.font = font.Font(self, font=FONT)

    def show(self, headings=(), rows=()):
        self.tree.delete(*self.tree.get_children())
        identifiers = tuple(f"column{index}" for index in range(len(headings)))
        self.tree.config(columns=identifiers)
        for index, (identifier, heading) in enumerate(zip(identifiers, headings)):
            sample = [str(heading), *(str(row[index]) for row in rows[:40])]
            width = max(self.font.measure(value[:80]) for value in sample) + 32
            self.tree.heading(identifier, text=text_for_screen(heading), anchor="w")
            self.tree.column(identifier, width=min(340, max(95, width)), minwidth=65, stretch=True)
        for index, row in enumerate(rows):
            self.tree.insert("", "end", iid=str(index), values=row, tags=("alternate",) if index % 2 else ())
        self.tree.xview_moveto(0)
        self.tree.yview_moveto(0)


class Viewer:
    def __init__(self, root):
        self.root = root
        self.source = None
        self.relations = ()
        self.relation = None
        self.info = None
        self.page = None
        self.page_index = 0
        self.page_size = load_page_size()
        self.row_filter = None
        self.search_columns = ()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.busy = False

        root.title("Database Viewer")
        self.logo = tk.PhotoImage(file=ASSETS / "database-viewer.png")
        if sys.platform == "win32":
            root.iconbitmap(default=str(ASSETS / "database-viewer.ico"))
        else:
            root.iconphoto(True, self.logo)
        root.geometry("1110x720")
        root.minsize(780, 560)
        root.configure(background=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda _: self.open_dialog())
        root.bind("<Control-f>", self.focus_search)
        self.style()
        self.build()
        self.update_controls()

    def style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=FONT, background=BACKGROUND, foreground=INK)
        style.configure("TFrame", background=BACKGROUND)
        style.configure("Paper.TFrame", background=PAPER)
        style.configure("TLabel", background=BACKGROUND, foreground=INK)
        style.configure("Title.TLabel", font=("Segoe UI", 21, "bold"))
        style.configure("Heading.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Section.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("TButton", padding=(12, 6), bordercolor=LINE)
        style.configure("Open.TButton", background=ACCENT, foreground=PAPER, padding=(15, 8))
        style.map("Open.TButton", background=[("disabled", MUTED), ("active", "#183caa")],
                  foreground=[("disabled", PAPER), ("active", PAPER)])
        style.configure("Next.TButton", background=ACCENT, foreground=PAPER, padding=(12, 6))
        style.map("Next.TButton", background=[("disabled", "#e8edf8"), ("active", "#183caa")],
                  foreground=[("disabled", MUTED), ("active", PAPER)])
        style.configure("TNotebook", borderwidth=0, tabmargins=(0, 0, 0, 6))
        style.configure("TNotebook.Tab", padding=(16, 8), background="#e8edf8")
        style.map("TNotebook.Tab", background=[("selected", PAPER)], foreground=[("selected", ACCENT)])
        style.configure("Treeview", background=PAPER, fieldbackground=PAPER, bordercolor=LINE, rowheight=27)
        style.configure("Treeview.Heading", foreground=INK, background="#e8edf8", bordercolor=LINE,
                        font=("Segoe UI", 10, "bold"), padding=(8, 6))
        style.map("Treeview", background=[("selected", "#d9e5ff")], foreground=[("selected", INK)])
        style.configure("Sash", sashthickness=7)

    def build(self):
        toolbar = ttk.Frame(self.root, padding=(21, 14))
        toolbar.pack(fill="x")
        ttk.Label(toolbar, image=self.logo).pack(side="left", padx=(0, 10))
        ttk.Label(toolbar, text="Database Viewer", style="Title.TLabel").pack(side="left")
        self.open_button = ttk.Button(toolbar, text="Open SQLite file…", style="Open.TButton", command=self.open_dialog)
        self.open_button.pack(side="right")

        body = ttk.Panedwindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=20)

        sidebar = ttk.Frame(body, padding=(0, 10, 8, 0), width=230)
        body.add(sidebar, weight=0)
        ttk.Label(sidebar, text="Tables and views", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        list_panel = ttk.Frame(sidebar, style="Paper.TFrame")
        list_panel.pack(fill="both", expand=True)
        self.table_list = tk.Listbox(
            list_panel, width=24, borderwidth=0, highlightthickness=1, highlightbackground=LINE,
            highlightcolor=ACCENT, background=PAPER, foreground=INK, font=FONT, activestyle="none",
            selectbackground=ACCENT, selectforeground=PAPER, exportselection=False,
        )
        table_scroll = ttk.Scrollbar(list_panel, orient="vertical", command=self.table_list.yview)
        self.table_list.configure(yscrollcommand=table_scroll.set)
        self.table_list.pack(side="left", fill="both", expand=True)
        table_scroll.pack(side="right", fill="y")
        self.table_list.bind("<<ListboxSelect>>", self.on_table_select)

        workspace = ttk.Frame(body, padding=(4, 4, 0, 0))
        body.add(workspace, weight=1)
        self.title = tk.StringVar(value="Open a database")
        self.subtitle = tk.StringVar(value="Choose a SQLite database file to browse its tables.")
        ttk.Label(workspace, textvariable=self.title, style="Heading.TLabel").pack(anchor="w")
        ttk.Label(workspace, textvariable=self.subtitle, style="Muted.TLabel").pack(anchor="w", pady=(2, 12))

        self.tabs = ttk.Notebook(workspace)
        self.tabs.pack(fill="both", expand=True)
        data_tab = ttk.Frame(self.tabs, padding=8, style="Paper.TFrame")
        self.tabs.add(data_tab, text="Data")
        controls = ttk.Frame(data_tab, padding=(0, 0, 0, 8), style="Paper.TFrame")
        controls.pack(fill="x")
        ttk.Label(controls, text="Rows per page", background=PAPER).pack(side="left")
        self.size_text = tk.StringVar(value=str(self.page_size))
        self.size_choice = ttk.Combobox(
            controls, width=6, textvariable=self.size_text, values=(50, 100, 200, 500, 1000, 2000),
        )
        self.size_choice.pack(side="left", padx=(6, 12))
        self.size_choice.bind("<<ComboboxSelected>>", self.on_page_size)
        self.size_choice.bind("<Return>", self.on_page_size)
        self.next_button = ttk.Button(
            controls, text="Next page →", style="Next.TButton", command=lambda: self.turn_page(1),
        )
        self.next_button.pack(side="right", padx=(6, 0))
        self.previous_button = ttk.Button(controls, text="← Previous", command=lambda: self.turn_page(-1))
        self.previous_button.pack(side="right")

        search = ttk.Frame(data_tab, padding=(0, 0, 0, 8), style="Paper.TFrame")
        search.pack(fill="x")
        ttk.Label(search, text="Find by", background=PAPER).pack(side="left")
        self.search_column = ttk.Combobox(search, width=14, state="readonly")
        self.search_column.pack(side="left", padx=(6, 8))
        ttk.Label(search, text="Exact value", background=PAPER).pack(side="left", padx=(0, 6))
        self.search_text = tk.StringVar()
        self.search_entry = ttk.Entry(search, textvariable=self.search_text, width=8)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<Return>", self.find_rows)
        self.find_button = ttk.Button(search, text="Find", width=7, command=self.find_rows)
        self.find_button.pack(side="left", padx=(8, 6))
        self.clear_button = ttk.Button(search, text="Clear", width=7, command=self.clear_search)
        self.clear_button.pack(side="left")

        self.page_status = tk.StringVar()
        ttk.Label(data_tab, textvariable=self.page_status, background=PAPER, foreground=MUTED).pack(
            fill="x", pady=(0, 6),
        )
        self.data = Grid(data_tab)
        self.data.pack(fill="both", expand=True)
        self.data.tree.bind("<Double-1>", self.inspect_cell)
        self.data.tree.bind("<Return>", self.inspect_row)

        schema_tab = ttk.Frame(self.tabs, padding=8, style="Paper.TFrame")
        self.tabs.add(schema_tab, text="Structure")
        schema_tab.grid_columnconfigure(0, weight=1)
        schema_tab.grid_rowconfigure(1, weight=3)
        schema_tab.grid_rowconfigure(3, weight=2)
        ttk.Label(schema_tab, text="Columns", style="Section.TLabel", background=PAPER).grid(row=0, column=0, sticky="w", pady=(3, 5))
        self.columns = Grid(schema_tab)
        self.columns.grid(row=1, column=0, sticky="nsew")
        self.keys_title = tk.StringVar(value="Foreign keys")
        ttk.Label(schema_tab, textvariable=self.keys_title, style="Section.TLabel", background=PAPER).grid(
            row=2, column=0, sticky="w", pady=(10, 5)
        )
        self.keys = Grid(schema_tab)
        self.keys.grid(row=3, column=0, sticky="nsew")
        self.keys.tree.bind("<Double-1>", self.follow_key)
        self.keys.tree.bind("<Return>", self.follow_key)

        definition_tab = ttk.Frame(self.tabs, padding=8, style="Paper.TFrame")
        self.tabs.add(definition_tab, text="Definition")
        self.definition = self.make_text(definition_tab)

        footer = ttk.Frame(self.root, padding=(21, 8))
        footer.pack(fill="x")
        self.file_status = tk.StringVar(value="No database open")
        ttk.Label(footer, textvariable=self.file_status, style="Muted.TLabel").pack(side="left")
        self.read_status = tk.StringVar(value="SQLite · read-only")
        ttk.Label(footer, textvariable=self.read_status, style="Muted.TLabel").pack(side="right")

    def make_text(self, parent):
        text = tk.Text(parent, wrap="word", borderwidth=0, highlightthickness=1, highlightbackground=LINE,
                       highlightcolor=ACCENT, background=PAPER, foreground=INK, font=("Consolas", 11),
                       padx=10, pady=8, state="disabled", width=1, height=1)
        scroll = ttk.Scrollbar(parent, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        return text

    def write_text(self, text, value):
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("1.0", value)
        text.configure(state="disabled")

    def update_controls(self):
        self.open_button.configure(state="disabled" if self.busy else "normal")
        self.table_list.configure(state="disabled" if self.busy else "normal")
        can_browse = not self.busy and self.info is not None
        for control in (self.size_choice, self.search_entry, self.find_button, self.clear_button):
            control.configure(state="normal" if can_browse else "disabled")
        self.search_column.configure(state="readonly" if can_browse else "disabled")
        self.previous_button.configure(state="normal" if not self.busy and self.page_index > 0 else "disabled")
        self.next_button.configure(state="normal" if not self.busy and self.page and self.page.has_next else "disabled")
        self.read_status.set("Reading database…" if self.busy else "SQLite · read-only")

    def run(self, action, success):
        self.busy = True
        self.update_controls()
        result = self.executor.submit(action)

        def finish():
            if not result.done():
                self.root.after(25, finish)
                return
            self.busy = False
            self.update_controls()
            try:
                value = result.result()
            except (OSError, sqlite3.Error) as error:
                detail = str(error)
                if detail == "interrupted":
                    detail = "This operation took too long to finish. Try browsing a different table or view."
                messagebox.showerror("Could not read the database", detail, parent=self.root)
            else:
                success(value)

        self.root.after(25, finish)

    def open_dialog(self):
        if self.busy:
            return
        filename = filedialog.askopenfilename(
            parent=self.root, title="Open a SQLite database",
            filetypes=(("SQLite databases", "*.db *.sqlite *.sqlite3 *.db3"), ("All files", "*.*")),
        )
        if filename:
            self.open_file(filename)

    def open_file(self, filename):
        if Path(filename).suffix.lower() == ".sql":
            messagebox.showinfo(
                "Choose a database file",
                "A .sql file contains commands. Open the SQLite database those commands use, such as movies.db.",
                parent=self.root,
            )
            return

        def load():
            source = SQLiteSource(filename)
            return source, source.relations()

        def loaded(result):
            self.source, self.relations = result
            self.table_list.delete(0, "end")
            self.clear_table()
            self.file_status.set(self.source.path.name)
            self.root.title(f"{self.source.path.name} — Database Viewer")
            for relation in self.relations:
                kind = {"view": "  ·  view", "virtual": "  ·  virtual table"}.get(relation.kind, "")
                self.table_list.insert("end", text_for_screen(relation.name) + kind)
            if self.relations:
                self.select_table(0)
            else:
                self.title.set("Empty database")
                self.subtitle.set("This SQLite file contains no user tables or views.")

        self.run(load, loaded)

    def clear_table(self):
        self.relation = self.info = self.page = None
        self.page_index = 0
        self.row_filter = None
        self.search_columns = ()
        self.search_column.configure(values=())
        self.search_column.set("")
        self.search_text.set("")
        self.page_status.set("")
        self.data.show()
        self.columns.show()
        self.keys.show()
        self.keys_title.set("Foreign keys")
        self.write_text(self.definition, "")
        self.update_controls()

    def on_table_select(self, _event):
        selection = self.table_list.curselection()
        if selection and not self.busy:
            self.select_table(selection[0])

    def select_table(self, index):
        relation = self.relations[index]
        if relation == self.relation:
            return
        self.table_list.selection_clear(0, "end")
        self.table_list.selection_set(index)
        self.table_list.see(index)
        self.clear_table()
        self.relation = relation
        self.title.set(text_for_screen(relation.name))
        self.subtitle.set({"view": "View", "virtual": "Virtual table"}.get(relation.kind, "Table"))

        def loaded(info):
            self.info = info
            visible_columns = tuple(column for column in info.columns if column.hidden != 1)
            self.search_columns = tuple(column.name for column in visible_columns)
            self.search_column.configure(values=tuple(text_for_screen(name) for name in self.search_columns))
            default_column = next((index for index, column in enumerate(visible_columns) if column.primary_key == 1), 0)
            if self.search_columns:
                self.search_column.current(default_column)
            self.columns.show(
                ("Column", "Declared type", "Constraints", "Default"),
                tuple(
                    (text_for_screen(col.name), text_for_screen(col.declared_type) or "—", " · ".join(filter(None, (
                        f"Primary key {col.primary_key}" if col.primary_key else "",
                        "NOT NULL" if col.not_null else "",
                        {1: "Hidden", 2: "Generated (virtual)", 3: "Generated (stored)"}.get(col.hidden, ""),
                    ))) or "—", text_for_screen(col.default) if col.default is not None else "—")
                    for col in info.columns
                ),
            )
            self.keys_title.set("Foreign keys" if info.foreign_keys else "Foreign keys (none declared)")
            self.keys.show(
                ("Key / position", "This column", "Referenced table", "Referenced column"),
                tuple((f"{key.key} / {key.position + 1}", text_for_screen(key.source),
                       text_for_screen(key.target_table), text_for_screen(key.target_column) if key.target_column else "(primary key)")
                      for key in info.foreign_keys),
            )
            self.write_text(self.definition, info.definition.encode("utf-8", "backslashreplace").decode("utf-8"))
            self.load_page(0, self.page_size, None)

        self.run(lambda: self.source.schema(relation), loaded)

    def turn_page(self, direction):
        if direction == 1 and (self.page is None or not self.page.has_next):
            return
        self.load_page(self.page_index + direction, self.page_size, self.row_filter)

    def on_page_size(self, _event):
        try:
            size = int(self.size_text.get())
        except ValueError:
            size = 0
        self.size_text.set(str(self.page_size))
        if not 1 <= size <= MAX_PAGE_SIZE:
            messagebox.showinfo("Rows per page", f"Enter a whole number from 1 to {MAX_PAGE_SIZE:,}.", parent=self.root)
        elif size != self.page_size:
            self.load_page(0, size, self.row_filter)
        return "break"

    def find_rows(self, _event=None):
        index = self.search_column.current()
        if index >= 0:
            self.load_page(0, self.page_size, RowFilter(self.search_columns[index], self.search_text.get()))

    def focus_search(self, _event):
        if self.info is not None and not self.busy:
            self.tabs.select(0)
            self.search_entry.focus_set()
            self.search_entry.selection_range(0, "end")
        return "break"

    def clear_search(self):
        if self.busy:
            return
        self.search_text.set("")
        if self.row_filter is not None:
            self.load_page(0, self.page_size, None)

    def load_page(self, index, size, row_filter):
        if self.busy or self.info is None or index < 0:
            return
        relation, info = self.relation, self.info

        def loaded(page):
            self.page = page
            self.page_index = index
            self.row_filter = row_filter
            old_size = self.page_size
            self.page_size = size
            self.size_text.set(str(size))
            self.data.show(page.columns, tuple(tuple(preview(value) for value in row) for row in page.rows))
            first = index * size + 1
            kind = "Matches" if row_filter is not None else "Rows"
            if page.rows:
                self.page_status.set(f"Page {index + 1:,} · {kind} {first:,}–{first + len(page.rows) - 1:,}")
            else:
                self.page_status.set("No matching rows" if row_filter is not None else "No rows on this page")
            self.update_controls()
            if size != old_size:
                try:
                    save_page_size(size)
                except OSError:
                    messagebox.showwarning("Page size not saved", "The page size changed for this session.", parent=self.root)

        self.run(lambda: self.source.page(relation, info, index, size, row_filter), loaded)

    def follow_key(self, event):
        if self.busy or not self.info:
            return
        selected = self.keys.tree.identify_row(event.y) if event.type == tk.EventType.ButtonPress else self.keys.tree.focus()
        if not selected:
            return
        target = self.info.foreign_keys[int(selected)].target_table.casefold()
        for index, relation in enumerate(self.relations):
            if relation.name.casefold() == target:
                self.select_table(index)
                return

    def inspect_cell(self, event):
        if not self.page or self.data.tree.identify_region(event.x, event.y) != "cell":
            return
        row = int(self.data.tree.identify_row(event.y))
        column = int(self.data.tree.identify_column(event.x)[1:]) - 1
        name = self.page.columns[column]
        data_type, value = inspect_value(self.page.rows[row][column])
        self.inspector(name, data_type, value)

    def inspect_row(self, _event):
        selected = self.data.tree.focus()
        if self.page and selected:
            values = self.page.rows[int(selected)]
            fields = []
            for name, value in zip(self.page.columns, values):
                data_type, detail = inspect_value(value)
                fields.append(f"{text_for_screen(name)}  [{data_type}]\n{detail}")
            self.inspector("Row values", self.title.get(), "\n\n".join(fields))

    def inspector(self, name, data_type, value):
        dialog = tk.Toplevel(self.root)
        dialog.title("Value inspector")
        dialog.geometry("660x420")
        dialog.transient(self.root)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        wrapper = ttk.Frame(dialog, padding=14)
        wrapper.pack(fill="both", expand=True)
        ttk.Label(wrapper, text=text_for_screen(name), style="Heading.TLabel").pack(anchor="w")
        ttk.Label(wrapper, text=data_type, style="Muted.TLabel").pack(anchor="w", pady=(0, 10))
        panel = ttk.Frame(wrapper)
        panel.pack(fill="both", expand=True)
        text = self.make_text(panel)
        self.write_text(text, value)
        text.focus_set()

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def main():
    if sys.platform == "win32" and not getattr(sys, "frozen", False):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SbfDeveloper.DatabaseViewer")
    root = tk.Tk()
    viewer = Viewer(root)
    if len(sys.argv) > 1:
        root.after_idle(viewer.open_file, sys.argv[1])
    root.mainloop()


if __name__ == "__main__":
    main()
