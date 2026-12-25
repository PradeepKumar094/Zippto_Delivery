# Zippto Night Owl Dashboard

India AI Open Round 2 — Data Analyst (Build) live dashboard.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy (Streamlit Community Cloud)

1. Push this folder to a public GitHub repo
2. Go to share.streamlit.io → New app
3. Set main file path to `dashboard_1/app.py`
4. Click Deploy → get your live link

## What it covers (all M5 requirements)

- KPI row: orders, net GMV, AOV, margin/order, on-time %, night share
- Weekly orders, GMV, AOV by night vs day
- Contribution margin per order by city
- On-time % by week
- Cumulative night repeat rate
- Experiment section: free_delivery vs control, week-by-week novelty chart
- All 12 business questions with live SQL (expandable)

## Sidebar filters

- City | Period (All / Night / Day) | Week range | Experiment group
