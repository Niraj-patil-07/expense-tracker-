"""Rupee — a local-first personal finance tracker."""

import calendar
import json
import math
import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, url_for

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "local-rupee-tracker-key")
ROOT = Path(__file__).resolve().parent
FILES = {name: ROOT / f"{name}.json" for name in ("expenses", "dues", "settings", "marks")}
DEFAULTS = {"name": "Friend", "balance": 0, "budget": 20000, "goal": 0, "saving": "off"}


def load(name, fallback):
    """Load a local JSON file; use a fresh default if it is missing or damaged."""
    try:
        value = json.loads(FILES[name].read_text(encoding="utf-8"))
        return value if isinstance(value, type(fallback)) else fallback.copy()
    except (OSError, ValueError, TypeError):
        return fallback.copy()


def save(name, data):
    """Write atomically so an interrupted save does not corrupt the data file."""
    path = FILES[name]
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def number(value, *, minimum=None, maximum=None):
    value = float(value)
    if not math.isfinite(value) or (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        raise ValueError("Enter a valid number.")
    return round(value, 2)


def amount(value):
    return number(value, minimum=0.01, maximum=999_999_999)


def percent(part, whole):
    return min(part / whole * 100, 100) if whole > 0 else 0


def parse_date(value, fallback):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return fallback


def safe_settings():
    settings = DEFAULTS | load("settings", {})
    try:
        settings["balance"] = number(settings.get("balance", 0))
        settings["budget"] = number(settings.get("budget", 20000), minimum=0.01)
        settings["goal"] = number(settings.get("goal", 0), minimum=0)
    except (TypeError, ValueError):
        settings = DEFAULTS.copy()
    settings["name"] = str(settings.get("name", "Friend"))[:40] or "Friend"
    settings["saving"] = "on" if settings.get("saving") == "on" else "off"
    return settings


@app.template_filter("rupees")
def rupees(value):
    value = float(value or 0)
    whole, paise = f"{abs(value):.2f}".split(".")
    groups = [whole[-3:]]
    whole = whole[:-3]
    while whole:
        groups.insert(0, whole[-2:])
        whole = whole[:-2]
    return ("-" if value < 0 else "") + "₹" + ",".join(groups) + "." + paise


@app.get("/")
def home():
    today = date.today()
    settings = safe_settings()
    expenses, dues, marks = load("expenses", []), load("dues", []), load("marks", [])

    # Validate legacy JSON rows before using them in calculations or templates.
    clean_expenses, clean_dues, clean_marks = [], [], []
    for index, item in enumerate(expenses):
        try:
            entry_date = date.fromisoformat(item["date"])
            value = number(item["amount"], minimum=0)
            if item.get("kind") not in ("in", "out"):
                continue
            clean_expenses.append({**item, "amount": value, "date": entry_date.isoformat(), "position": index})
        except (KeyError, TypeError, ValueError):
            continue

    for index, item in enumerate(dues):
        try:
            clean_dues.append({**item, "amount": number(item["amount"], minimum=0), "done": bool(item.get("done")), "position": index})
        except (KeyError, TypeError, ValueError):
            continue

    for index, item in enumerate(marks):
        try:
            mark_date = date.fromisoformat(item["date"])
            label = str(item.get("label", "Reminder")).strip()[:80]
            if label:
                clean_marks.append({**item, "date": mark_date.isoformat(), "label": label, "position": index})
        except (KeyError, TypeError, ValueError):
            continue

    # Aggregate all activity once. Both the dashboard and calendar use these maps.
    by_day = defaultdict(float)
    income_by_day = defaultdict(float)
    entries_by_day = defaultdict(list)
    by_month = defaultdict(float)
    by_place = defaultdict(float)
    weekly = [0.0] * 4
    spent_total = received_total = 0.0
    current_month = today.strftime("%Y-%m")
    spent_month = spent_today = 0.0

    for entry in clean_expenses:
        day = date.fromisoformat(entry["date"])
        key, value = day.isoformat(), entry["amount"]
        entries_by_day[key].append(entry)
        if entry["kind"] == "in":
            received_total += value
            income_by_day[key] += value
            continue
        spent_total += value
        by_day[key] += value
        by_month[day.strftime("%Y-%m")] += value
        if key == today.isoformat():
            spent_today += value
        if day.strftime("%Y-%m") == current_month:
            spent_month += value
            by_place[entry.get("where") or "Other"] += value
            weekly[min((day.day - 1) // 7, 3)] += value

    marks_by_day = defaultdict(list)
    for mark in clean_marks:
        marks_by_day[mark["date"]].append(mark)

    pending = [due for due in clean_dues if not due["done"]]
    to_pay = [due for due in pending if due.get("type") == "pay"]
    to_receive = [due for due in pending if due.get("type") == "get"]

    budget, goal = settings["budget"], settings["goal"]
    limit = max(budget - goal, 0) if settings["saving"] == "on" else budget
    _, current_days = calendar.monthrange(today.year, today.month)

    # The calendar can independently browse a whole year, a month, or one day.
    view = request.args.get("view", "year")
    if view not in {"year", "month", "day"}:
        view = "year"
    try:
        calendar_year = int(request.args.get("year", today.year))
        if not 1900 <= calendar_year <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        calendar_year = today.year
    try:
        calendar_month = int(request.args.get("month_num", today.month))
        if not 1 <= calendar_month <= 12:
            raise ValueError
    except (TypeError, ValueError):
        calendar_month = today.month

    selected_day = parse_date(request.args.get("date"), today)
    if "date" not in request.args:
        selected_day = date(calendar_year, calendar_month, min(today.day, calendar.monthrange(calendar_year, calendar_month)[1]))
    else:
        calendar_year, calendar_month = selected_day.year, selected_day.month

    month_start = date(calendar_year, calendar_month, 1)
    month_end = date(calendar_year, calendar_month, calendar.monthrange(calendar_year, calendar_month)[1])
    month_weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(calendar_year, calendar_month)
    month_total = sum(value for key, value in by_day.items() if key.startswith(f"{calendar_year:04d}-{calendar_month:02d}-"))
    month_income = sum(value for key, value in income_by_day.items() if key.startswith(f"{calendar_year:04d}-{calendar_month:02d}-"))
    month_transactions = sum(len(entries_by_day[key]) for key in entries_by_day if key.startswith(f"{calendar_year:04d}-{calendar_month:02d}-"))
    month_active_days = sum(1 for key in entries_by_day if key.startswith(f"{calendar_year:04d}-{calendar_month:02d}-"))
    month_marks = sum(len(marks_by_day[key]) for key in marks_by_day if key.startswith(f"{calendar_year:04d}-{calendar_month:02d}-"))

    year_months = []
    year_spent = year_income = year_transactions = year_marks = 0
    for month_number in range(1, 13):
        prefix = f"{calendar_year:04d}-{month_number:02d}-"
        spent = sum(value for key, value in by_day.items() if key.startswith(prefix))
        income = sum(value for key, value in income_by_day.items() if key.startswith(prefix))
        transaction_count = sum(len(entries_by_day[key]) for key in entries_by_day if key.startswith(prefix))
        mark_count = sum(len(marks_by_day[key]) for key in marks_by_day if key.startswith(prefix))
        year_months.append({
            "number": month_number,
            "name": calendar.month_name[month_number],
            "short": calendar.month_abbr[month_number],
            "spent": spent,
            "income": income,
            "transactions": transaction_count,
            "marks": mark_count,
            "weeks": calendar.Calendar(firstweekday=0).monthdayscalendar(calendar_year, month_number),
        })
        year_spent += spent
        year_income += income
        year_transactions += transaction_count
        year_marks += mark_count

    selected_key = selected_day.isoformat()
    selected_entries = sorted(entries_by_day.get(selected_key, []), key=lambda item: item.get("where", "").lower())
    selected_out = sum(item["amount"] for item in selected_entries if item["kind"] == "out")
    selected_in = sum(item["amount"] for item in selected_entries if item["kind"] == "in")
    selected_marks = marks_by_day.get(selected_key, [])
    month_names = [calendar.month_name[i] for i in range(1, 13)]

    # A compact recent report keeps months with activity, newest first.
    report = [{
        "label": date.fromisoformat(key + "-01").strftime("%B %Y"),
        "total": value,
        "percent": percent(value, budget),
        "over": value > budget,
    } for key, value in sorted(by_month.items(), reverse=True)[:6]]
    categories = sorted(by_place.items(), key=lambda pair: pair[1], reverse=True)[:5]
    top_place = max(by_place, key=by_place.get) if by_place else "—"
    safe_today = max(limit - spent_month, 0) / (current_days - today.day + 1)

    return render_template(
        "index.html", settings=settings, today=today,
        greeting=("Good morning" if datetime.now().hour < 12 else "Good afternoon" if datetime.now().hour < 17 else "Good evening"),
        month_name=today.strftime("%B %Y"), current_month=current_month,
        balance=settings["balance"] + received_total - spent_total,
        spent=spent_total, received=received_total, spent_month=spent_month,
        spent_today=spent_today, saved=max(budget - spent_month, 0),
        budget=budget, goal=goal, limit=limit, room=limit - spent_month,
        safe_today=safe_today, percent_used=percent(spent_month, budget),
        weeks=weekly, tallest=max(max(weekly), 1),
        recent=list(reversed(clean_expenses))[:6], to_pay=to_pay, to_receive=to_receive,
        owe=sum(item["amount"] for item in to_pay), owed=sum(item["amount"] for item in to_receive),
        report=report, categories=categories, category_max=max([v for _, v in categories] or [1]),
        top_place=top_place, top_amount=max(by_place.values(), default=0),
        view=view, calendar_year=calendar_year, calendar_month=calendar_month,
        calendar_month_name=calendar.month_name[calendar_month], month_weeks=month_weeks,
        month_start=month_start, month_end=month_end, month_total=month_total,
        month_income=month_income, month_transactions=month_transactions, month_active_days=month_active_days, month_marks=month_marks,
        year_months=year_months, year_spent=year_spent, year_income=year_income,
        year_transactions=year_transactions, year_marks=year_marks,
        selected_day=selected_day, selected_key=selected_key,
        selected_entries=selected_entries, selected_out=selected_out,
        selected_in=selected_in, selected_marks=selected_marks,
        by_day=by_day, income_by_day=income_by_day, entries_by_day=entries_by_day,
        marks_by_day=marks_by_day, month_names=month_names,
        previous_year=calendar_year - 1, next_year=calendar_year + 1,
        previous_month=(month_start - timedelta(days=1)),
        next_month=(month_end + timedelta(days=1)),
        previous_day=selected_day - timedelta(days=1), next_day=selected_day + timedelta(days=1),
        days_in_month=current_days,
    )


@app.post("/add")
def add():
    try:
        entry = {key: request.form.get(key, "").strip() for key in ("where", "what", "date", "kind")}
        entry["amount"] = amount(request.form.get("amount", ""))
        date.fromisoformat(entry["date"])
        if not entry["where"] or entry["kind"] not in ("out", "in"):
            raise ValueError
        data = load("expenses", [])
        data.append(entry)
        save("expenses", data)
        flash("Transaction added successfully.", "success")
    except (ValueError, TypeError, OSError):
        flash("Check the date and amount, then try again.", "error")
    return_page = request.form.get("return_page", "overview")
    if return_page == "calendar":
        entry_date = parse_date(request.form.get("date"), date.today())
        return_view = request.form.get("return_view", "month")
        if return_view == "day":
            return redirect(url_for("home", view="day", date=entry_date.isoformat()) + "#calendar")
        if return_view == "year":
            return redirect(url_for("home", view="year", year=entry_date.year) + "#calendar")
        return redirect(url_for("home", view="month", year=entry_date.year, month_num=entry_date.month) + "#calendar")
    return redirect(url_for("home") + "#overview")


@app.post("/delete/<int:index>")
def delete(index):
    data = load("expenses", [])
    if 0 <= index < len(data):
        data.pop(index)
        save("expenses", data)
        flash("Transaction deleted.", "success")
    else:
        flash("That transaction was not found.", "error")
    if request.form.get("return_view") == "day":
        selected = parse_date(request.form.get("date"), date.today())
        return redirect(url_for("home", view="day", date=selected.isoformat()) + "#calendar")
    return redirect(url_for("home") + "#overview")


@app.post("/due")
def add_due():
    try:
        due = {key: request.form.get(key, "").strip() for key in ("person", "note", "type")}
        due.update(amount=amount(request.form.get("amount", "")), done=False)
        if not due["person"] or due["type"] not in ("pay", "get"):
            raise ValueError
        data = load("dues", [])
        data.append(due)
        save("dues", data)
        flash("Reminder saved.", "success")
    except (ValueError, TypeError, OSError):
        flash("Enter a person, a valid amount, and a reminder type.", "error")
    return redirect(url_for("home") + "#dues")


@app.post("/clear/<int:index>")
def clear(index):
    dues = load("dues", [])
    if not 0 <= index < len(dues) or dues[index].get("done"):
        flash("That reminder is unavailable.", "error")
        return redirect(url_for("home") + "#dues")
    due = dues[index]
    try:
        due_amount = number(due["amount"], minimum=0)
        if due.get("type") not in ("pay", "get"):
            raise ValueError
        dues[index]["done"] = True
        expenses = load("expenses", [])
        expenses.append({
            "amount": due_amount, "where": "Due cleared",
            "what": f"{due.get('note', 'Reminder')} ({due.get('person', '—')})",
            "date": date.today().isoformat(), "kind": "in" if due["type"] == "get" else "out",
        })
        save("expenses", expenses)
        save("dues", dues)
        flash("Reminder marked as cleared.", "success")
    except (KeyError, TypeError, ValueError, OSError):
        flash("This reminder contains invalid information.", "error")
    return redirect(url_for("home") + "#dues")


@app.post("/settings")
def update_settings():
    try:
        settings = {
            "name": request.form.get("name", "Friend").strip()[:40] or "Friend",
            "balance": number(request.form.get("balance", 0)),
            "budget": amount(request.form.get("budget", "")),
            "goal": number(request.form.get("goal", 0), minimum=0),
            "saving": "on" if request.form.get("saving") == "on" else "off",
        }
        save("settings", settings)
        flash("Your settings were updated.", "success")
    except (ValueError, TypeError, OSError):
        flash("Please enter valid budget and savings values.", "error")
    return redirect(url_for("home") + "#overview")


@app.post("/mark")
def add_mark():
    try:
        mark_date = date.fromisoformat(request.form.get("date", ""))
        label = request.form.get("label", "").strip()[:80]
        if not label:
            raise ValueError
        marks = load("marks", [])
        marks.append({"date": mark_date.isoformat(), "label": label})
        save("marks", marks)
        flash("Calendar mark saved.", "success")
        return redirect(url_for("home", view="day", date=mark_date.isoformat()) + "#calendar")
    except (ValueError, TypeError, OSError):
        flash("Choose a valid date and enter a short label.", "error")
        return redirect(url_for("home", view="year") + "#calendar")


@app.post("/mark/delete/<int:index>")
def delete_mark(index):
    marks = load("marks", [])
    if 0 <= index < len(marks):
        marks.pop(index)
        save("marks", marks)
        flash("Calendar mark removed.", "success")
    else:
        flash("That calendar mark was not found.", "error")
    return redirect(url_for("home", view="day", date=request.form.get("date", date.today().isoformat())) + "#calendar")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.getenv("FLASK_DEBUG") == "1")
