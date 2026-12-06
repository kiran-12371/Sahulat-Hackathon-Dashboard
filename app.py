"""Sahulat service marketplace analytics dashboard."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


ROOT = Path(__file__).resolve().parent
BLUE = "#1769AA"
PALETTE = ["#1769AA", "#38A3D1", "#74C0E8", "#123B62", "#91AFC5", "#E8A23A"]


def locate_csv(exact_name: str, wildcard: str | None = None) -> Path:
    """Find a CSV in the project root or its data folder, using relative paths."""
    candidates = [ROOT / "data" / exact_name, ROOT / exact_name]
    if wildcard:
        for folder in (ROOT / "data", ROOT):
            if folder.exists():
                candidates.extend(sorted(folder.glob(wildcard)))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    searched = ", ".join(str(path.relative_to(ROOT)) for path in candidates[:2])
    raise FileNotFoundError(f"Could not find {exact_name}. Looked in: {searched}")


def load_csv(path: Path) -> tuple[pd.DataFrame, dict[str, int]]:
    frame = pd.read_csv(path)
    original_rows = len(frame)
    duplicate_rows = int(frame.duplicated().sum())
    if duplicate_rows:
        frame = frame.drop_duplicates().copy()
    return frame, {
        "rows": original_rows,
        "duplicate_rows": duplicate_rows,
        "missing_cells": int(frame.isna().sum().sum()),
    }


@st.cache_data(show_spinner=False)
def load_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, dict[str, int]]]:
    paths = {
        "Bookings": locate_csv("bookings_clean.csv"),
        "Customers": locate_csv("customers_clean.csv"),
        "Payments": locate_csv("payments_clean.csv", "payments_clean*.csv"),
    }
    raw: dict[str, pd.DataFrame] = {}
    quality: dict[str, dict[str, int]] = {}
    for label, path in paths.items():
        raw[label], quality[label] = load_csv(path)

    bookings, customers, payments = raw["Bookings"], raw["Customers"], raw["Payments"]
    for column in ("booked_at", "scheduled_for"):
        if column in bookings:
            bookings[column] = pd.to_datetime(bookings[column], errors="coerce")
    if "signup_date" in customers:
        customers["signup_date"] = pd.to_datetime(customers["signup_date"], errors="coerce")
    if "paid_at" in payments:
        payments["paid_at"] = pd.to_datetime(payments["paid_at"], errors="coerce")
    for frame, column in ((bookings, "quoted_price_pkr"), (payments, "amount_pkr")):
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    # Normalize display categories without changing the source files.
    for frame, columns in ((bookings, ("status", "area", "channel")),
                           (customers, ("area", "city", "gender", "preferred_language")),
                           (payments, ("method",))):
        for column in columns:
            if column in frame:
                frame[column] = frame[column].astype("string").str.strip()
    if "status" in bookings:
        bookings["status"] = bookings["status"].str.lower().map(
            {"completed": "Completed", "pending": "Pending", "in progress": "In Progress",
             "cancelled": "Cancelled", "no-show": "No-show"}
        ).fillna(bookings["status"].replace("", pd.NA)).fillna("Unknown")

    # IDs in the supplied customer table are unique. De-duplicate by key defensively
    # so a malformed input cannot multiply booking rows during the join.
    if "customer_id" in customers:
        customers = customers.drop_duplicates(subset=["customer_id"], keep="first")
    if "booking_id" in payments and "booking_id" in bookings:
        payment_summary = payments.groupby("booking_id", dropna=False).agg(
            payment_amount_pkr=("amount_pkr", "sum"),
            payment_count=("payment_id", "count"),
            fraud_flagged=("is_flagged_fraud", lambda values: (pd.to_numeric(values, errors="coerce") == 1).sum()),
        ).reset_index()
        bookings = bookings.merge(payment_summary, on="booking_id", how="left", validate="many_to_one")
    else:
        bookings["payment_amount_pkr"] = pd.NA
        bookings["payment_count"] = 0
        bookings["fraud_flagged"] = 0
    if "customer_id" in bookings and "customer_id" in customers:
        customer_fields = [c for c in ("customer_id", "full_name", "gender", "area", "city", "signup_date", "preferred_language") if c in customers]
        customer_fields = ["customer_id"] + [c for c in customer_fields if c != "customer_id"]
        bookings = bookings.merge(customers[customer_fields], on="customer_id", how="left", suffixes=("", "_customer"), validate="many_to_one")
    for col in ("payment_amount_pkr", "payment_count", "fraud_flagged"):
        if col in bookings:
            bookings[col] = bookings[col].fillna(0)
    return bookings, customers, payments, quality


def money(value: float) -> str:
    return f"PKR {value:,.0f}"


def filter_by_search(frame: pd.DataFrame, query: str) -> pd.DataFrame:
    if not query.strip() or frame.empty:
        return frame
    mask = frame.astype("string").fillna("").apply(
        lambda column: column.str.contains(query.strip(), case=False, regex=False)
    ).any(axis=1)
    return frame.loc[mask]


def download_button(frame: pd.DataFrame, label: str, filename: str, key: str) -> None:
    st.download_button(label, frame.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", key=key)


def style_chart(fig, height: int = 360):
    fig.update_layout(
        height=height, margin=dict(l=12, r=12, t=45, b=12),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color="#31465A"),
        legend_title_text="", hoverlabel=dict(bgcolor="white"),
    )
    fig.update_xaxes(showgrid=False, linecolor="#E4ECF3")
    fig.update_yaxes(gridcolor="#EAF0F5", zeroline=False)
    return fig


st.set_page_config(page_title="Sahulat | Business Dashboard", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap');
html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
.stApp { background: #F5F8FC; color: #172B3A; }
section[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid #E5EDF4; }
section[data-testid="stSidebar"] h1 { color: #123B62; }
.hero { background: linear-gradient(110deg,#123B62,#1769AA); color:white; padding:24px 28px; border-radius:16px; margin: 0 0 22px 0; }
.hero h1 { color:white; font-size:28px; margin:0 0 4px 0; }
.hero p { color:#DDEEFF; margin:0; }
div[data-testid="stMetric"] { background:white; border:1px solid #E8EEF4; border-radius:14px; padding:16px 18px; box-shadow:0 2px 8px rgba(22,62,97,.04); }
div[data-testid="stMetricLabel"] { color:#63798C; }
div[data-testid="stMetricValue"] { color:#123B62; }
h2, h3 { color:#173B5A; }
</style>
""", unsafe_allow_html=True)

try:
    bookings, customers, payments, quality = load_data()
except Exception as exc:  # Show actionable UI instead of a raw traceback for data issues.
    st.error(f"The dashboard could not load its CSV files: {exc}")
    st.info("Place bookings_clean.csv, customers_clean.csv, and payments_clean*.csv in this project folder or in a data/ subfolder.")
    st.stop()

st.sidebar.markdown("# Sahulat")
st.sidebar.caption("Service marketplace analytics")
page = st.sidebar.radio("Navigate", ["Overview", "Bookings", "Customers", "Payments", "Data quality"], label_visibility="collapsed")
st.sidebar.markdown("---")
st.sidebar.subheader("Dashboard filters")

valid_dates = bookings["booked_at"].dropna() if "booked_at" in bookings else pd.Series(dtype="datetime64[ns]")
if not valid_dates.empty:
    min_day, max_day = valid_dates.min().date(), valid_dates.max().date()
    selected = st.sidebar.date_input("Booking date range", value=(min_day, max_day), min_value=min_day, max_value=max_day)
    if isinstance(selected, (tuple, list)) and len(selected) == 2:
        start_day, end_day = selected
    else:
        start_day = end_day = selected
else:
    start_day = end_day = None

area_options = sorted(bookings["area"].dropna().unique().tolist()) if "area" in bookings else []
status_options = sorted(bookings["status"].dropna().unique().tolist()) if "status" in bookings else []
channel_options = sorted(bookings["channel"].dropna().unique().tolist()) if "channel" in bookings else []
method_options = sorted(payments["method"].dropna().unique().tolist()) if "method" in payments else []
areas = st.sidebar.multiselect("Area", area_options, default=area_options)
statuses = st.sidebar.multiselect("Booking status", status_options, default=status_options)
channels = st.sidebar.multiselect("Booking channel", channel_options, default=channel_options)
methods = st.sidebar.multiselect("Payment method", method_options, default=method_options)

filtered_bookings = bookings.copy()
if start_day is not None and "booked_at" in filtered_bookings:
    filtered_bookings = filtered_bookings[filtered_bookings["booked_at"].dt.date.between(start_day, end_day)]
if "area" in filtered_bookings:
    filtered_bookings = filtered_bookings[filtered_bookings["area"].isin(areas)]
if "status" in filtered_bookings:
    filtered_bookings = filtered_bookings[filtered_bookings["status"].isin(statuses)]
if "channel" in filtered_bookings:
    filtered_bookings = filtered_bookings[filtered_bookings["channel"].isin(channels)]
filtered_payments = payments.copy()
if "booking_id" in filtered_payments and "booking_id" in filtered_bookings:
    filtered_payments = filtered_payments[filtered_payments["booking_id"].isin(filtered_bookings["booking_id"])]
if "method" in filtered_payments:
    filtered_payments = filtered_payments[filtered_payments["method"].isin(methods)]
filtered_customers = customers.copy()
if "customer_id" in filtered_customers and "customer_id" in filtered_bookings:
    filtered_customers = filtered_customers[filtered_customers["customer_id"].isin(filtered_bookings["customer_id"].dropna().unique())]

st.markdown(f'<div class="hero"><h1>{page}</h1><p>Sahulat service marketplace · Karachi · Insights from bookings, customers and payments</p></div>', unsafe_allow_html=True)

if page == "Overview":
    booking_count = len(filtered_bookings)
    completed_count = int((filtered_bookings["status"] == "Completed").sum()) if "status" in filtered_bookings else 0
    completion_rate = completed_count / booking_count * 100 if booking_count else 0
    revenue = float(filtered_payments["amount_pkr"].sum()) if "amount_pkr" in filtered_payments else 0
    unique_customers = int(filtered_bookings["customer_id"].nunique()) if "customer_id" in filtered_bookings else 0
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Bookings", f"{booking_count:,}")
    k2.metric("Completed", f"{completed_count:,}", f"{completion_rate:.1f}% of filtered bookings")
    k3.metric("Recorded payment value", money(revenue), f"{len(filtered_payments):,} transactions")
    k4.metric("Customers with bookings", f"{unique_customers:,}")

    left, right = st.columns((1.55, 1))
    monthly = filtered_bookings.dropna(subset=["booked_at"]).assign(month=lambda d: d["booked_at"].dt.to_period("M").dt.to_timestamp()).groupby("month", as_index=False).agg(Bookings=("booking_id", "count"), Completed=("status", lambda s: (s == "Completed").sum()))
    with left:
        st.subheader("Booking volume over time")
        if not monthly.empty:
            fig = px.line(monthly, x="month", y=["Bookings", "Completed"], markers=True, color_discrete_sequence=[BLUE, "#38A3D1"], labels={"month": "Month", "value": "Bookings", "variable": "Measure"})
            st.plotly_chart(style_chart(fig), use_container_width=True)
        else:
            st.info("No booking dates match the selected filters.")
    with right:
        st.subheader("Booking status mix")
        if not filtered_bookings.empty:
            status_counts = filtered_bookings["status"].value_counts().rename_axis("Status").reset_index(name="Bookings")
            fig = px.pie(status_counts, names="Status", values="Bookings", hole=.62, color_discrete_sequence=PALETTE)
            st.plotly_chart(style_chart(fig), use_container_width=True)
        else:
            st.info("No bookings match the selected filters.")

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Demand by area")
        area_data = filtered_bookings["area"].value_counts().rename_axis("Area").reset_index(name="Bookings").sort_values("Bookings")
        if not area_data.empty:
            fig = px.bar(area_data, x="Bookings", y="Area", orientation="h", color="Bookings", color_continuous_scale=[[0, "#B9DDF2"], [1, BLUE]])
            st.plotly_chart(style_chart(fig, 400), use_container_width=True)
    with c2:
        st.subheader("Payments by method")
        if not filtered_payments.empty:
            method_data = filtered_payments.groupby("method", as_index=False).agg(Transactions=("payment_id", "count"), Amount=("amount_pkr", "sum")).sort_values("Amount", ascending=False)
            fig = px.bar(method_data, x="method", y="Amount", color="method", color_discrete_sequence=PALETTE, labels={"method": "Payment method", "Amount": "Payment amount (PKR)"})
            st.plotly_chart(style_chart(fig), use_container_width=True)
        else:
            st.info("No payments match the selected filters.")

    st.subheader("Business insights")
    if booking_count:
        top_area = filtered_bookings["area"].value_counts().idxmax() if "area" in filtered_bookings else "the selected areas"
        top_channel = filtered_bookings["channel"].value_counts().idxmax() if "channel" in filtered_bookings else ""
        pay_coverage = filtered_bookings["payment_count"].gt(0).mean() * 100 if "payment_count" in filtered_bookings else 0
        st.markdown(f"- **{completion_rate:.1f}%** of filtered bookings are completed ({completed_count:,} of {booking_count:,}).")
        st.markdown(f"- **{top_area}** has the highest booking count in the current view ({int((filtered_bookings['area'] == top_area).sum()):,}).")
        if top_channel:
            st.markdown(f"- **{top_channel}** is the most-used booking channel in the current view.")
        st.markdown(f"- **{pay_coverage:.1f}%** of filtered bookings have at least one linked payment record. Recorded payment value is the sum of transaction amounts in the payment file.")
    download_button(filtered_bookings, "Download filtered bookings", "sahulat_filtered_bookings.csv", "overview-bookings")

elif page == "Bookings":
    st.subheader("Bookings explorer")
    st.caption("Search across all visible columns. Global date, area, status and channel filters apply here.")
    query = st.text_input("Search bookings", placeholder="Search booking, customer, provider, area…")
    view = filter_by_search(filtered_bookings, query)
    st.caption(f"Showing {len(view):,} of {len(filtered_bookings):,} bookings")
    st.dataframe(view, use_container_width=True, hide_index=True)
    download_button(view, "Download filtered bookings", "sahulat_filtered_bookings.csv", "bookings-download")
    st.subheader("Status by channel")
    if not filtered_bookings.empty:
        cross = filtered_bookings.groupby(["channel", "status"], dropna=False).size().reset_index(name="Bookings")
        fig = px.bar(cross, x="channel", y="Bookings", color="status", barmode="stack", color_discrete_sequence=PALETTE, labels={"channel": "Channel", "status": "Status"})
        st.plotly_chart(style_chart(fig), use_container_width=True)

elif page == "Customers":
    st.subheader("Customer overview")
    col1, col2, col3 = st.columns(3)
    col1.metric("Customers in filtered bookings", f"{filtered_customers['customer_id'].nunique():,}" if "customer_id" in filtered_customers else "0")
    if "preferred_language" in filtered_customers:
        col2.metric("Most common language", str(filtered_customers["preferred_language"].mode().iloc[0]) if not filtered_customers["preferred_language"].mode().empty else "—")
    if "city" in filtered_customers:
        col3.metric("Cities represented", f"{filtered_customers['city'].nunique():,}")
    col_left, col_right = st.columns(2)
    with col_left:
        st.subheader("Customer signups by month")
        if "signup_date" in filtered_customers:
            signups = filtered_customers.dropna(subset=["signup_date"]).assign(Month=lambda d: d["signup_date"].dt.to_period("M").dt.to_timestamp()).groupby("Month", as_index=False).agg(Customers=("customer_id", "nunique"))
            fig = px.line(signups, x="Month", y="Customers", markers=True, color_discrete_sequence=[BLUE])
            st.plotly_chart(style_chart(fig), use_container_width=True)
    with col_right:
        st.subheader("Preferred language")
        if "preferred_language" in filtered_customers:
            langs = filtered_customers["preferred_language"].fillna("Unknown").value_counts().rename_axis("Language").reset_index(name="Customers")
            fig = px.pie(langs, names="Language", values="Customers", hole=.58, color_discrete_sequence=PALETTE)
            st.plotly_chart(style_chart(fig), use_container_width=True)
    st.subheader("Customer records")
    query = st.text_input("Search customers", placeholder="Search name, customer ID, area, language…")
    view = filter_by_search(filtered_customers, query)
    st.caption(f"Showing {len(view):,} of {len(filtered_customers):,} customers")
    st.dataframe(view, use_container_width=True, hide_index=True)
    download_button(view, "Download filtered customers", "sahulat_filtered_customers.csv", "customers-download")

elif page == "Payments":
    st.subheader("Payments explorer")
    gross = float(filtered_payments["amount_pkr"].sum()) if "amount_pkr" in filtered_payments else 0
    flagged = int((pd.to_numeric(filtered_payments["is_flagged_fraud"], errors="coerce") == 1).sum()) if "is_flagged_fraud" in filtered_payments else 0
    avg_payment = float(filtered_payments["amount_pkr"].mean()) if len(filtered_payments) and "amount_pkr" in filtered_payments else 0
    p1, p2, p3 = st.columns(3)
    p1.metric("Transactions", f"{len(filtered_payments):,}")
    p2.metric("Recorded payment value", money(gross))
    p3.metric("Flagged transactions", f"{flagged:,}", f"Average {money(avg_payment)}")
    if not filtered_payments.empty and "paid_at" in filtered_payments:
        monthly_payments = filtered_payments.dropna(subset=["paid_at"]).assign(Month=lambda d: d["paid_at"].dt.to_period("M").dt.to_timestamp()).groupby("Month", as_index=False).agg(Amount=("amount_pkr", "sum"), Transactions=("payment_id", "count"))
        fig = px.line(monthly_payments, x="Month", y="Amount", markers=True, color_discrete_sequence=[BLUE], labels={"Amount": "Recorded payment value (PKR)"})
        st.plotly_chart(style_chart(fig), use_container_width=True)
    query = st.text_input("Search payments", placeholder="Search payment ID, booking ID, method…")
    view = filter_by_search(filtered_payments, query)
    st.caption(f"Showing {len(view):,} of {len(filtered_payments):,} transactions")
    st.dataframe(view, use_container_width=True, hide_index=True)
    download_button(view, "Download filtered payments", "sahulat_filtered_payments.csv", "payments-download")

else:
    st.subheader("Data quality and source coverage")
    st.caption("Quality checks run on the loaded source tables. Duplicate full rows are removed in memory only; the original CSVs are never changed.")
    table_rows = []
    for name, frame in (("Bookings", bookings), ("Customers", customers), ("Payments", payments)):
        stats = quality[name]
        table_rows.append({"Dataset": name, "Rows loaded": len(frame), "Duplicate rows removed": stats["duplicate_rows"], "Missing cells after duplicate cleanup": int(frame.isna().sum().sum()), "Columns": ", ".join(frame.columns)})
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)
    booking_ids = set(bookings["booking_id"].dropna()) if "booking_id" in bookings else set()
    customer_ids = set(customers["customer_id"].dropna()) if "customer_id" in customers else set()
    matched_customers = bookings["customer_id"].isin(customer_ids).sum() if "customer_id" in bookings and customer_ids else 0
    matched_payments = payments["booking_id"].isin(booking_ids).sum() if "booking_id" in payments and booking_ids else 0
    q1, q2, q3 = st.columns(3)
    q1.metric("Bookings linked to a customer", f"{matched_customers:,} / {len(bookings):,}")
    q2.metric("Payments linked to a booking", f"{matched_payments:,} / {len(payments):,}")
    q3.metric("Bookings with payment", f"{int(bookings['payment_count'].gt(0).sum()):,} / {len(bookings):,}")
    st.subheader("Missing values by column")
    quality_frames = []
    for name, frame in (("Bookings", bookings), ("Customers", customers), ("Payments", payments)):
        for column, missing in frame.isna().sum().items():
            if missing:
                quality_frames.append({"Dataset": name, "Column": column, "Missing": int(missing), "Missing %": round(missing / len(frame) * 100, 2) if len(frame) else 0})
    if quality_frames:
        st.dataframe(pd.DataFrame(quality_frames).sort_values(["Dataset", "Missing"], ascending=[True, False]), use_container_width=True, hide_index=True)
    else:
        st.success("No missing values found in the loaded source tables.")
    st.subheader("Source data preview")
    source = st.selectbox("Dataset", ["Bookings", "Customers", "Payments"])
    source_frame = {"Bookings": bookings, "Customers": customers, "Payments": payments}[source]
    st.dataframe(source_frame.head(100), use_container_width=True, hide_index=True)
    download_button(source_frame, f"Download {source.lower()} source table", f"sahulat_{source.lower()}.csv", "quality-download")
