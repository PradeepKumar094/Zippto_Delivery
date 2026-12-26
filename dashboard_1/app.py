"""
Zippto Night Owl — Live Dashboard  (dashboard_1)
Matches mainnotebook.ipynb logic exactly.
Run:   streamlit run app.py
Deploy: GitHub → Streamlit Community Cloud
"""

import json, sqlite3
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
CNIGHT = "#e74c3c"
CDAY   = "#3498db"

# ── data loading — cached, runs once per session ──────────────────────────────
@st.cache_data(show_spinner="Loading data...")
def load_all():
    import pathlib
    _here = pathlib.Path(__file__).parent
    base  = str(_here / "datasets")

    orders     = pd.read_csv(f"{base}/orders.csv")
    stores     = pd.read_csv(f"{base}/stores.csv")
    experiment = pd.read_csv(f"{base}/experiment_assignment.csv")
    rcost      = pd.read_csv(f"{base}/cost_rider_by_hour.csv")
    cost_sheet = json.load(open(f"{base}/cost_sheet.json"))

    # ── M1: clean ─────────────────────────────────────────────────────────────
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
    # use bool night flag — avoids categorical dtype issues with filters
    oc["is_night"]  = oc["hour"] < 4

    # ── M2: economics on delivered since launch ───────────────────────────────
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
    n_night         = df["is_night"].sum()
    store_per_night = total_store / n_night if n_night > 0 else 0
    df["contribution"] = (df["contrib_before_store"]
                          - df["is_night"].astype(float) * store_per_night)
    df["week"]    = ((df["created_at_ist"] - LAUNCH).dt.days // 7 + 1).clip(lower=1)
    df["on_time"] = (df["delivered_minutes"] <= df["promised_minutes"]).astype(float)
    # period label for charts
    df["period"]  = df["is_night"].map({True: "Night", False: "Day"})

    # ── pre-compute repeat rate by week (expensive loop — do it once here) ───
    # For each week w: cumulative night customers + % with >=2 orders
    night_df = df[df["is_night"]].copy()
    rr_rows = []
    cust_night_count: dict = {}
    for w in sorted(df["week"].unique()):
        week_night = night_df[night_df["week"] == w]
        for cid, cnt in week_night.groupby("customer_id")["order_id"].count().items():
            cust_night_count[cid] = cust_night_count.get(cid, 0) + cnt
        total = len(cust_night_count)
        if total == 0:
            continue
        repeat = sum(1 for v in cust_night_count.values() if v >= 2)
        rr_rows.append({"week": int(w), "rr": round(repeat / total * 100, 2)})
    repeat_rate_df = pd.DataFrame(rr_rows)

    exp = experiment[["customer_id", "experiment_group"]].copy()
    return oc, df, stores, exp, rcost, cost_sheet, store_per_night, orders, repeat_rate_df

(oc, df, stores, exp, rcost, cost_sheet,
 store_per_night, raw_orders, repeat_rate_full) = load_all()

# ── chart style ───────────────────────────────────────────────────────────────
FONT_T = dict(size=15, color="#1a1a1a", family="Arial Black, Arial, sans-serif")
FONT_A = dict(size=13, color="#333333", family="Arial, sans-serif")
FONT_K = dict(size=12, color="#333333", family="Arial, sans-serif")
FONT_L = dict(size=13, color="#1a1a1a", family="Arial, sans-serif")
GRID   = "#e8e8e8"

def _base(title, xlabel, ylabel, h=400):
    fig = go.Figure()
    fig.update_layout(
        title=dict(text=f"<b>{title}</b>", font=FONT_T,
                   x=0.0, xanchor="left", y=0.97, yanchor="top"),
        template="plotly_white", height=h,
        margin=dict(t=55, b=90, l=75, r=20),
        legend=dict(orientation="h", yanchor="top", y=-0.22,
                    xanchor="center", x=0.5, font=FONT_L,
                    bgcolor="rgba(255,255,255,0.95)",
                    bordercolor="#ccc", borderwidth=1),
        xaxis=dict(title=dict(text=f"<b>{xlabel}</b>", font=FONT_A, standoff=12),
                   tickfont=FONT_K, showgrid=True, gridcolor=GRID,
                   linecolor="#aaa", linewidth=1.5),
        yaxis=dict(title=dict(text=f"<b>{ylabel}</b>", font=FONT_A, standoff=10),
                   tickfont=FONT_K, showgrid=True, gridcolor=GRID,
                   linecolor="#aaa", linewidth=1.5),
        plot_bgcolor="white", paper_bgcolor="white",
        hoverlabel=dict(font_size=13, bgcolor="white",
                        bordercolor="#ccc", font_color="#1a1a1a"),
    )
    return fig

def line_chart(series, title, xlabel, ylabel, h=400):
    if not series:
        fig = _base(title + " — no data", xlabel, ylabel, h)
        return fig
    fig = _base(title, xlabel, ylabel, h)
    for name, (xs, ys, color) in series.items():
        fig.add_trace(go.Scatter(
            x=xs, y=ys, name=f"<b>{name}</b>",
            mode="lines+markers+text",
            line=dict(color=color, width=3),
            marker=dict(color=color, size=9, line=dict(color="white", width=1.5)),
            text=[f"{v:,.0f}" for v in ys],
            textposition="top center",
            textfont=dict(size=11, color=color),
            hovertemplate=f"<b>{name}</b><br>Week %{{x}}<br>%{{y:,.1f}}<extra></extra>",
        ))
    return fig

def bar_chart(series, title, xlabel, ylabel, h=420, zero_line=False):
    fig = _base(title, xlabel, ylabel, h)
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.08)
    for name, (xs, ys, color) in series.items():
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
        fig.add_hline(y=0, line_dash="solid", line_color="#555", line_width=1.5)
    return fig

# ── sidebar filters ───────────────────────────────────────────────────────────
st.sidebar.title("🦉 Filters")

all_cities = sorted(df["city_clean"].dropna().unique())
sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)

# FIX: option strings match exactly what we check below
sel_period = st.sidebar.radio("Period", ["All", "Night (00–03)", "Day (04–23)"])

wmin = int(df["week"].min())
wmax = int(df["week"].max())
sel_weeks = st.sidebar.slider("Weeks since launch", wmin, wmax, (wmin, wmax))

sel_exp = st.sidebar.multiselect(
    "Experiment group",
    ["free_delivery", "control", "unassigned"],
    default=["free_delivery", "control", "unassigned"])

st.sidebar.markdown("---")
st.sidebar.caption("Zippto Night Owl v1.1 · 4 cities · 16 weeks")

# ── apply filters ─────────────────────────────────────────────────────────────
fdf = df[df["city_clean"].isin(sel_cities)].copy()
fdf = fdf[fdf["week"].between(sel_weeks[0], sel_weeks[1])]

# FIX: exact string match — "Night (00–03)" and "Day (04–23)"
if sel_period == "Night (00–03)":
    fdf = fdf[fdf["is_night"] == True]
elif sel_period == "Day (04–23)":
    fdf = fdf[fdf["is_night"] == False]

fdf = fdf.merge(exp, on="customer_id", how="left")
fdf["experiment_group"] = fdf["experiment_group"].fillna("unassigned")
fdf = fdf[fdf["experiment_group"].isin(sel_exp)]

# ── title + early stop ────────────────────────────────────────────────────────
st.title("🦉 Zippto Night Owl — Operations Dashboard")
if fdf.empty:
    st.warning("No orders match the selected filters. Adjust the sidebar.")
    st.stop()
st.caption(f"**{len(fdf):,}** delivered orders · since launch · filters applied")

# ── KPIs (all respect filters) ────────────────────────────────────────────────
# refunds filtered by city + week
ref = oc[oc["status"] == "REFUNDED"].copy()
ref["base_id"]       = ref["order_id"].str.replace(r"-R$", "", regex=True)
ref["refund_amount"] = ref["gmv"].abs()
# only keep refunds whose original order is in fdf
ref_filtered = ref[ref["base_id"].isin(fdf["order_id"])]

total_gmv  = fdf["gmv"].sum()
net_gmv    = total_gmv - ref_filtered["refund_amount"].sum()
aov        = fdf["gmv"].mean()
margin     = fdf["contribution"].mean()
ont        = fdf.dropna(subset=["delivered_minutes"])
ontime_pct = ((ont["delivered_minutes"] <= ont["promised_minutes"]).mean() * 100
               if len(ont) > 0 else 0.0)
night_pct  = fdf["is_night"].mean() * 100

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

# ── helper: build series dict from filtered grouped df ────────────────────────
def mk_series(gdf, period_col, val_col):
    out = {}
    for p in sorted(gdf[period_col].unique()):
        sub = gdf[gdf[period_col] == p].sort_values("week")
        out[p] = (sub["week"].tolist(), sub[val_col].tolist(),
                  CNIGHT if p == "Night" else CDAY)
    return out

# ── row 1: Weekly Orders + GMV ────────────────────────────────────────────────
c1, c2 = st.columns(2)
with c1:
    w1 = (fdf.groupby(["week","period"])["order_id"]
          .count().reset_index(name="orders"))
    st.plotly_chart(line_chart(mk_series(w1,"period","orders"),
        "Weekly Orders — Night vs Day","Week since launch","Orders"),
        use_container_width=True)
with c2:
    w2 = (fdf.groupby(["week","period"])["gmv"]
          .sum().reset_index(name="gmv"))
    st.plotly_chart(line_chart(mk_series(w2,"period","gmv"),
        "Weekly GMV — Night vs Day","Week since launch","GMV (Rs)"),
        use_container_width=True)

# ── row 2: AOV by week + Contribution by city ─────────────────────────────────
c3, c4 = st.columns(2)
with c3:
    w3 = (fdf.groupby(["week","period"])["gmv"]
          .mean().reset_index(name="aov"))
    st.plotly_chart(line_chart(mk_series(w3,"period","aov"),
        "Average Order Value (AOV) by Week","Week since launch","Avg GMV (Rs)"),
        use_container_width=True)
with c4:
    cm = (fdf.groupby(["city_clean","period"])["contribution"]
          .mean().reset_index())
    if cm.empty:
        st.info("No margin data for selected filters.")
    else:
        cities = sorted(cm["city_clean"].unique())
        bar_data = {}
        for period, color in [("Day", CDAY), ("Night", CNIGHT)]:
            sub  = cm[cm["period"] == period].set_index("city_clean")
            vals = [float(sub["contribution"].get(c, 0)) for c in cities]
            bar_data[period] = (cities, vals, color)
        fig4 = bar_chart(bar_data, "Contribution per Order by City",
                         "City", "Rs / order", zero_line=True)
        yabs = cm["contribution"].abs().max()
        fig4.update_yaxes(range=[-(yabs * 1.5), yabs * 1.5])
        st.plotly_chart(fig4, use_container_width=True)

# ── row 3: On-time % + Repeat rate ───────────────────────────────────────────
c5, c6 = st.columns(2)
with c5:
    ont = fdf.dropna(subset=["delivered_minutes"]).copy()
    ont["on_time"] = (ont["delivered_minutes"] <= ont["promised_minutes"]).astype(float)
    w5 = (ont.groupby(["week","period"])["on_time"]
          .mean().mul(100).reset_index(name="on_time_pct"))
    fig5 = line_chart(mk_series(w5,"period","on_time_pct"),
                      "On-time Delivery % by Week",
                      "Week since launch","On-time %")
    fig5.update_yaxes(range=[0, 100])
    st.plotly_chart(fig5, use_container_width=True)
with c6:
    # FIX: use pre-computed repeat_rate_full; filter to selected week range
    rr = repeat_rate_full[
        repeat_rate_full["week"].between(sel_weeks[0], sel_weeks[1])
    ].copy()
    if rr.empty:
        st.info("No night orders in selected range.")
    else:
        fig6 = line_chart(
            {"Night Repeat Rate": (rr["week"].tolist(), rr["rr"].tolist(), "#9b59b6")},
            "Cumulative Night Repeat Rate", "Week (cumulative)", "Repeat rate %")
        st.plotly_chart(fig6, use_container_width=True)

# ── experiment section ────────────────────────────────────────────────────────
st.markdown("---")
st.subheader("🧪 Experiment: Free Delivery vs Control")

exp_night = fdf[fdf["is_night"] &
                fdf["experiment_group"].isin(["free_delivery","control"])].copy()
if exp_night.empty:
    st.info("Select 'free_delivery' and/or 'control' and Night period to see this.")
else:
    group_sizes = (exp[exp["experiment_group"].isin(["free_delivery","control"])]
                   .groupby("experiment_group")["customer_id"].count())

    ec1, ec2, ec3 = st.columns(3)
    for grp, col in [("control", ec1), ("free_delivery", ec2)]:
        sub   = exp_night[exp_night["experiment_group"] == grp]
        n_usr = group_sizes.get(grp, 1)
        col.metric(grp, f"{len(sub):,} night orders",
                   f"{len(sub)/n_usr:.4f} per assigned user")
    ctrl_r = exp_night[exp_night["experiment_group"]=="control"].shape[0] / group_sizes.get("control",1)
    free_r = exp_night[exp_night["experiment_group"]=="free_delivery"].shape[0] / group_sizes.get("free_delivery",1)
    lift   = (free_r / ctrl_r - 1) * 100 if ctrl_r > 0 else 0
    ec3.metric("Lift vs control", f"{lift:+.2f}%")

    ew = (exp_night.groupby(["week","experiment_group"])["order_id"]
          .count().reset_index(name="night_orders"))
    ew["users"]    = ew["experiment_group"].map(group_sizes)
    ew["per_user"] = ew["night_orders"] / ew["users"]
    exp_s = {grp: (sub.sort_values("week")["week"].tolist(),
                   sub.sort_values("week")["per_user"].tolist(),
                   CDAY if grp == "control" else CNIGHT)
             for grp in ["control","free_delivery"]
             for sub in [ew[ew["experiment_group"] == grp]]}
    st.plotly_chart(
        line_chart(exp_s,
                   "Night Orders per Assigned User — by Week (Novelty Check)",
                   "Week since launch", "Night orders / assigned user"),
        use_container_width=True)

# ── 12-question answer table (uses full cleaned data, not filtered) ───────────
st.markdown("---")
with st.expander("📋 All 12 Business Questions — Answer Table", expanded=False):
    # build SQL tables from already-loaded globals — no reload
    con = sqlite3.connect(":memory:")
    oc.to_sql("orders",     con, index=False, if_exists="replace")
    oc[oc["status"]=="REFUNDED"].to_sql("refunds", con, index=False, if_exists="replace")
    raw_orders.to_sql("raw_orders", con, index=False, if_exists="replace")
    stores.to_sql("stores_cost",    con, index=False, if_exists="replace")
    exp.to_sql("experiment",        con, index=False, if_exists="replace")

    # m2_result for Q6/Q7
    _df2 = df.copy()
    rcost_map2 = dict(zip(rcost["hour"], rcost["rider_cost_per_order"]))
    _df2["rider_cost"]            = _df2["hour"].map(rcost_map2)
    _df2["net_revenue"]           = 0.22*(_df2["gmv"]-_df2["discount"])+_df2["delivery_fee"]
    _df2["contrib_before_store"]  = (_df2["net_revenue"] - _df2["rider_cost"]
                                     - cost_sheet["packaging_cost_per_order"])
    ns2  = stores[stores["night_enabled"]==True]
    last2= _df2["created_at_ist"].max().normalize()
    nn2  = len(pd.date_range(LAUNCH.normalize(), last2, freq="D"))
    cc2  = (ns2.assign(city_clean=ns2["city"].str.strip().str.lower().map(CITY_MAP))
            .groupby("city_clean")["store_id"].nunique())
    res2 = (_df2.groupby(["city_clean","is_night"])
            .agg(orders=("order_id","count"),
                 contribution_before_store=("contrib_before_store","sum"))
            .reset_index())
    res2["hour_band"]  = res2["is_night"].map({True:"Night", False:"Day"})
    res2["store_cost"] = np.where(res2["is_night"],
        res2["city_clean"].map(cc2).fillna(0)*nn2
        *cost_sheet["night_store_cost_per_store_per_night_inr"], 0)
    res2["total_contribution"]          = res2["contribution_before_store"]-res2["store_cost"]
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
       """SELECT ROUND(100.0*SUM(CASE WHEN is_night=1 THEN 1 ELSE 0 END)/COUNT(*),2) night_pct
          FROM orders WHERE status='DELIVERED' AND created_at_ist>='2026-09-28'"""),
      ("Q4",  "AOV night vs day since launch",
       """SELECT CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END period,
          ROUND(AVG(gmv),2) avg_gmv,COUNT(*) orders
          FROM orders WHERE status='DELIVERED' AND created_at_ist>='2026-09-28'
          GROUP BY period"""),
      ("Q5",  "On-time % night vs day since launch",
       """SELECT CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END period,
          ROUND(100.0*SUM(CASE WHEN delivered_minutes<=promised_minutes THEN 1 ELSE 0 END)
          /COUNT(*),2) on_time_pct
          FROM orders WHERE status='DELIVERED' AND created_at_ist>='2026-09-28'
          GROUP BY period"""),
      ("Q6",  "Contribution margin per order (night vs day)",
       """SELECT hour_band typeof_order,SUM(orders) orders,
          ROUND((SUM(contribution_before_store)-SUM(store_cost))/SUM(orders),2) contribution_per_order,
          ROUND(SUM(store_cost)/SUM(orders),2) night_store_cost_per_order
          FROM m2_result GROUP BY hour_band"""),
      ("Q7",  "City with most negative night margin",
       """SELECT city_clean city,
          ROUND((SUM(contribution_before_store)-SUM(store_cost))/SUM(orders),2) night_margin_per_order,
          SUM(orders) night_orders
          FROM m2_result WHERE is_night=1
          GROUP BY city_clean ORDER BY night_margin_per_order"""),
      ("Q8",  "Night repeat rate",
       """WITH nc AS (SELECT customer_id,COUNT(*) n FROM orders
          WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' AND is_night=1
          GROUP BY customer_id)
          SELECT COUNT(*) night_customers,
          SUM(CASE WHEN n>=2 THEN 1 ELSE 0 END) repeat_customers,
          ROUND(100.0*SUM(CASE WHEN n>=2 THEN 1 ELSE 0 END)/COUNT(*),2) repeat_rate_pct
          FROM nc"""),
      ("Q9",  "Refund rate night vs day since launch",
       """WITH g AS (SELECT is_night,SUM(gmv) gmv FROM orders
          WHERE status='DELIVERED' AND created_at_ist>='2026-09-28' GROUP BY is_night),
          r AS (SELECT o.is_night,SUM(ABS(rf.gmv)) ref FROM refunds rf
          JOIN orders o ON REPLACE(rf.order_id,'-R','')=o.order_id
          WHERE o.status='DELIVERED' AND o.created_at_ist>='2026-09-28' GROUP BY o.is_night)
          SELECT CASE WHEN g.is_night=1 THEN 'Night' ELSE 'Day' END period,
          ROUND(g.gmv,2) gmv,ROUND(COALESCE(r.ref,0),2) refunded_gmv,
          ROUND(100.0*COALESCE(r.ref,0)/g.gmv,2) refund_rate_pct
          FROM g LEFT JOIN r USING(is_night)"""),
      ("Q10", "Duplicate order rows removed during cleaning",
       """SELECT (SELECT COUNT(*) FROM raw_orders)
              - (SELECT COUNT(DISTINCT order_id) FROM raw_orders)
              AS duplicate_rows_removed"""),
      ("Q11", "Raw rows stamped in UTC (legacy_pos)",
       "SELECT COUNT(*) raw_utc_rows FROM raw_orders WHERE source_system='legacy_pos'"),
      ("Q12", "Night orders per assigned user + lift",
       """WITH gs AS (SELECT experiment_group,COUNT(DISTINCT customer_id) users
          FROM experiment GROUP BY experiment_group),
          no AS (SELECT e.experiment_group,COUNT(*) night_orders FROM orders o
          JOIN experiment e USING(customer_id)
          WHERE o.status='DELIVERED' AND o.created_at_ist>='2026-09-28' AND o.is_night=1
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
