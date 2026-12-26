"""Reproducible Zippto Night Owl analysis pipeline.
Run: python analysis.py --data data --out outputs
"""
from pathlib import Path
import argparse, json
import numpy as np
import pandas as pd
from scipy import stats

LAUNCH = pd.Timestamp('2026-09-28 00:00:00')
NIGHT_STORE_COST = 2300.0
PACKAGING_COST = 7.0


def welch_ci_test(a, b):
    """Welch two-sample mean difference (a-b), 95% CI and two-sided p-value."""
    a = pd.Series(a).dropna().astype(float).to_numpy()
    b = pd.Series(b).dropna().astype(float).to_numpy()
    if len(a) < 2 or len(b) < 2:
        return (np.nan, np.nan, np.nan, np.nan)
    diff = a.mean() - b.mean()
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    se = np.sqrt(va + vb)
    df = (va + vb) ** 2 / (va**2 / (len(a)-1) + vb**2 / (len(b)-1))
    crit = stats.t.ppf(0.975, df)
    p = 2 * stats.t.sf(abs(diff / se), df)
    return diff, diff - crit*se, diff + crit*se, p


def run(data_dir='data', out_dir='outputs'):
    data, out = Path(data_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    orders = pd.read_csv(data/'orders.csv')
    stores = pd.read_csv(data/'stores.csv')
    customers = pd.read_csv(data/'customers.csv')
    assignments = pd.read_csv(data/'experiment_assignment.csv')
    rider_costs = pd.read_csv(data/'cost_rider_by_hour.csv')
    costs = json.loads((data/'cost_sheet.json').read_text())

    raw = orders.copy()
    raw['timestamp_is_utc'] = raw['created_at'].astype(str).str.endswith('Z')
    raw['created_ts'] = pd.to_datetime(
        raw['created_at'].astype(str).str.replace('Z', '', regex=False),
        format='mixed', errors='coerce'
    )
    raw.loc[raw['timestamp_is_utc'], 'created_ts'] += pd.Timedelta(hours=5, minutes=30)
    if raw['created_ts'].isna().any():
        raise ValueError(f"Unparsed timestamps: {raw['created_ts'].isna().sum()}")

    raw['city_norm'] = raw['city'].astype(str).str.strip().str.lower().replace({
        'bombay':'mumbai', 'bangalore':'bengaluru', 'blr':'bengaluru',
        'gurgaon':'gurugram', 'hyd':'hyderabad'
    }).map({'mumbai':'Mumbai', 'bengaluru':'Bengaluru',
            'gurugram':'Gurugram', 'hyderabad':'Hyderabad'})
    if raw['city_norm'].isna().any():
        raise ValueError('Unmapped city labels: '+str(raw.loc[raw.city_norm.isna(),'city'].value_counts().to_dict()))
    city_alias = (raw.groupby(['city','city_norm']).size().rename('raw_rows').reset_index()
                  .sort_values(['city_norm','raw_rows'], ascending=[True,False]))
    city_alias.to_csv(out/'city_alias_audit.csv', index=False)
    city_alias_rows = int((raw['city'].astype(str) != raw['city_norm'].astype(str)).sum())
    pd.crosstab(raw['source_system'], raw['timestamp_is_utc']).to_csv(out/'timestamp_source_audit.csv')

    raw_rows = len(raw)
    utc_rows = int(raw['timestamp_is_utc'].sum())
    exact_duplicate_rows = int(raw.duplicated().sum())
    source_priority = raw['source_system'].map({'app':0, 'legacy_pos':1}).fillna(9)
    raw['_priority'] = source_priority
    duplicate_rows = raw.duplicated(['order_id','status'], keep='first').sum()
    raw = raw.sort_values('_priority').drop_duplicates(['order_id','status'], keep='first').drop(columns='_priority')
    deduped_rows_count = len(raw)
    test_rows_after_dedup = int(raw['is_test'].sum())
    raw_test_rows = int(orders['is_test'].sum())
    raw_status_counts = orders['status'].value_counts().to_dict()
    raw = raw.loc[~raw['is_test']].copy()

    refunds = raw.loc[raw['status'].eq('REFUNDED')].copy()
    refunds['parent_order_id'] = refunds['order_id'].astype(str).str.replace(r'-R$', '', regex=True)
    refund_map = refunds.groupby('parent_order_id')['gmv'].sum().abs().rename('refunded_gmv')
    delivered = raw.loc[raw['status'].eq('DELIVERED')].copy()
    delivered = delivered.merge(refund_map, left_on='order_id', right_index=True, how='left', validate='one_to_one')
    delivered['refunded_gmv'] = delivered['refunded_gmv'].fillna(0.0)
    linked_refunds = int(refund_map.index.isin(delivered['order_id']).sum())
    if linked_refunds != len(refund_map):
        raise ValueError(f'Unlinked refunds: {len(refund_map)-linked_refunds}')

    delivered = delivered.merge(stores[['store_id','night_enabled']], on='store_id', how='left', validate='many_to_one')
    delivered['hour'] = delivered['created_ts'].dt.hour
    delivered = delivered.merge(rider_costs, on='hour', how='left', validate='many_to_one')
    delivered = delivered.merge(assignments[['customer_id','experiment_group']].drop_duplicates('customer_id'),
                                on='customer_id', how='left', validate='many_to_one')
    if delivered['rider_cost_per_order'].isna().any():
        raise ValueError('Missing rider hourly costs')
    delivered['is_night'] = delivered['hour'].lt(4)
    delivered['since_launch'] = delivered['created_ts'].ge(LAUNCH)
    delivered['date'] = delivered['created_ts'].dt.date.astype(str)
    delivered['week'] = delivered['created_ts'].dt.to_period('W').astype(str)
    delivered['on_time'] = delivered['delivered_minutes'].le(delivered['promised_minutes'])
    delivered['net_gmv'] = delivered['gmv'] - delivered['refunded_gmv']
    # Follow cost_sheet.json literally: 22% of (GMV - discount) + delivery fee.
    # Refunds are separately used in net GMV/refund-rate questions.
    delivered['net_revenue'] = costs['gross_margin_on_goods'] * (delivered['gmv'] - delivered['discount']) + delivered['delivery_fee']
    delivered['rider_cost'] = delivered['rider_cost_per_order']
    delivered['packaging_cost'] = costs['packaging_cost_per_order']

    launch = delivered.loc[delivered['since_launch']].copy()
    if launch.empty:
        raise ValueError('No delivered orders since launch')
    dates = pd.date_range(LAUNCH.date(), launch['created_ts'].max().date(), freq='D').date
    enabled_stores = stores.loc[stores['night_enabled']].copy()
    ledger = pd.MultiIndex.from_product([enabled_stores['store_id'], dates], names=['store_id','date']).to_frame(index=False)
    night_orders = launch.loc[launch['is_night']].copy()
    night_counts = (night_orders.groupby(['store_id', night_orders['created_ts'].dt.date])
                    .size().rename('n_orders').reset_index().rename(columns={'created_ts':'date'}))
    ledger = ledger.merge(night_counts, on=['store_id','date'], how='left').fillna({'n_orders':0})
    ledger = ledger.merge(enabled_stores[['store_id','city']], on='store_id', how='left', validate='many_to_one')
    ledger['fixed_cost'] = costs['night_store_cost_per_store_per_night_inr']
    ledger['allocated_cost_per_order'] = np.where(ledger['n_orders'] > 0, ledger['fixed_cost']/ledger['n_orders'], 0.0)
    ledger.to_csv(out/'store_night_cost_ledger.csv', index=False)
    store_cost_map = ledger.set_index(['store_id','date'])['allocated_cost_per_order']
    launch['store_night_cost'] = 0.0
    night_idx = pd.MultiIndex.from_arrays([
        night_orders['store_id'].to_numpy(), night_orders['created_ts'].dt.date.to_numpy()
    ], names=['store_id','date'])
    launch.loc[launch['is_night'], 'store_night_cost'] = night_idx.map(store_cost_map).to_numpy()

    launch['hour_band'] = pd.cut(launch['hour'], [-1,3,7,11,15,19,23],
        labels=['00-03 Night','04-07 Early morning','08-11 Morning','12-15 Afternoon','16-19 Evening','20-23 Late evening'])
    delivered.to_csv(out/'cleaned_delivered_all_weeks.csv.gz', index=False, compression='gzip')
    launch.to_csv(out/'cleaned_delivered_since_launch.csv.gz', index=False, compression='gzip')

    # Hour-band and city x hour-band economics; fixed cost is allocated to orders at store-night level.
    def economics_table(group_cols):
        result = launch.groupby(group_cols, observed=True).agg(
            orders=('order_id','size'), gmv=('gmv','sum'), net_gmv=('net_gmv','sum'),
            net_revenue=('net_revenue','sum'), rider_cost=('rider_cost','sum'),
            packaging_cost=('packaging_cost','sum'), night_store_cost=('store_night_cost','sum')
        ).reset_index()
        result['contribution_margin_per_order'] = (
            result['net_revenue']-result['rider_cost']-result['packaging_cost']-result['night_store_cost']
        ) / result['orders']
        return result
    economics_table('hour_band').to_csv(out/'hour_band_economics.csv', index=False)
    economics_table(['city_norm','hour_band']).to_csv(out/'city_hour_economics.csv', index=False)
    launch.groupby('city_norm').agg(orders=('order_id','size'),net_gmv=('net_gmv','sum'),gmv=('gmv','sum')).sort_values('net_gmv',ascending=False).to_csv(out/'city_net_gmv.csv')

    # Experiment: customer-level ITT using all assigned users as denominator.
    assignment = assignments[['customer_id','experiment_group']].drop_duplicates('customer_id').copy()
    night = launch.loc[launch['is_night']].copy()
    day = launch.loc[~launch['is_night']].copy()
    night_user = night.groupby('customer_id').size().rename('night_orders')
    all_user = launch.groupby('customer_id').size().rename('all_orders')
    user = assignment.merge(night_user, left_on='customer_id', right_index=True, how='left')
    user = user.merge(all_user, left_on='customer_id', right_index=True, how='left').fillna({'night_orders':0,'all_orders':0})
    user['night_conversion'] = (user['night_orders'] > 0).astype(int)
    user['any_conversion'] = (user['all_orders'] > 0).astype(int)
    # Variable contribution by customer; fixed store cost is not treatment-attributable.
    variable = night.assign(variable_contribution=night['net_revenue']-night['rider_cost']-night['packaging_cost']).groupby('customer_id')['variable_contribution'].sum()
    fully_loaded = night.assign(fully_loaded_contribution=night['net_revenue']-night['rider_cost']-night['packaging_cost']-night['store_night_cost']).groupby('customer_id')['fully_loaded_contribution'].sum()
    user = user.merge(variable.rename('night_variable_contribution'), left_on='customer_id', right_index=True, how='left').fillna({'night_variable_contribution':0})
    user = user.merge(fully_loaded.rename('night_fully_loaded_contribution'), left_on='customer_id', right_index=True, how='left').fillna({'night_fully_loaded_contribution':0})
    exp_rows=[]
    metrics=['night_orders','night_conversion','any_conversion','all_orders','night_variable_contribution','night_fully_loaded_contribution']
    labels={'night_orders':'Night orders per assigned user','night_conversion':'Night delivered-order conversion',
            'any_conversion':'Any delivered-order conversion','all_orders':'All delivered orders per assigned user',
            'night_variable_contribution':'Night variable contribution per assigned user',
            'night_fully_loaded_contribution':'Night fully loaded contribution per assigned user'}
    for metric in metrics:
        a=user.loc[user.experiment_group.eq('free_delivery'),metric]
        b=user.loc[user.experiment_group.eq('control'),metric]
        diff,lo,hi,p=welch_ci_test(a,b)
        exp_rows.append({'metric':labels[metric],'free_delivery_mean':a.mean(),'control_mean':b.mean(),
                         'absolute_difference_free_minus_control':diff,'ci95_low':lo,'ci95_high':hi,'p_value':p})
    # AOV among delivered night orders (conditional/post-treatment; interpret cautiously).
    aov_a=night.loc[night.experiment_group.eq('free_delivery'),'gmv']
    aov_b=night.loc[night.experiment_group.eq('control'),'gmv']
    diff,lo,hi,p=welch_ci_test(aov_a,aov_b)
    exp_rows.append({'metric':'Night AOV per delivered night order','free_delivery_mean':aov_a.mean(),'control_mean':aov_b.mean(),
                     'absolute_difference_free_minus_control':diff,'ci95_low':lo,'ci95_high':hi,'p_value':p})
    pd.DataFrame(exp_rows).to_csv(out/'experiment_readout.csv', index=False)
    # Keep the full assigned-user denominator visible (including users with zero orders).
    exp_user_summary = user.groupby('experiment_group').agg(
        assigned_users=('customer_id','nunique'),
        night_orders_total=('night_orders','sum'),
        night_orders_per_assigned_user=('night_orders','mean'),
        night_conversion_pct=('night_conversion','mean'),
        all_delivered_orders_per_assigned_user=('all_orders','mean'),
        night_variable_contribution_per_assigned_user=('night_variable_contribution','mean'),
        night_fully_loaded_contribution_per_assigned_user=('night_fully_loaded_contribution','mean')
    ).reset_index()
    exp_user_summary['night_conversion_pct'] *= 100
    exp_user_summary.to_csv(out/'experiment_user_summary.csv', index=False)

    # Randomisation checks: pre-launch order frequency and city distribution.
    pre = delivered.loc[delivered['created_ts'].lt(LAUNCH)].groupby('customer_id').size().rename('pre_orders')
    baseline = assignment.merge(pre, left_on='customer_id', right_index=True, how='left').fillna({'pre_orders':0})
    pre_a=baseline.loc[baseline.experiment_group.eq('free_delivery'),'pre_orders']
    pre_b=baseline.loc[baseline.experiment_group.eq('control'),'pre_orders']
    pre_test=welch_ci_test(pre_a,pre_b)
    city_assign=assignment.merge(customers[['customer_id','city']],on='customer_id',how='left')
    city_table=pd.crosstab(city_assign['city'],city_assign['experiment_group'])
    chi2,p_city,_,_=stats.chi2_contingency(city_table)
    pd.DataFrame([
        {'check':'Pre-launch delivered orders per assigned user','free_delivery_mean':pre_a.mean(),'control_mean':pre_b.mean(),
         'difference':pre_test[0],'ci95_low':pre_test[1],'ci95_high':pre_test[2],'p_value':pre_test[3]},
        {'check':'City assignment distribution chi-square','free_delivery_mean':np.nan,'control_mean':np.nan,
         'difference':np.nan,'ci95_low':np.nan,'ci95_high':np.nan,'p_value':p_city}
    ]).to_csv(out/'randomisation_checks.csv',index=False)

    # Weekly novelty/decay trend: count per assigned user, with group denominator fixed.
    weekly=(night.assign(week=night['created_ts'].dt.to_period('W').astype(str))
            .groupby(['week','experiment_group']).size().unstack(fill_value=0))
    for group in ['control','free_delivery']:
        weekly[group+'_per_user'] = weekly[group] / int(assignment['experiment_group'].eq(group).sum())
    weekly['lift_pct'] = (weekly['free_delivery_per_user']/weekly['control_per_user']-1)*100
    weekly.reset_index().to_csv(out/'experiment_weekly.csv',index=False)

    # Main answer table in machine-readable form.
    n, d = len(night), len(day)
    total_fixed = ledger['fixed_cost'].sum()
    cm_night = (night['net_revenue'].sum()-night['rider_cost'].sum()-night['packaging_cost'].sum()-total_fixed)/n
    # Store-night allocated cost is zero for zero-order store-nights; if any exist, they remain in total_fixed above.
    cm_day = (day['net_revenue'].sum()-day['rider_cost'].sum()-day['packaging_cost'].sum())/d
    city_night_rows=[]
    for city, g in night.groupby('city_norm'):
        city_fixed=ledger.loc[ledger['city'].eq(city),'fixed_cost'].sum()
        cm=(g['net_revenue'].sum()-g['rider_cost'].sum()-g['packaging_cost'].sum()-city_fixed)/len(g)
        city_night_rows.append({'city':city,'night_orders':len(g),'night_store_cost':city_fixed,'contribution_margin_per_night_order':cm})
    pd.DataFrame(city_night_rows).sort_values('contribution_margin_per_night_order').to_csv(out/'city_night_margin.csv',index=False)

    city_rank_text = '; '.join([f"{c}: ₹{v:,.2f}" for c,v in launch.groupby('city_norm')['net_gmv'].sum().sort_values(ascending=False).items()])
    control_night_rate = user.loc[user.experiment_group.eq('control'),'night_orders'].mean()
    free_night_rate = user.loc[user.experiment_group.eq('free_delivery'),'night_orders'].mean()
    experiment_lift = (free_night_rate/control_night_rate-1)*100
    answer_rows=[
        {'question':1,'answer':len(delivered),'query':'SELECT COUNT(*) FROM delivered;'},
        {'question':2,'answer':city_rank_text,'query':'SELECT city_norm, SUM(net_gmv) FROM launch GROUP BY 1 ORDER BY 2 DESC;'},
        {'question':3,'answer':100*n/len(launch),'query':'100*COUNT(*) FILTER (WHERE is_night)/COUNT(*)'},
        {'question':4,'answer':f'Night {night.gmv.mean():.2f}; Day {day.gmv.mean():.2f}','query':'AVG(gmv) GROUP BY is_night'},
        {'question':5,'answer':f'Night {100*night.on_time.mean():.2f}%; Day {100*day.on_time.mean():.2f}%','query':'100*AVG(CAST(on_time AS INT)) GROUP BY is_night'},
        {'question':6,'answer':f'Night {cm_night:.2f}; Day {cm_day:.2f}','query':'(SUM(net_revenue)-SUM(rider)-SUM(packaging)-SUM(allocated_store_night_cost))/COUNT(*)'},
        {'question':7,'answer':min(city_night_rows,key=lambda x:x['contribution_margin_per_night_order'])['city'],'query':'City-level night CM; ORDER BY margin ASC LIMIT 1'},
        {'question':8,'answer':100*night_user.ge(2).mean(),'query':'100*customers_with_2plus_night_orders/customers_with_1plus_night_order'},
        {'question':9,'answer':f'Night {100*night.refunded_gmv.sum()/night.gmv.sum():.2f}%; Day {100*day.refunded_gmv.sum()/day.gmv.sum():.2f}%','query':'100*SUM(refunded_gmv)/SUM(gmv) GROUP BY is_night'},
        {'question':10,'answer':int(duplicate_rows),'query':'raw rows - distinct(order_id,status)'},
        {'question':11,'answer':utc_rows,'query':"COUNT(*) WHERE created_at ends with 'Z'"},
        {'question':12,'answer':f'Control {control_night_rate:.4f}; Free {free_night_rate:.4f}; lift {experiment_lift:.2f}%','query':'AVG(night_orders) per assigned customer by experiment_group; lift=(free/control-1)*100'}
    ]
    pd.DataFrame(answer_rows).to_csv(out/'answer_table.csv',index=False)
    clean_status_counts = raw['status'].value_counts().to_dict()
    audit_rows = [
        {'issue':'Duplicate order events','rows_before':raw_rows,'rows_affected':int(duplicate_rows),'rows_after':deduped_rows_count,'fix':'Deduplicate on (order_id,status); prefer app row over legacy_pos.'},
        {'issue':'UTC timestamps','rows_before':raw_rows,'rows_affected':utc_rows,'rows_after':0,'fix':'Convert trailing-Z UTC timestamps to IST (+05:30) before night-window classification.'},
        {'issue':'City spelling aliases','rows_before':raw_rows,'rows_affected':city_alias_rows,'rows_after':4,'fix':'Trim whitespace and map aliases to four canonical city labels.'},
        {'issue':'Test orders','rows_before':len(raw)+test_rows_after_dedup,'rows_affected':test_rows_after_dedup,'rows_after':len(raw),'fix':'Exclude unique is_test=True rows after deduplication; raw test flag count was '+str(raw_test_rows)+'.'},
        {'issue':'Refund rows','rows_before':raw_status_counts.get('REFUNDED',0),'rows_affected':int(raw_status_counts.get('REFUNDED',0)-len(refunds)),'rows_after':len(refunds),'fix':'Remove duplicate refund events; retain and link each unique negative refund row to its delivered parent after removing -R suffix.'},
        {'issue':'Delivered orders','rows_before':raw_status_counts.get('DELIVERED',0),'rows_affected':int(raw_status_counts.get('DELIVERED',0)-len(delivered)),'rows_after':len(delivered),'fix':'Count delivered rows after duplicate removal and test-order exclusion.'},
    ]
    pd.DataFrame(audit_rows).to_csv(out/'data_quality_audit.csv',index=False)

    print(f'Raw rows: {raw_rows:,}; duplicate event rows removed: {duplicate_rows:,}; exact full-row duplicates: {exact_duplicate_rows:,}')
    print(f'UTC-stamped raw rows: {utc_rows:,}; raw test rows: {raw_test_rows:,}; unique test rows removed after dedup: {test_rows_after_dedup:,}')
    print(f'Clean delivered orders: {len(delivered):,}; since-launch delivered: {len(launch):,}; night: {n:,}; day: {d:,}')
    print(f'Night share: {100*n/len(launch):.2f}%; AOV night/day: {night.gmv.mean():.2f}/{day.gmv.mean():.2f}')
    print(f'On-time night/day: {100*night.on_time.mean():.2f}%/{100*day.on_time.mean():.2f}%')
    print(f'Contribution margin night/day: {cm_night:.2f}/{cm_day:.2f}')
    print('Net GMV by city:', launch.groupby('city_norm')['net_gmv'].sum().sort_values(ascending=False).round(2).to_dict())
    print(f'Night repeat rate: {100*night_user.ge(2).mean():.2f}%')
    print(f'Refund rate night/day: {100*night.refunded_gmv.sum()/night.gmv.sum():.2f}%/{100*day.refunded_gmv.sum()/day.gmv.sum():.2f}%')
    print('Experiment readout saved; weekly novelty and randomisation checks saved.')
    print(f'Total fixed night-store cost: ₹{total_fixed:,.0f}; eligible store-nights: {len(ledger):,}; zero-order store-nights: {(ledger.n_orders==0).sum():,}')

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',default='data')
    parser.add_argument('--out',default='outputs')
    args=parser.parse_args()
    run(args.data,args.out)
