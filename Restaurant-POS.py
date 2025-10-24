# restaurant_pos_with_pdf.py
"""
Restaurant POS (Tkinter + SQLite) with colorful UI + PDF invoice (logo support).
Save this file and run: python restaurant_pos_with_pdf.py
Dependencies: reportlab, pillow
Install: pip install reportlab pillow
"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import sqlite3
from datetime import datetime, date
import os
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from PIL import Image

# ---------- Config ----------
PRIMARY = "#07435C"   # deep teal
ACCENT = "#FFAB0D"    # amber
BRIGHT = "#FF6B6B"    # coral
BG = "#FFF8F0"        # warm background
CARD = "#FFFFFF"
TEXT = "#000000"
FONT = ("Roboto", 10)

DB_FILE = "pos_data.db"
TAX_PERCENT = 5.0  # default tax percent

# Put your logo file name here (same folder) or set to None
LOGO_PATH = "logo.png"  # change to "mylogo.jpg" or None if you don't have one

# ---------- Database helpers ----------
class DB:
    def __init__(self, dbfile=DB_FILE):
        self.conn = sqlite3.connect(dbfile)
        self.conn.row_factory = sqlite3.Row
        self.init_schema()

    def init_schema(self):
        c = self.conn.cursor()
        c.execute("""
        CREATE TABLE IF NOT EXISTS menu (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT,
            price REAL NOT NULL,
            active INTEGER DEFAULT 1
        )""")
        c.execute("""
        CREATE TABLE IF NOT EXISTS tables (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            status TEXT DEFAULT 'free'
        )""")
        c.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY,
            table_id INTEGER,
            created_at TEXT,
            status TEXT DEFAULT 'pending',
            total REAL,
            tax REAL,
            discount REAL DEFAULT 0,
            paid INTEGER DEFAULT 0
        )""")
        c.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER,
            menu_id INTEGER,
            name TEXT,
            qty INTEGER,
            price REAL,
            status TEXT DEFAULT 'pending'
        )""")
        c.execute("""
        CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY,
            order_id INTEGER,
            total REAL,
            tax REAL,
            discount REAL,
            created_at TEXT
        )""")
        self.conn.commit()
        self._seed_defaults()

    def _seed_defaults(self):
        c = self.conn.cursor()
        c.execute("SELECT COUNT(*) FROM tables")
        if c.fetchone()[0] == 0:
            for i in range(1, 11):
                c.execute("INSERT INTO tables (name, status) VALUES (?, ?)", (f"Table {i}", "free"))
        c.execute("SELECT COUNT(*) FROM menu")
        if c.fetchone()[0] == 0:
            sample = [
                ("Veg Thali,Non Veg Thali", "Main", 120.0),
                ("Chicken Biryani", "Main", 180.0),
                ("Masala Dosa", "Breakfast", 70.0),
                ("Tea", "Beverage", 15.0),
                ("Coffee", "Beverage", 25.0),
                ("Gulab Jamun", "Dessert", 40.0)
            ]
            for name, cat, price in sample:
                c.execute("INSERT INTO menu (name, category, price) VALUES (?, ?, ?)", (name, cat, price))
        self.conn.commit()

    # menu
    def get_menu(self, active_only=True):
        c = self.conn.cursor()
        if active_only:
            c.execute("SELECT * FROM menu WHERE active=1 ORDER BY category, name")
        else:
            c.execute("SELECT * FROM menu ORDER BY category, name")
        return c.fetchall()

    def add_menu_item(self, name, category, price):
        c = self.conn.cursor()
        c.execute("INSERT INTO menu (name, category, price) VALUES (?, ?, ?)", (name, category, price))
        self.conn.commit()

    # tables
    def get_tables(self):
        c = self.conn.cursor()
        c.execute("SELECT * FROM tables ORDER BY id")
        return c.fetchall()

    def set_table_status(self, table_id, status):
        c = self.conn.cursor()
        c.execute("UPDATE tables SET status=? WHERE id=?", (status, table_id))
        self.conn.commit()

    # orders & items
    def create_order(self, table_id=None):
        now = datetime.now().isoformat()
        c = self.conn.cursor()
        c.execute("INSERT INTO orders (table_id, created_at, status) VALUES (?, ?, ?)", (table_id, now, "pending"))
        self.conn.commit()
        return c.lastrowid

    def add_order_item(self, order_id, menu_id, name, qty, price):
        c = self.conn.cursor()
        c.execute("INSERT INTO order_items (order_id, menu_id, name, qty, price, status) VALUES (?, ?, ?, ?, ?, ?)",
                  (order_id, menu_id, name, qty, price, "pending"))
        self.conn.commit()

    def get_order_items(self, order_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (order_id,))
        return c.fetchall()

    def get_order(self, order_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        return c.fetchone()

    def set_order_status(self, order_id, status):
        c = self.conn.cursor()
        c.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
        self.conn.commit()

    def update_item_status(self, item_id, status):
        c = self.conn.cursor()
        c.execute("UPDATE order_items SET status=? WHERE id=?", (status, item_id))
        self.conn.commit()

    def compute_and_update_order_totals(self, order_id, tax_percent=TAX_PERCENT, discount=0.0):
        items = self.get_order_items(order_id)
        subtotal = sum(item["qty"] * item["price"] for item in items)
        tax = subtotal * (tax_percent / 100.0)
        total = subtotal + tax - discount
        c = self.conn.cursor()
        c.execute("UPDATE orders SET total=?, tax=?, discount=? WHERE id=?", (total, tax, discount, order_id))
        self.conn.commit()
        return {"subtotal": subtotal, "tax": tax, "total": total}

    def mark_order_billed(self, order_id):
        order = self.get_order(order_id)
        if not order:
            return
        c = self.conn.cursor()
        c.execute("INSERT INTO sales (order_id, total, tax, discount, created_at) VALUES (?, ?, ?, ?, ?)",
                  (order_id, order["total"] or 0.0, order["tax"] or 0.0, order["discount"] or 0.0, order["created_at"]))
        c.execute("UPDATE orders SET status='billed', paid=1 WHERE id=?", (order_id,))
        self.conn.commit()

    def get_pending_orders(self):
        c = self.conn.cursor()
        c.execute("SELECT * FROM orders WHERE status IN ('pending','in_kitchen') ORDER BY created_at")
        return c.fetchall()

    def get_orders_by_table(self, table_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM orders WHERE table_id=? AND status!='billed' ORDER BY created_at", (table_id,))
        return c.fetchall()

    def get_order_for_table_latest(self, table_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM orders WHERE table_id=? AND status!='billed' ORDER BY created_at DESC LIMIT 1", (table_id,))
        return c.fetchone()

    def get_sales_report(self, start_date, end_date):
        c = self.conn.cursor()
        c.execute("SELECT * FROM sales WHERE date(created_at) BETWEEN ? AND ? ORDER BY created_at", (start_date, end_date))
        return c.fetchall()

# ---------- PDF Utilities ----------
def generate_pdf_invoice(order, items, subtotal, tax, total, discount, save_path, logo_path=LOGO_PATH):
    try:
        c = canvas.Canvas(save_path, pagesize=A4)
        width, height = A4
        margin = 20 * mm
        x = margin
        y = height - margin

        # Header: colored rectangle
        c.setFillColorRGB(0.027, 0.263, 0.361)  # PRIMARY dark (approx #07435C)
        c.rect(0, y - 30, width, 60, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont("Helvetica-Bold", 18)
        c.drawString(x, y - 12, "RESTAURANT BILL")

        # Logo (if exists)
        if logo_path and os.path.exists(logo_path):
            try:
                # scale logo to max width
                img = Image.open(logo_path)
                iw, ih = img.size
                max_w = 60 * mm
                ratio = min(max_w / iw, 1.0)
                w = iw * ratio
                h = ih * ratio
                img_reader = ImageReader(logo_path)
                c.drawImage(img_reader, width - margin - w, y - 30 - (h/2), width=w, height=h, mask='auto')
            except Exception:
                pass

        # Order meta
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Helvetica", 10)
        c.drawString(x, y - 50, f"Order ID: {order['id']}")
        c.drawString(x + 200, y - 50, f"Time: {order['created_at']}")
        c.drawString(x, y - 64, f"Table: {order['table_id'] or 'Takeaway'}")

        # Table header for items
        y_table = y - 90
        c.setFillColorRGB(0.95, 0.95, 0.95)
        c.rect(x, y_table - 10, width - 2 * margin, 18, fill=1, stroke=0)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(x + 4, y_table, "Item")
        c.drawString(x + 300, y_table, "Qty")
        c.drawString(x + 360, y_table, "Price")
        c.drawString(x + 440, y_table, "Total")

        # Items
        c.setFont("Helvetica", 10)
        yy = y_table - 20
        for it in items:
            name = it["name"]
            qty = it["qty"]
            price = it["price"]
            line_total = qty * price
            c.drawString(x + 4, yy, (name[:40] + "..") if len(name) > 42 else name)
            c.drawRightString(x + 340, yy, str(qty))
            c.drawRightString(x + 420, yy, f"{price:.2f}")
            c.drawRightString(x + 500, yy, f"{line_total:.2f}")
            yy -= 16
            if yy < margin + 80:
                c.showPage()
                yy = height - margin - 40

        # Totals box (colored)
        box_y = margin + 100
        c.setFillColorRGB(1, 0.667, 0.059)  # ACCENT amber-ish
        c.rect(x + 300, box_y - 10, 200, 70, fill=1, stroke=0)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(x + 310, box_y + 40, f"Subtotal: {subtotal:.2f}")
        c.drawString(x + 310, box_y + 22, f"Tax ({TAX_PERCENT}%): {tax:.2f}")
        c.drawString(x + 310, box_y + 4, f"Discount: {discount:.2f}")
        c.drawString(x + 310, box_y - 14, f"TOTAL: {total:.2f}")

        c.showPage()
        c.save()
        return True
    except Exception as ex:
        print("PDF error:", ex)
        return False

# ---------- Application UI ----------
class POSApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Restaurant POS - Colorful (PDF + Logo)")
        self.root.geometry("1100x700")
        self.db = DB()
        self.current_order_id = None
        self.current_table_id = None
        self.tax_percent = TAX_PERCENT

        self.setup_style()
        self.build_ui()
        self.refresh_tables()
        self.refresh_menu()

    def setup_style(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT, font=FONT)
        style.configure("Header.TLabel", font=("Roboto", 16, "bold"))
        style.configure("Card.TFrame", background=CARD, relief="flat")
        # Buttons will be regular tk.Button for reliable background colors

    def build_ui(self):
        header = ttk.Frame(self.root, padding=8)
        header.pack(fill="x")
        ttk.Label(header, text="Restaurant POS", style="Header.TLabel").pack(side="left")

        top_btns = tk.Frame(header, bg=BG)
        top_btns.pack(side="right")
        tk.Button(top_btns, text="Kitchen Screen", bg=BRIGHT, fg="white", command=self.open_kitchen_window, padx=8, pady=4).pack(side="left", padx=4)
        tk.Button(top_btns, text="Reports", bg=ACCENT, fg="white", command=self.open_reports_window, padx=8, pady=4).pack(side="left", padx=4)
        tk.Button(top_btns, text="Manage Menu", bg=PRIMARY, fg="white", command=self.open_menu_manager, padx=8, pady=4).pack(side="left", padx=4)

        content = ttk.Frame(self.root, padding=8)
        content.pack(fill="both", expand=True)

        # Left: Tables
        left = ttk.Frame(content)
        left.pack(side="left", fill="y", padx=4, pady=4)
        ttk.Label(left, text="Tables", font=("Roboto", 12, "bold")).pack(anchor="w")
        self.tables_frame = ttk.Frame(left)
        self.tables_frame.pack(fill="y", expand=True, pady=6)
        t_controls = ttk.Frame(left)
        t_controls.pack(fill="x", pady=6)
        tk.Button(t_controls, text="New Table", bg=BRIGHT, fg="white", command=self.add_table).pack(side="left")
        tk.Button(t_controls, text="Refresh", bg=ACCENT, fg="white", command=self.refresh_tables).pack(side="left", padx=6)

        # Middle: Menu
        middle = ttk.Frame(content)
        middle.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        menu_card = ttk.Frame(middle, style="Card.TFrame", padding=8)
        menu_card.pack(fill="both", expand=True)
        ttk.Label(menu_card, text="Menu", font=("Roboto", 12, "bold")).pack(anchor="w")
        self.menu_tree = ttk.Treeview(menu_card, columns=("price", "category"), show="headings", height=12)
        self.menu_tree.heading("price", text="Price")
        self.menu_tree.heading("category", text="Category")
        self.menu_tree.pack(fill="both", expand=True, pady=6)
        menu_ops = ttk.Frame(menu_card)
        menu_ops.pack(fill="x")
        ttk.Label(menu_ops, text="Qty:").pack(side="left")
        self.qty_var = tk.IntVar(value=1)
        ttk.Entry(menu_ops, textvariable=self.qty_var, width=4).pack(side="left", padx=4)
        tk.Button(menu_ops, text="Add to Order", bg=PRIMARY, fg="white", command=self.add_selected_to_order).pack(side="left", padx=4)

        # Right: Order & Billing
        right = ttk.Frame(content)
        right.pack(side="right", fill="y", padx=4, pady=4)
        order_card = ttk.Frame(right, style="Card.TFrame", padding=8)
        order_card.pack(fill="y", expand=True)
        header_frame = ttk.Frame(order_card)
        header_frame.pack(fill="x")
        ttk.Label(header_frame, text="Current Order", font=("Roboto", 12, "bold")).pack(side="left")
        tk.Button(header_frame, text="New Order", bg=BRIGHT, fg="white", command=self.start_new_order).pack(side="right")

        self.order_items_tree = ttk.Treeview(order_card, columns=("qty", "price", "total"), show="headings", height=12)
        for c in ("qty", "price", "total"):
            self.order_items_tree.heading(c, text=c.capitalize())
        self.order_items_tree.pack(fill="both", expand=True, pady=6)

        order_ops = ttk.Frame(order_card)
        order_ops.pack(fill="x")
        tk.Button(order_ops, text="Remove Item", bg="#d9534f", fg="white", command=self.remove_selected_item).pack(side="left")
        tk.Button(order_ops, text="Send to Kitchen", bg="#5bc0de", fg="white", command=self.send_to_kitchen).pack(side="left", padx=4)
        tk.Button(order_ops, text="Mark Served", bg="#5cb85c", fg="white", command=self.mark_selected_served).pack(side="left", padx=4)

        billing_card = ttk.Frame(right, style="Card.TFrame", padding=8)
        billing_card.pack(fill="x", pady=6)
        self.subtotal_var = tk.StringVar(value="0.00")
        self.tax_var = tk.StringVar(value="0.00")
        self.total_var = tk.StringVar(value="0.00")
        ttk.Label(billing_card, text="Subtotal:").grid(row=0, column=0, sticky="w")
        ttk.Label(billing_card, textvariable=self.subtotal_var).grid(row=0, column=1, sticky="e")
        ttk.Label(billing_card, text=f"Tax ({self.tax_percent}%):").grid(row=1, column=0, sticky="w")
        ttk.Label(billing_card, textvariable=self.tax_var).grid(row=1, column=1, sticky="e")
        ttk.Label(billing_card, text="Discount:").grid(row=2, column=0, sticky="w")
        self.discount_var = tk.DoubleVar(value=0.0)
        ttk.Entry(billing_card, textvariable=self.discount_var, width=8).grid(row=2, column=1, sticky="e")
        ttk.Label(billing_card, text="Total:").grid(row=3, column=0, sticky="w")
        ttk.Label(billing_card, textvariable=self.total_var, font=("Roboto", 12, "bold")).grid(row=3, column=1, sticky="e")

        btns = ttk.Frame(billing_card)
        btns.grid(row=4, column=0, columnspan=2, pady=6)
        tk.Button(btns, text="Calculate", bg=PRIMARY, fg="white", command=self.calculate_totals).pack(side="left", padx=4)
        tk.Button(btns, text="Print PDF Bill", bg=BRIGHT, fg="white", command=self.print_pdf_bill).pack(side="left", padx=4)
        tk.Button(btns, text="Print / Save TXT", bg=ACCENT, fg="white", command=self.print_bill).pack(side="left", padx=4)
        tk.Button(btns, text="Set Table", bg="#6f42c1", fg="white", command=self.assign_table_to_order).pack(side="left", padx=4)
        tk.Button(btns, text="Finish & Save", bg="#28a745", fg="white", command=self.finish_and_save_order).pack(side="left", padx=4)

    # Tables
    def refresh_tables(self):
        for w in self.tables_frame.winfo_children():
            w.destroy()
        tables = self.db.get_tables()
        for t in tables:
            frm = tk.Frame(self.tables_frame, bd=1, relief="solid", padx=6, pady=6, bg=CARD)
            frm.pack(fill="x", pady=3)
            lbl = tk.Label(frm, text=t["name"], bg=CARD, font=("Roboto", 10, "bold"))
            lbl.pack(side="left")
            status = t["status"]
            st_lbl = tk.Label(frm, text=status.upper(), bg=CARD)
            st_lbl.pack(side="left", padx=8)
            tk.Button(frm, text="Open", bg=ACCENT, fg="white", command=lambda tid=t["id"]: self.open_table_orders(tid)).pack(side="right")
            tk.Button(frm, text="Reserve" if status!="reserved" else "Unreserve",
                      bg=BRIGHT, fg="white", command=lambda tid=t["id"], s=status: self.toggle_reserve(tid, s)).pack(side="right", padx=4)

    def add_table(self):
        name = simpledialog.askstring("New Table", "Enter table name (e.g. Table 11):", parent=self.root)
        if not name:
            return
        try:
            c = self.db.conn.cursor()
            c.execute("INSERT INTO tables (name, status) VALUES (?, ?)", (name, "free"))
            self.db.conn.commit()
            messagebox.showinfo("Success", "Table added")
            self.refresh_tables()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Table with that name already exists")

    def toggle_reserve(self, table_id, current_status):
        new = "reserved" if current_status != "reserved" else "free"
        self.db.set_table_status(table_id, new)
        self.refresh_tables()

    def open_table_orders(self, table_id):
        self.current_table_id = table_id
        order = self.db.get_order_for_table_latest(table_id)
        if order:
            self.current_order_id = order["id"]
        else:
            self.current_order_id = self.db.create_order(table_id)
            self.db.set_table_status(table_id, "occupied")
        self.refresh_order_items()
        self.refresh_tables()

    # Menu / Order
    def refresh_menu(self):
        for i in self.menu_tree.get_children():
            self.menu_tree.delete(i)
        for m in self.db.get_menu():
            self.menu_tree.insert("", "end", iid=m["id"], values=(f"{m['price']:.2f}", m["category"]), text=m["name"])

    def add_selected_to_order(self):
        sel = self.menu_tree.selection()
        if not sel:
            messagebox.showwarning("Select", "Select a menu item first")
            return
        menu_id = int(sel[0])
        menu_item = None
        for m in self.db.get_menu():
            if m["id"] == menu_id:
                menu_item = m
                break
        if not menu_item:
            return
        qty = max(1, int(self.qty_var.get() or 1))
        if not self.current_order_id:
            self.current_order_id = self.db.create_order(table_id=None)
        self.db.add_order_item(self.current_order_id, menu_item["id"], menu_item["name"], qty, menu_item["price"])
        self.refresh_order_items()
        messagebox.showinfo("Added", f"Added {qty} x {menu_item['name']}")

    def refresh_order_items(self):
        for i in self.order_items_tree.get_children():
            self.order_items_tree.delete(i)
        if not self.current_order_id:
            return
        items = self.db.get_order_items(self.current_order_id)
        subtotal = 0.0
        for it in items:
            total = it["qty"] * it["price"]
            subtotal += total
            self.order_items_tree.insert("", "end", iid=it["id"], values=(it["qty"], f"{it['price']:.2f}", f"{total:.2f}"), text=it["name"])
        self.subtotal = subtotal
        self.subtotal_var.set(f"{subtotal:.2f}")
        tax = subtotal * (self.tax_percent / 100.0)
        total = subtotal + tax - self.discount_var.get()
        self.tax_var.set(f"{tax:.2f}")
        self.total_var.set(f"{total:.2f}")

    def start_new_order(self):
        self.current_order_id = self.db.create_order(table_id=None)
        self.current_table_id = None
        self.refresh_order_items()
        messagebox.showinfo("New Order", f"New order created (ID: {self.current_order_id})")

    def remove_selected_item(self):
        sel = self.order_items_tree.selection()
        if not sel:
            messagebox.showwarning("Select", "Select an order item to remove")
            return
        item_id = int(sel[0])
        c = self.db.conn.cursor()
        c.execute("DELETE FROM order_items WHERE id=?", (item_id,))
        self.db.conn.commit()
        self.refresh_order_items()

    # Kitchen
    def send_to_kitchen(self):
        if not self.current_order_id:
            messagebox.showwarning("No Order", "Create or select an order first")
            return
        items = self.db.get_order_items(self.current_order_id)
        for it in items:
            if it["status"] == "pending":
                self.db.update_item_status(it["id"], "in_kitchen")
        self.db.set_order_status(self.current_order_id, "in_kitchen")
        if self.current_table_id:
            self.db.set_table_status(self.current_table_id, "occupied")
        self.refresh_order_items()
        messagebox.showinfo("Sent", "Order sent to kitchen")

    def open_kitchen_window(self):
        KitchenWindow(self.root, self.db, on_update=self.refresh_order_items)

    def mark_selected_served(self):
        sel = self.order_items_tree.selection()
        if not sel:
            messagebox.showwarning("Select", "Select item(s) to mark served")
            return
        for iid in sel:
            self.db.update_item_status(int(iid), "served")
        all_items = self.db.get_order_items(self.current_order_id)
        if all(it["status"] == "served" for it in all_items):
            self.db.set_order_status(self.current_order_id, "served")
        self.refresh_order_items()

    # Billing
    def calculate_totals(self):
        if not self.current_order_id:
            messagebox.showwarning("No Order", "Select or create order first")
            return
        discount = float(self.discount_var.get() or 0.0)
        res = self.db.compute_and_update_order_totals(self.current_order_id, tax_percent=self.tax_percent, discount=discount)
        self.subtotal_var.set(f"{res['subtotal']:.2f}")
        self.tax_var.set(f"{res['tax']:.2f}")
        self.total_var.set(f"{res['total']:.2f}")
        messagebox.showinfo("Calculated", "Totals updated")

    def print_bill(self):
        # plain text bill (same as before)
        if not self.current_order_id:
            messagebox.showwarning("No Order", "Select or create order first")
            return
        order = self.db.get_order(self.current_order_id)
        items = self.db.get_order_items(self.current_order_id)
        if not order:
            messagebox.showerror("Error", "Order not found")
            return
        self.calculate_totals()
        lines = []
        lines.append("=== RESTAURANT BILL ===")
        lines.append(f"Order ID: {order['id']}")
        lines.append(f"Table: {order['table_id'] or 'Takeaway'}")
        lines.append(f"Time: {order['created_at']}")
        lines.append("")
        lines.append("Items:")
        for it in items:
            lines.append(f" - {it['name']} x{it['qty']} @ {it['price']:.2f} = {it['qty'] * it['price']:.2f}")
        lines.append("")
        subtotal = float(self.subtotal_var.get() or 0.0)
        tax = float(self.tax_var.get() or 0.0)
        discount = float(self.discount_var.get() or 0.0)
        total = float(self.total_var.get() or 0.0)
        lines.append(f"Subtotal: {subtotal:.2f}")
        lines.append(f"Tax ({self.tax_percent}%): {tax:.2f}")
        lines.append(f"Discount: {discount:.2f}")
        lines.append(f"TOTAL: {total:.2f}")
        lines.append("======================")
        text = "\n".join(lines)
        f = filedialog.asksaveasfilename(title="Save Bill", defaultextension=".txt", filetypes=[("Text Files","*.txt")])
        if not f:
            return
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            if os.name == 'nt':
                os.startfile(f)
            else:
                os.system(f'xdg-open "{f}"')
        except Exception:
            pass
        messagebox.showinfo("Saved", f"Bill saved to {f}")

    def print_pdf_bill(self):
        if not self.current_order_id:
            messagebox.showwarning("No Order", "Select or create order first")
            return
        order = self.db.get_order(self.current_order_id)
        items = self.db.get_order_items(self.current_order_id)
        if not order:
            messagebox.showerror("Error", "Order not found")
            return
        self.calculate_totals()
        subtotal = float(self.subtotal_var.get() or 0.0)
        tax = float(self.tax_var.get() or 0.0)
        total = float(self.total_var.get() or 0.0)
        discount = float(self.discount_var.get() or 0.0)

        # ask where to save
        f = filedialog.asksaveasfilename(title="Save PDF Bill", defaultextension=".pdf", filetypes=[("PDF Files","*.pdf")])
        if not f:
            return
        ok = generate_pdf_invoice(order, items, subtotal, tax, total, discount, f, logo_path=LOGO_PATH if LOGO_PATH and os.path.exists(LOGO_PATH) else None)
        if ok:
            try:
                if os.name == 'nt':
                    os.startfile(f)
                else:
                    os.system(f'xdg-open "{f}"')
            except Exception:
                pass
            messagebox.showinfo("Saved", f"PDF invoice saved to {f}")
        else:
            messagebox.showerror("PDF Error", "Failed to generate PDF. Make sure reportlab is installed.")

    def assign_table_to_order(self):
        if not self.current_order_id:
            messagebox.showwarning("No Order", "Create order first")
            return
        tables = self.db.get_tables()
        name_map = {t["name"]: t["id"] for t in tables}
        names = list(name_map.keys())
        sel = simpledialog.askstring("Assign Table", f"Enter table name:\nOptions: {', '.join(names)}", parent=self.root)
        if not sel:
            return
        if sel not in name_map:
            messagebox.showerror("Error", "Invalid table name")
            return
        tid = name_map[sel]
        c = self.db.conn.cursor()
        c.execute("UPDATE orders SET table_id=? WHERE id=?", (tid, self.current_order_id))
        self.db.conn.commit()
        self.db.set_table_status(tid, "occupied")
        self.current_table_id = tid
        self.refresh_tables()
        messagebox.showinfo("Assigned", f"Table {sel} assigned to order")

    def finish_and_save_order(self):
        if not self.current_order_id:
            messagebox.showwarning("No Order", "Create order first")
            return
        self.calculate_totals()
        self.db.mark_order_billed(self.current_order_id)
        if self.current_table_id:
            self.db.set_table_status(self.current_table_id, "free")
        messagebox.showinfo("Saved", "Order billed and saved to sales")
        self.current_order_id = None
        self.current_table_id = None
        self.refresh_tables()
        self.refresh_order_items()

    def open_menu_manager(self):
        MenuManager(self.root, self.db, on_save=self.refresh_menu)

    def open_reports_window(self):
        ReportsWindow(self.root, self.db)

# Kitchen, MenuManager, ReportsWindow code same as earlier but included below for completeness
class KitchenWindow:
    def __init__(self, parent, db, on_update=None):
        self.db = db
        self.on_update = on_update
        self.window = tk.Toplevel(parent)
        self.window.title("Kitchen Screen")
        self.window.geometry("600x500")
        self.build()

    def build(self):
        ttk.Label(self.window, text="Kitchen - Pending Orders", font=("Roboto", 12, "bold")).pack(anchor="w", padx=8, pady=4)
        self.tree = ttk.Treeview(self.window, columns=("table", "items", "time"), show="headings")
        self.tree.heading("table", text="Table")
        self.tree.heading("items", text="Items")
        self.tree.heading("time", text="Time")
        self.tree.pack(fill="both", expand=True, padx=8, pady=8)
        btns = ttk.Frame(self.window)
        btns.pack(fill="x", padx=8, pady=4)
        tk.Button(btns, text="Refresh", bg=ACCENT, fg="white", command=self.refresh).pack(side="left")
        tk.Button(btns, text="Mark Item Served", bg="#5cb85c", fg="white", command=self.mark_item_served).pack(side="left", padx=4)
        self.refresh()

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        orders = self.db.get_pending_orders()
        for o in orders:
            items = self.db.get_order_items(o["id"])
            pending_items = [f"{it['name']} x{it['qty']}" for it in items if it["status"] in ("pending","in_kitchen")]
            if not pending_items:
                continue
            table_name = "Table " + str(o["table_id"]) if o["table_id"] else "Takeaway"
            self.tree.insert("", "end", iid=o["id"], values=(table_name, ", ".join(pending_items), o["created_at"]))

    def mark_item_served(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Select", "Select an order from the kitchen list")
            return
        order_id = int(sel[0])
        items = self.db.get_order_items(order_id)
        choices = [f"{it['id']}|{it['name']} x{it['qty']} (status={it['status']})" for it in items if it['status'] in ('pending','in_kitchen')]
        if not choices:
            messagebox.showinfo("No pending", "No pending items to mark")
            return
        choice = simpledialog.askstring("Select Item", "Enter item id to mark served:\n" + "\n".join(choices), parent=self.window)
        if not choice:
            return
        try:
            item_id = int(choice.split("|")[0])
        except:
            messagebox.showerror("Invalid", "Invalid input")
            return
        self.db.update_item_status(item_id, "served")
        all_items = self.db.get_order_items(order_id)
        if all(it['status']=='served' for it in all_items):
            self.db.set_order_status(order_id, "served")
        messagebox.showinfo("OK", "Marked served")
        self.refresh()
        if self.on_update:
            self.on_update()

class MenuManager:
    def __init__(self, parent, db, on_save=None):
        self.db = db
        self.on_save = on_save
        self.win = tk.Toplevel(parent)
        self.win.title("Manage Menu")
        self.win.geometry("600x400")
        self.build()

    def build(self):
        frm = ttk.Frame(self.win, padding=8)
        frm.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frm, columns=("price", "category", "active"), show="headings")
        self.tree.heading("price", text="Price")
        self.tree.heading("category", text="Category")
        self.tree.heading("active", text="Active")
        self.tree.pack(fill="both", expand=True)
        ops = ttk.Frame(frm)
        ops.pack(fill="x")
        tk.Button(ops, text="Add Item", bg=ACCENT, fg="white", command=self.add_item).pack(side="left")
        tk.Button(ops, text="Delete Item", bg=BRIGHT, fg="white", command=self.delete_item).pack(side="left", padx=4)
        tk.Button(ops, text="Refresh", bg=PRIMARY, fg="white", command=self.refresh).pack(side="left", padx=4)
        self.refresh()

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        for m in self.db.get_menu(active_only=False):
            self.tree.insert("", "end", iid=m["id"], values=(f"{m['price']:.2f}", m["category"], "Yes" if m["active"] else "No"), text=m["name"])

    def add_item(self):
        name = simpledialog.askstring("Name", "Item name:", parent=self.win)
        if not name: return
        category = simpledialog.askstring("Category", "Category:", parent=self.win) or ""
        price = simpledialog.askfloat("Price", "Price:", parent=self.win, minvalue=0.0)
        if price is None: return
        self.db.add_menu_item(name, category, float(price))
        self.refresh()
        if self.on_save: self.on_save()

    def delete_item(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Select", "Select item to delete")
            return
        iid = int(sel[0])
        c = self.db.conn.cursor()
        c.execute("DELETE FROM menu WHERE id=?", (iid,))
        self.db.conn.commit()
        self.refresh()
        if self.on_save: self.on_save()

class ReportsWindow:
    def __init__(self, parent, db):
        self.db = db
        self.win = tk.Toplevel(parent)
        self.win.title("Reports")
        self.win.geometry("700x500")
        self.build()

    def build(self):
        frm = ttk.Frame(self.win, padding=8)
        frm.pack(fill="both", expand=True)
        controls = ttk.Frame(frm)
        controls.pack(fill="x")
        ttk.Label(controls, text="Start (YYYY-MM-DD):").pack(side="left")
        self.start_var = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(controls, textvariable=self.start_var, width=12).pack(side="left", padx=4)
        ttk.Label(controls, text="End (YYYY-MM-DD):").pack(side="left")
        self.end_var = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(controls, textvariable=self.end_var, width=12).pack(side="left", padx=4)
        tk.Button(controls, text="Generate", bg=ACCENT, fg="white", command=self.generate).pack(side="left", padx=6)
        self.report_text = tk.Text(frm)
        self.report_text.pack(fill="both", expand=True, pady=6)

    def generate(self):
        s = self.start_var.get()
        e = self.end_var.get()
        try:
            rows = self.db.get_sales_report(s, e)
        except Exception as ex:
            messagebox.showerror("Error", f"Invalid dates or DB error: {ex}")
            return
        self.report_text.delete("1.0", "end")
        total = 0.0
        for r in rows:
            ln = f"{r['created_at']} | Order {r['order_id']} | Total: {r['total']:.2f} | Tax: {r['tax']:.2f} | Discount: {r['discount']:.2f}\n"
            self.report_text.insert("end", ln)
            total += r['total'] or 0.0
        self.report_text.insert("end", "\n==== SUMMARY ====\n")
        self.report_text.insert("end", f"Total Sales: {total:.2f}\n")

# Start
if __name__ == "__main__":
    # warn if reportlab/pillow not available
    try:
        import reportlab  # noqa
        from PIL import Image  # noqa
    except Exception:
        messagebox.showwarning(None, "Missing packages: For PDF features install reportlab and pillow (pip install reportlab pillow). The app still runs but PDF generation will fail.")

    root = tk.Tk()
    app = POSApp(root)
    root.mainloop()
