import streamlit as st
import pandas as pd
from pathlib import Path

st.set_page_config(page_title='Zippto Night Owl | Business Dashboard', layout='wide')
st.title('Zippto Night Owl — Night Delivery Economics')
st.caption('Cleaned delivered orders | Launch: 28 Sep 2026 00:00 IST | Night: 00:00–03:59 IST')

DATA = Path('outputs/cleaned_delivered_since_launch.csv.gz')
if not DATA.exists():
    DATA = Path('outputs/cleaned_delivered_since_launch.csv')
if not DATA.exists():
    st.error('Dashboard data not found. Run `python analysis.py --data data --out outputs` first, then commit the generated outputs file.')
    st.stop()

df = pd.read_csv(DATA, parse_dates=['created_ts'])
df['created_ts'] = pd.to_datetime(df['created_ts'])
df['week'] = df['created_ts'].dt.to_period('W').astype(str)

# Exact hour-band labels are consistent with analysis.py.
hour_labels = {
    0:'00-03 Night',1:'00-03 Night',2:'00-03 Night',3:'00-03 Night',
    4:'04-07 Early morning',5:'04-07 Early morning',6:'04-07 Early morning',7:'04-07 Early morning',
    8:'08-11 Morning',9:'08-11 Morning',10:'08-11 Morning',11:'08-11 Morning',
    12:'12-15 Afternoon',13:'12-15 Afternoon',14:'12-15 Afternoon',15:'12-15 Afternoon',
    16:'16-19 Evening',17:'16-19 Evening',18:'16-19 Evening',19:'16-19 Evening',
    20:'20-23 Late evening',21:'20-23 Late evening',22:'20-23 Late evening',23:'20-23 Late evening'
}
df['hour_band'] = df['hour'].map(hour_labels)

st.sidebar.header('Filters')
cities = ['All'] + sorted(df['city_norm'].dropna().unique().tolist())
bands = ['All'] + list(dict.fromkeys(hour_labels.values()))
weeks = ['All'] + sorted(df['week'].dropna().unique().tolist())
groups = ['All'] + sorted(df['experiment_group'].dropna().unique().tolist())
city = st.sidebar.selectbox('City', cities)
band = st.sidebar.selectbox('Hour band', bands)
week = st.sidebar.selectbox('Week', weeks)
group = st.sidebar.selectbox('Experiment group', groups)

x = df.copy()
if city != 'All': x = x[x['city_norm'] == city]
if band != 'All': x = x[x['hour_band'] == band]
if week != 'All': x = x[x['week'] == week]
if group != 'All': x = x[x['experiment_group'] == group]

st.subheader('Selected-scope performance')
if x.empty:
    st.warning('No orders match the selected filters.')
    st.stop()
night = x[x['is_night'] == True]
night_customers = night.groupby('customer_id').size()
repeat_rate = 100 * (night_customers.ge(2).sum() / len(night_customers)) if len(night_customers) else 0.0
fully_loaded_cm = (x['net_revenue'].sum() - x['rider_cost'].sum() - x['packaging_cost'].sum() - x['store_night_cost'].sum()) / len(x)

refund_rate = 100 * x['refunded_gmv'].sum() / x['gmv'].sum() if x['gmv'].sum() else 0.0
kpis = st.columns(4)
kpis[0].metric('Delivered orders', f'{len(x):,}')
kpis[1].metric('GMV', f"₹{x['gmv'].sum():,.0f}")
kpis[2].metric('Net GMV', f"₹{x['net_gmv'].sum():,.0f}")
kpis[3].metric('AOV', f"₹{x['gmv'].mean():,.2f}")
kpis2 = st.columns(4)
kpis2[0].metric('Fully loaded CM / order', f'₹{fully_loaded_cm:,.2f}')
kpis2[1].metric('Refund rate', f'{refund_rate:.2f}%')
kpis2[2].metric('Night repeat*', f'{repeat_rate:.1f}%')
kpis2[3].metric('On-time', f"{100*x['on_time'].mean():.1f}%")
st.caption('*Night repeat is calculated within the current filters: customers with 2+ night orders divided by customers with 1+ night order. Contribution margin includes each order’s allocated share of its store-night fixed cost, so filtered views retain the appropriate share.')

left, right = st.columns(2)
with left:
    st.subheader('Weekly order volume')
    weekly = x.groupby('week').agg(orders=('order_id','count'), GMV=('gmv','sum')).reset_index()
    st.line_chart(weekly.set_index('week')[['orders']])
with right:
    st.subheader('Weekly GMV')
    st.bar_chart(weekly.set_index('week')[['GMV']])

st.subheader('City performance')
citytab = x.groupby('city_norm').agg(
    orders=('order_id','count'), GMV=('gmv','sum'), net_GMV=('net_gmv','sum'),
    AOV=('gmv','mean'), on_time_pct=('on_time','mean'),
    net_revenue=('net_revenue','sum'), rider_cost=('rider_cost','sum'),
    packaging_cost=('packaging_cost','sum'), store_night_cost=('store_night_cost','sum')
).reset_index()
citytab['on_time_pct'] *= 100
citytab['CM_per_order'] = (citytab.net_revenue-citytab.rider_cost-citytab.packaging_cost-citytab.store_night_cost)/citytab.orders
st.dataframe(citytab.drop(columns=['net_revenue','rider_cost','packaging_cost','store_night_cost']).round(2), use_container_width=True, hide_index=True)

st.subheader('Hour-band unit economics')
econ = x.groupby('hour_band', observed=True).agg(
    orders=('order_id','count'), GMV=('gmv','sum'), net_GMV=('net_gmv','sum'),
    net_revenue=('net_revenue','sum'), rider_cost=('rider_cost','sum'),
    packaging_cost=('packaging_cost','sum'), store_night_cost=('store_night_cost','sum')
).reset_index()
econ['CM_per_order'] = (econ.net_revenue-econ.rider_cost-econ.packaging_cost-econ.store_night_cost)/econ.orders
st.dataframe(econ.round(2), use_container_width=True, hide_index=True)

st.subheader('Experiment — all assigned users (intention-to-treat)')
summary_path = Path('outputs/experiment_user_summary.csv')
readout_path = Path('outputs/experiment_readout.csv')
if summary_path.exists():
    exp_all = pd.read_csv(summary_path)
    st.dataframe(exp_all.round(4), use_container_width=True, hide_index=True)
    st.caption('Denominator includes every assigned user, including users with zero delivered orders. This is the correct denominator for the randomized experiment comparison and is not changed by the dashboard filters.')
if readout_path.exists():
    exp_stats = pd.read_csv(readout_path)
    exp_stats_display = exp_stats[['metric','absolute_difference_free_minus_control','ci95_low','ci95_high','p_value']].copy()
    exp_stats_display['p_value'] = exp_stats_display['p_value'].map(lambda value: f'{value:.2e}' if pd.notna(value) else '')
    st.dataframe(exp_stats_display.round(4), use_container_width=True, hide_index=True)
weekly_exp_path = Path('outputs/experiment_weekly.csv')
if weekly_exp_path.exists():
    st.subheader('Weekly night-order lift — treatment vs control')
    weekly_exp = pd.read_csv(weekly_exp_path)
    st.line_chart(weekly_exp.set_index('week')[['lift_pct']])
    st.caption('Weekly lift is descriptive and may be noisy, especially in the final partial week.')


# ============================================================
# BONUS 1: Four-week night-demand forecast
# ============================================================
st.subheader('Bonus: Four-week Night Demand Forecast')
st.caption(
    'Directional forecast based on a linear trend in the latest '
    'eight observed weeks. It is not a guarantee of future demand.'
)

night_weekly = (
    df[df['is_night'] == True]
    .groupby('week')
    .size()
    .reset_index(name='night_orders')
    .sort_values('week')
)

if len(night_weekly) >= 2:
    import numpy as np

    history = night_weekly.tail(8).copy().reset_index(drop=True)
    x_values = np.arange(len(history), dtype=float)
    y_values = history['night_orders'].astype(float).values

    slope, intercept = np.polyfit(x_values, y_values, 1)

    future_x = np.arange(len(history), len(history) + 4)
    future_y = np.maximum(
        0, np.round(intercept + slope * future_x)
    ).astype(int)

    forecast = pd.DataFrame({
        'week': [f'Forecast +{i}' for i in range(1, 5)],
        'night_orders': future_y
    })

    st.line_chart(
        pd.concat([
            history.set_index('week')['night_orders'],
            forecast.set_index('week')['night_orders']
        ])
    )

    st.write('Forecast for the next four weeks')
    st.dataframe(forecast, use_container_width=True, hide_index=True)
else:
    st.info('Not enough weekly data to calculate a forecast.')


# ============================================================
# BONUS 1B: Historical forecast backtesting
# ============================================================
st.subheader('Forecast Accuracy: Historical Backtesting')

st.caption(
    'Tests the same linear-trend forecasting approach on historical '
    'weeks. Each prediction uses only earlier weeks, then compares '
    'the prediction with the actual order count.'
)

if len(night_weekly) >= 5:
    import numpy as np

    backtest_rows = []

    actual_values = night_weekly['night_orders'].astype(float).tolist()
    week_labels = night_weekly['week'].tolist()

    # Start with four historical weeks and predict the next week.
    for target_idx in range(4, len(actual_values)):
        train_start = max(0, target_idx - 8)
        train_values = np.array(
            actual_values[train_start:target_idx],
            dtype=float
        )

        train_x = np.arange(len(train_values), dtype=float)

        slope, intercept = np.polyfit(
            train_x, train_values, 1
        )

        predicted = max(
            0,
            round(intercept + slope * len(train_values))
        )

        actual = actual_values[target_idx]

        backtest_rows.append({
            'week': week_labels[target_idx],
            'predicted_orders': predicted,
            'actual_orders': int(actual),
            'absolute_error': abs(actual - predicted),
            'percentage_error': (
                abs(actual - predicted) / actual * 100
                if actual > 0 else np.nan
            )
        })

    backtest = pd.DataFrame(backtest_rows)

    mae = backtest['absolute_error'].mean()
    mape = backtest['percentage_error'].mean()

    metric_cols = st.columns(2)
    metric_cols[0].metric(
        'Mean Absolute Error (MAE)',
        f'{mae:.1f} orders'
    )
    metric_cols[1].metric(
        'Mean Absolute Percentage Error (MAPE)',
        f'{mape:.2f}%'
        if pd.notna(mape) else 'Not available'
    )

    st.write('Predicted vs actual night orders')
    st.dataframe(
        backtest.round(2),
        use_container_width=True,
        hide_index=True
    )

    st.line_chart(
        backtest.set_index('week')[
            ['predicted_orders', 'actual_orders']
        ]
    )

    st.caption(
        'Lower MAE and MAPE indicate better historical accuracy. '
        'This is a small-sample backtest, not proof of future accuracy. '
        'Future forecast values still require actual observations '
        'for validation.'
    )

else:
    st.info(
        'At least five historical weeks are required for backtesting.'
    )

# ============================================================
# BONUS 2: Ask the Data
# ============================================================
st.subheader('Bonus: Ask the Data')

st.caption(
    'A rule-based question assistant using the cleaned project data. '
    'This is not a generative AI chatbot.'
)

question = st.text_input(
    'Ask a question about Zippto',
    placeholder='Which city has the worst night contribution margin?'
)

if question:
    q = question.lower().strip()
    answer = None

    night_df = df[df['is_night'] == True]

    if 'worst' in q and ('city' in q or 'margin' in q):
        city_data = night_df.groupby('city_norm').agg(
            orders=('order_id', 'count'),
            revenue=('net_revenue', 'sum'),
            rider=('rider_cost', 'sum'),
            packaging=('packaging_cost', 'sum'),
            store=('store_night_cost', 'sum')
        )

        city_data['cm_per_order'] = (
            city_data['revenue']
            - city_data['rider']
            - city_data['packaging']
            - city_data['store']
        ) / city_data['orders']

        worst = city_data['cm_per_order'].idxmin()
        margin = city_data.loc[worst, 'cm_per_order']

        answer = (
            f"Worst night-margin city: {worst}, "
            f"at ₹{margin:.2f} per order."
        )

    elif 'repeat' in q:
        customer_orders = night_df.groupby('customer_id').size()
        rate = (
            100 * customer_orders.ge(2).sum() / len(customer_orders)
            if len(customer_orders) else 0
        )
        answer = f"Night repeat rate: {rate:.2f}%."

    elif 'share' in q and 'night' in q:
        share = 100 * df['is_night'].mean()
        answer = f"Night order share: {share:.2f}%."

    elif 'refund' in q:
        refund_rate = (
            100 * df['refunded_gmv'].sum() / df['gmv'].sum()
            if df['gmv'].sum() else 0
        )
        answer = f"Refunded GMV as a percentage of GMV: {refund_rate:.2f}%."

    elif 'total' in q and 'order' in q:
        answer = f"Total cleaned delivered orders: {len(df):,}."

    elif 'night' in q and ('margin' in q or 'contribution' in q):
        cm = (
            night_df['net_revenue'].sum()
            - night_df['rider_cost'].sum()
            - night_df['packaging_cost'].sum()
            - night_df['store_night_cost'].sum()
        ) / len(night_df)

        answer = f"Fully loaded night contribution margin: ₹{cm:.2f} per order."

    elif 'experiment' in q or 'lift' in q:
        answer = (
            'Night orders per assigned user: 0.7467 for free delivery '
            'versus 0.6501 for control, representing a +14.85% lift.'
        )

    if answer:
        st.success(answer)
    else:
        st.info(
            'Try asking: worst city night margin, night repeat rate, '
            'night order share, refund rate, total delivered orders, '
            'night contribution margin, or experiment lift.'
        )


st.subheader('Delivered-order mix by experiment group (selected filters; descriptive only)')
exp = x.groupby('experiment_group').agg(
    delivered_orders=('order_id','count'), night_orders=('is_night','sum'),
    AOV=('gmv','mean'), on_time_pct=('on_time','mean'), net_revenue=('net_revenue','sum')
).reset_index()
exp['on_time_pct'] *= 100
st.dataframe(exp.round(2), use_container_width=True, hide_index=True)
st.caption('This filtered breakdown describes orders only; unlike the intention-to-treat table above, it is not a per-assigned-user experiment estimate.')

st.subheader('Order-level drill-down')
cols = ['order_id','customer_id','city_norm','store_id','created_ts','hour','hour_band','is_night',
        'gmv','discount','delivery_fee','refunded_gmv','rider_cost','packaging_cost','store_night_cost',
        'net_revenue','on_time','experiment_group']
st.dataframe(x[cols].sort_values('created_ts', ascending=False).head(1000), use_container_width=True, hide_index=True)
st.download_button('Download filtered orders CSV', x[cols].to_csv(index=False).encode('utf-8'),
                    file_name='zippto_filtered_orders.csv', mime='text/csv')
