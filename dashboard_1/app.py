"""
Zippto Night Owl — Live Dashboard  (dashboard_1)
Matches mainnotebook.ipynb logic exactly.
Run:   streamlit run app.py
Deploy: GitHub → Streamlit Community Cloud
"""

import json, sqlite3, os
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import streamlit as st

# ── page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── constants ─────────────────────────────────────────────────────────────────
LAUNCH   = pd.Timestamp("2026-09-28 00:00:00")
CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai",       "bombay": "Mumbai",
    "gurugram": "Gurugram",   "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
CNIGHT   = "#e74c3c"
CDAY     = "#3498db"
TEMPLATE = "plotly_white"

# ── data loading (cached) ─────────────────────────────────────────────────────
@st.cache_data(show_spinner="Loading data...")
def load_all():
    import pathlib, urllib.request, zipfile, tempfile

    DATA_URL = ("https://d2ufls9ug2ki79.cloudfront.net/uploaded/"
                "1797833337810-zippto_night_owl_v1.1.zip")

    # Priority 1: datasets/ next to app.py (local dev)
    _here = pathlib.Path(__file__).parent
    local = _here / "datasets"

    # Priority 2: datasets/ at repo root (one level up)
    if not (local / "orders.csv").exists():
        local = _here.parent / "datasets"

    # Priority 3: download from CloudFront (Streamlit Cloud, no committed data)
    if not (local / "orders.csv").exists():
        tmp  = pathlib.Path(tempfile.gettempdir()) / "zippto_data"
        zzip = pathlib.Path(tempfile.gettempdir()) / "zippto.zip"
        tmp.mkdir(exist_ok=True)
        if not (tmp / "orders.csv").exists():
            with st.spinner("Downloading dataset (one-time ~15 MB)..."):
                urllib.request.urlretrieve(DATA_URL, zzip)
                with zipfile.ZipFile(zzip, "r") as z:
                    z.extractall(tmp)
        local = tmp

    base = str(local)

    orders     = pd.read_csv(f"{base}/orders.csv")
    customers  = pd.read_csv(f"{base}/customers.csv")
    stores     = pd.read_csv(f"{base}/stores.csv")
    experiment = pd.read_csv(f"{base}/experiment_assignment.csv")
    rcost      = pd.read_csv(f"{base}/cost_rider_by_hour.csv")
    cost_sheet = json.load(open(f"{base}/cost_sheet.json"))

    # M1: clean
    oc = orders.copy()
    oc["source_priority"] = oc["source_system"].map({"app": 1, "legacy_pos": 2}).fillna(3)
    oc = (oc.sort_values("source_priority")
            .drop_duplicates("order_id", keep="first")
            .drop(columns="source_priority"))
    oc = oc[oc["is_test"] == False].copy()
    oc["city_clean"] = oc["city"].str.strip().str.lower().map(CITY_MAP)
    is_utc = oc["source_system"].eq("legacy_pos")
    oc["created_at_ist"] = pd.NaT
    oc.loc[is_utc, "created_at_ist"] = (
        pd.to_datetime(oc.loc[is_utc, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata").dt.tz_localize(None))
    oc.loc[~is_utc, "created_at_ist"] = pd.to_datetime(oc.loc[~is_utc, "created_at"])
    oc["hour"]      = oc["created_at_ist"].dt.hour
    oc["hour_band"] = pd.cut(oc["hour"], bins=[-1, 3, 23], labels=["Night", "Day"])

    # M2: economics
    df = oc[(oc["status"] == "DELIVERED") & (oc["created_at_ist"] >= LAUNCH)].copy()
    rcost_map = dict(zip(rcost["hour"], rcost["rider_cost_per_order"]))
    df["rider_cost"]           = df["hour"].map(rcost_map)
    df["net_revenue"]          = 0.22 * (df["gmv"] - df["discount"]) + df["delivery_fee"]
    df["contrib_before_store"] = (df["net_revenue"]
                                   - df["rider_cost"]
                                   - cost_sheet["packaging_cost_per_order"])
    night_stores    = stores[stores["night_enabled"] == True]
    last_date       = df["created_at_ist"].max().normalize()
    num_nights      = len(pd.date_range(LAUNCH.normalize(), last_date, freq="D"))
    total_store     = (len(night_stores)
                       * cost_sheet["night_store_cost_per_store_per_night_inr"] * num_nights)
    n_night         = len(df[df["hour_band"] == "Night"])
    store_per_night = total_store / n_night if n_night > 0 else 0
    df["contribution"] = (df["contrib_before_store"]
                          - np.where(df["hour_band"] == "Night", store_per_night, 0))
    df["week"]    = ((df["created_at_ist"] - LAUNCH).dt.days // 7 + 1).clip(lower=1)
    df["on_time"] = (df["delivered_minutes"] <= df["promised_minutes"]).astype(float)

    exp = experiment[["customer_id", "experiment_group"]].copy()
    return oc, df, stores, exp, customers, rcost, cost_sheet, store_per_night, orders

oc, df, stores, exp, customers, rcost, cost_sheet, store_per_night, raw_orders = load_all()

# ── chart style constants ─────────────────────────────────────────────────────
FONT_TITLE  = dict(size=15, color="#1a1a1a", family="Arial Black, Arial, sans-serif")
FONT_AXIS   = dict(size=13, color="#333333", family="Arial, sans-serif")
FONT_TICK   = dict(size=12, color="#333333", family="Arial, sans-serif")
FONT_LEGEND = dict(size=13, color="#1a1a1a", family="Arial, sans-serif")
FONT_LABEL  = dict(size=12, color="#1a1a1a", family="Arial, sans-serif")
GRID_COLOR  = "#e8e8e8"
LINE_W      = 3
MARKER_S    = 9
CNIGHT      = "#e74c3c"
CDAY        = "#3498db"
TEMPLATE    = "plotly_white"

def _base_fig(title, xlabel, ylabel, h=400):
    fig = go.Figure()
    fig.update_layout(
        title=dict(
            text=f"<b>{title}</b>",
            font=FONT_TITLE,
            x=0.0, xanchor="left",
            y=0.97, yanchor="top",
            pad=dict(l=0, t=0),
        ),
        template=TEMPLATE,
        height=h,
        margin=dict(t=55, b=90, l=75, r=20),
        legend=dict(
            orientation="h",
            yanchor="top", y=-0.22,
            xanchor="center", x=0.5,
            font=FONT_LEGEND,
            bgcolor="rgba(255,255,255,0.95)",
            bordercolor="#cccccc", borderwidth=1,
            tracegroupgap=4,
        ),
        xaxis=dict(
            title=dict(text=f"<b>{xlabel}</b>", font=FONT_AXIS, standoff=12),
            tickfont=FONT_TICK,
            showgrid=True, gridcolor=GRID_COLOR, gridwidth=1,
            linecolor="#aaaaaa", linewidth=1.5,
        ),
        yaxis=dict(
            title=dict(text=f"<b>{ylabel}</b>", font=FONT_AXIS, standoff=10),
            tickfont=FONT_TICK,
            showgrid=True, gridcolor=GRID_COLOR, gridwidth=1,
            linecolor="#aaaaaa", linewidth=1.5,
        ),
        plot_bgcolor="white",
        paper_bgcolor="white",
        hoverlabel=dict(font_size=13, bgcolor="white",
                        bordercolor="#cccccc", font_color="#1a1a1a"),
    )
    return fig

def line_chart(data_dict, title, xlabel, ylabel, h=380):
    if not data_dict:
        fig = _base_fig(title + " — no data", xlabel, ylabel, h)
        return fig
    fig = _base_fig(title, xlabel, ylabel, h)
    for name, (xs, ys, color) in data_dict.items():
        fig.add_trace(go.Scatter(
            x=xs, y=ys, name=f"<b>{name}</b>",
            mode="lines+markers+text",
            line=dict(color=color, width=LINE_W),
            marker=dict(color=color, size=MARKER_S,
                        line=dict(color="white", width=1.5)),
            text=[f"{v:,.0f}" for v in ys],
            textposition="top center",
            textfont=dict(size=11, color=color),
            hovertemplate=f"<b>{name}</b><br>Week %{{x}}<br>%{{y:,.1f}}<extra></extra>",
        ))
    return fig

def bar_chart(data_dict, title, xlabel, ylabel, h=380, zero_line=False):
    fig = _base_fig(title, xlabel, ylabel, h)
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.08)
    for name, (xs, ys, color) in data_dict.items():
        fig.add_trace(go.Bar(
            x=xs, y=ys, name=f"<b>{name}</b>",
            marker_color=color,
            marker_line=dict(color="white", width=0.8),
            text=[f"₹{v:.1f}" for v in ys],
            textposition="outside",
            textfont=dict(size=12, color=color),
            hovertemplate=f"<b>{name}</b><br>%{{x}}<br>₹%{{y:.2f}}<extra></extra>",
            width=0.35,
        ))
    if zero_line:
        fig.add_hline(y=0, line_dash="solid", line_color="#555555", line_width=1.5)
    return fig

# ── sidebar filters ───────────────────────────────────────────────────────────
st.sidebar.title("🦉 Filters")

all_cities = sorted(df["city_clean"].dropna().unique())
sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)

sel_period = st.sidebar.radio("Period", ["All", "Night (00–04)", "Day (04–23)"])

wmin = int(df["week"].min())
wmax = int(df["week"].max())
sel_weeks = st.sidebar.slider("Weeks since launch", wmin, wmax, (wmin, wmax))

sel_exp = st.sidebar.multiselect(
    "Experiment group",
    ["free_delivery", "control", "unassigned"],
    default=["free_delivery", "control", "unassigned"])

st.sidebar.markdown("---")
st.sidebar.caption("Zippto Night Owl v1.1 · 4 cities · 16 weeks")

# ── apply filters ──────────────────────────────────────────────────────────────
fdf = df[df["city_clean"].isin(sel_cities)].copy()
fdf = fdf[fdf["week"].between(sel_weeks[0], sel_weeks[1])]
if sel_period == "Night (00–03)":
    fdf = fdf[fdf["hour_band"] == "Night"]
elif sel_period == "Day (04–23)":
    fdf = fdf[fdf["hour_band"] == "Day"]
fdf = fdf.merge(exp, on="customer_id", how="left")
fdf["experiment_group"] = fdf["experiment_group"].fillna("unassigned")
fdf = fdf[fdf["experiment_group"].isin(sel_exp)]

# ── title + early stop ────────────────────────────────────────────────────────
st.title("🦉 Zippto Night Owl — Operations Dashboard")
if fdf.empty:
    st.warning("No orders match the selected filters. Adjust the sidebar.")
    st.stop()
st.caption(f"**{len(fdf):,}** delivered orders · since launch · filters applied")

# ── KPIs ──────────────────────────────────────────────────────────────────────
refunds = oc[oc["status"] == "REFUNDED"].copy()
refunds["base_id"]       = refunds["order_id"].str.replace(r"-R$", "", regex=True)
refunds["refund_amount"] = refunds["gmv"].abs()
ref_city  = refunds[refunds["city_clean"].isin(sel_cities)]
total_gmv = fdf["gmv"].sum()
net_gmv   = total_gmv - ref_city["refund_amount"].sum()
aov       = fdf["gmv"].mean()
margin    = fdf["contribution"].mean()
ont_df    = fdf.dropna(subset=["delivered_minutes"])
ontime_pct = ((ont_df["delivered_minutes"] <= ont_df["promised_minutes"]).mean() * 100
               if len(ont_df) > 0 else 0.0)
night_pct  = (fdf["hour_band"] == "Night").mean() * 100

c1,c2,c3,c4,c5,c6 = st.columns(6)
c1.metric("Orders",       f"{len(fdf):,}")
c2.metric("Net GMV",      f"₹{net_gmv/1e6:.2f}M")
c3.metric("AOV",          f"₹{aov:.0f}")
c4.metric("Margin/order", f"₹{margin:.1f}",
          delta="▲ positive" if margin > 0 else "▼ negative",
          delta_color="normal" if margin > 0 else "inverse")
c5.metric("On-time %",    f"{ontime_pct:.1f}%")
c6.metric("Night share",  f"{night_pct:.1f}%")
st.markdown("---")

# ── helper: build per-period series from grouped dataframe ───────────────────
def period_series(grouped_df, period_col, val_col):
    """Returns dict {period: (x, y, color)} from a grouped df."""
    result = {}
    for period in sorted(grouped_df[period_col].unique()):
        sub   = grouped_df[grouped_df[period_col] == period].sort_values("week")
        color = CNIGHT if period == "Night" else CDAY
        result[period] = (sub["week"].tolist(), sub[val_col].tolist(), color)
    return result

# ── row 1: Weekly Orders + Weekly GMV ────────────────────────────────────────
col1, col2 = st.columns(2)
with col1:
    w1 = (fdf.groupby(["week","hour_band"], observed=True)["order_id"]
          .count().reset_index(name="orders"))
    w1["period"] = w1["hour_band"].astype(str)
    st.plotly_chart(
        line_chart(period_series(w1,"period","orders"),
                   "Weekly Orders — Night vs Day",
                   "Week since launch","Orders"),
        use_container_width=True)
with col2:
    w2 = (fdf.groupby(["week","hour_band"], observed=True)["gmv"]
          .sum().reset_index(name="gmv"))
    w2["period"] = w2["hour_band"].astype(str)
    st.plotly_chart(
        line_chart(period_series(w2,"period","gmv"),
                   "Weekly GMV — Night vs Day",
                   "Week since launch","GMV (Rs)"),
        use_container_width=True)

# ── row 2: AOV by week + Margin by city ──────────────────────────────────────
col3, col4 = st.columns(2)
with col3:
    w3 = (fdf.groupby(["week","hour_band"], observed=True)["gmv"]
          .mean().reset_index(name="aov"))
    w3["period"] = w3["hour_band"].astype(str)
    st.plotly_chart(
        line_chart(period_series(w3,"period","aov"),
                   "Average Order Value (AOV) by Week",
                   "Week since launch","Avg GMV (Rs)"),
        use_container_width=True)
with col4:
    cm = (fdf.groupby(["city_clean","hour_band"], observed=True)["contribution"]
          .mean().reset_index())
    cm["period"] = cm["hour_band"].astype(str)
    if cm.empty:
        st.info("No margin data for selected filters.")
    else:
        cities = sorted(cm["city_clean"].unique())
        bar_data = {}
        for period in ["Day","Night"]:
            sub   = cm[cm["period"]==period].set_index("city_clean")
            vals  = [sub["contribution"].get(c, 0) for c in cities]
            color = CNIGHT if period=="Night" else CDAY
            bar_data[period] = (cities, vals, color)
        fig4 = bar_chart(bar_data,
                         "Contribution per Order by City",
                         "City","Rs / order", zero_line=True)
        yabs = cm["contribution"].abs().max()
        fig4.update_yaxes(range=[-(yabs * 1.45), yabs * 1.45])
        fig4.update_layout(height=420)
        st.plotly_chart(fig4, use_container_width=True)

# ── row 3: On-time % + Repeat rate ───────────────────────────────────────────
col5, col6 = st.columns(2)
with col5:
    ont = fdf.dropna(subset=["delivered_minutes"]).copy()
    ont["on_time"] = (ont["delivered_minutes"] <= ont["promised_minutes"]).astype(float)
    w5 = (ont.groupby(["week","hour_band"], observed=True)["on_time"]
          .mean().mul(100).reset_index(name="on_time_pct"))
    w5["period"] = w5["hour_band"].astype(str)
    fig5 = line_chart(period_series(w5,"period","on_time_pct"),
                      "On-time Delivery % by Week",
                      "Week since launch","On-time %")
    fig5.update_yaxes(range=[0, 100])
    st.plotly_chart(fig5, use_container_width=True)
with col6:
    rows = []
    for w in sorted(fdf["week"].unique()):
        sub = fdf[fdf["week"] <= w]
        nc  = sub[sub["hour_band"] == "Night"].groupby("customer_id")["order_id"].count()
        if len(nc) == 0:
            continue
        rows.append({"week": int(w), "rr": round((nc >= 2).mean() * 100, 2)})
    rr = pd.DataFrame(rows)
    if rr.empty:
        st.info("No night orders in selected range for repeat-rate chart.")
    else:
        fig6 = line_chart(
            {"Night Repeat Rate": (rr["week"].tolist(), rr["rr"].tolist(), "#9b59b6")},
            "Cumulative Night Repeat Rate", "Week (cumulative)", "Repeat rate %")
        st.plotly_chart(fig6, use_container_width=True)

# ── Experiment section ────────────────────────────────────────────────────────
st.markdown("---")
st.subheader("🧪 Experiment: Free Delivery vs Control")

exp_night = fdf[(fdf["hour_band"] == "Night") &
                (fdf["experiment_group"].isin(["free_delivery","control"]))].copy()
if exp_night.empty:
    st.info("Select 'free_delivery' and/or 'control' and include night orders "
            "to see experiment data.")
else:
    group_sizes = (exp[exp["experiment_group"].isin(["free_delivery","control"])]
                   .groupby("experiment_group")["customer_id"].count())

    ec1, ec2, ec3 = st.columns(3)
    for grp, col in [("control", ec1), ("free_delivery", ec2)]:
        sub   = exp_night[exp_night["experiment_group"] == grp]
        n_usr = group_sizes.get(grp, 1)
        col.metric(grp, f"{len(sub):,} night orders",
                   f"{len(sub)/n_usr:.4f} per assigned user")
    ctrl_r = (exp_night[exp_night["experiment_group"]=="control"].shape[0]
              / group_sizes.get("control", 1))
    free_r = (exp_night[exp_night["experiment_group"]=="free_delivery"].shape[0]
              / group_sizes.get("free_delivery", 1))
    lift   = (free_r / ctrl_r - 1) * 100 if ctrl_r > 0 else 0
    ec3.metric("Lift vs control", f"{lift:+.2f}%")

    ew = (exp_night.groupby(["week","experiment_group"])["order_id"]
          .count().reset_index(name="night_orders"))
    ew["users"]    = ew["experiment_group"].map(group_sizes)
    ew["per_user"] = ew["night_orders"] / ew["users"]

    exp_series = {}
    for grp in ["control","free_delivery"]:
        sub   = ew[ew["experiment_group"]==grp].sort_values("week")
        color = CDAY if grp=="control" else CNIGHT
        exp_series[grp] = (sub["week"].tolist(), sub["per_user"].tolist(), color)

    st.plotly_chart(
        line_chart(exp_series,
                   "Night Orders per Assigned User — by Week (Novelty Check)",
                   "Week since launch","Night orders / assigned user"),
        use_container_width=True)

# ── 12-question answer table ──────────────────────────────────────────────────
st.markdown("---")
with st.expander("📋 All 12 Business Questions — Answer Table", expanded=False):
    _oc, _df, _, _, _, _rcost, _cs, _, _raw = load_all()
    con = sqlite3.connect(":memory:")
    _oc.to_sql("orders",  con, index=False, if_exists="replace")
    _oc[_oc["status"]=="REFUNDED"].to_sql("refunds", con, index=False, if_exists="replace")
    _raw.to_sql("raw_orders", con, index=False, if_exists="replace")
    stores.to_sql("stores_cost", con, index=False, if_exists="replace")
    exp.to_sql("experiment", con, index=False, if_exists="replace")

    # build m2_result for Q6/Q7
    _df2 = _df.copy()
    rcost_map2  = dict(zip(rcost["hour"], rcost["rider_cost_per_order"]))
    _df2["rider_cost"]   = _df2["hour"].map(rcost_map2)
    _df2["net_revenue"]  = 0.22*(_df2["gmv"]-_df2["discount"])+_df2["delivery_fee"]
    _df2["contrib_before_store"] = (_df2["net_revenue"]
        - _df2["rider_cost"] - cost_sheet["packaging_cost_per_order"])
    ns2       = stores[stores["night_enabled"]==True]
    last2     = _df2["created_at_ist"].max().normalize()
    nn2       = len(pd.date_range(LAUNCH.normalize(), last2, freq="D"))
    sc2       = len(ns2)*cost_sheet["night_store_cost_per_store_per_night_inr"]*nn2
    city_c2   = (ns2.assign(city_clean=ns2["city"].str.strip().str.lower().map(CITY_MAP))
                 .groupby("city_clean")["store_id"].nunique())
    res2      = (_df2.groupby(["city_clean","hour_band"], observed=True)
                 .agg(orders=("order_id","count"),
                      contribution_before_store=("contrib_before_store","sum"))
                 .reset_index())
    res2["store_cost"] = np.where(res2["hour_band"]=="Night",
        res2["city_clean"].map(city_c2).fillna(0)*nn2
        *cost_sheet["night_store_cost_per_store_per_night_inr"], 0)
    res2["total_contribution"] = res2["contribution_before_store"]-res2["store_cost"]
    res2["contribution_margin_per_order"] = res2["total_contribution"]/res2["orders"]
    res2.to_sql("m2_result", con, index=False, if_exists="replace")

    QA = [
        ("Q1",  "Delivered orders (all 16 weeks)",
         "SELECT COUNT(*) delivered_orders FROM orders WHERE status='DELIVERED'"),
        ("Q2",  "Net GMV by city since launch (ranked)",
         """WITH g AS (SELECT city_clean city,SUM(gmv) gmv FROM orders
            WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' GROUP BY city_clean),
            r AS (SELECT o.city_clean city,SUM(ABS(r.gmv)) ref FROM refunds r
            JOIN orders o ON REPLACE(r.order_id,'-R','')=o.order_id
            WHERE o.status='DELIVERED' AND o.created_at_ist>='2026-09-28' GROUP BY o.city_clean)
            SELECT g.city,ROUND(g.gmv-COALESCE(r.ref,0),2) net_gmv,
            RANK() OVER(ORDER BY g.gmv-COALESCE(r.ref,0) DESC) rank
            FROM g LEFT JOIN r USING(city) ORDER BY rank"""),
        ("Q3",  "Night share % since launch",
         """SELECT ROUND(100.0*SUM(CASE WHEN hour_band='Night' THEN 1 ELSE 0 END)/COUNT(*),2) night_pct
            FROM orders WHERE status='DELIVERED' AND created_at_ist>='2026-09-28'"""),
        ("Q4",  "AOV night vs day since launch",
         """SELECT CASE WHEN hour_band='Night' THEN 'Night' ELSE 'Day' END period,
            ROUND(AVG(gmv),2) avg_gmv,COUNT(*) orders
            FROM orders WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' GROUP BY period"""),
        ("Q5",  "On-time % night vs day since launch",
         """SELECT CASE WHEN hour_band='Night' THEN 'Night' ELSE 'Day' END period,
            ROUND(100.0*SUM(CASE WHEN delivered_minutes<=promised_minutes THEN 1 ELSE 0 END)/COUNT(*),2) on_time_pct
            FROM orders WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' GROUP BY period"""),
        ("Q6",  "Contribution margin per order (night vs day)",
         """SELECT CASE WHEN hour_band='Night' THEN 'Night' ELSE 'Day' END typeof_order,
            SUM(orders) orders,
            ROUND((SUM(contribution_before_store)-SUM(store_cost))/SUM(orders),2) contribution_per_order,
            ROUND(SUM(store_cost)/SUM(orders),2) night_store_cost_per_order
            FROM m2_result GROUP BY typeof_order"""),
        ("Q7",  "City with most negative night margin",
         """SELECT city_clean city,
            ROUND((SUM(contribution_before_store)-SUM(store_cost))/SUM(orders),2) night_margin_per_order,
            SUM(orders) night_orders
            FROM m2_result WHERE hour_band='Night'
            GROUP BY city_clean ORDER BY night_margin_per_order"""),
        ("Q8",  "Night repeat rate",
         """WITH nc AS (SELECT customer_id,COUNT(*) n FROM orders
            WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' AND hour_band='Night'
            GROUP BY customer_id)
            SELECT COUNT(*) night_customers,
            SUM(CASE WHEN n>=2 THEN 1 ELSE 0 END) repeat_customers,
            ROUND(100.0*SUM(CASE WHEN n>=2 THEN 1 ELSE 0 END)/COUNT(*),2) repeat_rate_pct FROM nc"""),
        ("Q9",  "Refund rate night vs day since launch",
         """WITH g AS (SELECT hour_band,SUM(gmv) gmv FROM orders
            WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' GROUP BY hour_band),
            r AS (SELECT o.hour_band,SUM(ABS(rf.gmv)) ref FROM refunds rf
            JOIN orders o ON REPLACE(rf.order_id,'-R','')=o.order_id
            WHERE o.status='DELIVERED' AND o.created_at_ist>='2026-09-28' GROUP BY o.hour_band)
            SELECT CASE WHEN g.hour_band='Night' THEN 'Night' ELSE 'Day' END period,
            ROUND(g.gmv,2) gmv,ROUND(COALESCE(r.ref,0),2) refunded_gmv,
            ROUND(100.0*COALESCE(r.ref,0)/g.gmv,2) refund_rate_pct
            FROM g LEFT JOIN r USING(hour_band)"""),
        ("Q10", "Duplicate order rows removed during cleaning",
         """SELECT
                (SELECT COUNT(*) FROM raw_orders) -
                (SELECT COUNT(DISTINCT order_id) FROM raw_orders)
                AS duplicate_rows_removed"""),
        ("Q11", "Raw rows with timestamps stamped in UTC (legacy_pos source)",
         """SELECT COUNT(*) AS raw_utc_rows
            FROM raw_orders
            WHERE source_system = 'legacy_pos'"""),
        ("Q12", "Night orders per assigned user + lift",
         """WITH gs AS (SELECT experiment_group,COUNT(DISTINCT customer_id) users
            FROM experiment GROUP BY experiment_group),
            no AS (SELECT e.experiment_group,COUNT(*) night_orders FROM orders o
            JOIN experiment e USING(customer_id)
            WHERE o.status='DELIVERED' AND o.created_at_ist>='2026-09-28' AND o.hour_band='Night'
            GROUP BY e.experiment_group),
            rt AS (SELECT gs.experiment_group,gs.users,no.night_orders,
            1.0*no.night_orders/gs.users per_user FROM gs JOIN no USING(experiment_group))
            SELECT experiment_group,users,night_orders,ROUND(per_user,4) per_user,
            ROUND(100.0*(per_user/MAX(CASE WHEN experiment_group='control'
            THEN per_user END) OVER()-1),2) lift_pct FROM rt"""),
    ]

    for qnum, qtitle, sql in QA:
        st.markdown(f"**{qnum}: {qtitle}**")
        st.dataframe(pd.read_sql_query(sql, con),
                     hide_index=True, use_container_width=True)
    con.close()

# ── footer ─────────────────────────────────────────────────────────────────────
st.markdown("---")
st.caption("Zippto Night Owl · India AI Open Round 2 · "
           "Streamlit + Plotly · 340k orders · 16 weeks · 4 cities")
