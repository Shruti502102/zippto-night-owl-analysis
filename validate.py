"""Post-pipeline integrity checks for Zippto Night Owl.
Run after analysis.py: python validate.py --data data --out outputs
"""
from pathlib import Path
import argparse
import json
import sys
import pandas as pd


def check(condition, message):
    if not bool(condition):
        raise AssertionError(message)
    print(f"PASS  {message}")


def main(data_dir='data', out_dir='outputs'):
    data, out = Path(data_dir), Path(out_dir)
    required_data = ['orders.csv', 'customers.csv', 'stores.csv',
                     'experiment_assignment.csv', 'cost_rider_by_hour.csv', 'cost_sheet.json']
    missing = [name for name in required_data if not (data/name).exists()]
    check(not missing, f"all source files present ({', '.join(required_data)})")

    raw = pd.read_csv(data/'orders.csv')
    customers = pd.read_csv(data/'customers.csv')
    stores = pd.read_csv(data/'stores.csv')
    assignments = pd.read_csv(data/'experiment_assignment.csv')
    rider = pd.read_csv(data/'cost_rider_by_hour.csv')
    costs = json.loads((data/'cost_sheet.json').read_text())

    check(len(raw) == 340249, 'raw order row count is 340,249')
    duplicate_rows = int(raw.duplicated(['order_id', 'status']).sum())
    check(duplicate_rows == 3702, 'duplicate event rows by (order_id,status) equal 3,702')
    check(int(raw.duplicated().sum()) == 1133, 'exact full-row duplicate count equals 1,133')

    dup = raw[raw.duplicated(['order_id', 'status'], keep=False)].copy()
    if not dup.empty:
        # Duplicate records should differ only by source, timestamp representation,
        # or city spelling; substantive order attributes must agree.
        substantive = [c for c in raw.columns if c not in
                       {'order_id', 'status', 'source_system', 'created_at', 'city'}]
        variation = dup.groupby(['order_id', 'status'])[substantive].nunique(dropna=False)
        check(not (variation.max(axis=1) > 1).any(),
              'duplicate-key records have no conflicting substantive order fields')

    check(raw['created_at'].astype(str).str.endswith('Z').sum() == 102224,
          'UTC-stamped raw timestamp count equals 102,224')
    check(set(raw.loc[raw.created_at.astype(str).str.endswith('Z'), 'source_system']) == {'legacy_pos'},
          'UTC-stamped rows originate from legacy_pos')
    check(set(raw.loc[~raw.created_at.astype(str).str.endswith('Z'), 'source_system']) == {'app'},
          'naive timestamps originate from app')
    check(raw['is_test'].sum() == 917, 'raw test flag count equals 917')

    check(len(customers) == 42000 and customers.customer_id.nunique() == 42000,
          'customer master has 42,000 unique customers')
    check(len(assignments) == 42000 and assignments.customer_id.nunique() == 42000,
          'experiment assignment has 42,000 unique assigned users')
    check(assignments.experiment_group.value_counts().to_dict() ==
          {'free_delivery': 21098, 'control': 20902},
          'experiment assignment split matches 21,098 / 20,902')
    check(assignments.assigned_at.astype(str).nunique() == 1 and
          assignments.assigned_at.astype(str).iloc[0] == '2026-09-28',
          'assignment metadata is date-only on launch date (time-of-day unavailable)')
    check(rider.hour.nunique() == 24 and set(rider.hour) == set(range(24)),
          'rider cost table covers every local hour exactly')
    check(stores.store_id.nunique() == len(stores) == 28 and int(stores.night_enabled.sum()) == 16,
          'store master has 28 stores, including 16 night-enabled stores')

    required_outputs = ['cleaned_delivered_all_weeks.csv.gz',
                        'cleaned_delivered_since_launch.csv.gz',
                        'store_night_cost_ledger.csv', 'city_alias_audit.csv',
                        'timestamp_source_audit.csv', 'data_quality_audit.csv',
                        'hour_band_economics.csv', 'city_hour_economics.csv',
                        'city_net_gmv.csv', 'city_night_margin.csv',
                        'experiment_readout.csv', 'experiment_user_summary.csv',
                        'experiment_weekly.csv', 'randomisation_checks.csv',
                        'answer_table.csv']
    missing = [name for name in required_outputs if not (out/name).exists()]
    check(not missing, f"all expected output files exist ({len(required_outputs)} files)")

    delivered = pd.read_csv(out/'cleaned_delivered_all_weeks.csv.gz')
    launch = pd.read_csv(out/'cleaned_delivered_since_launch.csv.gz')
    ledger = pd.read_csv(out/'store_night_cost_ledger.csv')
    check(len(delivered) == 316981, 'cleaned delivered orders across all weeks equal 316,981')
    check(delivered.status.eq('DELIVERED').all() and not delivered.is_test.any(),
          'cleaned all-weeks data contains only non-test delivered orders')
    check(not delivered.duplicated(['order_id', 'status']).any(),
          'cleaned delivered data has no duplicate order-status events')
    check(len(launch) == 173726, 'since-launch delivered orders equal 173,726')
    check(int(launch.is_night.sum()) == 29343, 'since-launch night orders equal 29,343')
    check(int((~launch.is_night).sum()) == 144383, 'since-launch day orders equal 144,383')
    check(launch.experiment_group.notna().all(), 'all since-launch delivered orders map to an experiment group')
    check(launch.rider_cost.notna().all(), 'all since-launch orders have an hourly rider cost')
    check(launch.delivered_minutes.notna().all(), 'all delivered orders have delivery duration')
    check(launch.refunded_gmv.ge(0).all(), 'linked refund amounts are non-negative magnitudes')
    check(launch.loc[launch.is_night, 'night_enabled'].fillna(False).all(),
          'every since-launch night order is at a night-enabled store')

    check(len(ledger) == 896, 'store-night ledger contains 896 eligible store-nights')
    expected_fixed = 896 * float(costs['night_store_cost_per_store_per_night_inr'])
    check(abs(ledger.fixed_cost.sum() - expected_fixed) < 0.01,
          'store-night fixed cost includes every enabled store-night')
    check(int((ledger.n_orders == 0).sum()) == 0,
          'zero-order enabled store-nights are explicitly checked (dataset count is zero)')
    check(abs(launch.store_night_cost.sum() - expected_fixed) < 0.01,
          'all night fixed cost is allocated across night orders exactly once')

    refunds = raw.loc[raw.status.eq('REFUNDED')]
    cleaned_refunds = int(pd.read_csv(out/'data_quality_audit.csv').query("issue == 'Refund rows'").rows_after.iloc[0])
    check(len(refunds) == 10128 and cleaned_refunds == 10005,
          'refund events reduce from 10,128 raw to 10,005 unique linked rows')
    refund_audit = pd.read_csv(out/'data_quality_audit.csv').query("issue == 'Refund rows'").iloc[0]
    check(int(refund_audit.rows_affected) == 123,
          'refund audit correctly labels 123 duplicate refund rows as removed')

    exp_summary = pd.read_csv(out/'experiment_user_summary.csv').set_index('experiment_group')
    check(int(exp_summary.loc['free_delivery', 'assigned_users']) == 21098 and
          int(exp_summary.loc['control', 'assigned_users']) == 20902,
          'experiment summary retains all assigned users in each denominator')
    check(abs(exp_summary.loc['free_delivery', 'night_orders_per_assigned_user'] - 0.7467) < 0.001 and
          abs(exp_summary.loc['control', 'night_orders_per_assigned_user'] - 0.6501) < 0.001,
          'experiment night orders per assigned user reproduce the primary result')

    night_launch = launch.loc[launch.is_night]
    free_night = night_launch.loc[night_launch.experiment_group.eq('free_delivery')]
    control_night = night_launch.loc[night_launch.experiment_group.eq('control')]
    check(len(free_night) == 15754 and free_night.delivery_fee.eq(0).all(),
          'free-delivery treatment is implemented on all 15,754 treatment night orders')
    check(len(control_night) == 13589 and control_night.delivery_fee.gt(0).all(),
          'all 13,589 control night orders retain a positive delivery fee')

    city_alias = pd.read_csv(out/'city_alias_audit.csv')
    check(city_alias.city.nunique() == 13 and city_alias.city_norm.nunique() == 4 and
          int(city_alias.raw_rows.sum()) == len(raw),
          'city alias audit reconciles all 340,249 rows into four canonical cities')
    print('\nAll validation checks passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default='data')
    parser.add_argument('--out', default='outputs')
    args = parser.parse_args()
    try:
        main(args.data, args.out)
    except Exception as exc:
        print(f'VALIDATION FAILED: {exc}', file=sys.stderr)
        raise
